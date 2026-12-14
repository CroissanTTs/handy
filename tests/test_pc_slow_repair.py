"""Isolated replay and loopback for incomplete desktop frames on a slow link."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from types import SimpleNamespace
import threading
from unittest.mock import Mock

import pytest
from PIL import Image

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from tests.test_pc_traffic import jpeg
from windows import office_server, pc_client, pc_desktop
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, TileEncoder
from windows.pc_client import Channel, Peer, StreamLost
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


def state(size):
    return dict(type='state', display=True, width=size[0], height=size[1])


def fake_clock(monkeypatch):
    now = [0.]
    clock = SimpleNamespace(monotonic=lambda: now[0], perf_counter=lambda: now[0])
    monkeypatch.setattr(pc_client, 'time', clock)
    monkeypatch.setattr(pc_desktop, 'time', clock)
    return now


def pending(tmp_path, size=(256, 160)):
    desk = Desktop(Peer(tmp_path, 'receiver.invalid'), ack_on_paint=True)
    desk.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input']))
    desk._display_state(state((128, 64)))
    desk._display_state(state(size))
    assert desk.waiting_for_frame
    return desk


def test_resize_receives_one_large_jpeg_across_stall_windows_without_early_ack(
        service, monkeypatch):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)
    now = fake_clock(monkeypatch)
    desk = Desktop(peer, ack_on_paint=True, split=False)  # Scripted v3.
    first, replacement = jpeg(1, (128, 64)), jpeg(2, (640, 360))
    assert len(replacement) > 200000
    seen = []
    step = [0]
    read = receiver._read

    async def observe(*args, **kwargs):
        event = await read(*args, **kwargs)
        if event['type'] not in ('pc_auth', 'config'):
            seen.append(event)
        return event

    async def scripted(writer, lock, encoder, closing, ready, view):
        await receiver._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3',
                              tile=64, platform='macos', capabilities=['input']))
        await receiver._write(writer, lock, b'J', state((128, 64)))
        encoder.policy.sent(1, len(first))
        writer.write(first)
        ready.set()
        await writer.drain()
        while encoder.policy.delivery()[0]:
            await asyncio.sleep(.005)
        await receiver._write(writer, lock, b'J', state((640, 360)))
        await receiver._write(writer, lock, b'J', dict(type='ping'))
        start = 0
        for n, end in enumerate((32768, 65536, 131072, 196608, len(replacement)), 1):
            while step[0] < n:
                await asyncio.sleep(.005)
            if n == 5:
                encoder.policy.sent(2, len(replacement))
            writer.write(replacement[start:end])
            await writer.drain()
            start = end
        await closing.wait()

    monkeypatch.setattr(receiver, '_frames_v2', scripted)
    monkeypatch.setattr(receiver, '_read', observe)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', 30)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            assert desk.presented(desk.frames.get(timeout=4)[0])
            wait_for(lambda: dict(type='pong') in seen)
            for n, end in enumerate((32768, 65536, 131072, 196608), 1):
                now[0] = n * 16
                step[0] = n
                wait_for(lambda: task.done() or desk.metrics()['media_bytes'] == len(first) + end)
                if task.done():
                    task.result()
                desk.send(dict(type='text', text='stale'))
                assert desk.waiting_for_frame and desk.frames.empty()
                assert not desk.presented(2)
                assert desk.metrics()['decoded_frames'] == 1
            now[0], step[0] = 80, 5
            wait_for(lambda: task.done() or not desk.frames.empty())
            if task.done():
                task.result()
            seq, image, _ = desk.frames.get_nowait()
            assert seq == 2 and image.size == (640, 360) and desk.waiting_for_frame
            assert seen == [dict(type='ack', sequence=1), dict(type='pong')]
            assert desk.presented(seq) and not desk.waiting_for_frame
            desk.send(dict(type='text', text='fresh'))
            wait_for(lambda: dict(type='text', text='fresh') in seen)
            assert seen[-2:] == [dict(type='ack', sequence=2), dict(type='text', text='fresh')]
            assert not task.done()
        finally:
            peer.cancel()


def test_slow_windows_packet_keeps_lease_without_interleaving_ping_or_early_ack(
        service, monkeypatch):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True, split=False)  # Scripted v3.
    image = jpeg(1, (256, 160))
    events = []
    read = receiver._read
    sent = threading.Event()

    async def observe(*args, **kwargs):
        value = await read(*args, **kwargs)
        if value['type'] in ('pong', 'ack'):
            events.append((value['type'], sent.is_set()))
        return value

    async def scripted(writer, lock, encoder, closing, ready, view):
        await receiver._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3',
                              tile=64, platform='windows', capabilities=['input']))
        await receiver._write(writer, lock, b'J', state((256, 160)))
        async with lock:
            ready.set()
            for i in range(15):
                start, end = i * 1024, (i + 1) * 1024
                writer.write(image[start:end])
                await writer.drain()
                await asyncio.sleep(.1)
            encoder.policy.sent(1, len(image))
            writer.write(image[end:])
            sent.set()
            await writer.drain()
        await closing.wait()

    monkeypatch.setattr(receiver, '_frames_v2', scripted)
    monkeypatch.setattr(receiver, '_read', observe)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .045)
    monkeypatch.setattr(office_server, 'PEER_TIMEOUT', .97)
    monkeypatch.setattr(pc_desktop, 'MEDIA_PONG_INTERVAL', .24)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            wait_for(lambda: task.done() or not desk.frames.empty())
            if task.done():
                task.result()
            assert sent.is_set() and desk.presented(desk.frames.get_nowait()[0])
            wait_for(lambda: ('ack', True) in events)
            assert 3 <= events.count(('pong', False)) <= 8
            assert ('ack', False) not in events and not task.done()
            assert not service[4][0].events
        finally:
            peer.cancel()


def video_header(*, width=256, flags=3, version=1, x=0, visible=0, size=8192):
    return VIDEO_HEADER.pack(version, flags, 7, width, 160, x, 0, visible, size)


@pytest.mark.parametrize('kind,head,body', [
    (b'V', video_header(), b''),
    (b'V', video_header(width=128), b'\xff\xd8'),
    (b'V', video_header(version=2), b'\xff\xd8'),
    (b'V', video_header(visible=2), b'\xff\xd8'),
    (b'V', video_header(x=256), b'\xff\xd8'),
    (b'V', video_header(flags=1), b'\xff\xd8'),
    (b'V', video_header(size=8191), b'\xff\xd8'),
    (b'V', video_header(), b'not jpeg'),
    (b'H', video_header(), b'not annex b'),
    (b'H', video_header(flags=2), b'\x00\x00\x01\x41'),
    (b'F', HEADER.pack(1, 2, 7, 256, 160, 2, 3, 1, 0, 0), b'x'),
    (b'F', HEADER.pack(1, 2, 7, 256, 160, 2, 3, 1, 0, 1), b'x'),
    (b'F', HEADER.pack(1, 3, 7, 256, 160, 2, 3, 1, 0, 4097), b'x'),
    (b'F', HEADER.pack(1, 3, 7, 256, 160, 2, 3, 1, 2, 1), b'x'),
    (b'F', HEADER.pack(1, 3, 7, 256, 160, 2, 3, 1, 0, 600), b'x'),
])
def test_ineligible_prefix_never_extends_repair_or_sends_pong(tmp_path, monkeypatch, kind, head, body):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    desk.receiver = ReceiverFeatures(dict(platform='windows'))
    now[0] = 34
    desk._receiving(kind, memoryview(head + body), len(head) + 8192, 34)
    assert not desk._take_commands() and desk.waiting_for_frame
    now[0] = 36
    with pytest.raises(StreamLost, match='新画面'):
        desk._take_commands()


@pytest.mark.parametrize('platform', ['windows', 'macos', ''])
def test_only_windows_gets_throttled_media_pongs(tmp_path, monkeypatch, platform):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    desk.receiver = ReceiverFeatures(dict(platform=platform))
    packet = jpeg(11)
    sent = []
    for i in range(100):
        now[0] = i / 10
        desk._receiving(b'V', memoryview(packet)[5:64 + i], len(packet) - 5, now[0])
        for event in desk._take_commands():
            assert event == dict(type='pong')
            sent.append(now[0])
    assert sent == ([3, 6, 9] if platform == 'windows' else [])
    assert desk.waiting_for_frame and desk.frames.empty()


@pytest.mark.parametrize('meter', [True, False])
def test_wakeup_without_new_bytes_cannot_refresh_an_incomplete_frame(tmp_path, monkeypatch, meter):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    packet = jpeg(8)
    sock = Mock()
    sock.pending.return_value = True

    def read(_):
        if now[0] == 0:
            now[0] = 14
            return packet[:137]
        now[0] += 12
        if now[0] > 60:
            pytest.fail('wakeup refreshed a stalled frame')
        raise BlockingIOError()

    sock.recv.side_effect = read
    monkeypatch.setattr(pc_client.select, 'select', lambda r, w, e, t: (r, w, []))
    channel = Channel(sock, traffic=desk.traffic if meter else None)
    stream = channel.duplex(desk._take_commands, desk.peer.cancelled, desktop_stream=True,
                            on_partial=desk._receiving)
    with pytest.raises(StreamLost, match='新画面'):
        next(stream)
    assert now[0] == 50 and not sock.send.called
    assert desk.metrics()['media_bytes'] == (137 if meter else 0)


@pytest.mark.parametrize('start', [b'\x00\x00\x01\x67', b'\x00\x00\x00\x01\x67'])
def test_h264_reset_can_progress_after_resize_before_any_video_error(tmp_path, monkeypatch, start):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    now[0] = 25
    desk._receiving(b'H', video_header() + start, VIDEO_HEADER.size + 8192, 25)
    now[0] = 46
    assert not desk._take_commands() and desk.waiting_for_frame
    assert not desk.presented(7) and desk.frames.empty()


def test_fallback_ignores_video_progress_until_a_new_independent_frame(tmp_path, monkeypatch):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    desk.receiver = ReceiverFeatures(dict(platform='windows'))
    packets = Queue()
    packets.put((b'H', video_header(size=1) + b'?', 0, desk._generation))
    packets.put(None)
    monkeypatch.setattr(pc_desktop.Decoder, 'h264', Mock(side_effect=ValueError))
    desk._decode(packets, Mock())
    assert desk._take_commands() == [dict(type='video_error')]
    now[0] = 25
    desk._receiving(b'H', video_header() + b'\x00\x00\x00\x01\x67', VIDEO_HEADER.size + 8192, 25)
    assert not desk._take_commands() and desk.waiting_for_frame
    now[0] = 36
    with pytest.raises(StreamLost, match='新画面'):
        desk._take_commands()


@pytest.mark.parametrize('different_seq,reset', [(False, False), (True, False), (False, True)])
def test_only_continuation_of_the_current_png_repair_counts(
        tmp_path, monkeypatch, different_seq, reset):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    tiles = TileEncoder()
    tiles.sequence = 6
    full, = tiles.encode(Image.new('RGB', (256, 160), 'orange'))
    first = HEADER.pack(1, 1, 7, 256, 160, 0, 0, 0, 0, 0)
    rest = full[:1] + bytes([3 if reset else 2]) + (8 if different_seq else 7).to_bytes(4, 'big') + full[6:]

    def reads():
        yield b'F', first, 0, desk._generation
        now[0] = 24
        desk._receiving(b'F', rest[:64], len(rest), 24)
        now[0] = 43
        if different_seq or reset:
            with pytest.raises(StreamLost, match='新画面'):
                desk._take_commands()
        else:
            assert not desk._take_commands() and not desk.presented(7)
            yield b'F', rest, 43, desk._generation
        yield None

    packets = Mock()
    packets.get.side_effect = reads()
    desk._decode(packets, Mock())
    assert not desk.error and desk.waiting_for_frame
    if different_seq or reset:
        assert desk.frames.empty()
    else:
        assert desk.frames.get_nowait()[0] == 7 and desk.presented(7)


def test_complete_tile_fragment_for_the_old_size_cannot_extend_the_repair(tmp_path, monkeypatch):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    old, = TileEncoder().encode(Image.new('RGB', (128, 64), 'navy'))
    fragment = old[:1] + bytes([1]) + old[2:]
    now[0] = 32
    packets = Queue()
    packets.put((b'F', fragment, now[0], desk._generation))
    packets.put(None)
    desk._decode(packets, Mock())
    assert isinstance(desk.error, pc_client.PeerError) and '尺寸' in str(desk.error)
    assert desk.peer.cancelled.is_set() and desk._repair_progress == 0
    assert desk.waiting_for_frame and desk.frames.empty() and not desk.presented(1)


def test_first_new_bytes_after_a_stall_do_not_resurrect_expired_repair(tmp_path, monkeypatch):
    now = fake_clock(monkeypatch)
    desk = pending(tmp_path)
    now[0] = 36
    with pytest.raises(StreamLost, match='新画面'):
        desk._receiving(b'V', video_header() + b'\xff\xd8', VIDEO_HEADER.size + 8192, 36)
    assert desk.waiting_for_frame and not desk.peer.cancelled.is_set()
