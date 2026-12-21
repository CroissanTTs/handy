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


def motion_trace(samples, submitted, frames, count=24):
    """Account for elapsed-time phases, including those never sampled or taken.

    One input starts the whole sweep. A later repair may share an image's
    phase, so the receiver must also name the exact sequence it took.
    """
    def record(entry, size):
        if len(entry) != size or any(type(n) is not int or n < 0 for n in entry):
            raise ValueError("Invalid motion clock record")
        return entry

    if count < 2 or not samples:
        raise ValueError("No motion samples")
    captures = set()
    sampled, encoded, taken = set(), set(), set()
    trigger = None
    previous = end = 0
    for item in samples:
        phase, injected, start, drawn = record(item, 4)
        if trigger is None:
            trigger = injected
        if (not 1 <= phase <= count or phase < previous or trigger != injected
                or not max(end, injected) <= start <= drawn):
            raise ValueError("Motion samples out of order")
        previous, end = phase, drawn
        sampled.add(phase)
        captures.add(tuple(item))

    by_number = {}
    number = end = 0
    for item in submitted:
        phase, sequence, injected, start, drawn, sent, size = record(item, 7)
        if (sequence <= number or not size or not end <= start <= drawn <= sent
                or (phase, injected, start, drawn) not in captures):
            raise ValueError("Unmatched or reordered motion submission")
        number, end = sequence, sent
        encoded.add(phase)
        by_number[sequence] = phase, start, drawn, sent, size

    # Count the first frame seen for a phase, just like the in-band check.
    changes = []
    previous = number = end = 0
    origin = None
    for phase, peer in frames:
        if peer.sequence <= number or peer.sequence not in by_number:
            raise ValueError("Missing or reordered motion frame")
        actual, start, drawn, sent, size = by_number[peer.sequence]
        if origin is None:
            origin = peer.sent
        if (phase != actual or phase < previous or origin != peer.sent or peer.sent > trigger
                or not sent <= peer.arrived <= peer.ready or peer.ready < end
                or not 0 <= peer.decode <= peer.ready - peer.arrived):
            raise ValueError("Motion marker or clock mismatch")
        if phase != previous:
            changes.append((phase, start, drawn, sent, size, peer))
        taken.add(phase)
        previous, number, end = phase, peer.sequence, peer.ready
    if previous != count or len(changes) < 2:
        raise ValueError("Incomplete motion sweep")

    # Account for the largest *observed* gap using its two real endpoints.
    # Receiver gap = capture gap + new delivery time - old delivery time.
    a, b = max(zip(changes, changes[1:]), key=lambda pair: pair[1][-1].ready - pair[0][-1].ready)
    phase, start, drawn, sent, size, peer = b
    _, first, built, submitted_at, length, read = changes[0]
    prev_sample, sample = max(zip(samples, samples[1:]), key=lambda pair: pair[1][2] - pair[0][2])
    return dict(not_sampled=sorted(set(range(1, count + 1)) - sampled),
                not_submitted=sorted(sampled - encoded), not_taken=sorted(encoded - taken),
                repeats=len(samples) - len(sampled),
                first_ms=(read.ready - origin) / MS, first_bytes=length,
                first_input_ms=(trigger - origin) / MS, first_sample_ms=(first - trigger) / MS,
                first_draw_ms=(built - first) / MS, first_encode_ms=(submitted_at - built) / MS,
                first_link_ms=(read.arrived - submitted_at) / MS, first_viewer_ms=(read.ready - read.arrived) / MS,
                max_read_gap_ms=(sample[2] - prev_sample[2]) / MS, max_read_at=[prev_sample[0], sample[0]],
                from_phase=a[0], to_phase=phase, gap_ms=(peer.ready - a[-1].ready) / MS,
                sample_gap_ms=(start - a[1]) / MS, between_ms=(start - a[3]) / MS,
                before_bytes=a[4], after_bytes=size,
                before_ms=(a[-1].ready - a[1]) / MS, after_ms=(peer.ready - start) / MS,
                draw_ms=(drawn - start) / MS, encode_ms=(sent - drawn) / MS,
                link_ms=(peer.arrived - sent) / MS, viewer_ms=(peer.ready - peer.arrived) / MS)
