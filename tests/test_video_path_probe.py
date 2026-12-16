"""Boundary checks for the local, synthetic Windows video comparison."""
import json
import struct

import pytest

from tests.video_path_probe import Trace, peak_bytes, run


def picture(tag, seq, last=True, payload=20):
    flags = 2 if last else 0
    return tag, struct.pack("!BBIHH", 1, flags, seq, 1920, 1080).ljust(payload, b'_')


def test_peak_is_sliding_and_interval_is_half_open():
    packets = [(1.5, 99), (2, 6), (2.8, 9), (3.2, 10), (3.8, 1), (4, 100)]
    assert peak_bytes(packets, 2, 4) == 19
    assert peak_bytes([(3, 5), (2, 5)], 2, 4) == 5
    assert peak_bytes([], 2, 4) == 0


def test_startup_timestamps_are_relative_to_the_first_complete_picture():
    trace = Trace()
    trace.reader_start = 9.5
    trace.written(10, *picture(b'F', 2, False))
    trace.written(10.1, *picture(b'F', 2))
    trace.written(10.2, *picture(b'F', 3, payload=19))
    trace.written(10.3, *picture(b'H', 4))
    trace.sent(10.08, 2, 50)
    trace.ack(10.132, 2)
    trace.encodes = [(9.9, 13, 2, 'first_frame'), (10.29, 21, 1, 'motion_cost')]
    assert trace.startup() == dict(first='F1', next='H1', second_ms=200, first_ack_ms=32,
                                   first_h1_ms=200, first_h1_encode_ms=21, reader_ready_ms=-600)
    trace.packets.pop()
    assert trace.startup()['second_ms'] is None
    assert trace.startup()['first_h1_encode_ms'] is None
    assert Trace().startup() is None


def test_segments_and_receipts_are_not_presentations():
    trace = Trace()
    trace.written(10, *picture(b'V', 1))
    trace.written(12, *picture(b'F', 2, False))
    trace.written(12.75, *picture(b'F', 2, payload=19))
    trace.written(13, *picture(b'F', 3, payload=19))  # cursor only
    trace.written(13.5, *picture(b'H', 4))
    trace.written(14, *picture(b'H', 5))
    trace.sent(12.74, 2, 49)
    trace.sent(12.99, 3, 24)
    trace.ack(13.01, 3)
    trace.ack(13.02, 3)
    trace.waited('budget_wait', 12.3, .8)
    trace.waited('budget_wait', 14.5, .8)
    trace.delivered = [(11, 10000), (12, 100), (13.999, 200), (14, 500)]
    report = trace.window(2, 4)
    assert report['F1'] == dict(packets=3, bytes=73, pictures=1)
    assert report['H1'] == dict(packets=1, bytes=25, pictures=1)
    assert report['pictures_s'] == 1
    assert report['longest_gap_ms'] == 750
    assert report['acks_s'] == .5 and report['ack_ms'] == [20, 20]
    assert report['inflight_peak'] == [2, 73]
    assert report['tls_down_B_s'] == 150
    assert report['budget_wait_ms'] == 600
    assert report['first_gap_250ms_s'] == 0
    assert trace.window(2.8, 3.2)['longest_gap_ms'] == 400
    with pytest.raises(ValueError):
        trace.window(5, 4)


@pytest.mark.parametrize("route", ["pc-auto", "mobile-auto"])
def test_only_temporary_synthetic_loopback_and_anonymous_measurements(route):
    result = run(route, end=.8, start=.1)
    assert result['alpn'] in ('handy-pc-tiles-v1', 'handy-mobile-60-v1')
    assert result['screen'] == [1920, 1080]
    assert result['config']['strategy'] == 'auto'
    assert result['config']['video'] and not result['config']['adapt']
    assert result['config']['input'] and result['config']['tile_codec'] == 'dict-v1'
    assert ('timing' in result['config']) == route.startswith('mobile')
    assert result['warmup_and_run']['acks_s'] > 0
    assert result['warmup_and_run']['pictures_s'] > 0
    assert result['stable']['tls_down_B_s'] > 0
    assert not set(('cert', 'key', 'peer', 'nonce', 'device_kind')) & result.keys()
    assert '127.0.0.1' not in json.dumps(result)


@pytest.mark.parametrize('legacy', [True, False])
def test_pc_view_only_with_and_without_tiles_stays_on_h1(legacy):
    result = run('pc-auto', start=.2, end=1.6, view_only=True, legacy_pc=legacy)
    assert result['alpn'] == ('handy-pc-v4' if legacy else 'handy-pc-tiles-v1')
    assert not result['config']['input'] and not result['side']
    assert ('tile_codec' in result['config']) != legacy
    assert result['pc_cadence'] != legacy
    assert result['warmup_and_run']['H1']['pictures'] > 0
    assert result['startup']['reader_ready_ms'] is not None
    assert result['startup']['first_h1_ms'] >= 0
    assert result['startup']['first_h1_encode_ms'] >= 0
    assert not any(tag in result['warmup_and_run'] for tag in ('H2', 'H3', 'H4', 'V2'))


def test_synthetic_tablet_appearance_does_not_change_the_pc_contract():
    result = run('pc-auto', start=.2, end=1.6, pc_hints=True)
    assert result['alpn'] == 'handy-pc-tiles-hints-v1'
    assert result['config']['device_kind'] == 'ipad'
    assert 'timing' not in result['config'] and 'video_scale' not in result['config']
    assert result['pc_cadence'] and result['side']
    assert result['warmup_and_run']['avc_nominal']
    assert result['stable']['drain_per_picture_ms'][0] is not None
    assert result['stable']['budget_per_picture_ms'][0] is not None
