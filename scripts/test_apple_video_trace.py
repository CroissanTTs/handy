"""Synthetic clocks only. No builds, networking or recorded input."""
import pytest

from scripts.apple_video_trace import Receipt, feedback_rows, scheduling_bounds, summarize

MS = 1_000_000


def host(marker=1, sequence=8):
    # Fixture is intentionally far from zero like a monotonic clock.
    return [marker, sequence, *(n * MS for n in [1002, 1010, 1012, 1015]), 4096]


def viewer(sequence=8, stages=None):
    return Receipt(sequence, 1000 * MS, 1022 * MS, 1028 * MS, 5 * MS, stages)


def test_matching_marker_is_not_enough_when_receiver_skips_a_frame():
    actual = host(sequence=9)
    actual[3:6] = [t + 3 * MS for t in actual[3:6]]
    first = host()
    first[5] = 1013 * MS
    rows = feedback_rows([first, actual], {1: viewer(9, (3 * MS, MS))}, count=1)
    row, = rows
    assert (row["input"], row["sample"], row["draw"], row["encode"], row["link"], row["viewer"]) == (
        2, 11, 2, 3, 4, 6)
    assert row["feedback"] == sum(row[k] for k in ("input", "sample", "draw", "encode", "link", "viewer"))
    assert row["decode"] == 5 and row["pyav"] == 3 and row["rgb"] == 1
    assert row["bytes"] == 4096 and row["prior"] == 1


def test_only_time_after_previous_encoded_frame_can_be_advanced():
    # An input arrived while the encoder still had 5 ms left to run.
    prior = host(marker=0, sequence=7)
    prior[2:6] = [0, 995 * MS, 999 * MS, 1007 * MS]
    rows = feedback_rows([prior, host()], {1: viewer()}, count=1)
    row, = rows
    assert row['sample'] == 8 and row['busy'] == 5 and row['room'] == 3
    assert 'no_wait_p95=20.00' in scheduling_bounds(rows)
    assert 'serial_p95=25.00' in scheduling_bounds(rows)


def test_budget_recomputes_each_input_before_ranking_and_includes_equality():
    rows = [dict(feedback=39, sample=10, room=9), dict(feedback=35, sample=4, room=4)]
    report = scheduling_bounds(rows)
    assert 'no_wait_p95=31.00' in report and 'serial_p95=31.00' in report
    assert 'no_wait_over=1/2' in report and 'serial_over=2/2' in report


def test_older_viewer_has_no_separate_pyav_or_color_clock():
    row, = feedback_rows([host()], {1: viewer()}, count=1)
    assert "pyav" not in row and "rgb" not in row
    assert "pyav" not in summarize([row])


@pytest.mark.parametrize("source,peer", [
    ([], {1: viewer()}),
    ([host()], {}),
    ([host()], {1: viewer(9)}),
    ([host(2)], {1: viewer()}),
    ([host(), host()], {1: viewer()}),
    ([host(), host(sequence=7)], {1: viewer()}),
    ([host()], {1: viewer(stages=(6 * MS, MS))}),
    ([host()], {1: viewer()._replace(arrived=1029 * MS)}),
    ([host()], {1: viewer()._replace(sent=1003 * MS)}),
    ([host()], {1: viewer()._replace(decode=-1)}),
    ([host()], {1: viewer()._replace(decode=7 * MS)}),
    ([host()[:-1] + [0]], {1: viewer()}),
])
def test_missing_reordered_or_inconsistent_samples_fail_closed(source, peer):
    with pytest.raises(ValueError):
        feedback_rows(source, peer, count=1)


def test_tail_is_a_single_actual_observation_not_a_sum_of_percentiles():
    rows = [{"marker": n, "feedback": n, "sample": 6 if n == 19 else 2,
             "viewer": n - (6 if n == 19 else 2)} for n in range(1, 21)]
    report = summarize(rows)
    assert "feedback=19.00" in report
    assert "tail marker=19" in report
    assert "sample=6.00 viewer=13.00" in report
