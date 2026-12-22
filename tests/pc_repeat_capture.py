"""Reproduce a new, pixel-identical DXGI surface followed by idle and cursor ticks."""
import argparse
import hashlib
import statistics
import time

from PIL import Image, ImageChops
from windows.office_adaptive import AdaptiveEncoder
from windows.pc_desktop import Decoder


def play(first, strategy, frozen):
    # An unmarked equal image keeps the previous snapshot and forces a new
    # comparison on each tick. The marked path can reuse it after verification.
    replacement = first.copy()
    replacement._handy_frozen = frozen
    e = AdaptiveEncoder(enable_video=True)
    e.mobile_tiles = e.mobile_60 = True
    e.configure_strategy('office', 4096)
    try:
        e.encode(first, now=0)
        packets = [e.encode(first, now=.45)]
        if e.lossy or not packets[0]:
            raise AssertionError('expected an exact initial frame')
        e.configure_strategy(strategy, 4096)
        samples = []
        for tick in range(24):
            point = (32 + tick // 3, 7, True)
            start = time.perf_counter_ns()
            frames = e.encode(replacement, point, now=.50 + tick / 60)
            samples.append(time.perf_counter_ns() - start)
            if len(frames) != int(tick % 3 == 0):
                raise AssertionError('missed or duplicated pointer update')
            packets.append(frames)
        edit = replacement.copy()
        edit.putpixel((edit.width - 1, edit.height - 1), (22, 29, 30))
        edit._handy_frozen = True
        packets.append(e.encode(edit, point, now=.95))
        decoder = Decoder()
        for i, group in enumerate(packets):
            for kind, raw in group:
                decoder.decode(kind, raw)
            if i in (0, 24, 25):
                expected = edit if i == 25 else first
                if ImageChops.difference(decoder.snapshot, expected).getbbox():
                    raise AssertionError('pixels changed or last edit missed')
        return packets, sum(samples) / len(samples) / 1e6
    finally:
        e.close()


def compare(size, strategy):
    image = Image.new('RGB', size, (22, 29, 31))
    for y in range(8, image.height - 24, 19):
        image.paste('#d0d2dd', (40, y, image.width - 83 - y % 57, y + 2))
    image._handy_frozen = True
    records = {False: [], True: []}
    reference = None
    for i in range(4):
        for frozen in ((False, True) if i % 2 == 0 else (True, False)):
            packets, elapsed = play(image, strategy, frozen)
            if reference is None:
                reference = packets
            elif packets != reference:
                raise AssertionError('payload or send tick differs')
            records[frozen].append(elapsed)
    wire = b''.join(kind + raw for group in reference for kind, raw in group)
    print(f'{size[0]}x{size[1]}', strategy, len(wire), hashlib.sha256(wire).hexdigest()[:16],
          *(f'{statistics.median(times):.4f}' for times in records.values()), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='also check odd widths and tablet sizes')
    sizes = [(1920, 1080)]
    if parser.parse_args().all:
        sizes += [(1366, 768), (1661, 1080), (1180, 820), (2560, 1440)]
    print('size strategy bytes sha256_prefix rescanned_ms verified_reuse_ms')
    for size in sizes:
        for mode in ('office', 'auto'):
            compare(size, mode)
