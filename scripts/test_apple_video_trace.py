"""Synthetic clocks only. No builds, networking or recorded input."""
import pytest

from scripts.apple_video_trace import Receipt, feedback_rows, motion_trace, scheduling_bounds, summarize

MS = 1_000_000


def test_recovery_starts_after_restore_and_needs_ten_consecutive_intervals():
    from scripts.apple_video_trace import recovery_report

    # A burst straddling the restore and an isolated gap must not count.
    ready = [0.2, 3.99, 4.1, 5.1, 9.9, 9.99, 10.01, 10.03, 10.05]
    ready += [10.1 + n * 0.016 for n in range(11)] + [11.0, 15.9]
    line = recovery_report(ready, [4.0, 10.0])
    assert 'frames=2,4,14,2' in line
    assert 'smooth_ms=100.00' in line
    for broken in [ready[:-3], ready[::-1], [*ready, 16.0]]:
        with pytest.raises(ValueError):
            recovery_report(broken, [4.0, 10.0])
    with pytest.raises(ValueError):
        recovery_report(ready, [4.0])


def test_slow_video_distinguishes_unsent_from_unobserved_before_failing_the_marker_gate():
    from scripts.apple_video_trace import video_progress
    submitted = [[m, n, 0, 0, 0, t * MS, size] for m, n, t, size in (
        (0, 1, 1, 60000), (1, 2, 22, 7000), (2, 3, 50, 8000),
        (4, 4, 265, 16000), (5, 5, 294, 10000), (6, 6, 440, 7500))]
    # Warmup and drain are out of the throughput window. The last reply
    # arrived after it, so the input still counts as observed.
    receipts = {1: viewer(), 4: viewer(), 5: viewer(), 6: viewer()}
    report = video_progress(submitted, [2, 4, 5], receipts, count=6)
    assert "unsent=1" in report and "unobserved=1" in report
    assert "send_stalls=1" in report and "send_gap_max_ms=215.00" in report
    with pytest.raises(ValueError, match="Missing input marker"):
        feedback_rows(submitted, receipts, count=6)


def test_slow_link_surface_accounting_never_counts_late_frames_or_hides_fallback():
    from scripts.apple_video_trace import surface_report
    measured = list(range(1, 401))
    sources = [[n, 2] for n in range(1, 425)]
    assert "direct_ack=400" in surface_report("opaque", sources, measured, weak=True)
    with pytest.raises(ValueError):
        surface_report("opaque", sources, measured)
    with pytest.raises(ValueError):
        surface_report("opaque", sources, [], weak=True)
    with pytest.raises(ValueError):
        surface_report("opaque", [[n, 1] for n in measured], measured, weak=True)


@pytest.mark.parametrize("source, value", [("pool", 1), ("opaque", 2), ("opaque-900", 2), ("opaque-720", 2)])
def test_source_counts_join_accepted_frames_only(source, value):
    from scripts.apple_video_trace import surface_report
    presented = list(range(10, 970))
    sources = [[n, value if n >= 12 else 1] for n in range(9, 972)]
    report = surface_report(source, sources, presented)
    assert f"synthetic={source}" in report
    assert ("direct_ack=958 pool_ack=2" if value == 2 else "direct_ack=0 pool_ack=960") in report


@pytest.mark.parametrize("source, value", [("odd-copy", 3), ("odd-pool", 1)])
def test_odd_surface_counts_keep_the_copy_control_separate(source, value):
    from scripts.apple_video_trace import surface_report
    presented = list(range(1, 960))
    sources = [[n, value] for n in presented]
    report = surface_report(source, sources, presented)
    assert f"synthetic={source} direct_ack=0" in report
    assert ("copy_ack=959" if source == "odd-copy" else "pool_ack=959") in report
    sources[-1][1] = 1 if value == 3 else 2
    with pytest.raises(ValueError):
        surface_report(source, sources, presented)


@pytest.mark.parametrize("source, problem", [
    ("opaque", "wrong"), ("pool", "wrong"), ("opaque", "low"), ("pool", "missing"),
    ("opaque-900", "wrong"), ("opaque-720", "wrong"),
    ("pool", "duplicate"), ("opaque", "bool"), ("pool", "other"), ("unsafe", "mode")
])
def test_source_counts_reject_unverified_results(source, problem):
    from scripts.apple_video_trace import surface_report
    presented = list(range(1, 961))
    kinds = [[n, 1 if source == "pool" else 2] for n in presented]
    if problem == "wrong":
        kinds = [[n, 3 - code] for n, code in kinds]
    if problem == "low":
        presented = presented[:288]
    if problem == "missing":
        kinds.pop()
    if problem == "duplicate":
        kinds.append(kinds[-1])
    if problem == "bool":
        kinds[-1][1] = True
    if problem == "other":
        kinds[10][1] = 4
    with pytest.raises(ValueError):
        surface_report(source, kinds, presented)


def host(marker=1, sequence=8):
    # Fixture is intentionally far from zero like a monotonic clock.
    return [marker, sequence, *(n * MS for n in [1002, 1010, 1012, 1015]), 4096]


def viewer(sequence=8, stages=None):
    return Receipt(sequence, 1000 * MS, 1022 * MS, 1028 * MS, 5 * MS, stages)


def test_encoder_phases_join_only_the_consumed_sequence_and_keep_write_completion_separate():
    from scripts.apple_video_trace import EncoderTrace
    # A local send callback can be scheduled after the receiver has already taken the picture.
    trace = EncoderTrace([[8, 1012400000, 1014300000, 1014600000]], [[8, 1030 * MS]])
    row, = feedback_rows([host()], {1: viewer()}, count=1, encoder=trace)
    assert [row[key] for key in ("prepare", "vt", "drain", "pack")] == [.4, 1.9, .3, .4]
    assert row["encode"] == 3 and row["processed"] == 15 and row["link"] == 7
    assert row["feedback"] == 28
    assert "vt=1.90" in summarize([row])


@pytest.mark.parametrize("times,completed", [
    ([], [[8, 1016]]), ([[7, 1012, 1013, 1014]], [[8, 1016]]),
    ([[8, 1011, 1013, 1014]], [[8, 1016]]), ([[8, 1014, 1013, 1014]], [[8, 1016]]),
    ([[8, 1012, 1015, 1014]], [[8, 1016]]), ([[8, 1012, 1014, 1016]], [[8, 1016]]),
    ([[8, 1012, 1013, 1014]], []), ([[8, 1012, 1013, 1014]], [[8, 1014]]),
    ([[8, 1012, 1013, 1014]] * 2, [[8, 1016]]), ([[8, 1012, 1013, 1014]], [[8, 1016]] * 2),
    ([[8, 1012, 1013, 1014]], [[8, 1016.5]]), ([[8, 1012, 1013]], [[8, 1016]]),
])
def test_encoder_phases_reject_missing_duplicate_or_impossible_clocks(times, completed):
    from scripts.apple_video_trace import EncoderTrace
    def ns(rows):
        return [[n, *(t * MS for t in values)] for n, *values in rows]
    with pytest.raises(ValueError):
        feedback_rows([host()], {1: viewer()}, count=1, encoder=EncoderTrace(ns(times), ns(completed)))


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


def test_fresh_surface_clock_separates_a_real_wait_from_a_late_pickup():
    from scripts.apple_video_trace import SurfaceClock
    # Only the second image with this marker is taken. Do not subtract
    # time while we were waiting for pixels or still encoding a prior image.
    clock = SurfaceClock([[1, 994*MS, 0], [2, 1004*MS, 1], [3, 1009*MS, 1]])
    prior = host(marker=0, sequence=7)
    prior[2:6] = [0, 995*MS, 999*MS, 1007*MS]
    rows = feedback_rows([prior, host()], {1: viewer()}, count=1, clock=clock)
    row, = rows
    assert (row["surface"], row["pickup"], row["age"], row["advance"]) == (2, 6, 1, 3)
    assert row["surface"] + row["pickup"] == row["sample"]
    assert "fresh_p95=25.00" in scheduling_bounds(rows)
    assert "fresh_p95=22.00" in scheduling_bounds(feedback_rows([host()], {1: viewer()}, count=1, clock=clock))


def test_surface_report_counts_input_phases_and_holes_by_taken_sequence():
    from scripts.apple_video_trace import SurfaceClock
    clock = SurfaceClock([[2, 1000*MS, 0], [3, 1006*MS, 1], [5, 1020*MS, 2]])
    # Two written images picked up from the same surface, then a gap.
    one, two, three = host(), host(sequence=9), host(2, 10)
    two[3] = 1018*MS
    three[3] = 1024*MS
    result = clock.report([one, two, three], [8, 9, 10])
    assert "distinct=2/3" in result and "skipped=1" in result
    assert "age_p95_ms=12.00" in result
    assert "distinct=2/2" in clock.report([one, two, three], [8, 10])
    for bad in ([], [7], [9, 8], [8, 8]):
        with pytest.raises(ValueError):
            clock.report([one, two, three], bad)


@pytest.mark.parametrize("samples", [
    [], [[1, 1]], [[1, 1, -1]], [[True, 1, 0]], [[0, 1, 0]],
    [[1, 10, 0], [2, 10, 0]], [[3, 1, 0], [2, 10, 0]], [[2, 1, 1], [3, 2, 0]]
])
def test_surface_clock_rejects_reversed_and_corrupt_offers(samples):
    from scripts.apple_video_trace import SurfaceClock
    with pytest.raises(ValueError):
        SurfaceClock(samples)


@pytest.mark.parametrize("samples", [
    [[1, 1011*MS, 1]], [[1, 1001*MS, 1]], [[1, 1006*MS, 0]], [[1, 1006*MS, 2]]
])
def test_surface_clock_requires_an_available_image_with_that_exact_marker(samples):
    from scripts.apple_video_trace import SurfaceClock
    with pytest.raises(ValueError):
        feedback_rows([host()], {1: viewer()}, count=1, clock=SurfaceClock(samples))


def test_clock_sweep_samples_a_whole_refresh_without_changing_the_legacy_probe():
    from scripts.apple_video_trace import video_due
    assert all(video_due(n, False) == n * .225 for n in range(71))
    due = [video_due(n, True) for n in range(71)]
    assert due[0] == 0 and due[-1] < 15.8
    assert all(.20 < b-a < .25 for a, b in zip(due, due[1:]))
    assert {int((t * 60 % 1) * 10) for t in due} == set(range(10))


def test_host_cost_counts_distinct_source_ticks_and_checks_counter_order():
    from scripts.apple_video_trace import host_cost
    # tick, uptime ns, CPU us, energy nJ, instructions, cycles, performance cycles
    start = [10, 994*MS, 1010, 200, 400, 90, 42]
    end = [13, 1044*MS, 2010, 500200, 20400, 290, 92]
    pairs = [(10, 994*MS), (10, 996*MS), (12, 1027*MS), (13, 1044*MS)]
    report = host_cost([start, end], pairs)
    assert "frames=2" in report and "cpu_ms=0.500" in report and "mJ=0.250" in report
    assert "instructions=10000" in report and "pcycles=25.0%" in report
    for records in ([], [start], [end, start], [start, end[:5]], [start, end[:-1]+[310]]):
        with pytest.raises(ValueError):
            host_cost(records, pairs)
    for missing in (pairs[2:], pairs[:-1]):
        with pytest.raises(ValueError):
            host_cost([start, end], missing)


def test_offset_comparison_uses_actual_warmup_picks_before_alignment():
    from scripts.apple_video_trace import SurfaceClock
    offers = [[tick, tick * 17 * MS, 0] for tick in range(58, 67)]
    clock = SurfaceClock(offers)
    frames = [[0, tick, 0, (tick * 17 + age)*MS, 0, 0, 4000]
              for tick, age in [(60, 2), (61, 7), (62, 8), (63, 10), (64, 1), (65, 1)]]
    assert clock.warmup(frames, 60) == 8
    with pytest.raises(ValueError):
        clock.warmup(frames, 65)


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


def sequence():
    # Five phases. The display sampled 1 twice and missed 2 entirely.
    # 3 was sampled but not encoded. 4 was submitted but never taken.
    samples = [[p, 1002 * MS, t * MS, (t + 2) * MS]
               for p, t in [(1, 1010), (1, 1026), (3, 1045), (4, 1060), (5, 1077)]]
    packets = [[p, n, *samples[k][1:], (t + 6) * MS, 200]
               for p, n, k, t in [(1, 8, 0, 1010), (4, 9, 3, 1060), (5, 10, 4, 1077)]]
    frames = [(1, viewer()), (5, viewer(10)._replace(arrived=1099 * MS, ready=1105 * MS))]
    return samples, packets, frames


def test_motion_attributes_each_missing_phase_once_and_accounts_for_both_frames():
    result = motion_trace(*sequence(), count=5)
    assert result["not_sampled"] == [2]
    assert result["not_submitted"] == [3]
    assert result["not_taken"] == [4]
    assert result["repeats"] == 1
    assert result["first_ms"] == 28
    assert (result["first_draw_ms"], result["first_encode_ms"], result["first_bytes"]) == (2, 4, 200)
    assert result["first_sample_ms"] == 8 and result["first_viewer_ms"] == 6
    assert result["max_read_gap_ms"] == 19
    assert result["max_read_at"] == [1, 3]
    assert result["before_bytes"] == 200 and result["between_ms"] == 61
    assert result["from_phase"] == 1 and result["to_phase"] == 5
    assert result["sample_gap_ms"] == 67 and result["gap_ms"] == 77
    assert result["before_ms"] == 18 and result["after_ms"] == 28
    assert result["gap_ms"] == result["sample_gap_ms"] + result["after_ms"] - result["before_ms"]
    assert result["draw_ms"] + result["encode_ms"] + result["link_ms"] + result["viewer_ms"] == 28


def test_motion_joins_by_frame_number_even_when_a_phase_is_repeated():
    samples, packets, frames = sequence()
    packets.insert(1, [1, 9, *samples[1][1:], 1032 * MS, 250])
    packets.pop(2)
    frames[0] = (1, viewer(9)._replace(arrived=1035 * MS, ready=1045 * MS))
    result = motion_trace(samples, packets, frames, count=5)
    assert result["first_ms"] == 45
    assert result["sample_gap_ms"] == 51 and result["gap_ms"] == 60
    assert result["not_submitted"] == [3, 4]


@pytest.mark.parametrize("error", ["early", "unsampled", "false_marker", "stale", "order",
                                    "unfinished", "negative_decode", "clock", "invalid", "duplicate"])
def test_motion_cannot_hide_invalid_or_unfinished_measurements(error):
    samples, packets, frames = sequence()
    if error == "early":
        packets[0][5] = samples[0][2]
    elif error == "unsampled":
        samples.pop(3)
    elif error == "false_marker":
        frames[0] = (4, frames[0][1])
    elif error == "stale":
        frames[-1] = (5, frames[-1][1]._replace(sequence=12))
    elif error == "order":
        samples.reverse()
    elif error == "unfinished":
        frames.pop()
    elif error == "negative_decode":
        frames[0] = (1, viewer()._replace(decode=-1))
    elif error == "clock":
        frames[-1] = (5, frames[-1][1]._replace(sent=1006 * MS))
    elif error == "invalid":
        samples[0][1] = False
    elif error == "duplicate":
        packets.insert(0, packets[0])
    with pytest.raises(ValueError):
        motion_trace(samples, packets, frames, count=5)
