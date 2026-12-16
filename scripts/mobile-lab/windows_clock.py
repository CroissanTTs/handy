"""One synthetic PC session on macOS, using only the reviewed Windows sender."""
import asyncio
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
from time import monotonic
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir
from measures import windows_clock


class Source:
    def __init__(self, root, hz):
        from PIL import Image
        data = json.loads((root/'scene.json').read_text())
        if hz not in (30, 60) or data['icons'] < 1200:
            raise ValueError('Expected the portable code source')
        self.x, self.y = data['x'], data['y']
        self.hz, self.started, self.closed = hz, None, False

        def load(name, width, height, count):
            raw = (root/name).read_bytes()
            size = width*height*4
            if len(raw) != size*count:
                raise ValueError('Invalid synthetic input')
            return [Image.frombytes('RGB', (width, height), raw[i:i+size], 'raw', 'BGRX')
                    for i in range(0, len(raw), size)]

        self.image, = load('editor', 1920, 1080, 1)
        self.icons = load('icons', 48, 48, data['icons'])
        self.rows = load('rows', data['width'], data['height'], data['rows'])
        check = json.loads((ROOT/'docs/benchmarks/handy-field-source-v1.json').read_text())
        cases = [r for r in check['frames'] if r['scene'] in ('coding', 'source60')]
        if len(cases) != 6 or any(hashlib.sha256(self.picture(r['tick'], r['hz']).tobytes()).hexdigest()
                                   != r['sha256'] for r in cases):
            raise ValueError('Expected identical portable source')
        self.source = check['id']

    def picture(self, tick, hz):
        image = self.image.copy()
        image.paste(self.icons[tick % len(self.icons)], (1864, 9))
        image.paste(self.rows[(tick*8//hz) % len(self.rows)], (self.x, self.y))
        image._handy_frozen = True
        return image

    async def read(self):
        now = monotonic()
        if self.started is None:
            self.started = now
        return self.picture(int((now - self.started)*self.hz), self.hz), (0, 0, False)

    def close(self):
        self.closed = True


class Display:
    async def configure(self, width, height, enabled=True):
        return dict(width=1920, height=1080, adapted=False, reason='disabled')

    async def close(self):
        pass


class Trace:
    def __init__(self, receiver):
        self.packets, self.feedback, self.config = [], [], []
        self.pending, self.peak = {}, 0
        original_read, original_write = receiver._read, receiver._write

        async def read(reader):
            request = await original_read(reader)
            if request['type'] == 'config':
                self.config.append([request.get(k) for k in ('role', 'strategy', 'rate_kbps', 'tile_codec')])
            if request['type'] == 'ack':
                now = monotonic()
                self.feedback.append([now, 1000*(now - self.pending.pop(request['sequence']))])
            return request

        async def write(writer, lock, kind, value, *args, **kwargs):
            media = kind in (b'F', b'V', b'H')
            if media and value[1] & 2:
                seq, = struct.unpack_from('!I', value, 2)
                self.pending[seq] = monotonic()
                self.peak = max(self.peak, len(self.pending))
            await original_write(writer, lock, kind, value, *args, **kwargs)
            if media:
                self.packets.append([monotonic(), len(value)+5, kind.decode('ascii')])

        receiver._read, receiver._write = read, write


@contextmanager
def temporary_peer(path, service):
    # The reviewed pytest fixture generates a temporary host, uses FakeInput
    # and stops the TLS listener when the generator is resumed.
    fixture = service.__wrapped__(path)
    endpoint = next(fixture)
    receiver = endpoint[0]
    try:
        if (receiver.host != '127.0.0.1' or not receiver.pc_split or receiver.fps != 60
                or receiver.mobile_clipboard is not None):
            raise ValueError('Expected only a synthetic PC service')
        receiver.display_factory = receiver.readonly_display_factory = lambda _: Display()
        yield endpoint
    finally:
        next(fixture, None)


async def match_pair(endpoint, client, nonce, proof):
    receiver, _, _, captures, inputs, _, _ = endpoint
    deadline = monotonic() + 11
    while monotonic() < deadline and client.returncode is None:
        reviews = receiver.pc_pairs.reviews()
        if reviews and proof.is_file():
            item, = reviews
            expected = hashlib.sha256((nonce+'|'+item['check']).encode()).digest()
            if (receiver.host != '127.0.0.1' or captures or inputs or item['address'] != '127.0.0.1'
                    or proof.is_symlink() or proof.read_bytes() != expected
                    or not receiver.pc_pairs.decide(item['id'], True)):
                raise ValueError('Synthetic pairing failed')
            return
        await asyncio.sleep(.02)
    raise ValueError('Missing fresh synthetic proof')


async def synthetic_trial(root, service, source):
    receiver, _, _, captures, _, _, work = service

    def capture():
        captures.append(source)
        return source

    receiver.capture_factory = capture
    trace = Trace(receiver)
    nonce = str(uuid4())
    leaf = hashlib.sha256((work/'host.der').read_bytes()).hexdigest()
    async with Bridge(receiver.port, 4, 10000) as link:
        env = dict(PATH=os.environ['PATH'], LAB_WINDOWS='1', LAB_LEAF=leaf, LAB_PORT=str(link.local),
                   LAB_CLOCK_DIR=str(work), LAB_NONCE=nonce)
        client = await asyncio.create_subprocess_exec(root/'clock-sink', env=env, stderr=asyncio.subprocess.DEVNULL)
        try:
            await match_pair(service, client, nonce, work/'proof')
            if await asyncio.wait_for(client.wait(), timeout=36) or link.failed or link.count != 3:
                raise ValueError('Incomplete PC session')
        finally:
            if client.returncode is None:
                client.kill()
                await client.wait()
    data = json.loads((work/'sink.json').read_text())
    return trace, data, link


def measure(folder, scene, revision, service):
    root = check_output_dir(folder)
    hz = {'coding': 30, 'source60': 60}.get(scene)
    if (root/'device').exists() or not hz:
        raise ValueError('Only an idle lab with synthetic 30/60 Hz code')
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        source = Source(root, hz)
        sink = root/'clock-sink'
        if not sink.is_file() or sink.is_symlink() or sink.stat().st_uid != os.getuid():
            raise ValueError('Build the local clock sink first')
        with tempfile.TemporaryDirectory(dir=root, prefix='pc-') as tmp:
            with temporary_peer(Path(tmp), service) as endpoint:
                trace, data, link = asyncio.run(synthetic_trial(root, endpoint, source))
            _, _, _, captures, inputs, _, _ = endpoint
            events = [v for target in inputs for v in target.events]
            if (captures != [source] or not source.closed or data.get('split') is not True
                    or events != [dict(type='text', text='Handy 端侧合成校验')]
                    or trace.config != [['display', 'auto', 4096, 'dict-v1']]):
                raise ValueError('Invalid fixture or settings')
            row = windows_clock(hz, trace.packets, trace.feedback, data, link.down.delivered,
                                link.up.delivered, trace.peak)
            row.update(ms_rtt=link.rtt, kbps_down=link.kbps, kbps_media=4096, fps_limit=60,
                       revision=revision, source=source.source)
        line = json.dumps(row)
        target = root/'windows-clock.jsonl'
        if target.is_symlink():
            raise ValueError('Unexpected summary link')
        with target.open('a') as out:
            print(line, file=out)
        print(line)
