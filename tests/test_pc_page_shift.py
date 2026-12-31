"""Generated desktop transitions only. No screen capture, input or network."""
from contextlib import closing
import random
from unittest.mock import patch

from PIL import Image
import pytest

from tests.pc_performance_smoke import Scene
from tests.test_pc_tile_repair import apply
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.office_delta import FrameChange
from windows.pc_desktop import Decoder


def sender():
    codec = AdaptiveEncoder(policy=AdaptivePolicy(pc_cadence=True), enable_video=True)
    codec.pc_cadence = codec.pc_tiles = codec.dict_tiles = True
    codec.configure_strategy('auto', 4096)
    return codec


def submit(codec, viewer, frame, now, cursor=(0, 0, False)):
    frames = codec.encode(frame, cursor, now=now)
    kind = frames[-1][0]
    seq, image, position = apply(viewer, frames)
    assert seq == codec.sequence and position == cursor
    size = sum(5 + len(body) for _, body in frames)
    codec.policy.sent(seq, size, now=now, preview=kind == b'V', video=kind == b'H')
    codec.policy.drained(size, .001)
    assert codec.policy.ack(seq, now=now+.004)
    if kind == b'F':
        assert image.tobytes() == frame.tobytes()
    return kind


def prime(codec, viewer, frame):
    assert submit(codec, viewer, frame, 0) == b'V'
    assert submit(codec, viewer, frame, .5) == b'F'
    assert not codec.lossy


@pytest.mark.parametrize('jump', (168, 808))
def test_repeated_text_after_idle_preserves_dictionary_and_cursor(jump):
    scene = Scene()
    viewer = Decoder(dict_tiles=True)
    with closing(sender()) as codec:
        prime(codec, viewer, scene.base)
        for tick in range(5):
            y = jump + tick*8
            frame = scene.page.crop((0, y, 1920, y+1080))
            assert submit(codec, viewer, frame, 4 + tick/30, (84+tick, 76, True)) == b'F'
            assert not codec.lossy


@pytest.mark.parametrize('down', (False, True))
@pytest.mark.parametrize('step', (80, 320))
def test_proof_checks_entire_overlap_in_both_directions(step, down):
    width, height = 341, 513
    data = random.Random(73).randbytes(3*width*(height+step))
    page = Image.frombytes('RGB', (width, height+step), data)
    old = page.crop((0, 0, width, height))
    new = page.crop((0, step, width, height+step))
    if down:
        old, new = new, old
    sy, dy = (0, step) if down else (step, 0)
    # Force a miss from the usual row vote, as for repeated document lines.
    change = FrameChange(old, new)
    change.scroll = None
    assert change.confirm_page_shift()
    if step == 80:
        assert change.scroll == (0, sy, 0, dy, width, height-step)
    else:
        assert change.scroll is None  # Just measure, a large copy can cost more.
    point = width-2, dy+height-step-1
    r, g, b = new.getpixel(point)
    new.putpixel(point, (r, g, b ^ 1))
    changed = FrameChange(old, new)
    changed.scroll = None
    assert not changed.confirm_page_shift()
    assert changed.scroll is None


def test_no_search_for_empty_or_unsupported_inputs():
    frame = Image.new('RGB', (513, 641))
    assert not FrameChange(frame, frame).confirm_page_shift()
    assert not FrameChange(frame, frame.copy()).confirm_page_shift()
    gray = Image.new('L', frame.size)
    assert not FrameChange(gray, Image.new('L', gray.size, 40)).confirm_page_shift()


def test_large_expensive_new_rows_still_select_video():
    # Matching part of a page is only a reason to measure, not a codec lock.
    w, h, shift = 960, 540, 330
    page = Image.frombytes('RGB', (w, h+shift), random.Random(1).randbytes(w*(h+shift)*3))
    old, new = page.crop((0, 0, w, h)), page.crop((0, shift, w, h+shift))
    viewer = Decoder(dict_tiles=True)
    with closing(sender()) as codec:
        # Start on an inexpensive canvas then paint dense media below the fold.
        base = Image.new('RGB', (w, h), '#101532')
        base.paste(old.crop((0, shift, w, h)), (0, shift))
        prime(codec, viewer, base)
        with patch.object(FrameChange, 'scroll', None), patch.object(
                FrameChange, 'confirm_page_shift', side_effect=AssertionError('high-entropy sample')):
            assert submit(codec, viewer, new, 4) == b'H'


def test_confirmed_scroll_does_not_override_expensive_tile_cost():
    scene = Scene()
    viewer = Decoder(dict_tiles=True)
    with closing(sender()) as codec:
        prime(codec, viewer, scene.base)
        frame = scene.page.crop((0, 808, 1920, 1888))
        # A large update arrives in the exposed rows. Preserve the overlap.
        payload = random.Random(18).randbytes(330*350*3)
        frame.paste(Image.frombytes('RGB', (330, 350), payload), (248, 504))
        estimate = codec._large_png_cost(frame, FrameChange(codec.previous, frame))
        assert 128000 <= estimate < 970 * 1074
        with patch.object(codec._cost_tiles, 'encode', wraps=codec._cost_tiles.encode) as cost:
            assert submit(codec, viewer, frame, 4) == b'H'
            cost.assert_called_once()


@pytest.mark.parametrize('mode', ('legacy', 'video', 'constrained'))
def test_page_probe_is_limited_to_uncongested_auto_with_dictionary(mode):
    scene = Scene()
    viewer = Decoder(dict_tiles=True)
    with closing(sender()) as codec:
        if mode == 'legacy':
            codec.dict_tiles = False
        if mode == 'video':
            codec.configure_strategy('video', 4096)
        prime(codec, viewer, scene.base)
        if mode == 'constrained':
            codec.policy._constrained = True
        frame = scene.page.crop((0, 168, 1920, 1248))
        with patch.object(FrameChange, 'confirm_page_shift', side_effect=AssertionError('wrong path')):
            assert submit(codec, viewer, frame, 4) == b'H'
