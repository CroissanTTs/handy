"""Check matched encoder trials against a non-Rust --compare-scan reference."""
import argparse
import json
import math
from pathlib import Path
import re
from statistics import mean


def compare(control, batches):
    orders = ('abba', 'baab', 'baab', 'abba')
    metrics = ('cpu_ms', 'p95_ms', 'mJ', 'million_instructions')
    fixed = dict(source='scroll60', warmup=12, samples=120, stride=True, decoded=132, scroll=120,
                 full_height=False)
    if len(batches) != len(orders) or any(len(group) != 4 for group in batches):
        raise ValueError('Expected four complete batches')
    if control.get('full_height') is not False:
        raise ValueError('Expected a current Swift reference')
    for key in ('width', 'height', 'pitch', 'wire_bytes_including_warmup', 'reused_offsets'):
        if type(control.get(key)) is not int or control[key] <= 0:
            raise ValueError('Invalid reference ' + key)
        fixed[key] = control[key]
    fixed['exposed_rows'] = 9 * fixed['reused_offsets']
    for key in ('stream', 'pixels'):
        if not re.fullmatch(r'[0-9a-f]{64}', str(control.get(key))):
            raise ValueError('Missing reference ' + key)
        fixed[key] = control[key]
    if any(control.get(key) != value for key, value in fixed.items()):
        raise ValueError('Incomplete control')
    calls = batches[0][0].get('column_calls')
    if type(calls) is not int or calls < fixed['samples']:
        raise ValueError('No measured scan')
    for group, order in zip(batches, orders):
        for row, c in zip(group, order):
            if row.get('language') != ('swift' if c == 'a' else 'rust'):
                raise ValueError('Unbalanced language order')
            if row.get('column_calls') != calls or any(row.get(k) != v for k, v in fixed.items()):
                raise ValueError('Mismatched encoder work or output')
            for key in (*metrics, 'performance_core_share'):
                value = row.get(key)
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError('Missing counter ' + key)
                if key == 'performance_core_share':
                    if not 0 <= value <= 1:
                        raise ValueError('Invalid performance core share')
                elif value <= 0:
                    raise ValueError('Invalid counter ' + key)
    rows = [row for batch in batches for row in batch]
    result = dict(width=fixed['width'], height=fixed['height'], column_calls=calls,
                  min_performance_core_share=min(r['performance_core_share'] for r in rows))

    def pair(group, metric):
        a, b = [mean(r[metric] for r in group if r['language'] == lang) for lang in ('swift', 'rust')]
        return dict(swift=a, rust=b, rust_change_pct=100 * (b / a - 1))

    for key in metrics:
        result[key] = pair(rows, key)
        result[key]['batch_change_pct'] = [pair(group, key)['rust_change_pct'] for group in batches]
    return result


def read(path):
    data = [json.loads(line) for line in path.read_text().splitlines()]
    if len(data) != 4 or not all(isinstance(row, dict) for row in data):
        raise ValueError('Expected four JSON rows per file')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path, help='surface --compare-scan output')
    parser.add_argument('batches', type=Path, nargs=4, help='ABBA BAAB BAAB ABBA')
    args = parser.parse_args()
    reference = read(args.reference)
    if (any('language' in r for r in reference)
            or [r.get('full_height') for r in reference] != [True, False, False, True]
            or any(len({r.get(key) for r in reference}) != 1
                   for key in ('width', 'height', 'pitch', 'stream', 'pixels', 'wire_bytes_including_warmup'))):
        parser.error('Expected --compare-scan for the reference')
    print(json.dumps(compare(reference[1], [read(path) for path in args.batches]), indent=2))
