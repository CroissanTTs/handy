"""Join the synthetic Swift source and reviewed PC viewer on this Mac's uptime clock."""
from bisect import bisect_right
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


def video_due(n, clocked):
    # Exactly 225 ms is 13.5 display periods. In clocked mode distribute the
    # inputs over the whole cycle, without changing the historical RC 24 run.
    return n * .225 + (n % 31) / (31 * 60) if clocked else n * .225


def recovery_report(ready, changes):
    """Use actual cutovers and receiver times, in seconds from the 16 s start."""
    if (len(changes) != 2 or not 4 <= changes[0] < 5 or not 10 <= changes[1] < 11
            or not ready or not 0 <= ready[0] <= ready[-1] < 16
            or any(not a < b for a, b in zip(ready, ready[1:]))):
        raise ValueError("Invalid bandwidth recovery timeline")
    drop, restore = changes
    bounds = (0, drop, restore, restore + 1, 16)
    counts = [sum(a <= t < b for t in ready) for a, b in zip(bounds, bounds[1:])]
    if not all(counts):
        raise ValueError("No frames in a bandwidth interval")
    # Do not count the straddling gap or declare recovery on one queued frame.
    streak = 0
    for i, (a, b) in enumerate(zip(ready, ready[1:])):
        streak = streak + 1 if a >= restore and b - a <= .025 else 0
        if streak == 10:
            latency = (ready[i - 9] - restore) * 1000
            return (f"video16 drop_s={drop:.4f} restore_s={restore:.4f} "
                    f"frames={','.join(map(str, counts))} smooth_ms={latency:.2f}")
    raise ValueError("No sustained recovery after bandwidth restoration")


def surface_report(source, records, observed, *, weak=False):
    """Check which encoder path actually produced the frames accepted during the 16 s window."""
    # With 180 ms RTT, even eight instantaneous ACKs per round trip cannot
    # deliver 800 frames in 16 s. The caller still checks all 71 markers.
    if (source not in ("pool", "opaque", "opaque-900", "opaque-720", "odd-pool", "odd-copy")
            or len(observed) < (71 if weak else 800)):
        raise ValueError("Invalid synthetic surface comparison")
    by_sequence = {}
    for row in records:
        if (not isinstance(row, list) or len(row) != 2 or any(type(x) is not int for x in row)
                or row[0] <= 0 or row[0] in by_sequence or row[1] not in (0, 1, 2, 3)):
            raise ValueError("Invalid surface submission")
        by_sequence[row[0]] = row[1]
    if (any(type(seq) is not int or seq not in by_sequence for seq in observed)
            or any(a >= b for a, b in zip(observed, observed[1:]))):
        raise ValueError("Missing or reordered surface sample")
    kinds = [by_sequence[seq] for seq in observed]
    direct, pool, copy = kinds.count(2), kinds.count(1), kinds.count(3)
    # Ignore the initial independent picture, never silently count an
    # untagged source, software fallback or partial stream as a direct run.
    if ((source in ("pool", "odd-pool") and (direct or pool < .95 * len(kinds))) or
            (source == "odd-copy" and (direct or pool or copy < .95 * len(kinds))) or
            (source.startswith("opaque") and direct < .95 * len(kinds))):
        raise ValueError("Expected video surface path was not exercised")
    return (f"video16 synthetic={source} direct_ack={direct} pool_ack={pool} "
            f"copy_ack={copy} other_ack={kinds.count(0)}")


def host_cost(snapshots, measured):
    """Two snapshots just before drawing, normalized by distinct delivered source ticks."""
    if len(snapshots) != 2 or any(len(row) != 7 or any(type(x) is not int or x < 0 for x in row)
                                 for row in snapshots):
        raise ValueError("Invalid video process samples")
    (first, start, *_), (last, end, *_) = snapshots
    if not (last > first and end > start and (first, start) in measured and (last, end) in measured):
        raise ValueError("Missing clock boundary in decoded samples")
    frames = len({tick for tick, when in measured if start <= when < end})
    cpu, energy, instructions, cycles, pcycles = [b - a for a, b in zip(*snapshots)][2:]
    if min(cpu, energy, instructions, cycles, pcycles) < 0 or pcycles > cycles:
        raise ValueError("Video counter out of order")
    ratio = f"{100 * pcycles / cycles:.1f}%" if cycles else "unavailable"
    cost = f"{energy / frames / 1e6:.3f}" if energy else "unavailable"
    return (f"video16 host seconds={(end-start)/1e9:.3f} frames={frames} cpu_ms={cpu/frames/1000:.3f} "
            f"mJ={cost} instructions={instructions/frames:.0f} pcycles={ratio}")


class SurfaceClock:
    """Offers from an independent synthetic display. Only the latest image may be acquired."""

    def __init__(self, offers):
        if not offers:
            raise ValueError("No surface offers")
        self.first, self.times, self.offers = {}, [], offers
        last = previous = marker = 0
        for item in offers:
            if len(item) != 3 or any(type(x) is not int or x < 0 for x in item):
                raise ValueError("Invalid surface offer")
            tick, when, value = item
            if tick <= last or when <= previous or value < marker:
                raise ValueError("Surface offers out of order")
            last, previous, marker = tick, when, value
            self.times.append(when)
            self.first.setdefault(value, when)

    def latest(self, marker, at):
        index = bisect_right(self.times, at) - 1
        if index < 0 or self.offers[index][2] != marker:
            raise ValueError("Sample did not use the latest available surface")
        return self.offers[index][:2]

    def warmup(self, submitted, anchor):
        # The first three offers after the one-time clock shift always use
        # the previous pacing. Report observed ages rather than the target.
        warm = {}
        for marker, _, _, start, *_ in submitted:
            if marker:
                break
            tick, when = self.latest(marker, start)
            if anchor < tick <= anchor + 3:
                warm.setdefault(tick, (start - when) / MS)
        if not anchor or len(warm) < 2:
            raise ValueError("Insufficient surface warmup samples")
        return median(warm.values())

    def delays(self, marker, injected, at, available):
        _, latest = self.latest(marker, at)
        first = self.first[marker]
        if first < injected:
            raise ValueError("Surface predates its input")
        return dict(surface=(first - injected) / MS, pickup=(at - first) / MS,
                    age=(at - latest) / MS, advance=(at - max(first, available)) / MS)

    def report(self, submitted, observed, snapshots=None):
        # Include every decoded sequence during the window, not only input markers.
        if not observed or any(a >= b for a, b in zip(observed, observed[1:])):
            raise ValueError("Missing or reordered presentation samples")
        taken = {row[1]: (row[0], row[3]) for row in submitted}
        ticks, ages, measured = [], [], []
        for sequence in observed:
            if sequence not in taken:
                raise ValueError("Missing source record for presented sequence")
            marker, start = taken[sequence]
            tick, when = self.latest(marker, start)
            ticks.append(tick)
            measured.append((tick, start))
            ages.append((start - when) / MS)
        distinct = len(set(ticks))
        skipped = ticks[-1] - ticks[0] + 1 - distinct
        p95 = sorted(ages)[ceil(.95 * len(ages)) - 1]
        usage = "\n" + host_cost(snapshots, measured) if snapshots is not None else ""
        return (f"video16 clock distinct={distinct}/{len(ticks)} skipped={skipped} "
                f"age_median_ms={median(ages):.2f} age_p95_ms={p95:.2f} age_max_ms={max(ages):.2f}{usage}")


class EncoderTrace:
    """Synthetic host only. Join by the submitted frame, never by the most recent callback."""
    def __init__(self, encodes, completions):
        def index(records, fields):
            result = {}
            for record in records:
                if (len(record) != fields or any(type(x) is not int or x <= 0 for x in record)
                        or record[0] in result):
                    raise ValueError("Invalid or duplicate encoder record")
                result[record[0]] = record[1:]
            return result

        self.encodes = index(encodes, 4)
        self.completions = index(completions, 2)

    def intervals(self, sequence, drawn, submitted):
        if sequence not in self.encodes or sequence not in self.completions:
            raise ValueError("Missing timing for consumed video frame")
        begin, callback, drained = self.encodes[sequence]
        processed, = self.completions[sequence]
        if not drawn <= begin <= callback <= drained <= submitted <= processed:
            raise ValueError("Host encoding clock reversed")
        # contentProcessed is a local notification. It may overlap transfer and decode.
        return dict(prepare=(begin - drawn) / MS, vt=(callback - begin) / MS,
                    drain=(drained - callback) / MS, pack=(submitted - drained) / MS,
                    processed=(processed - submitted) / MS)


def video_progress(submitted, observed, receipts, count=71):
    """Attribute missing visual markers before the strict timing check.

    Count submission gaps between the first and last retrieved sequences.
    Include intervening host submissions even when the viewer coalesced them.
    """
    expected = set(range(1, count + 1))
    sent = {item[0] for item in submitted}
    times = [item[5] for item in submitted if observed[0] <= item[1] <= observed[-1]]
    gaps = [(b - a) / MS for a, b in zip(times, times[1:])]
    return (f"video16 unsent={len(expected - sent)} unobserved={len((expected & sent) - receipts.keys())} "
            f"send_stalls={sum(gap >= 100 for gap in gaps)} send_gap_max_ms={max(gaps, default=0):.2f}")


def feedback_rows(submitted, receipts, count=71, *, clock=None, encoder=None):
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
        if clock is not None:
            row.update(clock.delays(marker, injected, start, injected + busy))
        if encoder is not None:
            row.update(encoder.intervals(sequence, drawn, encoded))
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
    models = [("no_wait", "sample"), ("serial", "room")]
    if "advance" in rows[0]:
        models.append(("fresh", "advance"))
    for name, key in models:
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
