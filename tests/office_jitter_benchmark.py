"""Synthetic changing code after a movie. No desktop, account, network or wall-clock sleep."""
import argparse
from collections import Counter, deque
import json
import math

from PIL import ImageChops, ImageFilter, ImageStat
import av

from tests.office_workload_benchmark import Workload, Settings
from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER


def error_on_glyphs(reference, decoded):
    # A line-rich, stationary portion of the editor. Compare luma at edges
    # separately from the very large areas of flat background.
    size = reference.size
    box = (size[0]//4, size[1]//10, size[0]*3//4, size[1]//3)
    ref = reference.crop(box).convert('L')
    mask = ref.filter(ImageFilter.FIND_EDGES).point(lambda n: 255 if n >= 50 else 0)
    diff = ImageChops.difference(ref, decoded.crop(box).convert('L'))
    return round(ImageStat.Stat(diff, mask=mask).mean[0], 3)


def replay(duration=30, *, bandwidth=1600, movie=5, size=(1680, 1050), route=500, live_cursor=True):
    """Seconds of source time including a delayed preview, with variable ordered ACKs."""
    spec = Settings(size=size, window=(min(640, size[0]), min(360, size[1])))
    desk, film = Workload(spec, 'coding'), Workload(spec, 'video-full')
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.dict_tiles = True
    encoder.configure_strategy('auto', 4096)
    policy = encoder.policy
    clocks = deque()
    first_delay = 5.5
    start = first_delay + movie
    end = start + duration
    next_sample = free = now = previous = 0
    total = late_bytes = late = 0
    early = Counter()
    kinds, blurry = Counter(), []
    activated = False
    restored = None
    last = 0
    worst_gap = 0
    peak_in_flight = 0
    decoder = None
    while now < end:
        while clocks and clocks[0][0] <= now:
            at, seq = clocks.popleft()
            assert policy.ack(seq, now=at)
        if now + 1e-6 < next_sample:
            now = min(next_sample, clocks[0][0] if clocks else end)
            continue
        if not policy.can_capture(now, video=activated, route_ms=route, measuring=True):
            assert clocks
            now = max(now+.001, clocks[0][0])
            continue
        if now > 0 and now < first_delay and policy.preview_pending():
            # Hold the initial scene until the rendered-preview callback.
            now = clocks[0][0]
            continue
        frame_number = max(0, round((now - first_delay)*30))
        scene = film if now < start else desk
        pixels, cursor = scene.frame(frame_number)
        if not live_cursor:
            cursor = (4, 4, True)
        packets = encoder.encode(pixels, cursor, now)
        next_sample = now + 1 / policy.settings()[0]
        if packets:
            kind, payload = packets[-1]
            n = sum(len(body)+5 for _, body in packets)
            free = max(now, free) + n*8/(bandwidth*1000)
            jitter = .72 + .48*math.sin(now*2.62) + .21*math.sin(now*4.85)
            ack = first_delay if not total else max(previous+.001, free+route/1000+jitter)
            previous = ack
            activated = kind == b'H'
            if activated:
                if payload[1] & 1:
                    decoder = av.CodecContext.create('h264', 'r')
                [decoded] = decoder.decode(av.Packet(payload[VIDEO_HEADER.size:]))
                if now >= start and len(blurry) < 5:
                    blurry.append(error_on_glyphs(pixels, decoded.to_image()))
            policy.sent(encoder.sequence, n, now, preview=kind==b'V', video=activated)
            policy.drained(n, .001)
            clocks.append((ack, encoder.sequence))
            total += n
            if now >= start:
                kinds[kind.decode()] += 1
                if not encoder.lossy and restored is None:
                    restored = round(now-start, 3)
                if now >= start+duration/2:
                    late += 1
                    late_bytes += n
                    if last:
                        worst_gap = max(worst_gap, now-last)
                    last = now
                peak_in_flight = max(peak_in_flight, policy.outstanding_bytes)
            else:
                early[kind.decode()] += 1
        now = min(next_sample, clocks[0][0] if clocks else end)
    encoder.close()
    return dict(initial=dict(early), editor=dict(kinds), first_exact_s=restored,
                last_half_fps=round(late*2/duration, 2), last_half_KB_s=round(late_bytes*.002/duration, 2),
                worst_gap_s=round(worst_gap, 3), compressed_edge_errors=blurry,
                peak_pending_bytes=peak_in_flight, total_bytes=total)


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--seconds', type=int, default=30, choices=range(8, 181))
    options = args.parse_args()
    print(json.dumps(replay(options.seconds), indent=2))
