"""Verify and summarize an ABBA + BAAB native-write comparison from SurfaceStudy."""
import argparse
import json
import math
from pathlib import Path
import re
from statistics import mean

from column_result import read


SCENES = ('write', 'blink', 'edge', 'scroll60', 'drag60', 'full60', 'capture-full60', 'capture-drag60',
          'pool-full60', 'pool-drag60')


def compare(scene, batches):
    if scene not in SCENES or len(batches) != 2 or any(len(b) != 4 for b in batches):
        raise ValueError('Expected a known scene and two sets of four runs')
    first = batches[0][0]
    capture = scene.startswith('capture-')
    pool = scene.startswith('pool-')
    source = scene.removeprefix('capture-').removeprefix('pool-')
    video = source in ('drag60', 'full60')
    if not video:
        source = 'scroll60'
    for key in ('width', 'height', 'pitch', 'wire_bytes_including_warmup'):
        if type(first.get(key)) is not int or first[key] <= 0:
            raise ValueError('Invalid ' + key)
    if first['pitch'] < first['width'] * 4:
        raise ValueError('Short BGRA row')
    offsets = first.get('reused_offsets')
    if type(offsets) is not int or not 0 <= offsets <= 120:
        raise ValueError('Invalid scroll reuse count')

    fixed = {k: first[k] for k in ('width', 'height', 'pitch', 'wire_bytes_including_warmup')}
    fixed.update(stride=True, warmup=12, samples=120, source=source, ordinary_tiles=False,
                 fresh_offset=False, decoded=132, unchanged=0, video=120 if video else 0,
                 scroll=0, reused_offsets=offsets)
    if pool:
        if first['pitch'] % 4 or first['width'] * first['height'] < 1280 * 720:
            raise ValueError('Invalid video pool dimensions')
        fixed.update(unmodified=True, captured=0)
    if capture:
        if first['pitch'] != first['width'] * 4 or first['width'] % 2 or first['height'] % 2:
            raise ValueError('Expected an even, tightly packed video surface')
        fixed.update(unmodified=True)
    if scene == 'scroll60':
        # Motion includes ordinary patches on sizes that miss the scroll threshold.
        scrolls = first.get('scroll')
        if type(scrolls) is not int or not 0 < scrolls <= 120:
            raise ValueError('Invalid scroll packet count')
        fixed.update(scroll=scrolls)
    skipped = 0
    if scene == 'write':
        skipped = 30
        # Some dimensions use lossless tiles for a subset of the 30 changes.
        tiles, size = first.get('lossless_updates'), first.get('lossless_bytes')
        if (type(tiles) is not int or not 0 <= tiles < 30 or type(size) is not int or size < 0
                or (tiles == 0) != (size == 0) or size >= fixed['wire_bytes_including_warmup']):
            raise ValueError('Invalid lossless fallback')
        fixed.update(unchanged=90, decoded=33, scroll=30 - tiles, rescan=False,
                     lossless_updates=tiles, lossless_bytes=size)
    if scene == 'blink':
        skipped = 64
        repairs = first.get('repair_packets')
        if type(repairs) is not int or not 0 <= repairs <= 64:
            raise ValueError('Invalid repair count')
        fixed.update(decoded=62 + repairs, unchanged=64 - repairs, repair_packets=repairs)
    if offsets > fixed['scroll']:
        raise ValueError('Reused offsets exceed scroll updates')

    metrics = ('cpu_ms', 'p95_ms', 'mJ', 'million_instructions')
    for group, order in zip(batches, ('abba', 'baab')):
        for row, slot in zip(group, order):
            expected = dict(fixed, force_write=slot == 'a', skipped_writes=0 if slot == 'a' else skipped)
            if capture:
                owned = slot == 'a'
                expected.update(force_write=False, require_pool=owned, captured=0 if owned else 120,
                                pooled=120 if owned else 0)
            if pool:
                expected.update(force_write=False, force_copy=slot == 'a', pooled=0 if slot == 'a' else 120)
            for key, value in expected.items():
                if type(row.get(key)) is not type(value) or row[key] != value:
                    raise ValueError('Inconsistent ' + key)
            for key in ('pixels', 'stream'):
                digest = row.get(key)
                if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
                    raise ValueError('Invalid digest ' + key)
                if digest != first[key] and not (video and key == 'stream'):
                    raise ValueError('Different ' + key)
            for key in (*metrics, 'performance_core_share'):
                x = row.get(key)
                if type(x) not in (int, float) or not math.isfinite(x):
                    raise ValueError('Invalid counter ' + key)
                if not (0 <= x <= 1 if key == 'performance_core_share' else x > 0):
                    raise ValueError('Out-of-range counter ' + key)

    def pair(group, key):
        control = 'require_pool' if capture else 'force_copy' if pool else 'force_write'
        a, b = [mean(r[key] for r in group if r[control] is flag) for flag in (True, False)]
        if pool:
            pair = dict(copy=a, pool=b)
        elif capture:
            pair = dict(pool=a, capture=b)
        else:
            pair = dict(always_write=a, probe=b)
        return dict(pair, change_pct=100 * (b / a - 1))

    rows = batches[0] + batches[1]
    output = dict(scene=scene, width=first['width'], height=first['height'], skipped_writes=skipped,
                  same_stream=all(row['stream'] == first['stream'] for row in rows),
                  min_performance_core_share=min(row['performance_core_share'] for row in rows))
    for key in metrics:
        output[key] = pair(rows, key)
        output[key]['batch_change_pct'] = [pair(group, key)['change_pct'] for group in batches]
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=SCENES)
    parser.add_argument('batches', type=Path, nargs=2, help='A B B A, then B A A B')
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.scene, [read(path) for path in args.batches]), sort_keys=True))
    except (ValueError, OSError) as error:
        parser.error(str(error))
