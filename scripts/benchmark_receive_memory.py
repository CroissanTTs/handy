"""Opt-in Windows receiver probe for A-072. No network, Tk, input device, clipboard or capture.

Run in each checkout with the same Pillow/PyAV environment, for example:
  python -B scripts/benchmark_receive_memory.py --audit
  python -B scripts/benchmark_receive_memory.py --viewport scaled
Generate the corpus in a child process so the measured receiver never owns encoder
buffers. Audit runs hash full RGB frame/preview pixels separately from timing.
Compare identical packet hashes only. Publication is into a queue, not to a monitor.
"""
import argparse
import base64
import ctypes as ct
import hashlib
import io
import json
from pathlib import Path
import queue
from statistics import median
import subprocess
import sys
import threading
from time import perf_counter, sleep
from types import SimpleNamespace
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.pc_receiver_fixture import AVC, SIZE, document, gradient, scroll_frame, video_plane
from windows import pc_desktop as pc
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, PATCH
from windows.office_input_queue import LatestInputQueue

FPS = 60


def patch(slot, x, y, data=None, basis=None):
    if data is None:
        source, payload = 0, b''
    elif basis is None:
        source, payload = 257, zlib.compress(data, 3)
    else:
        codec = zlib.compressobj(3, zdict=basis)
        source, payload = slot, codec.compress(data) + codec.flush()
    return PATCH.pack(x, y, 64, 64, slot | (source << 16), len(payload)) + payload


def tiles(seq, blocks, x=0, y=0):
    return HEADER.pack(1, 2, seq, *SIZE, x, y, 1, 0, len(blocks)) + b''.join(blocks)


def fixture():
    stream = io.BytesIO()
    document(0).save(stream, 'JPEG', quality=87)
    first = stream.getvalue()

    def preview(n):
        return VIDEO_HEADER.pack(1, 3, n, *SIZE, 0, 0, 0, len(first)) + first

    seq = 1
    yield 'preview', b'V', preview(seq)
    basis = None
    for step in range(48):
        seq += 1
        fresh = bytes([step, 33, 181]) * 4096
        yield 'edit', b'F', tiles(seq, [patch(1, 78 + step, 54, fresh, basis)])
        basis = fresh
    for step in range(48):
        seq += 1
        offset = 32 * (step + 1 if step < 24 else 47-step)
        frame = scroll_frame(seq, 0., 0, document(offset), 32 if step < 24 else -32)
        yield 'scroll', b'F', frame.chunks[0]

    # 256 simultaneous slots. Overwrite each slot using its own prior bytes.
    bases = [None] * 256
    for stage in ('fill', 'reference', 'dictionary'):
        for i in range(16):
            seq += 1
            blocks = []
            for slot in range(256):
                data = None
                if stage != 'reference':
                    data = bytes([i, slot, 65 if stage == 'fill' else 192]) * 4096
                blocks.append(patch(slot + 1, 64*(slot % 16), 64*(slot // 16), data, bases[slot]))
                if data is not None:
                    bases[slot] = data
            yield stage, b'F', tiles(seq, blocks)
    encoder, base = AVC(), gradient()
    for step in range(60):
        seq += 1
        yield 'video', b'H', encoder.frame(seq, 0., step, video_plane(base, step, step)).chunks[0]
    yield 'cursor', b'F', tiles(seq + 1, [], 173, 71)
    yield 'after', b'F', tiles(seq + 2, [patch(1, 103, 79, b'\x1b\x76\xe4'*4096)])
    yield 'resume', b'V', preview(seq + 3)


class Memory(ct.Structure):
    """Own-process PROCESS_MEMORY_COUNTERS_EX in MiB, without forcing collection."""
    _fields_ = [('cb', ct.c_uint32), ('faults', ct.c_uint32)] + [
        (name, ct.c_size_t) for name in 'peak_ws ws pp p pnp np charge peak_charge private'.split()]

    def __init__(self):
        super().__init__()
        self.cb = ct.sizeof(self)
        self.read = ct.WinDLL('kernel32', use_last_error=True).K32GetProcessMemoryInfo
        self.read.argtypes = [ct.c_void_p, ct.POINTER(Memory), ct.c_uint32]
        self.read.restype = ct.c_int

    def snapshot(self):
        if not self.read(-1, ct.byref(self), self.cb):
            raise ct.WinError(ct.get_last_error())
        return [round(v / 1048576, 2) for v in (self.private, self.ws, self.peak_charge, self.peak_ws)]


class MediaQueue(queue.Queue):
    """Retirement is complete when the worker asks for its next packet."""
    def __init__(self):
        super().__init__(maxsize=4)
        self.retired = threading.Event()
        self.retiring = False

    def get(self, *args, **kwargs):
        if self.retiring and kwargs.get('block', True):
            self.retiring = False
            self.retired.set()
        value = super().get(*args, **kwargs)
        if value is pc.RETIRE_DECODER:
            self.retiring = True
        return value


class Session(pc.Desktop):
    def __init__(self, scaled):
        stop = threading.Event()
        super().__init__(SimpleNamespace(cancelled=stop, cancel=stop.set), ack_on_paint=True)
        self.receiver = pc.ReceiverFeatures(dict(platform='macos', codec='adaptive-v4',
            capabilities=['input', 'input-v1', 'h264', 'display-pause-v1']))
        self.viewport = (1280, 720) if scaled else SIZE
        self.pause_supported = self.split_input = self.dict_tiles = True
        self._media_commands = LatestInputQueue(256)
        self._packets = MediaQueue()
        self.last = None
        self.worker = threading.Thread(target=self._decode,
            args=(self._packets, SimpleNamespace(notify=lambda: None)), daemon=True)
        self.worker.start()

    def push_picture(self, stage, kind, raw, digest=None):
        start = perf_counter()
        self._queue_picture(kind, raw)
        seq, image, cursor = self.frames.get(timeout=4)
        elapsed = (perf_counter()-start)*1000
        assert seq == int.from_bytes(raw[2:6], 'big') and image.size == SIZE
        if stage == 'cursor':
            assert self.last is image and cursor == (173, 71, True)
        if stage == 'after':
            assert self.last is not image and image.getpixel((103, 79)) == (27, 118, 228)
        if digest is not None:
            digest.update(seq.to_bytes(4, 'big'))
            digest.update(image.tobytes())
            if self.viewport != SIZE:
                assert self.preview[0] is image
                digest.update(self.preview[1].tobytes())
        self.last = image
        assert self.presented(seq)
        assert self._take_media() == [dict(type='ack', sequence=seq)]
        return elapsed

    def switch(self, paused):
        held = dict(type='key', code=17, down=True)
        if paused:
            self.send(held)
            assert self._take_commands() == [held]
        self.set_foreground(not paused)
        assert self._take_media() == [dict(type='display_pause', paused=paused)]
        if paused:
            assert self._take_commands() == [dict(held, down=False)]
            assert self._packets.retired.wait(3)
        self._display_paused(dict(type='display_paused', paused=paused))
        self.send(held)
        assert not self._take_commands() and self.frames.empty() and self.preview == (None, None)
        if paused:
            try:
                self._queue_picture(b'F', tiles(404, []))
            except pc.PeerError:
                return
            raise AssertionError('hidden media accepted')

    def finish(self):
        self.cancel()
        self._packets.put_nowait(None)
        self.worker.join(2)
        assert not self.worker.is_alive() and not self.error
        self.last = None


def run(memory, packets, *, audit, idle, scaled):
    digest = hashlib.sha256() if audit else None
    results = {'start': memory.snapshot()}
    primary = Session(scaled)
    times, history, sizes = {}, {}, {}
    current = None
    for stage, kind, raw in packets[:-1]:
        if current != stage:
            current, start = stage, perf_counter()
        if not audit:
            remaining = start + len(times.get(stage, ()))/FPS - perf_counter()
            if remaining > 0:
                sleep(remaining)
        ms = primary.push_picture(stage, kind, raw, digest)
        times.setdefault(stage, []).append(ms)
        history.setdefault(stage, []).append(memory.snapshot())
        sizes[stage] = sizes.get(stage, 0) + len(raw)+5
        if stage == 'video':
            results['video_delivery_fps'] = round(len(times[stage])/(perf_counter()-start + 1/FPS), 2)
    sleep(idle)
    results['idle'] = memory.snapshot()
    visible = primary.last
    primary.switch(True)
    results['paused'] = memory.snapshot()
    secondary = Session(scaled)
    secondary.push_picture(*packets[0])
    results['secondary_active'] = memory.snapshot()
    assert visible is primary.last
    secondary.switch(True)
    primary.switch(False)
    results['resume_ms'] = round(primary.push_picture(*packets[-1], digest), 3)
    assert primary.last is not visible
    del visible
    shortcut = [dict(type='key', code=k, down=down) for k, down in
                ((91, True), (86, True), (86, False), (91, False))]
    for _ in range(2):
        assert primary.send_actions(shortcut) and primary._take_commands() == shortcut
    results['resumed'] = memory.snapshot()
    secondary.finish()
    primary.finish()
    del secondary, primary
    results['disconnected'] = memory.snapshot()
    sleep(idle)
    results['settled'] = memory.snapshot()
    if digest:
        return {'frames': sum(map(len, times.values()))+1, 'pixels': digest.hexdigest()}
    for stage, samples in times.items():
        rows = list(zip(*history[stage]))
        results[stage] = dict(frames=len(samples), wire=sizes[stage], median_ms=round(median(samples), 3),
            p95_ms=round(sorted(samples)[int(.95*(len(samples)-1))], 3),
            median_mem=[round(median(col), 2) for col in rows[:2]], last_mem=history[stage][-1])
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit', action='store_true', help='Untimed full-frame comparison run')
    parser.add_argument('--viewport', choices=['native', 'scaled'], default='native')
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--idle', type=float, default=5.)
    parser.add_argument('--generate', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.rounds <= 10 or not 0 <= args.idle <= 30:
        parser.error('enable assertions, use 1–10 rounds and 0–30 seconds idle')
    if args.generate:
        for stage, kind, raw in fixture():
            print(stage, kind.decode(), base64.b64encode(raw).decode())
        return
    corpus = subprocess.check_output([sys.executable, '-B', __file__, '--generate'])
    packets = [(name.decode(), kind, base64.b64decode(raw, validate=True))
               for name, kind, raw in (line.split() for line in corpus.splitlines())]
    result = dict(viewport=args.viewport, size=SIZE, input_sha256=hashlib.sha256(corpus).hexdigest(),
                  receiver_sha256=hashlib.sha256((ROOT/'windows/pc_desktop.py').read_bytes()).hexdigest(),
                  target_fps=FPS, idle=0 if args.audit else args.idle,
                  mib=['private', 'working_set', 'process_peak_commit', 'process_peak_working_set'])
    del corpus
    memory = Memory()
    result['cycles'] = [run(memory, packets, audit=args.audit, idle=result['idle'],
                             scaled=args.viewport == 'scaled') for _ in range(1 if args.audit else args.rounds)]
    print(json.dumps(result, separators=(',', ':')))


if __name__ == '__main__':
    main()
