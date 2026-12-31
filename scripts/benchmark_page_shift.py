"""Replay the generated 1080p text page. Never capture a real desktop.

By default this sweeps every 8-pixel jump with a fresh encoder and synthetic
receipts. --viewer runs a local TLS test using a hidden Tk
window, a fake display and no OS input. Run from an unmodified source tree.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import ImageChops

from tests.pc_performance_smoke import run, Scene
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.pc_desktop import Decoder


def page(scene, index):
    offset = index % 135 * 8
    return scene.page.crop((0, offset, 1920, 1080 + offset))


def probe(scene, index):
    policy = AdaptivePolicy(pc_cadence=True)
    viewer = Decoder(dict_tiles=True)
    with closing(AdaptiveEncoder(policy=policy, enable_video=True)) as codec:
        codec.pc_cadence = codec.pc_tiles = codec.dict_tiles = True
        codec.configure_strategy('auto', 4096)
        for image, now in ((scene.base, 0), (scene.base, .5), (page(scene, index), 4)):
            frames = codec.encode(image, (0, 0, False), now=now)
            assert frames
            for kind, body in frames:
                result = viewer.decode(kind, body)
            assert result is not None
            seq, shown, _ = result
            size = sum(len(body) + 5 for _, body in frames)
            policy.sent(seq, size, now=now, preview=kind == b'V', video=kind == b'H')
            policy.drained(size, .001)
            assert policy.ack(seq, now=now+.004)
            if kind == b'F':
                assert not ImageChops.difference(shown, image).getbbox(), index
            if now == .5:
                assert kind == b'F' and not codec.lossy
        return kind


class PageJumps(Scene):
    """After an exact static frame, jump once and then move eight pixels per step."""

    def __init__(self):
        super().__init__()
        self.offsets = iter((168, 528, 808, 1040, 360, 712, 32))
        self.index = self.offset = 0
        self.active = False
        self.previous = None

    def setup(self, receiver):
        original = receiver._frames_v2

        async def watch(writer, lock, encoder, closing, ready, view):
            encode = encoder.encode

            async def observe(image, cursor):
                step, offset = self.index, self.offset
                packets = await encode(image, cursor)
                if packets and self.active and offset == self.offset:
                    self.frames.append((step, packets[-1][0]))
                return packets

            with patch.object(encoder, 'encode', observe):
                return await original(writer, lock, encoder, closing, ready, view)

        receiver._frames_v2 = watch

    async def read(self):
        self.reads += 1
        if not self.active:
            return self.base, self.cursor
        self.index = min(self.index + 1, 90)
        return page(self, self.offset // 8 + self.index - 1), self.cursor

    def paint(self, now, image):
        self.previous = image
        if self.active:
            self.paints.append(now)

    def input(self, event):
        raise AssertionError('No input needed for the scrolling fixture')

    def start(self, root, desk, refresh):
        self.root, self.desk = root, desk
        self.prepare()

    def prepare(self):
        self.active = False
        self.offset = next(self.offsets, None)
        if self.offset is None:
            self.root.quit()
            return
        self.index = 0
        self.started = time.perf_counter()
        self.root.after(2800, self.begin)

    def begin(self):
        if self.previous is None or ImageChops.difference(self.previous, self.base).getbbox():
            assert time.perf_counter() - self.started < 9, 'Baseline did not settle'
            self.root.after(150, self.begin)
            return
        self.frames, self.paints = [], []
        self.initial = self.desk.metrics()['media_bytes']
        self.started = time.perf_counter()
        self.active = True
        self.root.after(50, self.poll)

    def poll(self):
        assert time.perf_counter() - self.started < 18, 'Page replay stalled'
        if self.index >= 90:
            self.root.after(2100, self.finish)
        else:
            self.root.after(50, self.poll)

    def finish(self):
        self.active = False
        target = page(self, self.offset // 8 + 89)
        assert not ImageChops.difference(self.previous, target).getbbox(), self.offset
        assert self.frames and len(self.paints) > 1
        interval = max(b - a for a, b in zip(self.paints, self.paints[1:]))
        print(json.dumps(dict(offset=self.offset, steps=self.index, exact=True,
                              media_bytes=self.desk.metrics()['media_bytes'] - self.initial,
                              first_video=next((i for i, k in self.frames if k == b'H'), None),
                              callbacks=len(self.paints), max_gap_ms=round(interval*1000, 2))), flush=True)
        self.prepare()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--viewer', action='store_true', help='Use hidden Tk and loopback TLS')
    if parser.parse_args().viewer:
        run('auto', 0, (1280, 720), refresh=60, workload=PageJumps())
    else:
        scene = Scene()
        cases = {i*8: probe(scene, i) for i in range(1, 135)}
        assert set(cases.values()) <= {b'F', b'H'}
        print(json.dumps(dict(jumps=len(cases), exact=sum(k == b'F' for k in cases.values()),
                              video_offsets=[y for y, k in cases.items() if k == b'H'])))
