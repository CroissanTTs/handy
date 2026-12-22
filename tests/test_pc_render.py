"""Lossless display updates, using generated pixels and no OS display."""
import gc
import io
import random
import weakref

import pytest
from PIL import Image, ImageChops

from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, TileEncoder
from windows.pc_desktop import Decoder, update_box


def apply(decoder, packets):
    for index, packet in enumerate(packets):
        result = decoder.decode(b'F', packet)
        if index < len(packets)-1:
            assert result is None
    return result[1]


@pytest.mark.parametrize('size', [(513, 287), (397, 222), (61, 35), (1093, 611), (1, 1)])
def test_region_matches_full_resample_across_scaling_and_edges(size):
    tile, decoder = TileEncoder(), Decoder()
    image = Image.new('RGB', (513, 287), 'navy')
    last = apply(decoder, tile.encode(image))
    assert update_box(last, None, size) is None
    view = last.resize(size, Image.Resampling.BILINEAR)
    for x, y in ((64, 0), (512, 286), (200, 148), (8, 286), (0, 0), (512, 45)):
        before = last.tobytes()
        image.paste('orange', (x, y, min(x+44, image.width), min(y+15, image.height)))
        current = apply(decoder, tile.encode(image))
        assert before == last.tobytes()
        assert current.tobytes() == image.tobytes()
        expected = current.resize(size, Image.Resampling.BILINEAR)
        region = update_box(current, last, size)
        if min(size) > 1:
            assert region
            view.paste(expected.crop(region), region)
        else:
            assert region is None
            view = expected
        assert not ImageChops.difference(view, expected).getbbox()
        last = current


def test_multi_packet_damage_skip_cursor_and_retention():
    tile, decoder = TileEncoder(), Decoder()
    image = Image.new('RGB', (800, 512), 'white')
    original = apply(decoder, tile.encode(image))
    image.paste(Image.frombytes('RGB', (192, 192), random.Random(17).randbytes(192*192*3)), (64, 64))
    parts = tile.encode(image)
    assert len(parts) > 1
    updated = apply(decoder, parts)
    assert update_box(updated, original, image.size) == (64, 64, 256, 256)
    cursor = apply(decoder, tile.encode(image, (3, 8, True)))
    assert cursor is updated
    image.putpixel((500, 302), (12, 76, 10))
    latest = apply(decoder, tile.encode(image))
    assert not update_box(latest, original, image.size)
    assert update_box(latest, updated, image.size)
    old = weakref.ref(updated)
    del cursor, updated
    gc.collect()
    assert old() is None
    resized = Image.new('RGB', (400, 256), 'purple')
    assert update_box(apply(decoder, tile.encode(resized)), latest, resized.size) is None


def test_partial_delta_never_writes_to_published_jpeg_or_tile():
    image = Image.new('RGB', (512, 256), 'black')
    buf = io.BytesIO()
    image.save(buf, format='JPEG')
    payload = buf.getvalue()
    decoder = Decoder()
    raw = VIDEO_HEADER.pack(1, 3, 1, *image.size, 0, 0, 0, len(payload)) + payload
    old = decoder.decode(b'V', raw)[1]
    tile = TileEncoder()
    tile.encode(image)
    image.paste('white', (0, 0, 30, 16))
    fragment, = tile.encode(image)
    initial = fragment[:1] + bytes(1) + fragment[2:]
    assert decoder.decode(b'F', initial) is None
    assert old.getpixel((3, 10)) == (0, 0, 0)
    assert decoder.snapshot is old
    final = HEADER.pack(1, 2, 2, *image.size, 5, 8, 1, 0, 0)
    current = decoder.decode(b'F', final)[1]
    assert current.tobytes() == image.tobytes()
    assert update_box(current, old, image.size) == (0, 0, 64, 64)


def test_scroll_and_patch_regions_include_copied_destination():
    from windows.office_delta import COPY
    e, d = TileEncoder(), Decoder()
    image = Image.new('RGB', (512, 256), 'black')
    image.paste('green', (4, 7, 36, 39))
    first = apply(d, e.encode(image))
    raw = HEADER.pack(1, 2, 2, *image.size, 0, 0, 0, 1, 0)
    next_image = apply(d, [raw + COPY.pack(4, 7, 29, 37, 32, 32)])
    assert update_box(next_image, first, image.size) == (29, 37, 61, 69)
    assert next_image.getpixel((45, 52)) == (0, 128, 0)
    assert first.getpixel((45, 52)) == (0, 0, 0)


@pytest.mark.parametrize('step', [(0, 1), (0, -9), (8, 0), (-1, 0), (3, -4), (-7, 3)])
def test_large_copy_is_exact_and_keeps_the_published_desktop(monkeypatch, step):
    from windows.office_delta import COPY
    w, h = 261, 157
    dx, dy = step
    sx, sy = 9 + max(0, -dx), 6 + max(0, -dy)
    x, y = sx + dx, sy + dy
    cw, ch = w - abs(dx) - 16, h - abs(dy) - 11
    pixels = random.Random(950).randbytes(w*h*3)
    d = Decoder(source_platform='macos')
    old = d.snapshot = d.canvas = Image.frombytes('RGB', (w, h), pixels)
    wanted = old.copy()
    wanted.paste(old.crop((sx, sy, sx+cw, sy+ch)), (x, y))
    # The renderer can retain this very same object until after decode returns.
    monkeypatch.setattr(old, 'copy', lambda: pytest.fail('cloned the full desktop before a large move'))
    frame = HEADER.pack(1, 2, 2, w, h, 2, 8, 1, 1, 0) + COPY.pack(sx, sy, x, y, cw, ch)
    seq, result, cursor = d.decode(b'F', frame)
    assert (seq, cursor) == (2, (2, 8, True))
    assert result is not old and old.tobytes() == pixels
    assert result.tobytes() == wanted.tobytes()
    assert result._handy_delta[0]() is old
    assert result._handy_delta[1] == (x, y, x+cw, y+ch)
    assert update_box(result, old, old.size) is None  # large moves need a full redraw


def test_copy_follows_prior_fragment_and_preserves_uncovered_rows():
    from windows.office_delta import COPY, PATCH
    w, h = 219, 97
    d = Decoder(source_platform='macos')
    old = d.snapshot = d.canvas = Image.new('RGB', (w, h), 'white')
    d.tiles[7] = Image.new('RGB', (15, 3), 'purple')
    prefix = HEADER.pack(1, 0, 9, w, h, 0, 0, 0, 0, 1) + PATCH.pack(8, 6, 15, 3, 7, 0)
    assert d.decode(b'F', prefix) is None
    draft = d.canvas
    assert draft is not old and d.snapshot is old
    end = (HEADER.pack(1, 2, 9, w, h, 4, 6, 1, 1, 1)
           + COPY.pack(0, 0, 0, 8, w, h-8) + PATCH.pack(170, 7, 15, 3, 7, 0))
    seq, result, _ = d.decode(b'F', end)
    assert seq == 9 and result is draft
    expected = old.copy()
    expected.paste('purple', (8, 6, 23, 8))
    expected.paste('purple', (8, 14, 23, 17))
    expected.paste('purple', (170, 7, 185, 10))
    assert result.tobytes() == expected.tobytes()
    assert old.getpixel((8, 6)) == old.getpixel((8, 14)) == (255, 255, 255)


@pytest.mark.parametrize('sx,dx', [(2, 0), (0, 2)])
def test_invalid_large_copy_is_rejected_before_detaching_the_published_frame(sx, dx):
    from windows.office_delta import COPY
    from windows.pc_client import PeerError
    d = Decoder()
    im = d.canvas = d.snapshot = Image.new('RGB', (201, 101), 'cyan')
    raw = HEADER.pack(1, 2, 2, 201, 101, 0, 0, 0, 1, 0)
    with pytest.raises(PeerError):
        d.decode(b'F', raw + COPY.pack(sx, 0, dx, 0, 200, 101))
    assert d.snapshot is im and d.canvas is im


@pytest.mark.parametrize('w,h', [(1, 1), (13, 23), (112, 64)])
def test_scroll_decode_boundary_and_margins(w, h):
    from windows.pc_desktop import _move_region
    rng = random.Random(299)
    pixels = rng.randbytes(w*h*3)
    # Include zero offset, partial overlap and both sides of the 75% cutoff.
    for cw in {1, w, max(1, 3*w//4), max(1, 3*w//4-1)}:
        for ch in {1, h, max(1, 3*h//4), max(1, 3*h//4-1)}:
            for sx, sy in ((0, 0), (w-cw, h-ch), (0, h-ch), (w-cw, 0)):
                x, y = w - cw - sx, h - ch - sy
                source, target = (sx, sy, sx+cw, sy+ch), (x, y, x+cw, y+ch)
                old = Image.frombytes('RGB', (w, h), pixels)
                wanted = old.copy()
                wanted.paste(old.crop(source), target)
                current = _move_region(old, source, target, published=True)
                assert current.tobytes() == wanted.tobytes()
                assert old.tobytes() == pixels
                assert _move_region(old, source, target, published=False) is old
                assert old.tobytes() == wanted.tobytes()


@pytest.mark.parametrize('dx,dy', [(-5, 4), (0, -32), (0, 4), (7, -13)])
def test_large_scrolled_canvas_is_tk_ready_without_changing_any_outside_pixel(monkeypatch, dx, dy):
    from windows.pc_desktop import _move_region

    width, height = size = 1661, 1080
    source = (17, 48, width - 21, height - 44)
    target = tuple(side + delta for side, delta in zip(source, (dx, dy, dx, dy)))
    pixels = random.Random(67).randbytes(width * height * 3)
    original = Image.frombytes('RGB', size, pixels)
    reference = original.copy()
    reference.paste(original.crop(source), target)
    moved = _move_region(original, source, target, published=True)
    if hasattr(Image.core, 'new_block') and hasattr(moved.im, 'isblock'):
        assert moved.im.isblock()
    monkeypatch.delattr(Image.core, 'new_block', raising=False)
    fallback = _move_region(original, source, target, published=True)
    assert moved.tobytes() == reference.tobytes() == fallback.tobytes()
    assert original.tobytes() == pixels
