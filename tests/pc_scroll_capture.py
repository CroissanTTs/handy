"""Isolated mobile 60 Hz and PC scroll fixtures. No screen, input, or network access."""
import argparse
from contextlib import nullcontext
import hashlib
import random
import statistics
import time
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw
from windows.office_adaptive import AdaptiveEncoder
from windows.office_delta import FrameChange
from windows.pc_desktop import Decoder


def captures(size):
    """Generated strokes scroll by 11 pixels, reverse, then add one unrelated edit."""
    w, h = size
    left, top = w // 10, h // 12
    width, height = w - 2 * left, h - 2 * top
    paper = Image.new('RGB', (width, height + 88), '#1a1b1e')
    pen = ImageDraw.Draw(paper)
    rng = random.Random(8892)
    for y in range(0, paper.height, 23):
        for start in range(0, width - 21, 89):
            if rng.random() < .25:
                continue
            for i in range(rng.randint(2, 12)):
                x = start + 6 * i
                pen.rectangle((x, y, x + rng.randint(1, 4), y + rng.randint(4, 12)),
                              fill=rng.choice(['#ecac54', '#757575', '#dddddd', '#79adb7']))
    offsets = [*range(9), *range(7, -1, -1), 1, 2]
    for tick, offset in enumerate(offsets):
        y = 11 * offset
        frame = Image.new('RGB', size, '#28282d')
        frame.paste(paper.crop((0, y, width, y + height)), (left, top))
        if tick == 18:
            frame.putpixel((3, 1), (40, 41, 45))
        frame._handy_frozen = True
        yield frame


def play(size, strategy, *, pc=False, dictionary=False):
    source = captures(size)
    first = next(source)
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.mobile_60 = not pc
    encoder.pc_tiles = pc
    encoder.dict_tiles = dictionary
    encoder.pc_cadence = pc and dictionary
    encoder.configure_strategy('office', 4096)
    try:
        encoder.encode(first, now=0)
        packets = [encoder.encode(first, now=.45)]
        encoder.configure_strategy(strategy, 4096)
        samples = []
        for tick, frame in enumerate(source, start=1):
            start = time.perf_counter_ns()
            group = encoder.encode(frame, (tick, tick, True), now=.50 + tick / 60)
            samples.append(time.perf_counter_ns() - start)
            packets.append(group)
        return packets, statistics.median(samples) / 1e6
    finally:
        encoder.close()


def compare(size, strategy, pc, dictionary):
    timings = {False: [], True: []}
    baseline = None
    for i in range(4):
        for optimized in ((False, True) if i % 2 == 0 else (True, False)):
            with nullcontext() if optimized else patch.object(FrameChange, '_repeated_scroll', lambda *_: False):
                packets, elapsed = play(size, strategy, pc=pc, dictionary=dictionary)
            if baseline is None:
                baseline = packets
            if packets != baseline:
                raise AssertionError('Payload or send tick changed')
            timings[optimized].append(elapsed)
    decoder = Decoder(dict_tiles=dictionary)
    digest = hashlib.sha256()
    for group, frame in zip(baseline, captures(size), strict=True):
        for kind, body in group:
            digest.update(kind + body)
            decoder.decode(kind, body)
        if decoder.snapshot is None or ImageChops.difference(decoder.snapshot, frame).getbbox():
            raise AssertionError('Decoded pixels differ from source')
    channel = ('pc' if pc else 'mobile') + ('+dict' if dictionary else '')
    print(*size, strategy, channel, *(round(statistics.median(v), 4) for v in timings.values()),
          digest.hexdigest(), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--pc', action='store_true', help='use the PC tile path offered to Apple clients')
    parser.add_argument('--dictionary', action='store_true', help='enable the negotiated tile dictionary')
    args = parser.parse_args()
    sizes = [(1280, 720), (1366, 768), (1661, 1080), (1920, 1080), (2560, 1440)]
    for resolution in sizes if args.all else [(1920, 1080)]:
        for mode in ('office', 'auto'):
            compare(resolution, mode, args.pc, args.dictionary)
