"""Exercise expensive paths on generated images, without timing thresholds."""
import random
from unittest.mock import patch

import pytest
from PIL import Image, ImageChops

from tests.test_office_delta import Decoder
from windows import office_delta
from windows.office_adaptive import AdaptiveEncoder
from windows.office_delta import HEADER, TileEncoder
from windows.office_video import H264Encoder


def adaptive():
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy('auto', 4096)
    return encoder


def test_small_auto_edits_compare_once_and_reuse_the_lossless_canvas():
    image = Image.new('RGB', (1280, 720), 'white')
    e, d = adaptive(), Decoder()
    e.encode(image, now=0)
    d.apply([raw for _, raw in e.encode(image, now=.45)])
    image.paste('navy', (35, 55, 400, 65))
    with patch.object(ImageChops, 'difference', wraps=ImageChops.difference) as compare:
        result = e.encode(image, now=.50)
        assert compare.call_count == 1
    assert d.apply([raw for _, raw in result]).tobytes() == image.tobytes()
    assert e.previous is e.tiles.previous is e._cost_tiles.previous
    image.putpixel((1, 1), (1, 2, 3))
    assert e.previous.getpixel((1, 1)) != (1, 2, 3)
    e.close()


def test_frozen_capture_does_no_pixel_work_on_pointer_only_update():
    image = Image.new('RGB', (1920, 1080), 'navy')
    image._handy_frozen = True
    encoder = adaptive()
    encoder.encode(image, now=0)
    encoder.encode(image, now=.45)
    with patch.object(ImageChops, 'difference', side_effect=AssertionError('unneeded diff')), \
            patch.object(Image.Image, 'copy', side_effect=AssertionError('unneeded full copy')):
        assert not encoder.encode(image, now=.50)
        [(kind, data)] = encoder.encode(image, (7, 14, True), now=.52)
    assert kind == b'F' and len(data) == HEADER.size
    assert HEADER.unpack(data)[5:] == (7, 14, 1, 0, 0)
    encoder.close()


@pytest.mark.parametrize('strategy', ['office', 'auto', 'video'])
@pytest.mark.parametrize('move_first', [False, True])
def test_identical_frozen_replacement_is_compared_once(strategy, move_first):
    # A DXGI present can return a new surface with the same pixels. Later
    # timeouts and pointer events keep returning this second object.
    first = Image.new('RGB', (715, 389), 'navy')
    replacement = first.copy()
    first._handy_frozen = replacement._handy_frozen = True
    e, d = adaptive(), Decoder()
    e.mobile_tiles = e.mobile_60 = True
    e.configure_strategy('office', 4096)
    try:
        assert e.encode(first, now=0)[0][0] == b'V'
        full = e.encode(first, now=.45)
        assert full and not e.lossy
        assert d.apply([raw for _, raw in full]).tobytes() == first.tobytes()
        e.configure_strategy(strategy, 4096)
        seq = e.sequence
        cursor = (11, 17, True)
        with patch.object(office_delta, '_changed_bands', wraps=office_delta._changed_bands) as scans:
            initial = e.encode(replacement, cursor if move_first else (0, 0, False), now=.51)
            assert bool(initial) == move_first and scans.call_count == 1
            assert not e.encode(replacement, cursor if move_first else (0, 0, False), now=.52)
            [(kind, body)] = e.encode(replacement, (13, 17, True), now=.53)
            assert kind == b'F' and len(body) == HEADER.size
            assert HEADER.unpack(body)[5:] == (13, 17, 1, 0, 0)
            assert e.sequence == seq + int(move_first) + 1 and e.last_change == 0
            assert scans.call_count == 1
        assert e.previous is e.tiles.previous is e._cost_tiles.previous
        # Equality on the last frame cannot hide a single unsampled pixel,
        # even if the next source is a mutable image reused by its caller.
        mutable = replacement.copy()
        assert not e.encode(mutable, (13, 17, True), now=.54)
        assert e.previous is not mutable
        mutable.putpixel((714, 388), (0, 0, 127))
        packets = e.encode(mutable, (13, 17, True), now=.55)
        assert packets and all(kind == b'F' for kind, _ in packets)
        assert d.apply([raw for _, raw in packets]).tobytes() == mutable.tobytes()
        if strategy != 'office':
            assert e.last_change == .55
    finally:
        e.close()


def test_identical_frozen_replacement_preserves_mobile_repair_and_packets():
    base = Image.new('RGB', (641, 385), 'white')
    base.paste(Image.frombytes('RGB', (240, 160), random.Random(13).randbytes(240*160*3)), (147, 103))
    base._handy_frozen = True

    def play(frozen):
        e = adaptive()
        e.mobile_tiles = e.mobile_60 = e.dict_tiles = True
        replacement = base.copy()
        replacement._handy_frozen = frozen
        try:
            packets = [e.encode(base, now=0)]
            assert packets[0][0][0] == b'V' and e._repair is not None
            for i in range(1, 128):
                packets.append(e.encode(replacement, (i, 3, True), now=i / 60))
                if not e.lossy:
                    assert e._repair is None and e.tiles.previous is e.previous
                    break
            assert not e.lossy
            assert not e.encode(replacement, e.cursor, now=3)
            return packets
        finally:
            e.close()

    normal = play(False)
    with patch.object(office_delta, '_changed_bands', wraps=office_delta._changed_bands) as scans:
        assert play(True) == normal
        assert scans.call_count == 1


def test_identical_frozen_replacement_keeps_avc_until_the_normal_repair():
    e = adaptive()
    e.mobile_tiles = e.mobile_60 = e.dict_tiles = e.regions = True
    images = [Image.frombytes('RGB', (384, 360), random.Random(seed).randbytes(384*360*3))
              for seed in (1, 2)]
    for im in images:
        im._handy_frozen = True
    same = images[1].copy()
    same._handy_frozen = True
    try:
        assert e.encode(images[0], now=0)[0][0] == b'V'
        assert e.encode(images[1], now=.045)[0][0] == b'H'
        codec, seq, canvas = e.video_encoder, e.sequence, e.tiles.previous
        assert codec is not None
        with patch.object(office_delta, '_changed_bands', wraps=office_delta._changed_bands) as scans:
            for now in (.09, .13, .15):
                assert not e.encode(same, now=now)
                assert e.video_encoder is codec and e.sequence == seq
                assert e.tiles.previous is canvas and e.last_change == .045
            assert scans.call_count == 1
            assert e.encode(same, now=.76)[0][0] == b'V'
            assert e.video_encoder is None and e._repair is not None
            assert e.encode(same, now=.80)[0][0] == b'F'
            assert scans.call_count == 1
    finally:
        e.close()


@pytest.mark.parametrize('dy', [-75, -64, -63, -1, 1, 8, 63, 65])
def test_vertical_scroll_only_repairs_uncovered_strips_without_full_copy(dy):
    e, d = TileEncoder(), Decoder()
    size = 575, 347
    base = Image.new('RGB', size, 'black')
    source = Image.frombytes('RGB', (465, 260), random.Random(41).randbytes(465*260*3))
    base.paste(source, (17, 35))
    d.apply(e.encode(base))
    moved = base.copy()
    moved.paste(ImageChops.offset(source, 0, dy), (17, 35))
    moved._handy_frozen = True
    with patch.object(Image.Image, 'copy', side_effect=AssertionError('full desktop copy')):
        packets = e.encode(moved)
    assert HEADER.unpack_from(packets[0])[-2] == 1
    assert d.apply(packets).tobytes() == moved.tobytes()


@pytest.mark.parametrize('dy', [-63, -7, 8, 65])
def test_scroll_sample_never_hides_an_unsampled_pixel(dy):
    e, d = TileEncoder(), Decoder()
    size = 713, 421
    old = Image.frombytes('RGB', size, random.Random(5).randbytes(size[0]*size[1]*3))
    d.apply(e.encode(old))
    image = ImageChops.offset(old, 0, dy)
    image.putpixel((1, 94), (4, 5, 6))
    assert d.apply(e.encode(image)).tobytes() == image.tobytes()
    # Also exercise a clean scroll, followed by a small update at the edge.
    moved = ImageChops.offset(image, 0, -dy)
    chunks = e.encode(moved)
    assert HEADER.unpack_from(chunks[0])[-2] == 1
    assert d.apply(chunks).tobytes() == moved.tobytes()
    moved.putpixel((712, 420), (77, 13, 26))
    assert d.apply(e.encode(moved)).tobytes() == moved.tobytes()


def test_scroll_verification_bounds_scratch_size_and_checks_every_strip(monkeypatch):
    # Off-centre scrolling pane, not an entire desktop. At 1024 pixels
    # across, 64 rows are a full strip and the last strip is incomplete.
    width, height, dy = 1024, 349, 9
    size = (width, height)
    pane = Image.frombytes('RGB', size, random.Random(8).randbytes(width * height * 3))
    old = Image.new('RGB', (width + 31, height + 25), 'black')
    old.paste(pane, (11, 13))
    new = old.copy()
    new.paste(ImageChops.offset(pane, 0, -dy), (11, 13))
    box = (11, 13, 11 + width, 13 + height)
    crop = Image.Image.crop
    scratch = []

    def bounded_crop(image, bounds):
        left, top, right, bottom = bounds
        scratch.append((right - left) * (bottom - top))
        return crop(image, bounds)

    monkeypatch.setattr(Image.Image, 'crop', bounded_crop)
    assert TileEncoder._scroll(old, new, box) == (11, 13 + dy, 11, 13, width, height - dy)
    assert max(scratch) <= 65536
    for index, row in enumerate((0, 63, 64, 127, 128, 191, 192, 255, 256, 319, 320, height - dy - 1)):
        point = (11, 13 + row)  # Left edge is outside the sampled columns.
        original = new.getpixel(point)
        changed = list(original)
        changed[index % 3] ^= 1
        new.putpixel(point, tuple(changed))
        assert TileEncoder._scroll(old, new, box) is None
        new.putpixel(point, original)


def test_correctness_across_fast_motion_single_pixel_and_quiet_repair(monkeypatch):
    # Codec selection is tested independently from x264 speed.
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = adaptive()
    image = Image.new('RGB', (720, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    noise = random.Random(9)
    image = Image.frombytes('RGB', image.size, noise.randbytes(720*480*3))
    assert e.encode(image, now=.5)[0][0] == b'H'
    new = ImageChops.invert(image)
    with patch.object(TileEncoder, 'encode', side_effect=AssertionError('unneeded tile pass')):
        assert e.encode(new, now=.52)[0][0] == b'H'
    new.putpixel((0, 0), (42, 17, 22))
    assert e.encode(new, now=.54)[0][0] == b'H'
    assert e.encode(new, now=.61) == []
    repair = e.encode(new, now=2.7)
    assert repair[0][0] == b'F' and repair[0][1][1] & 1
    assert Decoder().apply([raw for _, raw in repair]).tobytes() == new.tobytes()
    e.close()
