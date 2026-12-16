"""Device art is advisory. All firmware, identities and remote screens here are synthetic."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import socket
import ssl
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace

import pytest

from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import configured, setup
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests, running
from windows import pc_pairing
from windows.pc_client import AuthorizationRequired
from windows.pc_desktop import Desktop, configuration


@pytest.fixture(autouse=True)
def finish_hint_writes(tmp_path, monkeypatch):
    """Release all history handles before the fixture's temporary directory goes away."""
    from windows import device_profiles as profiles

    yield
    assert profiles._idle.wait(5)


def test_windows_and_mac_follow_the_bundled_catalog():
    from windows import device_profiles as profiles

    path = Path(__file__).resolve().parents[1] / 'docs' / 'handy-design' / 'devices.json'
    for kind, entry in json.loads(path.read_text(encoding='utf-8'))['models'].items():
        for code in entry.get('chassis', []):
            assert profiles.detect_windows([code]) == kind
        for model_id in entry.get('modelIDs', []):
            assert profiles.detect_mac(model_id) == kind
    assert profiles.detect_windows([8, 9, 10, 14, 255]) == 'laptop'
    assert profiles.detect_windows(35) == 'winmini'
    for codes in ([], None, [3, 10], [2], [True, 3.0, '10'], 'Laptop', [[], {}]):
        assert profiles.detect_windows(codes) == 'pc'
    for name, kind in (('MacBookPro', 'pro'), ('MacBookAir', 'air'), ('MacBook', 'book'),
                       ('Macmini', 'mini'), ('MacPro', 'macpro'), ('iMac', 'imac'), ('iMacPro', 'imacpro')):
        assert profiles.detect_mac(f' {name}12,3 ') == kind
    for code in ('Mac99,5', 'MacStudio1,1', 'MacBookPro1,0', 'iMac2,3 desk', 'MacBookPro11,١', None, []):
        assert profiles.detect_mac(code) == 'mac'


def _firmware(body):
    return b'\x00\x03\x03\x00' + len(body).to_bytes(4, 'little') + body


def _enclosure(code):
    return bytes((3, 13, 0, 0, 1, code, 0, 2, 0, 0, 0, 0, 0)) + b'Mock\x00private\x00\x00'


def test_only_type_3_low_seven_bits_survive_a_complete_firmware_scan():
    from windows import device_profiles as profiles

    end = b'\x7f\x04\xff\xff\x00\x00'
    prefix = b'\x01\x04\x00\x00MacBookPro12,3\x00\x00'
    data = prefix + _enclosure(0x80 | 10) + _enclosure(8)
    assert profiles._chassis(_firmware(data + end + _enclosure(3))) == [10, 8]
    for malformed in (b'', b'\0' * 12, _firmware(data + end)[:-1], _firmware(data[:-1]),
                      _firmware(data + b'\x00\x03\x00\x00\x00\x00'), _firmware(data + b'\x03\xff'),
                      _firmware(b'\x03\x06\x00\x00\x00\x03\x00\x00' + end)):
        assert profiles._chassis(malformed) == []


def test_windows_provider_uses_only_rsmb_and_rejects_size_changes(monkeypatch):
    from windows import device_profiles as profiles

    table = _firmware(_enclosure(23) + b'\x7f\x04\xff\xff\x00\x00')
    calls = []

    def query(provider, table_id, buffer, capacity):
        assert (provider, table_id) == (0x52534D42, 0)
        calls.append(capacity)
        if buffer is None:
            return size
        assert capacity == len(table)
        buffer.raw = table
        return written

    def dll(name):
        assert name == 'kernel32'
        return SimpleNamespace(GetSystemFirmwareTable=query)

    monkeypatch.setattr(profiles, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(profiles.ctypes, 'WinDLL', dll, raising=False)
    for size in (0, 7, 1024 * 1024 + 1):
        assert not profiles._firmware()
    assert calls == [0, 0, 0]
    size = len(table)
    for written in (0, size - 1, size + 1):
        assert not profiles._firmware()
    written = size
    assert profiles.detect_windows(profiles._chassis(profiles._firmware())) == 'server'


def test_local_detection_is_lazy_single_shot_and_never_waits_for_firmware(monkeypatch):
    from windows import device_profiles as profiles

    began, release = threading.Event(), threading.Event()
    calls = []

    def firmware():
        calls.append(threading.current_thread())
        began.set()
        release.wait(2)
        return _firmware(_enclosure(13) + b'\x7f\x04\xff\xff\x00\x00')

    monkeypatch.setattr(profiles, '_firmware', firmware)
    monkeypatch.setattr(profiles, '_local', None)
    try:
        assert profiles.local_kind() == 'pc'
        assert began.wait(1)
        profiles.warm_up()
        assert profiles.local_kind() == 'pc'
        assert len(calls) == 1 and calls[0].daemon
    finally:
        release.set()
        for worker in calls:
            worker.join(2)
    assert profiles.local_kind() == 'aio'


def test_private_hints_are_scoped_to_verified_identity_and_known_families(tmp_path):
    from windows import device_profiles as profiles

    digest = 'abcd' * 16
    host, pc, mobile = ('host:' + digest, 'pc:' + digest, 'mobile:' + digest)
    for identity in ('laptop', '10.0.0.1', 'pc:' + digest.upper(), 'mobile:1', None):
        profiles.remember(tmp_path, identity, 'laptop')
    for kind in (None, [], {}, 'Mac17,5', 'Laptop', 'unknown', '../server', 'android' + ' '*100):
        profiles.remember(tmp_path, pc, kind)
    profiles.remember(tmp_path, host, 'iphone')
    profiles.remember(tmp_path, mobile, 'tower')
    assert not list(tmp_path.iterdir())

    profiles.remember(tmp_path, pc, 'fold')
    profiles.remember(tmp_path, mobile, 'droidpad')
    profiles.remember_host(tmp_path, digest, 'macos', 'neo')
    assert profiles.kind_for(tmp_path, host) == 'neo'
    assert profiles.kind_for(tmp_path, pc) == 'fold'
    assert profiles.kind_for(tmp_path, mobile) == 'droidpad'
    assert profiles.kind_for(tmp_path, 'host:' + '0' * 64, 'pc') == 'pc'
    assert profiles.kind_for(tmp_path, 'host:someone') == 'unknown'
    path, = tmp_path.iterdir()
    assert path.name == 'device-hints.json'
    assert json.loads(path.read_bytes()) == {host: 'neo', pc: 'fold', mobile: 'droidpad'}


def test_legacy_host_platform_is_generic_and_never_crosses_families(tmp_path):
    from windows import device_profiles as profiles

    digest = 'a' * 64
    for platform, kind, expected in (
            ('', 'pro', 'unknown'), ('macos', None, 'mac'), ('macos', 'air', 'air'),
            ('macos', None, 'air'), ('windows', 'air', 'pc'), ('windows', 'laptop', 'laptop'),
            ('windows', [], 'laptop'), ('unexpected', 'server', 'laptop')):
        profiles.remember_host(tmp_path, digest, platform, kind)
        assert profiles.kind_for(tmp_path, 'host:' + digest) == expected


def test_history_survives_corruption_disk_failure_and_evicts_old_records(monkeypatch, tmp_path):
    from windows import device_profiles as profiles, pc_pairing

    key = 'pc:' + 'a' * 64
    path = tmp_path / 'device-hints.json'
    for malformed in (b'\xff', b'null', b'[]', b'{"', b'[' * 2048,
                      json.dumps({key: []}).encode(), json.dumps({key: 'pro'}).encode() + b' ' * 65536):
        path.write_bytes(malformed)
        assert profiles.kind_for(tmp_path, key) == 'unknown'
    monkeypatch.setattr(profiles, '_MAX_HINTS', 2)
    for n in range(3):
        profiles.remember(tmp_path, f'pc:{n:064x}', 'mini')
    assert list(json.loads(path.read_bytes())) == [f'pc:{n:064x}' for n in (1, 2)]
    old = path.read_bytes()

    def unavailable(*args):
        raise PermissionError('read only')

    monkeypatch.setattr(pc_pairing.os, 'replace', unavailable)
    profiles.remember(tmp_path, key, 'server')
    assert path.read_bytes() == old and list(tmp_path.iterdir()) == [path]


def test_history_reads_once_per_list_and_sees_an_external_replacement(monkeypatch, tmp_path):
    from windows import device_profiles as profiles

    path = tmp_path / 'device-hints.json'
    records = {f'pc:{n:064x}': 'laptop' for n in range(128)}
    pc_pairing.write_map(path, records)
    parsed, loads = [], json.loads

    def count(data):
        parsed.append(len(data))
        return loads(data)

    monkeypatch.setattr(profiles.json, 'loads', count)
    for identity in records:
        assert profiles.kind_for(tmp_path, identity) == 'laptop'
    assert len(parsed) == 1
    pc_pairing.write_map(path, dict.fromkeys(records, 'winpad'))
    assert profiles.kind_for(tmp_path, identity) == 'winpad'
    path.unlink()
    assert profiles.kind_for(tmp_path, identity) == 'unknown'


def test_linked_state_is_never_read_or_replaced(monkeypatch, tmp_path):
    from windows import device_profiles as profiles

    identity = 'pc:' + '0' * 64
    path = tmp_path / 'device-hints.json'
    path.write_text(json.dumps({identity: 'laptop'}))
    # The unprivileged test runner cannot create hard links.
    lstat = Path.lstat
    info = SimpleNamespace(st_mode=lstat(path).st_mode, st_nlink=2)
    monkeypatch.setattr(Path, 'lstat', lambda current: info if current == path else lstat(current))
    assert profiles.kind_for(tmp_path, identity) == 'unknown'
    profiles.remember(tmp_path, identity, 'server')
    assert json.loads(path.read_bytes()) == {identity: 'laptop'}


@pytest.fixture
def synthetic(service, monkeypatch):
    from windows import device_profiles as profiles

    host = service[0]
    setup(host)
    monkeypatch.setattr(profiles, '_local', 'tower')
    monkeypatch.setattr(profiles, 'local_kind',
                        lambda: 'tower' if threading.current_thread() is host._thread else 'laptop')
    return service


@pytest.mark.parametrize('split,tiles,selected', [
    (True, True, 'handy-pc-tiles-hints-v1'), (True, False, 'handy-pc-hints-v1'),
    (False, False, 'handy-hints-v1')])
def test_windows_reciprocal_hints_once_per_pinned_desktop(synthetic, monkeypatch, split, tiles, selected):
    from windows import device_profiles as profiles

    host = synthetic[0]
    peer = scoped(synthetic, pc_pairing.Access(control=True))
    assert not (host.data / 'device-hints.json').exists()
    assert not (peer.data / 'device-hints.json').exists()
    seen = record_requests(host, monkeypatch)
    desk = Desktop(peer, ack_on_paint=True, split=split, dict_tiles=tiles, device_hints=True)
    with running(desk, dict(configuration('office'), device_kind='forged')):
        assert peer.sock.selected_alpn_protocol() == selected
        assert desk.dict_tiles == tiles and desk.split_input == split
        if split:
            assert peer.input_peer.sock.selected_alpn_protocol() == 'handy-pc-v4'
        wait_for(lambda: profiles.kind_for(host.data, 'pc:' + peer.public_id) == 'laptop')
        wait_for(lambda: profiles.kind_for(peer.data, 'host:' + peer.fingerprint) == 'tower')
        desk.send(dict(configuration(), device_kind='forged'))
        wait_for(lambda: sum(v['type'] == 'config' for _, v in seen) == 2)
        assert [(v['type'], v['device_kind']) for _, v in seen if 'device_kind' in v] == [('config', 'laptop')]
    assert 'laptop' not in (host.data / 'office.log').read_text()
    assert not desk.receiver.supports('clipboard-v1')


@pytest.mark.parametrize('protocol,expected,kind', [
    ('handy-pc-tiles-v1', 'handy-pc-tiles-v1', 'mac'), ('handy-pc-v4', 'handy-pc-v4', 'mac'),
    ('handy-spatial-v1', None, 'mac'), ('handy-pc-hints-v1', 'handy-pc-hints-v1', 'air'),
    ('handy-hints-v1', 'handy-hints-v1', 'air')])
def test_windows_negotiates_with_mac_hosts_with_or_without_hints(synthetic, monkeypatch, protocol, expected, kind):
    from windows import device_profiles as profiles

    host = synthetic[0]
    host._context.set_alpn_protocols([protocol])
    peer = scoped(synthetic, pc_pairing.Access())
    seen = record_requests(host, monkeypatch)
    messages, write = [], host._write

    async def mac_receiver(writer, lock, typ, value, **kwargs):
        if typ == b'J' and value['type'] in ('hello', 'ready'):
            messages.append(set(value))
            if value['type'] == 'ready':
                value = dict(value, platform='macos')
                if 'device_kind' in value:
                    value['device_kind'] = 'air'
        return await write(writer, lock, typ, value, **kwargs)

    monkeypatch.setattr(host, '_write', mac_receiver)
    desk = Desktop(peer, ack_on_paint=True, device_hints=True)
    with running(desk, dict(configuration('office'), device_kind='forged')):
        assert peer.sock.selected_alpn_protocol() == expected
        assert any('device_kind' in v for _, v in seen) == (kind == 'air')
        shape = {'type', 'width', 'height', 'tile', 'fps_limit', 'codec', 'platform', 'capabilities'}
        if kind == 'air':
            shape.add('device_kind')
        else:
            assert not (host.data / 'device-hints.json').exists()
        assert messages == [{'type', 'host', 'nonce'}, shape]
        wait_for(lambda: profiles.kind_for(peer.data, 'host:' + peer.fingerprint) == kind)


def test_refused_view_creates_no_metadata(synthetic):
    peer = scoped(synthetic, pc_pairing.Access(view=False, files=True))
    with pytest.raises(AuthorizationRequired):
        Desktop(peer, device_hints=True).run(configuration('office'))
    assert not (peer.data / 'device-hints.json').exists()
    assert not (synthetic[0].data / 'device-hints.json').exists()
    assert not synthetic[3] and not synthetic[4]


def _tls(host, protocol, *fallbacks):
    context = ssl.create_default_context(cafile=str(host.data / 'credentials' / 'cert.pem'))
    context.check_hostname = False
    context.set_alpn_protocols([protocol, *fallbacks])
    sock = context.wrap_socket(socket.create_connection(('127.0.0.1', host.port), timeout=3),
                               server_hostname='localhost')
    if sock.selected_alpn_protocol() != protocol:
        sock.close()
        pytest.fail('requested device hint protocol was not negotiated')
    return sock


@pytest.mark.parametrize('alpn,pc,kind', [
    ('handy-mobile-60-hints-v1', False, 'fold'), ('handy-mobile-regions-hints-v1', False, 'android'),
    ('handy-hints-v1', False, 'droidpad'), ('handy-pc-hints-v1', True, 'droidpad'),
    ('handy-hints-v1', True, 'fold')])
def test_mobile_display_and_controller_preserve_auth_and_roles(synthetic, alpn, pc, kind):
    from windows import device_profiles as profiles

    host, _, authenticate, captures, *_ = synthetic
    controller = alpn == 'handy-hints-v1'
    codec = 'adaptive-v3' if controller else 'adaptive-v4'
    peer = scoped(synthetic, pc_pairing.Access(control=True)) if pc else None
    with _tls(host, alpn) as sock:
        if pc:
            hello = until(sock, 'hello')
            assert set(hello) == {'type', 'host', 'nonce'}
            send(sock, pc_pairing.proof(pc_pairing.identity(peer.data), hello['host'], hello['nonce'], codec))
            identity = 'pc:' + peer.public_id
        else:
            authenticate(sock, {'codec': codec})
            identity = 'mobile:' + hashlib.sha256((host.data / 'client.der').read_bytes()).hexdigest()
        config = configured(device_kind=kind)
        if not controller:
            config.update(role='display', display=True, input=True)
            if not pc:
                config.update(timing='ping-v1', tile_codec='dict-v1')
        send(sock, config)
        ready = until(sock, 'ready')
        assert ready['device_kind'] == 'tower' and ready['codec'] == codec
        assert ('platform' in ready) == pc and ('capabilities' in ready) == pc
        wait_for(lambda: profiles.kind_for(host.data, identity) == kind)
        if controller:
            assert not captures
        else:
            split, = host._split_sessions.values()
            assert split.view.mobile_60 == ('-60-' in alpn)
            assert split.view.spatial == (not pc)


@pytest.mark.parametrize('alpn,kind', [('handy-mobile-60-v1', 'fold'), ('handy-mobile-60-hints-v1', {})])
def test_unnegotiated_or_unrecognized_hints_are_not_persisted(synthetic, alpn, kind):
    host, _, authenticate, *_ = synthetic
    with _tls(host, alpn) as sock:
        authenticate(sock, {'codec': 'adaptive-v4'})
        send(sock, configured(role='display', display=True, input=False, device_kind=kind))
        if alpn == 'handy-mobile-60-v1':
            assert until(sock, 'error')['code'] < 0
        else:
            assert until(sock, 'ready')['device_kind'] == 'tower'
        assert not (host.data / 'device-hints.json').exists()


@pytest.mark.parametrize('alpn,codec', [
    ('handy-pc-hints-v1', 'input-v1'), ('handy-pc-tiles-hints-v1', 'files-v2'),
    ('handy-pc-hints-v1', 'clipboard-v1'), ('handy-hints-v1', 'pair'),
    ('handy-mobile-60-hints-v1', 'adaptive-v4'), ('handy-hints-v1', 'adaptive-v4'),
    ('handy-mobile-edit-hints-v1', 'adaptive-v3'), ('handy-spatial-hints-v1', 'adaptive-v3')])
def test_extended_alpn_cannot_select_another_channel_or_auth_scheme(synthetic, alpn, codec):
    host = synthetic[0]
    peer = scoped(synthetic, pc_pairing.Access(control=True, files=True, clipboard=True))
    with _tls(host, alpn) as sock:
        hello = until(sock, 'hello')
        proof = pc_pairing.proof(pc_pairing.identity(peer.data), hello['host'], hello['nonce'], codec,
                                 session='b' * 43 if codec == 'input-v1' else None)
        send(sock, proof)
        assert until(sock, 'error')['code'] < 0
    assert not host.pc_pairs.reviews() and not synthetic[3] and not synthetic[4]
    assert not (host.data / 'device-hints.json').exists()


def test_mobile_revocation_does_not_store_previously_valid_client_hint(synthetic):
    host, _, authenticate, captures, inputs, paired, _ = synthetic
    paired(False)
    with _tls(host, 'handy-hints-v1') as sock:
        authenticate(sock, {'codec': 'adaptive-v3'})
        assert until(sock, 'error')['code'] == -2
    assert not captures and not inputs
    assert not (host.data / 'device-hints.json').exists()


@pytest.mark.parametrize('offers', [
    ('handy-mobile-edit-hints-v1', 'handy-mobile-edit-v1', 'handy-spatial-v1'),
    ('handy-spatial-hints-v1', 'handy-spatial-v1')])
def test_mobile_v3_hints_preserve_compact_display(synthetic, offers):
    host, _, authenticate, *_ = synthetic
    with _tls(host, *offers) as screen:
        authenticate(screen, {'codec': 'adaptive-v3'})
        send(screen, configured(role='display', display=True, video=True, strategy='auto',
                                video_scale='compact', device_kind='droidpad'))
        _, response = receive(screen)
        assert response['type'] == 'ready' and response['device_kind'] == 'tower'
        assert until(screen, 'state')['display']
        assert 'video_scale=compact' in (host.data / 'office.log').read_text()


@pytest.mark.parametrize('hints', [True, False])
def test_mobile_v3_controller_keeps_bound_output_with_device_hints(synthetic, hints):
    from tests.test_mobile_paste import upload
    from tests.test_mobile_sync import edit_socket, packet

    host, _, authenticate, captures, inputs, *_ = synthetic
    offers = (['handy-mobile-edit-hints-v1'] if hints else []) + ['handy-mobile-edit-v1']
    with _tls(host, *offers) as control:
        authenticate(control, {'codec': 'adaptive-v3'})
        send(control, configured(device_kind='android') if hints else configured())
        assert until(control, 'ready').get('device_kind') == ('tower' if hints else None)
        assert not until(control, 'state')['display']
        wait_for(lambda: inputs)
        nonce, = host._mobile_sessions
        inputs[0].output = lambda *args: 'typed'
        with edit_socket(synthetic, nonce, 'mobile-output-v1') as output:
            assert packet(output, 'output') == {'type': 'output'}
            assert upload(output, b'example')['result'] == 'typed'
        assert not captures


@pytest.mark.parametrize('protocol', ['handy-hints-v1', 'handy-mobile-60-hints-v1', 'handy-mobile-edit-v1',
                                      'handy-mobile-edit-hints-v1', 'handy-spatial-hints-v1'])
def test_mobile_revocation_while_waiting_for_first_config(synthetic, protocol, monkeypatch):
    host, _, authenticate, captures, inputs, paired, _ = synthetic
    waiting, original = threading.Event(), host._read
    reads = 0

    async def observe(reader):
        nonlocal reads
        reads += 1
        if reads == 2:
            waiting.set()  # The first signed proof was accepted. No config bytes have arrived.
        return await original(reader)

    monkeypatch.setattr(host, '_read', observe)
    with _tls(host, protocol) as sock:
        v4 = '-60-' in protocol
        authenticate(sock, {'codec': 'adaptive-v4' if v4 else 'adaptive-v3'})
        assert waiting.wait(2)
        paired(False)
        request = configured(role='display', display=True, input=False) if v4 else configured()
        if 'spatial' in protocol:
            request.update(role='display', display=True, video=True, strategy='auto', video_scale='compact')
        if 'hints' in protocol:
            request['device_kind'] = 'android'
        send(sock, request)
        _, response = receive(sock)
        assert response['type'] == 'error' and response['code'] == -4
        assert 'device_kind' not in response
    assert not host._collaborators and not captures and not inputs
    assert not (host.data / 'device-hints.json').exists()


@pytest.mark.parametrize('block_host', [True, False])
def test_slow_hint_disk_keeps_input_and_media_flowing(synthetic, monkeypatch, block_host):
    from windows import device_profiles as profiles

    peer = scoped(synthetic, pc_pairing.Access(control=True))
    desk = Desktop(peer, ack_on_paint=True, device_hints=True)
    blocked, release = threading.Event(), threading.Event()
    write = pc_pairing.write_map
    writers = {}
    location = synthetic[0].data if block_host else peer.data

    def slow_write(path, records):
        if path.name == 'device-hints.json':
            writers[path.parent] = threading.current_thread()
        if path == location / 'device-hints.json':
            blocked.set()
            release.wait(5)
        write(path, records)

    monkeypatch.setattr(pc_pairing, 'write_map', slow_write)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            assert blocked.wait(3)
            wait_for(lambda: desk.split_input and not desk.frames.empty(), seconds=2)
            assert desk.presented(desk.frames.get_nowait()[0])
            assert desk.send_actions([dict(type='key', code=65, down=True), dict(type='key', code=65, down=False)])
            wait_for(lambda: synthetic[4] and len(synthetic[4][0].events) == 2)
            assert not task.done()
            release.set()
            wait_for(lambda: profiles.kind_for(peer.data, 'host:' + peer.fingerprint) == 'tower')
            wait_for(lambda: profiles.kind_for(synthetic[0].data, 'pc:' + peer.public_id) == 'laptop')
            assert writers[peer.data].daemon
            if block_host:
                assert writers[peer.data] is writers[synthetic[0].data]
        finally:
            release.set()
            peer.cancel()


def test_slow_disk_coalesces_multiple_peers_and_directories_in_one_bounded_writer(tmp_path, monkeypatch):
    from windows import device_profiles as profiles

    blocked, release = threading.Event(), threading.Event()
    writes = []
    save = pc_pairing.write_map
    first, second = tmp_path / 'first', tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    pin = '2' * 64

    def slow_disk(path, records):
        writes.append((threading.current_thread(), path.parent, dict(records)))
        if len(writes) == 1:
            blocked.set()
            release.wait(8)
        save(path, records)

    monkeypatch.setattr(pc_pairing, 'write_map', slow_disk)
    monkeypatch.setattr(profiles, '_MAX_PENDING', 4)
    try:
        profiles.remember_host(first, pin, 'windows', 'laptop', background=True)
        assert blocked.wait(2)
        assert writes[0][0].daemon
        for i in range(8):
            profiles.remember(first, f'pc:{i:064x}', 'tower', background=True)
        for _ in range(500):
            profiles.remember_host(first, pin, 'windows', 'laptop', background=True)
            profiles.remember_host(second, pin, 'macos', 'air', background=True)
            profiles.remember(first, 'pc:' + pin, 'droidpad', background=True)
        profiles.remember_host(second, pin, 'macos', 'neo', background=True)
        profiles.remember_host(second, pin, 'macos', background=True)
        profiles.remember(first, 'pc:' + pin, 'fold', background=True)
        assert len(writes) == 1 and len(profiles._pending) == 4
        assert not profiles._idle.is_set()
    finally:
        release.set()
    assert profiles._idle.wait(3)
    assert len({writer for writer, _, _ in writes}) == 1
    worker = writes[0][0]
    worker.join(2)
    assert not worker.is_alive()
    assert profiles.kind_for(first, 'host:' + pin) == 'laptop'
    assert profiles.kind_for(second, 'host:' + pin) == 'neo'
    assert profiles.kind_for(first, 'pc:' + pin) == 'fold'
    assert profiles.kind_for(first, f'pc:{0:064x}') == 'unknown'
    assert profiles.kind_for(first, f'pc:{7:064x}') == 'tower'
    assert all('air' not in records.values() and 'droidpad' not in records.values() for _, _, records in writes)


def test_start_failure_drops_optional_writes_and_the_next_connection_can_retry(tmp_path, monkeypatch):
    from windows import device_profiles as profiles

    key = 'mobile:' + '3' * 64

    def fail_start(thread):
        raise RuntimeError('thread quota')

    with monkeypatch.context() as limited:
        limited.setattr(threading.Thread, 'start', fail_start)
        profiles.remember(tmp_path, key, 'fold', background=True)
        assert profiles._idle.is_set() and not profiles._pending and not list(tmp_path.iterdir())
    profiles.remember(tmp_path, 'mobile:' + '4' * 64, 'ipad', background=True)
    assert profiles._idle.wait(3)
    assert profiles.kind_for(tmp_path, key) == 'unknown'
    assert profiles.kind_for(tmp_path, 'mobile:' + '4' * 64) == 'ipad'


def test_writer_start_failure_cannot_disconnect_a_pinned_session(synthetic, monkeypatch):
    peer = scoped(synthetic, pc_pairing.Access(control=True))
    start = threading.Thread.start
    failed = []

    def restricted(thread):
        if thread.name == 'Handy device hints':
            failed.append(thread)
            raise RuntimeError('thread quota')
        return start(thread)

    monkeypatch.setattr(threading.Thread, 'start', restricted)
    desk = Desktop(peer, ack_on_paint=True, device_hints=True)
    with running(desk) as task:
        assert len(failed) == 2 and desk.split_input and not task.done()
        assert not (peer.data / 'device-hints.json').exists()
        assert not (synthetic[0].data / 'device-hints.json').exists()


def test_deferred_writes_do_not_recreate_a_closed_profile_directory(tmp_path, monkeypatch):
    from windows import device_profiles as profiles

    blocked, release = threading.Event(), threading.Event()
    save = pc_pairing.write_map

    def slow_disk(path, records):
        blocked.set()
        release.wait(5)
        save(path, records)

    monkeypatch.setattr(pc_pairing, 'write_map', slow_disk)
    key = 'pc:' + '5' * 64
    try:
        profiles.remember(tmp_path, key, 'tower', background=True)
        assert blocked.wait(2)
        with TemporaryDirectory(dir=tmp_path) as temporary:
            profiles.remember(temporary, key, 'laptop', background=True)
    finally:
        release.set()
    assert profiles._idle.wait(3)
    assert not Path(temporary).exists()
    assert profiles.kind_for(tmp_path, key) == 'tower'
