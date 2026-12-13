"""Replay delayed presentation, sender pressure and recovery without a real network."""
import struct
import time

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
