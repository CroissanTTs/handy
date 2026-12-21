"""Compare two COPY implementations with identical generated frames and no network."""
import argparse
import gc
import hashlib
import io
import math
import random
import statistics
import time
from unittest.mock import patch

from PIL import Image, ImageChops

from windows import pc_desktop
from windows.office_delta import COPY, HEADER, PATCH, TILE


def panes(w, h):
    return {
        'full': (0, 0, w, h),
        'fixed': (0, 32, w, h - 84),
        'wide': (w // 16, 25, w - w // 8, h - 53),
        'threshold': (w // 8, 0, w - w // 5, h - h // 32),
        'mid': (w // 4, 12, w * 2 // 3, h - 50),
        'narrow': (w // 2, 32, 192, h - 64),
    }


def sequence(size, pane, *, count=8, step=9):
    """Slide a rectangle up and back, with real PNG patches on the exposed edge."""
    rng = random.Random(8619)
    x, y, w, h = pane
    desktop = Image.frombytes('RGB', size, rng.randbytes(math.prod(size) * 3))
    tall = h + step * count
    paper = Image.frombytes('RGB', (w, tall), rng.randbytes(w * tall * 3))
    desktop.paste(paper.crop((0, 0, w, h)), (x, y))
    frames = []
    for i in range(count * 2):
        up = i < count
        index = i + 1 if up else count * 2 - i - 1
        sy, dy = (y + step, y) if up else (y, y + step)
        row = y + h - step if up else y
        offset = step * index + row - y
        blocks = []
        for left in range(0, w, TILE):
            right = min(left + TILE, w)
            tile = paper.crop((left, offset, right, offset + step))
            buf = io.BytesIO()
            tile.save(buf, 'PNG', compress_level=1)
            data = buf.getvalue()
            blocks.append(PATCH.pack(x + left, row, right - left, step, 1 + left // TILE, len(data)) + data)
        header = HEADER.pack(1, 2, i + 1, *size, 0, 0, 0, 1, len(blocks))
        raw = header + COPY.pack(x, sy, x, dy, w, h - step) + b''.join(blocks)
        frames.append((index * step, raw))
    return desktop, paper, frames


def reference(image, source, target, *, published):
    if published:
        image = image.copy()
    image.paste(image.crop(source), target)
    return image


def decoder(first):
    d = pc_desktop.Decoder(source_platform='macos')
    d.snapshot = d.canvas = first
    return d


def validate(first, paper, frames, pane):
    x, y, w, h = pane
    d = decoder(first)
    expected = first.copy()
    for offset, raw in frames:
        previous = d.snapshot
        _, image, _ = d.decode(b'F', raw)
        if ImageChops.difference(previous, expected).getbbox():
            raise AssertionError('the previous published frame changed')
        expected.paste(paper.crop((0, offset, w, offset + h)), (x, y))
        if ImageChops.difference(image, expected).getbbox():
            raise AssertionError('frame differs from original pixels')


def measure(first, frames):
    gc.collect()
    d = decoder(first)
    samples = []
    for _ in range(5):
        for _, raw in frames:
            start = time.perf_counter_ns()
            # The previous result stays live while decode runs.
            result = d.decode(b'F', raw)
            samples.append((time.perf_counter_ns() - start) * 1e-6)
    if ImageChops.difference(first, result[1]).getbbox():
        raise AssertionError('round trip changed the first frame')
    return statistics.median(samples), sorted(samples)[math.ceil(.95 * len(samples)) - 1]


def compare(size, name, pane):
    first, paper, frames = sequence(size, pane)
    methods = [reference, pc_desktop._move_region]
    for method in methods:
        with patch.object(pc_desktop, '_move_region', method):
            validate(first, paper, frames, pane)
    del paper
    results = {method: [] for method in methods}
    for i in range(4):
        for method in methods if i % 2 == 0 else reversed(methods):
            with patch.object(pc_desktop, '_move_region', method):
                results[method].append(measure(first, frames))
    elapsed = [statistics.median(samples) for m in methods for samples in zip(*results[m])]
    payload = b''.join(raw for _, raw in frames)
    print(f'{size[0]}x{size[1]}', name, len(payload), hashlib.sha256(payload).hexdigest()[:12],
          *(f'{ms:.3f}' for ms in elapsed), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='all 18 geometry and size combinations')
    wide = parser.parse_args().all
    print('size pane bytes sha256_prefix ref_p50_ms ref_p95_ms new_p50_ms new_p95_ms')
    for size in ([(1366, 768), (1661, 1080), (1920, 1080)] if wide else [(1920, 1080)]):
        for name, pane in panes(*size).items():
            if wide or name in ('full', 'narrow'):
                compare(size, name, pane)
