"""Measure CPU work after a synthetic DXGI Map. No device, capture or network."""
import argparse
import ctypes
import inspect
import math
import random
import statistics
import time

from PIL import Image, ImageChops
from windows import office_delta as delta, office_dxgi as dxgi


def cases(old):
    w, h = old.size
    yield 'idle', old
    yield 'duplicate', old
    edited = old.copy()
    last = w-1, h-1
    edited.putpixel(last, tuple(255-v for v in edited.getpixel(last)))
    yield 'single', edited
    repaint = Image.new('RGB', old.size, (220, 160, 123))
    shifted = repaint.copy()
    shifted.paste(old.crop((0, 11, w, h)), (0, 0))
    yield 'scroll-mobile', shifted
    yield 'scroll-pc', shifted
    yield 'repaint', repaint


def surface(image, pitch, filler):
    # Deliberately vary the ignored fourth byte and padding between surfaces.
    raw = bytearray(image.tobytes('raw', 'BGRX', pitch, 1))
    raw[3::4] = bytes([filler]) * (len(raw) // 4)
    return (ctypes.c_uint8 * len(raw)).from_buffer(raw)


def measure(size, samples=40):
    w, h = size
    pitch = (4*w + 255) // 256 * 256
    rgb = Image.frombytes('RGB', size, random.Random(67112).randbytes(w*h*3))
    first = surface(rgb, pitch, 0)
    old = dxgi._pixels(dxgi._Mapped(ctypes.addressof(first), pitch, len(first)), size)
    # Older hosts use no PC hint. The same file can measure an RC 30 checkout.
    has_pc_hint = 'pc_hint' in inspect.signature(delta.FrameChange).parameters
    for name, image in cases(rgb):
        data = surface(image, pitch, 177)
        mapped = dxgi._Mapped(ctypes.addressof(data), pitch, len(data))
        expected = ImageChops.difference(rgb, image).getbbox()
        scroll = name.startswith('scroll-')
        shift = (0, 11, 0, 0, w, h-11) if scroll else None
        options = {}
        if name == 'scroll-mobile':
            options['hint'] = shift
        if name == 'scroll-pc' and has_pc_hint:
            options['pc_hint'] = shift
        times = []
        for tick in range(-3, samples):
            start = time.perf_counter_ns()
            new = old if name == 'idle' else dxgi._pixels(mapped, size)
            read = time.perf_counter_ns()
            retained = delta.snapshot(new)
            kept = time.perf_counter_ns()
            change = delta.FrameChange(old, new, **options)
            compared = time.perf_counter_ns()
            move = change.scroll if scroll else None
            done = time.perf_counter_ns()
            if retained is not new or change.box != expected or move != shift:
                raise AssertionError((size, name, 'snapshot, changed bounds or scroll mismatch'))
            if (new is old) != (name == 'idle'):
                raise AssertionError((size, name, 'unexpected frame reuse'))
            if tick >= 0:
                times.append((0 if name == 'idle' else read-start, kept-read, compared-kept,
                              done-compared if scroll else 0, done-start))
            if tick == samples-1:
                data[0] ^= 255
                if new.tobytes() != image.tobytes() or old.tobytes() != rgb.tobytes():
                    raise AssertionError((size, name, 'mapped storage leaked into RGB'))
            del new, retained, change
        columns = list(zip(*times))
        medians = tuple(statistics.median(col) / 1e6 for col in columns)
        p95 = sorted(columns[-1])[math.ceil(samples * .95)-1] / 1e6
        yield name, medians, p95


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='measure five desktop sizes')
    sizes = [(1920, 1080)]
    if parser.parse_args().all:
        sizes = [(1280, 720), (1366, 768), (1661, 1080), (1920, 1080), (2560, 1440)]
    print('width height case read_ms retain_ms diff_ms scroll_ms total_ms total_p95_ms')
    for size in sizes:
        for name, medians, tail in measure(size):
            print(*size, name, *(round(v, 5) for v in (*medians, tail)), flush=True)
