"""One monotonic clock, half-open windows, decimal kB. Exclude lab messages."""
import math


class LinkClock:
    """One FIFO budget shared by the TLS streams in each direction."""
    def __init__(self, rtt_ms, kbps):
        if not (0 <= rtt_ms <= 1500 and 0 <= kbps <= 50000):
            raise ValueError('invalid link')
        self.delay = rtt_ms / 2000
        self.rate = kbps * 125
        self.free = 0

    def due(self, size, now):
        self.free = max(now, self.free) + (size/self.rate if self.rate else 0)
        return self.free + self.delay


def percentile(values, p):
    # Nearest rank, as in tests/office_emulator_benchmark.py at 0b9e163.
    return round(sorted(values)[math.ceil(len(values) * p) - 1], 2) if values else None


def packet_window(packets, begin, end):
    if not packets or not 0 <= begin < end:
        raise ValueError('missing packets or invalid sampling interval')
    previous = 0
    for t, size, kind in packets:
        if (not math.isfinite(t) or t < previous or kind not in ('F', 'H', 'V')
                or not isinstance(size, int) or size < (24 if kind == 'F' else 5)):
            raise ValueError('invalid desktop trace')
        previous = t
    start = packets[0][0]
    window = [(t-start, size, kind) for t, size, kind in packets if start+begin <= t < start+end]
    pixels = [t for t, size, kind in window if kind != 'F' or size > 24]
    edges = [begin, *pixels, end]
    dt = end - begin
    return dict(pixels_s=round(len(pixels)/dt, 3),
                media_kB_s=round(sum(row[1] for row in window)/(1000*dt), 3),
                video=sum(row[2] == 'H' for row in window), cursor=len(window)-len(pixels),
                max_gap_ms=round(1000*max(b-a for a, b in zip(edges, edges[1:])), 2))


def report(packets, down, up, accepted, begin, end):
    row = packet_window(packets, begin, end)
    a = packets[0][0] + begin
    b = packets[0][0] + end
    if (packets[-1][0] < b or not accepted or accepted[-1] < b
            or not all(math.isfinite(t) for t in accepted)
            or any(t2 < t1 for t1, t2 in zip(accepted, accepted[1:]))):
        raise ValueError('truncated measurement')
    def rate(data):
        return round(sum(size for t, size in data if a <= t < b)/(1000*(end-begin)), 3)
    row.update(window=[begin, end], down_kB_s=rate(down), up_kB_s=rate(up),
               accepted_s=round(sum(a <= t < b for t in accepted)/(end-begin), 3))
    return row


def region_window(scene, mode, view, host, client, down, up):
    """A single Mac-to-Mac loopback. Only the two lab binaries may agree on H3/V2."""
    if (scene not in ('window', 'weak') or mode not in ('both', 'host', 'sink', 'off')
            or host['fps_limit'] != 30 or host['source_hz'] != 30 or not client['split']
            or client['view'] is not view or host['texts'] != int(not view)
            or any(host[k] != 1 for k in ('pairs', 'reviews', 'streams'))
            or host['incorrect'] or host['clicks'] or host['fallback']):
        raise ValueError('unverified window session')
    packets = host['packets']
    times = client['times']
    row = report(packets, down, up, times, 9, 15)
    lo, hi = packets[0][0]+9, packets[0][0]+15
    if not row['down_kB_s'] or not row['video'] or not row['accepted_s']:
        raise ValueError('empty window')
    row['decoded_s'] = row.pop('accepted_s')
    counts = dict(H1=0, H3=0, V1=0, V2=0)
    decode = []
    box = [832, 320, 704, 448]
    trace = zip(packets, host['headers'], client['decode'], times, strict=True)
    for n, ((_, _, kind), header, (seq, cost), arrival) in enumerate(trace, start=1):
        if (header[0] != n or seq != n or not math.isfinite(cost) or cost < 0
                or (header[1:] != [1] and (mode != 'both' or kind not in ('H', 'V')
                                            or header[1:] != [3 if kind == 'H' else 2, *box]))):
            raise ValueError('unexpected sequence, version or declared region')
        if kind != 'F':
            counts[kind + str(header[1])] += 1
        if lo <= arrival < hi:
            decode.append(cost)

    def sample(key):
        value = client[key]
        n = value['sequence'] - 1
        if not 0 <= n < len(packets):
            raise ValueError('missing pixel sample')
        t, _, kind = packets[n]
        if ((key == 'live' and (kind != 'H' or not lo <= t < hi or not lo <= times[n] < hi))
                or (key == 'before' and times[n] >= lo)
                or (key == 'last' and (n != len(packets)-1 or t < hi or kind != 'F'))):
            raise ValueError('pixel evidence from wrong frame')
        values = [value[k] for k in ('inside', 'margin', 'outside')]
        if any(type(v) is not int or v < 0 or v > m for v, m in zip(values, (230400, 84992, 1758208))):
            raise ValueError('invalid RGB counts')
        return values

    pre = sum(sample('before'))
    inner, margin, outer = sample('live')
    post = sum(sample('last'))
    version = host['headers'][client['live']['sequence']-1][1]
    if inner == 0 or (version == 3 and (outer or pre)):
        raise ValueError('missing video or changed pixels outside advertised region')
    ack = [ms for t, ms in host['ack'] if lo <= t < hi]
    work = [ms for t, _, ms in host['times'] if lo <= t < hi]
    for key, values in [('ack_ms', ack), ('decode_ms', decode), ('encode_ms', work)]:
        if not values or any(not math.isfinite(v) or v < 0 for v in values):
            raise ValueError('missing or invalid timing')
        row[key] = [percentile(values, q) for q in (.5, .95)]
    row.update(scene=scene, regions=mode, view=view, live_version=version, changed_inside=inner,
               outside_material=outer+margin, outside_aligned=outer, initial_errors=pre, final_errors=post,
               peak=host['peak'], repairs=host['repairs'], ack_s=round(len(ack)/6, 3), **counts)
    return row


def windows_clock(hz, packets, feedback, client, down, up, peak):
    """PC sender on macOS. Use the sender's timestamps, never the Android draw clock."""
    if hz not in (30, 60) or client['split'] is not True or peak < 1:
        raise ValueError('Incomplete Windows PC control')
    times = client['times']
    row = report(packets, down, up, times, 2, 18)
    base = packets[0][0]
    if (not 0 < times[0] - base < 15 or row['cursor'] or row['video']
            or not all(row[k] for k in ('down_kB_s', 'up_kB_s', 'accepted_s', 'pixels_s'))):
        raise ValueError('Expected synthetic code and a live PC decoder')
    samples, previous = [], 0
    for t, duration in feedback:
        if not math.isfinite(t) or t < previous or not math.isfinite(duration) or duration < 0:
            raise ValueError('Invalid PC receipt')
        if base+2 <= t < base+18:
            samples.append(duration)
        previous = t
    if not samples:
        raise ValueError('Missing PC receipts')
    row.update(scene='coding' if hz == 30 else 'source60', source_hz=hz, measurement='windows-pc-on-mac',
               decoded_s=row.pop('accepted_s'), ack_s=round(len(samples)/16, 3),
               ack_ms=[percentile(samples, p) for p in (.5, .95)], peak_session=peak)
    return row


def headless_window(scene, host, client, begin=2, end=18):
    """Delivery to a decoder on the Mac. There is no GUI, simulator or screen presentation."""
    expected = {'coding': (30, 30), 'source60': (60, 30), 'trial60': (60, 60)}
    cap = host['fps_limit']
    if (expected.get(scene) != (host['source_hz'], cap) or client['split'] is not True
            or any(host[k] != 1 for k in ('pairs', 'reviews', 'texts', 'streams'))
            or host['incorrect'] or host['clicks'] or host['fallback']):
        raise ValueError('unverified synthetic clock session')
    packets = host['packets']
    row = packet_window(packets, begin, end)
    base = packets[0][0]
    lo, hi = base + begin, base + end
    period = 1000 / cap
    delivered = client['times']
    if (not delivered or packets[-1][0] < hi or delivered[-1] < hi
            or not 0 < delivered[0] - base < 15
            or any(not math.isfinite(t) for t in delivered)
            or any(b < a for a, b in zip(delivered, delivered[1:]))):
        raise ValueError('partial decoder trace')

    def interval(events, width):
        inside = []
        previous = -1
        for t, *values in events:
            if (not math.isfinite(t) or t < previous or len(values) != width
                    or any(not math.isfinite(x) or x < 0 for x in values)):
                raise ValueError('invalid host timing')
            previous = t
            if lo <= t < hi:
                inside.append(values)
        if not inside:
            raise ValueError('no matching observations')
        return inside

    work = interval(host['times'], 2)
    waits = interval(host['sleeps'], 2)
    ack = interval(host['ack'], 1)
    decoded = sum(lo <= t < hi for t in delivered)
    if not decoded or not row['pixels_s'] or row['video'] or row['cursor']:
        raise ValueError('expected code image packets')

    def summary(values):
        values = list(values)
        return [percentile(values, p) for p in (.5, .95)]

    row.update(scene=scene, source_hz=host['source_hz'], fps_limit=cap, window=[begin, end],
               experimental=scene == 'trial60', decoded_s=round(decoded/(end-begin), 3),
               capture_ms=summary(a for a, _ in work), encode_ms=summary(b for _, b in work),
               ack_ms=summary(a for a, in ack), peak_session=host['peak'], skipped_session=host['skipped'],
               requested_ms=summary(a for a, _ in waits), wake_late_ms=summary(b for _, b in waits),
               waits=len(waits), late_over_sixth=sum(b > period / 6 for _, b in waits),
               work_over_period=sum(a + b > period for a, b in work))
    return row


def layer_window(accepted, sequences, samples, begin, end):
    """Distinct source images observed on the application's layer at display-link ticks."""
    if (not 0 <= begin < end or not samples or samples[0][0] >= begin or samples[-1][0] < end
            or not accepted or len(accepted) != len(sequences) or len(set(sequences)) != len(sequences)
            or any(not math.isfinite(t) for t in accepted) or any(b < a for a, b in zip(accepted, accepted[1:]))):
        raise ValueError('incomplete layer or delivery interval')
    order = {seq: idx for idx, seq in enumerate(sequences)}
    previous_time = previous_index = -1
    baseline_known = False
    ticks = matched = 0
    delays = []
    for t, seq in samples:
        if not math.isfinite(t) or t <= previous_time:
            raise ValueError('invalid display-link clock')
        previous_time = t
        inside = begin <= t < end
        ticks += int(inside)
        if t < begin:
            baseline_known = seq != -1
        if seq == -1:
            continue
        i = order.get(seq)
        if i is None or i < previous_index or t < accepted[i]:
            raise ValueError('unknown, stale or premature image on layer')
        if inside:
            matched += 1
            if i != previous_index:
                delays.append((t - accepted[i]) * 1000)
        previous_index = i
    if not ticks:
        raise ValueError('no display-link callback inside window')
    # Missing content is an unsupported observation, never a zero frame rate.
    full = matched == ticks and baseline_known
    return dict(baseline_known=baseline_known, ticks_s=round(ticks/(end-begin), 3), matched_percent=round(100*matched/ticks, 2),
                distinct_s=round(len(delays)/(end-begin), 3) if full else None,
                to_layer_ms=[percentile(delays, p) for p in (.5, .95)] if full and delays else None)


def full_video_window(packets, down, up, accepted, receipts):
    """Compare only the video portion of the peer's video-to-code workload."""
    row = report(packets, down, up, accepted, 2, 10)
    start = packets[0][0]
    acks = [ms for t, ms in receipts if start + 2 <= t < start + 10]
    if (not acks or not row['video'] or not row['down_kB_s'] or not row['accepted_s']
            or not all(math.isfinite(n) and n >= 0 for n in acks)):
        raise ValueError('missing full-screen video evidence')
    row.update(ack_s=round(len(acks) / 8, 3), ack_ms=[percentile(acks, q) for q in (.5, .95)])
    return row


def live_background(packets, app, reference):
    """Check a decoded in-window H frame, never the restored canvas after playback."""
    seq, image = app.get('liveSeq'), app.get('liveImage')
    if (type(seq) is not int or not 1 <= seq <= len(packets)
            or seq not in app['sequences'] or not isinstance(image, str)
            or len(image) != 64 or any(c not in '0123456789abcdef' for c in image)):
        raise ValueError('missing live video sample')
    t, _, kind = packets[seq-1]
    if kind != 'H' or not 9 <= t-packets[0][0] < 15:
        raise ValueError('sample is not a video frame inside the comparison window')
    return image == reference


def validate(scenario, device, host, client):
    high = scenario in ('source60', 'trial60')
    if (host.get('source_hz') != (60 if high else 30)
            or host.get('fps_limit') != (60 if scenario == 'trial60' else 30)):
        raise ValueError('source clock or measured host limit differs from selected case')
    count = 81 if scenario == 'echo' else 2 if scenario == 'link' else 0
    reconnect = scenario == 'link'
    samples = client['echo_ms']
    decoded = client['arrive_ms']
    sizes = client['viewport_pt']
    if (scenario not in ('link', 'coding', 'source60', 'trial60', 'echo', 'window', 'weak', 'full')
            or device not in ('phone', 'pad') or host['reviews'] != 1
            or len(sizes) != (2 if reconnect else 1) or sizes[-1][0] <= sizes[-1][1]
            or any(min(w, h) <= 0 for w, h in sizes)
            or (reconnect and (sizes[0][0] >= sizes[0][1] or client['attempts'] < 1
                               or not 0 < client['recover_ms'] < 20000))
            or len(decoded) != count or any(not 0 < a <= b for a, b in zip(decoded, samples))
            or client['device'] != device or client['split'] is not True or client['resumed'] != reconnect
            or client['dictionary'] is not True
            or host['pairs'] != 1 or host['streams'] != (2 if reconnect else 1)
            or host['texts'] != (2 if reconnect else 1) or host['incorrect'] or host['clicks'] != count
            or len(samples) != count or not all(0 < n < 5000 for n in samples)):
        raise ValueError('incomplete pairing, transport, input or visual evidence')
