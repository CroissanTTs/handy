"""Synthetic TLS endpoints only. Never capture a desktop or inject OS input."""
from concurrent.futures import ThreadPoolExecutor
import socket
import threading
import time

import pytest
from PIL import Image

from tests.test_office_server import FakeCapture, service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows.office_delta import HEADER
from windows.pc_client import PeerError, StreamWake
from windows.pc_desktop import Decoder, Desktop, configuration


class Moving(FakeCapture):
    async def read(self):
        image, _ = await super().read()
        image.putpixel((self.reads % 80, 7), (255, 0, 0))
        return image, (self.reads % 80, 7, True)


@pytest.mark.parametrize('poll_only', [False, True])
def test_input_during_blocked_decode_and_backpressure(service, monkeypatch, poll_only):
    receiver, _, _, _, inputs, _, _ = service
    setup_display(receiver)
    receiver.capture_factory = Moving
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True)
    if poll_only:
        def no_pair():
            raise OSError()
        monkeypatch.setattr(socket, 'socketpair', no_pair)
    entered, unblock = threading.Event(), threading.Event()
    original = Decoder.decode
    seen = []

    def held(decoder, kind, value):
        if len(seen) == 1:
            entered.set()
            assert unblock.wait(6)
        frame = original(decoder, kind, value)
        if frame is not None:
            seen.append(frame[0])
        return frame

    monkeypatch.setattr(Decoder, 'decode', held)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            first = desk.frames.get(timeout=4)
            assert desk.presented(first[0])
            assert entered.wait(3)
            # Let the four-packet queue fill. Input must still reach its owner.
            time.sleep(.25)
            for down in (True, False):
                desk.send(dict(type='key', code=65, down=down))
            desk.send(dict(type='move_abs', x=31, y=22))
            wait_for(lambda: len(inputs[0].events) == 3, seconds=2)
            assert [event.get('down') for event in inputs[0].events] == [True, False, None]
            assert inputs[0].events[-1]['x'] == 31 and len(seen) == 1
            unblock.set()
            wait_for(lambda: len(seen) >= 7)
            assert seen[:7] == list(range(first[0], first[0] + 7))
            assert desk.metrics()['skipped'] > 0
            latest = desk.frames.get(timeout=2)[0]
            assert desk.presented(latest)
            assert not desk.presented(first[0])
            desk.send(dict(type='key', code=66, down=True))
            wait_for(lambda: dict(type='key', code=66, down=True) in inputs[0].events)
            assert not task.done()
        finally:
            unblock.set()
            peer.cancel()
    # A shared v3 receiver releases only keys owned by this session.
    wait_for(lambda: dict(type='key', code=66, down=False) in inputs[0].events)
    assert desk.wake is None


def test_display_ack_follows_application_and_is_cumulative(service):
    receiver, _, _, _, inputs, _, data = service
    setup_display(receiver)
    # A pending startup preview holds back a full PNG repair. Cursor-only
    # packets can still arrive, and a later applied sequence confirms both.
    receiver.capture_factory = Moving
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True)

    def acked():
        return 'first_render_ack_ms=' in (data/'office.log').read_text()

    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            first = desk.frames.get(timeout=4)
            final = desk.frames.get(timeout=4)
            desk.send(dict(type='move_abs', x=4, y=9))
            wait_for(lambda: inputs[0].events)
            assert not acked() and not desk.presented(900000)
            assert desk.presented(final[0])
            assert not desk.presented(first[0]) and not desk.presented(final[0])
            wait_for(acked)
            assert desk.metrics()['media_bytes'] > 0
            assert not task.done()
        finally:
            peer.cancel()
    assert not desk.presented(final[0])


def test_mac_small_frame_window_coalesces_only_after_decode_across_wrap(service, monkeypatch):
    """Exercise the Apple build 16 wire contract on our real PC TLS pipeline."""
    import asyncio
    from windows.office_delta import TileEncoder

    receiver = service[0]
    setup_display(receiver)
    desk = Desktop(approved(service), ack_on_paint=True, split=False)  # Scripted Mac v3.
    image = Image.new('RGB', (128, 64), 'navy')
    tiles = TileEncoder()
    tiles.sequence = 0xfffffffa
    packets = [tiles.encode(image, (0, 0, True))[0]]
    for index in range(8):
        left = (index % 2) * 64
        color = ['red', 'green', 'red', 'yellow'][index // 2]
        image.paste(color, (left, 0, left + 64, 64))
        packet, = tiles.encode(image, (index + 1, 3, True))
        assert packet[1] == 2
        packets.append(packet)
    assert tiles.stats['references'] >= 4
    assert sum(len(p) + 5 for p in packets[1:]) <= 16000
    confirmed = threading.Event()
    acks = []
    read = receiver._read

    async def record(*args, **kwargs):
        msg = await read(*args, **kwargs)
        if msg.get('type') == 'ack':
            acks.append(msg['sequence'])
        return msg

    async def burst(writer, lock, encoder, closing, ready, view):
        await receiver._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3',
                              tile=64, width=128, height=64, fps_limit=24, platform='macos',
                              capabilities=['input', 'files-v1']))
        for batch in (packets[:1], packets[1:]):
            for packet in batch:
                sequence = HEADER.unpack_from(packet)[2]
                encoder.policy.sent(sequence, len(packet) + 5)
                await receiver._write(writer, lock, b'F', packet, queued=ready.set)
            while encoder.policy.delivery()[0]:
                await asyncio.sleep(.005)
        confirmed.set()
        await closing.wait()

    monkeypatch.setattr(receiver, '_read', record)
    monkeypatch.setattr(receiver, '_frames_v2', burst)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('auto', rate=256))
        try:
            first = desk.frames.get(timeout=4)
            assert first[0] == 0xfffffffb and desk.presented(first[0])
            # No UI paint while an eight-packet window arrives. The decode
            # queue holds four packets, but later packets depend on earlier tiles.
            wait_for(lambda: desk.metrics()['skipped'] == 7)
            last = desk.frames.get(timeout=4)
            assert desk.receiver.platform == 'macos'
            assert last[0] == 3 and last[2] == (8, 3, True)
            assert last[1].tobytes() == image.tobytes()
            assert acks == [first[0]] and not desk.presented(2)
            assert desk.presented(last[0]) and not desk.presented(last[0])
            assert confirmed.wait(3) and acks == [first[0], 3]
            assert not task.done()
        finally:
            desk.peer.cancel()


@pytest.mark.parametrize('copies,patches', [(1, 0), (0, 1)])
def test_truncated_fragments_fail_cleanly(copies, patches):
    raw = HEADER.pack(1, 3, 8, 64, 64, 0, 0, 0, copies, patches)
    with pytest.raises(PeerError, match='不完整'):
        Decoder().decode(b'F', raw)


def test_decode_failure_ends_transport_and_releases_input(service, monkeypatch):
    receiver, _, _, _, inputs, _, _ = service
    setup_display(receiver)
    desk = Desktop(approved(service))
    held, decoding = threading.Event(), threading.Event()

    def fail(*args):
        decoding.set()
        assert held.wait(5)
        raise PeerError('测试解码异常')

    monkeypatch.setattr(Decoder, 'decode', fail)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            assert decoding.wait(3)
            desk.send(dict(type='key', code=65, down=True))
            wait_for(lambda: inputs and dict(type='key', code=65, down=True) in inputs[0].events)
            held.set()
            with pytest.raises(PeerError, match='测试解码异常'):
                task.result(timeout=4)
        finally:
            held.set()
            desk.peer.cancel()
    wait_for(lambda: dict(type='key', code=65, down=False) in inputs[0].events)
    assert desk.wake is None and desk.frames.empty()


def test_late_notifications_after_close_are_harmless():
    signal = StreamWake()
    signal.notify()
    signal.close()
    signal.close()
    signal.notify()
    assert signal.writer is signal.reader is None


@pytest.mark.parametrize('size', [(128, 72), (127, 71)])
def test_video_preview_retains_full_size_and_clears_after_delta_reset(size):
    from windows.office_adaptive import VIDEO_HEADER
    from windows.office_video import H264Encoder
    from windows.office_delta import TileEncoder

    decoder = Decoder()
    encoder = H264Encoder(*size)
    try:
        raw = encoder.encode(Image.new('RGB', size, (210, 30, 70)))
        packet = VIDEO_HEADER.pack(1, 3, 9, *size, 0, 0, 0, len(raw)) + raw
        _, source, _ = decoder.decode(b'H', packet)
        small = decoder.preview((72, 40))
        assert small.size == (72, 40) and small.getpixel((7, 9))[0] > 180
        assert decoder.preview(size) is source and source.size == size
        png = Image.new('RGB', size, (10, 91, 130))
        for packet in TileEncoder().encode(png):
            decoder.decode(b'F', packet)
        assert decoder.preview((70, 40)).getpixel((10, 8)) == (10, 91, 130)
        assert decoder.canvas.size == size and decoder.snapshot.tobytes() == png.tobytes()
    finally:
        encoder.close()
