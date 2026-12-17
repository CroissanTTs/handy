"""Synthetic PC timing trials. The released sender remains unchanged."""
from contextlib import ExitStack
import struct
from types import SimpleNamespace

import pytest

from tests.pc_display_phase import Phase, display_trial, optional_hint, supports_trial


def fill(phase, values, start=1.0, number=0):
    for i, value in enumerate(values):
        now = start + i / 60
        phase.queued(number+i, now)
        phase.retire(number+i, value, now+.009, healthy=True)
    return now+.010


def test_sample_window_spans_the_wrap_without_treating_opposite_edges_as_8ms():
    phase = Phase()
    now = fill(phase, [16650, 100] * 8)
    assert phase.delay(now) == 0
    now = fill(phase, [3500, 3900] * 8, start=2.)
    assert phase.delay(now) == 0
    now = fill(phase, [1800, 11000] * 8, start=3.)
    assert phase.delay(now) == 0


def test_shifts_require_fresh_steady_samples_and_have_a_rolling_budget():
    phase = Phase()
    now = fill(phase, [12500] * 15)
    assert phase.delay(now) == 0
    phase.queued(15, now)
    phase.retire(15, 12500, now+.008, healthy=True)
    assert phase.delay(now+.01) == 4000
    assert phase.delay(now+.011) == 0
    for i, expected in enumerate((4000, 4000, 0, 4000), 1):
        phase.reset()  # IDRs must not grant more time credit.
        now = fill(phase, [13000] * 16, start=1.+i*.27)
        assert phase.delay(now) == expected


@pytest.mark.parametrize('bad', [True, False, None, 1.0, -1, 16667, '6600', [], {}])
def test_invalid_refresh_samples_do_not_count_or_rebind_to_a_mismatched_ack(bad):
    phase = Phase()
    now = fill(phase, [10800] * 15)
    phase.queued(15, now)
    phase.retire(15, bad, now+.003, healthy=True)
    phase.retire(15, 12000, now+.004, healthy=True)
    assert phase.delay(now+.006) == 0


def test_only_the_named_outstanding_picture_contributes_after_cumulative_ack_and_wrap():
    phase = Phase()
    now = fill(phase, [10700] * 13)
    for seq in (0xffffffff, 0, 1):
        phase.queued(seq, now)
    for seq in (0, 0xffffffff, 0, 1):
        phase.retire(seq, 10700, now+.006, healthy=True)
    assert phase.delay(now+.007) == 0
    phase.queued(2, now+.008)
    phase.retire(2, 10700, now+.014, healthy=True)
    assert phase.delay(now+.016) == 4000


def test_backpressure_pause_and_late_samples_discard_the_proposal():
    for blocked in ('stale', 'pressure', 'late', 'tiles'):
        phase = Phase()
        now = fill(phase, [9000]*16)
        phase.queued(16, now)
        if blocked == 'tiles':
            phase.reset()
        elif blocked == 'stale':
            now += .2
        else:
            now += .1 if blocked == 'late' else .01
            phase.retire(16, 9000, now, healthy=blocked != 'pressure')
        assert phase.delay(now) == 0


def test_unknown_ack_shapes_and_unnegotiated_hints_remain_strict():
    ack = {'type': 'ack', 'sequence': 3, 'refresh_us': 0}
    assert optional_hint(ack, announced=True) == ({'type': 'ack', 'sequence': 3}, 0)
    assert optional_hint(ack, announced=False) == (ack, None)
    for invalid in ({**ack, 'other': 9}, {**ack, 'type': 'config'}, {'type': 'ack', 'refresh_us': 1}):
        assert optional_hint(invalid, announced=True) == (invalid, None)
    for edge in (0, 16666):
        phase = Phase()
        fill(phase, [edge])
        assert list(phase.samples) == [edge]


def test_requires_pc_primary_display_dict_v4_video_and_60_hz():
    encoder = SimpleNamespace(pc_cadence=True)
    view = SimpleNamespace(pc_lease=object(), split_control=False, mobile_60=False,
                           config=dict(display=True, role='display', video=True, strategy='auto', rate_kbps=4096))
    assert supports_trial(view, encoder, 60)
    for key, bad in (('pc_lease', None), ('split_control', None), ('mobile_60', True)):
        assert not supports_trial(SimpleNamespace(**{**vars(view), key: bad}), encoder, 60)
    for key, bad in (('display', False), ('role', 'controller'), ('video', False), ('strategy', 'office')):
        assert not supports_trial(SimpleNamespace(**{**vars(view), 'config': {**view.config, key: bad}}), encoder, 60)
    assert not supports_trial(view, SimpleNamespace(pc_cadence=False), 60)
    assert not supports_trial(view, encoder, 30)
    with pytest.raises(ValueError):
        with display_trial(SimpleNamespace(host='0.0.0.0'), enabled=True):
            pytest.fail('must not install the test on a non-loopback receiver')

def test_small_phase_change_persists_without_delaying_an_inactive_capture():
    from tests.pc_display_phase import Trial

    trial = Trial()
    now = fill(trial.phase, [8200] * 16)
    first = trial.target(now+.003, now, eligible=True)
    assert first == pytest.approx(now+.007)
    assert trial.target(now+.003+1/60, now+.012, eligible=True) == pytest.approx(first+1/60)
    assert trial.target(now+.036, now+.028, eligible=False) == now+.036
    assert trial.target(now+.040, now+.043, eligible=True) == now+.040


def test_model_uses_latest_frame_in_period_and_counts_long_empty_edges():
    from tests.pc_display_phase_probe import gaps, tick

    assert tick(2., 2.) == (2.+1/60, 16666)
    assert tick(2.002, 2.)[0] == tick(2.014, 2.)[0]
    assert tick(2.017, 2.)[0] > tick(2.014, 2.)[0]
    assert gaps([], 2., 18.) == 16000
    assert gaps([2.1, 2.5, 3.7], 2., 3.) == 500


@pytest.mark.parametrize(('mode', 'view_only'), [('off', False), ('silent', True), ('on', True)])
def test_synthetic_pc_roundtrip_with_old_and_opt_in_sinks(mode, view_only):
    from tests.pc_display_phase_probe import run

    report = run(phase=mode, view_only=view_only, start=.2, end=1.5)
    assert report['config']['device_kind'] == 'ipad'
    assert report['side'] is (not view_only)
    assert report['video_errors'] == 0
    assert report['decoded_s'] > 0 and report['modeled_changes_s'] > 0
    assert len(report['sampled_h1_rgb_mae']) == 3
    assert report['first_send_decode_tick_ms'].keys() >= {'V', 'H'}
    if mode == 'on':
        assert report['hints'] > 0
    else:
        assert report['hints'] == report['adjustments'] == 0

@pytest.mark.parametrize('case', ['legacy', 'extra', 'wrong_sequence', 'boolean_sequence', 'bad_hint'])
def test_real_pc_stream_keeps_the_original_ack_validation(tmp_path, monkeypatch, case):
    from tests.pc_display_phase_probe import Host, channels, path

    profiles = path.server.device_profiles
    monkeypatch.setattr(profiles, 'warm_up', lambda: None)
    monkeypatch.setattr(profiles, 'local_kind', lambda: 'tower')
    monkeypatch.setattr(profiles, 'remember', lambda *a, **kw: None)
    host = Host(tmp_path, None)
    pin = path.credentials(tmp_path, host, False, True)
    enabled = case != 'legacy'
    with display_trial(host, enabled=enabled) as trial:
        try:
            host.start()
            with ExitStack() as stack:
                (sock,), count = channels(host, tmp_path, pin, True, stack)
                assert count == int(enabled)
                submitted = 0
                for _ in range(100):
                    kind, body = path.receive(sock)
                    if kind == b'J':
                        if body['type'] == 'error':
                            assert case != 'bad_hint' and submitted == 1 and body['code'] == -1
                            return
                        if body['type'] == 'ping':
                            path.send(sock, {'type': 'pong', **{k: body[k] for k in ('probe', 'fence') if k in body}})
                        continue
                    if kind not in path.MEDIA or not (body[1] & 2):
                        continue
                    ack = dict(type='ack', sequence=struct.unpack_from('!I', body, 2)[0])
                    if kind == b'H':
                        if submitted and case != 'bad_hint':
                            continue
                        ack['refresh_us'] = 5100
                        if case == 'extra':
                            ack['extra'] = 1
                        elif case == 'wrong_sequence':
                            ack['sequence'] += 1000
                        elif case == 'boolean_sequence':
                            ack['sequence'] = True
                        elif case == 'bad_hint':
                            ack['refresh_us'] = 'invalid'
                            if submitted == 8:
                                assert trial.hints > 0 and trial.phase.valid == 0
                                return
                        submitted += 1
                    path.send(sock, ack)
                pytest.fail('No ACK verdict')
        finally:
            host.stop()
