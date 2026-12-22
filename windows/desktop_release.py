"""A-034. Each offer belongs to one live desktop and one pairing generation."""
import asyncio
import ctypes as c
from dataclasses import dataclass
from functools import lru_cache
import os
import secrets


OFFER_SECONDS = 60


class _SessionHeader(c.Structure):
    # Only inspect the prefix of WTSINFOEXW. Its level-1 union contains
    # LARGE_INTEGERs, hence 8-byte alignment even before the first ULONG.
    _fields_ = [('level', c.c_uint32), ('_padding', c.c_uint32),
                ('session', c.c_uint32), ('state', c.c_int32), ('flags', c.c_int32)]


def _interactive_session(user, wts):
    """Read-only check of the local session and input desktop, without switching either."""
    size, data = c.c_uint32(), c.c_void_p()
    query = wts.WTSQuerySessionInformationW
    query.argtypes = c.c_void_p, c.c_uint32, c.c_int, c.POINTER(c.c_void_p), c.POINTER(c.c_uint32)
    query.restype = c.c_int
    wts.WTSFreeMemory.argtypes = (c.c_void_p,)
    wts.WTSFreeMemory.restype = None
    # WTS_CURRENT_SESSION, WTSSessionInfoEx. A disconnected session can
    # return its previous Default input desktop, so check both APIs.
    if not query(None, 0xffffffff, 25, c.byref(data), c.byref(size)) or not data.value:
        return False
    try:
        if size.value < c.sizeof(_SessionHeader):
            return False
        header = _SessionHeader.from_address(data.value)
        if header.level != 1 or header.state != 0 or header.flags != 1:  # WTSActive, WTS_SESSIONSTATE_UNLOCK
            return False
    finally:
        wts.WTSFreeMemory(data)
    user.OpenInputDesktop.argtypes = c.c_uint32, c.c_int, c.c_uint32
    user.OpenInputDesktop.restype = c.c_void_p
    user.GetUserObjectInformationW.argtypes = (c.c_void_p, c.c_int, c.c_void_p, c.c_uint32,
                                               c.POINTER(c.c_uint32))
    user.GetUserObjectInformationW.restype = c.c_int
    user.CloseDesktop.argtypes = (c.c_void_p,)
    user.CloseDesktop.restype = c.c_int
    desktop = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        return False
    try:
        name = c.create_unicode_buffer(32)
        return bool(user.GetUserObjectInformationW(desktop, 2, name, c.sizeof(name), c.byref(size))
                    and name.value.casefold() == 'default')  # UOI_NAME
    finally:
        user.CloseDesktop(desktop)


@lru_cache(maxsize=1)
def _desktop_apis(loader):
    # Reuse just the API handles. A lock or session switch must be detected
    # on every probe, including the last check before a clipboard operation.
    return loader('user32'), loader('wtsapi32', winmode=0x800)


def desktop_available():
    if os.name != 'nt':
        return False
    try:
        return _interactive_session(*_desktop_apis(c.WinDLL))
    except (AttributeError, OSError, ValueError, c.ArgumentError):
        return False


@dataclass(repr=False)
class _Offer:
    value: str
    lease: object
    expiry: asyncio.TimerHandle


class Desktop:
    """The host loop owns this object from admission to input release.

    The caller holds the claim and pairing locks across issue or consume.
    No await may separate the final check from invalidation and input stop.
    """
    def __init__(self, view, reader, closing, released, *, compatible):
        self.view, self.reader = view, reader
        self.closing, self.released = closing, released
        self.compatible = compatible
        self.requested = asyncio.Event()
        self._report_replacement = False
        self._offers = {}

    def clear(self):
        for offer in self._offers.values():
            offer.expiry.cancel()
        self._offers.clear()

    def disconnect(self):
        # Legacy Android accepts only the single-field disconnect. Never infer
        # optional fields from a device name, pairing or prior status request.
        notice = dict(type='disconnect')
        if self._report_replacement:
            notice['reason'] = 'desktop_replaced'
        return notice

    @property
    def reason(self):
        view = self.view
        if (self.closing.is_set() or self.reader.at_eof() or self.reader.exception() is not None
                or view.applied < view.last_stream_change):
            return 'desktop_transition'
        if not view.config['display']:
            return 'controller_active'
        if not view.first_ack:
            return 'desktop_transition'
        if view.pause is not None:
            if view.pause.pending is not None:
                return 'desktop_transition'
            if view.pause.paused:
                return 'desktop_paused'
            if view.pause.blocked:
                return 'desktop_transition'
        return 'desktop_active'

    def _allowed(self, claimant, available, *, read_only=False):
        view, owner = self.view, self.view.pc_lease
        if (not self.compatible or owner is None or owner.public == claimant.public or view.split_control is False
                or not owner.access.view or not owner.access.control
                or not claimant.access.view or not claimant.access.control
                or view.worker is None or not view.worker.ready.is_set()
                or view.worker.closed.is_set() or view.worker.failed.is_set()):
            return False
        side = view.split
        if side and (not side.bound.is_set() or side.finished.is_set()
                     or (side.blocked and self.reason != 'desktop_paused')):
            return False
        try:
            owner.check(refresh=True)
            claimant.check(refresh=True)
            if available():
                return True
        except (OSError, ValueError):
            return False
        if not read_only:
            self.clear()  # Protection invalidates earlier offers too.
        return False

    def offer(self, lease, available):
        if not self._allowed(lease, available):
            return None
        previous = self._offers.pop(lease.public, None)
        if previous is not None:
            previous.expiry.cancel()
        token = secrets.token_urlsafe(32)
        expiry = asyncio.get_running_loop().call_later(OFFER_SECONDS, self._offers.pop, lease.public, None)
        self._offers[lease.public] = _Offer(token, lease, expiry)
        return token

    def _verified(self, public, value, available, *, eligible, consume):
        offer = self._offers.get(public)
        if offer is None or not secrets.compare_digest(offer.value, value):
            return False
        if consume:
            del self._offers[public]
            offer.expiry.cancel()
        return (eligible and self._allowed(offer.lease, available, read_only=not consume)
                and asyncio.get_running_loop().time() < offer.expiry.when())

    def owner(self, public, value, available, *, eligible):
        """Use the same live grants, OS protection and deadline without changing the offer."""
        if self._verified(public, value, available, eligible=eligible, consume=False):
            return self.view.pc_lease.public

    def consume(self, public, value, available, *, eligible):
        if not self._verified(public, value, available, eligible=eligible, consume=True):
            return False
        self.clear()
        # Both lanes use the same decision, even if a late confirmation
        # arrives after one of them has already started closing.
        self._report_replacement = self.view.desktop_end_confirmed is True
        self.requested.set()
        self.closing.set()
        self.view.worker.close()
        return True
