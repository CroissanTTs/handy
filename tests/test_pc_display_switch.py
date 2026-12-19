"""Replacing a display must retire its input coordinates and pending UI paints."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading

from PIL import Image
import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, TileEncoder
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, Decoder, configuration


def test_transition_drops_unwritten_actions_and_releases_only_dispatched_controls(tmp_path):
    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    key = dict(type='key', code=17, down=True)
    button = dict(type='pointer_button', button=1, x=21, y=23, down=True)
    desk.send(key)
    desk.send(button)
    assert desk._take_commands() == [key, button]
    for event in (dict(key, down=False), dict(type='text', text='stale'),
                  dict(type='move_abs', x=10, y=10), dict(type='ack', sequence=1),
                  dict(type='key', code=70, down=True), dict(type='pong')):
        desk.send(event)
    desk._display_state(dict(width=128, height=64, display=True))
    desk._display_state(dict(width=160, height=90, display=True))
    desk._display_state(dict(width=100, height=80, display=True))
    desk.send(button)
    desk.send(dict(type='text', text='while waiting'))
    dispatched = desk._take_commands()
    assert [item for item in dispatched if item['type'] != 'pong'] == [
        dict(type='button', button=1, down=False), dict(key, down=False)]
    assert dispatched.count(dict(type='pong')) == 1
    assert not desk._take_commands()


@pytest.mark.parametrize('change', ['resize', 'fallback'])
def test_paint_barrier_over_tls_releases_old_controls_and_waits_for_replacement(service, monkeypatch, change):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True, split=False)  # Scripted Mac v3.
    begun, proceed, finish = (threading.Event() for _ in range(3))
    seen = []
    original = receiver._read

    async def read(*args, **kwargs):
        event = await original(*args, **kwargs)
        if event['type'] not in ('pc_auth', 'config'):
            seen.append(event)
        return event

    monkeypatch.setattr(receiver, '_read', read)
    initial = (128, 64)
    size = (240, 128) if change == 'resize' else initial
    source = Image.new('RGB', initial, 'navy')
    final = Image.new('RGB', size, 'orange')
    first, = TileEncoder().encode(source)
    tiles = TileEncoder()
    tiles.sequence = 6
    reset, = tiles.encode(final)
    # Split a reset at an actual packet boundary. No display until flags=2.
    fragment = HEADER.pack(1, 1, 7, *size, 0, 0, 0, 0, 0)
    last = reset[:1] + bytes([2]) + reset[2:]
    broken = VIDEO_HEADER.pack(1, 3, 3, *initial, 0, 0, 0, 1) + b'?'
    cursor = HEADER.pack(1, 2, 4, *initial, 1, 2, 1, 0, 0)
    old = HEADER.pack(1, 2, 2, *initial, 3, 4, 1, 0, 0)

    async def script(writer, lock, encoder, closing, ready, view):
        async def emit(kind, value, sequence=None):
            if sequence is not None:
                encoder.policy.sent(sequence, len(value) + 5)
            await receiver._write(writer, lock, kind, value, queued=ready.set if sequence == 1 else None)

        async def state(geometry):
            await emit(b'J', dict(type='state', display=True, width=geometry[0], height=geometry[1]))

        await emit(b'J', dict(type='ready', codec='adaptive-v3', platform='macos', tile=64,
                              width=128, height=64, fps_limit=24, capabilities=['input']))
        await state(initial)
        await emit(b'F', first, 1)
        while not begun.is_set():
            await asyncio.sleep(.005)
        await emit(b'F', old, 2)
        while not proceed.is_set():
            await asyncio.sleep(.005)
        if change == 'fallback':
            await emit(b'H', broken, 3)
            await emit(b'F', cursor, 4)
            await emit(b'H', broken, 5)
        await state(size)
        await emit(b'F', fragment)
        await emit(b'J', dict(type='ping'))
        while not finish.is_set():
            await asyncio.sleep(.005)
        await emit(b'F', last, 7)
        await closing.wait()

    def reject_avc(*args):
        raise ValueError('synthetic decoder failure')

    monkeypatch.setattr(Decoder, 'h264', reject_avc)
    monkeypatch.setattr(receiver, '_frames_v2', script)
    held = dict(type='key', code=17, down=True)
    drag = dict(type='pointer_button', button=1, x=21, y=23, down=True)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            first_seq, snapshot, _ = desk.frames.get(timeout=4)
            assert desk.presented(first_seq)
            desk.send(held)
            desk.send(drag)
            wait_for(lambda: drag in seen)
            begun.set()
            # The UI dequeues a frame but its idle paint callback is delayed.
            delayed = desk.frames.get(timeout=4)[0]
            assert delayed == 2
            proceed.set()
            wait_for(lambda: dict(type='pong') in seen)
            wait_for(lambda: dict(held, down=False) in seen, seconds=2)
            assert not desk.presented(delayed)
            assert desk.frames.empty() and desk.waiting_for_frame
            desk.send(dict(type='text', text='stale'))
            desk.send(drag)
            finish.set()
            seq, current, _ = desk.frames.get(timeout=4)
            assert seq == 7 and current.tobytes() == final.tobytes()
            assert snapshot.tobytes() == source.tobytes()
            assert desk.waiting_for_frame
            desk.send(dict(type='text', text='not painted'))
            assert desk.presented(seq) and not desk.waiting_for_frame
            desk.send(dict(type='text', text='fresh'))
            wait_for(lambda: dict(type='text', text='fresh') in seen)
            assert [m['sequence'] for m in seen if m['type'] == 'ack'] == [1, 7]
            assert [m['text'] for m in seen if m['type'] == 'text'] == ['fresh']
            assert seen.count(dict(type='video_error')) == int(change == 'fallback')
            assert [m for m in seen if 'down' in m] == [
                held, drag, dict(type='button', button=1, down=False), dict(held, down=False)]
            assert not task.done()
        finally:
            peer.cancel()


def test_ui_clears_stale_drag_and_move_before_restoring_control(tmp_path):
    from unittest.mock import Mock
    from windows.pc_controls import Controls
    from windows.pc_viewer import Viewer

    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    desk._display_state(dict(width=128, height=64, display=True))
    viewer = Viewer.__new__(Viewer)
    viewer.desktop = desk
    viewer.controls = Controls(desk.send)
    viewer.interactive, viewer.win_next, viewer.engaged = True, True, True
    viewer.closed = viewer.resume_wait = viewer.frame_wait = False
    viewer.native, viewer.window, viewer.canvas, viewer.note = Mock(), Mock(), Mock(), Mock()
    viewer.canvas.winfo_width.return_value = 320
    viewer.canvas.winfo_height.return_value = 240
    viewer.keyboard, viewer.marker, viewer.cursor = Mock(), Mock(), Mock()
    viewer.keyboard.get.return_value = True
    viewer.window.focus_get.return_value = viewer.canvas
    viewer.frame = (8, Image.new('RGB', (128, 64)), (21, 23, True))
    viewer.paint_ack, viewer.clip_job = 'pending-paint', None
    viewer.pending_move = (23, 27)
    viewer.controls.key(17, 0, True)
    viewer.controls.button(1, True, (21, 23))
    assert len(desk._take_commands()) == 2

    desk._display_state(dict(width=64, height=128, display=True))
    viewer.wait_for_display()
    viewer.focused()
    viewer.flush_move()
    assert not viewer.native.enabled and not viewer.win_next
    assert not viewer.controls.keys and not viewer.controls.buttons
    assert viewer.pending_move is None and viewer.paint_ack is None
    viewer.window.after_cancel.assert_called_once_with('pending-paint')
    assert viewer.point(Mock(x=1, y=1)) is None
    viewer.confirm_paint(8)
    viewer.native.position_ime.assert_not_called()
    assert desk.waiting_for_frame and viewer.frame_wait
    assert len(desk._take_commands()) == 2
    desk._pending[10] = (desk._started, 0)
    viewer.frame = (10, Image.new('RGB', (64, 128)), (0, 0, False))
    viewer.confirm_paint(10)
    assert not viewer.frame_wait and not desk.waiting_for_frame
    assert viewer.native.enabled and desk._take_commands() == [dict(type='ack', sequence=10)]
    # No old drag coordinates survive. The portrait frame is centered with
    # 100 px side bars, and its hidden pointer falls back to the image center.
    viewer.native.position_ime.assert_called_once_with((160, 111, 18))


def test_inflight_old_decode_cannot_replace_canvas_or_ack_after_resize(tmp_path, monkeypatch):
    from queue import Queue
    from unittest.mock import Mock

    old, new = (128, 64), (64, 128)
    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    desk.viewport = (48, 48)
    desk._display_state(dict(display=True, width=old[0], height=old[1]))
    packets = Queue()
    start, unblock = threading.Event(), threading.Event()
    decode = Decoder.decode

    def pause(decoder, kind, raw):
        if decoder.canvas is None and start.is_set():
            assert desk.preview == (None, None)
        frame = decode(decoder, kind, raw)
        if frame and frame[1].size == old:
            start.set()
            assert unblock.wait(3)
        return frame

    monkeypatch.setattr(Decoder, 'decode', pause)
    tiles = TileEncoder()
    base, = tiles.encode(Image.new('RGB', old, 'navy'))
    other, = tiles.encode(Image.new('RGB', new, 'green'))
    with ThreadPoolExecutor(1) as pool:
        worker = pool.submit(desk._decode, packets, Mock())
        try:
            packets.put((b'F', base, desk._started, desk._generation))
            assert start.wait(3)
            packets.put((b'F', base, desk._started, desk._generation))
            desk._display_state(dict(display=True, width=new[0], height=new[1]))
            packets.put((b'F', other, desk._started, desk._generation))
            unblock.set()
            seq, snapshot, _ = desk.frames.get(timeout=3)
            assert seq == 2 and snapshot.size == new
            assert desk.preview[0] is snapshot and desk.preview[1].size == (24, 48)
            assert not desk.presented(1) and desk.presented(2)
            assert not desk.error and desk._take_commands() == [dict(type='ack', sequence=2)]
        finally:
            unblock.set()
            packets.put(None)
            worker.result(timeout=3)


def test_video_error_retires_preview_until_an_independent_jpeg_is_painted(tmp_path, monkeypatch):
    from io import BytesIO
    from unittest.mock import Mock

    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    desk.viewport = 64, 32
    size = 128, 64
    initial, = TileEncoder().encode(Image.new('RGB', size, 'green'))
    jpeg = BytesIO()
    Image.new('RGB', size, 'red').save(jpeg, format='JPEG')
    payload = jpeg.getvalue()
    broken = VIDEO_HEADER.pack(1, 3, 2, *size, 0, 0, 0, 1) + b'?'
    replacement = VIDEO_HEADER.pack(1, 2, 3, *size, 0, 0, 0, len(payload)) + payload
    monkeypatch.setattr(Decoder, 'h264', Mock(side_effect=ValueError))

    def reads():
        yield b'F', initial, desk._started, 0
        assert desk.preview[0] is not None
        yield b'H', broken, desk._started, 0
        assert desk.preview == (None, None) and desk.frames.empty()
        assert not desk.presented(1) and desk.waiting_for_frame
        yield b'V', replacement, desk._started, 0
        yield None

    packets = Mock()
    packets.get.side_effect = reads()
    desk._decode(packets, Mock())
    assert not desk.error and desk.waiting_for_frame and desk.codec == 'jpeg'
    seq, image, _ = desk.frames.get_nowait()
    assert seq == 3 and desk.preview[0] is image and image.getpixel((0, 0))[0] > 250
    assert desk._take_commands() == [dict(type='video_error')]
    assert desk.presented(seq) and not desk.waiting_for_frame
    assert desk._take_commands() == [dict(type='ack', sequence=3)]


def test_waiting_for_repair_requires_actual_progress_even_if_pings_continue(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from windows import pc_desktop
    from windows.pc_client import StreamLost

    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    now = [0]
    monkeypatch.setattr(pc_desktop, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    for index in range(4):
        desk._display_state(dict(display=True, width=128 + index, height=64))
        desk.send(dict(type='pong'))
        assert desk._take_commands() == [dict(type='pong')]
        now[0] += 12
    with pytest.raises(StreamLost, match='新画面'):
        desk._take_commands()


def test_large_repair_can_exceed_stall_timeout_while_tiles_keep_arriving(tmp_path, monkeypatch):
    import random
    from types import SimpleNamespace
    from unittest.mock import Mock
    from windows import pc_desktop

    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    now = [0]
    clock = SimpleNamespace(monotonic=lambda: now[0], perf_counter=lambda: now[0])
    monkeypatch.setattr(pc_desktop, 'time', clock)
    desk._display_state(dict(display=True, width=128, height=64))
    desk._display_state(dict(display=True, width=256, height=256))
    image = Image.frombytes('RGB', (256, 256), random.Random(77).randbytes(256*256*3))
    chunks = TileEncoder().encode(image)
    assert len(chunks) >= 3

    def reads():
        for packet in chunks:
            now[0] += 20
            assert not desk._take_commands()
            yield b'F', packet, now[0], desk._generation
        now[0] += 40
        assert not desk._take_commands()
        yield None

    packets = Mock()
    packets.get.side_effect = reads()
    desk._decode(packets, Mock())
    assert not desk.error and desk.waiting_for_frame
    seq, shown, _ = desk.frames.get_nowait()
    assert shown.tobytes() == image.tobytes() and desk.presented(seq)
