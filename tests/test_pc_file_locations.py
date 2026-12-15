"""Controller file actions with temporary keys, test volumes and TLS on loopback only."""
import threading
from unittest.mock import MagicMock, Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_browser import browser
from tests.test_pc_permissions import change, scoped
from tests.test_pc_upload_confirmation import complete, dialog
from windows import file_grants, file_transfer, pc_client, pc_pairing, pc_share, pc_ui
from windows.pc_client import Channel, Location, Peer, PeerError


def controller(peer, monkeypatch):
    win = dialog(peer, monkeypatch)
    win.expected_pin, win.expected_public_id = peer.fingerprint, peer.public_id
    for name in ('upload_btn', 'clear_btn', 'source', 'tip', 'path', 'volume', 'up',
                 'breadcrumb', 'download_btn', 'add_btn', 'all_btn', 'queue_btn', 'result_btn'):
        setattr(win, name, Mock())
    win.items.selection_set.side_effect = lambda *ids: setattr(win.items.selection, 'return_value', ids)
    win.items.delete.side_effect = lambda *_: win.items.selection_set()
    win.reload()
    complete(win)
    assert win.page.is_places and not win.writable
    return win


def enter(win, ident):
    win.items.selection_set(ident)
    win.download()
    complete(win)


def test_local_grant_then_refresh_keeps_staged_files_and_requires_upload_target(browser, monkeypatch, service):
    host, peer, _, device, root = browser
    win = controller(peer, monkeypatch)
    assert [r.key for r in win.roots] == ['transfer']
    hint = win.note.set.call_args.args[0]
    assert '被控端' in hint and '刷新位置' in hint and '申请' not in hint
    local = [peer.data / name for name in ('测试.txt', '备份 📄.dat')]
    for path in local:
        path.write_bytes(path.name.encode() * 8000)
    monkeypatch.setattr(pc_ui.filedialog, 'askopenfilenames', lambda **_: tuple(map(str, local)))
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', confirm)
    win.pick()
    win.confirm_upload()
    confirm.assert_not_called()
    file_grants.authorize_device(host, device, writable=True)
    win.refresh()
    complete(win)
    assert [r.key for r in win.roots] == ['V', 'transfer'] and win.pending == tuple(local)
    assert win.page.is_places and not win.writable and not (host.data / 'Transfers').exists()
    enter(win, 'place0')
    enter(win, 'file0')
    enter(win, 'file0')
    assert win.location == Location('V', ('项目', '资料')) and win.writable
    win.confirm_upload()
    assert 'V:/项目/资料' in confirm.call_args.args[1]
    assert win.pending == tuple(local) and not win.job
    win.confirm_upload()
    complete(win)
    assert not win.pending
    summary, destination, rows = win.report
    assert '2 / 2' in summary and destination.endswith('/项目/资料')
    assert [name for _, name, _ in rows] == ['测试 (1).txt', local[1].name]
    assert (root/'项目'/'资料'/'测试.txt').read_bytes() == b'example'
    for source, (_, actual, status) in zip(local, rows):
        assert status == '已保存' and (root/'项目'/'资料'/actual).read_bytes() == source.read_bytes()
    assert not (host.data/'Transfers').exists() and not service[3] and not service[4]


def test_read_only_grant_is_visible_on_open_and_cannot_submit_a_staged_file(browser, monkeypatch):
    host, peer, _, device, _ = browser
    file_grants.authorize_device(host, device, writable=False)
    win = controller(peer, monkeypatch)
    assert [r.key for r in win.roots] == ['V', 'transfer'] and not any(r.writable for r in win.roots)
    assert '只读' in win.note.set.call_args.args[0] and '上传' not in win.tip.set.call_args.args[0]
    win.drop([str(peer.data/'staged.txt')])
    assert '只读' in win.note.set.call_args.args[0]
    enter(win, 'place0')
    assert not win.writable
    win.drop([str(peer.data/'other.txt')])
    for call in win.note.set.call_args_list[-2:]:
        hint = call.args[0]
        assert '只读' in hint and '被控端' in hint and '申请' not in hint
    win.upload = Mock()
    win.confirm_upload()
    win.upload.assert_not_called()
    win.parent()
    complete(win)
    assert win.page.is_places and len(win.pending) == 2


def test_reopen_reads_current_roots_and_drops_keep_the_chosen_target(browser, monkeypatch):
    host, peer, _, device, _ = browser
    win = controller(peer, monkeypatch)
    win.hub.closed = False
    win.hub.transfers[peer.address] = win
    source = peer.data/'待选目录.txt'
    win.drop([source])
    file_grants.authorize_device(host, device, writable=True)
    pc_ui.Hub.files(win.hub, peer.address)
    complete(win)
    assert win.page.is_places and [r.key for r in win.roots] == ['V', 'transfer']
    assert win.pending == (source,) and not win.writable
    enter(win, 'place0')
    win.items.selection_set('file0')
    pc_ui.Hub.files(win.hub, peer.address, paths=[peer.data/'另一个.txt'])
    assert not win.job and win.location == Location('V') and len(win.pending) == 2
    file_grants.authorize_device(host, device, writable=False)
    pc_ui.Hub.files(win.hub, peer.address)
    complete(win)
    assert win.page.is_places and [r.key for r in win.roots] == ['V', 'transfer']
    assert not any(r.writable for r in win.roots) and not win.writable and len(win.pending) == 2
    assert not (host.data/'Transfers').exists()


def test_new_handshake_restricts_cached_locations_when_host_changes_permissions(browser, monkeypatch):
    host, peer, _, device, _ = browser
    file_grants.authorize_device(host, device, writable=True)
    win = controller(peer, monkeypatch)
    file_grants.authorize_device(host, device, writable=False)
    enter(win, 'place0')
    assert win.location == Location('V') and not win.writable
    assert not any(r.writable for r in win.roots)
    assert all('只读' in name for name in win.volume.configure.call_args.kwargs['values'])
    host.file_grants.revoke(device.cert)
    win.navigate(Location('transfer'))
    complete(win)
    assert [root.key for root in win.roots] == ['transfer'] and not win.writable
    assert '只读' in win.note.set.call_args.args[0]


def test_removing_file_permission_in_an_open_window_gives_host_instructions(browser, service, monkeypatch):
    host, peer, _, device, _ = browser
    file_grants.authorize_device(host, device, writable=True)
    win = controller(peer, monkeypatch)
    change(service, pc_pairing.Access(files=False))
    win.navigate(Location('V'))
    hint = complete(win)
    assert '被控端' in hint and '重新授权' not in hint and '文件传输' in hint
    assert not win.page and not win.roots and not win.writable and not host.pc_pairs.reviews()


def test_expired_grant_clears_old_destination_without_moving_pending_files(browser, monkeypatch):
    host, peer, _, device, _ = browser
    now = [10.]
    host.file_grants = file_grants.FileGrants(lambda: now[0])
    file_grants.authorize_device(host, device, writable=True, seconds=1)
    win = controller(peer, monkeypatch)
    enter(win, 'place0')
    pending = peer.data/'pending.txt'
    win.drop([pending])
    now[0] += 2
    win.refresh()
    assert '收回' in complete(win)
    assert win.page is None and not win.entries and not win.writable
    win.refresh()
    complete(win)
    assert win.page.is_places and [r.key for r in win.roots] == ['transfer']
    win.confirm_upload()
    assert not win.job and win.pending == (pending,) and not (host.data/'Transfers').exists()


def test_cancel_during_second_download_preserves_only_verified_files(browser, monkeypatch):
    host, peer, _, device, root = browser
    file_grants.authorize_device(host, device, writable=False)
    for name in ('a.txt', 'b.txt', 'c.txt'):
        (root/name).write_bytes(b'synthetic')
    win = controller(peer, monkeypatch)
    enter(win, 'place0')
    win.select_all()
    win.add_files()
    monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', lambda **_: str(peer.data))
    reached = threading.Event()

    def hold(job, name, *_):
        if name == 'b.txt':
            reached.set()
            assert job.peer.cancelled.wait(4)

    monkeypatch.setattr(pc_ui.Job, 'progress', hold)
    win.download_files(dict(win.queued))
    assert reached.wait(4)
    win.cancel()
    assert '已取消' in complete(win)
    assert [name for _, name in win.queued] == ['b.txt', 'c.txt']
    assert [path.name for path in peer.data.glob('*.txt')] == ['a.txt']
    assert not list(peer.data.glob(file_transfer.TEMP_PREFIX + '*'))
    assert [status for _, _, status in win.report[2]] == ['已校验', '已取消', '未开始']


def test_short_pages_advance_by_returned_count_and_backtrack(browser, monkeypatch):
    host, peer, _, device, root = browser
    file_grants.authorize_device(host, device, writable=False)
    for index in range(5):
        (root/f'{index}.txt').write_bytes(bytes([index]))
    original = file_transfer._page

    def short(folder, offset, **kwargs):
        rows, more = original(folder, offset, **kwargs)
        return rows[:2], more or len(rows) > 2

    monkeypatch.setattr(file_transfer, '_page', short)
    win = controller(peer, monkeypatch)
    enter(win, 'place0')
    for expected in (2, 4):
        win.forward()
        complete(win)
        assert win.offset == expected
    assert [name for name, _ in win.page.rows] == ['3.txt', '4.txt']
    win.back()
    complete(win)
    assert win.offset == 2 and win.previous_offsets == (0,)


def test_cross_directory_and_page_downloads_preserve_location_and_collisions(browser, monkeypatch):
    host, peer, _, device, root = browser
    file_grants.authorize_device(host, device, writable=False)
    docs = root/'项目'
    for i in range(64):
        (docs/f'{i:02}.txt').write_bytes(bytes([i]))
    other = docs/'资料'/'00.txt'
    other.write_bytes(b'different')
    win = controller(peer, monkeypatch)
    enter(win, 'place0')
    enter(win, 'file0')
    assert win.page.more
    win.select_all()
    assert len(win.items.selection()) == 63 and 'file0' not in win.items.selection()
    win.items.selection_set('file1', 'file2')
    win.add_files()
    win.add_files()
    assert len(win.queued) == 2
    win.refresh(64)
    complete(win)
    win.select_all()
    win.add_files()
    win.navigate(Location('V', ('项目', '资料')))
    complete(win)
    win.items.selection_set('file0')
    win.add_files()
    assert len(win.queued) == 4
    target = peer.data/'下载'
    target.mkdir()
    (target/'00.txt').write_bytes(b'keep')
    choose = Mock(side_effect=['', str(target)])
    monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', choose)
    win.download_files(dict(win.queued))
    assert len(win.queued) == 4 and win.job is None
    win.download_files(dict(win.queued))
    assert '已下载并校验 4 个文件' in complete(win)
    assert not win.queued and '4 / 4' in win.report[0]
    assert {path.name: path.read_bytes() for path in target.iterdir()} == {
        '00.txt': b'keep', '00 (1).txt': bytes(1), '01.txt': bytes([1]),
        '63.txt': bytes([63]), '00 (2).txt': b'different'}


@pytest.mark.parametrize('upload', (True, False))
def test_revoked_batch_keeps_receipts_and_never_redirects_to_transfer(browser, monkeypatch, upload):
    host, peer, _, device, root = browser
    file_grants.authorize_device(host, device, writable=True)
    paths = [peer.data / name for name in ('a.dat', 'b.dat', 'c.dat')]
    for path in paths:
        (path if upload else root/path.name).write_bytes(b'example')
    win = controller(peer, monkeypatch)
    enter(win, 'place0')
    method = 'upload' if upload else 'download'
    original = getattr(Peer, method)

    def once(client, *args, **kwargs):
        saved = original(client, *args, **kwargs)
        host.file_grants.revoke(device.cert)
        return saved

    monkeypatch.setattr(Peer, method, once)
    if upload:
        win.upload(paths)
    else:
        monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', lambda **_: str(peer.data))
        win.select_all()
        win.add_files()
        win.download_files(dict(win.queued))
    assert '收回' in complete(win)
    assert [status for _, _, status in win.report[2]] == ['已保存' if upload else '已校验', '失败', '未开始']
    if not upload:
        assert list(win.queued) == [(Location('V'), 'b.dat'), (Location('V'), 'c.dat')]
    assert not (host.data/'Transfers').exists()
    assert [file.name for file in (root if upload else peer.data).glob('*.dat')] == ['a.dat']


@pytest.mark.parametrize('writable', [False, True])
def test_open_sends_only_roots_and_lists_exact_per_volume_rights(tmp_path, writable):
    client = Peer(tmp_path, 'test.invalid')
    channel = MagicMock(file_scope='device', file_write=writable)
    channel.__enter__.return_value = channel
    client.connect = Mock(return_value=channel)
    channel.receive.side_effect = [
        dict(type='root', id='transfer', name='传输目录', writable=writable),
        dict(type='root', id='V', name='V:/', writable=False),
        dict(type='root', id='W', name='W:/', writable=writable),
        dict(type='end', more=False)]
    page = client.places()
    assert page.is_places and not page.writable and not page.rows
    assert [(r.key, r.writable) for r in page.roots] == [('V', False), ('W', writable), ('transfer', writable)]
    client.connect.assert_called_once_with('files-v2')
    channel.send.assert_called_once_with({'type':'roots'})


@pytest.mark.parametrize('scope, root, writable', [
    ('transfer', 'V', False), ('device', 'V', True), ('device', 'V', 1),
    ('device', 'transfer', True), ('device', '../V', False),
])
def test_inconsistent_roots_never_open_a_folder_or_fall_back(tmp_path, scope, root, writable):
    client = Peer(tmp_path, 'test.invalid')
    channel = MagicMock(file_scope=scope, file_write=False)
    channel.__enter__.return_value = channel
    channel.receive.side_effect = [
        dict(type='root', id=root, name='模拟位置', writable=writable), dict(type='end', more=False)]
    client.connect = Mock(return_value=channel)
    with pytest.raises(PeerError):
        client.places()
    client.connect.assert_called_once_with('files-v2')
    channel.send.assert_called_once_with({'type':'roots'})


def test_no_file_permission_points_to_host_without_retry_or_repairing(tmp_path):
    client = Peer(tmp_path, 'test.invalid')
    client.connect = Mock(side_effect=pc_client.AuthorizationRequired('denied'))
    with pytest.raises(pc_client.AuthorizationRequired) as failure:
        client.places()
    hint = str(failure.value)
    assert '被控端' in hint and '文件传输' in hint and '重新授权' not in hint and '申请' not in hint
    client.connect.assert_called_once_with('files-v2')


def test_revoked_download_queue_points_to_host_and_stays_intact(browser, monkeypatch):
    host, peer, _, device, _ = browser
    file_grants.authorize_device(host, device, writable=False)
    win = controller(peer, monkeypatch)
    win.queued[Location('V'), '旧文件.txt'] = '旧文件.txt'
    host.file_grants.revoke(device.cert)
    win.reload()
    complete(win)
    choose = Mock()
    monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', choose)
    win.download_files(dict(win.queued))
    choose.assert_not_called()
    hint = win.note.set.call_args.args[0]
    assert '申请' not in hint and '被控端' in hint and '刷新位置' in hint
    assert len(win.queued) == 1 and not win.job


def test_device_key_replaced_between_file_operations_stops_before_connect(browser, monkeypatch):
    _, peer, _, _, _ = browser
    win = controller(peer, monkeypatch)
    key = peer.data/'credentials'/'pc-client.key'
    key.write_bytes(bytes(32))
    create = Mock(side_effect=AssertionError('no connection expected'))
    monkeypatch.setattr(pc_client.socket, 'create_connection', create)
    win.reload()
    assert '本机设备身份已变化' in complete(win)
    create.assert_not_called()


def test_only_unknown_pc_codec_at_handshake_can_open_legacy_listing(tmp_path):
    peer = Peer(tmp_path, 'test.invalid')
    old = MagicMock()
    old.__enter__.return_value = old
    old.receive.side_effect = pc_client.LegacyFiles('late')
    peer.connect = Mock(return_value=old)
    with pytest.raises(pc_client.RemoteRejection):
        peer.places()
    peer.connect.assert_called_once_with('files-v2')
    with pytest.raises(pc_client.RemoteRejection) as failure:
        Channel.decode(Channel.encode(dict(type='error', code=-1, message='Invalid office request'))[4:])
    assert not isinstance(failure.value, pc_client.LegacyFiles)


def test_explicit_legacy_receiver_keeps_flat_listing_only_on_first_probe(tmp_path):
    peer = Peer(tmp_path, 'test.invalid')
    peer.connect = Mock(side_effect=pc_client.LegacyFiles('old'))
    peer.listing = Mock(return_value=([('旧版.txt', 3)], False))
    page = peer.places()
    assert page.rows == [('旧版.txt', 3)] and not page.is_places and not page.roots
    peer.listing.assert_called_once_with()
    with pytest.raises(pc_client.LegacyFiles):
        peer.places(legacy=False)
    peer.listing.assert_called_once_with()
    peer.listing.side_effect = pc_client.AuthorizationRequired('denied')
    with pytest.raises(pc_client.AuthorizationRequired, match='被控端'):
        peer.places()


@pytest.mark.parametrize('scope', ('transfer', 'read', 'write'))
def test_pc_only_host_shows_only_the_local_session_choice(service, monkeypatch, scope):
    previous, *_, data = service
    paired = scoped(service, pc_pairing.Access())
    selected, = previous.pc_pairs.devices()
    previous.stop()
    volume = data/'volume'
    volume.mkdir()
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    host = pc_share.OneSessionReceiver(data, previous.host, previous.host, selected=selected, port=0,
                                       scope=pc_pairing.Access(files=True), file_scope=scope,
                                       capture_factory=previous.capture_factory, input_factory=previous.input_factory)
    host.start()
    try:
        peer = Peer(paired.data, host.host, host.port)
        page = peer.places()
        assert [r.key for r in page.roots] == (['transfer'] if scope == 'transfer' else ['V', 'transfer'])
        if scope != 'transfer':
            assert page.roots[0].writable is (scope == 'write')
        assert peer.places() == page
        assert not service[3] and not service[4]
    finally:
        host.stop()
    assert not host.file_grants.summary()
