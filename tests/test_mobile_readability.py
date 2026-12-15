"""A small animated editor must regain an exact canvas over a jittery connection."""
import random

import pytest
from PIL import Image

from tests.office_jitter_benchmark import replay
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy


def test_coding_after_a_movie_rebuilds_a_lossless_surface_under_jitter():
    r = replay(duration=22, size=(1280, 800))
    assert r['initial'].get('H')
    assert r['first_exact_s'] is not None and r['first_exact_s'] < 11, r
    assert r['editor']['F'] > r['editor'].get('H', 0)
    assert r['last_half_fps'] >= 6 and r['last_half_KB_s'] < 35, r


@pytest.mark.parametrize('updates', ['text', 'mouse', 'both'])
def test_constrained_auto_leaves_avc_even_if_the_pointer_never_stops(updates):
    engine = AdaptiveEncoder(enable_video=True)
    engine.mobile_tiles = engine.dict_tiles = True
    engine.configure_strategy('auto', 4096)
    random_picture = Image.frombytes('RGB', (800, 480), random.Random(50).randbytes(800*480*3))
    editor = Image.new('RGB', random_picture.size, '#24272b')
    engine.encode(editor, now=0)
    engine.policy.sent(1, 67000, 0, preview=True)
    assert engine.policy.ack(1, now=3) and engine.policy.constrained()
    try:
        assert engine.encode(random_picture, now=3.1)[0][0] == b'H'
        for i in range(40):
            current = editor.copy()
            if updates != 'mouse':
                current.paste('#faedbe', (302+i, 33, 305+i, 50))
            engine.encode(current, (1 if updates == 'text' else i, 98, True), 3.2+i*.15)
            if i > 24:
                assert not engine.lossy and engine.video_encoder is None
        assert engine.encode(random_picture, now=11)[0][0] == b'H'
    finally:
        engine.close()


def _flight():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 70000, 0, preview=True)
    assert p.ack(1, now=3)
    t = 3.
    for i, lag in enumerate([1.1,.65,1.4,.92,1.1,.78,1.35,.61], 2):
        p.can_capture(t, route_ms=510, measuring=True)
        p.sent(i, 1850, t)
        p.drained(1850,.001)
        t += lag
        assert p.ack(i, now=t)
    assert p.constrained()
    return p, t


@pytest.mark.parametrize('block', ['drain', 'pending', 'overdue', 'route', 'no_measurement', 'pause'])
def test_long_path_never_waives_a_real_stall(block):
    p, now = _flight()
    for i in range(3):
        p.sent(50+i, 1450, now)
    assert p.can_capture(now, route_ms=510, measuring=True)
    if block == 'drain':
        p.drained(64, .4)
    if block == 'pending':
        p.sent(53, 33000, now)
    if block == 'overdue':
        now += 4
    if block == 'pause':
        p.reset_delivery()
        for i in range(3):
            p.sent(54+i, 1450, now)
    assert not p.can_capture(now, route_ms=10 if block == 'route' else 510, measuring=block!='no_measurement')
