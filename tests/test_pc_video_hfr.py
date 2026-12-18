"""No new PC packets. Keep 60 Hz conditional on real motion and presentation feedback."""
import asyncio
from collections import deque

import av
import pytest
from PIL import Image

from tests.test_office_adaptive import noise
from tests.test_office_hfr import _motion, _receipt
from windows import office_server as server
from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER


@pytest.mark.parametrize('strategy,rate,enabled,dictionary,early', [
    ('auto', 4096, True, True, True),
    ('video', 4096, True, True, True),
    ('office', 4096, False, True, False),
    ('auto', 4096, False, True, False),
    ('auto', 2048, True, True, False),
    ('auto', 4096, True, False, False),
])
def test_preview_can_leave_the_encoder_while_optional_video_import_runs(
        strategy, rate, enabled, dictionary, early, monkeypatch):
    import builtins
    import threading

    # Simulate a slow or missing optional library. Never block the TLS task
    # on this import and never instantiate a codec in advance.
    imported = threading.Event()
    release = threading.Event()
    attempts = []
    original = builtins.__import__

    async def check():
        worker = server._EncoderWorker(adaptive=True, pc_tiles=True, dict_tiles=dictionary)
        try:
            def delay(name, globals=None, locals=None, fromlist=(), level=0):
                if (name == 'windows' and 'office_video' in (fromlist or ())
                        and threading.current_thread() is worker.thread):
                    attempts.append(name)
                    imported.set()
                    release.wait(3)
                    raise ImportError('simulated optional codec')
                return original(name, globals, locals, fromlist, level)

            await worker.configure_strategy(strategy, rate)
            await worker.configure_video(enabled)
            monkeypatch.setattr(builtins, '__import__', delay)
            first = await asyncio.wait_for(worker.encode(_motion()[0], (0, 0, False)), 2)
            assert first and first[0][0] == b'V'
            if early:
                assert await asyncio.to_thread(imported.wait, 1)
            release.set()
            await worker.refresh()
            assert bool(attempts) == early
            assert await worker.encode(_motion()[0], (0, 0, False))
            await worker.refresh()
            assert len(attempts) == int(early)
        finally:
            release.set()
            worker.close()
            await asyncio.to_thread(worker.thread.join, 2)
            assert not worker.thread.is_alive()

    asyncio.run(check())


@pytest.mark.parametrize('after,delay', [(30, 1 / 30), (15, 1 / 15), (8, 1 / 8)])
def test_ack_after_empty_preview_poll_respects_the_new_session_limit(monkeypatch, after, delay):
    from types import SimpleNamespace

    async def check():
        waits = []

        async def record(seconds):
            waits.append(seconds)

        ready = asyncio.Event()
        ready.set()
        policy = SimpleNamespace(settings=lambda: (after, 85))
        monkeypatch.setattr(server, 'time', SimpleNamespace(perf_counter=lambda: 1.01))
        # Preserve the real delivery event and its cancellation-safe deadline.
        monkeypatch.setattr(server.asyncio, 'sleep', record)
        await server._wait_preview_ack(ready, policy, 1., 15)
        assert waits == pytest.approx([delay - .01])

    asyncio.run(check())


def test_missing_preview_receipt_preserves_the_poll_deadline_and_cancellation():
    async def check():
        event = asyncio.Event()
        policy = server.AdaptivePolicy(pc_cadence=True)
        with pytest.raises(asyncio.CancelledError):
            pending = asyncio.create_task(server._wait_preview_ack(event, policy, server.time.perf_counter(), 1))
            await asyncio.sleep(0)
            pending.cancel()
            await pending
        await asyncio.wait_for(server._wait_preview_ack(event, policy, server.time.perf_counter(), 15), 1)
        assert not event.is_set()

    asyncio.run(check())


def test_late_cumulative_receipts_cannot_set_the_new_stream_clock():
    policy = server.AdaptivePolicy(pc_cadence=True)
    policy.configure_strategy('video')
    policy.sent(1, 100, 0, video=True)
    policy.sent(2, 100, .03, video=True)
    policy.configure_strategy('auto')
    policy.sent(3, 100, .06, video=True)
    assert policy.ack(1, .07)
    assert policy._pc_flight.floor is None
    assert policy.min_rtt is None
    assert policy.outstanding_bytes == 200
    assert policy.ack(3, .25)
    assert policy.min_rtt == pytest.approx(.19)
    assert policy._pc_flight.floor == pytest.approx(.19)
    assert policy._pc_flight.completed == 1
    assert policy.delivery()[0] == 0
    assert policy.ack(2, .26)
    assert policy._pc_flight.completed == 1
    policy.sent(4, 100, .3, video=True)
    policy.sent(5, 100, .31, video=False)
    policy.sent(6, 100, .32, video=True)
    assert policy.ack(6, .42)
    assert policy._pc_flight.completed == 1
    assert policy.delivery()[0] == 0


@pytest.mark.parametrize('transit,maximum', [(.017, 5), (.10, 6), (.18, 8), (.30, 11)])
def test_slow_ordered_pc_presentations_cannot_enlarge_their_own_queue(transit, maximum):
    policy = server.AdaptivePolicy(pc_cadence=True)
    policy.configure_strategy('auto')
    # 47 ms serial processing plus network transit. A long series
    # of equally late ACKs must not grow the allowed flight behind them.
    pending = deque()
    peak = 0
    seq, last, next_sample = 0, 0, 0
    for ms in range(20000):
        now = ms / 1000
        while pending and pending[0][0] <= now:
            when, number = pending.popleft()
            assert policy.ack(number, now=when)
        if now >= next_sample and policy.can_capture(now, video=True):
            seq += 1
            policy.sent(seq, 6000, now, video=True)
            policy.drained(6000, .001)
            last = max(last, now + transit) + .047
            pending.append((last, seq))
            peak = max(peak, len(pending))
            next_sample = now + 1/policy.settings()[0]
    assert seq >= 400
    assert peak <= maximum


@pytest.mark.parametrize('initial,propagation,switch,minimum',
                         [(.19, .19, 3, 41), (.010, .104, 3, 46), (.010, .104, .02, 46), (.21, .018, 3, 56)])
def test_pc_motion_learns_real_propagation_and_route_changes(initial, propagation, switch, minimum):
    policy = server.AdaptivePolicy(pc_cadence=True)
    policy.configure_strategy('video')
    pending = deque()
    seq, next_sample, late = 0, 0, 0
    for ms in range(12000):
        now = ms / 1000
        while pending and pending[0][0] <= now:
            when, number = pending.popleft()
            assert policy.ack(number, now=when)
        if now >= next_sample and policy.can_capture(now, video=True):
            seq += 1
            late += now >= 10
            policy.sent(seq, 4000, now, video=True)
            policy.drained(4000, .001)
            delay = initial if now < switch else propagation
            # TCP maintains order when a route shortens.
            pending.append((max(pending[-1][0] if pending else 0, now + delay), seq))
            next_sample = now + 1/policy.settings()[0]
    assert late >= 2 * minimum, (late, policy.min_rtt, policy.settings())
    policy.reset_delivery()
    assert policy.can_capture(12, video=True)
    assert policy.delivery()[0] == 0


@pytest.mark.parametrize('pc,mobile,dictionary,allowed', [
    (True, False, False, False),   # v3 or v4 without a tile extension
    (True, False, True, True),     # PC only after v4 and dict-v1
    (False, True, True, False),    # mobile negotiation is independent
    (False, False, True, False),
])
def test_pc_cadence_has_no_mobile_wire_capabilities(pc, mobile, dictionary, allowed):
    async def check():
        worker = server._EncoderWorker(adaptive=True, pc_tiles=pc, mobile_tiles=mobile, dict_tiles=dictionary)
        try:
            assert worker.pc_cadence is allowed
            assert not worker.mobile_60 and not worker.regions
            assert worker._precise_wait == (allowed and server.os.name == 'nt')
        finally:
            worker.close()
    asyncio.run(check())


@pytest.mark.parametrize('strategy', ['auto', 'video'])
def test_pc_h1_can_run_at_60_reduce_under_backpressure_and_return_to_exact_pixels(strategy):
    e = AdaptiveEncoder(policy=server.AdaptivePolicy(pc_cadence=True), enable_video=True)
    e.pc_tiles = e.dict_tiles = e.pc_cadence = True
    e.configure_strategy(strategy, 4096)
    pictures = _motion()
    decoder = av.CodecContext.create('h264', 'r')
    rates = []
    now = 0
    try:
        for i in range(200):
            now += 1 / e.policy.settings()[0]
            [(kind, body)] = e.encode(pictures[i % 4], now=now)
            _receipt(e, body, now, kind=kind)
            if i == 0:
                assert kind == b'V' and body[0] == 1
                continue
            assert kind == b'H' and body[0] == 1
            if body[1] == 3:
                rates.append(e.video_encoder.codec.framerate)
            (decoded,) = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
            assert (decoded.width, decoded.height) == pictures[0].size
        assert rates == [30, 60]
        e.policy.drained(8192, .5)
        assert e.policy.constrained() and e.policy.settings()[0] <= 12
        assert not e.policy.high_refresh_ready(video=True)
        for i in range(200, 480):
            now += 1 / e.policy.settings()[0]
            frame = pictures[i % 4]
            [(kind, body)] = e.encode(frame, now=now)
            assert kind == b'H' and body[0] == 1
            if i == 200:
                assert body[1] == 3 and e.video_parameters[2] == 500000
            _receipt(e, body, now)
        assert not e.policy.constrained() and e.video_fps == 60
        assert not e.encode(frame, now=now + .02)
        batch = e.encode(frame, now=now + 5)
        assert batch[0][0] == b'F' and batch[0][1][1] & 1
        assert not e.lossy and e.previous.tobytes() == frame.tobytes()
        assert not e.encode(frame, now=now + 6)
    finally:
        e.close()


@pytest.mark.parametrize('rate,source,expected', [
    (4096, 60, 60), (4096, 45, 45), (4096, 30, 30), (1024, 60, 30), (2048, 60, 30)])
def test_pc_only_counts_new_pixels_and_resets_on_mode_change(rate, source, expected):
    e = AdaptiveEncoder(policy=server.AdaptivePolicy(pc_cadence=True), enable_video=True)
    e.pc_tiles = e.dict_tiles = e.pc_cadence = True
    e.configure_strategy('auto', rate)
    images = [Image.new('RGB', (64, 64), color) for color in ('red', 'blue')]
    try:
        previous = None
        for tick in range(300):
            index = tick * source // 60
            now = tick / 60
            [(_, body)] = e._h264(images[index % 2], (tick % 64, 8, True), now, changed=index != previous)
            previous = index
            _receipt(e, body, now)
        assert e.video_fps == expected
        e.configure_strategy('auto', 512)
        assert not e._picture_times
        e.configure_strategy('office', 4096)
        assert e.video_encoder is None
        assert all(kind == b'F' for kind, _ in e.encode(images[0], now=6))
    finally:
        e.close()


def test_pc_slow_lossless_after_encode_error_gets_independent_preview_and_still_repairs(monkeypatch):
    from windows.office_video import H264Encoder

    def fail(*_):
        raise RuntimeError('synthetic failure')
    monkeypatch.setattr(H264Encoder, 'encode', fail)
    e = AdaptiveEncoder(policy=server.AdaptivePolicy(pc_cadence=True), enable_video=True)
    e.pc_tiles = e.dict_tiles = e.pc_cadence = True
    e.configure_strategy('auto', 4096)
    try:
        size = (640, 480)
        e.encode(Image.new('RGB', size), now=0)
        e.encode(Image.new('RGB', size), now=.4)
        reset = e.encode(noise(1, size), now=.5)
        assert reset and {kind for kind, _ in reset} == {b'F'} and reset[0][1][1] & 1
        assert e.diagnostics()['reason'] == 'video_encode_failed'
        e.policy.png_delivered(.749)
        assert e.encode(noise(2, size), now=1)[0][0] == b'F'
        e.policy.png_delivered(.8)
        current = noise(3, size)
        [(kind, body)] = e.encode(current, now=2)
        assert kind == b'V' and body[0] == 1
        assert e.diagnostics()['reason'] == 'video_encode_failed'
        assert e.encode(current, now=3)[0][0] == b'F'
        assert not e.lossy and e.previous.tobytes() == current.tobytes()
        e.configure_strategy('office', 4096)
        assert e.encode(noise(4, size), now=4)[0][0] == b'F'
    finally:
        e.close()


def test_actual_encoded_area_limits_pc_cadence_and_video_opt_out_is_respected(monkeypatch):
    from windows.office_video import H264Encoder
    clocks = []

    def spy(self, *args, **kwargs):
        clocks.append((args, kwargs['fps']))

    monkeypatch.setattr(H264Encoder, '__init__', spy)
    monkeypatch.setattr(H264Encoder, 'encode', lambda *_: b'synthetic')
    monkeypatch.setattr(H264Encoder, 'close', lambda *_: None)
    for size, fps in [((1920, 1080), 60), ((1080, 1920), 60), ((1922, 1080), 30), ((2732, 2048), 30)]:
        e = AdaptiveEncoder(policy=server.AdaptivePolicy(pc_cadence=True), enable_video=True)
        e.pc_tiles = e.dict_tiles = e.pc_cadence = True
        e.configure_strategy('auto', 4096)
        picture = Image.new('RGB', size)
        try:
            for tick in range(300):
                now = tick/60
                [(kind, body)] = e._h264(picture, (0, 0, False), now)
                _receipt(e, body, now)
            assert clocks[-1] == (size, fps)
            assert kind == b'H' and body[0] == 1
        finally:
            e.close()
    before = len(clocks)
    e = AdaptiveEncoder(policy=server.AdaptivePolicy(pc_cadence=True), enable_video=False)
    e.pc_tiles = e.dict_tiles = e.pc_cadence = True
    e.configure_strategy('auto', 4096)
    try:
        for i, image in enumerate(_motion()):
            assert all(kind != b'H' for kind, _ in e.encode(image, now=i))
        assert len(clocks) == before
    finally:
        e.close()


def _pc_rate_with_receipts(strategy, rtts, *, pc=True, desktop=(960, 540)):
    """Drive the real encoder with a propagating path and ordered synthetic receipts."""
    policy = server.AdaptivePolicy(pc_cadence=pc)
    encoder = AdaptiveEncoder(policy=policy, enable_video=True)
    encoder.pc_tiles = encoder.pc_cadence = pc
    encoder.mobile_tiles = encoder.mobile_60 = not pc
    encoder.dict_tiles = True
    encoder.configure_strategy(strategy, 4096)
    image = Image.new('RGB', desktop, '#906cad')
    try:
        encoder._h264(image, (0, 0, False), 0)
        assert encoder.video_parameters[2] == 2_000_000
        pending = deque()
        when = 0.
        results = []
        for receipts in rtts:
            for delay in receipts:
                when += .05
                while pending and pending[0][0] <= when:
                    t, seq = pending.popleft()
                    assert policy.ack(seq, now=t)
                sequence = 10 + round(20 * when)
                policy.sent(sequence, 6800, now=when, video=True)
                policy.drained(6800, .001)
                pending.append((max(pending[-1][0] + .001 if pending else 0., when + delay), sequence))
            assert policy.settings()[1] >= 88 and policy.video_limit() == 4_000_000
            encoder._h264(image, (0, 0, False), when)
            results.append(encoder.video_parameters[2])
        return results
    finally:
        encoder.close()


@pytest.mark.parametrize('strategy', ['auto', 'video'])
def test_pc_video_rate_can_recover_without_doubling_into_a_busy_path(strategy):
    ramp = [.18] * 44 + [.245] * 24
    # Several frames complete 65 ms above the path floor. Their independent
    # confirmation window is not as noisy as the most recent single ACK.
    assert _pc_rate_with_receipts(strategy, [ramp, [.18] * 32]) == [2_000_000, 4_000_000]


@pytest.mark.parametrize('next_path', [.245, .27])
def test_a_new_stable_rtt_cannot_permanently_hold_the_pc_starting_rate(next_path):
    # The route baseline may still reflect the previous network when the
    # new delay stays within the existing jitter allowance.
    flights = [[.18] * 44 + [next_path] * 24, [next_path] * 120]
    assert _pc_rate_with_receipts('auto', flights) == [2_000_000, 4_000_000]


@pytest.mark.parametrize('rtts', [[.18] * 70, [.18] * 60 + [.23] * 2 + [.18] * 8])
def test_slow_propagation_or_a_short_ack_spike_does_not_block_the_pc_upgrade(rtts):
    assert _pc_rate_with_receipts('auto', [rtts]) == [4_000_000]


@pytest.mark.parametrize('pc,desktop', [(False, (960, 540)), (True, (1922, 1080))])
def test_only_the_1080p_pc_cadence_can_defer_a_rate_increase(pc, desktop):
    assert _pc_rate_with_receipts('auto', [[.18] * 44 + [.245] * 24],
                                  pc=pc, desktop=desktop) == [4_000_000]
