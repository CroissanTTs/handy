"""Validate the loopback lab's units and the causal feedback markers."""
import io

from PIL import Image

from tests.pc_scroll_smoke import SIZE, TEXT, Trial, mark, peak_kb, p95, read_mark


def test_any_one_second_tls_window_is_half_open_and_decimal():
    assert peak_kb([]) == 0
    assert peak_kb([(0, 800), (.8, 200), (1, 720), (1.25, 220)]) == 1.14
    assert peak_kb([(1, 60), (1, 60), (2, 30)]) == .12
    assert p95([]) is None and p95(range(1, 21)) == 19


def test_marker_is_visible_after_downsampling_and_preview_compression():
    for number in (0, 1, 23, 75, 128, 255):
        frame = Image.new('RGB', (320, 64), '#777777')
        mark(frame, number)
        preview = io.BytesIO()
        frame.resize((160, 32)).save(preview, format='JPEG', quality=50)
        with Image.open(preview) as lossy:
            assert read_mark(lossy.resize(frame.size)) == number


def test_initial_scroll_marker_without_moved_text_and_late_repair_do_not_fake_first_feedback():
    trial = Trial(1, 0, 4, 10000)
    idle = trial.page_at(480)
    trial.initial = idle.crop(TEXT)
    trial.final = trial.page_at(456).crop(TEXT)
    trial.deltas = (120,)
    trial.sends = [1.0]
    mark(idle, 1)
    trial.paint(1.01, idle)
    assert not trial.paints
    early = trial.page_at(475)
    mark(early, 1)
    trial.paint(1.02, early)
    assert trial.paints == [(1.02, 1)] and trial.exact is None
    steady = trial.page_at(456)
    mark(steady, 1)
    assert steady.size == SIZE
    trial.paint(1.23, steady)
    trial.paint(1.34, steady)
    assert trial.paints[0] == (1.02, 1) and trial.exact == 1.23
