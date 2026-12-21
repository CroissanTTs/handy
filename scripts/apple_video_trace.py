"""Join the synthetic Swift source and reviewed PC viewer on this Mac's uptime clock."""
from math import ceil
from statistics import median
from typing import NamedTuple, Optional, Tuple

MS = 1_000_000


class Receipt(NamedTuple):
    sequence: int
    sent: int
    arrived: int
    ready: int
    decode: int
    stages: Optional[Tuple[int, int]]


def feedback_rows(submitted, receipts, count=71):
    """Times on both sides are in ns. Never join different machines or combine marginal percentiles."""
    if count < 1 or set(receipts) != set(range(1, count + 1)):
        raise ValueError("Missing input marker")
    rows, seen, last, previous, available = [], {}, 0, 0, 0
    for item in submitted:
        if len(item) != 7 or any(type(x) is not int or x < 0 for x in item):
            raise ValueError("Invalid host record")
        marker, sequence, injected, start, drawn, encoded, size = item
        if not previous <= marker <= count or sequence <= last or not size:
            raise ValueError("Host marker or sequence out of order")
        previous, last = marker, sequence
        if not max(available, injected) <= start <= drawn <= encoded:
            raise ValueError("Host clock reversed")
        busy = max(0, available - injected)
        available = encoded
        if not marker:  # warm-up establishes the previous encoder boundary
            continue
        peer = receipts[marker]
        prior = seen.get(marker, 0)
        seen[marker] = prior + 1
        if peer.sequence != sequence:
            continue
        if not peer.sent <= injected or not encoded <= peer.arrived <= peer.ready:
            raise ValueError("Source and sink do not share a monotonic clock")
        if not 0 <= peer.decode <= peer.ready - peer.arrived:
            raise ValueError("Decode outside receiver interval")
        row = dict(marker=marker, feedback=(peer.ready - peer.sent) / MS,
                   input=(injected - peer.sent) / MS, sample=(start - injected) / MS,
                   draw=(drawn - start) / MS, encode=(encoded - drawn) / MS,
                   link=(peer.arrived - encoded) / MS, viewer=(peer.ready - peer.arrived) / MS,
                   decode=peer.decode / MS, bytes=size, prior=prior,
                   busy=busy / MS, room=(start - injected - busy) / MS)
        if peer.stages is not None:
            codec, color = peer.stages
            if min(codec, color) < 0 or codec + color > peer.decode:
                raise ValueError("Invalid component timers")
            row.update(pyav=codec / MS, rgb=color / MS)
        rows.append(row)
    if len(rows) != count:
        raise ValueError("Marker has no matching submitted sequence")
    return rows


def scheduling_bounds(rows):
    """Counterfactual per input, keeping all measured downstream times fixed."""
    index = ceil(0.95 * len(rows)) - 1
    result = ["video16 model"]
    for name, key in (("no_wait", "sample"), ("serial", "room")):
        values = [round(row["feedback"] - row[key], 6) for row in rows]
        result.append(f"{name}_p95={sorted(values)[index]:.2f}")
        result.append(f"{name}_over={sum(x >= 30 for x in values)}/{len(rows)}")
    return " ".join(result)


def summarize(rows):
    """Emit aggregate stages and the single observation at the feedback P95."""
    index = ceil(0.95 * len(rows)) - 1
    tail = sorted(rows, key=lambda row: row['feedback'])[index]
    keys = [key for key in rows[0] if key != 'marker' and all(key in row for row in rows)]
    lines = []
    for label, statistic in [('median', median), ('p95', lambda values: sorted(values)[index])]:
        items = [f'{key}={statistic([r[key] for r in rows]):.2f}' for key in keys]
        lines.append('video16 ' + label + ' ' + ' '.join(items))
    items = [f'{key}={tail[key]:.2f}' for key in keys]
    lines.append(f"video16 tail marker={tail['marker']} " + ' '.join(items))
    return '\n'.join(lines)
