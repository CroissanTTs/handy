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
