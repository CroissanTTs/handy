"""Offline RC 30 CPU study for A-064. Run from the Git checkout with python -B.

Optional lab dependency: PyArrow. No screen, sockets, GPU, installation or Rust.
The encoder always comes from the pinned local Git object, not the live checkout.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

from PIL import Image
import pyarrow as pa

RC30 = 'd2504130e9c8cfab86119eefc816df1c72a6b23a'
SIZES = ((1920, 1080), (1180, 820), (1366, 768), (1661, 1080), (2560, 1440))
MODES = ('rc30', 'direct', 'blocks', 'copy')
ORDER = [MODES[i] for row in ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1)) for i in row]


def load_peer(folder):
    if any(name == 'windows' or name.startswith('windows.') for name in sys.modules):
        raise RuntimeError('Use a fresh process')
    root = folder / 'windows'
    root.mkdir()
    for name in ('__init__', 'office_budget', 'office_delta', 'office_adaptive', 'office_dxgi'):
        blob = RC30 + ':windows/' + name + '.py'
        (root / (name + '.py')).write_bytes(subprocess.check_output(
            ['git', '--no-replace-objects', 'cat-file', 'blob', blob],
            env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0')))
    sys.path.insert(0, str(folder))
    try:
        from windows import office_adaptive, office_delta, office_dxgi
        for module in (office_adaptive, office_delta, office_dxgi):
            if Path(module.__file__).resolve().parent != root.resolve():
                raise RuntimeError('Wrong encoder')
        return office_adaptive.AdaptiveEncoder, office_delta, office_dxgi
    finally:
        del sys.path[0]


def borrow(image):
    # The exported buffer keeps its owner alive. Only use frozen test images.
    if image.mode != 'RGB' or not getattr(image, '_handy_frozen', False):
        raise ValueError('Not immutable RGB')
    owner = pa.array(image)
    count = image.width * image.height
    if not (pa.types.is_fixed_size_list(owner.type) and owner.type.list_size == 4
            and owner.type.value_field.name == 'RGB' and owner.type.value_type == pa.uint8()
            and len(owner) == count and owner.offset == owner.null_count == 0):
        raise ValueError('Unexpected list')
    pixels = owner.values
    if (len(pixels) != 4 * count or pixels.offset or pixels.null_count
            or len(pixels.buffers()) != 2):
        raise ValueError('Unexpected child')
    buf = pixels.buffers()[1]
    if buf is None or buf.size != 4 * count or not buf.is_cpu or buf.is_mutable:
        raise ValueError('Expected a contiguous read-only RGBX buffer')
    return buf


def copied(buf):
    return pa.py_buffer(buf.to_pybytes())


class Scanner:
    def __init__(self, original, mode):
        self.original, self.mode = original, mode
        self.calls = self.fallbacks = 0

    def fallback(self, old, new):
        self.fallbacks += 1
        return self.original(old, new)

    def __call__(self, old, new):
        width, height = old.size
        full = [(0, height)]
        if (new.size != old.size or width * height < 512 * 512 or max(width, height) > 4096
                or any(im.mode != 'RGB' or not getattr(im, '_handy_frozen', False) for im in (old, new))):
            return self.fallback(old, new)
        # Match the RC 30 shortcut: only return a full diff on sampled motion.
        a, b = old.load(), new.load()
        hits = 0
        for y in range(height // 32, height, height // 16):
            if any(a[x, y] != b[x, y] for x in range(width // 16, width, width // 8)):
                hits += 1
                if hits >= 3:
                    return full
        try:
            left, right = borrow(old), borrow(new)
            if self.mode == 'copy':
                left, right = copied(left), copied(right)
            bands, dirty = [], 0
            stride = width * 4
            step = 131072 // stride
            for top in range(0, height, step):
                bottom = min(height, top + step)
                offset, length = top * stride, (bottom - top) * stride
                x, y = left.slice(offset, length), right.slice(offset, length)
                if self.mode == 'blocks':
                    x, y = copied(x), copied(y)
                if x.equals(y):
                    continue
                dirty += bottom - top
                if bands and bands[-1][1] == top:
                    bands[-1] = bands[-1][0], bottom
                else:
                    bands.append((top, bottom))
                if dirty * 8 > height or len(bands) > 4:
                    bands = full
                    break
        except (AttributeError, BufferError, ValueError, TypeError, RuntimeError, OverflowError, OSError):
            return self.fallback(old, new)
        self.calls += 1
        return bands


def picture(size):
    width, height = size
    frame = Image.new('RGB', size, (22, 29, 31))
    for y in range(8, height-24, 19):
        frame.paste('#d0d2dd', (40, y, width - 83 - y % 57, y+2))
    frame._handy_frozen = True
    return frame


def trial(peer, mode, size, strategy, pattern, count):
    encoder_type, delta, _ = peer
    first = picture(size)
    second = first.copy()
    if pattern == 'edge':
        second.putpixel((size[0]-1, size[1]-1), (22, 29, 30))
    second._handy_frozen = True
    encoder = encoder_type(enable_video=False)
    original = delta._changed_bands
    scan = Scanner(original, mode)
    try:
        encoder.mobile_tiles = encoder.mobile_60 = True
        encoder.configure_strategy('office', 4096)
        encoder.encode(first, now=0)
        if not encoder.encode(first, now=.45) or encoder.lossy:
            raise ValueError('No exact initial frame')
        encoder.configure_strategy(strategy, 4096)
        if mode != 'rc30':
            delta._changed_bands = scan
        output = []
        start, cpu = time.perf_counter_ns(), time.process_time_ns()
        for tick in range(count):
            phase = tick // 24 if pattern == 'renewal' else tick
            frame = second if phase % 2 == 0 else first
            point = (32 + tick // 3 % 8, 7, True)
            output.append(encoder.encode(frame, point, now=.50 + tick / 60))
        cpu_ms = (time.process_time_ns()-cpu) / (1e6 * count)
        elapsed_ms = (time.perf_counter_ns()-start) / (1e6 * count)
        digest = hashlib.sha256()
        for i, batch in enumerate(output):
            if len(batch) != int(pattern == 'edge' or i % 3 == 0):
                raise ValueError('Send cadence changed')
            digest.update(len(batch).to_bytes(4, 'little'))
            for kind, raw in batch:
                digest.update(kind + len(raw).to_bytes(4, 'little') + raw)
        checks = count // 24 if pattern == 'renewal' else count
        if scan.fallbacks or scan.calls != (0 if mode == 'rc30' else checks):
            raise ValueError('Unexpected comparison count or fallback')
        return dict(mode=mode, cpu_ms=cpu_ms, elapsed_ms=elapsed_ms, packets=digest.hexdigest(),
                    comparisons=scan.calls, updates=sum(map(bool, output)))
    finally:
        delta._changed_bands = original
        encoder.close()


def compare(peer, size, strategy, pattern, detail=False):
    samples = 9600 if pattern == 'renewal' else 720
    for count in (24, samples):
        rows = [trial(peer, mode, size, strategy, pattern, count) for mode in ORDER]
        if len({r['packets'] for r in rows}) != 1:
            raise ValueError('Packets differ')
    summary = dict(size=size, strategy=strategy, pattern=pattern, samples=samples,
                   packets=rows[0]['packets'], updates=rows[0]['updates'])
    for name in ('cpu_ms', 'elapsed_ms'):
        if any(r[name] <= 0 for r in rows):
            raise ValueError('Timer resolution insufficient')
        summary[name] = {m: statistics.mean(r[name] for r in rows if r['mode'] == m) for m in MODES}
    if detail:
        summary['rows'] = rows
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='five auto sizes and 1080p office')
    parser.add_argument('--rows', action='store_true')
    args = parser.parse_args()
    groups = [(SIZES[0], 'auto')]
    if args.all:
        groups += [(s, 'auto') for s in SIZES[1:]] + [(SIZES[0], 'office')]
    with tempfile.TemporaryDirectory(prefix='handy-rows-') as tmp:
        peer = load_peer(Path(tmp))
        for size, strategy in groups:
            for pattern in ('renewal', 'equal', 'edge'):
                result = compare(peer, size, strategy, pattern, args.rows)
                print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == '__main__':
    main()
