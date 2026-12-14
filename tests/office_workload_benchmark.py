"""Synthetic benchmark for the real adaptive desktop encoder. No screen or network access.

From the project root run e.g.
    python -m tests.office_workload_benchmark --output auto.json
    python -m tests.office_workload_benchmark --scenes coding,scroll --strategies office,auto
    python -m tests.office_workload_benchmark --targets pc_tiles,pc_dict --scenes coding,scroll

A fixed-rate source makes codec decisions repeatable. First frame, startup and
steady state have separate counters. Per-second rates use decimal kB and the
source clock. Pacing replays the actual media budget on an independent serial
clock. Neither result is a measurement of network or display latency.
"""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import platform
import random
import struct
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from windows import office_adaptive
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.office_budget import ALLOWED_RATES, MediaBudget
from windows.office_delta import COPY, HEADER, PATCH

SCENES = ('static', 'cursor', 'typing', 'avatar', 'coding', 'scroll', 'video-window', 'video-full')
DEFAULT_TARGETS = ('mobile_tiles', 'pc_tiles')
TARGETS = DEFAULT_TARGETS + ('pc_dict',)
STRATEGIES = ('office', 'auto', 'video')
CODECS = {b'F': 'png', b'V': 'jpeg', b'H': 'h264'}
FRAME_HEADER = 5
WRITE_CHUNK = 16384


@dataclass(frozen=True)
class Settings:
    size: tuple = (1920, 1080)
    window: tuple = (640, 360)
    fps: int = 30
    seconds: int = 5
    warmup: int = 3
    rate_kbps: int = 4096
    feedback_ms: float = 0
    reference_rtt_ms: float = 4
    seed: int = 12
    glyphs_per_second: int = 8
    avatar_fps: int = 12
    scroll_px: int = 120
    compact_video: bool = False
    reuse_still: bool = False

    def __post_init__(self):
        w, h = self.size
        if not (320 <= w <= 4096 and 180 <= h <= 4096 and w*h <= 8847360):
            raise ValueError('size must fit the encoder and be at least 320x180')
        if not (16 <= self.window[0] <= w and 16 <= self.window[1] <= h):
            raise ValueError('video window must fit the desktop and be at least 16x16')
        if not (1 <= self.fps <= 60 and 1 <= self.seconds <= 120 and 1 <= self.warmup <= 60):
            raise ValueError('fps, seconds and warmup must be in 1..60, 1..120 and 1..60')
        if self.rate_kbps not in ALLOWED_RATES:
            raise ValueError('unsupported media rate')
        if not (0 <= self.feedback_ms <= 60000 and 0 <= self.reference_rtt_ms <= 60000):
            raise ValueError('feedback and reference must be between 0 and 60000 ms')
        if min(self.glyphs_per_second, self.avatar_fps, self.scroll_px) <= 0:
            raise ValueError('typing, avatar and scroll speeds must be positive')


def _font(size):
    for name in ('msyh.ttc', 'NotoSansCJK-Regular.ttc', 'DejaVuSansMono.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _triangle(index, length):
    return length - abs(index % (length * 2) - length)


class Workload:
    """Publish immutable, synthetic RGB captures with separate pointer metadata."""

    def __init__(self, spec, scene):
        if scene not in SCENES:
            raise ValueError('unknown scene')
        self.spec, self.scene = spec, scene
        w, h = spec.size
        self.size = max(10, min(24, h // 58))
        self.font = _font(self.size)
        self.base = Image.new('RGB', spec.size, '#161c26')
        self.top = max(26, h//16)
        self.left = w//6
        self.icon = min(48, self.top - 4)
        self.row = int(self.size * 1.55)
        if scene != 'video-full':
            self._editor()
        if scene.startswith('video-'):
            self._texture(spec.size if scene == 'video-full' else spec.window)

    def _editor(self):
        w, h = self.spec.size
        x, y = self.left, self.top
        draw = ImageDraw.Draw(self.base)
        draw.rectangle((0, 0, w, y), fill='#293346')
        draw.rectangle((0, y, x, h), fill='#202836')
        draw.text((12, y//2), 'Handy     /     viewer.py       •       远程桌面', '#dae6fb',
                  font=self.font, anchor='lm')
        for i, name in enumerate(('src', '  viewer.py', '  labels.py', '  motion.py', 'tests', 'README')):
            draw.text((8, y + (i+1)*self.row), name, '#94a5bc', font=self.font)
        self.pane = Image.new('RGB', (w-x, (h-y)*2), '#161c26')
        pane = ImageDraw.Draw(self.pane)
        lines = (
            ('def render_event(sample, context):', '#9dbafa'),
            ('    # 鼠标、键盘、语音与窗口分别处理', '#6dbb90'),
            ('    if sample.kind == "pointer":', '#eacd91'),
            ('        viewport.move(sample.x, sample.y)', '#c6d9f1'),
            ('    elif context.is_active:', '#c9a9ee'),
            ('        route = context.lookup(sample.name)', '#c6d9f1'),
            ('        return route.forward(sample)  # 发送到当前设备', '#6dbb90'),
            ('    return None', '#c9a9ee'),
        )
        self.typing_row = (h-y)//self.row//2
        for i in range(self.pane.height//self.row + 1):
            pos = i*self.row
            line, ink = lines[i % len(lines)]
            pane.text((8, pos), str(i+1).rjust(3), '#677991', font=self.font)
            if self.scene in ('typing', 'coding') and i == self.typing_row:
                continue
            pane.text((self.size*3, pos), line, ink, font=self.font)
        self.base.paste(self.pane, (x, y))
        self.base.paste(self._avatar(0), (w-self.icon-8, (self.top-self.icon)//2))
        if self.scene in ('typing', 'coding'):
            self.origin = (x+self.size*3, y+self.typing_row*self.row)
            self.line = Image.new('RGB', (w-self.origin[0]-4, self.row), '#161c26')
            text = 'log("正在同步窗口", sample.name, "中文与 English", context.last_update)'
            self.widths = [0] + [round(self.font.getlength(text[:i])) for i in range(1, len(text)+1)]
            self.widths = [v for v in self.widths if v < self.line.width-2]
            ImageDraw.Draw(self.line).text((0, 0), text, '#eed399', font=self.font)

    def _avatar(self, tick):
        # Antialiased motion within a single small avatar, including a status ring.
        icon = Image.new('RGB', (144, 144), '#293346')
        d = ImageDraw.Draw(icon)
        d.ellipse((8, 8, 135, 135), fill='#608cda')
        d.arc((2, 2, 141, 141), tick*19, tick*19+208, fill='#62d8bb', width=6)
        dx = round(9 * math.sin(tick*.45))
        y = 51 + round(6 * math.cos(tick*.34))
        d.ellipse((34+dx, y-29, 110+dx, y+54), '#f7c795')
        d.ellipse((31+dx, y-32, 110+dx, y-4), '#493558')
        for x in (56+dx, 84+dx):
            d.ellipse((x, y+9, x+5, y+17), '#273755')
        d.arc((59+dx, y+10, 86+dx, y+35), 15, 165, '#b25855', width=4)
        return icon.resize((self.icon, self.icon), Image.Resampling.LANCZOS)

    def _texture(self, size):
        # Original multiscale texture, panning background and independent moving objects.
        random_bytes = random.Random(self.spec.seed).randbytes

        def layer(scale):
            shape = tuple(max(2, v//scale) for v in size)
            field = Image.frombytes('L', shape, random_bytes(math.prod(shape)))
            return field.resize(size, Image.Resampling.BILINEAR)

        light = Image.blend(Image.blend(layer(48), layer(11), .35), layer(3), .18)
        self.texture = ImageOps.colorize(light, '#162849', '#fff4b0', mid='#30879a')

    def _clip(self, t):
        w, h = self.texture.size
        clip = ImageChops.offset(self.texture, round(t * w * .16), round(t * h * .09))
        draw = ImageDraw.Draw(clip)
        for i, color in enumerate(('#ee926a', '#f3d69a', '#6e3990', '#7cd9ce')):
            x = round(w*(.50+.39*math.sin(1.3*t+i)))
            y = round(h*(.50+.33*math.cos(2.1*t+i*1.3)))
            r = max(2, h//(8+i))
            draw.ellipse((x-r, y-r, x+r, y+r), color, outline='#fbf2d6', width=max(1, h//150))
        return clip

    def frame(self, index):
        scene, spec = self.scene, self.spec
        w, h = spec.size
        t = index/spec.fps
        cursor = (w//2, h//2, True)
        if scene in ('cursor', 'coding'):
            cursor = (round(w*(.56+.28*math.sin(2*t))), round(h*(.50+.32*math.sin(3*t))), True)
        if scene == 'video-full':
            image = self._clip(t)
        elif scene in ('static', 'cursor') and spec.reuse_still:
            image = self.base
        else:
            image = self.base.copy()
        if scene == 'video-window':
            sw, sh = spec.window
            image.paste(self._clip(t), ((w-sw)*2//3, (h-sh)//2))
        elif scene == 'scroll':
            offset = _triangle(index*spec.scroll_px//spec.fps, h-self.top)
            image.paste(self.pane.crop((0, offset, w-self.left, offset+h-self.top)), (self.left, self.top))
        if scene in ('avatar', 'coding'):
            avatar = self._avatar(index*spec.avatar_fps//spec.fps)
            image.paste(avatar, (w-self.icon-8, (self.top-self.icon)//2))
        if scene in ('typing', 'coding'):
            count = _triangle(index*spec.glyphs_per_second//spec.fps, len(self.widths)-1)
            width = self.widths[count]
            image.paste(self.line.crop((0, 0, width, self.row)), self.origin)
            if int(t*2) % 2 == 0:
                x, y = self.origin
                ImageDraw.Draw(image).line((x+width, y, x+width, y+self.row-2), '#71d7cf', width=2)
        image._handy_frozen = True
        return image, cursor


class Pacer:
    """Replay only encoder time and payload token waits, without sleeping."""

    def __init__(self, rate_kbps, fps):
        self.now = 0.0
        self.period = 1/fps
        self.budget = MediaBudget(rate_kbps, clock=lambda: self.now)

    def advance(self, encode_seconds, sizes, *, deadline=math.inf):
        start = self.now
        self.now += encode_seconds
        wait = 0.0
        pending = sum(sizes)
        self.released_bytes = self.blocked_peak_bytes = 0
        for size in sizes:
            for offset in range(0, size+FRAME_HEADER, WRITE_CHUNK):
                # Framing bytes occupy the first write but are not charged.
                chunk = min(size+FRAME_HEADER, offset+WRITE_CHUNK) - max(offset, FRAME_HEADER)
                while (delay := self.budget.delay_for(chunk)) > 0:
                    if self.now < deadline:
                        self.blocked_peak_bytes = max(self.blocked_peak_bytes, pending)
                    wait += delay
                    self.now = math.nextafter(self.now+delay, math.inf)
                if self.now < deadline:
                    self.released_bytes += chunk
                pending -= chunk
        span = max(self.period, self.now-start)
        self.now = start+span
        return span, wait


def peak_second(values, fps):
    """Largest rolling one-second payload, normalized for shorter phases."""
    if len(values) <= fps:
        return sum(values)*fps/len(values) if values else 0
    best = total = sum(values[:fps])
    for i in range(fps, len(values)):
        total += values[i]-values[i-fps]
        best = max(best, total)
    return best


def tile_counts(body):
    """Count only transmitted updates, excluding speculative codec probes."""
    copies, count = HEADER.unpack_from(body)[-2:]
    cursor = HEADER.size + copies*COPY.size
    stats = Counter(copies=copies, references=0, pngs=0, png_bytes=0, packed=0, packed_bytes=0)
    for _ in range(count):
        cid, size = PATCH.unpack_from(body, cursor)[-2:]
        cursor += PATCH.size + size
        if not size:
            stats['references'] += 1
        elif cid >> 16:
            stats['packed'] += 1
            stats['packed_bytes'] += size
        else:
            stats['pngs'] += 1
            stats['png_bytes'] += size
    if cursor != len(body):
        raise ValueError('invalid tile packet length')
    return stats


def _feedback(encoder, frames, now, wait, feedback_ms):
    kind = frames[0][0]
    reason = encoder.diagnostics()['reason']
    total = sum(len(body)+FRAME_HEADER for _, body in frames)
    sequence = struct.unpack_from('!I', frames[-1][1], 2)[0]
    policy = encoder.policy
    policy.sent(sequence, total, now, preview=kind == b'V' and reason == 'first_frame')
    policy.drained(total, 0)
    if kind == b'F' and total >= 65536:
        policy.png_delivered(wait)
    # Fixed feedback is a per-frame ACK observation, not a network simulation.
    if not policy.ack(sequence, now+feedback_ms/1000):
        raise RuntimeError('unexpected encoder ACK sequence')
    return reason


def _phase(source, encoder, pacer, start, samples):
    spec = source.spec
    timings, payloads = [], []
    codecs, reasons = Counter(), Counter()
    tiles = Counter(copies=0, references=0, pngs=0, png_bytes=0, packed=0, packed_bytes=0)
    copied = cursor_only = packets = 0
    paced = waited = 0.0
    exact = overruns = slow_encodes = 0
    first_exact = first_paced = None
    longest_wait = longest_span = 0.0
    for i in range(start, start+samples):
        image, cursor = source.frame(i)
        now = i/spec.fps
        begin = time.perf_counter_ns()
        frames = encoder.encode(image, cursor, now=now)
        elapsed = (time.perf_counter_ns()-begin)/1e9
        timings.append(elapsed)
        sizes = [len(body) for _, body in frames]
        payloads.append(sum(sizes))
        span, wait = pacer.advance(elapsed, sizes)
        paced += span
        waited += wait
        longest_wait = max(longest_wait, wait)
        longest_span = max(longest_span, elapsed+wait)
        overruns += elapsed+wait > 1/spec.fps
        slow_encodes += elapsed > 1/spec.fps
        if not encoder.lossy:
            exact += 1
            if first_exact is None:
                first_exact = now*1000
                first_paced = (pacer.now-span+elapsed+wait)*1000
        if not frames:
            continue
        kind = frames[0][0]
        packets += len(frames)
        codecs[CODECS[kind]] += 1
        reasons[_feedback(encoder, frames, now, wait, spec.feedback_ms)] += 1
        if kind == b'F':
            previous = tiles['copies']
            for _, body in frames:
                tiles.update(tile_counts(body))
            copied += tiles['copies'] > previous
            cursor_only += len(frames) == 1 and sizes[0] == HEADER.size
    timings.sort()
    duration = samples/spec.fps
    emitted = sum(codecs.values())
    total = sum(payloads)
    cpu_seconds = sum(timings)
    return {
        'samples': samples, 'source_seconds': duration, 'sample_fps': spec.fps,
        'emitted_frames': emitted, 'cursor_frames': cursor_only,
        'pixel_frames': emitted-cursor_only, 'copied_frames': copied,
        'emitted_fps': emitted/duration, 'pixel_fps': (emitted-cursor_only)/duration,
        'codec_frames': dict(codecs), 'reasons': dict(reasons), 'packets': packets, 'tiles': dict(tiles),
        'payload_bytes': total, 'framed_bytes': total+FRAME_HEADER*packets,
        'payload_kB_s': total/(duration*1000), 'payload_kbps': total/(duration*125),
        'max_frame_bytes': max(payloads), 'peak_1s_kB_s': peak_second(payloads, spec.fps)/1000,
        'mean_encode_ms': cpu_seconds*1000/samples, 'p95_encode_ms': timings[math.ceil(samples*.95)-1]*1000,
        'max_encode_ms': timings[-1]*1000, 'encode_capacity_fps': samples/max(cpu_seconds, 1e-9),
        'exact_fraction': exact/samples, 'first_exact_source_ms': first_exact, 'first_exact_paced_ms': first_paced,
        'encode_overruns': slow_encodes, 'paced_overruns': overruns, 'max_budget_wait_ms': longest_wait*1000,
        'max_encode_and_wait_ms': longest_span*1000,
        'paced_seconds': paced, 'budget_wait_ms': waited*1000,
        'paced_fps': emitted/max(duration, paced), 'paced_payload_kB_s': total/(1000*paced),
    }


def _encoder(spec, target, strategy):
    if target not in TARGETS:
        raise ValueError('unknown receiver target')
    encoder = AdaptiveEncoder(policy=AdaptivePolicy(max_fps=spec.fps), enable_video=strategy != 'office')
    encoder.pc_tiles = target in ('pc_tiles', 'pc_dict')
    encoder.mobile_tiles = target == 'mobile_tiles'
    encoder.dict_tiles = target in ('mobile_tiles', 'pc_dict')
    encoder.configure_strategy(strategy, spec.rate_kbps, spec.compact_video)
    encoder.configure_video(strategy != 'office')
    return encoder


def measure(spec, scene, target, strategy):
    source = Workload(spec, scene)
    pacer = Pacer(spec.rate_kbps, spec.fps)
    encoder = _encoder(spec, target, strategy)
    try:
        result = {'target': target, 'strategy': strategy, 'scene': scene,
                  'dict_tiles_requested': encoder.dict_tiles, 'font': source.font.getname()[0]}
        start = 0
        for name, count in (('first', 1), ('warmup', spec.warmup*spec.fps), ('steady', spec.seconds*spec.fps)):
            result[name] = _phase(source, encoder, pacer, start, count)
            result[name]['lossy_end'] = encoder.lossy
            start += count
        result.update(video_failed=encoder.video_failed, lossy_end=encoder.lossy)
        for field in ('first_exact_source_ms', 'first_exact_paced_ms'):
            result[field] = next((result[phase][field] for phase in ('first', 'warmup', 'steady')
                                  if result[phase][field] is not None), None)
    finally:
        encoder.close()
    if scene.startswith('video-'):
        result['video_first_second'] = _video_onset(source, target, strategy)
    return result


def _video_onset(source, target, strategy):
    """Serial media writes when a video starts on an already repaired desktop."""
    spec = source.spec
    encoder = _encoder(spec, target, strategy)
    try:
        still, cursor = Workload(spec, 'static').frame(0)
        for step in range(256):
            now = step*5
            frames = encoder.encode(still, cursor, now=now)
            if frames:
                _feedback(encoder, frames, now, 0, spec.feedback_ms)
            if not encoder.lossy:
                break
        else:
            raise RuntimeError('could not establish a lossless desktop before video')

        # The idle interval refills the bucket. There is only one batch in
        # flight. New source samples are skipped while encoding or writing.
        origin = now+5
        pacer = Pacer(spec.rate_kbps, spec.fps)
        samples = submitted = released = completed = peak = blocked = 0
        longest = 0.0
        codecs = Counter()
        while pacer.now < 1-1e-10:
            t = pacer.now
            image, cursor = source.frame(int((t+1e-10)*spec.fps))
            begin = time.perf_counter_ns()
            frames = encoder.encode(image, cursor, now=origin+t)
            elapsed = (time.perf_counter_ns()-begin)/1e9
            samples += 1
            if t+elapsed >= 1:
                break
            sizes = [len(body) for _, body in frames]
            pacer.period = 1/encoder.policy.settings()[0]
            _, wait = pacer.advance(elapsed, sizes, deadline=1)
            if not frames:
                continue
            _feedback(encoder, frames, origin+t, wait, spec.feedback_ms)
            codecs[CODECS[frames[0][0]]] += 1
            submitted += sum(sizes)
            released += pacer.released_bytes
            completed += pacer.released_bytes == sum(sizes)
            peak = max(peak, sum(sizes))
            blocked = max(blocked, pacer.blocked_peak_bytes)
            longest = max(longest, wait)
        return {
            'samples': samples, 'completed_frames': completed, 'codec_frames': dict(codecs),
            'submitted_bytes': submitted, 'released_bytes': released,
            'pending_at_end_bytes': submitted-released, 'max_frame_bytes': peak,
            'blocked_peak_bytes': blocked, 'max_budget_wait_ms': longest*1000,
            'video_failed': encoder.video_failed,
        }
    finally:
        encoder.close()


def _dimensions(raw):
    try:
        w, h = raw.lower().split('x')
        return int(w), int(h)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('expected WIDTHxHEIGHT') from exc


def _choices(options):
    def parse(raw):
        values = tuple(dict.fromkeys(raw.split(',')))
        if not set(values) <= set(options):
            raise argparse.ArgumentTypeError('choose from '+','.join(options))
        return values
    return parse


def _metadata(spec):
    directory = Path(office_adaptive.__file__).parent
    names = ('office_adaptive.py', 'office_budget.py', 'office_delta.py', 'office_video.py')
    try:
        av = version('av')
    except PackageNotFoundError:
        av = None
    return {
        'settings': asdict(spec),
        'workloads': {
            'coding': (f'{spec.glyphs_per_second} mixed Chinese/English glyphs/s with a blinking caret, '
                       f'{spec.avatar_fps} fps animated avatar and {spec.fps} pointer positions/s. '
                       'Animation advances independently of typing and pointer movement.'),
            'video-window': f'Procedural moving texture and four foreground objects, {spec.window[0]}x{spec.window[1]}',
            'video-full': 'Same synthetic motion across the full desktop.',
        },
        'runtime': {'python': platform.python_version(), 'Pillow': version('Pillow'), 'av': av},
        'benchmark_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'source_sha256': {name: hashlib.sha256((directory/name).read_bytes()).hexdigest() for name in names},
        'notes': [
            'Synthetic input. The reference RTT is informational only. ACK feedback is independent.',
            'Decimal kB. Payload excludes the five-byte header per packet, TLS and control traffic.',
            'First frame is one sample. Warmup and steady use separate fixed-rate source intervals.',
            'Emitted FPS counts frame batches including cursor-only. Pixel FPS excludes cursor-only.',
            'png labels F tile batches. tiles counts distinguish PNG, cache references and packed RGB bytes.',
            'exact_fraction is the share of samples with a complete lossless canvas. First exact times use session start.',
            'Overruns count samples exceeding the source frame interval, before and after replaying budget waits.',
            'Paced estimates replay encode time and media budget only. No capture, transport or display latency.',
            'video_first_second separately models serial capture on a repaired desktop with a full budget.',
            'blocked_peak_bytes counts payload waiting for budget. max_budget_wait_ms includes batch completion after cutoff.',
        ],
        'results': [],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--size', type=_dimensions, default=Settings.size)
    parser.add_argument('--window', type=_dimensions, help='video width x height (default up to 640x360)')
    for field in ('fps', 'seconds', 'warmup', 'seed', 'glyphs_per_second', 'avatar_fps', 'scroll_px'):
        parser.add_argument('--'+field.replace('_', '-'), type=int, default=getattr(Settings, field))
    parser.add_argument('--rate-kbps', type=int, default=Settings.rate_kbps, choices=ALLOWED_RATES)
    parser.add_argument('--compact-video', action='store_true')
    parser.add_argument('--reuse-still', action='store_true', help='reuse identical static/cursor capture objects')
    parser.add_argument('--reference-rtt-ms', type=float, default=4, help='annotation only, not added to timings')
    parser.add_argument('--feedback-ms', type=float, default=0, help='constant per-frame ACK observation')
    parser.add_argument('--scenes', type=_choices(SCENES), default=SCENES, help=','.join(SCENES))
    parser.add_argument('--targets', type=_choices(TARGETS), default=DEFAULT_TARGETS,
                        help='Comma-separated: mobile_tiles,pc_tiles,pc_dict. PC dict-v1 is opt-in.')
    parser.add_argument('--strategies', type=_choices(STRATEGIES), default=('auto',), help=','.join(STRATEGIES))
    parser.add_argument('--output', type=Path, help='save JSON after each completed case')
    args = parser.parse_args(argv)
    if args.window is None:
        args.window = tuple(min(n, m) for n, m in zip(args.size, Settings.window))
    try:
        spec = Settings(**{field: getattr(args, field) for field in Settings.__dataclass_fields__})
    except ValueError as exc:
        parser.error(str(exc))
    report = _metadata(spec)
    print('target strategy scene | first kB,ms | startup kB/s | steady kB/s,peak | emitted,pixel,paced FPS | mean,p95 ms | codecs')
    for target in args.targets:
        for strategy in args.strategies:
            for scene in args.scenes:
                result = measure(spec, scene, target, strategy)
                report['results'].append(result)
                first, warm, steady = (result[k] for k in ('first', 'warmup', 'steady'))
                print(f"{target} {strategy} {scene} | {first['payload_bytes']/1000:.1f},{first['mean_encode_ms']:.1f} "
                      f"| {warm['payload_kB_s']:.1f} | {steady['payload_kB_s']:.2f},{steady['peak_1s_kB_s']:.1f} "
                      f"| {steady['emitted_fps']:.1f},{steady['pixel_fps']:.1f},{steady['paced_fps']:.1f} "
                      f"| {steady['mean_encode_ms']:.2f},{steady['p95_encode_ms']:.2f} | {steady['codec_frames']}"
                      + f" packed={steady['tiles']['packed']} exact={steady['exact_fraction']:.0%}"
                      + (' repair pending' if result['lossy_end'] and not steady['codec_frames'].get('h264') else '')
                      + (' VIDEO FAILED' if result['video_failed'] else ''), flush=True)
                if 'video_first_second' in result:
                    onset = result['video_first_second']
                    print(f"  video onset 1s: {onset['completed_frames']} completed, "
                          f"{onset['released_bytes']/1000:.1f} kB released, "
                          f"{onset['blocked_peak_bytes']/1000:.1f} kB peak waiting, "
                          f"{onset['max_budget_wait_ms']:.1f} ms longest budget wait", flush=True)
                if args.output:
                    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
