"""Bonjour is tested with detached address tables and a fake dnsapi only."""
import ctypes as c
import ipaddress
import re
import sys
import threading
import time

import pytest

from windows import bonjour as b


IP = '10.23.4.5'


def wait_for(check):
    deadline = time.monotonic() + 3
    while not check():
        if time.monotonic() >= deadline:
            pytest.fail('publisher did not reach expected state')
        time.sleep(.005)


@pytest.mark.parametrize('address', [IP, '172.16.0.1', '172.31.254.25', '192.168.3.6'])
def test_lan_ipv4(address):
    assert b.lan_address(address)


@pytest.mark.parametrize('address', [None, 1, '', '0.0.0.0', '127.0.0.1', '::1', 'fd00::4',
                                     '169.254.3.1', 'localhost', '10.23.004.5', IP + ':47993',
                                     IP + '\n', '172.15.2.4', '172.32.0.1', '100.64.0.1', '192.0.2.10'])
def test_not_lan_ipv4(address):
    assert not b.lan_address(address)


class Tables:
    """Data supplied to the real interface selector, never the system DLL."""
    def __init__(self):
        self.entries = [(IP, 15)]
        self.kind = 71
        self.flags = 5
        self.status = 1
        self.connection = 1
        self.tunnel = 0
        self.administrative = 1
        self.luid = 4242
        self.network = 8

    def GetIpAddrTable(self, buf, size, order):
        # IPv4 table with aligned six-DWORD entries, first field in network order.
        import struct
        raw = struct.pack('<I', len(self.entries)) + b''.join(
            struct.pack('<4sI16x', ipaddress.IPv4Address(address).packed, idx)
            for address, idx in self.entries)
        size._obj.value = len(raw)
        if buf is None:
            return 122
        c.memmove(buf, raw, len(raw))
        return 0

    def GetIfEntry2(self, row):
        info = row._obj
        info.luid = self.luid
        info.network[0] = self.network
        info.kind = self.kind
        info.tunnel = self.tunnel
        info.flags = self.flags
        info.oper = self.status
        info.admin = self.administrative
        info.media = self.connection
        return 0


def test_selected_private_address_has_one_live_physical_index():
    ip = Tables()
    ip.entries.append(('10.0.2.1', 9))
    assert b._interface(ip, IP)[:2] == (15, ip.luid)
    ip.kind = 6
    assert b._interface(ip, IP)[:2] == (15, ip.luid)
    for entries in ([], [(IP, 0)], [('10.2.3.4', 15)], [(IP, 1), (IP, 2)]):
        ip.entries = entries
        assert b._interface(ip, IP) is None


@pytest.mark.parametrize(('name', 'value'), [
    ('kind', 24), ('kind', 131), ('kind', 243), ('flags', 4), ('flags', 7), ('flags', 13),
    ('flags', 21), ('flags', 37), ('flags', 69), ('flags', 133), ('status', 2),
    ('tunnel', 1), ('administrative', 2), ('connection', 2), ('luid', 0),
])
def test_reject_tunnels_filter_adapters_and_disconnected_or_paused_links(name, value):
    ip = Tables()
    setattr(ip, name, value)
    assert b._interface(ip, IP) is None


class Dns:
    def __init__(self):
        self.calls = []
        self.freed = []
        self.result = 9506
        self.pending = None
        self.deregister = None
        self.withdraw_errors = 0
        self.alloc = 100

    def DnsServiceConstructInstance(self, name, host, ipv4, *other):
        self.calls.append(('build', name, host, c.string_at(ipv4, 4), other))
        self.alloc += 1
        return self.alloc

    def DnsServiceRegister(self, ptr, cancel):
        assert cancel is None
        req = ptr._obj
        self.calls.append(('register', req.version, req.index, req.credentials, req.unicast))
        self.pending = req
        return self.result

    def DnsServiceDeRegister(self, ptr, cancel):
        assert cancel is None and self.pending is ptr._obj
        self.calls.append(('deregister',))
        if self.withdraw_errors:
            self.withdraw_errors -= 1
            return 5
        self.deregister = ptr._obj
        return 9506

    def DnsServiceFreeInstance(self, pointer):
        self.freed.append(pointer)

    def complete(self, registering, code=0, copy=200):
        req = self.pending if registering else self.deregister
        req.callback(code, req.context, copy)

    def events(self):
        return [x[0] for x in self.calls]


def start(publisher, address=IP, enabled=True, receiving=True, port=47993):
    publisher.update(enabled=enabled, receiving=receiving, address=address, port=port)


@pytest.fixture
def environment(monkeypatch):
    dns = Dns()
    ip = Tables()
    monkeypatch.setattr(b, '_libraries', lambda: (dns, ip))
    monkeypatch.setattr(b, '_RECHECK', .025)
    monkeypatch.setattr(b, '_RETRY', .025)
    pub = b.BonjourPublisher()
    yield dns, ip, pub
    pub.close()


def test_explicit_consent_regular_receiver_and_fixed_port_are_all_required(monkeypatch):
    loads = []
    monkeypatch.setattr(b, '_libraries', lambda: loads.append(True))
    pub = b.BonjourPublisher()
    try:
        assert not pub.active
        start(pub, enabled=False)
        start(pub, receiving=False)
        start(pub, enabled=1)
        start(pub, receiving='yes')
        start(pub, port=0)
        start(pub, port='47993')
        start(pub, address='100.64.0.1')
        pub.stop()
        pub.close()
        start(pub)
        assert not loads and not pub.active and pub._worker is None
    finally:
        pub.close()


def test_metadata_is_random_and_limited_to_selected_adapter(environment):
    dns, _, pub = environment
    start(pub)
    wait_for(lambda: dns.pending is not None)
    assert not pub.active
    first, second = dns.calls
    assert re.fullmatch(r'Handy-[0-9a-f]{16}\._handy-pc\._tcp\.local', first[1])
    assert first[2] == first[1].split('.')[0] + '.local'
    assert first[3:] == (ipaddress.IPv4Address(IP).packed, (None, 47993, 0, 0, 0, None, None))
    assert second == ('register', 1, 15, None, 0)
    dns.complete(True)
    wait_for(lambda: pub.active)
    for _ in range(5):
        start(pub)
    assert dns.events() == ['build', 'register']
    assert IP not in pub.status
    pub.stop()
    assert not pub.active
    wait_for(lambda: dns.deregister is not None)
    dns.complete(False, copy=201)
    wait_for(lambda: pub._worker is None)
    assert dns.freed == [200, 201, 101]


def test_stop_during_registration_does_not_leave_late_service(environment):
    dns, _, pub = environment
    start(pub)
    wait_for(lambda: dns.pending is not None)
    pub.stop()
    assert '撤销' in pub.status
    assert dns.freed == []
    # A pending registration can complete after the opt-in has been withdrawn.
    dns.complete(True)
    wait_for(lambda: dns.deregister is not None)
    assert not pub.active
    dns.complete(False, copy=201)
    wait_for(lambda: pub._worker is None)
    assert dns.freed == [200, 201, 101]


def test_failed_callback_with_no_instance_on_exit(environment):
    dns, _, pub = environment
    start(pub)
    wait_for(lambda: dns.pending is not None)
    pub.close()
    assert '撤销' in pub.status
    dns.complete(True, 1223, None)
    wait_for(lambda: pub._worker is None)
    assert dns.freed == [101]
    assert 'deregister' not in dns.events()
    start(pub)
    assert not pub.active and pub._worker is None


def test_new_request_waits_for_old_withdrawal_and_rotates_name(environment):
    dns, ip, pub = environment
    ip.entries.append(('10.3.4.1', 6))
    start(pub)
    wait_for(lambda: dns.pending is not None)
    dns.complete(True)
    wait_for(lambda: pub.active)
    start(pub, address='10.3.4.1')
    assert not pub.active
    wait_for(lambda: dns.deregister is not None)
    assert dns.events() == ['build', 'register', 'deregister']
    dns.complete(False, copy=201)
    wait_for(lambda: dns.events().count('register') == 2)
    assert dns.calls[0][1] != dns.calls[3][1]
    assert dns.calls[-1][2] == 6
    dns.complete(True, copy=202)
    wait_for(lambda: pub.active)
    start(pub, receiving=False)
    wait_for(lambda: dns.events().count('deregister') == 2)
    dns.complete(False, copy=203)
    wait_for(lambda: pub._worker is None)
    assert dns.freed == [200, 201, 101, 202, 203, 102]


@pytest.mark.parametrize('field', ['luid', 'network'])
def test_interface_replacement_does_not_republish(environment, field):
    dns, ip, pub = environment
    start(pub)
    wait_for(lambda: dns.pending is not None)
    dns.complete(True)
    wait_for(lambda: pub.active)
    setattr(ip, field, getattr(ip, field) + 1)
    wait_for(lambda: dns.deregister is not None)
    dns.complete(False, copy=201)
    wait_for(lambda: pub._worker is None)
    assert not pub.active
    start(pub)
    assert '网络' in pub.status and dns.events().count('register') == 1


@pytest.mark.parametrize('immediate', [True, False])
def test_registration_error_is_local_and_frees_resources(environment, immediate):
    dns, ip, pub = environment
    if immediate:
        dns.result = 5
    start(pub)
    wait_for(lambda: dns.pending is not None)
    if not immediate:
        dns.complete(True, code=5)
    wait_for(lambda: pub._worker is None)
    assert not pub.active and '扫码' in pub.status
    assert dns.freed == ([101] if immediate else [200, 101])
    start(pub)
    assert dns.events().count('register') == 1
    pub.stop()
    start(pub)
    wait_for(lambda: dns.events().count('register') == 2)
    if not immediate:
        dns.complete(True, code=5, copy=None)
    wait_for(lambda: pub._worker is None)


def test_rapid_restarts_coalesce_while_old_registration_is_in_flight(environment):
    dns, ip, pub = environment
    ip.entries.append(('10.23.4.77', 18))
    start(pub)
    wait_for(lambda: dns.pending is not None)
    for _ in range(25):
        pub.stop()
        start(pub, address='10.23.4.77')
        start(pub)
    assert dns.events().count('register') == 1
    dns.complete(True)
    wait_for(lambda: dns.deregister is not None)
    dns.complete(False, copy=201)
    wait_for(lambda: dns.events().count('register') == 2)
    assert dns.calls[-1][2] == 15
    dns.complete(True, copy=202)
    wait_for(lambda: pub.active)
    pub.stop()
    wait_for(lambda: dns.events().count('deregister') == 2)
    dns.complete(False, copy=203)
    wait_for(lambda: pub._worker is None)
    assert pub.status == '未开启' and dns.freed == [200, 201, 101, 202, 203, 102]


def test_transient_withdrawal_error_keeps_the_original_instance_alive(environment):
    dns, _, pub = environment
    start(pub)
    wait_for(lambda: dns.pending is not None)
    dns.complete(True)
    wait_for(lambda: pub.active)
    dns.withdraw_errors = 1
    pub.close()
    wait_for(lambda: dns.deregister is not None)
    assert dns.events().count('deregister') == 2
    assert dns.freed == [200]
    dns.complete(False, copy=201)
    wait_for(lambda: pub._worker is None)
    assert dns.freed == [200, 201, 101]


def test_late_registration_is_withdrawn_even_if_native_completion_times_out(monkeypatch, environment):
    dns, ip, pub = environment
    monkeypatch.setattr(b, '_TIMEOUT', .045)
    start(pub)
    wait_for(lambda: dns.pending is not None)
    wait_for(lambda: '未确认' in pub.status)
    assert not pub.active and not dns.freed
    dns.complete(True)
    wait_for(lambda: dns.deregister is not None)
    assert not pub.active
    dns.complete(False, copy=201)
    wait_for(lambda: pub._worker is None)
    assert not pub.active and dns.freed == [200, 201, 101]


def test_windows_abi_invalid_table_length_and_interface_index_are_rejected(environment):
    _, ip, _ = environment
    table = ip.GetIpAddrTable

    def oversized(buf, size, order):
        result = table(buf, size, order)
        if buf is not None:
            c.c_uint32.from_buffer(buf).value = 0xffffffff
        return result

    ip.GetIpAddrTable = oversized
    assert b._interface(ip, IP) is None
    ip.GetIpAddrTable = table
    lookup = ip.GetIfEntry2

    def changed(row):
        row._obj.index += 1
        return lookup(row)

    ip.GetIfEntry2 = changed
    assert b._interface(ip, IP) is None


def test_failed_registration_and_non_lan_interface_never_publish(environment):
    dns, ip, pub = environment
    ip.flags = 0
    start(pub)
    wait_for(lambda: pub._worker is None)
    assert not dns.calls and not pub.active
    pub.stop()
    ip.flags = 5
    dns.DnsServiceConstructInstance = lambda *args: None
    start(pub)
    wait_for(lambda: pub._worker is None)
    assert not dns.calls and not dns.freed and '扫码' in pub.status


def test_unsupported_runtime_is_nonfatal(monkeypatch):
    def unavailable():
        raise OSError('ignore these details')
    monkeypatch.setattr(b, '_libraries', unavailable)
    pub = b.BonjourPublisher()
    start(pub)
    wait_for(lambda: pub._worker is None)
    assert not pub.active and '扫码' in pub.status and 'details' not in pub.status
    pub.close()


def test_blocked_adapter_query_does_not_block_ui_or_publish_after_stop(monkeypatch, environment):
    dns, ip, pub = environment
    entered, release = threading.Event(), threading.Event()

    def delayed(*_args):
        entered.set()
        release.wait(2)
        return 15, 77

    monkeypatch.setattr(b, '_interface', delayed)
    try:
        start(pub)
        assert entered.wait(1)
        pub.close()
    finally:
        release.set()
    wait_for(lambda: pub._worker is None)
    assert dns.calls == []


@pytest.mark.skipif(sys.platform != 'win32', reason='native Windows DNS-SD data constructor')
def test_local_win32_abi_without_registration_or_network_queries():
    try:
        dns, _ = b._libraries()
    except (OSError, AttributeError):
        pytest.skip('Windows DNS-SD unavailable')
    assert c.sizeof(b._InterfaceRow) == 1360
    assert c.sizeof(b._Request) == (48 if c.sizeof(c.c_void_p) == 8 else 28)
    address = c.c_uint32.from_buffer_copy(ipaddress.IPv4Address(IP).packed)
    instance = dns.DnsServiceConstructInstance(
        'Handy-example._handy-pc._tcp.local', 'Handy-example.local', c.byref(address),
        None, 47993, 0, 0, 0, None, None)
    assert instance

    class Service(c.Structure):
        _fields_ = [('name', c.c_wchar_p), ('host', c.c_wchar_p), ('ip', c.c_void_p),
                    ('ipv6', c.c_void_p), ('port', c.c_uint16), ('priority', c.c_uint16),
                    ('weight', c.c_uint16), ('properties', c.c_uint32)]

    try:
        record = Service.from_address(instance)
        assert record.name == 'Handy-example._handy-pc._tcp.local'
        assert record.host == 'Handy-example.local'
        assert record.port == 47993 and record.properties == 0
        assert record.ip and c.string_at(record.ip, 4) == ipaddress.IPv4Address(IP).packed
    finally:
        dns.DnsServiceFreeInstance(instance)
