"""Opt-in 1080p scroll / video lab. Only loopback TLS, fake input and generated pixels.

Use PYTHONPATH=. python tests/pc_scroll_smoke.py --refresh 60 --rounds 3.
Measures Tk's presentation callbacks, not physical display scanout. Scroll
feedback requires a painted pixel marker in the moving page. Sharpness is
the first exact match of a block of the stopped text, not an encoder flag.
"""
import argparse
from contextlib import nullcontext
import json
import math
import threading
import time

from PIL import ImageChops, ImageDraw

from tests.office_emulator_benchmark import SyntheticLink
from tests.pc_performance_smoke import SIZE, Scene, clock, run
from tests.pc_feedback import FrameClock
from windows.pc_controls import Controls


# One detent after idle, isolated slow movement, a sustained burst and reversal.
# The synthetic application animates each delta for another 90 ms.
SCROLLS = (
    ('first', 0, (120,)),
    ('slow', 85, (60,) * 14),
    ('fast', 16, (-120,) * 75),
    ('reverse', 16, (120,) * 36 + (-120,) * 39),
)
# Signed sub-detents stay independent, even across changes of direction.
# The last scenes simulate an application reacting to the two menu chords.
# They do not use a real macOS desktop or measure Mission Control.
PHASES = (
    ('fine', 8, (10,) * 120),
    ('fine-reverse', 8, (-10,) * 60 + (10,) * 72),
    ('space-left', 0, (37,)),
    ('space-right', 0, (39,)),
)
TEXT = (80, 84, 1216, 284)


def p95(values):
    return round(sorted(values)[math.ceil(.95 * len(values)) - 1], 1) if values else None


def peak_kb(packets):
    left = total = peak = 0
    for t, size in packets:
        total += size
        while packets[left][0] <= t - 1:
            total -= packets[left][1]
            left += 1
        peak = max(peak, total)
    return peak / 1000


def mark(image, number):
    # A large black/white marker survives a lossy / reduced resolution preview.
    draw = ImageDraw.Draw(image)
    for bit in range(8):
        x = 32 + 32 * bit
        draw.rectangle((x, 0, x+31, 31), fill='white' if number & (1 << bit) else 'black')


def read_mark(image):
    return sum(1 << bit for bit in range(8) if image.getpixel((48 + 32 * bit, 16))[0] > 127)


def stages(applied, captures, sends, paints):
    """Marker latency includes scheduling. It does not measure physical scanout."""
    first = min(captures.values(), default=None)
    turn = next((i for i, (_, delta) in enumerate(applied) if delta * applied[0][1] < 0), None)
    shown = None if turn is None else next((t for t, seq in paints if seq > turn), None)
    return dict(capture_first_ms=None if first is None else round((first-applied[0][0])*1000, 1),
                reverse_marker_ms=None if shown is None else round((shown-sends[turn])*1000, 1))


class Trial(Scene):
    def __init__(self, rounds, video_seconds, rtt, down, phases=False):
        super().__init__()
        self.link = SyntheticLink(rtt, down)
        self.lock = threading.Lock()
        self.rounds, self.video_seconds = rounds, video_seconds
        self.strokes, self.sends, self.paints = [], [], []
        self.captures = {}
        self.video = False
        self.index = -1
        self.exact = None
        self.base_top = 480
        self.timing = FrameClock() if phases else None
        self.cycle = SCROLLS + PHASES if phases else SCROLLS
        self.space = False
        self.keys = []
        self.destination = self.page_at(96)
        ImageDraw.Draw(self.destination).rectangle((0, 32, SIZE[0], 72), fill='#385680')

    def setup(self, receiver):
        direct = receiver._connection
        async def connect(raw):
            with raw, self.link.attach(raw) as local:
                await direct(local)
        receiver._connection = connect
        if self.timing:
            self.timing.host(receiver)

    def input(self, event):
        if event['type'] == 'key':
            with self.lock:
                self.keys.append((event['code'], event['down']))
                if event['down'] and event['code'] in (37, 39):
                    self.strokes.append((clock(), event['code']))
        if event['type'] == 'wheel':
            with self.lock:
                self.strokes.append((clock(), event['vertical']))

    def position(self, t, strokes):
        offset = sum(delta * min(1, max(0, (t - when) / .09)) for when, delta in strokes)
        return round(self.base_top - offset / 5) % 1080

    def page_at(self, top):
        return self.page.crop((0, top, SIZE[0], top + SIZE[1]))

    def transition(self, now, strokes):
        source = self.page_at(self.base_top)
        if not strokes:
            return source
        when, code = strokes[0]
        step = round(SIZE[0] * max(0, min(1, (now-when)/.32)))
        if step >= SIZE[0]:
            return self.destination.copy()
        # Both surfaces move. The same central text can witness the onset
        # from either side without waiting for a wipe to reach a sample.
        sign = 1 if code == 37 else -1
        frame = source.copy()
        frame.paste(source, (sign*step, 0))
        frame.paste(self.destination, (sign*(step-SIZE[0]), 0))
        return frame

    async def read(self):
        with self.lock:
            strokes, video, space = list(self.strokes), self.video, self.space
            now = clock()
            if self.timing:
                self.timing.capture = now
            if strokes:
                self.captures.setdefault(len(strokes), now)
        if video:
            self.current = 'motion'
            image, _ = await super().read()
        else:
            self.reads += 1
            image = self.transition(now, strokes) if space else self.page_at(self.position(now, strokes))
        mark(image, len(strokes) % 256)
        return image, self.cursor

    def paint(self, now, image):
        if not self.sends or image.size != SIZE:
            return
        number = read_mark(image)
        if not 1 <= number <= len(self.sends):
            return
        # The marker alone is insufficient if the page hasn't started moving.
        block = image.crop(TEXT) if not self.video else None
        if block is not None and not self.paints and not ImageChops.difference(block, self.initial).getbbox():
            return
        self.paints.append((now, number))
        if (block is not None and self.exact is None and number == len(self.deltas)
                and not ImageChops.difference(block, self.final).getbbox()):
            self.exact = now

    def start(self, root, desk, refresh):
        self.root, self.desk, self.refresh = root, desk, refresh
        self.cases = list(self.cycle) * self.rounds
        if self.video_seconds:
            self.cases += [('video-full', 225, (120,) * math.floor(self.video_seconds / .225))]
        self.prepare()

    def prepare(self):
        self.index += 1
        if self.index == len(self.cases):
            self.root.quit()
            return
        self.name, self.interval, self.deltas = self.cases[self.index]
        self.sends, self.paints, self.exact = [], [], None
        with self.lock:
            self.strokes = []
            self.captures = {}
            self.video = self.name == 'video-full'
            self.space = self.name.startswith('space-')
            self.keys = []
        self.initial = self.page_at(self.base_top).crop(TEXT)
        self.final = self.page_at(self.position(1, [(0, n) for n in self.deltas])).crop(TEXT)
        if self.space:
            self.final = self.destination.crop(TEXT)
        self.root.after(2200 if self.index == 0 or self.video else 1500, self.send)

    def send(self):
        if not self.sends:
            self.cpu = time.process_time()
            self.before = self.desk.metrics()
        number = len(self.sends)
        self.sends.append(clock())
        if self.space:
            Controls(self.desk.send, platform='macos').chord(17, self.deltas[number])
        else:
            self.desk.send(dict(type='pointer_wheel', x=400, y=400, vertical=self.deltas[number], horizontal=0))
        if len(self.sends) < len(self.deltas):
            elapsed = (clock() - self.sends[0]) * 1000
            self.root.after(max(1, round(self.interval * len(self.sends) - elapsed)), self.send)
        elif self.video:
            self.root.after(max(1, round((self.sends[0]+self.video_seconds-clock()) * 1000)), self.finish)
        else:
            self.root.after(3200, self.finish)  # Includes a return from video to lossless text.

    def finish(self):
        now, stats = clock(), self.desk.metrics()
        start, last = self.sends[0], self.sends[-1]
        with self.lock:
            applied = list(self.strokes)
            captures = dict(self.captures)
            keys = list(self.keys)
        if self.space and keys != [(17, True), (self.deltas[0], True), (self.deltas[0], False), (17, False)]:
            raise AssertionError('Lost, reordered or repeated Control + arrow edges')
        if tuple(delta for _, delta in applied) != self.deltas:
            raise AssertionError('Lost, reordered or repeated wheel input')
        if not self.paints or self.paints[-1][1] != len(self.deltas):
            raise AssertionError('No painted feedback for final wheel event')
        # Exclude the deliberate stationary hold after each animation
        # from inter-frame metrics. Include edge stalls, even for one frame.
        stop = now if self.video else applied[-1][0] + (.32 if self.space else .09)
        active = [t for t, _ in self.paints if t < stop]
        spans = [start, *active, stop]
        gaps = [(b-a)*1000 for a, b in zip(spans, spans[1:])]
        feedback = {}
        for t, seq in self.paints:
            feedback.setdefault(seq, (t-self.sends[seq-1])*1000)
        with self.link.down.lock:
            packets = sorted((t, size) for t, size in self.link.down.delivered if start <= t < now)
        with self.link.up.lock:
            upload = sum(size for t, size in self.link.up.delivered if start <= t < now)
        total = sum(size for _, size in packets)
        extra = {} if not self.timing else dict(
            pipeline=self.timing.report(applied[0][0], stop),
            active_tls_kB_s=round(sum(size for t, size in packets if t < stop) / 1000 / (stop-start), 2),
            input_kind='chord' if self.space else 'sub-detent' if min(map(abs, self.deltas)) < 120 else 'detent',
            input_gap_p95_ms=p95([(b-a)*1000 for a, b in zip(self.sends, self.sends[1:])]),
            signed_units=None if self.space else sum(self.deltas))
        print(json.dumps(dict(scene=self.name, refresh=self.refresh, round=1 if self.video else self.index//len(self.cycle)+1,
            hz=round(len(active)/(stop-start), 2), active_s=round(stop-start, 3), sample_s=round(now-start, 3),
            actions=len(applied), echoes=len(feedback), first_ms=round((self.paints[0][0]-start)*1000, 1),
            first_250=sum(t < start+.25 for t, _ in self.paints), feedback_p95_ms=p95(list(feedback.values())),
            gap_p95_ms=p95(gaps), max_gap_ms=round(max(gaps), 1),
            sharp_ms=round((self.exact-last)*1000, 1) if self.exact is not None else None,
            tls_bytes=total, tls_kB_s=round(total/1000/(now-start), 2), peak_tls_kB_s=peak_kb(packets),
            cpu_core_pct=round(100*(time.process_time()-self.cpu)/(now-start), 1),
            applied_p95_ms=p95([(a-b)*1000 for (a, _), b in zip(applied, self.sends)]),
            tls_up_bytes=upload, **extra, **stages(applied, captures, self.sends, self.paints),
            codec=self.desk.status.get('status_codec'), coalesced=stats['skipped']-self.before['skipped'])), flush=True)
        self.prepare()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', type=int, choices=(0,30,60), default=0)
    parser.add_argument('--rounds', type=int, choices=range(1, 6), default=1)
    parser.add_argument('--video-seconds', type=int, choices=(0,*range(4, 31)), default=16)
    parser.add_argument('--rtt-ms', type=int, default=4)
    parser.add_argument('--down-kbps', type=int, default=10000)
    parser.add_argument('--phases', action='store_true', help='A-059 timing, sub-detents and synthetic desktop transitions')
    args = parser.parse_args()
    workload = Trial(args.rounds, args.video_seconds, args.rtt_ms, args.down_kbps, args.phases)
    with workload.timing.decoder() if workload.timing else nullcontext():
        run('auto', 0, SIZE, refresh=args.refresh, workload=workload)
