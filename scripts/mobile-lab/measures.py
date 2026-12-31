"""One monotonic clock, half-open windows, decimal kB. Exclude lab messages."""
import math
import re


# SHA-256 of the concatenated, top-down RGB rows of frames 0...15 from
# Windows tests.office_emulator_benchmark.Capture (W-028). Check before
# comparing two hosts, not just their frame dimensions or phase counters.
def prepared_source(scene, requested, digest):
    if not requested and digest is None:
        return {}
    if (not requested or scene != 'full60'
            or digest != '3e38d03ed6908c4a97083f53745b9aab7710c8ebb4912d76e7a1e2e74f53a7cc'):
        raise ValueError('unexpected prepared motion source')
    return dict(source='windows-prepared-16-v1', source_rgb_sha256=digest)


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


def packet_window(packets, begin, end, *, origin=None):
    if not packets or not 0 <= begin < end:
        raise ValueError('missing packets or invalid sampling interval')
    previous = 0
    for t, size, kind in packets:
        if (not math.isfinite(t) or t < previous or kind not in ('F', 'H', 'V')
                or not isinstance(size, int) or size < (24 if kind == 'F' else 5)):
            raise ValueError('invalid desktop trace')
        previous = t
    start = packets[0][0] if origin is None else origin
    if not math.isfinite(start) or not 0 <= start <= packets[0][0]:
        raise ValueError("invalid first media time")
    window = [(t-start, size, kind) for t, size, kind in packets if start+begin <= t < start+end]
    pixels = [t for t, size, kind in window if kind != 'F' or size > 24]
    edges = [begin, *pixels, end]
    dt = end - begin
    return dict(pixels_s=round(len(pixels)/dt, 3),
                media_kB_s=round(sum(row[1] for row in window)/(1000*dt), 3),
                video=sum(row[2] == 'H' for row in window), cursor=len(window)-len(pixels),
                max_gap_ms=round(1000*max(b-a for a, b in zip(edges, edges[1:])), 2))


def report(packets, down, up, accepted, begin, end, *, origin=None):
    row = packet_window(packets, begin, end, origin=origin)
    zero = packets[0][0] if origin is None else origin
    a = zero + begin
    b = zero + end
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


def pc_startup_origin(capture, first_write, sequence, first_ack):
    """Offset the common W-029 write clock to W-030's first call to capture.

    The first cumulative receipt can cover several images. Its offset is zero
    only if the first sequence had its own ACK.
    """
    if not first_ack:
        raise ValueError('missing first PC receipt')
    stamp, acknowledged = first_ack
    if (not all(math.isfinite(x) for x in (capture, first_write, stamp))
            or not 0 < capture <= first_write <= stamp or acknowledged < sequence):
        raise ValueError('invalid PC startup clock')
    return dict(write_ms=round(1000*(first_write-capture), 2),
                ack_ms=round(1000*(stamp-capture), 2), ack_offset=acknowledged-sequence)


def pc_motion_delivery(units, client, stop, resume, receipts):
    """Align the visible preview and the held, marked image by sequence, not by list position."""
    delivered = dict(zip(client['sequences'], client.get('accepted', client.get('times')), strict=True))
    observed = [u for u in units if u['sequence'] in delivered]
    preview = next((u for u in observed if u['kind'] == 'V'), None)
    video = next((u for u in observed if u['kind'] == 'H'), None)
    held = [u['sequence'] for u in observed if stop <= u['capture'] < resume]
    if not preview or not video or not held or held != client.get('terminal'):
        raise ValueError('missing preview, video, or held pixel marker')
    capture = next(u['capture'] for u in observed if u['sequence'] == held[0])
    shown = delivered[held[0]]
    ack = next((t for t, n in receipts if n >= held[0]), None)
    first = delivered[video['sequence']]
    before = delivered[preview['sequence']]
    if (ack is None or not all(map(math.isfinite, (before, first, stop, shown, ack, resume)))
            or not 0 < before <= first < stop <= capture <= shown <= ack < resume
            or not preview['capture'] <= video['capture'] <= video['sent'] <= first):
        raise ValueError('invalid preview, stop, delivery or cumulative ACK order')
    def ms(seconds):
        return round(seconds*1000, 2)
    return dict(preview_video_ms=ms(first-before), first_video_ms=ms(video['sent']-video['capture']),
                stop_capture_ms=ms(capture-stop), stop_delivery_ms=ms(shown-stop), stop_ack_ms=ms(ack-stop))


_IDR_SLICE = re.compile(rb'\x00\x00\x01[\x05\x25\x45\x65]')


def synthetic_idr(packet):
    """Classify only complete, locally generated H1–H4 access units."""
    if not packet or packet[0] not in range(1, 5):
        raise ValueError('unknown synthetic AVC format')
    offset = 19 + (packet[0] - 1) * 4
    if (len(packet) <= offset or int.from_bytes(packet[offset-4:offset], 'big') != len(packet) - offset
            or not packet[1] & 2):
        raise ValueError('incomplete synthetic AVC sample')
    # An Annex B start code can contain a leading zero. Mask nal_ref_idc
    # when matching IDR slices (type 5). A wire reset is not required.
    return _IDR_SLICE.search(packet, offset) is not None


def video_gap_pairs(stable, by_id, received=None):
    """Compare identical pairs, never unrelated maxima or partial window edges.

    A write timestamp is the sender's completed write, not an arrival time.
    Only the mobile fixture records final-fragment receipt separately.
    """
    slow = same_send = same_receive = slow_idr = 0
    longest = None
    longest_gap = 0
    for (prev, start, _), (seq, end, work) in zip(stable, stable[1:]):
        gap = (end - start) * 1000
        if gap <= 30:
            continue
        slow += 1
        slow_idr += bool(by_id[seq].get('idr'))
        send = (by_id[seq]['sent'] - by_id[prev]['sent']) * 1000
        if received is not None:
            receive = (received[seq] - received[prev]) * 1000
            same_receive += receive > 30
        if send > 30:
            same_send += 1
        elif gap > longest_gap:
            longest_gap = gap
            longest = dict(send_ms=round(send, 2), complete_ms=round(gap, 2),
                           work_ms=round(work, 2), bytes=by_id[seq]['size'])
            if received is not None:
                longest['receive_ms'] = round(receive, 2)
    result = dict(over_30ms=slow, also_sent_over_30ms=same_send, idr_over_30ms=slow_idr,
                  idr=sum(bool(by_id[n].get('idr')) for n, _, _ in stable),
                  longest_after_regular_send=longest)
    if received is not None:
        result['also_received_over_30ms'] = same_receive
    return result


def pc_video_window(strategy, units, captures, client, down, up, feedback, peak, *, fragments=None):
    """Actual Windows PC codec on the local monotonic clock. Count complete pictures only."""
    if (strategy not in ('office', 'auto', 'video') or not units or not captures or peak < 1
            or client.get('split') is not True or client.get('resumed', False)
            or any(not math.isfinite(t) or t < 0 for t in captures)
            or any(a > b for a, b in zip(captures, captures[1:]))):
        raise ValueError('incomplete PC video trace')
    mobile = 'device' in client
    if mobile and (client['device'] not in ('phone', 'pad') or client.get('dictionary') is not True):
        raise ValueError('not the simulator PC dictionary path')
    if any(not 0 < u['capture'] <= u['captured'] <= u['attempt'] <= u['sent'] for u in units):
        raise ValueError('invalid PC capture times')
    seq = [u['sequence'] for u in units]
    if seq != sorted(set(seq)) or (strategy == 'office' and any(u['kind'] == 'H' for u in units)):
        raise ValueError('unexpected codec or sequence')
    by_id = dict(zip(seq, units))
    packets = [(u['sent'], u['size'], u['kind']) for u in units]
    if fragments is None:
        fragments = packets
    if not fragments or any(a[0] > b[0] for a, b in zip(fragments, fragments[1:])) or any(
            not math.isfinite(t) or t < 0 or kind not in ('H', 'V', 'F') or type(size) is not int or size < 5
            for t, size, kind in fragments):
        raise ValueError('bad PC media fragments')
    base = fragments[0][0]
    lo, hi = base+2, base+18
    times = client['accepted' if mobile else 'times']
    row = report(packets, down, up, times, 2, 18, origin=base)
    wire = [size for t, size, _ in fragments if lo <= t < hi]
    if not wire:
        raise ValueError('no media bytes in window')
    row.update(fragments=len(wire), media_kB_s=round(sum(wire)/16_000, 3),
               first_picture_offset_ms=round(1000*(packets[0][0]-base), 2))
    ids = client['sequences']
    if (not ids or ids != sorted(set(ids)) or len(ids) != len(times)
            or any(n not in by_id or by_id[n]['capture'] > t for n, t in zip(ids, times))
            or not row['down_kB_s'] or not row['up_kB_s']):
        raise ValueError('incomplete PC delivery')
    selected = [u for u in units if lo <= u['sent'] < hi]
    starts = {n: u['capture'] for n, u in by_id.items()}
    if not selected or not any(lo <= t < hi for t in captures):
        raise ValueError('missing PC video samples')

    def stats(values):
        values = list(values)
        if not values or any(v < 0 or not math.isfinite(v) for v in values):
            raise ValueError('invalid PC duration')
        return [percentile(values, q) for q in (.5, .95)]

    if mobile:
        decoded = [(int(n), t, duration) for t, n, duration in client['decode']
                   if n in by_id and (by_id[n]['kind'] != 'F' or by_id[n]['size'] > 24)]
    else:
        costs = dict(client['decode'])
        decoded = [(n, t, costs[n]) for n, t in zip(ids, times) if n in costs]
    decoded_ids = [n for n, _, _ in decoded]
    if (not decoded or decoded_ids != sorted(set(decoded_ids)) or not set(ids).issubset(decoded_ids)
            or any(not math.isfinite(t) or t < starts[n] for n, t, _ in decoded)
            or any(a[1] > b[1] for a, b in zip(decoded, decoded[1:]))):
        raise ValueError('incomplete PC decode timestamps')
    stable = [(n, t, cost) for n, t, cost in decoded if lo <= t < hi]
    acks = [ms for t, ms in feedback if lo <= t < hi]
    if any(not math.isfinite(t) or ms < 0 or not math.isfinite(ms) for t, ms in feedback):
        raise ValueError('invalid PC receipts')
    first, gap, session_peak = startup_window(starts[ids[0]], times, lo, down)
    edges = [lo, *(t for _, t, _ in stable), hi]
    gaps = [1000*(b-a) for a, b in zip(edges, edges[1:])]
    sizes = [u['size'] for u in selected]
    sent_edges = [lo, *(u['sent'] for u in selected if u['kind'] != 'F' or u['size'] > 24), hi]
    row.update(measurement='windows-pc-on-mac', scene='full60', source_hz=60,
               send_stalls_30ms=sum(b-a > .03 for a, b in zip(sent_edges, sent_edges[1:])),
               decode_stalls_30ms=sum(x > 30 for x in gaps),
               strategy=strategy, device=client.get('device', 'mac-decoder'), peak_session=peak,
               capture_s=round(sum(lo <= t < hi for t in captures)/16, 3),
               decoded_s=round(len(stable)/16, 3), ack_s=round(len(acks)/16, 3),
               jpeg=sum(u['kind'] == 'V' for u in selected),
               delta=sum(u['kind'] == 'F' and u['size'] > 24 for u in selected),
               packet_bytes=stats(sizes)+[max(sizes)], send_ack_ms=stats(acks),
               capture_ms=stats(1000*(u['captured']-u['capture']) for u in selected),
               before_send_ms=stats(1000*(u['attempt']-u['captured']) for u in selected),
               budget_ms=stats(u['budget_ms'] for u in selected),
               drain_ms=stats(u['drain_ms'] for u in selected),
               decode_ms=stats(cost for _, _, cost in stable),
               capture_decode_ms=stats(1000*(t-starts[n]) for n, t, _ in stable),
               max_decode_gap_ms=round(max(gaps), 2), decode_stalls_40ms=sum(x > 40 for x in gaps),
               first_capture_delivery_ms=first, startup_max_gap_ms=gap,
               session_peak_down_kB_s=session_peak, peak_down_kB_s=peak_rate(down, lo, hi))
    if mobile:
        # Count the last fragment on arrival, before decoding. A last in-flight
        # frame can finish outside the window while the app is saving results.
        rx = client.get('received', [])
        received = {n: t for t, n in rx}
        if (not rx or list(received) != sorted(set(received)) or len(received) != len(rx)
                or any(n not in starts or not math.isfinite(t) or t < starts[n] for t, n in rx)
                or any(a[0] > b[0] for a, b in zip(rx, rx[1:]))
                or any(n not in received or received[n] > t for n, t, _ in decoded)):
            raise ValueError('incomplete PC receive timestamps')
        row['gap_pairs'] = video_gap_pairs(stable, by_id, received)
        complete = [(t, n) for t, n in rx if lo <= t < hi and
                    (by_id[n]['kind'] != 'F' or by_id[n]['size'] > 24)]
        arrival_edges = [lo, *(t for t, _ in complete), hi]
        picture_packets = dict(zip(seq, packets))
        row.update(received_s=round(len(complete)/16, 3),
                   receive_stalls_30ms=sum(b-a > .03 for a, b in zip(arrival_edges, arrival_edges[1:])),
                   max_receive_gap_ms=round(1000*max(b-a for a, b in zip(arrival_edges, arrival_edges[1:])), 2),
                   capture_receive_ms=stats(1000*(t-starts[n]) for t, n in complete),
                   coalesced=client.get('coalesced'), fallback=client.get('fallback'),
                   viewport_pt=client.get('viewport_pt'))
        if client.get('hidden_pad') is True or client.get('hidden_phone') is True:
            is_pad = client['device'] == 'pad'
            if (client.get('hidden_pad', False) is not is_pad
                    or client.get('hidden_phone', False) is not (client['device'] == 'phone')
                    or client.get('viewport_pt') != ([1210, 777] if is_pad else [750, 382])
                    or 'layers' in client or 'presentation_layers' in client):
                raise ValueError('a hidden client needs its matching viewport and no screen samples')
            callback_edges = [lo, *(t for t in times if lo <= t < hi), hi]
            callback_gaps = [1000*(b-a) for a, b in zip(callback_edges, callback_edges[1:])]
            row.update(measurement='windows-pc-catalyst-hidden',
                       max_callback_gap_ms=round(max(callback_gaps), 2),
                       callback_stalls_40ms=sum(gap > 40 for gap in callback_gaps),
                       capture_callback_ms=stats(1000*(t-starts[n]) for n, t in zip(ids, times) if lo <= t < hi))
            if {'keyboard_at', 'keyboard_transitions', 'keyboard_layout_ms', 'footprint_bytes'} & client.keys():
                row['keyboard'] = keyboard_samples(client, True)
                row['keyboard']['transitions'] = keyboard_windows(client.get('keyboard_at'), times)
            return row
        row.update(startup_pair=startup_pair(client, starts, picture_packets, lo),
                   layer=layer_window(times, ids, client['layers'], lo, hi, starts=starts))
        if 'presentation_layers' in client:
            row['presentation_layer'] = presentation_window(client, lo, hi, starts=starts)
            if row['presentation_layer']['distinct_s'] is not None:
                # Use picture ranks instead of subtracting sequence numbers.
                # Cursor-only packets contribute bytes, never a new bitmap.
                pictures = [u for u in units if u['kind'] != 'F' or u['size'] > 24]
                path = dict(capture=[(u['sequence'], u['capture']) for u in pictures],
                            sent=[(u['sequence'], u['sent']) for u in pictures],
                            received=[(n, t) for t, n in rx if by_id[n]['kind'] != 'F' or by_id[n]['size'] > 24],
                            decoded=[(n, t) for n, t, _ in decoded],
                            accepted=list(zip(ids, times, strict=True)))
                gaps = presentation_gaps(path, client['layers'], client['presentation_layers'], lo, hi)
                if gaps and gaps['over_30ms'] != row['presentation_layer']['layer_stalls_30ms']:
                    raise ValueError('inconsistent presentation gap count')
                row['presentation_gaps'] = gaps
            else:
                row['presentation_gaps'] = None
        row['transition'] = startup_transition(client, picture_packets, base, lo)
    else:
        row['gap_pairs'] = video_gap_pairs(stable, by_id)
        row.pop('accepted_s')
    return row


def peak_rate(lane, lo, hi=None):
    # One moving second, not one-second buckets. The two TLS connections
    # share this lane. Counts include TLS records, excluding IP/TCP headers.
    if (not lane or lane[0][0] > lo or (hi is not None and lane[-1][0] < hi)
            or any(not math.isfinite(t) or not isinstance(n, int) or n <= 0 for t, n in lane)
            or any(a[0] > b[0] for a, b in zip(lane, lane[1:]))):
        raise ValueError('invalid encrypted stream measurements')
    active = [(t, n) for t, n in lane if lo <= t and (hi is None or t < hi)]
    left = total = top = 0
    for t, size in active:
        while active[left][0] <= t - 1:
            total -= active[left][1]
            left += 1
        total += size
        top = max(top, total)
    if not top:
        raise ValueError('missing encrypted stream')
    return top / 1000


def video_peaks(lane, start, end):
    """Peaks for the steady window and the full session through the same cutoff.

    The viewer snapshots both TLS streams under the link lock after the loop.
    It need not wait for a post-window packet to establish the end.
    """
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        raise ValueError('invalid video time range')
    if any(not math.isfinite(t) for t, _ in lane):
        raise ValueError('invalid video timestamp')
    before_end = [(t, n) for t, n in lane if t < end]
    steady = peak_rate(before_end, start)
    return steady, peak_rate(before_end, before_end[0][0])


def startup_transition(app, packets, base, cutoff):
    """First V/H identities and visible changes, independent of the longest UI gap.

    Called after validating the ordered receipt, decode, UI and layer traces.
    Offsets are relative to writing the first fragment. A coalesced frame
    does not acquire a presentation timestamp from a later frame.
    """
    arrived = {seq: t for t, seq in app['received']}
    decoded = {seq: t for t, seq, _ in app['decode']}
    accepted = dict(zip(app['sequences'], app['accepted']))
    seen = {}
    unknown = False
    for t, seq in app['layers']:
        if base <= t < cutoff:
            if seq == -1:
                unknown |= bool(seen)
            else:
                seen.setdefault(seq, t)

    def offset(t):
        return round(1000 * (t - base), 2) if t is not None and base <= t < cutoff else None

    def trace(kind):
        for seq, (t, _, codec) in packets.items():
            if codec == kind and base <= t < cutoff:
                return [offset(x) for x in (t, arrived.get(seq), decoded.get(seq),
                                             accepted.get(seq), seen.get(seq))]
        return None

    def longest(values):
        # Exclude the initial wait. Clip any gap crossing the right edge.
        times = [t for t in values if base <= t < cutoff]
        return round(1000 * max(b-a for a, b in zip(times, times[1:] + [cutoff])), 2) if times else None

    changes = list(seen.values())
    return dict(preview_ms=trace('V'), first_h_ms=trace('H'),
                first_change_ms=offset(changes[1]) if len(changes) > 1 else None,
                first_video_layer_ms=next((offset(t) for n, t in seen.items() if packets[n][2] == 'H'), None),
                max_layer_gap_ms=None if unknown else longest(changes),
                max_ui_gap_ms=longest(app['accepted']))


def startup_pair(app, starts, packets, cutoff):
    """Follow both ends of the longest startup UI gap across the same stages."""
    times, ids = app['accepted'], app['sequences']
    if (len(ids) != len(times) or len(ids) < 2 or not times[0] < cutoff <= times[-1]
            or any(not math.isfinite(t) for t in times)
            or any(a >= b for a, b in zip(ids, ids[1:]))
            or any(a > b for a, b in zip(times, times[1:]))):
        raise ValueError('invalid startup samples')
    index = max((i for i, t in enumerate(times[:-1]) if t < cutoff),
                key=lambda i: times[i+1] - times[i])
    left, right = ids[index:index+2]
    arrived = {seq: t for t, seq in app['received']}
    decoded = {seq: t for t, seq, _ in app['decode']}
    try:
        sent = [packets[left], packets[right]]
        columns = [[starts[seq], packet[0], arrived[seq], decoded[seq], times[i]]
                   for i, seq, packet in zip((index, index+1), (left, right), sent)]
    except KeyError as exc:
        raise ValueError('incomplete startup trace') from exc
    for capture, write, receive, decode, accept in columns:
        # Send completion can run after receipt on the peer, so it is a
        # separate clock marker. Check order only within a single endpoint.
        if not (0 < capture <= receive <= decode <= accept and capture <= write < math.inf):
            raise ValueError('invalid startup trace')
    intervals = [round((b-a)*1000, 2) for a, b in zip(*columns)]
    if min(intervals) < 0:
        raise ValueError('out-of-order startup trace')
    return dict(ui_index=index+1, skipped=int(right-left-1), gaps_ms=intervals,
                bytes=[p[1] for p in sent], codec=[p[2] for p in sent])


def startup_window(capture, outputs, cutoff, down):
    """Include the gap crossing into steady state and the entire TLS trace."""
    if (not outputs or not down or not math.isfinite(capture) or capture <= 0
            or not capture <= outputs[0] < cutoff <= outputs[-1]):
        raise ValueError('invalid first capture or incomplete startup interval')
    gaps = [b-a for a, b in zip(outputs, outputs[1:]) if a < cutoff]
    return (round(1000*(outputs[0]-capture), 2), round(1000*max(gaps), 2),
            peak_rate(down, down[0][0]))


MOTION = ('full60', 'scroll60', 'drag60')
SMOOTH = ('trial60', *MOTION)


def pointer_window(host, client, down, up, begin=2, end=18):
    """Match a monotonic synthetic x coordinate on the input and display lanes."""
    if (host['fps_limit'] != 60 or host['source_hz'] != 60 or end-begin < 1
            or client['split'] is not True or host['incorrect'] or host['clicks'] or host['fallback']
            or any(host[k] != 1 for k in ('pairs', 'reviews', 'streams', 'texts'))):
        raise ValueError('unverified pointer session')
    packets = host['packets']
    if not packets:
        raise ValueError('empty desktop')
    lo, hi = packets[0][0] + begin, packets[0][0] + end
    span = end-begin

    def trace(points):
        if (not points or points[0][1] >= lo or points[-1][1] < hi
                or any(not math.isfinite(t) or not 0 < x < 1920 or int(x) != x for x, t in points)
                or any(x >= y or a > b for (x, a), (y, b) in zip(points, points[1:]))):
            raise ValueError('missing or unordered pointer trace')
        return dict(points)

    moves, applied, echoes = map(trace, (client['moves'], host['applied'], client['echoes']))
    if (any(x not in moves or t < moves[x] for x, t in applied.items())
            or any(x not in applied or t < applied[x] for x, t in echoes.items())
            or any(x not in applied for x, t in moves.items() if t < hi)):
        raise ValueError('unmatched pointer input')
    row = report(packets, down, up, list(echoes.values()), begin, end)
    sent = [x for x, t in moves.items() if lo <= t < hi]
    visible = [x for x in sent if x in echoes]
    if not visible or not row['cursor'] or row['pixels_s']:
        raise ValueError('expected cursor-only updates')
    edges = [lo, *(t for t in echoes.values() if lo <= t < hi), hi]
    del row['max_gap_ms']
    row.update(scene='pointer60', source_hz=60, fps_limit=60, moves_s=round(len(sent)/span, 3),
               cursor_echo_s=row.pop('accepted_s'), coalesced=len(sent)-len(visible),
               peak_down_kB_s=peak_rate(down, lo, hi), peak_up_kB_s=peak_rate(up, lo, hi),
               max_cursor_gap_ms=round(1000*max(b-a for a, b in zip(edges, edges[1:])), 2))
    for key, ids, trace_end in [('input_host_ms', sent, applied), ('input_echo_ms', visible, echoes)]:
        delays = [1000*(trace_end[x]-moves[x]) for x in ids]
        row[key] = [percentile(delays, p) for p in (.5, .95)]
    return row


def verified_video_skip(scene, host, client):
    """Require the receiver and the sender to agree on both sides of the skipped tick."""
    if (scene != 'full60' or host.get('video_skips') != 1 or host.get('first_skip_after') != 1
            or host['fallback'] or client.get('fallback')
            or [packet[2] for packet in host['packets'][:2]] != ['H', 'H']
            or 1 not in host.get('keyframes', ()) or 2 in host['keyframes']
            or client['sequences'][:2] != [1, 2] or [n for n, _ in host['receipts'][:2]] != [1, 2]):
        raise ValueError('expected one encoder skip between the first IDR and a decoded P-picture')
    return {'forced_video_skip': 1}


def controller_limit(scene, choice, drop_one=False, *, eager=False):
    if eager and choice != '30':
        raise ValueError('The eager comparison requires a 30 Hz controller')
    if choice is None:
        return None
    if scene not in MOTION or drop_one or choice not in ('auto', '30', '60'):
        raise ValueError('Controller refresh tests require uninterrupted 60 Hz motion')
    return {'auto': 0, '30': 30, '60': 60}[choice]


def receiver_usage(callbacks, samples):
    """Two own-process snapshots, on the first callback at least 2 s and 18 s after entry."""
    if (not isinstance(samples, list) or len(samples) != 2
            or any(not isinstance(s, list) or len(s) != 6 or any(type(n) is not int or n < 0 for n in s)
                   for s in samples) or not callbacks):
        raise ValueError('invalid receiver counters')
    first = next(iter(callbacks.values()))
    edges = [next((n for n, t in callbacks.items() if t - first >= delta), None) for delta in (2, 18)]
    a, b = samples
    if [a[0], b[0]] != edges or edges[0] == edges[1] or any(y < x for x, y in zip(a, b, strict=True)):
        raise ValueError('unmatched receiver interval')
    _, cpu, energy, instructions, cycles, performance = [y - x for x, y in zip(a, b, strict=True)]
    if performance > cycles:
        raise ValueError('invalid CPU cycle counts')
    count = sum(a[0] < n <= b[0] for n in callbacks)
    result = dict(callbacks=count, seconds=round(callbacks[b[0]] - callbacks[a[0]], 4))
    if cpu and a[1]:
        result['cpu_ms'] = round(cpu / 1000, 3)
    if instructions and a[3]:
        result['instructions'] = instructions
    if cycles and a[4]:
        result.update(cycles=cycles, p_cycles_percent=round(100 * performance / cycles, 2))
    if energy and a[2]:
        result.update(process_mj=round(energy / 1e6, 3), mj_per_callback=round(energy / 1e6 / count, 4))
    return result


def sender_usage(packets, samples, surfaces, copy_video):
    """Match process snapshots to successful writes and account only for submitted H frames."""
    times = {n: p[0] for n, p in enumerate(packets, 1)}
    row = receiver_usage(times, samples)
    if (type(copy_video) is not bool or not isinstance(surfaces, list)
            or any(type(n) is not int or n not in times or packets[n - 1][2] != 'H' for n in surfaces)
            or sorted(set(surfaces)) != surfaces or (copy_video and surfaces)):
        raise ValueError('invalid sender video surfaces')
    first, last = samples[0][0], samples[1][0]
    row['writes'] = row.pop('callbacks')
    if 'mj_per_callback' in row:
        row['mj_per_write'] = row.pop('mj_per_callback')
    row.update(video_frames=sum(p[2] == 'H' for p in packets[first:last]),
               pooled_frames=sum(first < n <= last for n in surfaces), copy_video=copy_video)
    return row


def _callback_budget(work, starts, decoded, durations, callbacks, shown):
    """Match source, encoding and reception for the same main-actor callbacks."""
    if not isinstance(work, list) or len(work) != len(starts):
        raise ValueError('unmatched controller work')
    # The host samples its ready time and derives the start from the same durations.
    # JSON and the different clock magnitudes can introduce sub-microsecond rounding.
    for n, entry in enumerate(work, 1):
        if (not isinstance(entry, list) or len(entry) != 3
                or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in entry)
                or abs(1000 * (entry[0] - starts[n]) - entry[1] - entry[2]) > .001):
            raise ValueError('inconsistent controller work')
    stages = []
    for n in shown:
        ready, source, encode = work[n - 1]
        # Includes sending, both queues, the shaped link, receive and sample setup.
        # It is not a one-way network clock.
        delivery = 1000 * (decoded[n] - ready) - durations[n]
        if delivery < 0:
            raise ValueError('reception precedes encoding')
        stages.append((source, encode, delivery, durations[n], 1000 * (callbacks[n] - decoded[n]),
                       1000 * (callbacks[n] - starts[n])))
    keys = ('source', 'encode', 'delivery', 'decode', 'handoff', 'total')
    return dict(frames=len(stages), **{k: round(sum(v) / len(v), 3)
                                      for k, v in zip(keys, zip(*stages), strict=True)})


def keyboard_windows(actions, frames):
    """Maximum interval overlapping the first 200 ms of each desktop tool change."""
    if (not isinstance(actions, list) or len(actions) != 40 or len(frames) < 2
            or any(type(t) not in (int, float) or not math.isfinite(t) for t in actions)
            or actions[0] <= frames[0] or actions[-1] + .2 >= frames[-1]
            or any(b - a <= .2 for a, b in zip(actions, actions[1:]))):
        raise ValueError('overlapping or incomplete keyboard transition times')
    longest = [max(1000*(b-a) for a, b in zip(frames, frames[1:]) if a < t+.2 and b > t)
               for t in actions]
    result = {}
    for i, key in enumerate(('open', 'bar', 'collapse', 'expand', 'close')):
        spans = longest[i::5]
        result[key] = dict(median_ms=percentile(spans, .5), peak_ms=percentile(spans, 1),
                           over_40ms=sum(t > 40 for t in spans))
    return result


def keyboard_samples(client, cycling):
    transitions = client.get('keyboard_transitions')
    samples = client.get('footprint_bytes')
    layouts = client.get('keyboard_layout_ms')
    if (type(transitions) is not int or transitions != (40 if cycling else 0)
            or not isinstance(layouts, list) or len(layouts) != transitions
            or any(type(n) not in (int, float) or not 0 < n < 200 for n in layouts)
            or not isinstance(samples, list) or len(samples) != 9
            or any(type(n) is not int or n <= 0 for n in samples)):
        raise ValueError('incomplete keyboard or footprint evidence')
    return dict(cycles=transitions // 5, sampled_mib=[round(n / 1048576, 2) for n in samples],
                open_layout_ms=[round(n, 2) for n in layouts[::5]])


def video_clicks(sent, applied, markers, starts, callbacks, packets, lo, hi):
    """Match every click to the first decoded picture carrying its unique ordinal."""
    if (not all(isinstance(v, list) and len(v) == 40 for v in (sent, applied))
            or not isinstance(markers, list) or len(markers) != len(callbacks) or not markers or markers[0] != 0):
        raise ValueError('missing video click evidence')
    for stamps in sent, applied:
        if (any(type(t) not in (int, float) or not math.isfinite(t) or not lo <= t < hi for t in stamps)
                or any(a >= b for a, b in zip(stamps, stamps[1:]))):
            raise ValueError('invalid click clock')
    previous = 0
    rows = []
    for (n, received), ordinal in zip(callbacks.items(), markers, strict=True):
        if type(ordinal) is not int or ordinal not in (previous, previous + 1) or ordinal > 40:
            raise ValueError('video click marker jumped or went backwards')
        if ordinal == previous:
            continue
        t, actual, capture = sent[previous], applied[previous], starts[n]
        if packets[n-1][2] != 'H' or not t <= actual <= capture <= received < hi:
            raise ValueError('unmatched video response')
        rows.append([1000*(b-a) for a, b in ((t, actual), (actual, capture), (capture, received), (t, received))])
        previous = ordinal
    if previous != 40:
        raise ValueError('missing video click responses')
    fields = ('submit_to_host_ms', 'host_to_capture_ms', 'capture_to_callback_ms', 'submit_to_callback_ms')
    result = {key: [percentile(values, p) for p in (.5, .95, 1)]
              for key, values in zip(fields, zip(*rows), strict=True)}
    return dict(result, clicks=len(rows), at_least_30ms=sum(row[-1] >= 30 - 1e-6 for row in rows))


def controller_window(limit, host, client, down, up, begin=2, end=18, *, scene='full60', click_echo=False):
    """Synthetic motion through PCConnection. An acceptance is a main-actor callback."""
    if (scene not in MOTION or type(limit) is not int or limit not in (0, 30, 60)
            or type(client.get('refresh_limit')) is not int or client['refresh_limit'] != limit
            or client['split'] is not True or host['fps_limit'] != 60 or host['source_hz'] != 60
            or any(host[k] != 1 for k in ('pairs', 'reviews', 'texts', 'streams'))
            or any(host[k] for k in ('incorrect', 'fallback', 'pauses', 'video_skips'))
            or host['clicks'] != (40 if click_echo else 0)
            or click_echo and scene != 'full60'
            or end - begin < 1):
        raise ValueError('unverified controller session')
    packets, accepted = host['packets'], client['times']
    if not packets or not accepted or not client['sequences']:
        raise ValueError('empty controller trace')
    row = report(packets, down, up, accepted, begin, end)
    lo, hi = packets[0][0] + begin, packets[0][0] + end
    if (not row['pixels_s'] or not row['down_kB_s'] or not row['up_kB_s']
            or row['cursor'] or (scene == 'full60' and not row['video'])):
        raise ValueError('missing transport or continuous motion for this scene')

    def trace(samples, dense):
        result = {}
        last_id, last_time = 0, 0
        for n, t in samples:
            if (not isinstance(n, (float, int)) or isinstance(n, bool) or not math.isfinite(n)
                    or int(n) != n or n <= last_id or (dense and n != last_id + 1)
                    or not math.isfinite(t) or t <= 0 or t < last_time):
                raise ValueError('unordered controller trace')
            last_id, last_time = n, t
            result[n] = t
        return result

    ids = client['sequences']
    starts = trace(host['starts'], True)
    # A sequence number is assigned only on send. Look for unchanged samples
    # between consecutive pictures without excusing any observed callback gap.
    unchanged = {}
    last_sample = 0
    for n, t in host.get('unchanged', []):
        if (type(n) not in (int, float) or not math.isfinite(n) or int(n) != n
                or not (2 <= n <= len(starts) + 1) or type(t) not in (int, float)
                or not math.isfinite(t) or t <= last_sample
                or not starts[n - 1] < t < starts.get(n, math.inf)):
            raise ValueError('unmatched unchanged capture')
        unchanged.setdefault(n, []).append(t)
        last_sample = t
    decoded = trace(((n, t) for n, t, _ in client['controller_decode']), True)
    receipts = trace(host['receipts'], False)
    callbacks = trace(zip(ids, accepted, strict=True), False)
    if (not decoded or any(type(n) is not int for n in ids) or ids[0] != 1
            or len(decoded) > len(packets) or len(packets) > len(starts)
            or any(t < starts[n] for n, t in decoded.items())
            or any(n not in decoded or t < decoded[n] for n, t in callbacks.items())
            or any(n not in callbacks or t < callbacks[n] for n, t in receipts.items())):
        raise ValueError('unmatched controller clocks')

    # An ACK for a later frame retires gaps. Do not assign it to skipped callbacks.
    shown = [n for n, t in callbacks.items() if lo <= t < hi]
    if not shown or any(n not in receipts for n in shown):
        raise ValueError('missing controller acceptance or acknowledgement')
    if click_echo:
        row['video_clicks'] = video_clicks(client.get('click_sent'), host.get('click_applied'),
                                          client.get('click_markers'), starts, callbacks, packets, lo, hi)
    subset = [n for n, t in decoded.items() if lo <= t < hi]
    durations = {n: ms for n, _, ms in client['controller_decode']}
    if not subset or any(type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
                         for ms in durations.values()):
        raise ValueError('invalid controller decoder timings')

    def ms(values):
        values = list(values)
        return [percentile(values, p) for p in (.5, .95)]

    edges = [lo, *(callbacks[n] for n in shown), hi]
    gaps = [1000 * (b - a) for a, b in zip(edges, edges[1:])]
    # Compare the same pair of adjacent frames at each stage. Do not call a
    # deliberate coalescing interval a host stall, or infer device scanout.
    stalls = dict(edge=int(gaps[0] > 40) + int(gaps[-1] > 40), coalesced=0,
                  capture=0, write=0, decode=0, callback=0)
    worst = None
    for a, b in zip(shown, shown[1:]):
        interval = 1000 * (callbacks[b] - callbacks[a])
        if interval <= 40:
            continue
        if b != a + 1:
            stalls['coalesced'] += 1
            continue
        left, right = packets[a-1], packets[b-1]
        gap = dict(capture=1000 * (starts[b] - starts[a]), write=1000 * (right[0] - left[0]),
                   decode=1000 * (decoded[b] - decoded[a]), callback=interval)
        stalls[next(stage for stage, value in gap.items() if value > 40)] += 1
        if worst is None or interval > worst['callback']:
            # Durations use milliseconds. Estimate the two decode start times
            # from the corresponding completion stamps, without labelling the
            # entire delivery and scheduling interval as decoder work.
            worst = dict(gap, packet_bytes=[left[1], right[1]], kinds=left[2] + right[2],
                         decode_start=round(gap['decode'] - durations[b] + durations[a], 2),
                         decode_costs=[round(durations[n], 3) for n in (a, b)],
                         source_offsets=[round(1000 * (starts[n] - starts[1]), 2) for n in (a, b)])
            if 'unchanged' in host:
                samples = [starts[a], *unchanged.get(b, ()), starts[b]]
                worst.update(unchanged_samples=len(samples) - 2,
                             max_sample_gap_ms=round(1000 * max(y - x for x, y in zip(samples, samples[1:])), 2))
    if worst:
        for stage in ('capture', 'write', 'decode', 'callback'):
            worst[stage] = round(worst[stage], 2)
    first, startup_gap, session_peak = startup_window(starts[1], accepted, lo, down)
    # A superseded decode must not stand in for a callback. Time both
    # arrivals from the same first capture, outside the steady-state window.
    opening = [dict(sequence=n, kind=packets[n-1][2], packet_bytes=packets[n-1][1],
                    since_first_capture_ms=round(1000 * (callbacks[n] - starts[1]), 2),
                    decode_ms=round(durations[n], 2)) for n in ids[:2]]
    row.update(scene=scene, refresh_limit=limit, source_hz=60, fps_limit=60,
               opening_callbacks=opening,
               decoded_s=round(len(subset) / (end - begin), 3),
               coalesced=sum(n not in callbacks for n in subset),
               decode_ms=ms(durations[n] for n in subset),
               decode_to_callback_ms=ms(1000 * (callbacks[n] - decoded[n]) for n in shown),
               capture_to_callback_ms=ms(1000 * (callbacks[n] - starts[n]) for n in shown),
               capture_to_ack_ms=ms(1000 * (receipts[n] - starts[n]) for n in shown),
               callback_gap_ms=ms(gaps), max_callback_gap_ms=round(max(gaps), 2),
               stalls_40ms=sum(stalls.values()), first_gap_over_40ms=stalls,
               worst_adjacent_gap_ms=worst, first_capture_callback_ms=first,
               startup_max_callback_gap_ms=startup_gap, session_peak_down_kB_s=session_peak,
               peak_down_kB_s=peak_rate(down, lo, hi), hardware=host.get('hardware'))
    if 'times' in host:
        row['mean_callback_ms'] = _callback_budget(host['times'], starts, decoded, durations, callbacks, shown)
    # A steady callback cadence can still present old frames. Compare the first
    # newer native decode with each shown callback, even when RGB is pending.
    leads = [1000 * (callbacks[n] - decoded[n + 1]) for n in shown
             if n + 1 in decoded and decoded[n + 1] < callbacks[n]]
    row['newer_decode_lead_ms'] = dict(count=len(leads), over_4ms=sum(v > 4 + 1e-6 for v in leads),
                                       maximum=round(max(leads, default=0), 3))
    if 'usage' in client:
        row['receiver_usage'] = receiver_usage(callbacks, client['usage'])
    if 'usage' in host:
        row['sender_usage'] = sender_usage(packets, host['usage'], host.get('surfaces'), host.get('copy_video'))
    # Legacy traces have no stage samples. New traces cover each decoded H packet,
    # including frames coalesced before a main-actor callback. Use decode time here.
    if 'video_stages' in client:
        expected = [n for n in decoded if packets[int(n) - 1][2] == 'H']
        stages = client['video_stages']
        if not isinstance(stages, list) or len(stages) != len(expected):
            raise ValueError('unmatched video stages')
        selected = set(subset)
        vt, rgb = [], []
        deferred = avoided = 0
        for n, entry in zip(expected, stages, strict=True):
            if (not isinstance(entry, list) or len(entry) not in (3, 4)
                    or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in entry)
                    or entry[0] != n or entry[1] > durations[n] + 1e-6):
                raise ValueError('invalid video stages')
            # A deferred conversion runs after the synchronous decode trace.
            # Its work belongs to the handoff interval, never add it to decode.
            late = len(entry) == 4
            skipped = late and entry[3] == 0
            if late:
                if (limit != 30 or client.get('eager_rgb') or (skipped and (entry[2] != 0 or n in callbacks))
                        or (not skipped and (entry[3] < decoded[n] + entry[2] / 1000 - 1e-8
                                             or (n in callbacks and entry[3] > callbacks[n])))):
                    raise ValueError('inconsistent deferred video stages')
            elif entry[1] + entry[2] > durations[n] + 1e-6:
                raise ValueError('overlapping video stages')
            if n in selected:
                vt.append(entry[1])
                deferred += late
                avoided += skipped
                if not skipped:
                    rgb.append(entry[2])
        if vt:
            row['avc'] = dict(frames=len(vt), vt_ms=ms(vt), rgb_ms=ms(rgb) if rgb else None,
                              mean_vt_ms=round(sum(vt) / len(vt), 3),
                              mean_rgb_ms=round(sum(rgb) / len(rgb), 3) if rgb else None)
            if deferred:
                row['avc'].update(deferred=deferred, avoided=avoided, converted=len(rgb),
                                  rgb_work_ms=round(sum(rgb), 3))
    return row


def motion_window(scene, host, client, down, up, begin=2, end=18, *, drop_one=False):
    """Same 1080p window for encrypted traffic and frame timing, without a UI."""
    if (scene not in MOTION or host['fps_limit'] != 60
            or host['source_hz'] != 60 or end - begin < 1 or client['split'] is not True
            or any(host[k] != 1 for k in ('pairs', 'reviews', 'texts', 'streams'))
            or host['incorrect'] or host['clicks'] or host['fallback']):
        raise ValueError('unverified motion session')
    packets, delivered = host['packets'], client['times']
    row = report(packets, down, up, delivered, begin, end)
    lo, hi = packets[0][0] + begin, packets[0][0] + end
    if not row['accepted_s'] or not row['pixels_s'] or row['cursor'] or (scene == 'full60' and not row['video']):
        raise ValueError('no motion in the selected interval')
    if drop_one:
        row.update(verified_video_skip(scene, host, client))

    def ordered(ids):
        return all(isinstance(n, (int, float)) and n == i for i, n in enumerate(ids, 1))

    def matched(values):
        if (not ordered(n for n, _ in values)
                or any(not math.isfinite(t) or t < 0 for _, t in values)):
            raise ValueError('invalid per-frame trace')
        return dict(values)

    sequences = client['sequences']
    starts = matched(host['starts'])
    receipts = matched(host['receipts'])
    decode = matched(client['decode'])
    if (not ordered(sequences) or len(sequences) != len(delivered) or len(sequences) != len(decode)
            or len(packets) != len(host['headers']) or not ordered(h[0] for h in host['headers'])
            or len(starts) != len(host['times']) or len(sequences) > len(packets)
            or len(packets) > len(starts) or len(receipts) > len(starts)):
        raise ValueError('missing or duplicate motion sequences')

    def summary(values):
        data = list(values)
        if not data or any(not math.isfinite(value) or value < 0 for value in data):
            raise ValueError('invalid motion samples')
        return [percentile(data, p) for p in (.5, .95)]

    samples = [(n, t) for n, t in zip(sequences, delivered) if lo <= t < hi]
    if any(n not in receipts or receipts[n] < t or starts[n] > t for n, t in samples):
        raise ValueError('incomplete capture/decode/ack timing')
    edges = [lo, *(t for _, t in samples), hi]
    gaps = [1000*(b-a) for a, b in zip(edges, edges[1:])]
    sizes = [packets[n-1][1] for n, _ in samples]
    kinds = [packets[n-1][2] for n, _ in samples]
    stalls = [i for i, ((_, t), (_, u)) in enumerate(zip(samples, samples[1:])) if u-t > .040]
    # Count both sides of an unusually large packet. Its transmission can
    # delay decoding, then its byte charge can delay the following capture.
    row.update(packet_bytes=summary(sizes) + [max(sizes)], stalls_40ms=len(stalls),
               stall_at_64KiB=sum(max(sizes[i], sizes[i+1]) > 65536 for i in stalls),
               jpeg=kinds.count('V'), delta=kinds.count('F'),
               video_starts=sum(a != 'H' and b == 'H' for a, b in zip(kinds, kinds[1:])))
    if 'keyframes' in host:
        def matching(ids, kind):
            if (not all(isinstance(n, int) and 1 <= n <= len(packets) and packets[n-1][2] == kind
                        for n in ids) or ids != sorted(set(ids))):
                raise ValueError('invalid packet flags')
            known = set(ids)
            return [packets[n-1][1] for n, _ in samples if n in known]
        keys = matching(host['keyframes'], 'H')
        row.update(keyframes=len(keys), key_max_bytes=max(keys, default=0), copies=len(matching(host['copies'], 'F')))
    if 'sleeps' in host:
        waits = [late for t, _, late in host['sleeps'] if lo <= t < hi]
        row.update(waits=len(waits), wake_late_ms=summary(waits) if waits else None,
                   late_over_sixth=sum(t > 1000/360 for t in waits),
                   work_over_period=sum(sum(host['times'][n-1][1:]) > 1000/60 for n, _ in samples))
    first, startup_gap, session_peak = startup_window(starts[1], delivered, lo, down)
    row.update(scene=scene, fps_limit=60, source_hz=60, decoded_s=row.pop('accepted_s'),
               first_capture_decode_ms=first, startup_max_decode_gap_ms=startup_gap,
               session_peak_down_kB_s=session_peak,
               peak_down_kB_s=peak_rate(down, lo, hi), peak_up_kB_s=peak_rate(up, lo, hi),
               hardware=host.get('hardware'),
               capture_ms=summary(host['times'][n-1][1] for n, _ in samples),
               encode_ms=summary(host['times'][n-1][2] for n, _ in samples),
               decode_ms=summary(decode[n] for n, _ in samples),
               capture_decode_ms=summary(1000*(t-starts[n]) for n, t in samples),
               capture_ack_ms=summary(1000*(receipts[n]-starts[n]) for n, _ in samples),
               decode_gap_ms=summary(gaps), max_decode_gap_ms=round(max(gaps), 2),
               peak_session=host['peak'], skipped_session=host['skipped'])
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


def presentation_gaps(path, model, copy, begin, end):
    """Measure the same two picture IDs at each stage. No interpolation across a missing tick."""
    # The first and last clipped intervals have no second endpoint in the
    # window. Count them, but never assign them to a processing stage.
    def ms(a, b):
        return round((b-a)*1000, 6)

    def picture(n):
        # The Swift probe serializes its timestamp and sequence in one [Double].
        return (type(n) is int or type(n) is float and n.is_integer()) and 0 <= n <= 0xffff_ffff

    if not 0 <= begin < end or not copy or copy[0][0] >= begin or copy[-1][0] < end:
        raise ValueError('incomplete presentation interval')
    ordered = ('capture', 'sent', 'received', 'decoded', 'accepted')
    if set(path) != set(ordered):
        raise ValueError('unexpected processing stages')
    ranks = {}
    for name in ordered:
        events = path[name]
        index = {}
        last_id = last_time = -1
        for n, t in events:
            if not picture(n) or n <= last_id or not math.isfinite(t) or t < max(last_time, 0):
                raise ValueError('inconsistent frame order')
            index[n] = (len(index), t)
            last_id, last_time = n, t
        ranks[name] = index
    if any(not ranks[b].keys() <= ranks[a].keys() for a, b in zip(ordered, ordered[1:])):
        raise ValueError('unmatched picture in presentation trace')

    # A model can change between two observations and never appear in the
    # sampled model itself. A matching presentation copy is still valid.
    stages = (*ordered, 'model')
    ranks['model'] = {}
    changes = []
    previous = [-1, -1]
    baseline = False
    previous_time = -1
    missing = False
    for i, ((t, current), (when, shown)) in enumerate(zip(model, copy, strict=True)):
        if t != when or t <= previous_time or not math.isfinite(t):
            raise ValueError('unpaired display clock')
        previous_time = t
        if t < begin:
            baseline = current != -1 and shown != -1
        elif t < end and (current == -1 or shown == -1):
            missing = True
        if any(n != -1 and not picture(n) for n in (current, shown)):
            raise ValueError('invalid layer picture')
        if current != -1 and shown > current:
            raise ValueError('presentation ahead of model')
        for k, n in enumerate((current, shown)):
            if n == -1:
                continue
            if n not in ranks['accepted'] or n < previous[k] or ranks['accepted'][n][1] > t:
                raise ValueError('unmatched layer contents')
            if n != previous[k]:
                if k == 0:
                    ranks['model'][n] = (len(ranks['model']), t)
                elif begin <= t < end:
                    changes.append((i, n, t))
            previous[k] = n
    if not baseline or missing or not any(begin <= t < end for t, _ in copy):
        return None
    stamps = [begin, *(t for _, _, t in changes), end]
    lengths = [ms(a, b) for a, b in zip(stamps, stamps[1:])]
    edges = int(lengths[0] > 30) + int(len(lengths) > 1 and lengths[-1] > 30)
    result = dict(over_30ms=sum(x > 30 for x in lengths), edges=edges, pairs=0,
                  max_tick_over_30ms=0, missing_model_pairs=0, worst=None,
                  with_intermediate=dict.fromkeys(stages, 0),
                  first_missing=dict.fromkeys((*stages[1:], 'presentation', 'none', 'unknown'), 0),
                  first_long_adjacent=dict.fromkeys((*stages, 'presentation', 'unknown'), 0))
    worst = 0
    for (i, a, ta), (j, b, tb) in zip(changes, changes[1:]):
        duration = ms(ta, tb)
        if duration <= 30:
            continue
        result['pairs'] += 1
        intervals, between = {}, {}
        for name, index in ranks.items():
            if a not in index or b not in index:
                result['missing_model_pairs'] += 1
                intervals[name] = between[name] = None
                continue
            ra, t0 = index[a]
            rb, t1 = index[b]
            intervals[name] = ms(t0, t1)
            between[name] = rb - ra - 1
            result['with_intermediate'][name] += int(rb - ra > 1)
        intervals['presentation'] = duration
        between['presentation'] = 0
        longest_tick = max(ms(copy[k-1][0], copy[k][0]) for k in range(i+1, j+1))
        result['max_tick_over_30ms'] += int(longest_tick > 30)
        # Multiple short upstream frames can span one long display interval.
        # Don't call the distance between non-adjacent IDs a host stall.
        first_loss, first_delay = 'none', None
        prior = between['capture']
        for name, extra in between.items():
            if extra is None:
                if first_loss == 'none':
                    first_loss = 'unknown'
                if first_delay is None:
                    first_delay = 'unknown'
                break
            if first_loss == 'none' and extra < prior:
                first_loss = name
            if first_delay is None and not extra and intervals[name] > 30:
                first_delay = name
            prior = extra
        result['first_missing'][first_loss] += 1
        result['first_long_adjacent'][first_delay] += 1
        if duration > worst:
            worst = duration
            result['worst'] = dict(pair=[int(a), int(b)], longest_tick_ms=round(longest_tick, 3),
                                   interval_ms={k: round(v, 3) if v is not None else None
                                                for k, v in intervals.items()}, intermediate=between)
    return result


def presentation_window(app, begin, end, *, starts=None):
    """Sample the presentation copy independently. This is not a physical display measurement."""
    samples = app['presentation_layers']
    sequences = app['sequences']
    order = {n: rank for rank, n in enumerate(sequences)}
    for (time, model), (when, shown) in zip(app['layers'], samples, strict=True):
        if time != when or (shown != -1 and
                            (shown not in order or model not in order or order[shown] > order[model])):
            raise ValueError('presentation sample not paired with the model layer')
    return layer_window(app['accepted'], sequences, samples, begin, end, starts=starts)


def layer_window(accepted, sequences, samples, begin, end, *, starts=None):
    """Distinct source images observed on the application's layer at display-link ticks."""
    if (not 0 <= begin < end or not samples or samples[0][0] >= begin or samples[-1][0] < end
            or not accepted or len(accepted) != len(sequences) or len(set(sequences)) != len(sequences)
            or any(not math.isfinite(t) for t in accepted) or any(b < a for a, b in zip(accepted, accepted[1:]))):
        raise ValueError('incomplete layer or delivery interval')
    order = {seq: idx for idx, seq in enumerate(sequences)}
    previous_time = previous_index = -1
    baseline_known = False
    ticks = matched = 0
    delays, totals, changes = [], [], [begin]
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
                changes.append(t)
                delays.append((t - accepted[i]) * 1000)
                if starts is not None:
                    if seq not in starts or not 0 < starts[seq] <= accepted[i]:
                        raise ValueError('layer without a valid capture timestamp')
                    totals.append((t - starts[seq]) * 1000)
        previous_index = i
    if not ticks:
        raise ValueError('no display-link callback inside window')
    # Missing content is an unsupported observation, never a zero frame rate.
    full = matched == ticks and baseline_known
    changes.append(end)
    gaps = [round(1000 * (b-a), 6) for a, b in zip(changes, changes[1:])]
    return dict(baseline_known=baseline_known, ticks_s=round(ticks/(end-begin), 3), matched_percent=round(100*matched/ticks, 2),
                distinct_s=round(len(delays)/(end-begin), 3) if full else None,
                max_layer_gap_ms=round(max(gaps), 2) if full else None,
                layer_stalls_30ms=sum(ms > 30 for ms in gaps) if full else None,
                layer_stalls_40ms=sum(ms > 40 for ms in gaps) if full else None,
                to_layer_ms=[percentile(delays, p) for p in (.5, .95)] if full and delays else None,
                capture_layer_ms=[percentile(totals, p) for p in (.5, .95)] if full and totals else None)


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


def click_delivery(sent, applied, arrived):
    """Match synthetic button-up events to the subsequent marker frames."""
    if not (len(sent) == len(applied) == len(arrived) == 81):
        raise ValueError('incomplete input sequence')
    samples = []
    for i, (t, up, arrival) in enumerate(zip(sent, applied, arrived, strict=True)):
        elapsed = 1000 * (up - t)
        if (not 0 < elapsed <= arrival < 5000
                or i and (sent[i-1] >= t or applied[i-1] >= up)):
            raise ValueError('inconsistent input or marker timestamps')
        samples.append(elapsed)
    return [percentile(samples, p) for p in (.5, .95, 1)]


def validate(scenario, device, host, client):
    smooth = scenario in ('echo60', *SMOOTH)
    high = scenario == 'source60' or smooth
    if (host.get('source_hz') != (60 if high else 30)
            or host.get('fps_limit') != (60 if smooth else 30)):
        raise ValueError('source clock or measured host limit differs from selected case')
    count = 81 if scenario in ('echo', 'echo60') else 2 if scenario == 'link' else 0
    reconnect = scenario == 'link'
    samples = client['echo_ms']
    decoded = client['arrive_ms']
    sizes = client['viewport_pt']
    if (scenario not in ('link', 'coding', 'source60', *SMOOTH, 'echo', 'echo60', 'window', 'weak', 'full')
            or device not in ('phone', 'pad') or host['reviews'] != 1
            or len(sizes) != (2 if reconnect else 1) or sizes[-1][0] <= sizes[-1][1]
            or any(min(w, h) <= 0 for w, h in sizes)
            or (reconnect and (client.get('verified_resume') is not True
                               or sizes[0][0] >= sizes[0][1] or client['attempts'] < 1
                               or not 0 < client['recover_ms'] < 20000))
            or len(decoded) != count or any(not 0 < a <= b for a, b in zip(decoded, samples))
            or client['device'] != device or client['split'] is not True or client['resumed'] != reconnect
            or client['dictionary'] is not True
            or host['pairs'] != 1 or host['streams'] != (2 if reconnect else 1)
            or host['texts'] != (2 if reconnect else 1) or host['incorrect'] or host['clicks'] != count
            or len(samples) != count or not all(0 < n < 5000 for n in samples)):
        raise ValueError('incomplete pairing, transport, input or visual evidence')
