"""App bytes and paint confirmations on isolated synthetic desktop connections."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import queue
import random
import ssl
import struct
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows import pc_client, pc_viewer
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import TileEncoder
from windows.pc_client import Channel, Peer
from windows.pc_desktop import Desktop, SessionTraffic, configuration


def jpeg(seq, size=(256, 160)):
    img = Image.frombytes('RGB', size, random.Random(seq).randbytes(size[0] * size[1] * 3))
    stream = io.BytesIO()
    img.save(stream, format='JPEG', quality=92)
    data = stream.getvalue()
    body = VIDEO_HEADER.pack(1, 3, seq, *size, 0, 0, 0, len(data)) + data
    return struct.pack('!I', len(body) + 1) + b'V' + body


def test_meter_samples_real_intervals_goes_idle_and_restarts_without_losing_totals():
    now = [0.]
    meter = SessionTraffic(clock=lambda: now[0])
    meter.record(received=154, sent=76)
    assert meter.snapshot()['received_bytes'] == 154 and meter.snapshot()['rates'] is None
    meter.begin(buffered=54)
    meter.record(received=1146, sent=99, media=960, decoded=4, presented=3)
    now[0] = .52
    assert meter.snapshot()['rates'] is None
    meter.begin()
    now[0] = 1.5
    first = meter.snapshot()
    assert first['rates'] == dict(down=800, up=66, media=640, decoded=4/1.5, presented=2)
    assert first['received_bytes'] == 1300 and first['sent_bytes'] == 175
    assert first['decoded_frames'] == 4 and first['presented_frames'] == 3
    now[0] = 2.55
    assert not any(meter.snapshot()['rates'].values())
    now[0] = 600
    meter.record(sent=30, presented=1)
    now[0] += 1.25
    rates = meter.snapshot()['rates']
    assert rates == dict(down=0, up=24, media=0, decoded=0, presented=.8)
    assert meter.snapshot()['media_bytes'] == 960
    assert meter.snapshot()['sent_bytes'] == 205


def test_duplex_counts_partial_writes_only_once_and_separates_coalesced_packets(monkeypatch):
    now = [0.]
    meter = SessionTraffic(clock=lambda: now[0])
    state = Channel.encode(dict(type='state', display=True, width=10, height=10))
    control = Channel.encode(dict(type='ping'))
    media = jpeg(7)
    messages = [dict(type='pong'), dict(type='text', text='测试')]
    expected = b''.join(Channel.encode(m) for m in messages)
    stop = threading.Event()
    chunks = iter([state + media[:3], media[3:4], media[4:19], media[19:] + control])
    wire = bytearray()

    class Socket:
        def setblocking(self, value):
            assert not value

        def pending(self):
            return True

        def recv(self, count):
            return next(chunks)

        def send(self, raw):
            if not self.started:
                self.started = True
                raise ssl.SSLWantWriteError()
            amount = min(3, len(raw))
            wire.extend(raw[:amount])
            return amount

        started = False

    def select(readable, writable, exceptional, timeout):
        return readable, writable, []

    monkeypatch.setattr(pc_client.select, 'select', select)
    sock = Socket()
    commands = iter([messages])
    channel = Channel(sock, traffic=meter)
    stream = channel.duplex(lambda: next(commands, []), stop, desktop_stream=True)
    assert next(stream)[1]['type'] == 'state'
    first = meter.snapshot()
    assert first['received_bytes'] == len(state) + 3 and first['sent_bytes'] == 0
    assert next(stream)[0] == b'V'
    assert next(stream)[1]['type'] == 'ping'
    now[0] = 1.
    total = meter.snapshot()
    assert 0 < len(wire) < len(expected) and expected.startswith(wire)
    assert total['sent_bytes'] == len(wire)
    assert total['pending_bytes'] == len(expected) - len(wire)
    assert total['received_bytes'] == len(state) + len(media) + len(control)
    assert total['rates']['down'] == len(media) + len(control)
    assert total['media_bytes'] == total['rates']['media'] == len(media)
    stop.set()
    stream.close()


def test_header_split_between_samples_keeps_media_with_its_downlink_bytes(monkeypatch):
    now = [0.]
    meter = SessionTraffic(clock=lambda: now[0])
    state = Channel.encode(dict(type='state', display=True, width=256, height=160))
    media = jpeg(9)
    sock = Mock()
    sock.pending.return_value = True
    sock.recv.side_effect = [state + media[:3], media[3:]]
    monkeypatch.setattr(pc_client.select, 'select', lambda r, w, x, t: (r, w, []))
    stream = Channel(sock, traffic=meter).duplex(list, threading.Event(), desktop_stream=True)
    assert next(stream)[1]['type'] == 'state'
    now[0] = 1.
    partial = meter.snapshot()
    assert partial['received_bytes'] == len(state) + 3
    assert partial['rates']['down'] == partial['rates']['media'] == 0
    assert next(stream)[0] == b'V'
    now[0] = 2.
    complete = meter.snapshot()
    assert complete['rates']['down'] == complete['rates']['media'] == len(media)
    assert complete['received_bytes'] == len(state) + len(media)
    stream.close()


def test_multipart_frame_counts_only_after_completion_and_valid_paint(tmp_path):
    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
    image = Image.frombytes('RGB', (256, 256), random.Random(38).randbytes(256*256*3))
    encoder = TileEncoder()
    chunks = encoder.encode(image)
    assert len(chunks) > 1
    next_packet, = encoder.encode(image, (1, 2, True))

    def reads():
        for body in chunks:
            assert desk.metrics()['decoded_frames'] == 0
            yield b'F', body, desk._started, 0
        assert desk.metrics()['decoded_frames'] == 1
        yield b'F', next_packet, desk._started, 0
        yield None

    buf = Mock()
    buf.get.side_effect = reads()
    desk._decode(buf, Mock())
    assert desk.error is None
    assert desk.metrics()['decoded_frames'] == 2
    assert not desk.presented(1) and desk.metrics()['presented_frames'] == 0
    assert desk.presented(2) and not desk.presented(2)
    assert desk.metrics()['presented_frames'] == 1 and desk.metrics()['skipped'] == 1


def test_partial_jpeg_progress_excludes_parallel_upload_and_never_confirms_early(service, monkeypatch):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)
    other = Peer(peer.data, peer.address, peer.port)
    desk = Desktop(peer, ack_on_paint=True, split=False)  # Scripted Mac v3.
    now = [0.]
    desk.traffic = SessionTraffic(clock=lambda: now[0])
    first, second = jpeg(1), jpeg(2)
    split = 32773
    assert len(second) > split
    partial, resume, confirmed = (threading.Event() for _ in range(3))
    sent_json = []
    incoming = []
    write, read = receiver._write, receiver._read

    async def count_write(writer, lock, kind, data, *args, **kwargs):
        if kind == b'J' and not partial.is_set():
            sent_json.append(len(Channel.encode(data)))
        await write(writer, lock, kind, data, *args, **kwargs)

    async def count_read(*args, **kwargs):
        value = await read(*args, **kwargs)
        if ((value['type'] == 'pc_auth' and value['codec'] == 'adaptive-v3')
                or value['type'] in ('config', 'pong', 'ack')):
            incoming.append((value['type'], len(Channel.encode(value))))
            if value.get('sequence') == 2:
                confirmed.set()
        return value

    async def scripted(writer, lock, encoder, closing, ready, view):
        await receiver._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3',
                              tile=64, width=256, height=160, platform='macos', capabilities=['input']))
        await receiver._write(writer, lock, b'J', dict(type='state', display=True, width=256, height=160))
        encoder.policy.sent(1, len(first))
        writer.write(first)
        ready.set()
        await writer.drain()
        while encoder.policy.delivery()[0]:
            await asyncio.sleep(.005)
        await receiver._write(writer, lock, b'J', dict(type='ping'))
        writer.write(second[:split])
        await writer.drain()
        partial.set()
        while not resume.is_set():
            await asyncio.sleep(.005)
        encoder.policy.sent(2, len(second))
        writer.write(second[split:])
        await writer.drain()
        await closing.wait()

    monkeypatch.setattr(receiver, '_frames_v2', scripted)
    monkeypatch.setattr(receiver, '_write', count_write)
    monkeypatch.setattr(receiver, '_read', count_read)
    monkeypatch.setattr('windows.office_server.HEARTBEAT_INTERVAL', 30)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            frame = desk.frames.get(timeout=4)
            assert desk.presented(frame[0]) and partial.wait(4)
            wait_for(lambda: any(kind == 'pong' for kind, total in incoming))
            wait_for(lambda: desk.metrics()['media_bytes'] == len(first) + split)
            before = desk.metrics()
            assert before['received_bytes'] == sum(sent_json) + len(first) + split
            assert before['sent_bytes'] == sum(n for _, n in incoming)
            assert before['decoded_frames'] == before['presented_frames'] == 1
            assert desk.frames.empty() and not desk.presented(2)
            now[0] = 1.25
            rates = desk.metrics()['rates']
            assert rates['media'] == (len(first) + split) / 1.25
            assert rates['decoded'] == rates['presented'] == .8
            assert rates['up'] == sum(n for kind, n in incoming if kind in ('ack', 'pong')) / 1.25
            path = peer.data / 'independent.bin'
            path.write_bytes(b'x' * 262144)
            assert other.upload(path, lambda *_: None) == path.name
            saved = other.download(path.name, peer.data, lambda *_: None)
            assert saved.read_bytes() == path.read_bytes()
            for field in ('received_bytes', 'sent_bytes', 'media_bytes', 'decoded_frames', 'presented_frames'):
                assert desk.metrics()[field] == before[field]
            now[0] = 2.5
            assert not any(desk.metrics()['rates'].values())
            now[0] = 42
            resume.set()
            last = desk.frames.get(timeout=4)
            assert desk.metrics()['decoded_frames'] == 2 and desk.metrics()['presented_frames'] == 1
            assert desk.presented(last[0]) and confirmed.wait(3)
            wait_for(lambda: desk.metrics()['sent_bytes'] == sum(n for _, n in incoming))
            end = desk.metrics()
            assert end['received_bytes'] == sum(sent_json) + len(first) + len(second)
            assert end['media_bytes'] == len(first) + len(second)
            assert end['presented_frames'] == 2 and not task.done()
            now[0] += 1
            rates = desk.metrics()['rates']
            assert rates['down'] == rates['media'] == len(second) - split
            assert rates['presented'] == rates['decoded'] == 1
            fresh = Desktop(Peer(peer.data, peer.address, peer.port)).metrics()
            assert fresh['rates'] is None and fresh['received_bytes'] == fresh['sent_bytes'] == 0
        finally:
            resume.set()
            peer.cancel()
            other.cancel()


def test_h264_timings_belong_to_current_picture_and_do_not_ack(tmp_path, monkeypatch):
    from windows import pc_desktop, pc_picture
    from windows.office_video import H264Encoder

    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
    view = pc_viewer.Viewer.__new__(pc_viewer.Viewer)
    view.desktop = desk
    view.paint_clock = pc_picture.PictureClock(60)
    now = [desk._started]
    clock = Mock()
    clock.perf_counter.side_effect = lambda: now[0]
    # Real codec with deterministic local timing for decode and RGB only.
    clock.perf_counter_ns.side_effect = [
        0, 1_000_000, 2_000_000, 5_000_000,
        6_000_000, 9_000_000, 10_000_000, 11_000_000,
    ]
    monkeypatch.setattr(pc_desktop, 'time', clock)
    encoder = H264Encoder(127, 71)
    try:
        packets = []
        for seq in (1, 2):
            raw = encoder.encode(Image.new('RGB', (127, 71), '#112244'))
            header = VIDEO_HEADER.pack(1, 3 if seq == 1 else 2, seq, 127, 71, 0, 0, 0, len(raw))
            packets.append((b'H', header + raw, now[0], 0))
        packets.append((b'V', jpeg(3)[5:], now[0], 1))  # different generation
        buf = Mock()
        buf.get.side_effect = packets + [None]
        desk._decode(buf, Mock())
    finally:
        encoder.close()
    assert desk.error is None
    assert not desk._take_commands()
    stats = desk.metrics()
    assert stats['video_stages'] == dict(samples=2, decode_ms=2., rgb_ms=2., waits=0,
                                          max_wait_ms=0, replaced=1)
    line = pc_viewer.performance_text({}, stats, 4096)
    assert '平均解码 2.00 ms' in line and '平均转色 2.00 ms' in line
    assert '等刷新' not in line and stats['presented_frames'] == 0
    view.paint_clock.deliver(now[0], desk.input_generation)
    assert view.next_picture(now[0] + .010) is None
    assert view.next_picture(now[0] + .024)[0] == 2
    line = pc_viewer.performance_text({}, desk.metrics(), 4096)
    assert '等刷新完成 1 帧' in line and '最长 16.7 ms' in line and '被替换 1 帧' in line
    assert not desk._take_commands() and not desk.presented(1)
    assert desk.presented(2)
    assert desk._take_commands() == [dict(type='ack', sequence=2)]
    now[0] += 2.01
    assert desk.metrics()['video_stages'] is None
    assert 'H.264' not in pc_viewer.performance_text({}, desk.metrics(), 4096)


def test_h264_diagnostics_never_cross_source_pause_failure_or_close(tmp_path):
    from windows import pc_desktop

    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)

    def seed():
        stamp = desk._started
        desk._video_samples[1] = pc_desktop._VideoSample(stamp, 100, 200)
        desk._shown.append((stamp, .003, .001))

    seed()
    desk._geometry = (1920, 1080)
    desk._display_state(dict(display=True, width=1280, height=720))
    assert desk.metrics()['video_stages'] is None and desk.metrics()['decode_ms'] == 0
    seed()
    desk._invalidate_locked()
    assert desk.metrics()['video_stages'] is None
    seed()
    desk.set_foreground(False)
    assert not desk._video_samples and not desk._shown
    seed()
    desk.cancel()
    assert not desk._video_samples and not desk._shown


def test_viewer_details_distinguish_local_paint_from_network_bytes(tmp_path):
    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
    now = [0.]
    desk.traffic = SessionTraffic(clock=lambda: now[0])
    desk.traffic.begin()
    desk.traffic.record(received=1_250_000, media=1_200_000, sent=2_500, pending=9,
                        decoded=60, presented=45)
    desk.send(dict(type='pong'))
    initial = pc_viewer.performance_text({}, desk.metrics(), 4096)
    assert '采样中' in initial and '1.25 MB' in initial
    now[0] = 2.
    text = pc_viewer.performance_text(dict(fps=60), desk.metrics(), 4096)
    for label in ('下行 625 KB/s', '画面 600 KB/s', '上行 1.25 KB/s', '收 1.25 MB',
                  '发 2.5 KB', '发送 60', '解码 30', '绘制 22.5', '4096 kbps',
                  '待发 1', '9 B', '收齐到绘制'):
        assert label in text
    assert 'RTT' not in text
    now[0] += 1
    idle = pc_viewer.performance_text(dict(fps='invalid'), desk.metrics(), 4096)
    assert '下行 0 B/s' in idle and 'invalid' not in idle
    assert '收 1.25 MB' in idle and '采样中' not in idle


@pytest.mark.parametrize('command', ('wheel', 'chord', 'batch', 'button', 'text'))
def test_control_reuses_viewer_active_period(tmp_path, monkeypatch, command):
    # Viewer without a GUI. No OS input, threads or callbacks are run.
    from windows import pc_desktop

    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
    view = pc_viewer.Viewer.__new__(pc_viewer.Viewer)
    view.desktop, view.window = desk, Mock()
    view.job = SimpleNamespace(done=SimpleNamespace(is_set=lambda: False))
    view.events, view.frame, view.clip_job = queue.Queue(), None, None
    view.closed, view.frame_wait, view.active_until = False, False, 0.
    view.poll_sync = view.dispatch_win_shortcuts = view.wait_for_display = view.flush_move = view.paint = Mock()
    stamp = [desk._started + 1.]
    clock = Mock()
    clock.perf_counter.side_effect = lambda: stamp[0]
    monkeypatch.setattr(pc_desktop, 'time', clock)
    monkeypatch.setattr(pc_viewer, 'time', clock)

    def delay():
        view.poll()
        return view.window.after.call_args.args[0]

    desk.send(dict(type='pong'))
    assert delay() == 15
    desk._take_commands()
    chord = [dict(type='key', code=39, down=down) for down in (True, False)]
    if command == 'batch':
        expected = chord
        assert desk.send_actions(chord)
    else:
        expected = {
            'wheel': [dict(type='pointer_wheel', x=4, y=8, vertical=120, horizontal=0)],
            'chord': chord,
            'button': [dict(type='pointer_button', x=4, y=8, button=1, down=True)],
            'text': [dict(type='text', text='A')],
        }[command]
        for event in expected:
            desk.send(event)
    assert desk._take_commands() == expected
    assert delay() == 1
    stamp[0] += .016
    assert delay() == 1
    stamp[0] += .065
    assert delay() == 15
    desk.waiting_for_frame = True
    desk.send(chord[0])
    assert not desk.send_actions(chord)
    assert not desk._take_commands() and delay() == 15


def test_paced_frames_recover_from_idle_poll_without_bursting(tmp_path, monkeypatch):
    """An idle 15 ms poll must not shift every paint by the same amount."""
    from windows import pc_desktop, pc_picture

    for limit in (30, 60):
        period = 1 / limit
        desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
        view = pc_viewer.Viewer.__new__(pc_viewer.Viewer)
        view.desktop, view.paint_clock = desk, pc_picture.PictureClock(limit)
        current = [desk._started]
        clock = Mock()
        clock.perf_counter.side_effect = lambda: current[0]
        monkeypatch.setattr(pc_desktop, 'time', clock)
        last = 0
        for batch in range(2):
            for i in range(10):
                seq = batch * 10 + i + 1
                ready = desk._started + batch * 2 + i * period
                current[0] = ready
                packets = Mock()
                packets.get.side_effect = [(b'V', jpeg(seq, (48, 32))[5:], ready, desk.input_generation), None]
                desk._decode(packets, Mock())
                assert not desk.error and not desk.frames.empty()
                poll = ready + (0 if i else .012)
                if not view.paint_clock.due(poll, desk.input_generation):
                    assert view.next_picture(poll) is None
                    assert not desk.frames.empty()
                    poll = view.paint_clock.earliest
                assert view.next_picture(poll)[0] == seq
                assert poll >= last + period * 2 / 3 - 1e-8
                if i >= 3:
                    assert poll <= ready + .0001
                last = current[0] = poll
                assert not desk._take_commands() and desk.presented(seq)
                assert desk._take_commands() == [dict(type='ack', sequence=seq)]


def test_frame_slot_does_not_borrow_another_publication_time(tmp_path):
    desk = Desktop(Peer(tmp_path, 'test.invalid'), ack_on_paint=True)
    generation = desk.input_generation
    desk._pending[7] = desk._started, 0
    desk._pending[8] = desk._started, 0
    desk._last_queued = 8, desk._started + .05
    assert desk.frame_slot(7, None, generation) is None
    assert desk.frame_slot(8, None, generation + 1) is None
    assert desk.frame_slot(8, None, generation) == desk._started + .05
    assert desk.presented(8)
    assert desk.frame_slot(8, None, generation) is None
