"""Replay delayed presentation, sender pressure and recovery without a real network."""
import struct
import time
from collections import deque

import av
import pytest
from PIL import Image

from tests.test_office_delta import Decoder
from tests.test_office_server import service, send, receive, until
from tests.test_office_session_v3 import configured, setup
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy, VIDEO_HEADER, PNG_HEADER


def preview(strategy='video'):
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy(strategy, 4096)
    image = Image.new('RGB', (640, 480), '#243048')
    [(kind, body)] = encoder.encode(image, now=0)
    assert kind == b'V'
    encoder.policy.sent(encoder.sequence, len(body), now=.01, preview=True)
    return encoder, image


@pytest.mark.parametrize('strategy', ['auto', 'video'])
def test_delayed_first_draw_keeps_cursor_and_newest_pixels_without_repair_burst(strategy):
    encoder, image = preview(strategy)
    try:
        assert encoder.encode(image, now=.4) == []
        image.paste('red', (5, 5, 290, 330))
        assert encoder.encode(image, now=1.5) == []
        [(kind, metadata)] = encoder.encode(image, (12, 30, True), now=2)
        assert kind == b'F' and PNG_HEADER.unpack(metadata)[5:] == (12, 30, 1, 0, 0)
        encoder.policy.sent(encoder.sequence, len(metadata), now=2)
        assert encoder.policy.ack(encoder.sequence, now=6.245)
        assert not encoder.policy.preview_pending() and encoder.policy.constrained()
        image.paste('green', (5, 5, 290, 330))
        [(kind, body)] = encoder.encode(image, (12, 30, True), now=6.25)
        assert kind == b'H' and body[1] == 3
        assert encoder.video_parameters == (640, 480, 500000)
        decoder = av.CodecContext.create('h264', 'r')
        [frame] = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
        assert (frame.width, frame.height) == image.size
        r, g, b = frame.to_image().getpixel((72, 70))
        assert g > r + 50 and g > b + 50
        assert encoder.encode(image, (12, 30, True), now=6.5) == []
        assert encoder.encode(image, (12, 30, True), now=8.51) == []
        repair = encoder.encode(image, (12, 30, True), now=10.6)
        assert repair[0][0] == b'F' and repair[0][1][1] & 1
        assert Decoder().apply([payload for _,payload in repair]).tobytes() == image.tobytes()
    finally:
        encoder.close()


def test_slow_start_with_no_motion_does_not_immediately_send_full_desktop():
    encoder, image = preview()
    try:
        assert encoder.policy.ack(1, now=6.25)
        assert encoder.encode(image, now=6.3) == []
        assert encoder.encode(image, now=10.1) == []
        assert encoder.encode(image, now=10.4)[0][0] == b'F'
    finally:
        encoder.close()


def test_slow_first_write_and_cursor_motion_do_not_trigger_a_full_repaint():
    encoder, image = preview()
    try:
        encoder.policy.drained(81920, .8)
        assert encoder.policy.can_capture(now=.85)
        [(kind, metadata)] = encoder.encode(image, (12, 30, True), now=1)
        assert kind == b'F' and len(metadata) == PNG_HEADER.size
        encoder.policy.sent(2, len(metadata), now=1)
        assert encoder.policy.ack(2, now=6.2)
        assert encoder.encode(image, (12, 30, True), now=6.3) == []
        [(kind, metadata)] = encoder.encode(image, (13, 31, True), now=10.4)
        assert kind == b'F' and len(metadata) == PNG_HEADER.size
        assert encoder.encode(image, (13, 31, True), now=10.5) == []
        assert encoder.encode(image, (13, 31, True), now=14.6)[0][1][1] & 1
    finally:
        encoder.close()


def test_slow_delivery_limits_inflight_work_then_recovers_on_distinct_feedback():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 81920, now=0, preview=True)
    p.drained(81920, .4)
    assert p.can_capture(now=.5)
    assert p.ack(1, now=6.2) and p.constrained()
    assert p.settings()[0] <= 12
    p.sent(2, 34000, now=7)
    assert not p.can_capture(now=7.01)
    p.drained(34000, .001)
    assert p.ack(2, now=7.03)
    for n in range(3, 6):
        p.sent(n, 3000, now=8)
        p.drained(3000, .001)
    assert not p.can_capture(now=8.01)
    assert p.ack(5, now=8.03)
    for _ in range(10):
        assert p.ack(5, now=8.03) and p.constrained()
    for n in range(6, 11):
        p.sent(n, 3000, now=n+4)
        p.ack(n, now=n+4.03)
    assert not p.constrained() and p.settings()[0] > 12
    p.drained(30636, 19.469)
    assert p.constrained()
    p.sent(11, 10000, now=14.1, preview=True)
    p.reset_delivery()
    assert not p.preview_pending() and p.can_capture(now=15)


def feed(policy, seq, start, rtt, *, size=2048, drain=.001):
    policy.sent(seq, size, now=start)
    policy.drained(size, drain)
    assert policy.ack(seq, now=start + rtt)


@pytest.mark.parametrize('mode', ['auto', 'video'])
@pytest.mark.parametrize('lag', [.35, 1.6])
def test_new_stable_route_recovers_without_reconnect(mode, lag):
    policy = AdaptivePolicy()
    policy.configure_strategy(mode)
    feed(policy, 0, 0, .02)
    for i in range(1, 34):
        feed(policy, i, i * (lag + .1), lag + (i % 3) * .006)
        if i == 1:
            assert policy.min_rtt == pytest.approx(.02)
            if lag >= 1:
                assert policy.constrained()
    assert policy.min_rtt == pytest.approx(lag)
    assert not policy.constrained() and policy.settings()[0] >= 12
    assert policy.queue_ewma < .03
    feed(policy, 34, 34 * (lag + .1), .025)
    assert policy.min_rtt == pytest.approx(.025)


def test_one_delayed_flight_cannot_destroy_frame_rate_or_move_baseline():
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    feed(policy, 0, 0, .02)
    for i in range(1, 21):
        policy.sent(i, 500, now=.1 + i / 60)
        policy.drained(500, .001)
    for i in range(1, 21):
        assert policy.ack(i, now=1.7 + i / 60)
    assert policy.min_rtt == pytest.approx(.02)
    assert policy.constrained() and policy.settings()[0] == 12
    for i in range(21, 28):
        feed(policy, i, 2.1 + (i - 21) * .1, .03)
    assert not policy.constrained() and policy.settings()[0] > 12


@pytest.mark.parametrize('kind', ['queue', 'blocked', 'large', 'duplicate', 'idle'])
def test_unreliable_or_incomplete_evidence_cannot_raise_delivery_baseline(kind):
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    feed(policy, 0, 0, .02)
    for i in range(1, 16):
        if kind == 'duplicate' and i > 1:
            assert policy.ack(1, now=i)
            continue
        feed(policy, i, i * (9 if kind == 'idle' else 2),
             .65 + (i * .08 if kind == 'queue' else 0),
             size=400000 if kind == 'large' else 2048,
             drain=.42 if kind == 'blocked' else .001)
    assert policy.min_rtt == pytest.approx(.02)
    assert policy.constrained()
    assert not policy.ack(1000, now=200)
    assert policy.outstanding_bytes == 0
    if kind == 'blocked':
        assert policy.settings()[0] <= 2


def test_delivery_reset_discards_partial_route_evidence():
    policy = AdaptivePolicy()
    policy.configure_strategy('video')
    feed(policy, 0, 0, .02)
    for i in range(1, 6):
        feed(policy, i, i, .7)
    policy.reset_delivery()
    feed(policy, 6, 6, .7)
    assert policy.min_rtt == pytest.approx(.02)
    policy.configure_strategy('auto')
    feed(policy, 7, 7, .035)
    assert policy.min_rtt == pytest.approx(.035)


@pytest.mark.parametrize('lag, jitter', [(.35, .08), (1.75, .15)])
def test_variable_but_stable_delivery_resumes_with_a_bounded_margin(lag, jitter):
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    feed(policy, 0, 0, .02)
    for i in range(1, 32):
        value = lag + jitter * (1, 0, -1, 0, .5, -.5)[(i - 1) % 6]
        feed(policy, i, i * (lag + jitter + .1), value)
    assert policy.min_rtt == pytest.approx(lag - jitter)
    assert not policy.constrained() and policy.settings()[0] >= 12
    # A fresh large delay must still trip the in-flight limit.
    feed(policy, 32, 32 * (lag + jitter + .1), lag + .85)
    assert policy.constrained()
    policy.sent(33, 33000, now=81)
    assert not policy.can_capture(now=81.1)


def test_delay_is_not_rebased_while_rising_and_backpressure_can_still_cut_to_one():
    policy = AdaptivePolicy()
    policy.configure_strategy('video')
    feed(policy, 0, 0, .02)
    for i in range(1, 25):
        feed(policy, i, i * 2, .6 + .02 * i)
    assert policy.min_rtt == pytest.approx(.02)
    assert policy.constrained() and 4 <= policy.settings()[0] <= 6
    for i in range(25, 35):
        feed(policy, i, i * 2, 1.2, drain=.4)
    assert policy.settings()[0] == 1
    assert policy.min_rtt == pytest.approx(.02)


def test_ordered_frames_keep_flowing_across_a_delayed_route_and_recovery():
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    timeline = deque()
    sent = 0
    next_send = 0
    intervals = []
    for start, end, lag in ((0, 2, .02), (2, 9, .35), (9, 20, 1.6), (20, 30, .08)):
        previous = sent
        for tick in range(start * 200, end * 200):
            now = tick / 200
            while timeline and timeline[0][0] <= now:
                due, seq = timeline.popleft()
                assert policy.ack(seq, now=due)
            if now < next_send or not policy.can_capture(now=now):
                continue
            sent += 1
            policy.sent(sent, 2300, now=now)
            policy.drained(2300, .001)
            next_send = now + 1 / policy.settings()[0]
            # Delivery is ordered. A shorter route cannot overtake older frames.
            delay = lag * (1.05, .95, 1.0)[sent % 3]
            due = max(now + delay, timeline[-1][0] if timeline else 0)
            timeline.append((due, sent))
            assert len(timeline) <= 64
            assert policy.outstanding_bytes == 2300 * len(timeline)
        intervals.append(sent - previous)
    assert intervals[1] >= 84 and intervals[2] >= 44
    assert intervals[3] >= 150 and not policy.constrained()


def test_deferred_preview_does_not_change_lossless_office_contract():
    encoder, image = preview('office')
    try:
        image.paste('white', (15, 15, 32, 32))
        assert encoder.encode(image, now=1) == []
        assert encoder.policy.ack(1, now=6.2)
        frames = encoder.encode(image, now=6.3)
        assert frames[0][0] == b'F' and encoder.policy.settings()[0] == 60
        assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
    finally:
        encoder.close()


def test_policy_change_during_pending_preview_does_not_reset_desktop_or_starve_input(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    displays, _ = setup(receiver)
    with connect() as sock:
        auth(sock, {'codec':'adaptive-v3'})
        config = configured(role='display', display=True, strategy='video', video=True)
        send(sock, config)
        until(sock, 'ready')
        until(sock, 'state')
        kind, preview_body = receive(sock)
        assert kind == b'V'
        until(sock, 'status')
        before = list(displays[0].calls)
        send(sock, dict(config, strategy='auto', rate_kbps=4096))
        send(sock, dict(type='pointer_button', x=12, y=23, button=1, down=True))
        send(sock, dict(type='pointer_button', x=12, y=23, button=1, down=False))
        deadline = time.monotonic()+2
        while len(inputs[0].events)<4 and time.monotonic()<deadline:
            time.sleep(.005)
        assert [v['down'] for v in inputs[0].events if v['type']=='button'] == [True, False]
        kind, status = receive(sock)
        assert kind == b'J' and status['type']=='status' and status['strategy']=='auto'
        assert status['rate_kbps']==4096 and displays[0].calls==before
        send(sock, dict(type='ack', sequence=struct.unpack_from('!I', preview_body, 2)[0]))
        kind, body = receive(sock)
        while kind == b'J':
            kind, body = receive(sock)
        assert kind == b'F' and body[1]&1
        send(sock, {'type':'stop'})


def test_render_ack_distinguishes_sub_tick_delivery_on_windows(monkeypatch):
    import types
    import windows.office_adaptive as adaptive
    now = [100.0]
    monkeypatch.setattr(adaptive, "time", types.SimpleNamespace(
        monotonic=lambda: int(now[0]*64)/64, perf_counter=lambda: now[0]))
    policy = AdaptivePolicy()
    policy.sent(1, 640)
    now[0] += .0065
    assert policy.ack(1)
    assert policy.delivery()[1] == 6
    policy.sent(2, 640)
    now[0] += .002
    assert policy.can_capture()
    assert policy.ack(2)
    assert policy.min_rtt == pytest.approx(.002)
