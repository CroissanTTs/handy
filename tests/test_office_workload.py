"""Synthetic source and accounting checks. No OS capture, input, or networking."""
import json

import pytest
from PIL import ImageChops

from tests import office_workload_benchmark as w


def test_content_is_deterministic_and_motion_is_spatially_bounded():
    spec = w.Settings(size=(640, 360), window=(240, 134), fps=10, seconds=1, warmup=1)
    for scene in w.SCENES:
        source = w.Workload(spec, scene)
        a, p = source.frame(0)
        raw = a.tobytes()
        b, q = source.frame(7)
        fresh, pointer = w.Workload(spec, scene).frame(7)
        assert fresh.tobytes() == b.tobytes() and q == pointer and a.tobytes() == raw
        assert a.size == b.size == spec.size and a.mode == b.mode == 'RGB'
        assert getattr(a, '_handy_frozen', False)
        change = ImageChops.difference(a, b).getbbox()
        if scene in ('static', 'cursor'):
            assert change is None and (p != q) == (scene == 'cursor')
        else:
            assert change is not None
            x, y, r, bottom = change
            if scene == 'video-window':
                assert (r-x, bottom-y) == spec.window
            if scene == 'video-full':
                assert (r-x, bottom-y) == spec.size
            if scene == 'avatar':
                assert max(r-x, bottom-y) < 80
            if scene == 'coding':
                assert p != q


def test_sliding_peak_and_serial_pacing_include_overlapping_windows_and_budget():
    assert w.peak_second([1, 2, 9, 8, 3, 1], 3) == 20
    assert w.peak_second([0]*30, 30) == 0
    assert w.peak_second([100]*2, 10) == 1000
    pace = w.Pacer(256, 30)
    span, wait = pace.advance(0, (65536+32000,))
    assert wait == pytest.approx(1, abs=1e-6) and span == pytest.approx(wait)
    span, wait = pace.advance(.050, ())
    assert span == pytest.approx(.050) and wait == 0


def test_serial_budget_counts_only_released_bytes_before_cutoff():
    pace = w.Pacer(256, 30)
    span, wait = pace.advance(0, (65536+64000,), deadline=1)
    assert span == pytest.approx(2) and wait == pytest.approx(2)
    assert 65536 <= pace.released_bytes <= 65536+32000
    assert pace.blocked_peak_bytes == 64005  # First fragment includes the five framing bytes.


def test_dictionary_tiles_selected_for_v4_only_and_accounted_from_packets():
    spec = w.Settings(size=(640, 360), window=(240, 134), fps=10, seconds=1, warmup=1)
    for target in w.TARGETS:
        encoder = w._encoder(spec, target, 'auto')
        try:
            assert encoder.mobile_tiles == (target == 'mobile_tiles')
            assert encoder.dict_tiles == (target in ('mobile_tiles', 'pc_dict'))
            assert encoder.pc_tiles == (target in ('pc_tiles', 'pc_dict'))
        finally:
            encoder.close()
    body = (w.HEADER.pack(1, 2, 5, 640, 360, 0, 0, 0, 1, 3)
            + w.COPY.pack(0, 2, 0, 0, 640, 350)
            + w.PATCH.pack(1, 1, 4, 4, 1, 3) + b'png'
            + w.PATCH.pack(5, 1, 4, 4, 2 | (1 << 16), 4) + b'dict'
            + w.PATCH.pack(9, 1, 4, 4, 2, 0))
    assert w.tile_counts(body) == dict(copies=1, references=1, pngs=1, png_bytes=3, packed=1, packed_bytes=4)


def test_pc_dictionary_is_opt_in_and_uses_the_same_synthetic_workload(tmp_path):
    dest = tmp_path/'pc.json'
    args = ['--size', '640x360', '--window', '160x90', '--seconds', '1', '--warmup', '1',
            '--fps', '10', '--scenes', 'coding', '--output', str(dest)]
    w.main(args)
    original = json.loads(dest.read_text(encoding='utf-8'))
    assert [v['target'] for v in original['results']] == ['mobile_tiles', 'pc_tiles']
    legacy = original['results'][1]
    assert not legacy['dict_tiles_requested'] and not legacy['steady']['tiles']['packed']
    assert legacy['steady']['tiles']['pngs'] > 0
    w.main(args + ['--targets', 'pc_dict'])
    report = json.loads(dest.read_text(encoding='utf-8'))
    assert report['settings'] == original['settings']
    current, = report['results']
    assert current['target'] == 'pc_dict' and current['dict_tiles_requested']
    assert current['steady']['tiles']['packed'] > 0
    assert current['steady']['exact_fraction'] == legacy['steady']['exact_fraction'] == 1
    assert current['steady']['emitted_frames'] == legacy['steady']['emitted_frames']


@pytest.mark.parametrize('target', ['pc_tiles', 'mobile_tiles', 'pc_dict'])
def test_quiet_and_cursor_control_consume_no_steady_pixel_payload(target):
    spec = w.Settings(size=(480, 270), window=(160, 90), fps=10, seconds=1, warmup=1)
    for scene in ('static', 'cursor'):
        result = w.measure(spec, scene, target, 'auto')
        assert result['target'] == target and result['strategy'] == 'auto'
        first, warmup, steady = [result[k] for k in ('first', 'warmup', 'steady')]
        assert first['samples'] == 1 and first['codec_frames'] == {'jpeg': 1}
        assert first['payload_bytes'] > 0 and warmup['payload_bytes'] > 0
        assert steady['samples'] == 10 and steady['pixel_frames'] == 0
        expected = 10 if scene == 'cursor' else 0
        assert steady['cursor_frames'] == expected and steady['emitted_fps'] == expected
        assert steady['payload_bytes'] == expected * w.HEADER.size
        assert steady['framed_bytes'] == expected * (w.HEADER.size + 5)
        assert steady['payload_kB_s'] == steady['payload_bytes']/1000
        assert steady['payload_kbps'] == steady['payload_bytes']/125
        assert 0 <= steady['mean_encode_ms'] <= steady['max_encode_ms']
        assert 0 <= steady['p95_encode_ms'] <= steady['max_encode_ms']
        assert steady['paced_fps'] <= spec.fps and not result['video_failed']


def test_screen_edits_are_exact_after_startup_and_scroll_uses_verified_copies():
    spec = w.Settings(size=(640, 360), window=(240, 134), fps=10, seconds=1, warmup=1)
    for scene in ('typing', 'coding', 'scroll'):
        result = w.measure(spec, scene, 'mobile_tiles', 'office')
        data = result['steady']
        assert data['codec_frames'] == {'png': data['pixel_frames'] + data['cursor_frames']}
        assert data['pixel_frames'] > 0 and not result['lossy_end']
        assert data['exact_fraction'] == 1
        assert 0 < result['first_exact_source_ms'] <= 1000 and result['first_exact_paced_ms'] > 0
        if scene == 'scroll':
            assert data['copied_frames'] > 0
        if scene == 'coding':
            assert data['emitted_fps'] == spec.fps


def test_mobile_auto_opening_during_large_scroll_establishes_copyable_canvas():
    # Start scrolling immediately after preview, before the first exact base.
    # A perpetual progressive repair can look cheap per packet yet never catch up.
    spec = w.Settings(size=(1280, 720), window=(320, 180), fps=10, seconds=1, warmup=1)
    result = w.measure(spec, 'scroll', 'mobile_tiles', 'auto')
    steady = result['steady']
    assert steady['exact_fraction'] == 1
    assert steady['copied_frames'] == steady['samples']
    assert steady['payload_kbps'] < spec.rate_kbps


@pytest.mark.parametrize('target', ['pc_tiles', 'mobile_tiles', 'pc_dict'])
def test_large_lossless_batch_counts_one_frame_and_all_packet_headers(target):
    spec = w.Settings(size=(640, 360), window=(240, 134), fps=3, seconds=1, warmup=1, rate_kbps=1024)
    result = w.measure(spec, 'video-full', target, 'office')
    data = result['steady']
    assert data['packets'] > data['emitted_frames'] == data['pixel_frames'] == 3
    assert data['codec_frames'] == {'png': 3}
    assert data['framed_bytes'] == data['payload_bytes'] + 5 * data['packets']
    assert data['budget_wait_ms'] > 0 and 0 < data['paced_fps'] < data['emitted_fps']
    assert data['max_budget_wait_ms'] > 0 and data['paced_overruns'] == 3
    assert data['paced_payload_kB_s'] < data['payload_kB_s']
    onset = result['video_first_second']
    assert onset['samples'] == 1 and onset['completed_frames'] == 0
    assert onset['submitted_bytes'] == onset['released_bytes'] + onset['pending_at_end_bytes']
    assert 0 < onset['pending_at_end_bytes'] <= onset['blocked_peak_bytes'] <= onset['max_frame_bytes']
    assert onset['max_budget_wait_ms'] > 1000


def test_mobile_auto_motion_reports_actual_h264_payload_when_available():
    av = pytest.importorskip('av')
    if 'libx264' not in av.codecs_available:
        pytest.skip('PyAV lacks the CPU H.264 encoder')
    spec = w.Settings(size=(640, 360), window=(240, 134), fps=10, seconds=1, warmup=1, rate_kbps=1024)
    result = w.measure(spec, 'video-full', 'mobile_tiles', 'auto')
    data = result['steady']
    assert not result['video_failed'] and data['codec_frames'] == {'h264': 10}
    assert data['pixel_frames'] == 10 and data['payload_bytes'] > 0
    assert data['exact_fraction'] == 0


def test_cli_keeps_network_reference_separate_from_model_and_payload(tmp_path):
    dest = tmp_path/'synthetic.json'
    w.main(['--size', '480x270', '--window', '160x90', '--seconds', '1', '--warmup', '1',
            '--fps', '8', '--scenes', 'static,coding', '--targets', 'pc_tiles',
            '--strategies', 'office,auto', '--reference-rtt-ms', '4', '--output', str(dest)])
    result = json.loads(dest.read_text(encoding='utf-8'))
    assert result['settings']['reference_rtt_ms'] == 4
    assert result['settings']['feedback_ms'] == 0
    assert 'avatar' in result['workloads']['coding']
    assert len(result['results']) == 4
    assert result['source_sha256']['office_adaptive.py']
    for item in result['results']:
        assert item['steady']['samples'] == 8
        assert 'latency_ms' not in item['steady']
    with pytest.raises(SystemExit):
        w.main(['--size', '0x270'])
    with pytest.raises(SystemExit):
        w.main(['--targets', 'other'])


def test_vbv_experiment_overrides_only_normal_video_and_checks_decoded_pixels():
    av = pytest.importorskip('av')
    if 'libx264' not in av.codecs_available:
        pytest.skip('PyAV lacks the CPU H.264 encoder')
    from tests import office_vbv_benchmark as vbv
    from windows import office_video

    params = 'annexb=1:threads=4:vbv-maxrate=4000:vbv-bufsize=480:vbv-init=0.90'
    assert vbv.parameters(params, 4000000, 0) == 'annexb=1:threads=4'
    assert vbv.parameters(params, 2000000, 320).endswith('vbv-maxrate=2000:vbv-bufsize=160:vbv-init=0.9')
    slow = 'annexb=1:vbv-maxrate=500:vbv-bufsize=192:vbv-init=0.85'
    assert vbv.parameters(slow, 500000, 0) == slow
    spec = w.Settings(size=(640, 360), window=(320, 180), fps=10, seconds=1, warmup=1, rate_kbps=1024)
    before = office_video.av
    result = vbv.measure(spec, 'video-full', 480)
    assert office_video.av is before
    assert result['steady']['samples'] == 10
    assert result['steady']['roi']['psnr_db'] == result['steady']['desktop']['psnr_db'] > 0
    assert result['steady']['payload_kB_s'] > 0
    assert all((5 in row['nals']) == row['idr'] for row in result['frames'])
