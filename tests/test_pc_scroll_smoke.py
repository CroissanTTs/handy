"""Validate the loopback lab's units and the causal feedback markers."""
import io
from types import SimpleNamespace

from PIL import Image

from tests.pc_scroll_smoke import SIZE, TEXT, Trial, mark, peak_kb, p95, read_mark


def test_first_capture_and_reverse_use_the_affected_sequence_even_if_feedback_skips_a_sample():
    from tests.pc_scroll_smoke import stages

    applied = [(1.005, 120), (1.025, -10), (1.042, -10)]
    samples = {1:1.014, 3:1.052}
    # The first visible marker after reversal may include a later input.
    result = stages(applied, samples, [1.0,1.02,1.04], [(1.069,1),(1.091,3)])
    assert result == dict(capture_first_ms=9.0, reverse_marker_ms=71.0)
    assert stages(applied, {}, [1.0,1.02,1.04], [(1.069,1)]) == dict(
        capture_first_ms=None, reverse_marker_ms=None)
    assert stages(applied[:1], {1:1.014}, [1.0], [(1.069,1)])['reverse_marker_ms'] is None


def test_relative_and_positioned_wheel_keep_exact_signed_native_records():
    from tests.pc_wheel_controls import TRACES, streams

    traces = list(streams())
    assert len(traces) == 2 * len(TRACES)
    for trace, steps, sizes in traces:
        assert steps == [int(trace[-2:]) * x for x in TRACES[trace[:-2]]]
        assert 0 < sizes[0] < sizes[1]


def test_peer_wheel_accumulates_identically_in_both_directions_and_discards_stale_remainders():
    from windows.pc_ui import _PeerTable

    for sign in (1, -1):
        rows = []
        view = _PeerTable.__new__(_PeerTable)
        view.yview_scroll = lambda n, mode: rows.append((n, mode))

        def send(delta, state=0):
            return view.wheel(SimpleNamespace(delta=sign*delta, state=state))

        for _ in range(11):
            assert send(10) == 'break'
        assert not rows
        send(10)
        assert rows == [(-sign, 'units')]
        send(-60)
        send(60)
        send(-240)
        assert rows[-1] == (2*sign, 'units')
        send(100)
        view.reset_wheel()
        send(20)
        assert send(120, 1) is None
        assert len(rows) == 2
        send(100)
        assert len(rows) == 2
        send(140)
        assert rows[-1] == (-2*sign, 'units')


def test_remote_canvas_preserves_small_deltas_without_list_quantization_or_an_extra_detent():
    from windows.pc_viewer import Viewer
    from tests.pc_wheel_controls import TRACES

    sent = []
    canvas = object()
    view = SimpleNamespace(
        over_chrome=lambda event: False, point=lambda event: (47, 88),
        engaged=True, clip_job=None, resume_wait=False, pending_move=(1, 2),
        window=SimpleNamespace(focus_get=lambda: canvas), canvas=canvas,
        desktop=SimpleNamespace(send=sent.append))
    deltas = [delta for trace in TRACES.values() for delta in trace] + [1, -1, 120, -240, 13, -9]
    for shift in (0, 1):
        sent.clear()
        for delta in deltas:
            Viewer.wheel(view, SimpleNamespace(delta=delta, state=shift))
        expected = [dict(type='pointer_wheel', x=47, y=88, vertical=0 if shift else delta,
                         horizontal=delta if shift else 0) for delta in deltas]
        assert sent == expected and view.pending_move is None
    sent.clear()
    view.engaged = False
    Viewer.wheel(view, SimpleNamespace(delta=120, state=0))
    assert not sent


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


def test_space_feedback_counts_motion_in_either_direction_and_restores_exact_pixels():
    trial = Trial(1, 0, 4, 10000, phases=True)
    for direction in (37, 39):
        path = [(1., direction)]
        initial = trial.transition(1., path).crop(TEXT)
        first = trial.transition(1.016, path).crop(TEXT)
        assert initial == trial.page_at(trial.base_top).crop(TEXT)
        assert initial != first and first != trial.destination.crop(TEXT)
        assert trial.transition(1.32, path) == trial.destination
        assert trial.transition(2., path) == trial.destination


def test_clock_does_not_join_fragments_from_different_frames_or_assume_a_cumulative_ack():
    from tests.pc_feedback import FrameClock
    timing = FrameClock()
    timing.record(2, capture=1., encode=1.004, encoded=1.007, written=1.012)
    timing.record(2, decode=1.021, decoded=1.025, drawing=1.028, paint=1.032)
    timing.record(4, capture=1.05, encoded=1.054, written=1.059, paint=1.08, ack=1.092)
    timing.record(3, capture=1.02, decode=1.022, decoded=1.06)
    timing.record(5, capture=1.1, ack=2.)  # Adjacent sample window.
    report = timing.report(1., 1.1)
    assert (report['captured_packets'], report['submitted'], report['confirmed']) == (3, 2, 1)
    assert report['capture_write_p95_ms'] == 12 and report['decode_rgb_p95_ms'] == 4
    assert report['draw_p95_ms'] == 4 and report['ack_p95_ms'] == 12
    assert report['encode_p95_ms'] == 3 and report['avc_p95_ms'] is None
    assert timing.report(3, 4)['ack_p95_ms'] is None
