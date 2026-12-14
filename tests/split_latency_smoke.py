"""Real TLS on 127.0.0.1 with a generated screen, fake input and disposable files.

Run python -m tests.split_latency_smoke --output split.json from the source root.
Times end when the fake application receives a key. No OS input, screen,
network outside loopback, display or clipboard access is used.
"""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import queue
import statistics
import struct
import tempfile
import threading
import time
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from tests.office_workload_benchmark import Settings, Workload
from tests.test_office_server import FakeCapture, FakeInput, b64, receive, send, service, until
from tests.test_office_session_v2 import FakeDisplay
from tests.test_office_session_v3 import configured
from tests.test_office_split import authenticate, input_socket
from windows import file_transfer
from windows.office_delta import HEADER

FPS = 30
SIZE = (1920, 1080)
EVENT_INTERVAL = .010
BLOCK_LIMIT = 6
LENGTH = struct.Struct('!I')
clock = time.perf_counter


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


class Application(FakeInput):
    def __init__(self):
        super().__init__()
        self.applied = queue.Queue()

    def apply(self, value):
        received = clock()
        super().apply(value)
        self.applied.put((received, value))


class Display(FakeDisplay):
    async def configure(self, width, height, enabled=True):
        check((width, height) == SIZE and not enabled, 'unexpected synthetic display configuration')
        return dict(width=width, height=height, adapted=False, reason='disabled')


class Capture(FakeCapture):
    def __init__(self):
        super().__init__()
        self.finished = threading.Event()
        self.source = Workload(Settings(size=SIZE, fps=FPS), 'coding')

    async def read(self):
        self.reads += 1
        return await asyncio.to_thread(self.source.frame, self.reads-1)

    def close(self):
        super().close()
        self.finished.set()


class Screen:
    def __init__(self):
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.progress = (0, 0, 0)

    def read(self, sock):
        count = size = batches = 0
        while not self.stop.is_set():
            kind, body = receive(sock)
            if kind == b'J':
                if body['type'] == 'ping':
                    send(sock, dict(type='pong'))
                check(body['type'] != 'error', 'display stream rejected')
                continue
            check(kind in (b'V', b'F', b'H'), 'unexpected media payload')
            size += len(body)
            if body[1] & 2:
                send(sock, dict(type='ack', sequence=struct.unpack_from('!I', body, 2)[0]))
                batches += 1
                if kind != b'F' or len(body) > HEADER.size:
                    count += 1
                self.progress = (count, size, batches)
                if count >= 8:
                    self.ready.set()


@contextmanager
def receiver(root):
    # The shared test fixture binds exclusively to 127.0.0.1:0. It creates
    # and pins ephemeral identities and never loads any existing paired state.
    fixture = service.__wrapped__(root)
    state = next(fixture)
    try:
        host = state[0]
        capture, app = Capture(), Application()
        host.display_factory = host.readonly_display_factory = lambda _: Display()
        host.capture_factory = lambda: capture
        host.input_factory = lambda: app
        host.fps = FPS
        yield state, app, capture
    finally:
        next(fixture, None)


@contextmanager
def channels(state, pool):
    root, stream = state[-1], Screen()
    with state[1]() as sock:
        nonce = authenticate(sock, root, 'adaptive-v4')
        send(sock, configured(role='display', display=True, input=True, width=SIZE[0], height=SIZE[1],
                              strategy='auto', video=True, rate_kbps=4096, tile_codec='dict-v1'))
        kind, ready = receive(sock)
        check(kind == b'J' and ready['type'] == 'ready' and ready['codec'] == 'adaptive-v4',
              'display handshake failed')
        task = pool.submit(stream.read, sock)
        try:
            check(stream.ready.wait(3), 'no synthetic display progress')
            with input_socket(state, nonce) as side:
                worker = state[0]._split_sessions[nonce].worker
                try:
                    yield side, stream
                finally:
                    stream.stop.set()
                    task.result(timeout=3)
            check(worker.finished.wait(2) and not worker.failed.is_set(), 'input owner did not stop cleanly')
        finally:
            stream.stop.set()


def _exact(sock, count):
    data = bytearray()
    while len(data) < count:
        part = sock.recv(count-len(data))
        check(part, 'incomplete download')
        data.extend(part)
    return bytes(data)


def _transfer(state, operation, data):
    root = state[-1]
    name = operation+'.bin'
    with state[1]() as sock:
        sock.settimeout(BLOCK_LIMIT+2)
        hello = until(sock, 'hello')
        key = serialization.load_der_private_key((root/'client.pk8').read_bytes(), password=None)
        plain = 'LRO1\n' + hello['host'] + '\n' + hello['nonce'] + '\nfiles-v2'
        signature = key.sign(plain.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
        send(sock, dict(type='auth', codec='files-v2', cert=b64((root/'client.der').read_bytes()),
                        signature=b64(signature)))
        check(receive(sock) == (b'J', dict(type='files', scope='transfer', writable=True)),
              'unexpected transfer scope')
        request = dict(type=operation, root='transfer', path=[], name=name)
        finish = dict(type='finish', size=len(data), sha256=hashlib.sha256(data).hexdigest())
        if operation == 'upload':
            send(sock, dict(request, size=len(data)))
            check(receive(sock) == (b'J', dict(type='accept')), 'upload rejected')
            for i in range(0, len(data), file_transfer.CHUNK):
                chunk = data[i:i+file_transfer.CHUNK]
                sock.sendall(LENGTH.pack(len(chunk))+chunk)
            sock.sendall(bytes(4))
            send(sock, finish)
            check(receive(sock) == (b'J', dict(type='saved', name=name)), 'upload not committed')
            check((root/'Transfers'/name).read_bytes() == data, 'uploaded bytes differ')
        else:
            send(sock, request)
            check(receive(sock) == (b'J', dict(type='download', size=len(data))), 'download rejected')
            offset = 0
            while (n := LENGTH.unpack(_exact(sock, 4))[0]):
                check(n <= file_transfer.CHUNK and offset+n <= len(data), 'invalid chunk size')
                check(_exact(sock, n) == data[offset:offset+n], 'downloaded bytes differ')
                offset += n
            check(offset == len(data) and receive(sock) == (b'J', finish), 'download checksum mismatch')


class DiskBlock:
    """Hold only the second read/write in the existing transfer worker pool."""

    def __init__(self):
        self.disk = file_transfer._disk
        self.entered = {name: threading.Event() for name in ('read', 'write')}
        self.counts = dict(read=0, write=0)
        self.go = threading.Event()
        self.threads = {}

    async def dispatch(self, call, *args, **kwargs):
        kind = getattr(call, '__name__', '')
        if kind in self.counts:
            self.counts[kind] += 1
            if self.counts[kind] == 2:
                def held():
                    self.threads[kind] = threading.get_ident()
                    self.entered[kind].set()
                    check(self.go.wait(BLOCK_LIMIT), 'file block exceeded deadline')
                    return call(*args, **kwargs)
                return await self.disk(held)
        return await self.disk(call, *args, **kwargs)


def _measure(sock, app, stream, samples, deadline):
    before, bytes_before, batches_before = stream.progress
    start = clock()
    latencies = []
    for index in range(samples):
        check(clock() < deadline, 'input deadline exceeded')
        event = dict(type='key', code=0x11e, down=index % 2 == 0)
        sent = clock()
        send(sock, event)
        applied, observed = app.applied.get(timeout=1)
        check(observed == event and applied >= sent, 'lost, stale or reordered fake input')
        latencies.append((applied-sent)*1000)
        time.sleep(max(0, start+(index+1)*EVENT_INTERVAL-clock()))
    end = clock()
    after, bytes_after, batches_after = stream.progress
    check(after > before and bytes_after > bytes_before, 'screen stalled during input')
    return dict(samples=samples, duration_ms=(end-start)*1000, median_ms=statistics.median(latencies),
                p95_ms=sorted(latencies)[math.ceil(.95*samples)-1], max_ms=max(latencies),
                media_updates=batches_after-batches_before, pixel_frames=after-before,
                media_bytes=bytes_after-bytes_before)


def run(samples=100):
    if type(samples) is not int or not 24 <= samples <= 160 or samples % 2:
        raise ValueError('choose an even number of key events between 24 and 160')
    if not __debug__:
        raise RuntimeError('test fixture assertions require Python without -O')
    deadline = clock()+20
    report = dict(transport='127.0.0.1 TLS', screen=SIZE, target_fps=FPS,
                  endpoint='before TLS send to fake application apply', interval_ms=EVENT_INTERVAL*1000)
    with tempfile.TemporaryDirectory(prefix='handy-split-') as directory:
        root = Path(directory)
        with receiver(root) as (state, app, capture), ThreadPoolExecutor(3) as pool:
            folder = file_transfer.transfer_folder(root)
            upload, download = (bytes([value])*(2*file_transfer.CHUNK+37) for value in (42, 85))
            (folder/'download.bin').write_bytes(download)
            with channels(state, pool) as (side, screen):
                _measure(side, app, screen, 24, deadline)  # Exclude first-use initialization.
                report['baseline'] = _measure(side, app, screen, samples, deadline)
                gate = DiskBlock()
                with patch.object(file_transfer, '_disk', gate.dispatch):
                    tasks = [pool.submit(_transfer, state, 'upload', upload),
                             pool.submit(_transfer, state, 'download', download)]
                    try:
                        for event in gate.entered.values():
                            if not event.wait(2):
                                for task in tasks:
                                    if task.done():
                                        task.result()
                                raise RuntimeError('both file workers did not reach the gate')
                        check(len(set(gate.threads.values())) == 2, 'file operations did not overlap')
                        started = clock()
                        report['blocked'] = _measure(side, app, screen, samples, deadline)
                        report['both_blocked_ms'] = (clock()-started)*1000
                        check(not any(task.done() for task in tasks), 'a transfer exited during measurement')
                    finally:
                        gate.go.set()
                    for task in tasks:
                        task.result(timeout=3)
                    report.update(verified_transfers=len(tasks), transfers=gate.counts, bytes_each=len(upload))
                # Close with one held synthetic key. The per-session owner must
                # send its matching release without resetting other owners.
                held = dict(type='key', code=0x11e, down=True)
                send(side, held)
                check(app.applied.get(timeout=1)[1] == held, 'missing final synthetic press')
            check(app.applied.get(timeout=1)[1] == dict(held, down=False), 'missing disconnect release')
            check(capture.finished.wait(2), 'synthetic capture did not close')
            check(len(app.events) == 26+samples*2 and app.applied.empty(), 'unexpected fake input events')
            report['released'] = True
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=100, help='even, per condition (24 to 160)')
    parser.add_argument('--output', type=Path, help='optional JSON report')
    args = parser.parse_args(argv)
    try:
        result = run(args.samples)
    except ValueError as exc:
        parser.error(str(exc))
    raw = json.dumps(result, indent=2)
    print(raw)
    if args.output:
        args.output.write_text(raw+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
