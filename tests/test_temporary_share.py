"""The unified host must isolate a time-limited grant from every remembered one."""
from concurrent.futures import ThreadPoolExecutor
import socket
import time

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import approved, wait_for
from windows import pc_share as share
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration
from windows.pc_pairing import Access, PcPairs


def test_options_are_explicit_and_expire():
    plan = share.plan('10.6.8.2', '10.6.8.3', ' ７ ')
    assert (plan.seconds, plan.scope, plan.selected, plan.firewall) == (420, Access(), None, False)
    assert plan.file_scope == 'off'
    disk = share.plan('10.6.8.2', '10.6.8.3', '103', mode='files', files='read')
    assert disk.scope == Access(view=False, files=True) and disk.seconds == 6180
    assert disk.file_scope == 'read'
    full = share.plan('100.64.0.1','100.64.0.2','1440',mode='control',files='write',
                      selected='01'*32, clipboard=True, firewall=True)
    assert full.scope == Access(control=True, files=True, clipboard=True)
    assert full.seconds == 86400
    assert share.remaining(3661) == '1:01:01' and share.remaining(-9) == '00:00'
    assert share.remaining(60.1) == '01:01'


@pytest.mark.parametrize('minutes', ['', '0', '1441', '-1', '1.5', '1e2', 'NaN', '一分', '5秒', '7 0', True])
def test_rejects_invalid_time_without_rounding(minutes):
    with pytest.raises(ValueError):
        share.plan('10.6.8.2', '10.6.8.3', minutes)


@pytest.mark.parametrize('params', [
    dict(mode='unknown'), dict(mode='files',files='off'), dict(files='home'),
    dict(selected='typo'), dict(clipboard=True), dict(mode='control',files='read',clipboard=True),
    dict(firewall=True), dict(mode='control',files='off',clipboard=True),
])
def test_rejects_unusable_or_unintended_grants(params):
    with pytest.raises(ValueError):
        share.plan('10.6.8.2', '10.6.8.3', '15', **params)


@pytest.mark.parametrize('bind,peer', [
    ('10.6.8.2','10.6.8.2'), ('10.6.8.2','0.0.0.0'), ('10.6.8.2','8.8.8.8'),
    ('localhost','10.6.8.2'), ('10.6.8.2','127.0.0.1'), ('100.64.0.1','10.6.8.2'),
])
def test_no_public_or_wildcard_listener(bind, peer):
    with pytest.raises(ValueError):
        share.plan(bind, peer, '5')


def session(service, scope, *, duration=420, selected=True, files='transfer'):
    previous, *_, data = service
    if selected:
        scoped(service, Access())
        key, = previous.pc_pairs.devices()
    else:
        key = None
    previous.stop()
    listener = share.OneSessionReceiver(
        data, previous.host, previous.host, selected=key, scope=scope, file_scope=files, seconds=duration,
        port=0, capture_factory=previous.capture_factory, input_factory=previous.input_factory)
    setup_display(listener)
    return listener


def client(server):
    return Peer(server.data/'client', server.host, server.port)


def test_expiry_closes_real_socket_and_releases_keys_without_a_tk_tick(service):
    server = session(service, Access(control=True), duration=2)
    try:
        server.reserve_endpoint()
        assert server.deadline is None
        server.start()
        assert time.monotonic() < server.deadline <= time.monotonic() + 2
        desk = Desktop(client(server), ack_on_paint=True)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('office'))
            try:
                seq, _, _ = desk.frames.get(timeout=4)
                assert desk.presented(seq)
                desk.send(dict(type='key', code=65, down=True))
                wait_for(lambda: service[4] and service[4][0].events)
                wait_for(lambda: server.ended.is_set(), 5)
                assert server.reason == 'expired' and server._listener is None
                wait_for(lambda: job.done() and service[4][0].events[-1].get('down') is False)
                with pytest.raises(PermissionError):
                    server.pc_pairs.selected.check()
                with socket.socket() as probe:
                    probe.settimeout(.5)
                    assert probe.connect_ex((server.host, server.port)) != 0
            finally:
                desk.peer.cancel()
    finally:
        server.stop()


def test_new_guest_is_approved_once_and_never_added_to_the_permanent_list(service):
    server = session(service, Access(control=True,files=True), selected=False)
    path = server.pc_pairs.path
    assert not path.exists()
    server.start()
    try:
        pc = approved((server, *service[1:]))
        assert not path.exists() and not PcPairs(server.data).devices()
        pc.listing()
        with pytest.raises(PeerError):
            Peer(server.data/'different',server.host,server.port).prepare(lambda _: None)
        assert not server.pc_pairs.reviews()
        lease = server.pc_pairs.selected
        assert lease and server.counts['paired'] == 1
    finally:
        server.stop()
    assert server.ended.is_set() and not path.exists()
    with pytest.raises(PermissionError):
        lease.check()


def test_file_only_cannot_view_or_upload_and_uses_its_own_expiry(service):
    server = session(service, Access(view=False, files=True), files='folder-read',duration=7200)
    original = server.pc_pairs.path.read_bytes()
    server.start()
    try:
        assert server.deadline > time.monotonic() + 7190
        with pytest.raises(PeerError):
            with client(server).connect('adaptive-v3') as stream:
                stream.send(configuration('office'))
                stream.receive('ready')
        assert not service[3] and not service[4]
        page = client(server).places()
        assert [(r.key, r.writable) for r in page.roots] == [('transfer',False)]
        local = server.data/'client'/'blocked.txt'
        local.write_text('no upload')
        with pytest.raises(PeerError):
            client(server).upload(local, lambda *_:None)
        assert not (server.data/'Transfers'/'blocked.txt').exists()
        assert not server.done and server.pc_pairs.path.read_bytes() == original
        server.pc_pairs.selected.check()
    finally:
        server.stop()


def test_only_selected_signed_key_can_receive_files_and_expiry_does_not_become_upload_access(service):
    server = session(service, Access(files=True), duration=1, files='read')
    server.start()
    try:
        key = server.pc_pairs.selected.public
        ticket = server.file_grants.bind(key, 'files-v2')
        assert ticket.scope == 'device' and not ticket.writable
        old = server.file_grants.bind(key, 'files-v1')
        assert old.scope == 'transfer' and not old.writable
        wait_for(lambda: server.ended.is_set())
        for item in (old, ticket):
            with pytest.raises(PermissionError):
                item.check()
        with pytest.raises(PermissionError):
            server.file_grants.bind(key, 'files-v2')
    finally:
        server.stop()


def test_permanent_revocation_ends_a_waiting_selected_session(service):
    server = session(service, Access(files=True), duration=3600)
    server.start()
    try:
        key = server.pc_pairs.selected.public
        PcPairs(server.data).remove(key.hex())
        wait_for(lambda: server.ended.is_set())
        assert server.reason == 'revoked'
    finally:
        server.stop()


def test_locked_settings_and_single_receiver(tmp_path):
    from windows.host_runtime import HostRuntime
    runtime = HostRuntime(tmp_path/'unused.exe', tmp_path)
    assert hasattr(runtime, 'prepare_temporary')
    token = runtime.reserve_start()
    runtime.request_stop()
    config = share.plan('10.6.8.2','10.6.8.3','23')
    with pytest.raises(RuntimeError, match='取消'):
        runtime.prepare_temporary(token, config)
    assert runtime.office is None and runtime.client is None


def test_regular_receiver_is_replaced_under_the_lifecycle_lock_and_can_be_stopped(service, monkeypatch):
    from windows.host_runtime import HostRuntime
    original, *_, data = service
    runtime = HostRuntime(data/'unused.exe', data)
    runtime.office = original
    runtime.client = object()
    monkeypatch.setattr(runtime, 'probe_local_address', lambda _: None)
    previous_pairs, previous_files = runtime.pc_pairs, runtime.file_grants
    config = share.plan('10.6.8.2', '10.6.8.3', '15', mode='files', files='read')

    def reserve(self):
        assert original._listener is None
        self.host, self.peer, self.port = original.host, original.host, 0
        share.ViewReceiver.reserve_endpoint(self)

    monkeypatch.setattr(share.OneSessionReceiver, 'reserve_endpoint', reserve)
    try:
        current = runtime.prepare_temporary(runtime.reserve_start(), config)
        assert runtime.office is current is runtime.temporary
        assert runtime.client is None and current.seconds == 900
        assert current.file_grants.reviewing is runtime.file_grants.reviewing
        assert current.pc_pairs is not previous_pairs and current.file_grants is not previous_files
        with pytest.raises(RuntimeError, match='临时共享'):
            runtime.start()
        runtime.request_stop()
        assert current.done
    finally:
        runtime.stop()
    assert runtime.office is None and runtime.temporary is None
    assert runtime.pc_pairs is previous_pairs and runtime.file_grants is previous_files
    assert current.ended.is_set() and current._listener is None


def test_invalid_identity_does_not_disconnect_an_existing_receiver(service):
    from windows.host_runtime import HostRuntime
    original, *_, data = service
    runtime = HostRuntime(data/'unused.exe', data)
    runtime.office = original
    config = share.plan('10.6.8.2', '10.6.8.3', '5', selected='99'*32)
    with pytest.raises(PermissionError):
        runtime.prepare_temporary(runtime.reserve_start(), config)
    assert runtime.office is original and original._listener is not None


@pytest.mark.parametrize('cancel', [True, False])
def test_rule_waits_for_consent_before_listening_and_cleans_up(service, monkeypatch, cancel):
    from windows.host_runtime import HostRuntime
    original, *_, data = service
    original.stop()
    runtime = HostRuntime(data/'unused.exe', data)
    config = share.plan('100.64.0.1', '100.64.0.2', '17', firewall=True)
    server, events = [], []

    def reserve(self):
        self.host, self.peer, self.port = original.host, original.host, 0
        share.ViewReceiver.reserve_endpoint(self)
        server.append(self)

    class Rule:
        enforced = False

        def __init__(self, local, peer, seconds):
            assert (local, peer, seconds) == (config.bind, config.peer, 1020)
            assert server[0]._reservation and server[0].deadline is None

        def poll(self, active):
            if not active:
                assert server[0]._listener is None and server[0]._reservation is None
                events.append('cleaned')
                return True, '已清除'
            if not self.enforced:
                assert server[0]._listener is None and server[0].deadline is None
                if cancel:
                    runtime.request_stop()
                self.enforced = True
            return False, '已放行'

    monkeypatch.setattr(share.OneSessionReceiver, 'reserve_endpoint', reserve)
    monkeypatch.setattr(share, 'TemporaryRule', Rule)
    try:
        if cancel:
            with pytest.raises(RuntimeError, match='取消'):
                runtime.prepare_temporary(runtime.reserve_start(), config)
            assert runtime.office is None and server[0].deadline is None
        else:
            current = runtime.prepare_temporary(runtime.reserve_start(), config)
            assert current.deadline > time.monotonic() + 1010
            assert current._listener is not None
    finally:
        runtime.stop()
    assert events == ['cleaned']


def test_no_clipboard_file_bypass():
    for files in ('off','transfer','folder-read','read'):
        with pytest.raises(ValueError):
            share.plan('10.6.8.2', '10.6.8.3', '1', mode='control', files=files, clipboard=True)


def test_prefill_needs_fresh_direct_authenticated_record(tmp_path):
    from windows import device_directory as directory, device_names as names, pc_pairing
    key = '22'*32
    def setup(seen, ip, *, node='a'*64):
        with names._store(tmp_path, write=True) as db:
            db.execute('REPLACE INTO links(identity,node,ip,seen) VALUES(?,?,?,?)',
                       ('pc:'+key, node, ip, seen))

    now = directory.now_ms()
    assert not directory.last_controller_address(tmp_path, key)
    setup(now, '10.1.1.2')
    assert not directory.last_controller_address(tmp_path, key)
    pc_pairing.write_map(tmp_path/'pc-authorized.json', {key: {'name': 'test'}})
    assert directory.last_controller_address(tmp_path, key) == '10.1.1.2'
    assert not directory.last_controller_address(tmp_path, '33'*32)
    for seen, ip in ((now-8*86400*1000,'10.1.1.2'),(now+86400000,'10.1.1.2'),(now,'8.8.8.8')):
        setup(seen, ip)
        assert not directory.last_controller_address(tmp_path, key)
    setup(now, '10.1.1.2', node=None)
    assert not directory.last_controller_address(tmp_path, key)
    setup(now, '100.64.0.51')
    assert directory.last_controller_address(tmp_path, key) == '100.64.0.51'
    PcPairs(tmp_path).remove(key)
    assert not directory.last_controller_address(tmp_path, key)


def test_pending_guest_cannot_be_accepted_after_stopping(service):
    server = session(service, Access(), selected=False)
    server.start()
    try:
        with ThreadPoolExecutor(1) as pool:
            guest = client(server)
            job = pool.submit(guest.prepare, lambda _:None)
            wait_for(lambda: server.pc_pairs.reviews())
            item, = server.pc_pairs.reviews()
            server.stop()
            assert not server.pc_pairs.decide(item['id'], True)
            assert not server.pc_pairs.reviews() and not server.pc_pairs.selected
            with pytest.raises(PeerError):
                job.result(5)
    finally:
        server.stop()


def test_new_guest_uses_only_explicit_temporary_access_then_desktop_close_ends_every_channel(service, monkeypatch):
    from windows import pc_clipboard
    import threading
    server = session(service, Access(control=True, files=True, clipboard=True), files='write', selected=False)
    contents = {False:'测试', True:'abc'}

    def fake_clipboard(data=None):
        here = threading.current_thread() is threading.main_thread()
        if data is not None:
            contents[here] = data
        return contents[here]

    monkeypatch.setattr(pc_clipboard, 'clipboard', fake_clipboard)
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 10)
    server.start()
    try:
        guest = approved((server, *service[1:]))
        desk = Desktop(guest, ack_on_paint=True)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('office'))
            try:
                seq, _, _ = desk.frames.get(timeout=4)
                assert desk.presented(seq)
                assert desk.receiver.supports('clipboard-v1')
                assert not desk.receiver.supports('display-mode')
                assert guest.temporary and not guest.book.exists()
                with pytest.raises(PeerError):
                    pc_clipboard.exchange(client(server), False, lambda *_: None)
                pc_clipboard.exchange(guest.visit.borrow(), False, lambda *_: None)
                assert contents[True] == '测试'
                contents[True] = '新文字'
                pc_clipboard.exchange(guest.visit.borrow(), True, lambda *_: None)
                assert contents[False] == '新文字'
                lease = server.file_grants.bind(server.pc_pairs.selected.public, 'files-v2')
                assert lease.writable
                guest.cancel()
                wait_for(lambda: job.done() and server.ended.is_set(), 5)
                assert server.reason == 'disconnected'
                with pytest.raises(PermissionError):
                    lease.check()
                assert not server.pc_pairs.devices()
            finally:
                guest.cancel()
    finally:
        server.stop()


@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('case', ['read', 'files', 'extra_field', 'revoked', 'view_only', 'no_clipboard'])
def test_temporary_text_reader_matches_desktop_grant(service, monkeypatch, selected, case):
    """A-060. Temporary approval, real split TLS, synthetic clipboard only."""
    from windows import pc_clipboard

    granted = case not in ('view_only', 'no_clipboard')
    scope = Access(control=case != 'view_only', files=granted, clipboard=granted)
    server = session(service, scope, selected=selected, files='write' if granted else 'off')
    calls = []

    def guarded(*, text_guard):
        text_guard()
        calls.append('read')
        if case == 'files':
            raise ValueError('mixed file clipboard')
        if case == 'revoked':
            server.finish('revoked')
            text_guard()
            pytest.fail('old authorization survived revocation')
        return '  合成文字\n🙂  '

    monkeypatch.setattr(pc_clipboard, 'clipboard', guarded)
    server.start()
    try:
        guest = client(server) if selected else approved((server, *service[1:]))
        desk = Desktop(guest, ack_on_paint=True)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('office'))
            try:
                seq, _, _ = desk.frames.get(timeout=5)
                assert desk.presented(seq)
                assert desk.receiver.supports('clipboard-text-read-v1') is granted
                assert desk.receiver.supports('clipboard-v1') is granted
                child = client(server) if selected else guest.visit.borrow()
                if not granted:
                    with pytest.raises(PeerError):
                        child.connect('clipboard-v1')
                else:
                    with child.connect('clipboard-v1') as link:
                        if case == 'extra_field':
                            link.send(dict(type='get_text', path='ignored'))
                        else:
                            link.send(dict(type='get_text'))
                        if case == 'read':
                            assert link.receive('text') == dict(type='text', text='  合成文字\n🙂  ')
                        else:
                            with pytest.raises((PeerError, OSError)):
                                link.receive('text')
                assert calls == (['read'] if case in ('read', 'files', 'revoked') else [])
                if case != 'revoked':
                    assert not job.done() and not server.done
                assert selected or not server.pc_pairs.path.exists()
            finally:
                guest.cancel()
    finally:
        server.stop()


def test_temporary_text_read_requires_original_clipboard_channel(service):
    from types import SimpleNamespace
    server = session(service, Access(control=True, files=True, clipboard=True), files='write')
    try:
        note = dict(type='get_text')
        for name in ('display', 'ordinary', 'names', 'input', 'files', ''):
            assert not server.allows(note, reader=SimpleNamespace(_handy_channel=name))
        assert not server.allows(note)
        reader = SimpleNamespace(_handy_channel='clipboard')
        assert server.allows(note, reader=reader)
        assert not server.allows(dict(note, extra=True), reader=reader)
    finally:
        server.stop()


def test_lost_firewall_verification_closes_listener_and_cleans_up(service):
    server = session(service, Access())
    class Lost:
        enforced = True
        def poll(self, active):
            if active:
                raise OSError('unavailable')
            return True, '已清理'
    server.rule = Lost()
    try:
        server.start()
        wait_for(lambda: server.ended.is_set(), 2)
        assert server.reason == 'rule' and server._listener is None and server.rule is None
    finally:
        server.stop()


def test_mistyped_local_address_keeps_regular_receiver_and_autostart(service, monkeypatch):
    from windows.host_runtime import HostRuntime
    from unittest.mock import Mock
    regular, *_, data = service
    runtime = HostRuntime(data/'unused.exe', data)
    runtime.office = regular
    runtime.probe_local_address('127.0.0.1')  # temporary port, no listen()
    pause = Mock()
    monkeypatch.setattr(runtime, 'probe_local_address', Mock(side_effect=OSError('invalid local interface')))
    with pytest.raises(OSError):
        runtime.prepare_temporary(runtime.reserve_start(), share.plan('10.1.0.2', '10.1.0.3', '10'), pause=pause)
    pause.assert_not_called()
    assert regular is runtime.office and regular._listener is not None


def test_expiry_during_upload_does_not_publish_or_leave_a_partial_file(service):
    server = session(service, Access(view=False,files=True), duration=2)
    try:
        server.start()
        with client(server).connect('files-v1') as channel:
            channel.send(dict(type='upload',name='partial.bin',size=12))
            channel.receive('accept')
            channel.sock.sendall((6).to_bytes(4,'big') + b'123456')
            wait_for(lambda: server.ended.is_set(), 5)
            assert server.reason == 'expired'
            with pytest.raises(PeerError):
                channel.receive('saved')
        assert list((server.data/'Transfers').iterdir()) == []
        assert not service[3] and not service[4]
    finally:
        server.stop()


def test_expiry_is_not_reported_as_a_remote_disconnect_when_the_last_packet_arrives_late(service):
    server = session(service, Access())
    try:
        server.deadline = time.monotonic() - .1
        server._log('session_closed')
        assert server.reason == 'expired'
    finally:
        server.stop()
