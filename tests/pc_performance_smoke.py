"""Opt-in hidden Tk/TLS benchmark. Uses only generated pixels and fake input.

Run with the repo on PYTHONPATH. Use --refresh 0, 30 or 60 to test the
controller-local display setting. This measures submission to Tk's idle queue,
not physical display scanout, a remote network or the OS screen capture API.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import statistics
import tempfile
import threading
import time
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from tests.pc_window_smoke import Hidden
from tests.test_office_server import FakeCapture, FakeInput, service
from tests.test_office_session_v2 import FakeDisplay
from tests.test_pc_remote import approved, wait_for
from windows import device_profiles, pc_pairing, pc_picture, pc_viewer
from windows.pc_desktop import Desktop, configuration
from windows.pc_viewer import Viewer
from windows.office_budget import ALLOWED_RATES


SIZE = (1920, 1080)
SCENES = ('static', 'typing', 'cursor', 'scroll', 'motion')
clock = time.perf_counter


class Display(FakeDisplay):
    async def configure(self, width, height, enabled=True):
        assert not enabled
        return dict(width=SIZE[0], height=SIZE[1], adapted=False, reason='disabled')


class Scene(FakeCapture):
    def __init__(self):
        super().__init__()
        self.current = 'static'
        self.cursor = (0, 0, False)
        self.page = Image.new('RGB', (1920, 2160), '#121d30')
        draw = ImageDraw.Draw(self.page)
        for row in range(96):
            draw.text((80, 24 * row), f'{row:03d}   ' + 'Handy   Adaptive desktop    0123456789    ' * 5,
                      fill=('#e0e6f1' if row % 2 else '#8ad1cf'))
        self.base = self.page.crop((0, 0, *SIZE))
        self.motion = Image.new('RGB', (240, 135))
        self.motion.putdata([((x * 5 + y) % 256, (y * 4 + x) % 256, (x + y) % 256)
                             for y in range(135) for x in range(240)])

    async def read(self):
        self.reads += 1
        n, mode = self.reads, self.current
        if mode == 'typing':
            image = self.base.copy()
            draw = ImageDraw.Draw(image)
            draw.rectangle((80, 560, 800, 600), fill='#0f2132')
            draw.text((90, 570), f'{n:05d}  ' + 'Generating text ' * (1 + n % 5), fill='#8ad1cf')
        elif mode == 'scroll':
            top = (n * 8) % 1080
            image = self.page.crop((0, top, 1920, top + 1080))
        elif mode == 'motion':
            # A generated panning gradient, deliberately not a real movie.
            from PIL import ImageChops
            image = ImageChops.offset(self.motion, n, n // 3).resize(SIZE, Image.Resampling.NEAREST)
        else:
            image = self.base
        return image, self.cursor


@patch.object(tk.Tk, 'readprofile', lambda *_: None)
@patch.object(device_profiles, 'warm_up', lambda: None)
@patch.object(device_profiles, 'local_kind', lambda: 'laptop')
@patch.object(pc_viewer, 'WindowMessages', lambda *a, **kw: Mock(enabled=False, shortcut_gate=None, win_shortcuts=False))
def run(strategy, seconds, viewport, rate=4096, refresh=0, *, workload=None):
    if refresh not in pc_picture.LIMITS:
        raise ValueError('Unknown local display rate')
    scene = Scene() if workload is None else workload
    issued, applied, echoed = {}, {}, {}
    records, errors = [], []

    class Input(FakeInput):
        def apply(self, event):
            super().apply(event)
            if workload is not None:
                workload.input(event)
            if event['type'] == 'move_abs':
                applied[event['x']] = clock()
                scene.cursor = event['x'], event['y'], True

    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda typ, value, tb: (errors.append(value), root.quit())
    with tempfile.TemporaryDirectory() as folder, patch.object(tk, 'Toplevel', Hidden):
        gen = service.__wrapped__(Path(folder))
        receiver = next(gen)[0]
        receiver.capture_factory = lambda: scene
        receiver.input_factory = Input
        receiver.display_factory = lambda _: Display()
        receiver.readonly_display_factory = lambda _: Display()
        try:
            if workload is not None:
                workload.setup(receiver)
            peer = approved((receiver, Path(folder)))
            assert peer.address == '127.0.0.1'
            pin = pc_pairing.read_map(peer.data/'pc-peers.json')[peer.address]
            selection = pc_picture.select(peer.data, peer.address, pin)
            if not selection or not pc_picture.save(peer.data, selection, pc_picture.Preference(refresh=refresh)):
                raise RuntimeError('Could not store the test display profile')
            desk = Desktop(peer, ack_on_paint=True, device_hints=True)
            config = configuration(strategy, rate=rate)
            job = SimpleNamespace(peer=peer, done=threading.Event(), error=None)
            hub = SimpleNamespace(window=root, data=peer.data, viewers={}, closed=True)
            with ThreadPoolExecutor(1) as pool:
                started = clock()
                task = pool.submit(desk.run, config)
                viewer = None
                try:
                    wait_for(lambda: task.done() or not desk.frames.empty(), seconds=8)
                    if task.done():
                        task.result()
                        raise RuntimeError('Missing first frame')
                    viewer = Viewer(hub, desk, job, config)
                    hub.viewers[peer.address] = viewer
                    assert viewer.paint_clock.period == (1 / refresh if refresh else 0)
                    assert 'refresh' not in viewer.config and viewer.config['strategy'] == strategy
                    viewer.bounds = lambda: viewport
                    viewer.canvas.winfo_pointerxy = lambda: (-1, -1)
                    presented = desk.presented
                    def observe(sequence):
                        accepted = presented(sequence)
                        if accepted:
                            now = clock()
                            records.append((now, sequence))
                            if workload is not None:
                                workload.paint(now, viewer.frame[1])
                            x, _, visible = viewer.frame[2]
                            if visible and x in applied:
                                echoed.setdefault(x, now)
                        return accepted
                    desk.presented = observe
                    if getattr(workload, 'timing', None) is not None:
                        workload.timing.viewer(viewer)
                    def move():
                        if scene.current == 'cursor':
                            x = len(issued) + 1
                            issued[x] = clock()
                            desk.send(dict(type='move_abs', x=x, y=300))
                            root.after(16, move)
                    def begin(index):
                        if task.done():
                            task.result()
                            raise RuntimeError('Premature disconnect')
                        scene.current = SCENES[index]
                        if scene.current == 'cursor':
                            move()
                        root.after(700 if index else 1600, sample, index)
                    def sample(index):
                        root.after(round(seconds * 1000), finish, index, clock(), len(records), desk.metrics())
                    def finish(index, start, offset, before):
                        elapsed = clock() - start
                        stats = desk.metrics()
                        points = [start] + [value[0] for value in records[offset:]] + [start+elapsed]
                        gaps = sorted(round((b-a)*1000, 1) for a,b in zip(points,points[1:]))
                        moving = SCENES[index] != 'static'
                        print(json.dumps(dict(scene=SCENES[index], codec=desk.status.get('status_codec'),
                                              rate=rate, strategy=strategy, refresh=refresh, span_s=round(elapsed,3),
                                              frames=len(records)-offset,
                                              max_gap_ms=gaps[-1] if moving else None,
                                              p95_gap_ms=gaps[int(.95*(len(gaps)-1))] if moving else None,
                                              presented_fps=round((len(records)-offset)/elapsed, 1),
                                              sample_bytes=stats['media_bytes']-before['media_bytes'],
                                              rx_bytes=stats['received_bytes']-before['received_bytes'],
                                              tx_bytes=stats['sent_bytes']-before['sent_bytes'],
                                              media_kib_s=round((stats['media_bytes']-before['media_bytes'])/1024/elapsed, 2),
                                              decode_ms=stats['decode_ms'], local_ms=stats['local_ms'],
                                              coalesced=stats['skipped']-before['skipped'])), flush=True)
                        if index == len(SCENES)-1:
                            root.quit()
                        else:
                            begin(index+1)
                    if workload is None:
                        root.after(1, begin, 0)
                    else:
                        workload.start(root, desk, refresh)
                    root.mainloop()
                    if errors:
                        raise errors[0]
                    if task.done():
                        task.result()
                        raise RuntimeError('Disconnected')
                    if workload is not None:
                        assert records, 'No painted frames'
                        return
                    assert records and echoed, 'No displayed cursor feedback'
                    print(json.dumps(dict(first_ms=round(1000 * (records[0][0]-started)),
                                          input_median_ms=round(1000 * statistics.median(applied[x]-issued[x] for x in applied), 2),
                                          echo_median_ms=round(1000 * statistics.median(echoed[x]-issued[x] for x in echoed), 2),
                                          echoed=len(echoed), sent=len(issued))))
                finally:
                    if viewer is not None:
                        viewer.close()
                    peer.cancel()
        finally:
            next(gen, None)  # Run the fixture's receiver.stop() after its yield.
            root.destroy()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--strategy', choices=['office', 'auto', 'video'], default='auto')
    parser.add_argument('--seconds', type=float, default=3)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--rate', type=int, choices=ALLOWED_RATES, default=4096)
    parser.add_argument('--refresh', type=int, choices=pc_picture.LIMITS, default=0,
                        help='Local presentation limit in frames/s. 0 selects automatic.')
    args = parser.parse_args()
    if not 1 <= args.seconds <= 20:
        parser.error('Choose a duration from 1 to 20 seconds per scene')
    run(args.strategy, args.seconds, SIZE if args.native else (1280, 720), args.rate, args.refresh)
