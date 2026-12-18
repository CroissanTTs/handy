"""Opt-in Windows DNS-SD announcement for the regular Handy PC listener.

The Apple browser searches _handy-pc._tcp. in local.  A result is an address
hint only. This module never listens, authorizes a peer, or alters policy.
"""
import ctypes as c
import ipaddress
import queue
import secrets
import sys
import threading
import time


PORT = 47993
_LAN = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_OFF = '未开启'
_ON = '当前局域网可发现'
_START = '正在开启发现…'
_CHANGE = '网络已变化，请重新开启'
_UNAVAILABLE = '发现不可用，可扫码或手动添加'
_WITHDRAW = '正在撤销发现…'
_TROUBLE = '撤销未确认，请退出 Handy'
_RECHECK = 3.0
_RETRY = 2.0
_TIMEOUT = 12.0
_PENDING = 9506  # DNS_REQUEST_PENDING


def lan_address(address):
    """Cheap UI eligibility check. The worker must still validate the exact interface."""
    if not isinstance(address, str):
        return False
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return str(ip) == address and any(ip in net for net in _LAN)


# The MIB structures use fixed-width Windows types. Keep even the trailing
# fields so GetIfEntry2 has space for all link counters. No device names,
# GUIDs or hardware addresses leave these short-lived native buffers.
_D, _W, _P = c.c_uint32, c.c_uint16, c.c_void_p


class _AddressRow(c.Structure):
    _fields_ = [('address', _D), ('index', _D), ('mask', _D), ('broadcast', _D),
                ('reassembly', _D), ('unused', _W), ('kind', _W)]


class _InterfaceRow(c.Structure):
    _fields_ = [
        ('luid', c.c_uint64), ('index', _D), ('guid', c.c_ubyte * 16),
        ('alias', _W * 257), ('description', _W * 257), ('length', _D),
        ('physical', c.c_ubyte * 32), ('permanent', c.c_ubyte * 32),
        ('mtu', _D), ('kind', _D), ('tunnel', _D), ('medium', _D), ('physical_medium', _D),
        ('access', _D), ('direction', _D), ('flags', c.c_ubyte), ('oper', _D),
        ('admin', _D), ('media', _D), ('network', c.c_ubyte * 16), ('connection', _D),
        ('counters', c.c_uint64 * 21),
    ]


_Completion = getattr(c, 'WINFUNCTYPE', c.CFUNCTYPE)(None, _D, _P, _P)


class _Request(c.Structure):
    _fields_ = [('version', _D), ('index', _D), ('instance', _P), ('callback', _Completion),
                ('context', _P), ('credentials', _P), ('unicast', _D)]


def _libraries():
    if sys.platform != 'win32':
        raise OSError('Windows DNS-SD unavailable')
    # Load Windows components only from the system directory.
    dns = c.WinDLL('dnsapi.dll', winmode=0x800)
    ip = c.WinDLL('iphlpapi.dll', winmode=0x800)

    def bind(fn, result, *args):
        fn.argtypes, fn.restype = args, result

    bind(ip.GetIpAddrTable, _D, _P, c.POINTER(_D), _D)
    bind(ip.GetIfEntry2, _D, c.POINTER(_InterfaceRow))
    bind(dns.DnsServiceConstructInstance, _P, c.c_wchar_p, c.c_wchar_p, c.POINTER(_D),
         _P, _W, _W, _W, _D, _P, _P)
    bind(dns.DnsServiceFreeInstance, None, _P)
    bind(dns.DnsServiceRegister, _D, c.POINTER(_Request), c.POINTER(_P))
    bind(dns.DnsServiceDeRegister, _D, c.POINTER(_Request), _P)
    return dns, ip


def _interface(api, address):
    """Identify a single hardware Ethernet/WLAN link and its current network."""
    if not lan_address(address):
        return None
    size = _D()
    if api.GetIpAddrTable(None, c.byref(size), 0) != 122 or not 4 <= size.value <= 1 << 20:
        return None
    table = c.create_string_buffer(size.value)
    if api.GetIpAddrTable(table, c.byref(size), 0):
        return None
    count = _D.from_buffer(table).value
    if 4 + c.sizeof(_AddressRow) * count > min(len(table), size.value):
        return None
    wanted = _D.from_buffer_copy(ipaddress.IPv4Address(address).packed).value
    rows = (_AddressRow * count).from_buffer(table, 4)
    indices = [item.index for item in rows if item.address == wanted]
    if len(indices) != 1 or not indices[0]:
        return None  # DNS-SD index zero would announce on *all* interfaces.
    row = _InterfaceRow(index=indices[0])
    if api.GetIfEntry2(c.byref(row)) or row.index != indices[0] or not row.luid:
        return None
    # HardwareInterface required. ConnectorPresent is optional for wireless.
    # Exclude virtual, filtered, unauthenticated, disconnected and paused links.
    if (row.kind in (6, 71) and not row.tunnel and row.flags in (1, 5)
            and row.oper == row.admin == row.media == 1):
        return row.index, row.luid, hash(bytes(row.network))
    return None


def _publish(address, interrupted, notify):
    dns, ip = _libraries()
    link = _interface(ip, address)
    if link is None:
        return '请选择本机 Wi-Fi 或有线局域网'
    if interrupted.is_set():
        return _OFF

    suffix = 'Handy-' + secrets.token_hex(8)
    ipv4 = _D.from_buffer_copy(ipaddress.IPv4Address(address).packed)
    results = queue.SimpleQueue()

    @_Completion
    def completed(status, context, copy):
        results.put((status, copy))

    # Pin request, callback and original instance until native completion.
    instance = dns.DnsServiceConstructInstance(
        suffix + '._handy-pc._tcp.local', suffix + '.local',
        c.byref(ipv4), None, PORT, 0, 0, 0, None, None)
    if not instance:
        return _UNAVAILABLE

    def exchange(register):
        # WinDNS cancellation does not guarantee a separate completion callback.
        # Pass a null cancel handle instead. A late success is always withdrawn
        # before the worker can publish another address or release this request.
        fn = dns.DnsServiceRegister if register else dns.DnsServiceDeRegister
        code = fn(c.byref(request), None)
        if code != _PENDING:
            return code
        try:
            code, copy = results.get(timeout=_TIMEOUT)
        except queue.Empty:
            interrupted.set()
            notify(_TROUBLE)
            # Fail closed. Keep native pointers alive even if the provider
            # stalls. The worker is a daemon, and registration is process-bound.
            code, copy = results.get()
        if copy and copy != instance:
            dns.DnsServiceFreeInstance(copy)
        return code

    try:
        request = _Request(1, link[0], instance, completed, None, None, 0)  # mDNS only
        if interrupted.is_set() or exchange(True):
            return _UNAVAILABLE
        try:
            if interrupted.is_set():
                return _UNAVAILABLE
            if _interface(ip, address) != link:
                return _CHANGE
            notify(_ON)
            while not interrupted.wait(_RECHECK):
                if _interface(ip, address) != link:
                    return _CHANGE
            return _OFF
        finally:
            notify(_WITHDRAW)
            while exchange(False):
                notify(_TROUBLE)
                time.sleep(_RETRY)
    finally:
        dns.DnsServiceFreeInstance(instance)


class BonjourPublisher:
    """Caller supplies opt-in, regular listener readiness and the selected IP.

    All methods are nonblocking. Repeated identical state updates are cheap.
    Changed targets are serialized so no new registration can race a withdrawal.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._worker = None
        self._target = (None, _OFF)
        self._cancel = threading.Event()
        self._status = _OFF
        self._withdrawal = ''
        self._closed = False

    @property
    def status(self):
        with self._lock:
            return self._withdrawal or self._status

    @property
    def active(self):
        return self.status == _ON

    @property
    def pending(self):
        with self._lock:
            return self._worker is not None and self._target[0] is not None and self._status == _START

    def update(self, *, enabled, receiving, address, port=PORT):
        if enabled is not True:
            self.stop()
        elif receiving is not True:
            self._change(None, '仅常规共享时可用')
        elif type(port) is not int or port != PORT:
            self._change(None, '仅支持常规端口 47993')
        elif not lan_address(address):
            self._change(None, '请选择本机局域网地址')
        else:
            self._change(address, _START)

    def stop(self):
        self._change(None, _OFF)

    def close(self):
        self._change(None, _OFF, close=True)

    def _change(self, address, state, close=False):
        with self._lock:
            if self._closed:
                return
            self._closed = close
            if self._target == (address, state):
                return
            self._cancel.set()
            self._cancel = threading.Event()
            self._target = (address, state)
            self._status = state
            if self._worker is not None:
                self._withdrawal = self._withdrawal or _WITHDRAW
            elif address is not None:
                self._worker = threading.Thread(target=self._run, daemon=True, name='Handy Bonjour')
                try:
                    self._worker.start()
                except RuntimeError:
                    self._worker = None
                    self._status = _UNAVAILABLE

    def _run(self):
        while True:
            with self._lock:
                self._withdrawal = ''
                address, _ = self._target
                cancel = self._cancel
                if address is None:
                    self._worker = None
                    return

            def notify(state):
                with self._lock:
                    if state in (_WITHDRAW, _TROUBLE):
                        self._withdrawal = state
                    elif cancel is self._cancel:
                        self._status = state

            try:
                state = _publish(address, cancel, notify)
            except Exception:
                # Unsupported API or a link racing shutdown never affects the
                # receiver. Keep provider data and adapter details out of the UI.
                state = _UNAVAILABLE
            with self._lock:
                if cancel is self._cancel:
                    self._withdrawal = ''
                    self._status = state
                    self._worker = None
                    return
