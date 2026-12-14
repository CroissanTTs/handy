"""Upload completion is acknowledged only by saved. All peers are local test doubles
or the loopback TLS receiver with generated identities and temporary files.
"""
import asyncio
import queue
import threading
from unittest.mock import MagicMock, Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, wait_for
from windows import file_transfer, pc_client, pc_ui
from windows.pc_client import Channel, Peer, PeerError, StreamLost, transient


def change_receipt(monkeypatch, target, reply, *, corrupt=False):
    """Use the real server for validation, publication and collision handling."""
    upload = file_transfer._upload
    requested = []

    async def intercept(folder, request, reader, receive, send, authorize, check_active=None):
        name = request['name']
        requested.append(name)

        async def finish():
            value = await receive()
            if corrupt and name == target:
                return dict(value, sha256='0' * 64)
            return value

        async def respond(value):
            if name == target and value['type'] == 'saved':
                return await reply(send, value)
            await send(value)

        await upload(folder, request, reader, finish, respond, authorize, check_active)

    monkeypatch.setattr(file_transfer, '_upload', intercept)
    return requested


def dialog(peer, monkeypatch):
    # Exercise actual Job threads, cancellation and Tk callbacks without a real window.
    monkeypatch.setattr(pc_ui, 'Peer', lambda data, address: Peer(data, address, peer.port))
    panel = pc_ui.Transfers.__new__(pc_ui.Transfers)
    panel.hub = Mock(data=peer.data, transfers={})
    panel.address = peer.address
    panel.closed = False
    panel.offset = 64
    panel.job = None
    panel.drops = queue.SimpleQueue()
    panel.window, panel.note, panel.stop = Mock(), Mock(), MagicMock()
    panel.receipt, panel.progress, panel.native = Mock(), Mock(), Mock()
    panel.items, panel.next, panel.prev = Mock(), Mock(), Mock()
    panel.items.get_children.return_value = ()
    panel.timer = 'poll'
    return panel


def complete(panel):
    running = panel.job
    assert running is not None and running.done.wait(5)
    panel.poll()
    assert panel.job is None
    return panel.note.set.call_args.args[0]


@pytest.mark.parametrize('response', [
    None, dict(type='saved', name='../unsafe'), dict(type='saved', name=False),
    dict(type='error'), dict(type='error', code=True), dict(type='error', code=0),
    dict(type='error', code=9), dict(type='accept'),
])
def test_published_but_receipt_lost_or_invalid_is_never_a_rejection(service, monkeypatch, response):
    peer = approved(service)
    path = peer.data / '待核对.bin'
    path.write_bytes(b'' if response is None else b'synthetic')

    async def replace(send, saved):
        if response is not None:
            await send(response)

    requests = change_receipt(monkeypatch, path.name, replace)
    with pytest.raises(PeerError, match='可能已保存') as caught:
        peer.upload(path, Mock())
    assert isinstance(caught.value, pc_client.UploadUnconfirmed)
    assert caught.value.name == path.name and not transient(caught.value)
    assert 'unsafe' not in str(caught.value)
    assert requests == [path.name]
    remote, = (service[-1] / 'Transfers').iterdir()
    assert remote.name == path.name and remote.read_bytes() == path.read_bytes()
    assert not service[3] and not service[4]


def test_explicit_checksum_rejection_is_definitive(service, monkeypatch):
    peer = approved(service)
    path = peer.data / 'refused.bin'
    path.write_bytes(b'checksum')
    requests = change_receipt(monkeypatch, path.name, None, corrupt=True)
    with pytest.raises(PeerError, match='校验失败') as caught:
        peer.upload(path, Mock())
    assert not isinstance(caught.value, pc_client.UploadUnconfirmed)
    assert not any((service[-1] / 'Transfers').iterdir())
    assert requests == [path.name]


@pytest.mark.parametrize('phase', ['chunks', 'terminator', 'finish', 'waiting', 'denied'])
def test_commit_boundary_includes_partial_finish_write(tmp_path, phase):
    path = tmp_path / 'local.bin'
    path.write_bytes(b'x')
    peer = Peer(tmp_path, 'receiver.invalid')
    channel = MagicMock()
    peer.connect = Mock(return_value=channel)
    sent = []

    def send(value):
        sent.append(value['type'])
        if value['type'] == 'finish' and phase == 'finish':
            raise ConnectionResetError('write failed')

    def receive(kind):
        if kind == 'saved':
            if phase == 'denied':
                Channel.decode(Channel.encode(dict(type='error', code=-4))[4:])
            raise TimeoutError('waiting')

    def block(raw):
        if phase == 'chunks':
            raise ConnectionResetError('early')
        if phase == 'terminator' and raw == bytes(4):
            peer.cancel()

    channel.send.side_effect = send
    channel.receive.side_effect = receive
    channel.sock.sendall.side_effect = block
    with pytest.raises((PeerError, OSError)) as caught:
        peer.upload(path, Mock())
    assert isinstance(caught.value, pc_client.UploadUnconfirmed) == (phase in ('finish', 'waiting'))
    assert ('finish' in sent) == (phase not in ('chunks', 'terminator'))
    if phase == 'denied':
        assert '撤销' in str(caught.value)
    peer.connect.assert_called_once_with('files-v1')


def test_stop_waiting_preserves_uncertain_name_and_only_refreshes_on_request(service, monkeypatch):
    peer = approved(service)
    panel = dialog(peer, monkeypatch)
    paths = [peer.data / name for name in ('first.dat', '第二个文件.dat', 'never.dat')]
    for item in paths:
        item.write_bytes(item.name.encode())
    published, release = threading.Event(), threading.Event()

    async def delay(send, value):
        published.set()
        while not release.is_set():
            await asyncio.sleep(.01)

    requests = change_receipt(monkeypatch, paths[1].name, delay)
    page = Mock(wraps=file_transfer._page)
    monkeypatch.setattr(file_transfer, '_page', page)
    panel.upload(paths)
    try:
        assert published.wait(5)
        panel.poll()
        assert '回执' in panel.note.set.call_args.args[0]
        assert panel.stop.config.call_args.kwargs['text'] == '停止等待'
        panel.cancel()
        panel.upload(paths)
        notice = complete(panel)
        assert '可能已保存' in notice and '刷新' in notice
        record = panel.receipt.set.call_args.args[0]
        assert paths[1].name in record and '1 个' in record
        page.assert_not_called()
    finally:
        release.set()
    panel.refresh()
    complete(panel)
    assert page.call_count == 1 and panel.items.insert.call_count == 2
    assert panel.receipt.set.call_args.args[0] == record
    assert requests == [item.name for item in paths[:2]]
    remote = service[-1] / 'Transfers'
    assert sorted(p.name for p in remote.iterdir()) == sorted(requests)
    assert all((remote / item.name).read_bytes() == item.read_bytes() for item in paths[:2])


def test_cancel_at_full_progress_before_finish_leaves_no_file_or_old_receipt(service, monkeypatch):
    peer = approved(service)
    panel = dialog(peer, monkeypatch)
    source = peer.data / 'payload.bin'
    source.write_bytes(b'not committed')
    panel.receipt.set('previous receipt')
    sent = threading.Event()
    update = pc_ui.Job.progress

    def hold(job, name, count, total):
        update(job, name, count, total)
        sent.set()
        assert job.peer.cancelled.wait(4)

    monkeypatch.setattr(pc_ui.Job, 'progress', hold)
    panel.upload([source])
    assert sent.wait(4)
    panel.poll()
    assert panel.progress.config.call_args.kwargs['value'] == 1
    assert panel.stop.config.call_args.kwargs['text'] == '取消上传'
    panel.cancel()
    notice = complete(panel)
    assert '已取消' in notice and '可能' not in notice
    assert panel.receipt.set.call_args.args[0] == ''
    wait_for(lambda: not any((service[-1] / 'Transfers').iterdir()))


def test_cancel_racing_explicit_denial_keeps_the_reason(service, monkeypatch):
    peer = approved(service)
    panel = dialog(peer, monkeypatch)
    path = peer.data / 'denied.bin'
    path.write_bytes(b'denied')
    change_receipt(monkeypatch, path.name, None, corrupt=True)
    rejected, resume = threading.Event(), threading.Event()
    receive = Channel.receive

    def caught(channel, *types):
        try:
            return receive(channel, *types)
        except pc_client.RemoteRejection:
            rejected.set()
            assert resume.wait(4)
            raise

    monkeypatch.setattr(Channel, 'receive', caught)
    panel.upload([path])
    try:
        assert rejected.wait(4)
        panel.cancel()
    finally:
        resume.set()
    assert '校验失败' in complete(panel)
    assert not any((service[-1] / 'Transfers').iterdir())


@pytest.mark.parametrize('outcome', ['error', 'cancel', 'late_cancel', 'success'])
def test_stop_after_saved_preserves_actual_numbered_name(service, monkeypatch, outcome):
    peer = approved(service)
    panel = dialog(peer, monkeypatch)
    source = peer.data / 'sample.bin'
    source.write_bytes(b'first')
    peer.upload(source, Mock())
    source.write_bytes(b'second')
    listing = Peer.listing
    started = threading.Event()

    def refresh(client, offset=0):
        started.set()
        if outcome == 'cancel':
            assert client.cancelled.wait(4)
        if outcome in ('error', 'cancel'):
            raise StreamLost('synthetic disconnect')
        return listing(client, offset)

    monkeypatch.setattr(Peer, 'listing', refresh)
    panel.upload([source])
    assert started.wait(4)
    if outcome == 'cancel':
        panel.poll()
        assert panel.stop.config.call_args.kwargs['text'] == '停止刷新'
        panel.cancel()
    if outcome == 'late_cancel':
        assert panel.job.done.wait(4)
        panel.cancel()
    notice = complete(panel)
    record = panel.receipt.set.call_args.args[0]
    assert '已保存' in record and 'sample (1).bin' in record
    assert '可能' not in notice and '上传失败' not in notice
    refreshed = outcome in ('success', 'late_cancel')
    assert panel.items.insert.call_count == (2 if refreshed else 0)
    assert panel.offset == (0 if refreshed else 64)
    if not refreshed:
        assert '刷新' in notice
    folder = service[-1] / 'Transfers'
    assert (folder / source.name).read_bytes() == b'first'
    assert (folder / 'sample (1).bin').read_bytes() == b'second'
    assert len(list(folder.iterdir())) == 2


def test_download_from_refreshed_list_keeps_receipt_and_avoids_overwrite(service, monkeypatch):
    peer = approved(service)
    panel = dialog(peer, monkeypatch)
    source = peer.data / '说明.txt'
    source.write_bytes(b'download contents')
    panel.upload([source])
    complete(panel)
    receipt = panel.receipt.set.call_args.args[0]
    source.write_bytes(b'keep me')
    panel.items.selection.return_value = ['item']
    panel.items.set.return_value = source.name
    monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', lambda **kwargs: str(peer.data))
    panel.download()
    assert '已下载并校验' in complete(panel)
    assert (peer.data / '说明 (1).txt').read_bytes() == b'download contents'
    assert source.read_bytes() == b'keep me'
    assert panel.receipt.set.call_args.args[0] == receipt


@pytest.mark.parametrize('action', ['pick', 'drop', 'download'])
def test_closed_window_ignores_late_file_chooser_return(tmp_path, monkeypatch, action):
    panel = dialog(Peer(tmp_path, 'receiver.invalid'), monkeypatch)
    panel.items.selection.return_value = ['entry']
    panel.items.set.return_value = 'item.bin'
    panel.run = Mock()

    def closed(**kwargs):
        panel.close()
        return ('local.bin',) if action == 'pick' else 'chosen'

    monkeypatch.setattr(pc_ui.filedialog, 'askopenfilenames', closed)
    monkeypatch.setattr(pc_ui.filedialog, 'askdirectory', closed)
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', lambda *a, **kw: closed())
    if action == 'drop':
        panel.drop(['local.bin'])
    else:
        getattr(panel, action)()
    panel.run.assert_not_called()
    panel.window.after.assert_not_called()
