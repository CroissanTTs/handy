"""Explicit loopback exercise. No real display, input, user data or network peer.

python -m pytest -s tests/pc_continuity_smoke.py
Set HANDY_SMOKE_SECONDS=1800 for the sustained run. This measures the Python
protocol pipeline to consumption of decoded frames, not Tk paint or a Mac.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from queue import Empty
import statistics
import time

from PIL import Image, ImageDraw

from tests.test_office_server import FakeCapture, service
from tests.test_office_session_v2 import FakeDisplay
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from windows.pc_client import Peer, StreamLost
from windows.pc_pairing import Access
from windows.pc_desktop import Desktop, configuration


class Document(FakeCapture):
    """A static 1080p document, local animation and a changing line at 10 Hz."""
    def __init__(self):
        super().__init__()
        self.base = Image.new('RGB', (1920, 1080), '#f9fbff')
        draw = ImageDraw.Draw(self.base)
        for y in range(40, 900, 32):
            for x in range(90, 1800 - ((y * 41) % 377), 130):
                draw.text((x, y), 'Handy 0123456789', fill='#142d46')
        self.due = time.monotonic()

    async def read(self):
        await asyncio.sleep(max(0, self.due - time.monotonic()))
        self.due = max(self.due + .1, time.monotonic())
        self.reads += 1
        image = self.base.copy()
        draw = ImageDraw.Draw(image)
        draw.text((100, 924), 'Output ' + 'text ' * (1 + self.reads % 40), fill='#152839')
        x = 104 + 28 * (self.reads % 8)
        draw.ellipse((x, 964, x+18, 982), fill='#087f67')
        return image, (0, 0, False)


class Screen(FakeDisplay):
    async def configure(self, width, height, enabled=True):
        assert not enabled
        return dict(width=1920, height=1080, adapted=False, reason='disabled')


def report(**values):
    print(json.dumps(values, sort_keys=True), flush=True)


def test_continuity(service):
    seconds = int(os.environ.get('HANDY_SMOKE_SECONDS', '5'))
    assert 1 <= seconds <= 86400
    receiver, _, _, _, inputs, _, data = service
    assert receiver.host == '127.0.0.1'
    receiver.display_factory = lambda _: Screen()
    receiver.capture_factory = Document
    peer = scoped(service, Access(control=True))
    warm = []
    intervals = []
    latencies = []
    with ThreadPoolExecutor(1) as pool:
        for i in range(10):
            if i:
                peer = Peer(data / 'client', receiver.host, receiver.port)
                peer.prepare(lambda _: None)
            desk = Desktop(peer, ack_on_paint=True)
            started = time.perf_counter()
            task = pool.submit(desk.run, configuration('office'))
            try:
                def take():
                    try:
                        seq, pixels, _ = desk.frames.get(timeout=4)
                    except Empty:
                        if task.done():
                            task.result()
                        raise
                    assert pixels.size == (1920, 1080)
                    assert desk.presented(seq)
                    return time.perf_counter()

                mark = take()
                warm.append(round((mark - started) * 1000, 1))
                assert desk.receiver.supports('input')
                assert not desk.receiver.supports('files-v1')
                if i == 9:
                    report(connected=10, first_frame_ms=warm, duration_goal_s=seconds)
                    prev = mark
                    next_key = mark
                    next_report = mark + 60
                    while prev - mark < seconds:
                        if prev >= next_key:
                            event = dict(type='text', text='Handy 混合输入 👋 ' + str(len(latencies)))
                            t = time.perf_counter()
                            desk.send(event)
                            wait_for(lambda: inputs and inputs[-1].events and inputs[-1].events[-1] == event)
                            latencies.append(round((time.perf_counter() - t) * 1000, 2))
                            next_key += 5
                        now = take()
                        intervals.append(round((now - prev) * 1000, 2))
                        prev = now
                        if now >= next_report:
                            report(elapsed_s=round(now-mark), frames=len(intervals), max_gap_ms=max(intervals))
                            next_report += 60
                    stats = desk.metrics()
                    report(elapsed_s=round(prev-mark, 2), media_bytes=stats['media_bytes'],
                           received_bytes=stats['received_bytes'], sent_bytes=stats['sent_bytes'],
                           frames=stats['presented_frames'], skipped=stats['skipped'],
                           max_gap_ms=max(intervals), median_gap_ms=statistics.median(intervals),
                           p95_gap_ms=sorted(intervals)[int(.95*(len(intervals)-1))],
                           input_probes=len(latencies), max_input_observed_ms=max(latencies))
                desk.send(dict(type='key', code=65, down=True))
                wait_for(lambda: inputs and inputs[-1].events and inputs[-1].events[-1].get('down') is True)
                current = inputs[-1]
                assert not task.done(), 'disconnected before explicit cancellation'
            finally:
                peer.cancel()
            wait_for(lambda: not receiver._collaborators and current.events[-1].get('down') is False)
            failure = task.exception(timeout=4)
            assert failure is None or isinstance(failure, (OSError, EOFError, StreamLost)), type(failure)
            assert current.events[-1] == dict(type='key', code=65, down=False)
    report(released_on_disconnect=10)
    assert max(intervals) < 1000
