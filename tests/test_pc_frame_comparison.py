"""Compare independent synthetic captures against the full Pillow difference."""
from unittest.mock import patch
import random

import pytest
from PIL import Image, ImageChops

from tests.test_office_delta import Decoder
from tests.test_pc_tile_repair import document
from windows import office_delta as delta
from windows.office_delta import FrameChange, TileEncoder


def test_packed_tiles_and_references_read_exact_rgb_without_cropping(monkeypatch):
    source = Image.frombytes('RGB', (127, 133), random.Random(705).randbytes(127*133*3))
    boxes = [(3,4,67,68), (0,0,1,1), (126,69,127,133), (69,117,127,133), (0,118,64,119)]
    tiles = TileEncoder()
    cached = [source.crop(box).tobytes() for box in boxes]
    with patch.object(Image.Image, 'crop', side_effect=AssertionError('extra tile copy')):
        for box, data in zip(boxes, cached):
            assert tiles._lookup(source, box)[1] == data
            tiles._patch(source, box, compact=True)
            assert len(tiles._patch(source, box, references_only=True)) == delta.PATCH.size
    # A short third-party raw response cannot stand in for a complete crop.
    class Short:
        def setimage(self, *args): pass
        def encode(self, n): return n-1, 1, bytes(n-1)
    create = Image.core.raw_encoder
    calls=[]
    def partial(*args):
        calls.append(1)
        return Short() if len(calls)==1 else create(*args)
    monkeypatch.setattr(Image.core, 'raw_encoder', partial)
    tile, payload, _, _ = tiles._lookup(source, boxes[0])
    assert tile is not None and payload == cached[0]


def texture(size, seed):
    return Image.frombytes('RGB', size, random.Random(seed).randbytes(size[0] * size[1] * 3))


def flip(image, x, y, channel=0):
    pixel = list(image.getpixel((x, y)))
    pixel[channel] ^= 1
    image.putpixel((x, y), tuple(pixel))


def compare(old, new, boxes, change=None):
    expected = ImageChops.difference(old, new)
    if change is None:
        change = FrameChange(old, new)
    assert change.box == expected.getbbox()
    for box in boxes:
        area = expected.crop(box)
        bounds = area.getbbox()
        assert change.has_changes(box) == bool(bounds)
        if bounds is not None:
            bounds = tuple(value + box[i % 2] for i, value in enumerate(bounds))
        assert change.changed_box(box) == bounds
        assert change.crop_delta(box).tobytes() == area.tobytes()
    assert change.delta.size == old.size and change.delta.tobytes() == expected.tobytes()
    return change


@pytest.mark.parametrize('size', [(1920, 1080), (1081, 1921), (777, 461)])
def test_independent_identical_captures_need_no_difference_image(size):
    old = texture(size, 51)
    new = old.copy()
    with patch.object(ImageChops, 'difference', side_effect=AssertionError('full comparison')), \
            patch.object(Image.Image, 'tobytes', side_effect=AssertionError('full allocation')):
        assert FrameChange(old, new).box is None
    with patch.object(delta, '_changed_bands', side_effect=AssertionError('already immutable')):
        assert FrameChange(old, old).delta is None


@pytest.mark.parametrize('channel', [0, 1, 2])
def test_each_rgb_channel_survives_block_boundaries_and_the_short_last_block(channel):
    w, h = 1027, 777
    old = texture((w, h), 910)
    rows = 128 * 1024 // (4 * w)
    for x, y in [(0, 0), (w - 1, rows - 1), (0, rows), (451, 323), (w - 1, h - 1)]:
        new = old.copy()
        flip(new, x, y, channel)
        tile = x // 64 * 64, y // 64 * 64
        box = *tile, tile[0] + 64, tile[1] + 64
        with patch.object(ImageChops, 'difference', wraps=ImageChops.difference) as diff:
            change = FrameChange(old, new)
            assert diff.call_count == 1
            assert diff.call_args.args[0].height <= rows
        assert change.box == (x, y, x + 1, y + 1)
        expected = ImageChops.difference(old.crop(box), new.crop(box))
        assert change.crop_delta(box).tobytes() == expected.tobytes()


def test_tile_across_multiple_bands_and_a_distant_edit_have_exact_coordinates():
    w, h = 2049, 1031
    old = texture((w, h), 21)
    new = old.copy()
    # 15 rows per block. Include two separated regions in one 64-pixel
    # tile, a change crossing a block boundary, and the far bottom corner.
    flip(new, 161, 4)
    flip(new, 146, 35, 1)
    new.paste('navy', (23, 358, 322, 363))
    flip(new, w - 1, h - 1, 2)
    change = compare(old, new, [(128, 0, 192, 64), (9, 44, 77, 115), (12, 355, 381, 367),
                                (w - 10, h - 10, w + 5, h + 4), (0, 300, w, h)])
    assert len(change._bands) == 4
    assert sum(image.height for _, image in change._bands) <= h // 8
    with patch.object(TileEncoder, '_scroll', side_effect=AssertionError('too few changed rows')):
        assert change.scroll is None
    with patch.object(Image.Image, 'crop', side_effect=AssertionError('empty tile')):
        assert not change.has_changes((64, 512, 128, 576))
        assert change.changed_box((64, 512, 128, 576)) is None


def test_broad_motion_skips_optional_raw_blocks():
    old = Image.new('RGB', (1283, 721), 'black')
    new = old.copy()
    new.paste('grey', (90, 120, 530, 501))
    with patch.object(Image.core, 'raw_encoder', side_effect=AssertionError('unneeded packing')):
        assert FrameChange(old, new).box == (90, 120, 530, 501)


def test_motion_between_all_samples_is_still_compared():
    old = Image.new('RGB', (1283, 721), 'black')
    new = old.copy()
    new.paste('red', (1, 10, 2, 711))
    change = compare(old, new, [(0, 10, 64, 74), (64, 78, 128, 142)])
    assert change.box == (1, 10, 2, 711)
    assert change._bands[0][1].size == old.size


@pytest.mark.parametrize('distance', [9, 10])
def test_a_narrow_scrolling_pane_keeps_the_64_row_copy_boundary(distance):
    old = Image.new('RGB', (1283, 1025), 'white')
    pane = texture((87, 73), 49)
    old.paste(pane, (51, 665))
    new = old.copy()
    new.paste(ImageChops.offset(pane, 0, -distance), (51, 665))
    change = compare(old, new, [(50, 654, 139, 750)])
    assert len(change._bands) == 1 and change._bands[0][1].height <= old.height // 8
    expected = (51, 674, 51, 665, 87, 64) if distance == 9 else None
    assert change.scroll == expected
    sender, viewer = TileEncoder(), Decoder()
    viewer.apply(sender.encode(old))
    assert viewer.apply(sender.encode(new)).tobytes() == new.tobytes()
    assert viewer.copies == int(distance == 9)


def test_rgbx_padding_is_not_a_visible_update(monkeypatch):
    old = texture((1027, 777), 45)
    new = old.copy()
    create = Image.core.raw_encoder

    class DifferentPadding:
        def __init__(self, *args):
            self.inner = create(*args)

        def setimage(self, core, bounds):
            self.modify = core is new.im
            self.inner.setimage(core, bounds)

        def encode(self, count):
            n, status, block = self.inner.encode(count)
            if self.modify:
                self.modify = False
                block = block[:3] + bytes([block[3] ^ 1]) + block[4:]
            return n, status, block

    with monkeypatch.context() as scoped:
        scoped.setattr(Image.core, 'raw_encoder', DifferentPadding)
        with patch.object(ImageChops, 'difference', wraps=ImageChops.difference) as diff:
            change = FrameChange(old, new)
            assert diff.call_count == 1 and diff.call_args.args[0].height < old.height
    assert change.box is None and not change.has_changes((0, 0, 1027, 777))
    assert change.delta.getbbox() is None


@pytest.mark.parametrize('fault', ['missing', 'early_end', 'late_error', 'short', 'count',
                                   'no_end', 'no_progress', 'wrong_type'])
def test_raw_encoder_failure_cannot_hide_a_later_edit(monkeypatch, fault):
    size = (1027, 777)
    old = texture(size, 29)
    new = old.copy()
    flip(new, 140, 5)
    flip(new, 998, 774, 2)
    create = Image.core.raw_encoder

    class Broken:
        def __init__(self, *args):
            if fault == 'missing':
                raise AttributeError()
            self.inner = create(*args)
            self.setimage = self.inner.setimage
            self.calls = 0

        def encode(self, count):
            assert count <= 128 * 1024
            self.calls += 1
            n, status, block = self.inner.encode(count)
            if fault == 'no_end' and status:
                return n, 0, block
            if self.calls == 2:
                if fault == 'late_error':
                    raise OSError()
                if fault == 'early_end':
                    return n, 1, block
                if fault == 'short':
                    return n, 0, block[:-1]
                if fault == 'count':
                    return n - 1, 0, block
                if fault == 'no_progress':
                    return 0, 0, b''
                if fault == 'wrong_type':
                    return n, 0, None
            return n, status, block

    with monkeypatch.context() as scoped:
        scoped.setattr(Image.core, 'raw_encoder', Broken)
        change = FrameChange(old, new)
    assert change.box == (140, 5, 999, 775)
    assert len(change._bands) == 1 and change._bands[0][1].size == size
    assert change.delta.tobytes() == ImageChops.difference(old, new).tobytes()


@pytest.mark.parametrize('kind', ['small', 'large', 'scattered', 'grayscale'])
def test_normal_comparison_for_small_frames_widespread_updates_and_other_modes(kind):
    size = (320, 180) if kind == 'small' else (2048, 1024)
    old = Image.new('L' if kind == 'grayscale' else 'RGB', size, 'black')
    new = old.copy()
    if kind == 'scattered':
        for j in range(5):
            flip(new, 122, 40 + 130 * j)
    else:
        new.paste('white', (0, 0, size[0], size[1] // 3))
    change = compare(old, new, [(13, 11, 123, 122)])
    assert len(change._bands) == 1 and change._bands[0][1].size == size


def test_incremental_packets_match_full_comparison_with_mutable_frames_and_scroll(monkeypatch):
    page = document((1283, 727))
    pane = texture((471, 318), 83)
    page.paste(pane, (95, 318))
    encoder, reference, viewer = TileEncoder(), TileEncoder(), Decoder()
    for step in range(10):
        if step == 2:
            flip(page, 1282, 726, 2)
        if step == 3:
            flip(page, 13, 1, 1)
            flip(page, 94, 717, 2)
        if step == 4:
            page.paste('navy', (7, 239, 1241, 250))
        if step in (5, 6):
            page.paste(ImageChops.offset(pane, 0, step * 3), (95, 318))
        if step == 7:
            page = page.resize((719, 1281))
        if step == 8:
            flip(page, 70, 419)
        point = (20 + step, 17, True)
        actual = encoder.encode(page, point)
        with monkeypatch.context() as scoped:
            scoped.setattr(delta, '_changed_bands', lambda a, b: [(0, a.height)])
            assert actual == reference.encode(page, point)
        assert viewer.apply(actual).tobytes() == page.tobytes()
        assert not encoder.encode(page.copy(), point)
    assert viewer.copies >= 2 and encoder.stats == reference.stats


def scrolling_pane(step):
    old = Image.new('RGB', (1027, 729), '#17181b')
    paper = texture((786, 619 + abs(step)), 452)
    old.paste(paper.crop((0, 0, 786, 619)), (79, 41))
    new = old.copy()
    new.paste(paper.crop((0, abs(step), 786, paper.height)), (79, 41))
    if step < 0:
        old, new = new, old
    hint = (79, 41 + max(0, step), 79, 41 + max(0, -step), 786, 619 - abs(step))
    return old, new, hint


@pytest.mark.parametrize('step', [1, -1, 17, -17, 63, -63])
@pytest.mark.parametrize('pc', [False, True])
def test_repeated_scroll_compares_only_exposed_strip_after_copy_proof(step, pc):
    old, new, hint = scrolling_pane(step)
    old._handy_frozen = new._handy_frozen = True
    ordinary = FrameChange(old.copy(), new.copy(), hint=None if pc else hint)
    assert ordinary.scroll == hint
    with patch.object(ImageChops, 'difference', wraps=ImageChops.difference) as compare_pixels:
        options = dict(pc_hint=hint) if pc else dict(hint=hint)
        change = FrameChange(old, new, **options)
        assert change.box == ordinary.box == (79, 41, 865, 660)
        assert change.scroll == hint
        strip = (64, 660-step, 896, 660) if step > 0 else (64, 41, 896, 41-step)
        assert change.changed_box(strip) == ordinary.changed_box(strip)
        assert change.has_changes(strip) and not change.has_changes((0, 0, 65, 31))
        assert [c.args[0].size for c in compare_pixels.call_args_list] == [(786, abs(step))]
    # Edits requested later include the translated pixels, with normal desktop coordinates.
    compare(old, new, [(70, 26, 111, 79), (139, 101, 612, 257), (821, 583, 905, 702),
                       (7, 3, 1026, 727), (0, 0, 66, 729)], change)


@pytest.mark.parametrize('location', [(0, 0), (1026, 728), (78, 411), (865, 324), (410, 40),
                                      (622, 660), (421, 309), (79, 41), (864, 642)])
def test_repeated_scroll_validates_all_four_margins_and_the_moved_pixels(location):
    old, new, hint = scrolling_pane(17)
    flip(new, *location, channel=1)
    old._handy_frozen = new._handy_frozen = True
    change = FrameChange(old, new, hint=hint)
    assert change._deferred is None
    # A full search may still find the same move plus a separate patch for
    # an edit above or below it. The move alone would lose that edit.
    reference = FrameChange(old.copy(), new.copy(), hint=hint)
    assert change.scroll == reference.scroll
    if change.scroll == hint:
        sender, viewer = TileEncoder(), Decoder()
        viewer.apply(sender.encode(old))
        assert viewer.apply(sender.encode(new, change=change, trim_tiles=True)).tobytes() == new.tobytes()
    x, y = location
    compare(old, new, [(x, y, x+1, y+1), (0, 0, *old.size)], change)


@pytest.mark.parametrize('case', ['mutable_before', 'mutable_after', 'narrower', 'same_corner',
                                  'stale_step', 'large_step', 'unavailable'])
def test_repeated_scroll_requires_exact_bounds_and_frozen_captures(case, monkeypatch):
    old, new, hint = scrolling_pane(64 if case == 'large_step' else 17)
    if case == 'narrower':
        for image in (old, new):
            image.paste('white', (79, 41, 81, 660))
    if case == 'same_corner':
        old.putpixel((79, 41), new.getpixel((79, 41)))
    if case == 'stale_step':
        hint = (79, 57, 79, 41, 786, 603)
    if case == 'unavailable':
        monkeypatch.setattr(delta, '_same_rgb', lambda *args: False)
    old._handy_frozen = case != 'mutable_before'
    new._handy_frozen = case != 'mutable_after'
    change = FrameChange(old, new, hint=hint)
    assert bool(change._deferred) == (case == 'same_corner')
    assert change.scroll == FrameChange(old.copy(), new.copy(), hint=hint).scroll
    assert change.delta.tobytes() == ImageChops.difference(old, new).tobytes()


@pytest.mark.parametrize('trim', [True, False])
def test_repeated_scroll_with_an_exposed_edit_matches_original_packets(trim):
    old, new, hint = scrolling_pane(-37)
    flip(new, 431, 77, channel=2)
    before, after = old.copy(), new.copy()
    old._handy_frozen = new._handy_frozen = True
    change = FrameChange(old, new, hint=hint)
    reference = FrameChange(before, after, hint=hint)
    encoder, other, viewer = TileEncoder(), TileEncoder(), Decoder()
    initial = encoder.encode(old)
    assert other.encode(before) == initial
    viewer.apply(initial)
    packets = encoder.encode(new, change=change, trim_tiles=trim)
    assert packets == other.encode(after, change=reference, trim_tiles=trim)
    assert encoder.last_scroll == hint and change._deferred is not None
    assert viewer.apply(packets).tobytes() == new.tobytes()


def test_repeated_scroll_on_pc_keeps_the_original_vote_even_if_a_copy_is_valid():
    # Only the outermost two columns move. None of the 128 sampled
    # columns changes, so the ordinary PC sender will not choose this copy.
    old, new, hint = scrolling_pane(17)
    for frame in (old, new):
        frame.paste('white', (80, 41, 864, 660))
        frame._handy_frozen = True
    assert FrameChange(old, new, hint=hint).scroll == hint
    normal = FrameChange(old, new)
    change = FrameChange(old, new, pc_hint=hint)
    assert not change._deferred and change.scroll == normal.scroll
    assert TileEncoder._scroll_candidate(old, new, normal.box) is None
    assert change.delta.tobytes() == normal.delta.tobytes()


def test_repeated_scroll_on_pc_rejects_bad_pixels_between_samples():
    old, new, hint = scrolling_pane(-13)
    flip(new, 79, 320, channel=2)
    old._handy_frozen = new._handy_frozen = True
    change = FrameChange(old, new, pc_hint=hint)
    assert TileEncoder._scroll_candidate(old, new, change.box) == hint
    assert not change._deferred and change.scroll != hint
    assert change.delta.tobytes() == ImageChops.difference(old, new).tobytes()


@pytest.mark.parametrize('strategy', ['office', 'auto'])
@pytest.mark.parametrize('pc, dictionary', [(False, False), (False, True), (True, False), (True, True)])
def test_repeated_scroll_through_exact_mobile_and_pc_senders(strategy, pc, dictionary, monkeypatch):
    from tests.pc_scroll_capture import play
    verified = []
    prove = FrameChange._repeated_scroll

    def observed(change, move, require_vote):
        if prove(change, move, require_vote):
            verified.append(require_vote)
            return True
        return False

    monkeypatch.setattr(FrameChange, '_repeated_scroll', observed)
    packets, _ = play((1280, 720), strategy, pc=pc, dictionary=dictionary)
    assert verified and set(verified) == {pc}
    monkeypatch.setattr(FrameChange, '_repeated_scroll', lambda *_: False)
    baseline, _ = play((1280, 720), strategy, pc=pc, dictionary=dictionary)
    assert packets == baseline
