"""Opt-in comparison on one hidden, synthetic 1080p desktop and local TLS only.

Run python -m tests.pc_mic_performance on Windows. No sound hardware, driver,
real screen, keyboard or remote peer is used. The sink counts and discards PCM.
"""
from contextlib import contextmanager
import json
import statistics
import time

from tests.pc_performance_smoke import Scene, run
from tests.test_pc_mic_wire import tone
from windows import pc_mic, pc_mic_wire as wire


class Counter:
    available = True
    blocks = 0

    @contextmanager
    def stream(self):
        yield self.consume

    def consume(self, pcm):
        assert len(pcm) == wire.PCM_BYTES
        self.blocks += 1


class Comparison(Scene):
    def __init__(self):
        super().__init__()
        self.current = 'typing'
        self.sink = Counter()
        self.waiting = {}
        self.moves = 0
        self.presses = 0
        self.key_timings = []
        self.frames = 0
        self.timings = []
        self.results = []
        self.sender = None
        self.draining = False

    def setup(self, receiver):
        receiver._mic_endpoint = self.sink
        receiver._desktop_available = lambda: True

    def input(self, event):
        if event['type'] == 'move_abs':
            sent = self.waiting.pop(event['x'], None)
            if sent is not None:
                self.timings.append((time.perf_counter() - sent) * 1000)
        elif event['type'] == 'key' and event['down']:
            sent = self.waiting.pop(('key', event['code']), None)
            if sent is not None:
                self.key_timings.append((time.perf_counter() - sent) * 1000)

    def paint(self, now, image):
        self.frames += 1

    @staticmethod
    def samples(cancelled):
        data = tone(4)
        start = time.perf_counter()
        sequence = 0
        while not cancelled.wait(max(0, start + (sequence + 1) * wire.FRAME - time.perf_counter())):
            yield sequence, time.monotonic(), data
            sequence += 1

    def start(self, root, desktop, refresh):
        def move():
            if self.draining:
                root.after(32, move)
                return
            self.moves += 1
            self.waiting[self.moves] = time.perf_counter()
            desktop.send(dict(type='move_abs', x=self.moves, y=300))
            if self.moves % 6 == 0:
                self.presses += 1
                key = 65 + self.presses % 26
                self.waiting['key', key] = time.perf_counter()
                desktop.send(dict(type='key', code=key, down=True))
                desktop.send(dict(type='key', code=key, down=False))
            root.after(32, move)

        def measure(phase):
            self.waiting.clear()
            self.timings.clear()
            self.key_timings.clear()
            if phase == 'live':
                assert self.sender.live.is_set(), self.sender.error
            root.after(3000, finish, phase, self.sink.blocks, self.frames, self.moves, self.presses,
                       desktop.metrics()['sent_bytes'], time.perf_counter())

        def finish(phase, blocks, frames, moves, presses, sent, start):
            span = time.perf_counter() - start
            # Close the measurement window now, then allow in-flight input to
            # arrive before counting it. Exclude the drain from the rates.
            self.draining = True
            root.after(150, report, phase, span, self.sink.blocks-blocks, self.frames-frames,
                       moves, presses, desktop.metrics()['sent_bytes']-sent)

        def report(phase, span, block_count, frame_count, moves, presses, uploaded):
            self.draining = False
            ms = sorted(self.timings)
            keys = sorted(self.key_timings)
            assert keys and ms and frame_count > 0
            record = dict(phase=phase, seconds=round(span, 2),
                          submitted_fps=round(frame_count/span, 1),
                          pointer_sent=self.moves-moves, pointer_received=len(ms),
                          pointer_p50_ms=round(statistics.median(ms), 2),
                          pointer_p95_ms=round(ms[int(.95*(len(ms)-1))], 2),
                          keys_sent=self.presses-presses, keys_received=len(keys),
                          key_p50_ms=round(statistics.median(keys), 2),
                          key_p95_ms=round(keys[int(.95*(len(keys)-1))], 2),
                          upload_kib_s=round(uploaded/span/1024, 2), pcm_blocks=block_count)
            print(json.dumps(record), flush=True)
            self.results.append(record)
            if phase == 'before':
                assert self.sink.blocks == 0
                self.sender = pc_mic.Sender(desktop, lambda: True, capture=self.samples)
                self.sender.start()
                root.after(1100, measure, 'live')
            elif phase == 'live':
                assert self.sender.live.is_set() and block_count > 0, self.sender.error
                self.sender.stop()
                root.after(1000, measure, 'muted')
            else:
                assert self.sender.done.is_set() and block_count == 0
                root.quit()

        root.after(1000, move)
        root.after(1800, measure, 'before')
        root.after(24000, root.quit)


if __name__ == '__main__':
    sample = Comparison()
    try:
        run('auto', 3, (1280, 720), refresh=60, workload=sample)
        assert len(sample.results) == 3
    finally:
        if sample.sender:
            sample.sender.stop()
            assert sample.sender.done.wait(3)
