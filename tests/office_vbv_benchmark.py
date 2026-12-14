"""Compare CPU x264 video buffering and RGB PSNR on generated frames.

Run python -m tests.office_vbv_benchmark --output vbv.json from the source root.
The optional overrides apply only to this single-process benchmark.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
import time
from types import SimpleNamespace
from unittest.mock import patch

import av
from PIL import ImageChops

from tests import office_workload_benchmark as bench
from windows import office_video
from windows.office_adaptive import VIDEO_HEADER

NAL_HEADER = re.compile(rb'\x00\x00\x01(.)', re.S)
SCENES = ('video-window', 'video-full')


def parameters(original, bitrate, buffer):
    """Keep the congested route unchanged. Zero reproduces uncapped normal video."""
    if 'vbv-init=0.85' in original.split(':'):
        return original
    parts = [item for item in original.split(':') if not item.startswith('vbv-')]
    if buffer:
        kbps = bitrate//1000
        size = max(1, round(buffer*kbps/4000))
        parts.extend((f'vbv-maxrate={kbps}', f'vbv-bufsize={size}', 'vbv-init=0.9'))
    return ':'.join(parts)


class _TestCodec:
    """Forward original PyAV operations, changing only parameters at encoder open."""

    def __init__(self, codec, buffer):
        object.__setattr__(self, '_codec', codec)
        object.__setattr__(self, '_buffer', buffer)

    def __getattr__(self, key):
        return getattr(self._codec, key)

    def __setattr__(self, key, value):
        setattr(self._codec, key, value)

    def open(self):
        options = self._codec.options
        arg = parameters(options['x264-params'], self.bit_rate, self._buffer)
        self._codec.options = {**options, 'x264-params': arg}
        self._codec.open()


@contextmanager
def _override(buffer):
    if buffer is None:
        yield
        return

    def create(*args):
        return _TestCodec(av.CodecContext.create(*args), buffer)

    # Leave av and the independent CPU decoder untouched. The patch is scoped
    # to the private import used by the production encoder and always restored.
    proxy = SimpleNamespace(CodecContext=SimpleNamespace(create=create), video=av.video, VideoFrame=av.VideoFrame)
    with patch.object(office_video, 'av', proxy):
        yield


def _percentile(values, p):
    return sorted(values)[math.ceil(len(values)*p)-1]


def _squared_error(diff):
    return sum((i % 256)**2*count for i, count in enumerate(diff.histogram()))


def _psnr(error, components):
    return 10*math.log10(255**2*components/error) if error else math.inf


def _quality(rows, key, components):
    # Pool the errors before taking the logarithm. P5 uses individual frames.
    values = [_psnr(row[key], components) for row in rows]
    pooled = _psnr(sum(row[key] for row in rows), components*len(rows))
    return {'psnr_db': pooled, 'p5_psnr_db': _percentile(values, .05), 'min_psnr_db': min(values)}


def _summary(rows, spec, roi):
    n = len(rows)
    if n != spec.fps*spec.seconds:
        raise ValueError('steady state did not produce one H.264 access unit per sample')
    idrs = [r for r in rows if r['idr']]
    sizes = [r['payload_bytes'] for r in rows]
    spans = [r['paced_span_ms'] for r in rows]
    enc = [r['encode_ms'] for r in rows]
    waits = [r['wait_ms'] for r in rows]
    components = math.prod(spec.size)*3
    region = math.prod(roi)*3
    return {
        'samples': n, 'idr_count': len(idrs),
        'max_idr_bytes': max((r['payload_bytes'] for r in idrs), default=0),
        'max_frame_bytes': max(sizes), 'p95_frame_bytes': _percentile(sizes, .95),
        'payload_kB_s': sum(sizes)/(spec.seconds*1000),
        'peak_1s_kB_s': bench.peak_second(sizes, spec.fps)/1000,
        'paced_fps': n*1000/sum(spans), 'paced_kB_s': sum(sizes)/sum(spans),
        'mean_encode_ms': sum(enc)/n, 'p95_encode_ms': _percentile(enc, .95), 'max_encode_ms': max(enc),
        'p95_decode_ms': _percentile([r['decode_ms'] for r in rows], .95),
        'max_wait_ms': max(waits), 'total_wait_ms': sum(waits), 'p95_wait_ms': _percentile(waits, .95),
        'max_blocked_bytes': max(r['blocked_bytes'] for r in rows), 'max_span_ms': max(spans),
        'paced_overruns': sum(e+w > 1000/spec.fps for e, w in zip(enc, waits)),
        'roi': _quality(rows, 'roi_error', region),
        'desktop': _quality(rows, 'rgb_error', components),
        'outside': _quality(rows, 'outside_error', components-region) if components != region else None,
        'idr_roi': _quality(idrs, 'roi_error', region) if idrs else None,
    }


def _measure(spec, scene, encoder):
    decoder = av.CodecContext.create('h264', 'r')
    decoder.thread_count = 2
    decoder.thread_type = 'SLICE'
    pacer = bench.Pacer(spec.rate_kbps, spec.fps)
    workload = bench.Workload(spec, scene)
    width, height = spec.size
    sw, sh = spec.window if scene == 'video-window' else spec.size
    x, y = (width-sw)*2//3, (height-sh)//2
    rows = []
    for i in range(1+(spec.warmup+spec.seconds)*spec.fps):
        image, cursor = workload.frame(i)
        now = i/spec.fps
        start = time.perf_counter_ns()
        frames = encoder.encode(image, cursor, now=now)
        elapsed = (time.perf_counter_ns()-start)/1e9
        span, wait = pacer.advance(elapsed, [len(body) for _, body in frames])
        if not frames:
            continue
        bench._feedback(encoder, frames, now, wait, spec.feedback_ms)
        kind, body = frames[0]
        if kind != b'H':
            continue
        if len(frames) != 1 or body[0] != 1:
            raise ValueError('expected a native-resolution H.264 access unit')
        data = body[VIDEO_HEADER.size:]
        nals = sorted({group[0] & 31 for group in NAL_HEADER.findall(data)})
        start = time.perf_counter_ns()
        pictures = decoder.decode(av.Packet(data))
        decode_ms = (time.perf_counter_ns()-start)/1e6
        if len(pictures) != 1 or pictures[0].is_corrupt:
            raise ValueError('missing or corrupt decoder output')
        diff = ImageChops.difference(image, pictures[0].to_image())
        error = _squared_error(diff)
        roi_error = error if scene == 'video-full' else _squared_error(diff.crop((x, y, x+sw, y+sh)))
        rows.append({
            'index': i, 'time_s': now, 'nals': nals, 'idr': 5 in nals, 'bitrate_bps': encoder.video_parameters[2],
            'payload_bytes': len(body), 'wait_ms': wait*1000, 'blocked_bytes': pacer.blocked_peak_bytes,
            'encode_ms': elapsed*1000, 'decode_ms': decode_ms, 'paced_span_ms': span*1000,
            'rgb_error': error, 'roi_error': roi_error, 'outside_error': error-roi_error,
        })
    if encoder.video_failed or not rows or decoder.decode(None):
        raise ValueError('failed video or delayed decoder frames')
    steady = [r for r in rows if r['index'] > spec.warmup*spec.fps]
    return {'scene': scene, 'steady_rates': sorted({r['bitrate_bps'] for r in steady}),
            'steady': _summary(steady, spec, (sw, sh)), 'frames': rows}


def measure(spec, scene, buffer=None):
    with _override(buffer):
        encoder = bench._encoder(spec, 'mobile_tiles', 'auto')
        try:
            result = _measure(spec, scene, encoder)
            result['buffer_at_4mbps_kbit'] = buffer if buffer is not None else 'production'
            return result
        finally:
            encoder.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--buffers', type=bench._choices(('production', '0', '320', '480', '512', '640')),
                        default='production,0,320,480,512,640', help='comma-separated kbit at 4 Mbps')
    parser.add_argument('--scenes', type=bench._choices(SCENES), default=SCENES)
    parser.add_argument('--rate-kbps', type=int, choices=(1024, 2048, 4096), default=4096)
    parser.add_argument('--seconds', type=int, default=5)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        spec = bench.Settings(rate_kbps=args.rate_kbps, seconds=args.seconds)
    except ValueError as exc:
        parser.error(str(exc))
    report = bench._metadata(spec)
    report['analysis_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report['notes'] = [
        'Synthetic 1080p mobile auto. Only normal H.264 buffer settings change. Zero disables normal VBV.',
        'Steady metrics omit preview and warmup. Frame list includes every H.264 access unit, including warmup.',
        'ROI is the video rectangle. PSNR pools RGB squared errors. NAL type 5 identifies IDR.',
        'Pacing replays the media budget and encoding only. Decimal kB excludes framing, control and TLS.',
    ]
    for setting in args.buffers:
        for scene in args.scenes:
            result = measure(spec, scene, None if setting == 'production' else int(setting))
            report['results'].append(result)
            m = result['steady']
            print(f"{setting} {scene} {m['payload_kB_s']:.1f} kB/s, IDR {m['max_idr_bytes']} B, "
                  f"p95 encode {m['p95_encode_ms']:.1f} ms, max wait {m['max_wait_ms']:.1f} ms, "
                  f"{m['paced_fps']:.2f} fps, ROI PSNR {m['roi']['psnr_db']:.2f} dB", flush=True)
            if args.output:
                args.output.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
