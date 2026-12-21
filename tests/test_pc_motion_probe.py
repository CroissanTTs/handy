"""Prove a periodic AVC cost check is equivalent to the full RGB comparison."""
from hashlib import sha256
from unittest.mock import patch

import pytest
from PIL import Image

from tests.pc_switch_smoke import document, motion, slides
from tests.test_office_adaptive import noise
from tests.test_office_delta import Decoder
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy, _VideoTileChange
from windows.office_delta import FrameChange, TILE
from windows.office_video import H264Encoder


def test_desktop_slide_matches_apple_80_geometry():
    frames = slides(document)
    first = next(frames)
    white, blue, black = (255, 255, 255), (0, 0, 255), (0, 0, 0)
    assert first.size == (1920, 1080)
    assert first.getpixel((4, 0)) == first.getpixel((83, 8)) == blue
    assert first.getpixel((3, 0)) == white
    # Each step introduces another 104 pixels, with a 12-pixel gutter.
    for step in range(1, 7):
        frame = next(frames)
        edge = 1920 - 104 * step
        assert frame.getpixel((edge - 1, 0)) == white
        assert [frame.getpixel((edge + dx, 0)) for dx in range(12)] == [black] * 12
        assert frame.getpixel((edge + 12, 0)) == white
        assert frame.getpixel((edge + 16, 0)) == blue
        assert frame.getpixel((edge + 95, 67)) == black
        assert frame.getpixel((edge + 95, 65)) == white
    assert next(frames, None) is None


@pytest.mark.parametrize("scene", ("sidebar", "title", "space"))
def test_mac_81_motion_recovers_every_header_marker(scene):
    marker = 512 if scene == "title" else 8
    for phase, picture in enumerate(motion(document, scene)):
        value = sum((picture.getpixel((marker+16+32*bit, 24))[0] == 255) << bit for bit in range(5))
        assert value == phase
    assert phase == 24
    final = document(37 if scene == "space" else 24*32)
    assert picture.crop((0, 40, 1920, 1080)).tobytes() == final.crop((0, 40, 1920, 1080)).tobytes()


def pc(strategy='auto', rate=4096):
    encoder = AdaptiveEncoder(policy=AdaptivePolicy(pc_cadence=True), enable_video=True)
    encoder.pc_cadence = encoder.pc_tiles = encoder.dict_tiles = True
    encoder.configure_strategy(strategy, rate)
    return encoder


def _exact_desktop(encoder, base, rtt=.01):
    for t in (0, .8):
        frames = encoder.encode(base, now=t)
        encoder.policy.sent(encoder.sequence, sum(len(b) for _, b in frames), now=t, preview=t == 0)
        encoder.policy.ack(encoder.sequence, now=t+rtt)
    assert not encoder.lossy


@pytest.mark.parametrize('reason', ['presented', 'no_hint', 'old', 'future', 'slow', 'debt',
                                    'legacy', 'region', '30hz', 'typing', 'scroll'])
def test_pc_prediction_requires_clear_path_and_costly_nonreusable_pixels(monkeypatch, reason):
    enc = pc()
    monkeypatch.setattr(H264Encoder, 'encode', lambda *_: b'encoded')
    try:
        base = noise(31, (192, 128)) if reason == 'scroll' else Image.new('RGB', (192, 128), 'white')
        _exact_desktop(enc, base, .038 if reason == 'slow' else .01)
        if reason == 'debt':
            enc.policy.sent(42, 100, now=.93)
        if reason == 'legacy':
            enc.pc_cadence = False
        if reason == 'region':
            enc.regions = True
        if reason == '30hz':
            enc.policy.max_fps = 30
        image = noise(17, base.size)
        if reason == 'typing':
            image = base.copy()
            image.putpixel((0, 0), (0,0,0))
            image.putpixel((191, 127), (0,0,0))
        if reason == 'scroll':
            image.paste(base.crop((0, 64, 192, 128)), (0, 0))
            assert FrameChange(base, image).scroll is not None
        stamp = {'no_hint': None, 'old': .849, 'future': 1.01}.get(reason, .91)
        frames = enc.encode(image, now=1, last_motion=stamp)
        assert frames and {kind for kind, _ in frames} == ({b'H'} if reason == 'presented' else {b'F'})
    finally:
        enc.close()


@pytest.mark.parametrize('interruption', ['none', 'pause', 'more_motion', 'debt', 'expired'])
def test_pc_desktop_transition_repair_needs_sustained_actual_stillness(monkeypatch, interruption):
    enc = pc()
    monkeypatch.setattr(H264Encoder, 'encode', lambda *_: b'encoded')
    try:
        _exact_desktop(enc, Image.new('RGB', (192, 128), 'white'))
        image = noise(1, (192, 128))
        assert enc.encode(image, now=1, last_motion=.92)[0][0] == b'H'
        if interruption == 'debt':
            enc.policy.sent(42, 100, now=1)
        if interruption == 'more_motion':
            image = noise(2, image.size)
            enc.encode(image, now=1.5, last_motion=.92)
        start = 2.14 if interruption == 'expired' else 1.55
        for t in [start, start+.11, start+(.31 if interruption == 'pause' else .22)]:
            enc.encode(image, now=t, last_motion=.92)
        assert enc.lossy == (interruption != 'none')
    finally:
        enc.close()


@pytest.mark.parametrize('size', [(640, 360), (759, 429), (1920, 1080)])
def test_exact_whole_tiles_include_a_single_pixel_and_partial_edges(size):
    w, h = size
    old = noise(1, size)
    new = noise(2, size)
    for x in range(TILE, w // 2, TILE):
        new.paste(old.crop((x, TILE, x + TILE, 2*TILE)), (x, TILE))
    for x in range(TILE, w // 2, 2*TILE):
        point = (x + 17, TILE + 39)
        r, g, b = new.getpixel(point)
        new.putpixel(point, (r, g, b ^ 1))
    exact = FrameChange(old, new)
    quick = _VideoTileChange.detect(old, new)
    assert quick.box == exact.box == (0, 0, w, h)
    assert quick.scroll is exact.scroll is None
    for x in range(0, w, TILE):
        for y in range(0, h, TILE):
            rect = x, y, min(x+TILE, w), min(y+TILE, h)
            assert exact.has_changes(rect) == quick.has_changes(rect)
    encoder = pc()
    try:
        encoder.lossy = True
        encoder._cost_tiles.previous = old
        assert encoder._large_png_cost(new, exact) == encoder._large_png_cost(new, quick) > 32768
        # The cheapest sampled tile is already cached.
        encoder._cost_tiles._patch(new, (0, 0, TILE, TILE))
        assert encoder._large_png_cost(new, exact) == encoder._large_png_cost(new, quick) == 0
    finally:
        encoder.close()


@pytest.mark.parametrize('offset', [-17, 1, 32, 63, 127])
def test_no_verified_scroll_can_be_misclassified_as_dense_motion(offset):
    old = noise(3, (640, 360))
    new = noise(4, old.size)
    # A copy of precisely 64 rows, at an unaligned destination.
    top = 131
    new.paste(old.crop((0, top + offset, old.width, top + offset + TILE)), (0, top))
    assert FrameChange(old, new).scroll is not None
    assert _VideoTileChange.detect(old, new) is None


def test_sparse_corners_repeats_and_letterboxing_take_the_full_path():
    old = noise(4, (641, 371))
    assert _VideoTileChange.detect(old, old) is None
    assert _VideoTileChange.detect(old, old.copy()) is None
    new = old.copy()
    new.putpixel((0, 0), (1, 2, 3))
    new.putpixel((640, 370), (7, 8, 9))
    assert _VideoTileChange.detect(old, new) is None
    new = noise(5, old.size)
    new.paste(old.crop((0, 0, old.width, 1)), (0, 0))
    assert _VideoTileChange.detect(old, new) is None


@pytest.mark.parametrize('strategy', ['auto', 'video'])
def test_unchanged_packets_and_lossless_repair_after_periodic_recheck(strategy, monkeypatch):
    # Compare the exact encoder input without relying on x264 thread scheduling.
    monkeypatch.setattr(H264Encoder, 'encode', lambda _, img: sha256(img.tobytes()).digest())
    original, candidate = pc(strategy), pc(strategy)
    size = (640, 360)
    start = Image.new('RGB', size, 'black')
    a, b = noise(8, size), noise(9, size)
    c = b.copy()
    c.putpixel((17, 59), (10, 20, 30))
    try:
        for time, pic in [(0, start), (.1, a), (.75, b), (.9, b), (1.2, c), (1.4, c), (3.6, c)]:
            with patch.object(_VideoTileChange, 'detect', return_value=None):
                before = original.encode(pic, now=time)
            with patch.object(_VideoTileChange, 'detect', wraps=_VideoTileChange.detect) as calls:
                after = candidate.encode(pic, now=time)
            if time == .75:
                assert calls.call_count == 1 and after[0][0] == b'H'
            assert before == after
            assert candidate.diagnostics() == original.diagnostics()
            assert candidate._motion_probe == original._motion_probe
        assert candidate.video_encoder is None and after[0][0] == b'F'
        assert Decoder().apply([body for _, body in after]).tobytes() == c.tobytes()
    finally:
        candidate.close()
        original.close()


@pytest.mark.parametrize('size', [(320, 240), (2048, 1536)])
def test_small_and_oversize_inputs_keep_the_original_comparison(size):
    assert _VideoTileChange.detect(noise(4, size), noise(5, size)) is None


@pytest.mark.parametrize('reason', ['legacy', 'mobile', 'lower_rate', 'before_due'])
def test_whole_tile_probe_is_confined_to_periodic_full_rate_pc_video(monkeypatch, reason):
    monkeypatch.setattr(H264Encoder, 'encode', lambda _, img: sha256(img.tobytes()).digest())
    encoder = pc(rate=2048 if reason == 'lower_rate' else 4096)
    if reason == 'legacy':
        encoder.pc_cadence = encoder.dict_tiles = False
    if reason == 'mobile':
        encoder.mobile_tiles = True
        encoder.pc_tiles = encoder.pc_cadence = False
    try:
        encoder.encode(Image.new('RGB', (640, 360), 'black'), now=0)
        encoder.encode(noise(1, (640, 360)), now=.1)
        assert encoder.video_encoder is not None
        with patch.object(_VideoTileChange, 'detect', wraps=_VideoTileChange.detect) as calls:
            encoder.encode(noise(2, (640, 360)), now=.25 if reason == 'before_due' else .8)
            calls.assert_not_called()
    finally:
        encoder.close()


def test_entire_motion_fixture_matches_original_tile_map_and_png_estimate():
    """Cover all ordered frame pairs, including late samples and direction reversals."""
    from tests.office_emulator_benchmark import Capture

    source = Capture('video-full', source_fps=60, fixed_pointer=True, prepared_motion=True)
    encoder = pc()
    encoder.lossy = True
    checked = 0
    try:
        for old, _ in source.prepared:
            encoder._cost_tiles.previous = old
            for new, _ in source.prepared:
                quick = _VideoTileChange.detect(old, new)
                if quick is None:
                    continue
                exact = FrameChange(old, new)
                assert quick.box == exact.box and quick.scroll is exact.scroll is None
                for y in range(0, new.height, TILE):
                    for x in range(0, new.width, TILE):
                        rect = x, y, min(x+TILE, new.width), min(y+TILE, new.height)
                        assert quick.has_changes(rect) == exact.has_changes(rect)
                assert encoder._large_png_cost(new, quick) == encoder._large_png_cost(new, exact)
                checked += 1
        assert checked >= 2 * (len(source.prepared) - 1)
    finally:
        encoder.close()
        source.close()


@pytest.mark.parametrize('fail', [False, True])
def test_cheap_full_extent_recheck_and_encoder_failure_are_byte_equivalent(monkeypatch, fail):
    size = (640, 360)
    cheap = Image.new('RGB', size, (4, 138, 9))

    def encode(_encoder, image):
        if fail and image is cheap:
            raise ValueError('synthetic encoder failure')
        return sha256(image.tobytes()).digest()

    monkeypatch.setattr(H264Encoder, 'encode', encode)
    original, candidate = pc(), pc()
    try:
        for encoder in (original, candidate):
            encoder.encode(Image.new('RGB', size, 'black'), now=0)
            assert encoder.encode(noise(8, size), now=.1)[0][0] == b'H'
        assert _VideoTileChange.detect(candidate.previous, cheap) is not None
        with patch.object(_VideoTileChange, 'detect', return_value=None):
            before = original.encode(cheap, now=.75)
        tiles = candidate._cost_tiles
        with patch.object(tiles, 'encode', wraps=tiles.encode) as estimate:
            after = candidate.encode(cheap, now=.75)
        assert estimate.call_count == 1
        assert isinstance(estimate.call_args.kwargs['change'], _VideoTileChange)
        assert not estimate.call_args.kwargs['trim_tiles']
        assert before == after
        assert candidate.video_failed is fail
        assert candidate.diagnostics() == original.diagnostics()
        if fail:
            assert all(kind == b'F' for kind, _ in after)
            assert Decoder().apply([body for _, body in after]).tobytes() == cheap.tobytes()
        else:
            assert after[0][0] == b'H'
    finally:
        candidate.close()
        original.close()
