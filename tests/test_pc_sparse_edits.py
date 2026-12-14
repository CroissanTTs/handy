"""Pixel-exact edits on an already complete PC desktop. Synthetic images only."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image, ImageChops

from tests.test_pc_scroll_strips import decode, exact_desktop
from tests.test_pc_tile_repair import apply, sender
from tests.test_pc_frame_comparison import texture
from windows import office_delta
from windows.office_delta import COPY, HEADER, PATCH, FrameChange, TileEncoder
from windows.pc_desktop import Decoder


def rectangles(body):
    version, flags, _, w, h, _, _, _, copies, count = HEADER.unpack_from(body)
    assert version == 1 and flags == 2 and copies == 0
    offset = HEADER.size
    boxes = []
    for _ in range(count):
        x, y, width, height, cid, length = PATCH.unpack_from(body, offset)
        assert 0 < width <= 64 and 0 < height <= 64 and 1 <= cid <= 256
        assert x + width <= w and y + height <= h
        boxes.append((x, y, width, height, length))
        offset += PATCH.size + length
    assert offset == len(body)
    return boxes


@pytest.mark.parametrize('mode,rate,enabled,failed', [
    ('office', 256, False, False), ('auto', 256, True, False), ('video', 512, True, False),
    ('auto', 4096, False, False), ('auto', 256, False, True),
])
def test_scroll_then_edit_every_exposed_tile_and_undo(mode, rate, enabled, failed):
    with exact_desktop(mode, rate, video=enabled, failed=failed) as (encoder, viewer, page, pane, t):
        page.paste(ImageChops.offset(pane, 0, 1), (38, 14))
        (kind, body), = encoder.encode(page, now=t)
        assert kind == b'F' and HEADER.unpack_from(body)[-2] == 1
        assert COPY.unpack_from(body, HEADER.size) == (38, 14, 38, 15, 512, 319)
        seq, shown, _ = viewer.decode(kind, body)
        assert shown.tobytes() == page.tobytes()
        cost = len(body)
        edited = page.copy()
        xs = [42, 67, 132, 193, 257, 321, 385, 449, 516]
        for x in xs:
            edited.putpixel((x, 20), (4, 20, 235))
        for i, image in enumerate((edited, page, edited, page), 1):
            point = (140 + i, 20, True)
            (kind, raw), = encoder.encode(image, point, now=t + i * .08)
            assert kind == b'F' and not encoder.lossy
            parts = rectangles(raw)
            assert [p[:4] for p in parts] == [(x, 20, 1, 1) for x in xs]
            if i == 1:
                assert sum(bool(part[4]) for part in parts) == 1
            if i > 2:
                assert all(part[4] == 0 for part in parts)
            n, shown, cursor = viewer.decode(kind, raw)
            assert n == seq + i and cursor == point and shown.tobytes() == image.tobytes()
            if i <= 2:
                cost += len(raw)
        assert cost < 3800


def test_whole_tile_reference_on_undo_and_narrow_reference_on_repeat():
    old = texture((192, 192), 61)
    edited = old.copy()
    edited.paste('navy', (84, 50, 86, 77))
    encoder, viewer = TileEncoder(), Decoder()
    decode(viewer, encoder.encode(old))
    sides = [(84, 50, 2, 14), (84, 64, 2, 13)]
    for step, image in enumerate((edited, old, edited)):
        bodies = encoder.encode(image, trim_tiles=True)
        parts = rectangles(bodies[0])
        expected = [(64, 0, 64, 64), (64, 64, 64, 64)] if step == 1 else sides
        assert [p[:4] for p in parts] == expected
        assert all(bool(p[4]) == (step == 0) for p in parts)
        assert decode(viewer, bodies)[1].tobytes() == image.tobytes()


@pytest.mark.parametrize('xy', [(0, 0), (63, 63), (64, 64), (64, 63), (582, 312)])
def test_arbitrary_grid_edges_and_cache_collisions_still_check_pixels(monkeypatch, xy):
    fake = SimpleNamespace(sha256=lambda _: SimpleNamespace(digest=lambda: b'x' * 32))
    monkeypatch.setattr(office_delta, 'hashlib', fake)
    page = texture((583, 313), 20)
    encoder, viewer = TileEncoder(), Decoder()
    decode(viewer, encoder.encode(page))
    for i in range(3):
        pixel = list(page.getpixel(xy))
        pixel[i] ^= 1
        page.putpixel(xy, tuple(pixel))
        bodies = encoder.encode(page, trim_tiles=True)
        (part,) = rectangles(bodies[0])
        assert part[:4] == (*xy, 1, 1) and part[4] > 0
        assert decode(viewer, bodies)[1].tobytes() == page.tobytes()


def test_narrow_tiles_survive_eviction_sequence_wrap_and_reset():
    image = texture((385, 195), 91)
    encoder, viewer = TileEncoder(), Decoder()
    encoder.sequence = 0xfffffffe
    decode(viewer, encoder.encode(image))
    for i in range(50):
        for j in range(6):
            image.putpixel((j * 64 + 9, 66), (13, i, j))
        batch = encoder.encode(image, trim_tiles=True)
        assert len(batch) == 1 and len(rectangles(batch[0])) == 6
        seq, painted, _ = decode(viewer, batch)
        assert seq == i and painted.tobytes() == image.tobytes()
    assert len(encoder.cache) == len(viewer.tiles) == 256
    other = image.crop((1, 3, 130, 60))
    reset = encoder.encode(other, trim_tiles=True)
    assert reset[0][1] & 1
    assert decode(viewer, reset)[1].tobytes() == other.tobytes()
    assert len(encoder.cache) == len(viewer.tiles) == 3


def test_fragmented_edits_reuse_slots_without_publishing_a_partial_picture():
    page = Image.new('RGB', (1153, 957), 'white')
    encoder, viewer = TileEncoder(), Decoder()
    encoder.sequence = 0xfffffffe
    _, initial, _ = decode(viewer, encoder.encode(page))
    before = initial.tobytes()
    for i in range(270):
        page.paste(texture((19, 10), i), (i % 18 * 64 + 20, i // 18 * 64 + 7))
    bodies = encoder.encode(page, trim_tiles=True)
    assert len(bodies) >= 3
    assert sum(HEADER.unpack_from(body)[-1] for body in bodies) == 270
    for body in bodies[:-1]:
        assert HEADER.unpack_from(body)[1:3] == (0, 0)
        assert viewer.decode(b'F', body) is None
        assert initial.tobytes() == before
    seq, shown, _ = viewer.decode(b'F', bodies[-1])
    assert seq == 0 and shown.tobytes() == page.tobytes()
    assert len(viewer.tiles) == len(encoder.cache) == 256
    assert not encoder.encode(page, trim_tiles=True)


@pytest.mark.parametrize('mode,failed', [('auto', False), ('video', False), ('auto', True)])
def test_many_small_edits_do_not_trigger_lossy_video_or_recovery(mode, failed):
    with exact_desktop(mode, video=not failed, failed=failed) as (encoder, viewer, page, pane, t):
        points = [(x, y) for y in range(34, 303, 64) for x in range(48, 550, 64)]
        for i in range(4):
            for x, y in points:
                page.putpixel((x, y), (i, x % 251, y % 241))
            batch = encoder.encode(page, now=t + i * .1)
            (kind, raw), = batch
            assert kind == b'F' and len(raw) < 3500 and not encoder.lossy
            assert [p[:4] for p in rectangles(raw)] == [(x, y, 1, 1) for x, y in points]
            assert apply(viewer, batch)[1].tobytes() == page.tobytes()
        # With decoding disabled, recovery stays on the full lossless path.
        image = texture(page.size, 78)
        update = encoder.encode(image, now=t + 3)
        if failed:
            assert update[0][0] == b'F' and not encoder.lossy
            assert apply(viewer, update)[1].tobytes() == image.tobytes()
        else:
            assert update[0][0] == b'H' and encoder.lossy
            assert apply(viewer, update)[1].size == image.size


def test_cost_probe_checks_both_reference_sizes_without_touching_live_slots():
    with exact_desktop() as (encoder, viewer, page, pane, t):
        edited = page.copy()
        for y in range(92, 242, 64):
            for x in range(80, 480, 64):
                edited.paste((5, x % 255, y), (x, y, x + 4, y + 4))
        for i, image in enumerate((edited, page, edited)):
            source = encoder._cost_tiles
            change = FrameChange(encoder.previous, image)
            original = list(source.cache.items()), source.stats.copy(), source.sequence
            estimate = encoder._large_png_cost(image, change)
            if i:
                assert estimate == 0
            else:
                assert 0 < estimate < 3000
            assert (list(source.cache.items()), source.stats, source.sequence) == original
            batch = encoder.encode(image, now=t + i * .2)
            (kind, body), = batch
            parts = rectangles(body)
            assert kind == b'F' and len(parts) == 21
            assert all(p[2:4] == ((64, 64) if i == 1 else (4, 4)) for p in parts)
            assert all(bool(p[4]) == (i == 0) for p in parts)
            assert apply(viewer, batch)[1].tobytes() == image.tobytes()


@pytest.mark.parametrize('mode', ['auto', 'office', 'video'])
def test_non_pc_desktop_preserves_original_full_tile_packets(mode):
    with exact_desktop(mode, 4096, pc=False) as (encoder, viewer, page, pane, t):
        reference = encoder._copy_tiles(encoder.tiles)
        for i in range(3):
            page.putpixel((248, 207), (0, 21, 50 + i))
            batch = encoder.encode(page, now=t + i * .3)
            assert batch == [(b'F', body) for body in reference.encode(page)]
            (part,) = rectangles(batch[0][1])
            assert part[:4] == (192, 192, 64, 64) and part[4] > 12000
            assert apply(viewer, batch)[1].tobytes() == page.tobytes()


def test_first_edit_over_a_lossy_preview_paints_unchanged_neighbors():
    page = texture((640, 384), 22)
    encoder, viewer = sender(256), Decoder()
    try:
        preview = encoder.encode(page, now=0)
        assert preview[0][0] == b'V' and encoder.lossy
        _, before, _ = apply(viewer, preview)
        page.putpixel((146, 156), (5, 3, 2))
        with patch.object(TileEncoder, '_changed_patch', side_effect=AssertionError('lossy base')):
            batch = encoder.encode(page, now=.06)
        assert batch[0][0] == b'F' and encoder.lossy
        _, shown, _ = apply(viewer, batch)
        box = 128, 128, 192, 192
        assert shown.crop(box).tobytes() == page.crop(box).tobytes()
        assert before.crop(box).tobytes() != shown.crop(box).tobytes()
    finally:
        encoder.close()
