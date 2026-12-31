"""Windows sender-only benchmark. Uses generated RGB images, never captures a desktop.

Run a new python -B scripts/benchmark_send_memory.py --scene edit process per build,
then repeat for scroll, video and pause. Use the exact same script for both builds.
The worker pause scene is real-time. All other scenes use a deterministic logical
60 Hz input clock with immediate synthetic receipts. Frame costs include encoding
only. Bytes include wire framing and exclude transport. Process memory includes
fixtures. Use --verify in a separate replay to compare every visible YUV input
to the multi-threaded codec, whose VBV packet sizes can vary with scheduling.
"""
import argparse
import asyncio
from collections import Counter
from contextlib import contextmanager
import gc
import hashlib
import json
from pathlib import Path
import random
import statistics
import struct
import sys
import time
import weakref

# The root is the checkout containing this script, even with a different PYTHONPATH.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.office_delta import HEADER


def memory():
    import win32api
    import win32process
    counters = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
    # On supported Windows 10+ systems PagefileUsage is private commit. The
    # peak counters are process-lifetime maxima, not a sum over rounds.
    return dict(zip(('private_mib', 'working_mib', 'peak_private_mib', 'peak_working_mib'),
                    (round(counters[k] / (1 << 20), 3) for k in (
                        'PagefileUsage', 'WorkingSetSize', 'PeakPagefileUsage', 'PeakWorkingSetSize'))))


def document(size, offset=0, edit=0):
    width, height = size
    frame = Image.new('RGB', size, '#282830')
    pane = (152, 72, width - 152, height - 72)
    draw = ImageDraw.Draw(frame)
    for line in range(pane[1], pane[3], 12):
        n = (line - pane[1] + offset) // 12
        draw.rectangle((pane[0], line, pane[2]-1, line+11),
                       fill=(221+n % 23, 224+n % 27, 225+n % 29))
        for column in range(pane[0]+8, pane[2]-146, 151):
            length = 30 + (column * 41 + n * 53) % 115
            draw.rectangle((column, line+2, column+length, line+8), fill=(25, 61+n % 31, 83))
    if edit:
        draw.rectangle((353, 166, 450, 177), fill=(39, edit % 256, 120))
    return frame


def movie(size, index):
    # A texture moves at the same logical rate in all builds. Changes cover
    # every sample, but this is not a multi-megabyte random-data stress test.
    source = Image.frombytes('RGB', (240, 135), random.Random(index).randbytes(240 * 135 * 3))
    return source.resize(size, Image.Resampling.BILINEAR)


@contextmanager
def trace_video(enabled):
    """Checksum all visible codec input samples, excluding aligned row padding."""
    if not enabled:
        yield None
        return
    from windows.office_video import H264Encoder
    original = H264Encoder._encode
    digest = hashlib.sha256()

    def record(self, frame):
        for plane in frame.planes:
            plane_data = memoryview(plane)
            for row in range(plane.height):
                start = row * plane.line_size
                digest.update(plane_data[start:start + plane.width])
        return original(self, frame)

    H264Encoder._encode = record
    try:
        yield digest
    finally:
        H264Encoder._encode = original


def codec_run(args):
    size = (args.width, 1080)
    policy = AdaptivePolicy(pc_cadence=True)
    codec = AdaptiveEncoder(policy=policy, enable_video=True)
    codec.pc_cadence = codec.pc_tiles = codec.dict_tiles = True
    codec.configure_strategy('auto', 4096)
    digest = hashlib.sha256()
    kinds = Counter()
    wire = 0
    times = []
    cursor = (0, 0, False)
    result = {'start': memory()}

    def submit(frame, now):
        nonlocal wire
        if not args.mutable:
            frame._handy_frozen = True
        start = time.perf_counter_ns()
        packets = codec.encode(frame, cursor, now=now)
        elapsed_ms = (time.perf_counter_ns() - start) / 1e6
        if packets:
            kind, data = packets[-1]
            kinds[kind.decode()] += 1
            if kind == b'F' and HEADER.unpack_from(packets[0][1])[-2]:
                kinds['copy'] += 1
            size_bytes = sum(5 + len(body) for _, body in packets)
            wire += size_bytes
            for typ, body in packets:
                digest.update(struct.pack('!Ic', 1 + len(body), typ))
                digest.update(body)
            seq = struct.unpack_from('!I', data, 2)[0]
            policy.sent(seq, size_bytes, now=now, preview=kind == b'V', video=kind == b'H')
            policy.drained(size_bytes, .001)
            if not policy.ack(seq, now=now+.004):
                raise RuntimeError('Missing feedback')
        return elapsed_ms

    try:
        frame = document(size)
        result['preview_ms'] = round(submit(frame, 0), 3)
        if kinds['V'] != 1:
            raise RuntimeError('Missing preview')
        result['preview'] = memory()
        submit(frame, .45)
        if codec.lossy:
            raise RuntimeError('Expected exact office baseline')
        initial_bytes = wire
        with trace_video(args.verify and args.scene == 'video') as yuv:
            for i in range(1, args.frames + 1):
                if args.scene == 'video':
                    frame = movie(size, i)
                elif args.scene == 'edit':
                    frame = document(size, edit=i)
                else:
                    frame = document(size, offset=12*i)
                now = .5 + i / 60
                times.append(submit(frame, now))
            result['active'] = memory()
            result['active_wire_bytes'] = wire - initial_bytes
            cursor = (436, 279, True)
            result['cursor_ms'] = round(submit(frame, now + 1/60), 3)
            if yuv is not None:
                result['yuv_digest'] = yuv.hexdigest()
        if codec.cursor != cursor:
            raise RuntimeError('Cursor did not reach the target')
        result['cursor'] = memory()
        if args.scene == 'video' and not kinds['H']:
            raise RuntimeError('Synthetic scene did not enter video mode')
        if args.scene == 'scroll' and kinds['copy'] < args.frames-1:
            raise RuntimeError('Scroll copy lost')
        time.sleep(min(1.15, args.idle))
        submit(frame, now + 1.15)
        result['quiet'] = memory()
        time.sleep(max(0, args.idle - 1.15))
        submit(frame, now + 5)
        result['still'] = memory()
        last = frame.copy()
        last.putpixel((size[0]-1, size[1]-1), (1, 2, 3))
        submit(last, now + 5.1)
        if codec.previous.getpixel((size[0]-1, size[1]-1)) != (1, 2, 3):
            raise RuntimeError('Missing last edit')
        del frame, last
    finally:
        codec.close()
    result['closed'] = memory()
    hot = sorted(times[6:])
    result.update(median_ms=round(statistics.median(hot), 4), p95_ms=round(hot[int((len(hot)-1)*.95)], 4),
                  wire_bytes=wire, types=dict(kinds), digest=digest.hexdigest())
    return result


async def pause_run(args):
    from windows.office_server import _EncoderWorker
    size = (args.width, 1080)
    worker = _EncoderWorker(True, pc_tiles=True, dict_tiles=True)
    result = {'start': memory()}
    cursor = (19, 23, True)
    try:
        await worker.configure_strategy('auto', 4096)
        await worker.configure_video(True)
        frame = document(size)
        frame._handy_frozen = True
        old = weakref.ref(frame)
        first = await worker.encode(frame, cursor)
        sequence = struct.unpack_from('!I', first[-1][1], 2)[0]
        del frame, first
        result['active'] = memory()
        await worker.refresh(sequence)
        result['paused'] = memory()
        result['holds_old'] = old() is not None
        if args.idle:
            await asyncio.sleep(args.idle)
        result['paused_idle'] = memory()
        other = _EncoderWorker(True, pc_tiles=True, dict_tiles=True)
        try:
            await other.configure_strategy('auto', 4096)
            await other.encode(document(size, edit=17), cursor)
            result['other_active'] = memory()
        finally:
            other.close()
            other.thread.join(2)
        resumed = await worker.encode(document(size, edit=24), cursor)
        body = resumed[0][1]
        if not (body[1] & 1 and struct.unpack_from('!I', body, 2)[0] == (sequence+1) & 0xffffffff):
            raise RuntimeError('Resume did not establish a new independent picture')
        result['resumed'] = memory()
    finally:
        worker.close()
        worker.thread.join(2)
    if worker.thread.is_alive():
        raise RuntimeError('Worker still running')
    result['closed'] = memory()
    if args.idle:
        await asyncio.sleep(args.idle)
    result['closed_idle'] = memory()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', choices=('edit', 'scroll', 'video', 'pause'), required=True)
    parser.add_argument('--width', type=int, choices=(1661, 1920), default=1920)
    parser.add_argument('--rounds', type=int, choices=range(1, 11), default=3)
    parser.add_argument('--frames', type=int, choices=range(12, 241), default=120, metavar='12..240')
    parser.add_argument('--idle', type=int, choices=range(0, 11), default=5)
    parser.add_argument('--mutable', action='store_true', help='exercise defensive copy for mutable sources')
    parser.add_argument('--verify', action='store_true', help='trace YUV input; omit when measuring time')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('This benchmark needs Windows process memory counters')
    import windows.office_video  # load the same dependency before all timing samples
    rows = []
    for _ in range(args.rounds):
        gc.collect()
        rows.append(asyncio.run(pause_run(args)) if args.scene == 'pause' else codec_run(args))
    print(json.dumps({'options': vars(args), 'runs': rows}, sort_keys=True))


if __name__ == '__main__':
    main()
