"""Controller file actions with temporary keys, test volumes and TLS on loopback only."""
import threading
from unittest.mock import MagicMock, Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_browser import browser
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from tests.test_pc_upload_confirmation import complete, dialog
from windows import file_grants, file_requests, file_transfer, pc_client, pc_pairing, pc_share, pc_ui
from windows.pc_client import Channel, Location, Peer, PeerError


def controller(peer, monkeypatch):
    win = dialog(peer, monkeypatch)
    win.expected_pin, win.expected_public_id = peer.fingerprint, peer.public_id
    for name in ('access_btn', 'upload_btn', 'clear_btn', 'source', 'tip', 'path', 'volume', 'up',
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


def test_request_then_pick_local_files_and_choose_nested_upload_target(browser, monkeypatch, service):
    host, peer, _, _, root = browser
    inbox = host.file_requests = file_requests.Inbox()
    win = controller(peer, monkeypatch)
    assert [r.key for r in win.roots] == ['transfer']
    local = [peer.data / name for name in ('测试.txt', '备份 📄.dat')]
    for path in local:
        path.write_bytes(path.name.encode() * 8000)
    monkeypatch.setattr(pc_ui.filedialog, 'askopenfilenames', lambda **_: tuple(map(str, local)))
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', confirm)
    win.pick()
    win.confirm_upload()
    confirm.assert_not_called()
    win.request_access(True)
    wait_for(lambda: inbox.current() and '等待' in win.job.note)
    assert inbox.current().writable and inbox.decide(inbox.current(), 'write', 900)
    assert '已批准' in complete(win)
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


def test_read_only_approval_cannot_submit_a_staged_file(browser, monkeypatch):
    host, peer, _, _, _ = browser
    inbox = host.file_requests = file_requests.Inbox()
    win = controller(peer, monkeypatch)
    win.drop([str(peer.data/'staged.txt')])
    win.request_access(True)
    wait_for(inbox.current)
    assert inbox.decide(inbox.current(), 'read', 900)
    assert '只读' in complete(win)
    enter(win, 'place0')
    assert not win.writable
    win.upload = Mock()
    win.confirm_upload()
    win.upload.assert_not_called()
    win.parent()
    complete(win)
    assert win.page.is_places
    assert not peer.request_access(False) and not inbox.current()


def test_cancel_access_wait_does_not_grant_or_replay(browser, monkeypatch):
    host, peer, _, _, _ = browser
    inbox = host.file_requests = file_requests.Inbox()
    win = controller(peer, monkeypatch)
    win.request_access(False)
    wait_for(inbox.current)
    request = inbox.current()
    assert not request.writable
    win.cancel()
    assert '取消' in complete(win)
    wait_for(lambda: not inbox.blocked.is_set())
    assert not inbox.decide(request, 'read', 900) and not host.file_grants.summary()
    assert [r.key for r in win.roots] == ['transfer']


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


@pytest.mark.parametrize('result', ('busy', 'expired', 'denied'))
def test_refused_request_never_downgrades_or_retries(tmp_path, result):
    client = Peer(tmp_path, 'test.invalid')
    channel = MagicMock()
    channel.__enter__.return_value = channel
    client.connect = Mock(return_value=channel)
    channel.receive.side_effect = [{'type':'waiting'}, {'type':'access', 'result':result, 'writable':False}]
    with pytest.raises(pc_client.RemoteRejection):
        client.request_access(True)
    client.connect.assert_called_once_with('files-v2')
    channel.send.assert_called_once_with({'type':'request_access', 'writable':True})


@pytest.mark.parametrize('response', [
    {'type':'access', 'result':'granted', 'writable':True},
    {'type':'access', 'result':'granted', 'writable':1},
    {'type':'access', 'result':'denied', 'writable':True},
    {'type':'access', 'result':'granted'},
    {'type':'access', 'result':'unknown', 'writable':False},
    {'type':'waiting', 'extra':'untrusted'},
    {'type':'waiting'},
])
def test_bad_or_unbounded_reply_is_never_treated_as_permission(tmp_path, response):
    client = Peer(tmp_path, 'test.invalid')
    channel = MagicMock(file_scope='transfer', file_write=True)
    channel.__enter__.return_value = channel
    channel.receive.return_value = response
    client.connect = Mock(return_value=channel)
    with pytest.raises(PeerError):
        client.request_access(False)
    assert 1 <= channel.receive.call_count <= 120
    client.connect.assert_called_once_with('files-v2')


def test_deadline_cannot_be_extended_by_partial_frames(monkeypatch):
    channel = Channel(Mock())
    channel.deadline = 10
    channel.sock.recv.return_value = bytes(1)
    monkeypatch.setattr(pc_client.time, 'monotonic', Mock(side_effect=[9, 10]))
    with pytest.raises(TimeoutError):
        channel.exact(4)
    channel.sock.recv.assert_called_once()


def test_device_key_replaced_between_file_operations_stops_before_connect(browser, monkeypatch):
    _, peer, _, _, _ = browser
    win = controller(peer, monkeypatch)
    key = peer.data/'credentials'/'pc-client.key'
    key.write_bytes(bytes(32))
    create = Mock(side_effect=AssertionError('no connection expected'))
    monkeypatch.setattr(pc_client.socket, 'create_connection', create)
    win.request_access(True)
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


@pytest.mark.parametrize('scope', ('transfer', 'read', 'write'))
def test_pc_only_host_requires_local_choice_and_rejects_remote_upgrade(service, monkeypatch, scope):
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
        with pytest.raises(pc_client.RemoteRejection, match='本次权限'):
            peer.request_access(True)
        assert peer.places() == page
        assert not service[3] and not service[4]
    finally:
        host.stop()
    assert not host.file_grants.summary()
