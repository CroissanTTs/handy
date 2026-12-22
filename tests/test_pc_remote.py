"""PC-to-PC loopback only. No real display, keyboard, mouse or clipboard access."""
import hashlib
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image
from cryptography.exceptions import InvalidSignature

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from windows import pc_pairing, pc_clipboard
from windows.office_delta import TileEncoder
from windows.office_input import NativeInput, OfficeInput
from windows.office_collaboration import SharedInputArbiter
from windows.pc_client import Peer, PeerError, address_of
from windows.pc_controls import Controls, fit, map_point
from windows.pc_desktop import Desktop, Decoder, configuration


def wait_for(condition, seconds=4):
    until = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < until
        time.sleep(.01)


def approved(service, clipboard=False, accept=True):
    receiver, *_, data = service
    client = Peer(data/'client', '127.0.0.1', receiver.port)
    notes = []
    with ThreadPoolExecutor(1) as pool:
        work = pool.submit(client.prepare, notes.append)
        wait_for(lambda: receiver.pc_pairs.reviews() or work.done())
        if work.done():
            work.result()
        item, = receiver.pc_pairs.reviews()
        assert item['check'] in notes[0] and item['address'] == '127.0.0.1'
        assert receiver.pc_pairs.decide(item['id'], accept, clipboard)
        assert not receiver.pc_pairs.decide(item['id'], True)
        if accept:
            work.result(5)
        else:
            with pytest.raises(PeerError, match='拒绝'):
                work.result(5)
    return client


def test_pair_proof_channel_and_nonce_binding(tmp_path):
    key = pc_pairing.identity(tmp_path)
    auth = pc_pairing.proof(key, '1'*64, 'a'*43, 'files-v1')
    assert pc_pairing.verify(auth, '1'*64, 'a'*43).hex() == auth['key']
    for change in (dict(codec='pair'), dict(name='spoofed')):
        with pytest.raises(InvalidSignature):
            pc_pairing.verify(dict(auth, **change), '1'*64, 'a'*43)
    with pytest.raises(InvalidSignature):
        pc_pairing.verify(auth, '1'*64, 'b'*43)


def test_pair_deny_pin_and_revoke(service):
    peer = approved(service, accept=False)
    assert not peer.book.exists() and not service[3] and not service[4]
    peer = approved(service)
    peer.prepare(lambda _: pytest.fail('unexpected second prompt'))
    assert peer.listing() == ([], False)
    service[0].pc_pairs.revoke()
    with pytest.raises(PeerError, match='重新授权'):
        peer.listing()
    pc_pairing.write_map(peer.book, {peer.address: '0'*64})
    with pytest.raises(PeerError, match='证书'):
        peer.prepare(print, True)
    assert not service[0].pc_pairs.reviews()


def test_pc_file_roundtrip_and_collision(service):
    peer = approved(service)
    source = peer.data / '说明 文档.dat'
    source.write_bytes(bytes(range(256)) * 890)
    progress = []
    def tick(*items):
        progress.append(items)
    assert peer.upload(source, tick) == source.name
    assert peer.upload(source, tick) == '说明 文档 (1).dat'
    rows, more = peer.listing()
    assert len(rows) == 2 and not more
    result = peer.download(source.name, peer.data, tick)
    assert result != source and result.read_bytes() == source.read_bytes()
    assert len(progress) >= 9 and progress[-1][1] == source.stat().st_size
    with pytest.raises(PeerError):
        peer.download('../credentials/key.pem', peer.data, tick)
    with pytest.raises(PeerError, match='剪贴板'):
        peer.connect('clipboard-v1')


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('advertise', [False, True])
def test_local_ime_with_optional_mac_caret_over_tls(tmp_path, service, monkeypatch, split, advertise):
    """Coalesced caret and traffic reports must not race the next Tk paint."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tests.test_office_server import FakeCapture, FakeInput
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_ime import (CanvasComposition, WM_IME_STARTCOMPOSITION, WM_IME_COMPOSITION,
                                GCS_COMPSTR, GCS_RESULTSTR)

    host, _, _, _, inputs, *_ = service
    setup_display(host)
    edited = threading.Event()
    apply, read, send = FakeInput.apply, FakeCapture.read, host._write

    def receive(fake, value):
        apply(fake, value)
        if value['type'] == 'text':
            edited.set()

    async def pixels(fake):
        image, pointer = await read(fake)
        if edited.is_set():
            image.paste('#ffff55', (47, 21, 48, 39))
        return image, pointer

    async def labelled(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'ready':
            caps = value.get('capabilities', []) + (['ime-caret-v1'] if advertise else [])
            value = dict(value, platform='macos', capabilities=caps)
        result = await send(writer, lock, kind, value, *args, **kwargs)
        if kind == b'F' and value[1] & 2 and edited.is_set():
            seq = int.from_bytes(value[2:6], 'big')
            status = dict(type='status', role='display', width=80, height=80)
            await send(writer, lock, b'J', dict(status, sequence=seq, caret=[47, 21, 18]))
            await send(writer, lock, b'J', dict(status, fps=30))
        return result

    monkeypatch.setattr(FakeInput, 'apply', receive)
    monkeypatch.setattr(FakeCapture, 'read', pixels)
    monkeypatch.setattr(host, '_write', labelled)
    desk = Desktop(approved(service), ack_on_paint=True, split=split)
    _, other, viewer = pair_of_windows(tmp_path)
    viewer.desktop = desk
    viewer.controls = Controls(desk.send, platform='macos')
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration(strategy='office'))
        try:
            viewer.frame = desk.frames.get(timeout=5)
            assert desk.presented(viewer.frame[0]) and desk.split_input == split
            assert desk.receiver.platform == 'macos'
            assert desk.receiver.supports('ime-caret-v1') is advertise
            for down in (True, False):
                viewer.click(SimpleNamespace(x=17, y=30), 1, down)
            wait_for(lambda: inputs and sum(e['type'] == 'button' for e in inputs[0].events) == 2)
            presses = list(inputs[0].events)
            assert [e['down'] for e in presses if e['type'] == 'button'] == [True, False]
            assert presses[0] == dict(type='move_abs', x=17, y=30)
            viewer.native.position_ime.assert_called_with((17, 21, 18))
            reader = Mock(return_value='合成输入')
            ime = CanvasComposition(reader, viewer.commit, Mock())
            ime.process(11, WM_IME_STARTCOMPOSITION, 0)
            ime.process(11, WM_IME_COMPOSITION, GCS_COMPSTR)
            assert not reader.called and not edited.is_set()
            ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
            assert edited.wait(4)
            viewer.frame = desk.frames.get(timeout=5)
            if advertise:
                wait_for(lambda: desk.ime_hint is not None)
            assert desk.presented(viewer.frame[0])
            viewer.rendered, viewer.render_bounds = viewer.frame[1], viewer.bounds()
            viewer.paint()
            viewer.native.position_ime.assert_called_with((47 if advertise else 17, 21, 18))
            assert inputs[0].events == presses + [dict(type='text', text='合成输入')]
            assert not other.desktop._take_commands() and not task.done()
        finally:
            desk.cancel()
        task.result(timeout=4)


def test_pc_desktop_inputs_clipboard_and_disconnect(service, monkeypatch):
    receiver, _, _, captures, inputs, _, data = service
    displays = setup_display(receiver)
    peer = approved(service, clipboard=True)
    desk = Desktop(peer)
    other = Peer(peer.data, peer.address, peer.port)
    values = {'MainThread':'本机文件', 'remote':'对方的文字'}
    def fake(value=None):
        key = 'MainThread' if threading.current_thread() is threading.main_thread() else 'remote'
        if value is not None:
            values[key] = value
        return values[key]
    monkeypatch.setattr(pc_clipboard, 'clipboard', fake)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            wait_for(lambda: task.done() or not desk.frames.empty())
            if task.done():
                task.result()
            _, image, _ = desk.frames.get_nowait()
            assert image.size == (80, 80)
            assert not displays[0].calls[-1][2]
            controls = Controls(desk.send)
            controls.button(1, True, (13, 36))
            controls.button(1, False, (16, 22))
            controls.key(13, 0x11c0000, True)
            desk.send(dict(type='text', text='输入法😀'))
            wait_for(lambda: inputs and any(e.get('text') for e in inputs[0].events))
            assert {'type':'key','code':0x19c,'down':True} in inputs[0].events
            assert inputs[0].events[0] == dict(type='move_abs', x=13, y=36)
            revision = [10]
            monkeypatch.setattr(pc_clipboard, 'sequence', lambda: revision[0])
            def copy():
                values['remote'] = '新的选区'
                revision[0] += 1
            pc_clipboard.exchange(other, False, print, copy=copy)
            assert values['MainThread'] == '新的选区'
            for push in (False, True):
                values['MainThread'], values['remote'] = '本地文字', '远端文字'
                pc_clipboard.exchange(other, push, print)
                assert values['MainThread'] == values['remote'] == ('本地文字' if push else '远端文字')
            source = data/'示例.txt'
            source.write_text('这是文件', encoding='utf-8')
            values['MainThread'] = [source]
            pc_clipboard.exchange(other, True, print)
            assert values['remote'][0].parent == data/'Transfers'
            pc_clipboard.exchange(other, False, print)
            assert values['MainThread'][0].parent == peer.data/'Transfers'
            assert values['MainThread'][0].read_bytes() == source.read_bytes()
            desk.send(configuration('auto', True))
            wait_for(lambda: displays[0].calls[-1][2])
            receiver.pc_pairs.revoke()
            with pytest.raises(PeerError, match='撤销'):
                task.result(5)
        finally:
            peer.cancel()
    wait_for(lambda: displays[0].closed and any(e.get('down') is False and e['type']=='key'
                                               for e in inputs[0].events))


def test_pc_clipboard_requires_explicit_permission(service, monkeypatch):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)
    desk = Desktop(peer)
    other = Peer(peer.data, peer.address, peer.port)
    monkeypatch.setattr(pc_clipboard, 'clipboard', lambda *a: pytest.fail('Unapproved clipboard read'))
    with ThreadPoolExecutor(1) as pool:
        pool.submit(desk.run, configuration())
        try:
            desk.frames.get(timeout=4)
            with pytest.raises(PeerError, match='剪贴板'):
                pc_clipboard.exchange(other, False, print)
        finally:
            peer.cancel()


def test_pc_full_duplex_during_constant_updates(service):
    """Keep TLS busy in both directions across heartbeat and revocation checks."""
    from tests.test_office_server import FakeCapture
    receiver, _, _, _, inputs, _, data = service
    setup_display(receiver)

    class Moving(FakeCapture):
        async def read(self):
            image, _ = await super().read()
            image.putpixel((self.reads % 80, 6), (255, 0, 0))
            return image, (self.reads % 80, 17, True)
    receiver.capture_factory = Moving
    peer = approved(service)
    desk = Desktop(peer)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            desk.frames.get(timeout=4)
            start = time.monotonic()
            count = 0
            while time.monotonic() - start < 2.4:
                if task.done():
                    task.result()
                desk.send(dict(type='move_abs', x=count % 80, y=20))
                if count % 7 == 0:
                    desk.send(dict(type='key', code=65, down=True))
                    desk.send(dict(type='key', code=65, down=False))
                count += 1
                time.sleep(.012)
            wait_for(lambda: sum(1 for e in inputs[0].events if e['type']=='key') == 2*((count+6)//7))
            assert desk.frames.get(timeout=2)[0] > 20
            receiver.pc_pairs.revoke()
            with pytest.raises(PeerError, match='撤销'):
                task.result(4)
        finally:
            peer.cancel()
    assert 'stage=authorization code=-4' in (data/'office.log').read_text()


def test_pc_delta_batches_scroll_cache_cursor_and_bounds():
    enc, dec = TileEncoder(), Decoder()
    image = Image.frombytes('RGB', (300, 291), hashlib.shake_256(b'pixels').digest(300 * 291 * 3))
    sequence = [image, image.crop((0, 77, 300, 368)), Image.new('RGB', (300, 291), 'green')]
    for i, expected in enumerate(sequence):
        frames = enc.encode(expected)
        if not i:
            assert len(frames) > 1
        for packet in frames[:-1]:
            assert dec.decode(b'F', packet) is None
        _, actual, _ = dec.decode(b'F', frames[-1])
        assert expected.tobytes() == actual.tobytes()
    assert enc.stats['copies'] and enc.stats['references']
    _, same, cursor = dec.decode(b'F', enc.encode(expected, (4, 7, True))[0])
    assert same is actual and cursor == (4, 7, True)
    with pytest.raises(PeerError):
        dec.decode(b'F', frames[0] + b'x')


def test_pc_h264_odd_geometry():
    from windows.office_adaptive import VIDEO_HEADER
    from windows.office_video import H264Encoder
    encoder = H264Encoder(127, 71)
    decoder = Decoder()
    try:
        for seq in range(4):
            raw = encoder.encode(Image.new('RGB', (127,71), '#112244'))
            frame = VIDEO_HEADER.pack(1, 3 if not seq else 2, seq, 127, 71, 0, 0, 0, len(raw))
            assert decoder.decode(b'H', frame + raw)[1].size == (127, 71)
    finally:
        encoder.close()


def test_pc_scancodes_keypad_release_and_mouse_geometry():
    events = []
    def native_send(count, values, size):
        events.extend((v.ki.wScan, v.ki.dwFlags) for v in values)
        return count
    target = OfficeInput(NativeInput(send_input=native_send))
    control = Controls(SharedInputArbiter(target).owner('pc').apply)
    for scan in (0x1c, 0x11c, 0x11d, 0x2a, 0x4f):
        control.key(13, scan << 16, True)
    control.release()
    assert events[:5] == [(28, 8), (28, 9), (29, 9), (42, 8), (79, 8)]
    assert len(events) == 10 and not target.keys
    assert fit((1920,1080), (800,800)) == (0,175,800,450)
    assert map_point((800,800), (1920,1080), 799, 624) == (1919,1079)
    assert map_point((800,800), (1920,1080), 0, 174) is None
    assert map_point((800,800), (1920,1080), -20, 170, True) == (0,0)
    assert address_of('192.0.2.20:47993') == '192.0.2.20'
    with pytest.raises(PeerError):
        address_of('http://example.com')


def test_discovery_retries_and_rejects_wrong_nonce(monkeypatch):
    from windows import pc_client, lan_discovery
    import socket
    from types import SimpleNamespace
    now = [0]
    replies = []
    sent = []

    class Socket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def setsockopt(self, *args): pass
        def settimeout(self, timeout): pass
        def sendto(self, raw, destination):
            sent.append(destination)
            valid = lan_discovery.RESPONSE + raw[len(lan_discovery.QUERY):]
            replies.extend([(valid, ('192.0.2.1', 47994)), (valid, ('192.0.2.2', 47994)),
                            (valid, ('192.0.2.3', 47995)), (valid+b'!', ('192.0.2.4', 47994))])
        def recvfrom(self, length):
            now[0] += .12
            if replies:
                return replies.pop()
            raise socket.timeout()
    monkeypatch.setattr(pc_client, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(socket, 'socket', lambda *a: Socket())
    assert pc_client.discover(['192.0.2.1']) == ['192.0.2.2']
    assert len(sent) >= 2


def test_client_rejects_bad_hash_and_does_not_publish(tmp_path):
    import io
    import struct
    class Data:
        exact = io.BytesIO(struct.pack('!I', 4) + b'data' + bytes(4)).read
        def receive(self, expected):
            return dict(type=expected, size=4, sha256='1'*64)
    with pytest.raises(PeerError, match='校验'):
        Peer(tmp_path, '192.0.2.1').read_file(Data(), 'test.txt', tmp_path, print)
    assert not list(tmp_path.iterdir())


def test_host_approval_dispatch_and_single_pc_revoke(service):
    from windows.host_runtime import HostRuntime
    runtime = HostRuntime(service[-1]/'unused.exe', service[-1])
    runtime.office = service[0]
    runtime.pending = lambda: []
    peer = Peer(runtime.data/'client', '127.0.0.1', runtime.office.port)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(peer.prepare, lambda note: None)
        wait_for(runtime.approval_requests)
        item, = runtime.approval_requests()
        assert item['id'].startswith('pc-') and runtime.approve_request(item['id'], True)
        pending.result(3)
    key, = runtime.office.pc_pairs.devices()
    assert runtime.office.pc_pairs.devices()[key]['clipboard'] is True
    runtime.office.pc_pairs.remove(key)
    with pytest.raises(PeerError, match='重新授权'):
        peer.listing()


def test_windows_clipboard_layout_in_private_memory(monkeypatch, tmp_path):
    """Run the actual Win32 memory layout and DragQueryFileW against private data only."""
    import ctypes as c
    import os
    from unittest.mock import Mock
    if os.name != 'nt':
        pytest.skip('Windows memory layout')
    load = c.WinDLL
    user = Mock()
    values = {}
    kernel = load('kernel32')
    kernel.GlobalFree.argtypes = [c.c_void_p]
    def empty():
        for handle in values.values():
            kernel.GlobalFree(handle)
        values.clear()
        return True
    def publish(fmt, handle):
        values[fmt] = handle
        return handle
    user.EmptyClipboard.side_effect = empty
    user.SetClipboardData.side_effect = publish
    user.GetClipboardData.side_effect = values.get
    user.IsClipboardFormatAvailable.side_effect = lambda fmt: fmt in values
    def private(name, **opts):
        if name == 'user32':
            return user
        assert name in ('kernel32', 'shell32')
        return load(name, **opts)
    monkeypatch.setattr(c, 'WinDLL', private)
    try:
        for value in ('中文 😀\r\nCopy', [tmp_path/'测试文件.txt', tmp_path/'123.bin']):
            user.GetClipboardSequenceNumber.return_value = -123
            revision = pc_clipboard.clipboard(value)
            if isinstance(value, str):
                assert revision == pc_clipboard.sequence() == 2**32-123
            assert pc_clipboard.clipboard() == value
            user.GetClipboardData.reset_mock()
            guard = Mock()
            if isinstance(value, str):
                assert pc_clipboard.clipboard(text_guard=guard) == value
                user.GetClipboardData.assert_called_once_with(13)
            else:
                with pytest.raises(ValueError, match='文件传输'):
                    pc_clipboard.clipboard(text_guard=guard)
                user.GetClipboardData.assert_not_called()
            guard.assert_called_once_with()
            with pytest.raises(ValueError, match='changed'):
                pc_clipboard.clipboard('newer', text_guard=Mock(side_effect=ValueError('changed')))
            assert pc_clipboard.clipboard() == value
        from windows.mobile_paste import prepare
        data = prepare('私有测试😀'.encode(), '<b>私有测试😀</b>'.encode())
        user.RegisterClipboardFormatW.return_value = 0xc001
        user.GetClipboardSequenceNumber.return_value = 1001
        assert pc_clipboard.clipboard(data) == (True, 1001)
        user.RegisterClipboardFormatW.assert_called_once_with('HTML Format')
        assert list(values) == [0xc001, 13]
        assert pc_clipboard.clipboard() == '私有测试😀'
        h = values[0xc001]
        kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [c.c_void_p]
        kernel.GlobalLock.restype = c.c_void_p
        ptr = kernel.GlobalLock(h)
        try:
            assert c.string_at(ptr, len(data.html)) == data.html
        finally:
            kernel.GlobalUnlock(h)
    finally:
        empty()
