"""Mobile v4 cadence. Only generated RGB pictures, in-memory feedback and fake displays."""
import asyncio
import random
import struct
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import av
import pytest
from PIL import Image

from windows import office_server as server
from windows.office_adaptive import (AdaptiveEncoder, AdaptivePolicy, VIDEO_HEADER,
                                     REGION_HEADER, SCALED_REGION_HEADER)
from windows.office_budget import MediaBudget


def _motion():
    def image(seed):
        result = Image.frombytes('RGB', (384, 360), random.Random(seed).randbytes(384 * 360 * 3))
        result._handy_frozen = True
        return result
    return [image(seed) for seed in range(4)]


def _receipt(encoder, body, now, *, kind=b'H', drain=.001):
    policy = encoder.policy
    policy.sent(encoder.sequence, len(body), now, preview=kind == b'V', video=kind == b'H')
    policy.drained(len(body), drain)
    assert policy.ack(encoder.sequence, now + .009)


def test_new_mobile_alpn_precedes_the_legacy_offers_without_new_config_fields(monkeypatch, tmp_path):
    class Offered(Exception):
        pass

    def offer(names):
        raise Offered(names)

    monkeypatch.setattr(server.ssl, 'HAS_ALPN', True)
    monkeypatch.setattr(server.ssl, 'SSLContext', lambda _: SimpleNamespace(set_alpn_protocols=offer))
    host = server.OfficeReceiver(tmp_path)
    with pytest.raises(Offered) as captured:
        host._prepare_endpoint()  # Stop before authentication material or a socket is needed.
    assert captured.value.args[0][-5:] == ['handy-mobile-60-v1', 'handy-mobile-regions-v1',
                                          'handy-mobile-edit-v1', 'handy-spatial-v1',
                                          'handy-name-v1']
    config = dict(type='config', role='display', display=True, adapt=False, video=True,
                  strategy='auto', width=80, height=80, rate_kbps=4096, video_scale='compact')
    assert server._view_config(config, True, spatial=True) == config
    with pytest.raises(server.ProtocolError):
        server._view_config(dict(config, fps=60), True, spatial=True)


def test_mobile_auto_accelerates_real_pictures_recovers_then_finishes_exactly():
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = e.mobile_60 = True
    e.configure_strategy('auto', 4096)
    pictures = _motion()
    decoder = av.CodecContext.create('h264', 'r')
    rates = []
    now = 0
    try:
        for i in range(170):
            now += 1 / e.policy.settings()[0]
            [(kind, body)] = e.encode(pictures[i % 4], now=now)
            _receipt(e, body, now, kind=kind)
            if i == 0:
                assert kind == b'V'
                continue
            assert kind == b'H' and body[0] == 1
            if body[1] == 3:
                rates.append(e.video_encoder.codec.framerate)
            (decoded,) = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
            assert (decoded.width, decoded.height) == pictures[0].size
        assert rates == [30, 60]
        e.policy.drained(8192, .5)
        assert e.policy.constrained() and e.policy.settings()[0] <= 12
        for i in range(170, 430):
            now += 1 / e.policy.settings()[0]
            frame = pictures[i % 4]
            [(kind, body)] = e.encode(frame, now=now)
            assert kind == b'H'
            if i == 170:
                assert body[1] == 3 and e.video_fps == 12
                assert e.video_parameters[2] == 500000
            _receipt(e, body, now)
        assert not e.policy.constrained() and e.video_fps == 60
        assert not e.encode(frame, now=now + .02)
        [(kind, body)] = e.encode(frame, now=now + .72)
        assert kind == b'V'
        _receipt(e, body, now + .72, kind=kind)
        for i in range(200):
            batch = e.encode(frame, now=now + .8 + i / 60)
            if not e.lossy:
                break
            assert batch and batch[0][0] == b'F'
        assert not e.lossy and e.previous.tobytes() == frame.tobytes()
        assert e.encode(frame, now=now + 6) == []
    finally:
        e.close()


@pytest.mark.parametrize('offer,rate,source,expected', [
    (False, 4096, 60, 45), (True, 4096, 30, 30), (True, 4096, 45, 45),
    (True, 4096, 60, 60), (True, 1024, 60, 30), (True, 2048, 60, 30)])
def test_cadence_requires_negotiation_bandwidth_and_new_pixels(offer, rate, source, expected):
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = True
    e.mobile_60 = offer
    e.configure_strategy('auto', rate)
    pictures = [Image.new('RGB', (64, 64), color) for color in ('red', 'blue')]
    try:
        resets = []
        for i in range(source * 5):
            now = i / source
            [(_, body)] = e._h264(pictures[i % 2], (0, 0, False), now)
            _receipt(e, body, now)
            if body[1] == 3:
                resets.append(e.video_fps)
        assert e.video_fps == expected
        assert len(resets) <= 2
    finally:
        e.close()


@pytest.mark.parametrize('source', [30, 45])
def test_shifting_down_ignores_cursor_ticks_and_needs_only_one_idr(source):
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = e.mobile_60 = True
    e.configure_strategy('auto', 4096)
    images = [Image.new('RGB', (64, 64), color) for color in ('red', 'blue')]
    try:
        previous, resets = None, []
        for tick in range(540):
            index = tick if tick < 300 else 300 + (tick - 300) * source // 60
            now = tick / 60
            [(_, body)] = e._h264(images[index % 2], (tick % 64, 8, True), now, changed=index != previous)
            previous = index
            _receipt(e, body, now)
            if body[1] == 3:
                resets.append(e.video_fps)
        assert resets == [30, 60, source]
    finally:
        e.close()


@pytest.mark.parametrize('compact', [False, True])
def test_regional_video_keeps_the_exact_background_through_a_60_hz_idr(compact):
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = e.mobile_60 = True
    e.configure_strategy('auto', 4096, compact)
    base = Image.new('RGB', (768, 720), '#142536')
    pictures = []
    for part in _motion():
        frame = base.copy()
        frame.paste(part, (64, 64))
        frame._handy_frozen = True
        pictures.append(frame)
    try:
        assert e.encode(base, now=0)[0][0] == b'V'
        for i in range(24):
            assert e.encode(base, now=.5 + i / 60)[0][0] == b'F'
            if not e.lossy:
                break
        assert not e.lossy
        header = SCALED_REGION_HEADER if compact else REGION_HEADER
        for i in range(150):
            frame = pictures[i % 4]
            now = 1 + i / 60
            [(kind, body)] = e.encode(frame, now=now)
            _receipt(e, body, now)
            assert (kind, body[0]) == (b'H', 4 if compact else 3)
            assert header.unpack_from(body)[-5:-1] == (64, 64, 384, 384)
        assert e.video_fps == 60
        assert not e.encode(frame, now=now + .02)
        [(kind, body)] = e.encode(frame, now=now + .73)
        assert (kind, body[0]) == (b'V', 2)
        assert REGION_HEADER.unpack_from(body)[-5:-1] == (64, 64, 384, 384)
    finally:
        e.close()


def test_high_refresh_needs_render_receipts_and_stops_on_backpressure():
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    for i in range(30):
        policy.drained(1000, .001)
    assert not policy.high_refresh_ready()
    for i in range(4):
        policy.sent(i, 1000, i)
        assert policy.ack(i, i + .015)
    assert policy.high_refresh_ready()
    policy.sent(4, 1000, 4)
    assert policy.ack(4, 4.23)
    assert not policy.high_refresh_ready()
    for i in range(5, 12):
        policy.sent(i, 1000, i)
        assert policy.ack(i, i + .012)
    assert policy.high_refresh_ready()
    for i in range(12, 20):
        policy.sent(i, 20, 12)
    assert not policy.high_refresh_ready()  # Even tiny unpresented patches count.
    assert policy.ack(19, 12.02) and policy.high_refresh_ready()
    policy.reset_delivery()
    assert not policy.high_refresh_ready()
    for i in range(20, 24):
        policy.sent(i, 1000, i)
        assert policy.ack(i, i + .012)
    assert policy.high_refresh_ready()
    policy.drained(16384, .19)
    assert not policy.high_refresh_ready()


def test_30_to_60_source_change_escapes_the_old_per_picture_budget():
    # The token bucket will pace large 30 Hz AUs at ~31 Hz even on loopback.
    # Drive actual changed inputs through x264 and the real payload budget.
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.regions = encoder.mobile_60 = True
    encoder.configure_strategy('auto', 4096)
    pictures = _motion()
    now, previous = 0., None
    budget = MediaBudget(4096, clock=lambda: now)
    late, delayed = 0, 0
    try:
        while now < 7:
            started = now
            tick = int(now * 60 + 1e-7)
            index = (tick // 2 if now < 3.2 else tick) % len(pictures)
            if index != previous:
                previous = index
                [(_, body)] = encoder._h264(pictures[index], (0, 0, False), now)
                for offset in range(0, len(body), 16384):
                    size = min(16384, len(body) - offset)
                    while (delay := budget.delay_for(size)):
                        now += delay + 1e-8
                elapsed = now - started
                delayed += elapsed > .01
                policy = encoder.policy
                policy.sent(encoder.sequence, len(body), now, video=True)
                policy.drained(len(body), .001, budget_wait=elapsed)
                assert policy.ack(encoder.sequence, now + .006)
                if now < 3.2:
                    assert encoder.video_fps == 30
                elif now >= 5:
                    late += 1
            now = max(started + 1 / 60, now)
        assert delayed >= 3
        assert encoder.video_fps == 60 and late >= 105
        assert not encoder.policy.constrained()
    finally:
        encoder.close()


def test_pacer_absorbs_small_oversleeps_without_replaying_a_stall_or_polling_idle_at_60():
    cadence = server._FrameCadence()
    started = 1.
    for _ in range(60):
        assert cadence.sample(started, 60, True) == 60
        started = cadence.deadline(started, 60) + .001
    assert started == pytest.approx(2.001)
    assert cadence.deadline(3., 60) == pytest.approx(3 + 1/60)
    assert cadence.sample(4., 60, False) <= 20
    assert cadence.sample(4.1, 10, False) <= 10
    assert cadence.sample(4.2, 60, True) == 60


def test_private_timer_failure_falls_back_once_and_releases_on_worker(monkeypatch):
    calls = []

    class Timer:
        def wait(self, deadline):
            calls.append((threading.current_thread(), deadline))
            if len(calls) == 2:
                raise OSError('unsupported timer')

        def close(self):
            calls.append((threading.current_thread(), 'close'))

    monkeypatch.setitem(sys.modules, 'windows.office_pointer_wait', SimpleNamespace(PointerWait=Timer))
    monkeypatch.setattr(server, 'time', SimpleNamespace(perf_counter=lambda: 1.))

    async def scenario():
        worker = server._EncoderWorker(adaptive=True, mobile_tiles=True, mobile_60=True)
        worker._precise_wait = True  # Also execute the Windows branch on other platforms.
        try:
            for deadline in (1.01, 1.002, 1.001):
                await worker.wait_until(deadline)
            assert not worker._precise_wait
        finally:
            worker.close()
            worker.thread.join(timeout=1)
        assert calls == [(worker.thread, value) for value in (1.01, 1.002, 'close')]
    asyncio.run(scenario())


@pytest.mark.parametrize('control', [False, True])
def test_v4_server_paces_real_lossless_motion_with_or_without_control(tmp_path, control):
    async def scenario():
        images = [Image.new('RGB', (80, 80), '#445566') for _ in range(2)]
        images[1].putpixel((75, 74), (99, 32, 21))
        display = AsyncMock()
        display.configure.return_value = dict(width=80, height=80, adapted=False, reason='disabled')
        config = dict(type='config', role='display', display=True, adapt=False, video=False,
                      strategy='auto', width=80, height=80, rate_kbps=4096)
        view = server._ViewSession(config, display)
        view.budget = MediaBudget(config['rate_kbps'])
        view.split_control = control
        view.interaction = server._InteractionPacer() if control else None
        view.mobile_60 = True
        closing = asyncio.Event()
        source = AsyncMock()
        source.read.side_effect = [(images[i % 2], (0, 0, False)) for i in range(80)]
        host = server.OfficeReceiver(tmp_path, capture_factory=lambda: source, input_factory=lambda: None)
        worker = server._EncoderWorker(adaptive=True, mobile_tiles=True, regions=True, mobile_60=True)
        waits = []
        worker.wait_until = AsyncMock(side_effect=waits.append)
        sent = []

        async def write(writer, lock, kind, body, queued=None, **kwargs):
            if queued:
                queued()
            if kind != b'J':
                sent.append(kind)
                assert worker.policy.ack(struct.unpack_from('!I', body, 2)[0])
                if len(sent) == 80:
                    closing.set()

        host._write = write
        try:
            await host._frames_v2(None, None, worker, closing, asyncio.Event(), view)
            assert sent == [b'V'] + [b'F'] * 79
            assert worker.policy.settings()[0] == 60 and len(waits) >= 60
        finally:
            worker.close()
    asyncio.run(scenario())


def _moving_column():
    from PIL import Image
    rng = random.Random(51)
    pane = Image.frombytes("RGB", (451, 777), rng.randbytes(451*777*3))
    first = Image.new("RGB", (1440, 819), "#13212f")
    first.paste(pane, (281, 19))
    second = first.copy()
    second.paste(pane.crop((0, 3, 451, 777)), (281, 19))
    second.paste("white", (281, 793, 732, 796))
    return first, second, (283, 22, 283, 19, 448, 774)


def test_repeated_scroll_reuses_only_a_verified_column_and_offset(monkeypatch):
    from windows.office_delta import FrameChange, TileEncoder
    old, new, hint = _moving_column()
    baseline = FrameChange(old, new)
    candidate = FrameChange(old, new, hint=hint)
    assert candidate.box == baseline.box
    assert candidate._bands[0][1].width < old.width // 2
    assert candidate.delta.tobytes() == baseline.delta.tobytes()
    for rect in [(0, 0, 20, 33), (255, 15, 300, 70), (455, 34, 466, 111),
                 (732, 2, 1000, 645), (700, 740, 812, 806), (0, 0, 1440, 819)]:
        assert baseline.changed_box(rect) == candidate.changed_box(rect)
        assert baseline.has_changes(rect) == candidate.has_changes(rect)
        assert baseline.crop_delta(rect).tobytes() == candidate.crop_delta(rect).tobytes()
    expected = baseline.scroll
    assert expected == (281, 22, 281, 19, 451, 774)
    def unnecessary(*args):
        raise AssertionError("same verified scroll does not need a second search")
    monkeypatch.setattr(TileEncoder, "_scroll", unnecessary)
    assert candidate.scroll == expected


@pytest.mark.parametrize("xy", [(0, 800), (1440-1, 819-1), (156, 521), (281, 737),
                                 (282, 19), (731, 792), (734, 790)])
def test_scroll_never_drops_single_pixel_edits_outside_or_inside_motion(xy):
    from windows.office_delta import FrameChange, TileEncoder
    from tests.test_office_delta import Decoder
    old, new, hint = _moving_column()
    r, g, b = new.getpixel(xy)
    new.putpixel(xy, (r, g^1, b))
    candidate = FrameChange(old, new, hint=hint)
    reference = FrameChange(old, new)
    assert candidate.box == reference.box
    assert candidate.delta.tobytes() == reference.delta.tobytes()
    enc, dec = TileEncoder(), Decoder()
    old._handy_frozen = True
    dec.apply(enc.encode(old))
    dec.apply(enc.encode(new, change=candidate, trim_tiles=True))
    assert dec.image.tobytes() == new.tobytes()


def test_repeat_scroll_falls_back_on_short_raw_encoder_block(monkeypatch):
    from windows.office_delta import FrameChange
    old, new, hint = _moving_column()
    reference = FrameChange(old, new)
    class Short:
        def setimage(self, im, rect): pass
        def encode(self, size): return size, 0, b'\x00'
    monkeypatch.setattr(Image.core, "raw_encoder", lambda *args: Short())
    candidate = FrameChange(old, new, hint=hint)
    assert candidate.box == reference.box
    assert candidate._bands[0][1].size == old.size
    monkeypatch.undo()
    assert candidate.scroll == reference.scroll


def test_motion_window_reuses_only_verified_borders(monkeypatch):
    from windows import office_adaptive

    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = e.mobile_60 = True
    e.configure_strategy('auto', 4096)
    e.lossy = True
    e._window = (512, 256, 640, 384)
    e.previous = Image.new('RGB', (1920, 1080), '#212b40')
    moving = e.previous.copy()
    moving.paste('#239fb0', (512, 256, 1152, 640))
    original = office_adaptive.FrameChange
    from unittest.mock import Mock
    spy = Mock(wraps=original)
    monkeypatch.setattr(office_adaptive, 'FrameChange', spy)
    try:
        assert e._motion_window(moving, None) == e._window
        spy.assert_not_called()
        for x, y in ((0, 0), (733, 255), (511, 547), (1152, 369), (938, 640), (1919, 1079)):
            changed = moving.copy()
            changed.putpixel((x, y), (33, 43, 65))  # one blue level outside the window
            exact = e._motion_window(changed, original(e.previous, changed))
            assert exact != e._window
            assert e._motion_window(changed, None) == exact
        assert spy.call_count == 6
        # An unavailable optimization cannot justify ignoring the border.
        with monkeypatch.context() as absent:
            def unavailable(*_):
                raise AttributeError('no raw encoder')
            absent.setattr(Image.core, 'raw_encoder', unavailable)
            assert e._motion_window(moving, None) == e._window
            assert spy.call_count == 7
        e.mobile_60 = False
        assert e._motion_window(moving, None) == e._window
        assert spy.call_count == 8
    finally:
        e.close()


@pytest.mark.parametrize('window', [(512, 256, 640, 384), (0, 0, 640, 384), (960, 512, 320, 208)])
def test_periodic_cost_probe_verifies_and_limits_delta_to_retained_video(window, monkeypatch):
    from PIL import ImageChops
    from windows.office_delta import FrameChange

    base = Image.new('RGB', (1280, 720), '#283041')
    x, y, w, h = window
    moving = base.copy()
    moving.paste('#104590', (x, y, x+w, y+h))
    outside = (0 if x else 1279, 0 if y else 719)
    different = moving.copy()
    different.putpixel(outside, (41, 48, 65))
    sizes = []
    diff = ImageChops.difference
    def spy(a, b):
        sizes.append(a.size)
        return diff(a, b)
    monkeypatch.setattr(ImageChops, 'difference', spy)
    reduced = FrameChange(base, moving, window=window)
    assert sizes == [(w, h)]
    assert reduced.box == (x, y, x+w, y+h)
    assert reduced.delta.tobytes() == diff(base, moving).tobytes()
    assert reduced.changed_box((0, 0, *base.size)) == reduced.box
    assert not reduced.has_changes((*outside, outside[0]+1, outside[1]+1))
    assert FrameChange(base, base.copy(), window=window).box is None
    full = FrameChange(base, different, window=window)
    assert full.delta.tobytes() == diff(base, different).tobytes()
    assert full.has_changes((*outside, outside[0]+1, outside[1]+1))
    assert full.box != reduced.box


def test_transient_frame_loss_and_slow_start_do_not_churn_decoder():
    # Simulate the observed ACK ramp. A brief 45 Hz plateau is not a reason
    # to send two SPS changes and restart an Android decoder twice.
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.regions = e.mobile_60 = True
    e.configure_strategy('auto', 4096)
    pictures = [Image.new('RGB', (64, 64), color) for color in ('magenta', 'blue')]
    resets = []
    try:
        now = 0.
        i = 0
        while now < 11:
            if now < 1.25:
                sampling = 30
            elif now < 2.25:
                sampling = 46
            elif 5 <= now < 5.12:
                sampling = 48
            else:
                sampling = 60
            e.policy.fps = sampling
            [(_, body)] = e._h264(pictures[i % 2], (0, 0, False), now)
            _receipt(e, body, now)
            if body[1] == 3:
                resets.append(e.video_fps)
            now += 1 / sampling
            if 7 <= now < 7.8 and i % 2 == 0:
                now += .015
            i += 1
        assert resets == [30, 60]
        assert e.video_parameters[2] == 4000000
    finally:
        e.close()
