"""Check the join without running a viewer."""
import math

import pytest

from tests.pc_marker_feedback import first_observations, summary


def synthetic(n, offset=0):
    return dict(marker=n, capture=offset+.01, encode=offset+.012, encoded=offset+.017, decode=offset+.020,
                decoded=offset+.028, drawing=offset+.031, paste_start=offset+.033, paste_end=offset+.037,
                paint=offset+.040, observed=offset+.041, components=(2_000_000, 3_000_000), ack=offset+.044)


def test_joins_only_the_first_exact_sequence_for_each_displayed_marker():
    first = synthetic(1)
    delayed = synthetic(1, .01)
    final = synthetic(3, .2)
    del first['ack']
    del final['components']
    selected = first_observations({7: first, 9: final, 8: delayed, 6: dict(marker=0)},
                                  [0, .1, .2], [.002, .102, .202])
    assert [row['sequence'] for row in selected] == [7, 9]
    assert [row['marker'] for row in selected] == [1, 3]
    assert 'ack' not in selected[0]
    assert 'pyav' not in selected[-1]
    assert summary(selected)['pyav'][0] == summary(selected)['ack'][0] == 1
    assert selected[0]['rest_decode'] == pytest.approx(3.)
    assert selected[0]['tk_other'] == pytest.approx(5.)
    for row in selected:
        assert row['ready'] == pytest.approx(28.)
        assert row['feedback'] == pytest.approx(41.)
        assert row['feedback'] == pytest.approx(sum(row[name] for name in
            ('input', 'sample', 'draw', 'encode', 'delivery_queue', 'decode', 'paint_queue', 'draw_tk', 'confirm')))


@pytest.mark.parametrize('corrupt', [
    {'marker': True}, {'marker': False}, {'marker': None}, {'marker': 2}, {'capture': .001}, {'decoded': .019}, {'encode': math.nan},
    {'encoded': math.inf}, {'components': (-1, 0)}, {'components': (9_000_000, 0)},
    {'paste_start': .025}, {'paste_end': .044}, {'ack': .035}, {'ack': math.inf}])
def test_invalid_marker_intervals_are_rejected(corrupt):
    with pytest.raises(ValueError):
        first_observations({1: {**synthetic(1), **corrupt}}, [0], [.002])


def test_missing_or_regressing_paint_is_never_filled_in():
    with pytest.raises(ValueError):
        first_observations({}, [0], [0])
    with pytest.raises(ValueError):
        first_observations({1: synthetic(1)}, [0, .1], [.002, .102])
    with pytest.raises(ValueError):
        first_observations({1: synthetic(2, .1), 2: synthetic(1, .2)}, [0, .1], [.002, .102])
    for key in ('encoded', 'paste_start', 'paste_end'):
        missing = synthetic(1)
        del missing[key]
        with pytest.raises(ValueError):
            first_observations({1: missing}, [0], [.002])


def test_tail_is_one_actual_frame_not_the_sum_of_percentiles():
    rows = [dict(marker=n, sequence=40+n, feedback=float(n), capture=0., display=float(n)) for n in range(1,21)]
    rows[17].update(capture=18.,display=0.)
    rows[18].update(capture=15.,display=4.)
    out = summary(rows)
    assert (out['tail_marker'],out['tail_sequence'])==(19,59)
    assert out['capture'][3]+out['display'][3]==out['feedback'][2]==19.
    assert out['capture'][2]+out['display'][2]>19.
