"""A-048. Synthetic, loopback-only desktop approval with one scratch volume."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import time
from unittest.mock import Mock

import pytest

from tests.test_office_server import receive, send, service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_guest_approval import signed_request
from tests.test_pc_remote import wait_for
from windows import device_profiles, file_grants, file_permissions, file_transfer, pc_pairing, pc_ui
from windows.host import Companion
from windows.host_runtime import HostRuntime
from windows.pc_client import AuthorizationRequired, Peer, PeerError, SessionBusy
from windows.pc_desktop import Desktop, configuration

ALL = pc_pairing.Access(control=True, files=True, clipboard=True)
CONTROL = pc_pairing.Access(control=True)
VIEW = pc_pairing.Access()


@pytest.fixture
def runtime(service, monkeypatch):
    server, *_, data = service
    assert server.host == '127.0.0.1'
    volume = data / 'sample'
    volume.mkdir()
    (volume / 'fixture.txt').write_bytes(b'fixture')
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    monkeypatch.setattr(pc_pairing, 'windows_name', lambda: 'Test')
    monkeypatch.setattr(device_profiles, 'warm_up', lambda: None)
    monkeypatch.setattr(device_profiles, 'local_kind', lambda: 'laptop')
    setup_display(server)
    server.readonly_display_factory = server.display_factory
    host = HostRuntime(data / 'not-used.exe', data)
    host.office = server
    server.file_grants = host.file_grants
    return host


def computer(runtime, directory='desk'):
    server = runtime.office
    return Peer(runtime.data / directory, server.host, server.port)


@contextmanager
def review(runtime, peer=None):
    pairs = runtime.office.pc_pairs
    client = peer or computer(runtime)
    with ThreadPoolExecutor(1) as workers:
        pending = workers.submit(client.prepare, lambda _: None, True)
        try:
            wait_for(lambda: pairs.reviews() or pending.done())
            if pending.done():
                pending.result()
                pytest.fail('Expected an explicit local review')
            item, = pairs.reviews()
            token = item['id']
            previous = pairs.review_access(token)
            if previous and previous.files:
                pairs.review_files(token, runtime.file_grants)
            yield client, token, previous, pending
        finally:
            if not pending.done():
                client.cancel()
    wait_for(lambda: not pairs.pending)


def approve(runtime, access=ALL, *, temporary=False, peer=None, file_mode='write'):
    with review(runtime, peer) as (client, token, _, pending):
        assert runtime.approve_request(token, access=access, temporary=temporary, file_mode=file_mode)
        pending.result(3)
        assert client.temporary is temporary
        return client


def places(client):
    client.prepare(lambda _: pytest.fail('Unexpected second approval'))
    return {item.key: item.writable for item in client.places().roots}


def desktop(runtime, client):
    client.prepare(lambda _: pytest.fail('Unexpected second approval'))
    with client.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        ready = channel.receive('ready')
        channel.receive('state')
        channel.send(dict(type='stop'))
    wait_for(lambda: not runtime.office._collaborators)
    return set(ready['capabilities'])


def restart(runtime):
    server = runtime.office
    server.stop()
    server.pc_pairs = pc_pairing.PcPairs(runtime.data)
    runtime.file_grants = server.file_grants = file_grants.RememberedGrants(runtime.data)
    runtime.pc_pairs = runtime.file_grants.pc_pairs
    server.start()


def test_files_first_one_owner_review_reconnect_and_restart(runtime, service):
    with review(runtime) as (client, token, previous, pending):
        assert not previous and not client.book.exists()
        assert not runtime.pc_pairs.devices() and not runtime.file_grants.entries()
        assert not runtime.office.pc_pairs.decide('pc-unknown', True, access=ALL)
        assert runtime.approve_request(token, access=ALL)
        pending.result(3)
    expected = {'V': True, 'transfer': True}
    assert places(client) == expected
    assert not service[3] and not service[4]
    assert {'input', 'files-v2', 'clipboard-v1'} <= desktop(runtime, computer(runtime))
    restart(runtime)
    assert places(computer(runtime)) == expected
    assert {'input', 'files-v2', 'clipboard-v1'} <= desktop(runtime, computer(runtime))
    assert not runtime.office.pc_pairs.reviews()


def test_full_host_does_not_apply_defaults_before_local_review(runtime):
    peer = computer(runtime)
    pairs = runtime.office.pc_pairs
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(peer.prepare, lambda _: None)
        wait_for(pairs.reviews)
        item, = pairs.reviews()
        assert not runtime.approve_request(item['id'], access=ALL)
        with pytest.raises(PeerError):
            result.result(3)
    assert not peer.book.exists() and not pairs.devices() and not runtime.file_grants.entries()


def test_explicit_read_only_reapproval_revoke_remove_and_restart(runtime):
    client = approve(runtime)
    device, = [item for item in file_grants.paired_devices(runtime) if item.lease]
    file_grants.authorize_device(runtime, device, writable=False, seconds=None)
    original = (runtime.data / file_permissions.NAME).read_bytes()
    approve(runtime, peer=client)
    assert original == (runtime.data / file_permissions.NAME).read_bytes()
    restart(runtime)
    client = computer(runtime)
    assert places(client) == {'V': False, 'transfer': False}
    ticket = runtime.file_grants.bind(device.cert, 'files-v2')
    runtime.file_grants.revoke(device.cert)
    with pytest.raises(PermissionError):
        ticket.check(refresh=True)
    restart(runtime)
    client = computer(runtime)
    assert places(client) == {'transfer': True}
    approve(runtime, peer=client)
    assert places(client) == {'transfer': True}
    runtime.pc_pairs.update_access(device.cert.hex(), CONTROL, expected=ALL)
    with pytest.raises(AuthorizationRequired, match='文件传输'):
        client.places()
    assert not {'files-v2', 'clipboard-v1'} & desktop(runtime, computer(runtime))
    assert not runtime.office.pc_pairs.reviews()
    runtime.pc_pairs.remove(device.cert.hex())
    restart(runtime)
    with pytest.raises(AuthorizationRequired):
        computer(runtime).places()
    assert not runtime.pc_pairs.devices() and not runtime.file_grants.entries()


@pytest.mark.parametrize('access', [VIEW, CONTROL, pc_pairing.Access(files=True),
                                    pc_pairing.Access(view=False, files=True)])
def test_restricted_approval_never_implies_full_disk_or_clipboard(runtime, access):
    client = approve(runtime, access)
    public = bytes.fromhex(client.public_id)
    restart(runtime)
    assert runtime.pc_pairs.require(public) == access
    assert not runtime.file_grants.entries()
    if access.files:
        assert places(computer(runtime)) == {'transfer': True}
    else:
        with pytest.raises(AuthorizationRequired, match='文件传输'):
            computer(runtime).places()
    with review(runtime, computer(runtime)) as (_, token, old, pending):
        assert old == access
        assert not runtime.approve_request(token, access=ALL)
        with pytest.raises(PeerError):
            pending.result(3)
    assert runtime.pc_pairs.require(public) == access


@pytest.mark.parametrize('mode,grants', [('read', {'V': False, 'transfer': False}),
                                          ('transfer', {'transfer': True})])
def test_first_review_can_select_read_only_or_transfer_folder(runtime, mode, grants):
    client = approve(runtime, file_mode=mode)
    assert places(client) == grants
    restart(runtime)
    client = approve(runtime, peer=computer(runtime))
    assert places(client) == grants


def test_approval_invalidated_by_new_file_limit(runtime):
    client = approve(runtime)
    with review(runtime, client) as (_, token, _, pending):
        runtime.file_grants.revoke(bytes.fromhex(client.public_id))
        assert not runtime.approve_request(token, access=ALL)
        with pytest.raises(PeerError):
            pending.result(3)
    assert places(computer(runtime)) == {'transfer': True}


@pytest.mark.parametrize('change', ['review', 'settings'])
def test_narrow_clipboard_preserves_timed_read_only_without_extending(runtime, change):
    client = approve(runtime)
    device, = [item for item in file_grants.paired_devices(runtime) if item.lease]
    file_grants.authorize_device(runtime, device, writable=False, seconds=900)
    _, grant, _ = runtime.file_grants.entries()[0]
    assert places(client) == {'V': False, 'transfer': False}
    narrowed = pc_pairing.Access(control=True, files=True)
    if change == 'review':
        approve(runtime, narrowed, peer=client)
    else:
        runtime.pc_pairs.update_access(client.public_id, narrowed, expected=ALL)
    assert places(client) == {'V': False, 'transfer': False}
    assert runtime.file_grants.entries()[0][1].deadline == grant.deadline
    with pytest.raises(PermissionError):
        device.lease.check()
    runtime.pc_pairs.update_access(client.public_id, CONTROL, expected=narrowed)
    runtime.pc_pairs.update_access(client.public_id, narrowed, expected=CONTROL)
    assert places(client) == {'transfer': True}


@pytest.mark.parametrize('fail', ['policy', 'pairing'])
def test_failed_approval_cannot_leave_a_trusted_key_or_disk_grant(runtime, monkeypatch, fail):
    with review(runtime) as (client, token, _, pending):
        with monkeypatch.context() as m:
            failure = Mock(side_effect=OSError('synthetic write error'))
            if fail == 'policy':
                m.setattr(file_permissions, 'write', failure)
            else:
                m.setattr(pc_pairing, 'write_map', failure)
            with pytest.raises(OSError):
                runtime.approve_request(token, access=ALL)
        with pytest.raises(PeerError):
            pending.result(3)
    assert not client.book.exists() and not runtime.pc_pairs.devices()
    assert not file_permissions.read(runtime.data) and not runtime.file_grants.entries()


def test_old_name_only_pair_keeps_actual_host_scope_until_owner_changes_it(runtime):
    peer = computer(runtime)
    public = pc_pairing.public_id(pc_pairing.identity(peer.data))
    pc_pairing.write_map(peer.book, {peer.address: runtime.office._host_hash})
    keys = {public: dict(name='Desk'), 'b'*64: dict(name='Modern', clipboard=False),
            'c'*64: dict(name='Modern', clipboard=True),
            'restricted-v1:' + 'd'*64: dict(name='View', **vars(VIEW)),
            'restricted-v1:' + 'e'*64: dict(name='Control', **vars(CONTROL)),
            'e'*64: dict(name='Desk')}
    pc_pairing.write_map(runtime.pc_pairs.path, keys)
    assert not runtime.file_grants.entries()  # Inspection / discovery cannot migrate.
    assert not runtime.pc_pairs.devices()[public]['clipboard']
    restart(runtime)
    assert places(computer(runtime)) == {'transfer': True}
    assert 'clipboard-v1' not in desktop(runtime, computer(runtime))
    assert runtime.pc_pairs.require(bytes.fromhex('d'*64)) == VIEW
    assert runtime.pc_pairs.require(bytes.fromhex('e'*64)) == CONTROL
    assert runtime.pc_pairs.require(bytes.fromhex('b'*64)) == pc_pairing.Access(control=True, files=True)
    assert not runtime.file_grants.entries()
    assert pc_pairing.read_map(runtime.pc_pairs.path) == keys
    device, = [device for device in file_grants.paired_devices(runtime) if device.cert == bytes.fromhex(public)]
    file_grants.authorize_device(runtime, device, writable=False, seconds=None)
    restart(runtime)
    assert places(computer(runtime)) == {'V': False, 'transfer': False}
    assert 'clipboard-v1' not in desktop(runtime, computer(runtime))
    runtime.file_grants.revoke()
    restart(runtime)
    assert places(computer(runtime)) == {'transfer': True}


def test_full_host_startup_cannot_invent_disk_or_clipboard_grants(runtime, monkeypatch):
    from windows import office_server

    runtime.office.stop()
    runtime.office = None
    monkeypatch.setattr(office_server.OfficeReceiver, 'start', lambda _: None)
    key = 'c' * 64
    pc_pairing.write_map(runtime.pc_pairs.path, {key: dict(name='Legacy')})
    runtime._start_office()
    assert runtime.office.pc_pairs.require(bytes.fromhex(key)) == pc_pairing.Access(control=True, files=True)
    assert runtime.file_grants.bind(bytes.fromhex(key), 'files-v2').scope == 'transfer'
    assert not (runtime.data / file_permissions.NAME).exists()
    runtime.file_grants.revoke()
    runtime.stop()
    runtime._start_office()
    assert runtime.file_grants.bind(bytes.fromhex(key), 'files-v2').scope == 'transfer'
    runtime.stop()


@pytest.mark.parametrize('old', [None, {}, dict(name=None), dict(name=''), dict(name='invalid', clipboard=None),
                                 dict(name='guest', files=False), dict(name='Handy Apple Guest')])
def test_malformed_or_guest_record_never_turns_into_legacy_access(runtime, old):
    pc_pairing.write_map(runtime.pc_pairs.path, {'a'*64: old})
    restart(runtime)
    assert not runtime.file_grants.entries()
    assert not (runtime.data / file_permissions.NAME).exists()


def test_empty_legacy_policy_can_mean_revoke_all(runtime):
    pc_pairing.write_map(runtime.pc_pairs.path, {'a'*64: dict(name='Desk')})
    file_permissions.write(runtime.data, {})
    restart(runtime)
    assert not runtime.file_grants.entries()
    assert not runtime.pc_pairs.require(bytes.fromhex('a'*64)).clipboard


@pytest.mark.parametrize('action', ['all', 'one', 'timed'])
def test_offline_owner_decision_before_first_start_cannot_be_undone(runtime, action):
    pc_pairing.write_map(runtime.pc_pairs.path, {'a'*64: dict(name='Desk')})
    device, = [item for item in file_grants.paired_devices(runtime) if item.lease]
    if action == 'timed':
        file_grants.authorize_device(runtime, device, writable=False, seconds=900)
    else:
        runtime.file_grants.revoke(device.cert if action == 'one' else None)
    restart(runtime)
    assert not runtime.file_grants.entries()
    assert not runtime.pc_pairs.require(device.cert).clipboard


@pytest.mark.parametrize('access', [ALL, pc_pairing.Access(files=True),
                                    pc_pairing.Access(view=False, control=True)])
def test_one_time_review_never_converts_to_file_only_or_controller(runtime, access):
    with review(runtime) as (client, token, _, pending):
        assert not runtime.approve_request(token, access=access, temporary=True)
        with pytest.raises(PeerError):
            pending.result(3)
    assert not client.book.exists() and not runtime.pc_pairs.devices()
    assert not runtime.file_grants.entries() and not runtime.office.pc_pairs.visit()


def test_old_client_or_existing_key_cannot_enter_new_desktop_visit(runtime):
    server = runtime.office
    key = pc_pairing.Ed25519PrivateKey.generate()
    with signed_request(server, key, 'Handy Android') as sock:
        wait_for(server.pc_pairs.reviews)
        row, = server.pc_pairs.reviews()
        assert server.pc_pairs.review_access(row['id']) is None
        assert not runtime.approve_request(row['id'], access=VIEW, temporary=True)
        assert receive(sock)[1] == dict(type='denied')
    client = approve(runtime)
    original = runtime.pc_pairs.path.read_bytes()
    with review(runtime, client) as (_, token, old, pending):
        assert old == ALL and not runtime.approve_request(token, access=CONTROL, temporary=True)
        with pytest.raises(PeerError):
            pending.result(3)
    assert runtime.pc_pairs.path.read_bytes() == original
    assert places(client) == {'V': True, 'transfer': True}
    assert not server.pc_pairs.visit()


def test_checked_visit_cannot_replace_an_active_desktop(runtime):
    owner = approve(runtime, CONTROL)
    with owner.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        channel.receive('ready')
        before = runtime.office.pc_viewer
        with review(runtime, computer(runtime, 'other')) as (visitor, token, _, pending):
            assert not runtime.approve_request(token, access=CONTROL, temporary=True)
            with pytest.raises(PeerError):
                pending.result(3)
        assert not visitor.book.exists() and runtime.office.pc_viewer is before
        assert not runtime.office.pc_pairs.visit()
        channel.send(dict(type='stop'))


@pytest.mark.parametrize('access', [VIEW, CONTROL])
def test_checked_visit_is_primary_only_no_trust_reuse_or_second_controller(runtime, service, monkeypatch, access):
    regular = approve(runtime, CONTROL, peer=computer(runtime, 'other'))
    original = runtime.pc_pairs.path.read_bytes()
    remembered = Mock()
    monkeypatch.setattr(device_profiles, 'remember', remembered)
    monkeypatch.setattr(device_profiles, 'remember_host', remembered)
    client = approve(runtime, access, temporary=True)
    pairs = runtime.office.pc_pairs
    visit = pairs.visit()
    assert 898 < visit.deadline - time.monotonic() <= 900 and not client.book.exists()
    assert not (runtime.data / file_permissions.NAME).exists()
    with pytest.raises(PermissionError):
        pairs.require(visit.public)
    with pytest.raises(PeerError):
        client.visit.borrow().places()
    assert not (runtime.data / 'Transfers').exists()
    with regular.connect('adaptive-v3') as blocked:
        blocked.send(dict(configuration('office'), role='controller', display=False))
        with pytest.raises(SessionBusy):
            blocked.receive('ready')
    assert not service[3] and not service[4]
    key = pc_pairing.identity(client.data, create=False)
    with signed_request(runtime.office, key, pc_pairing.WINDOWS_GUEST, codec='adaptive-v3') as attempt:
        send(attempt, dict(configuration('office'), role='controller', display=False))
        assert receive(attempt)[1]['code'] < 0
    desk = Desktop(client, ack_on_paint=True, device_hints=True)
    with ThreadPoolExecutor(1) as workers:
        task = workers.submit(desk.run, configuration('office', adapt=True))
        try:
            seq, _, _ = desk.frames.get(timeout=5)
            assert desk.presented(seq)
            assert desk.receiver.supports('input') is access.control
            assert all(not desk.receiver.supports(cap) for cap in (
                'files-v1', 'files-v2', 'clipboard-v1', 'display-mode', 'viewport'))
            if access.control:
                assert desk.split_input
                desk.send(dict(type='key', code=65, down=True))
                wait_for(lambda: service[4] and service[4][0].events)
            with pytest.raises(PeerError):
                client.visit.borrow().connect('clipboard-v1')
            with signed_request(runtime.office, key, pc_pairing.WINDOWS_GUEST, codec='adaptive-v3') as extra:
                send(extra, configuration('office'))
                assert receive(extra)[1]['code'] < 0
            assert pairs.visit() is visit and not task.done()
        finally:
            client.cancel()
    wait_for(lambda: not runtime.office._collaborators and not pairs.visit())
    with signed_request(runtime.office, key, pc_pairing.WINDOWS_GUEST, codec='adaptive-v3') as again:
        assert receive(again)[1]['code'] == -4
    assert not client.book.exists() and not remembered.called
    assert runtime.pc_pairs.path.read_bytes() == original
    assert not runtime.file_grants.entries()


@pytest.mark.parametrize('action', ['expire', 'revoke', 'stop'])
def test_one_time_end_retires_live_desktop_and_releases_input(runtime, service, monkeypatch, action):
    if action == 'expire':
        monkeypatch.setattr(pc_pairing, 'VISIT_SECONDS', 2)
    client = approve(runtime, CONTROL, temporary=True)
    pairs = runtime.office.pc_pairs
    visit = pairs.visit()
    with client.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        channel.receive('ready')
        channel.receive('state')
        assert channel.packet()[0] in (b'F', b'V')
        channel.send(dict(type='key', code=65, down=True))
        wait_for(lambda: service[4] and service[4][0].events)
        if action == 'revoke':
            pairs.end_visit(visit)
        elif action == 'stop':
            runtime.office.stop()
        wait_for(lambda: not runtime.office._collaborators)
        # SharedInputArbiter releases this session's presses, not every owner's keys.
        assert service[4][0].events == [dict(type='key', code=65, down=down) for down in (True, False)]
    assert not pairs.visit() and not runtime.pc_pairs.devices() and not client.book.exists()
    with pytest.raises(PermissionError):
        visit.check()


@pytest.mark.parametrize('name,guest', [('Handy Apple', 'Handy Apple Guest'),
                                       ('Handy Android v2', 'Handy Android Guest')])
def test_apple_and_android_signed_temporary_reply(runtime, name, guest):
    server = runtime.office
    key = pc_pairing.Ed25519PrivateKey.generate()
    with signed_request(server, key, name) as sock:
        wait_for(server.pc_pairs.reviews)
        row, = server.pc_pairs.reviews()
        assert server.pc_pairs.review_access(row['id']) is None
        assert runtime.approve_request(row['id'], access=VIEW, temporary=True)
        assert receive(sock)[1] == dict(type='paired', temporary=True)
    with signed_request(server, key, guest, codec='adaptive-v3') as sock:
        send(sock, configuration('office'))
        assert 'input' not in receive(sock)[1]['capabilities']
        send(sock, dict(type='stop'))
    wait_for(lambda: not server.pc_pairs.visit())
    assert not runtime.pc_pairs.path.exists()


def test_new_form_resets_temporary_flag_shows_duration_and_never_restores_denied_files(monkeypatch):
    # Construct the real form with only widget plumbing replaced. No OS window or input.
    class Flag:
        def __init__(self, _, value):
            self.value = value

        def set(self, value):
            self.value = value

        def get(self):
            return self.value

    monkeypatch.setattr(pc_ui.tk, 'BooleanVar', Flag)
    monkeypatch.setattr(pc_ui.tk, 'Frame', Mock())
    menu = Mock()
    menu.current.return_value = 0
    monkeypatch.setattr(pc_ui.ttk, 'Combobox', Mock(return_value=menu))
    buttons = Mock(side_effect=lambda *args, **kwargs: Mock())
    monkeypatch.setattr(pc_ui.tk, 'Checkbutton', buttons)
    monkeypatch.setattr(pc_ui, 'line', Mock())
    form = pc_ui.AccessForm(Mock(), ALL, first=True, allow_visit=True)
    form.confirm, form.description = Mock(), Mock()
    form.changed()
    assert form.access() == ALL and not form.temporary.get()
    assert buttons.call_args.kwargs['text'] == '本次连接不授权文件系统'
    assert '撤销前' in form.description.config.call_args.kwargs['text']
    assert form.file_mode() == 'write' and '读写' in form.FILE_LABELS[0]
    menu.current.return_value = 1
    form.changed()
    assert form.file_mode() == 'read' and '仅可浏览' in form.description.config.call_args.kwargs['text']
    form.temporary.set(True)
    form.changed()
    assert form.access() == CONTROL and not form.flags['files'].get() and not form.flags['clipboard'].get()
    assert '15 分钟' in form.description.config.call_args.kwargs['text']
    assert form.files.config.call_args.kwargs['state'] == 'disabled'
    assert menu.configure.call_args.kwargs['state'] == 'disabled'
    assert form.clipboard.config.call_args.kwargs['state'] == 'disabled'
    app = Companion.__new__(Companion)
    app.pc_access = form
    app.approval_prompt, app.approval_id, app.approval_expires = True, 'pc-sample', time.time() + 10
    app.closing = app.closed = False
    app.dismiss_approval_prompt, app.allow_request = Mock(), Mock()
    app.respond_to_request(app.approval_id, True)
    app.allow_request.assert_called_once_with('pc-sample', access=CONTROL, temporary=True)
    form.view_only()
    form.temporary.set(False)
    form.changed()
    assert form.access() == VIEW
    next_form = pc_ui.AccessForm(Mock(), ALL, first=True, allow_visit=True)
    assert not next_form.temporary.get() and next_form.access() == ALL
    app.pc_access = next_form
    app.respond_to_request(app.approval_id, True)
    app.allow_request.assert_called_with('pc-sample', access=ALL, file_mode='read')
