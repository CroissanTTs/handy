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


@pytest.mark.parametrize('decoder_error', [False, True])
def test_mobile_tiny_changes_during_repair_do_not_replace_the_entire_desktop(decoder_error):
    """Unchanged texture in a repair tile isn't a moving picture."""
    engine = AdaptiveEncoder(enable_video=True)
    engine.mobile_tiles = engine.dict_tiles = True
    engine.configure_strategy('auto', 1024)
    if decoder_error:
        engine.configure_video(False, decode_failed=True)
    # Four 2x2 animation marks straddling tile boundaries on thumbnails.
    # The unaltered background alone would cost over 190 KiB per frame.
    image = Image.new('RGB', (768, 448), '#283548')
    rng = random.Random(31)
    centers = ((64, 64), (704, 64), (64, 384), (704, 384))
    for x, y in centers:
        tile = Image.frombytes('RGB', (128, 128), rng.randbytes(128*128*3))
        image.paste(tile, (x - 64, y - 64))
    try:
        assert engine.encode(image, now=0)[0][0] == b'V'
        for i in range(1, 42):
            for x, y in centers:
                image.paste((i, 0, 0), (x - 1, y - 1, x + 1, y + 1))
            [(kind, _)] = engine.encode(image, (290 + i, 77, True), now=i/15)
            assert kind == b'F'
        assert not engine.lossy
        movie = Image.frombytes('RGB', image.size, rng.randbytes(image.width*image.height*3))
        assert engine.encode(movie, now=3)[0][0] == (b'V' if decoder_error else b'H')
    finally:
        engine.close()


def test_metered_mobile_scroll_does_not_repeatedly_reset_preview_while_moving():
    from tests.office_workload_benchmark import Settings, Workload
    page = Workload(Settings(size=(960, 540), fps=10), 'scroll')
    engine = AdaptiveEncoder(enable_video=True)
    engine.mobile_tiles = engine.dict_tiles = True
    engine.configure_strategy('auto', 1024)
    try:
        assert engine.encode(*page.frame(0), now=0)[0][0] == b'V'
        for i in range(1, 22):
            image, cursor = page.frame(i)
            [(kind, _)] = engine.encode(image, cursor, now=i/10)
            assert kind == b'H'  # Can't scroll-copy until the whole bitmap is exact.
        # Stopping permits exactly one bridge back to the lossless canvas.
        recovery = []
        for i in range(22, 56):
            recovery.extend(kind for kind, _ in engine.encode(image, (i, 40, True), now=i/10))
        assert recovery.count(b'V') == 1 and not engine.lossy
        assert engine.encode(*page.frame(22), now=6)[0][0] == b'F'
    finally:
        engine.close()


@pytest.mark.parametrize('scenario', ['immediate', 'cursor', 'backlog'])
def test_tiny_hover_thumbnail_preserves_exact_desktop_but_a_movie_still_switches(scenario):
    from windows.office_budget import DEFAULT_BURST_BYTES
    from windows.office_delta import HEADER
    engine = AdaptiveEncoder(enable_video=True)
    engine.mobile_tiles = engine.dict_tiles = True
    engine.configure_strategy('auto', 1024)
    page = Image.new('RGB', (960, 640), '#24272b')
    rng = random.Random(23)
    try:
        engine.encode(page, now=0)
        for i in range(1, 10):
            engine.encode(page, now=i/10)
        assert not engine.lossy
        if scenario == 'backlog':
            engine.policy.sent(engine.sequence, 24576, now=.9)
        for i in range(2):
            thumbnail = Image.frombytes('RGB', (184, 96), rng.randbytes(184*96*3))
            page.paste(thumbnail, (299, 72))
            [(kind, payload)] = engine.encode(page, (300+i, 70, True), now=1+i/10)
            if scenario == 'backlog':
                assert kind == b'H' and payload[1] & 1
                break
            if i == 0:
                assert kind == b'F' and not engine.lossy
                assert not payload[1] & 1 and 49152 <= len(payload) <= DEFAULT_BURST_BYTES
                if scenario == 'cursor':
                    [(kind, payload)] = engine.encode(page, (304, 70, True), now=1.05)
                    assert kind == b'F' and len(payload) == HEADER.size
            else:
                assert kind == b'H' and payload[1] & 1
    finally:
        engine.close()
