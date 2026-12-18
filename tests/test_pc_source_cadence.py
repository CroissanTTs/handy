"""Deterministic accounting checks and short synthetic TLS loopback trials."""
import pytest

from tests.pc_source_cadence import Sample, costs, summarize, watch_encoding
from windows.office_video import H264Encoder


def test_capture_window_keeps_previous_sample_and_reconciles_both_boundaries():
    rows = [
        Sample(1.98, 14, 14, 1, 0, [(2., 'H1')]),
        Sample(2., 14, 14),                           # still the previous tick
        Sample(2.04, 16, 14),                         # ping-pong, same source, new tick
        Sample(2.05, 17, 13),                         # changed, not submitted
        Sample(2.06, 18, 12, 1, 1),                   # failed, no write
        Sample(2.08, 19, 11, 1, 1, [(2.09, 'V1')]),  # failed AVC with JPEG fallback
        Sample(2.10, 20, 10, 1),                      # committed without a write
        Sample(2.12, 21, 9, 1, 0, [(2.13, 'H1'), (2.14, 'F1')]),
        Sample(2.15, 22, 8, 1, 0, [(2.16, 'H1')]),    # writes outside
        Sample(2.16, 23, 7, 1, 0, [(2.17, 'H1')]),    # excluded
    ]
    r = summarize(rows, 2., 2.16)
    assert r['captures'] == 8
    assert r['same_tick'] == r['same_frame_new_tick'] == r['skipped_ticks'] == 1
    assert r['changed_no_attempt'] == 1
    assert r['repeat_no_write'] == 2 and r['changed_no_write'] == 3
    assert r['written_captures'] == 3
    assert r['encode_attempts'] == 5 and r['encode_failures'] == 2
    assert r['encoded_no_write'] == 1 and r['video_writes'] == 2
    assert r['writes'] == 4 and r['from_before'] == r['after_window'] == 1
    assert r['sent_in_window'] == 4 and r['write_kinds'] == {'H1': 2, 'V1': 1, 'F1': 1}
    assert r['write_gap_max_ms'] == 90
    assert r['write_gaps_over_30ms'] == 2


def test_crossing_writes_and_repeated_samples_do_not_cancel_by_assumption():
    samples = [Sample(.5, 1, 1, writes=[(1.125, 'F1')]), Sample(1.25, 31, 1, writes=[(1.5, 'F1')])]
    report = summarize(samples, 1, 2)
    assert report['same_frame_new_tick'] == 1
    assert report['skipped_ticks'] == 29
    assert report['repeat_no_write'] == report['changed_no_write'] == 0
    assert report['writes'] == 1 and report['sent_in_window'] == 2
    assert report['from_before'] == 1 and report['after_window'] == 0
    assert report['write_gap_max_ms'] == 500
    assert report['write_gaps_over_30ms'] == 3


def test_empty_capture_or_write_window_includes_the_whole_gap():
    r = summarize([Sample(0., 0, 0), Sample(2., 120, 0)], 1., 2.)
    assert r['sent_in_window'] == r['captures'] == 0
    assert r['capture_gap_max_ms'] == r['write_gap_max_ms'] == 1000


@pytest.mark.parametrize('rows', [
    [Sample(2., 1, 1), Sample(1., 2, 2)],
    [Sample(1., 1, 1), Sample(2., 0, 0)],
    [Sample(1., 1, 1, 0, 1)],
    [Sample(1., 1, 1, 1, 1, [(1.5, 'H1')])],
    [Sample(1., 1, 1, writes=[(.5, 'F1')])],
    [Sample(1., 1, 1, writes=[(1.6, 'F1')]), Sample(1.5, 2, 2)],
])
def test_inconsistent_associations_cannot_masquerade_as_frame_loss(rows):
    with pytest.raises(ValueError):
        summarize(rows, 1., 3.)


def test_avc_observation_does_not_hide_empty_outputs_or_exceptions(monkeypatch):
    def generate(_encoder, frame):
        if frame is None:
            raise ValueError('synthetic')
        return frame

    monkeypatch.setattr(H264Encoder, '_encode', generate)
    rows = [Sample(0., 0, 0)]
    with watch_encoding(rows):
        assert H264Encoder._encode(None, b'unit') == b'unit'
        rows.append(Sample(.1, 6, 6))
        assert H264Encoder._encode(None, b'') == b''
        with pytest.raises(ValueError, match='synthetic'):
            H264Encoder._encode(None, None)
    assert H264Encoder._encode is generate
    assert [(row.attempts, row.failures) for row in rows] == [(1, 0), (2, 2)]


def test_profile_uses_the_capture_leading_each_gap_and_keeps_boundary_samples():
    rows = [
        Sample(1.95, 1, 1, timings={'png': 2.5}),
        Sample(2.04, 6, 6, timings={'delta': 6, 'png': 20, 'avc': 5}),
        Sample(2.08, 8, 8, timings={'avc': 7}),
        Sample(2.15, 12, 12, timings={'delta': 5, 'png': 21, 'avc': 10}),
        Sample(2.19, 14, 14),
    ]
    encodes = [(2, 45), (2.075, 35), (2.09, 10), (2.185, 35)]
    report = costs(rows, encodes, 2., 2.16)
    assert report['png_probes'] == 2
    assert report['long_gap_after_probe'] == 2  # crossing left and 2.04; right is clipped
    assert report['long_gap_other'] == 1
    assert report['png_ms'] == [20, 21] and report['delta_ms'] == [5, 6]
    assert report['avc_ms'] == [5, 10] and report['worker_ms'] == [35, 35]
    assert report['other_worker_ms'] == [10, 10]
    assert report['probe_spacing_ms'] == [110, 110]
    with pytest.raises(ValueError):
        costs(rows, encodes[:2], 2., 2.16)


@pytest.mark.parametrize('view_only, receive_only', [(True, False), (False, True)])
def test_loopback_matches_full_picture_totals_without_refresh_experiment(monkeypatch, view_only, receive_only):
    from tests import pc_source_cadence as probe

    # Use a short interval only in tests. Published runs always use [2, 18).
    monkeypatch.setattr(probe, 'START', .2)
    monkeypatch.setattr(probe, 'END', 1.5)
    previous = probe.path.server.AdaptiveEncoder._h264
    detector = probe._VideoTileChange.detect
    report = probe.run(view_only=view_only, receive_only=receive_only, profile=view_only, full_diff=view_only)
    assert probe.path.server.AdaptiveEncoder._h264 is previous
    assert probe._VideoTileChange.detect == detector and report['full_diff'] == view_only
    assert report['alpn'] == 'handy-pc-tiles-hints-v1'
    assert report['side'] is (not view_only)
    assert report['ack'] == ('receive' if receive_only else 'decode')
    assert report['screen'] == [1920, 1080] and report['video_errors'] == 0
    summary = report['cadence']
    assert summary['sent_in_window'] > 0 and summary['video_writes'] > 0
    assert summary['encode_attempts'] == summary['video_writes'] + summary['encoded_no_write']
    assert summary['captures'] == (summary['written_captures'] + summary['repeat_no_write']
                                    + summary['changed_no_write'])
    assert summary['sent_in_window'] == summary['writes'] + summary['from_before'] - summary['after_window']
    assert summary['encode_failures'] == 0
    if view_only:
        detail = report['costs']
        assert (detail['long_gap_after_probe'] + detail['long_gap_other']
                == summary['capture_gaps_over_30ms'])
    else:
        assert 'costs' not in report


@pytest.mark.parametrize('hz', [59.94, 60., 60.06])
@pytest.mark.parametrize('where, goal', [('edge', 0.), ('middle', .5)])
def test_stress_fixture_aligns_once_and_keeps_the_requested_rate(hz, where, goal):
    from tests.pc_source_cadence import fixture_shift

    # Outlier wake-up just before the one-time phase calculation.
    rows = [Sample(10 + i / 60 + (0.003 if i == 14 else 0.), i, i) for i in range(15)]
    shift = fixture_shift(rows, 8., hz, where)
    assert 0 <= shift < 1
    position = (10 + 15 / 60 - 8.) * hz + shift - goal
    assert position == pytest.approx(round(position))


def test_standard_fixture_always_uses_the_unmodified_reference_rate():
    from tests.pc_source_cadence import run

    with pytest.raises(ValueError, match='source phase'):
        run(source_hz=59.94)
