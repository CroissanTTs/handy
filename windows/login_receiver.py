"""Pre-sign-in receiver. No desktop APIs, new trust, file access or text entry."""
import asyncio
import ipaddress
import threading

from windows import pc_pairing
from windows.office_collaboration import SharedInputArbiter
from windows.office_server import OfficeReceiver, ProtocolError
from windows.unattended import LOGIN

_NETWORKS = tuple(map(ipaddress.ip_network, (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', 'fd7a:115c:a1e0::/48')))
_INPUT = frozenset(('key', 'move', 'move_abs', 'button', 'wheel', 'pointer_button', 'pointer_wheel'))
_DISPLAY = frozenset(('adaptive-v3', 'adaptive-v4'))


def login_address(address):
    if not isinstance(address, str):
        return False
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any((getattr(ip, 'ipv4_mapped', None) or ip) in net for net in _NETWORKS)


def login_config(config, control):
    if control is False or config['role'] != 'display' or not config['display']:
        raise ProtocolError('Sign-in requires display and control')
    config.update(adapt=False, video=False, strategy='office')
    config.pop('display_target', None)
    config.pop('video_scale', None)
    return config


class _Capture:
    def __init__(self, console):
        self.console = console

    async def read(self):
        return await asyncio.to_thread(self.console.frame)

    def close(self):
        # A display pause retires this reader but does not grant another owner.
        pass


class LoginSurface:
    """One approved identity owns both directions of one local console session."""
    def __init__(self, check, opener):
        self.check = check
        self.opener = opener
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._console = None

    def require(self):
        if self._closed.is_set():
            raise PermissionError()
        self.check()

    def _open(self):
        self.require()
        if self._console is None:
            candidate = self.opener()
            try:
                with self._lock:
                    self.require()
                    self._console = candidate
            except BaseException:
                candidate.close()
                raise
        return self._console.size

    async def configure(self, width, height, enabled=False):
        if enabled:
            raise PermissionError()
        w, h = await asyncio.wait_for(asyncio.to_thread(self._open), 4)
        return dict(width=w, height=h, adapted=False, reason='disabled')

    def frame(self):
        self.require()
        pixels = self._console.frame()
        self.require()
        return pixels

    def capture(self):
        return _Capture(self)

    def owner(self, claim):
        return SharedInputArbiter(self).owner(claim, pc=True)

    def apply(self, message):
        self.require()
        if message.get('type') not in _INPUT or not self._console:
            raise PermissionError()
        self._console.apply(message)

    async def close(self):
        self._closed.set()
        with self._lock:
            console = self._console
        if console:
            console.close()


def _unavailable(*args):
    raise PermissionError('No default desktop in sign-in mode')


class LoginReceiver(OfficeReceiver):
    login_only = True
    login_config = staticmethod(login_config)
    allow_input_clipboard = False
    allow_remote_resize = False
    remember_device_hints = False
    display_release_timeout = 0

    def __init__(self, data, pin, permitted, opener, *, host=None, port=47993):
        super().__init__(data, host=host, port=port, capture_factory=_unavailable,
                         input_factory=_unavailable, display_factory=_unavailable,
                         readonly_display_factory=_unavailable, fps=15)
        self._pin, self.permitted, self.opener = pin, permitted, opener
        # Tests bind the listener exclusively to loopback, production never does.
        self._local_only = host == '127.0.0.1'

    def _log(self, event):
        pass

    def _prepare_endpoint(self):
        if not self.permitted():
            raise PermissionError('Not at Windows sign-in')
        listener, ctx = super()._prepare_endpoint()
        if self._host_hash != self._pin:
            listener.close()
            raise PermissionError('Host identity changed')
        return listener, ctx

    async def _connection(self, raw):
        try:
            address = raw.getpeername()[0]
            if self.permitted() and (login_address(address) or (self._local_only and address == '127.0.0.1')):
                return await super()._connection(raw)
        finally:
            raw.close()

    def check_login_route(self, auth, pc, mobile_pause):
        codec = auth.get('codec')
        if not (self.permitted() and isinstance(codec, str) and (codec in _DISPLAY or codec == 'input-v1')):
            raise PermissionError()
        if pc:
            if (auth.get('name') in pc_pairing.SELECTED_VISIT_NAMES
                    or self.pc_pairs.requires_invitation(auth.get('name'))):
                raise PermissionError()
        elif codec != 'input-v1' and not mobile_pause:
            raise PermissionError()

    def _session_access(self, lease):
        if (not self.permitted() or isinstance(lease, pc_pairing.TemporaryDesktop)
                or not lease.access.view or not lease.access.control):
            raise PermissionError()
        return pc_pairing.Access(view=True, control=True)

    def _authorize(self, cert):
        if not self.permitted():
            raise PermissionError()
        super()._authorize(cert)

    def login_surface(self, cert, lease):
        def live():
            if self._stopping or not self.permitted():
                raise PermissionError()
            if lease:
                lease.check(refresh=True)
                self._session_access(lease)
            else:
                self._authorize(cert)
        return LoginSurface(live, self.opener)

    def login_features(self, capabilities):
        return [name for name in capabilities if name in ('input', 'input-v1', 'reconfigure')] + [LOGIN]

    def login_input(self, value):
        if value['type'] not in _INPUT:
            raise ProtocolError('Unavailable during sign-in')
