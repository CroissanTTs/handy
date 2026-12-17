"""Synthetic identities only. No listener, session, display or unapproved lookup."""
from types import SimpleNamespace
from threading import Event
from unittest.mock import Mock

import pytest

from windows import name_ui, pc_client, visuals


A = 'a' * 64
B = 'b' * 64
C = 'c' * 64
IP = '192.168.3.100'


def test_registered_names_take_priority_but_never_overwrite_private_notes(monkeypatch, tmp_path):
    prefs = visuals.Preferences(tmp_path)
    for key in ('host:' + A, 'pc:' + A, 'mobile:' + A):
        prefs.update(key, label='我的备注')
        monkeypatch.setattr(name_ui.device_names, 'label', lambda data, identity: '统一名' if identity == key else '')
        assert name_ui.caption(prefs, key, '旧名') == '统一名'
        assert prefs.label(key) == '我的备注'
        assert name_ui.caption(prefs, key.replace(A, B), '原始名称') == '原始名称'
        monkeypatch.setattr(name_ui.device_names, 'label', lambda *_: '')
        assert name_ui.caption(prefs, key, '旧名') == '我的备注'
    assert name_ui.caption(prefs, '', '未配对') == '未配对'


def scheduler(monkeypatch, tmp_path):
    hub = SimpleNamespace(data=tmp_path, known={IP: A}, viewers={}, window=Mock(), refresh=Mock(),
                          job=None, closed=False)
    started = []
    monkeypatch.setattr(name_ui, 'launch', started.append)
    return hub, name_ui.NameSync(hub), started


def test_opening_the_device_page_and_refreshing_local_data_never_connect(monkeypatch, tmp_path):
    hub, sync, started = scheduler(monkeypatch, tmp_path)
    hub.window.after.assert_not_called()
    sync.edited()
    sync.edited('host:' + A)
    sync.edited('mobile:' + B)
    sync.connected(IP, C, B)
    sync.connected(IP, A, None)
    sync.connected('10.1.1.3', A, B)
    assert not started
    sync.close()


def test_only_authenticated_operations_sync_once_and_ignore_stale_results(monkeypatch, tmp_path):
    hub, sync, started = scheduler(monkeypatch, tmp_path)
    calls = []

    def get(peer, pin):
        calls.append((peer.address, peer.expected_public_id, pin))
        return name_ui.device_names.Profile('已更新', 1)

    monkeypatch.setattr(pc_client.Peer, 'device_name', get)
    hub.known['100.64.1.1'] = A
    sync.connected(IP, A, B)
    sync.connected('100.64.1.1', A, B)
    assert len(started) == 1
    started.pop()()
    sync.poll()
    assert calls == [(IP, B, A)]
    hub.refresh.assert_called_once()
    sync.connected(IP, A, B)
    hub.known[IP] = C
    started.pop()()
    sync.poll()
    hub.refresh.assert_called_once()
    sync.close()


def test_unsaved_addresses_and_unrelated_controllers_do_not_receive_edits(monkeypatch, tmp_path):
    hub, sync, started = scheduler(monkeypatch, tmp_path)
    hub.viewers[IP] = SimpleNamespace(job=SimpleNamespace(done=Event(), peer=SimpleNamespace(
        address=IP, fingerprint=C, public_id=B)), closed=False)
    sync.edited('host:' + A)
    assert not started
    hub.viewers[IP].job.peer.fingerprint = A
    sync.edited('mobile:' + A)
    assert not started
    sync.edited('host:' + A)
    assert len(started) == 1
    assert sync.running[A].address == IP
    sync.close()
    assert not sync.running


def test_queue_limits_workers_and_rechecks_pins_before_start(monkeypatch, tmp_path):
    hub, sync, started = scheduler(monkeypatch, tmp_path)
    hub.known.update({'10.0.0.2': B, '10.0.0.3': C})
    get = Mock(side_effect=pc_client.PeerError('legacy peer'))
    monkeypatch.setattr(pc_client.Peer, 'device_name', get)
    for address, pin in hub.known.items():
        sync.connected(address, pin, A)
    assert len(started) == 2 and set(sync.running) == {A, B}
    hub.known.pop('10.0.0.3')
    started.pop(0)()
    sync.poll()
    assert len(started) == 1
    started.pop(0)()
    sync.poll()
    assert not started and not sync.running
    hub.refresh.assert_not_called()
    sync.close()


def test_offline_edit_is_local_and_never_uses_a_peer(monkeypatch, tmp_path):
    name = name_ui.device_names
    monkeypatch.setattr(name, 'label', lambda *_: '原名')
    change = Mock(return_value=name.Profile('新名称', 9))
    monkeypatch.setattr(name, 'rename_peer', change)
    peer = Mock(side_effect=AssertionError('offline edit must not contact a peer'))
    monkeypatch.setattr(pc_client, 'Peer', peer)
    target = name_ui.Target(tmp_path, 'host:' + A)
    with pytest.raises(pc_client.PeerError):
        target.save('未经读取')
    assert target.read().name == '原名'
    assert target.save('新名称').name == '新名称'
    change.assert_called_once_with(tmp_path, 'host:' + A, '新名称')
    peer.assert_not_called()


def test_local_edit_honors_revision_and_readonly_targets_cannot_send(monkeypatch, tmp_path):
    profile = SimpleNamespace(name='旧名', revision=3, writable=True, status='ok')
    monkeypatch.setattr(name_ui.device_names, 'local', lambda *_: profile)
    change = Mock(return_value=SimpleNamespace(name='另一台更改', revision=4, writable=True, status='conflict'))
    monkeypatch.setattr(name_ui.device_names, 'rename_local', change)
    target = name_ui.Target(tmp_path)
    target.read()
    assert target.save('新名称').status == 'conflict'
    change.assert_called_once_with(tmp_path, '新名称', 3)
    target.profile.writable = False
    with pytest.raises(pc_client.PeerError):
        target.save('拒绝')
    change.assert_called_once()


def test_completed_or_replaced_desktop_never_exchanges_names(monkeypatch, tmp_path):
    hub, sync, started = scheduler(monkeypatch, tmp_path)
    viewer = SimpleNamespace(job=SimpleNamespace(done=Event(), peer=SimpleNamespace(
        address=IP, fingerprint=A, public_id=B)), closed=False)
    sync.connected(IP, A, B, viewer=viewer)
    hub.viewers[IP] = viewer
    viewer.job.done.set()
    sync.edited('host:' + A)
    assert not started
    sync.close()


def test_shared_discovery_excludes_local_saved_stale_and_unsafe_addresses(monkeypatch, tmp_path):
    from windows import device_directory, pc_pairing

    hub, sync, started = scheduler(monkeypatch, tmp_path)
    hub.local, hub.retries = {'10.0.0.1'}, {'10.0.0.3': object()}
    hub.book = tmp_path / 'pc-peers.json'
    pc_pairing.write_map(hub.book, {'10.0.0.2': A})
    hub.viewers['10.0.0.4'] = object()
    rows = [SimpleNamespace(ip=address, host=True) for address in (
        IP, '10.0.0.1', '10.0.0.2', '10.0.0.3', '10.0.0.4', '127.0.0.1',
        '203.0.113.10', 'example.test', '0.0.0.0', '192.168.0.1:47993',
        '10.0.0.7', '100.64.0.2')]
    rows.append(SimpleNamespace(ip='10.0.0.8', host=False))
    monkeypatch.setattr(device_directory, 'discovered', lambda _: rows)
    assert name_ui.candidates(hub) == rows[-3:]
    assert hub.known == {IP: A}
    assert not started
    sync.close()


def test_concurrent_name_change_keeps_the_new_label_until_confirmed(monkeypatch, tmp_path):
    names = name_ui.device_names
    value = ['旧名']
    monkeypatch.setattr(names, 'label', lambda *_: value[0])
    change = Mock(return_value=names.Profile('我选择的名字', 4))
    monkeypatch.setattr(names, 'rename_peer', change)
    target = name_ui.Target(tmp_path, 'mobile:' + B)
    target.read()
    value[0] = '新名字'
    assert target.save('我选择的名字').status == 'conflict'
    assert target.profile.name == '新名字'
    change.assert_not_called()
    assert target.save('我选择的名字').status == 'ok'
    change.assert_called_once_with(tmp_path, 'mobile:' + B, '我选择的名字')


def test_forget_only_clears_identity_after_last_alias_and_preserves_replaced_pin(monkeypatch, tmp_path):
    from windows import device_directory, pc_pairing, pc_ui

    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.book = tmp_path / 'pc-peers.json'
    hub.job, hub.retries, hub.transfers, hub.viewers = None, {}, {}, {}
    hub.window, hub.address, hub.note, hub.refresh = Mock(), Mock(), Mock(), Mock()
    hub.picture_settings, hub._clear_offer = {}, Mock()
    other = '100.64.1.5'
    hub.known = {IP: A, other: A}
    pc_pairing.write_map(hub.book, hub.known)
    forget = Mock()
    monkeypatch.setattr(device_directory, 'forget', forget)
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', lambda *_a, **_kw: True)
    hub.address.get.return_value = IP
    hub.forget()
    forget.assert_not_called()
    assert pc_pairing.read_map(hub.book) == {other: A}
    hub.address.get.return_value = other
    hub.forget()
    forget.assert_called_once_with(tmp_path, 'host:' + A)
    assert not pc_pairing.read_map(hub.book)

    pc_pairing.write_map(hub.book, {IP: A})

    def replace_pin(*_a, **_kw):
        pc_pairing.write_map(hub.book, {IP: B})
        return True

    hub.address.get.return_value = IP
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', replace_pin)
    hub.forget()
    assert pc_pairing.read_map(hub.book) == {IP: B}
    forget.assert_called_once()


@pytest.mark.parametrize('mode, error, result, calls', [
    ('files', '', object(), 1), ('files', '取消', None, 0), ('files', '', None, 0),
    ('pair', '', None, 0), ('renew', '', None, 0),
])
def test_only_successful_file_listing_triggers_directory_exchange(mode, error, result, calls):
    from windows import pc_ui

    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.closed = False
    hub.mode = mode
    hub.poll_retries, hub.refresh, hub._display_controls = Mock(), Mock(), Mock()
    hub.window, hub.note, hub.cancel_button, hub.files, hub.names = Mock(), Mock(), Mock(), Mock(), Mock()
    hub.results = Mock()
    hub.results.empty.return_value = True
    hub.job = SimpleNamespace(
        peer=SimpleNamespace(address=IP, fingerprint=A, public_id=B), error=error, note='', result=result,
        done=Event(), resume=None, authorization_required=False, changed=False,
    )
    hub.job.done.set()
    hub.poll()
    assert hub.names.connected.call_count == calls
    if calls:
        hub.names.connected.assert_called_once_with(IP, A, B)
