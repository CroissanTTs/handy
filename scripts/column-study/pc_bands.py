"""Opt-in synthetic comparison of an exact RC 30 scan. No screen, peer or network."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import mean
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import cffi
import nanoarrow as na
from PIL import Image

HERE = Path(__file__).resolve().parent
RC30 = 'd2504130e9c8cfab86119eefc816df1c72a6b23a'


def load_peer(folder):
    if any(name == 'windows' or name.startswith('windows.') for name in sys.modules):
        raise RuntimeError('Run in a fresh Python process')
    target = folder / 'windows'
    target.mkdir()
    for name in ('__init__', 'office_budget', 'office_delta', 'office_adaptive'):
        src = 'windows/' + name + '.py'
        (folder / src).write_bytes(subprocess.check_output(
            ['git', '--no-replace-objects', 'show', RC30 + ':' + src],
            cwd=HERE, env=dict(os.environ, GIT_NO_LAZY_FETCH='1')))
    sys.path.insert(0, str(folder))
    try:
        from windows import office_delta, office_adaptive
        for name, module in sys.modules.items():
            if name == 'windows' or name.startswith('windows.'):
                if Path(module.__file__).resolve().parent != target.resolve():
                    raise RuntimeError('Unexpected module ' + name)
        return SimpleNamespace(delta=office_delta, encoder=office_adaptive.AdaptiveEncoder)
    finally:
        del sys.path[0]


def library_options(platform):
    if platform == 'darwin':
        return '.dylib', ['-fPIC', '-dynamiclib']
    if platform == 'win32':
        return '.dll', ['-shared']
    raise ValueError('The comparison supports macOS and Windows hosts')


class Native:
    def __init__(self, folder):
        self.ffi = ffi = cffi.FFI()
        ffi.cdef("""
            int study_bands(const unsigned char *, size_t, const unsigned char *, size_t,
                            unsigned, unsigned, unsigned *);
            void study_usage(uint64_t *);
        """)
        suffix, flags = library_options(sys.platform)
        c = folder / ('bands_c' + suffix)
        subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O3', *flags,
                        '-I', HERE.parent / 'mobile-lab', HERE / 'pc_bands.c', '-o', c],
                       cwd=folder, check=True)
        lib = folder / ('bands_rust' + suffix)
        subprocess.run(['rustc', '--edition=2021', '--crate-type=cdylib', '-C', 'opt-level=3',
                        '-C', 'codegen-units=1', '-C', 'overflow-checks=yes', '-C', 'panic=abort',
                        HERE / 'pc_bands.rs', '-o', lib], cwd=folder, check=True)
        self.c = ffi.dlopen(str(c))
        try:
            self.rust = ffi.dlopen(str(lib))
        except OSError:
            ffi.dlclose(self.c)
            raise
        self.kernels = {'c': self.c.study_bands, 'rust': self.rust.study_bands}
        self.native_calls = self.fallbacks = 0

    def close(self):
        # Release both handles before Windows removes the working directory.
        self.kernels.clear()
        self.ffi.dlclose(self.rust)
        self.ffi.dlclose(self.c)

    def usage(self):
        if sys.platform != 'darwin':
            return (0,) * 4
        values = self.ffi.new('uint64_t[4]')
        self.c.study_usage(values)
        return tuple(values)

    def borrow(self, image, copy):
        # Only called with an immutable, synthetic Pillow RGB image. Keep owner,
        # view and buffer alive through the native call. Do not keep its address.
        owner = na.c_array(image)
        view = owner.view()
        pixels = image.width * image.height
        if (view.storage_type != 'fixed_size_list' or view.length != pixels or view.n_children != 1
                or view.offset or view.null_count):
            raise ValueError('Unexpected pixel list')
        data = view.child(0)
        if (data.storage_type != 'uint8' or data.length != 4 * pixels or data.offset
                or data.null_count or data.n_buffers != 2):
            raise ValueError('Unexpected pixel format')
        mem = memoryview(data.buffer(1))
        if not mem.c_contiguous or mem.nbytes != pixels * 4 or mem.itemsize != 1:
            raise ValueError('Not packed RGBX')
        buf = bytes(mem) if copy else mem
        ptr = self.ffi.from_buffer('const unsigned char[]', buf)
        return ptr, owner, view, data, buf

    def scanner(self, original, mode):
        if mode == 'rc30':
            return original
        scan = self.kernels['c' if mode == 'copy' else mode]
        ffi = self.ffi

        def fallback(old, new):
            self.fallbacks += 1
            return original(old, new)

        def changed(old, new):
            w, h = old.size
            if (old.mode != 'RGB' or new.mode != 'RGB' or new.size != old.size
                    or w * h < 512 * 512 or max(w, h) > 4096
                    or not all(getattr(im, '_handy_frozen', False) for im in (old, new))):
                return fallback(old, new)
            # Match the RC 30 motion shortcut. Samples may force work, never skip it.
            before, after = old.load(), new.load()
            hits = 0
            for y in range(h // 32, h, h // 16):
                if any(before[x, y] != after[x, y] for x in range(w // 16, w, w // 8)):
                    hits += 1
                    if hits >= 3:
                        return [(0, h)]
            try:
                a, b = self.borrow(old, mode == 'copy'), self.borrow(new, mode == 'copy')
            except (AttributeError, BufferError, TypeError, ValueError, RuntimeError, OverflowError, OSError):
                return fallback(old, new)
            out = ffi.new('unsigned int[8]')
            n = scan(a[0], len(a[0]), b[0], len(b[0]), w, h, out)
            self.native_calls += 1
            if n == -1:
                return [(0, h)]
            if not 0 <= n <= 4:
                raise ValueError('Invalid native result')
            return [(out[2*i], out[2*i+1]) for i in range(n)]

        return changed


def picture(width, height):
    image = Image.new('RGB', (width, height), (22, 29, 31))
    for y in range(8, height - 24, 19):
        image.paste('#d0d2dd', (40, y, width - 83 - y % 57, y + 2))
    image._handy_frozen = True
    return image


def run(peer, native, mode, size, pattern, strategy, count):
    if count < 24 or count % 24 or pattern not in ('once', 'renewal', 'equal', 'edge'):
        raise ValueError('Expected a whole number of 24-tick periods')
    first = picture(*size)
    second = first.copy()
    if pattern == 'edge':
        second.putpixel((size[0] - 1, size[1] - 1), (22, 29, 30))
    second._handy_frozen = True
    encoder = peer.encoder(enable_video=False)
    original = peer.delta._changed_bands
    try:
        encoder.mobile_tiles = encoder.mobile_60 = True
        encoder.configure_strategy('office', 4096)
        encoder.encode(first, now=0)
        if not encoder.encode(first, now=.45) or encoder.lossy:
            raise ValueError('No exact initial desktop')
        encoder.configure_strategy(strategy, 4096)
        peer.delta._changed_bands = native.scanner(original, mode)
        native.native_calls = native.fallbacks = 0
        results = []
        start_usage = native.usage()
        t, cpu = time.perf_counter_ns(), time.process_time_ns()
        for i in range(count):
            phase = i // 24 if pattern == 'renewal' else i
            frame = second if pattern == 'once' or phase % 2 == 0 else first
            point = (32 + i // 3 % 8, 7, True)
            results.append(encoder.encode(frame, point, now=.50 + i / 60))
        cpu = time.process_time_ns() - cpu
        t = time.perf_counter_ns() - t
        nj, insns, cycles, pcycles = [b - a for b, a in zip(native.usage(), start_usage)]
        packets = hashlib.sha256()
        for i, batch in enumerate(results):
            if len(batch) != int(pattern == 'edge' or i % 3 == 0):
                raise ValueError('Unexpected change in send tick')
            packets.update(len(batch).to_bytes(4, 'little'))
            for kind, raw in batch:
                packets.update(kind + len(raw).to_bytes(4, 'little') + raw)
        scale = 1e6 * count
        return dict(mode=mode, pattern=pattern, size=size, strategy=strategy, samples=count,
                    sent_ticks=sum(map(bool, results)), packets=packets.hexdigest(),
                    native_calls=native.native_calls, fallbacks=native.fallbacks,
                    cpu_ms=cpu / scale, elapsed_ms=t / scale,
                    mJ=nj / scale if nj > 0 else None,
                    million_instructions=insns / scale if insns > 0 else None,
                    performance_core_share=pcycles / cycles if cycles > 0 else None)
    finally:
        peer.delta._changed_bands = original
        encoder.close()


def order():
    # Four rotations. Each arm occupies every position and follows every other arm once.
    names = dict(a='rc30', b='c', c='rust', d='copy')
    return [names[k] for block in ('abdc', 'bcad', 'cdba', 'dacb') for k in block]


def check_packets(rows):
    if [row['mode'] for row in rows] != order():
        raise ValueError('Incomplete or unbalanced sequence')
    first = rows[0]
    common = {key: first[key] for key in ('size', 'strategy', 'samples', 'pattern', 'packets')}
    n, pattern = first['samples'], first['pattern']
    if n < 24 or n % 24 or pattern not in ('once', 'renewal', 'equal', 'edge'):
        raise ValueError('Invalid sample set')
    calls = {'once': 1, 'renewal': n // 24}.get(pattern, n)
    ticks = n if pattern == 'edge' else n // 3
    for row in rows:
        if (any(row[k] != v for k, v in common.items()) or row['sent_ticks'] != ticks
                or row['fallbacks'] or row['native_calls'] != (0 if row['mode'] == 'rc30' else calls)):
            raise ValueError('Different inputs, updates, native coverage or output')
    return dict(**common, updates=ticks, comparisons=calls)


def summarize(rows):
    common = check_packets(rows)
    metrics = {}
    for key in ('cpu_ms', 'elapsed_ms', 'mJ', 'million_instructions', 'performance_core_share'):
        missing = False
        for row in rows:
            value = row[key]
            if value is None and key not in ('cpu_ms', 'elapsed_ms'):
                missing = True
            elif (type(value) not in (float, int) or not math.isfinite(value)
                  or not (0 <= value <= 1 if key == 'performance_core_share' else value > 0)):
                raise ValueError('Invalid ' + key)
        if not missing:
            metrics[key] = {mode: mean(r[key] for r in rows if r['mode'] == mode)
                            for mode in ('rc30', 'c', 'rust', 'copy')}
    return dict(**common, metrics=metrics)


SIZES = [(1180, 820), (1366, 768), (1661, 1080), (1920, 1080), (2560, 1440)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pattern', choices=['renewal', 'equal', 'edge'])
    parser.add_argument('--width', type=int, choices=[w for w, _ in SIZES], default=1920)
    parser.add_argument('--strategy', choices=['auto', 'office'], default='auto')
    parser.add_argument('--rows', action='store_true', help='include per-run measurements')
    args = parser.parse_args()
    size = next(s for s in SIZES if s[0] == args.width)
    count = 9600 if args.pattern == 'renewal' else 720
    if sys.platform == 'darwin':
        os.nice(max(0, 19 - os.nice(0)))
    with tempfile.TemporaryDirectory(prefix='handy-bands-') as tmp:
        folder = Path(tmp)
        peer = load_peer(folder)
        native = Native(folder)

        def batch(samples):
            return [run(peer, native, mode, size, args.pattern, args.strategy, samples) for mode in order()]

        try:
            # Windows CPU accounting can be too coarse for the short warm-up.
            check_packets(batch(24))
            rows = batch(count)
            result = summarize(rows)
            if args.rows:
                result['rows'] = rows
        finally:
            native.close()
        print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
