"""Compare Handy sender paths, with a synthetic source and an ACK-on-receipt sink.

    python -m tests.video_path_probe
    python -m tests.video_path_probe --pc-hints --route pc-auto --desktop-size 2048x1536 --request-size 1920x1080

No peer address, identity, input or capture options. All sockets are local and
all keys are temporary. This measures sender/transport, never client display.
"""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import socket
import ssl
import struct
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization

from tests.office_emulator_benchmark import Capture, DEFAULT_DESKTOP, Loopback, SyntheticLink, quantile
from tests.test_office_server import identity, receive, send, until
from tests.test_office_split import authenticate
from windows import office_server as server
from windows import pc_pairing
from windows.pc_client import Peer


ROUTES = ('pc-office', 'pc-auto', 'pc-video', 'mobile-auto')
# Bounded even for 16 pre-generated frames. Never change the real desktop.
FIXTURE_SIZES = {f'{w}x{h}': (w, h) for w, h in (
    (1280, 720), (1440, 1080), (1600, 1200), DEFAULT_DESKTOP, (2048, 1536),
    (2160, 1620), (2360, 1640), (2560, 1440), (2732, 2048))}
MEDIA = (b'V', b'F', b'H')
clock = time.perf_counter


def peak_bytes(packets, start, end):
    """Maximum in a sliding one-second window, not aligned clock bins."""
    inside = sorted((when, size) for when, size in packets if start <= when < end)
    left = total = peak = 0
    for when, size in inside:
        total += size
        while when >= inside[left][0] + 1:
            total -= inside[left][1]
            left += 1
        peak = max(peak, total)
    return peak


def percentiles(values):
    values = list(values)
    return [quantile(values, fraction) for fraction in (.5, .95)]


class Trace:
    def __init__(self):
        self.packets, self.acks, self.flights, self.spans = [], [], [], []
        self.captures, self.encodes, self.sent_times = [], [], []
        self.timings, self.clocks = [], []
        self.pending, self.delivered = {}, []
        self.started, self.blocked = None, None
        self.partial_pixels = False
        self.alpn, self.screen, self.config = None, None, None
        self.pc_cadence = False
        self.reader_start = None
        self.first_media, self.first_arrivals = {}, {}
        self.first_receipt = None

    def written(self, when, kind, body):
        if self.started is None:
            self.started = when
        last = bool(body[1] & 2)
        if last and kind in (b'V', b'H') and body[0] == 1:
            self.first_media.setdefault(kind, (struct.unpack_from('!I', body, 2)[0], when))
        width, height = struct.unpack_from('!HH', body, 6)
        self.screen = [width, height]
        self.partial_pixels |= kind != b'F' or len(body) > server.TILE_HEADER.size
        self.packets.append((when, kind.decode('ascii') + str(body[0]), len(body) + 5,
                             last and self.partial_pixels))
        if last:
            self.partial_pixels = False

    def flight(self, when):
        self.flights.append((when, len(self.pending), sum(size for _, size in self.pending.values())))

    def sent(self, when, seq, size):
        self.pending[seq] = (when, size)
        self.flight(when)

    def ack(self, when, seq):
        if seq in self.pending:
            if self.first_receipt is None:
                self.first_receipt = seq, when
            self.acks.append((when, 1000 * (when - self.pending[seq][0])))
            for key in list(self.pending):
                del self.pending[key]
                if key == seq:
                    break
            self.flight(when)

    def waited(self, key, end, seconds):
        self.spans.append((key, end - seconds, end))

    def received(self, when, kind, seq):
        if kind in (b'V', b'H'):
            self.first_arrivals.setdefault(kind, (seq, when))

    def initial_path(self):
        """V1 startup including its own pacing, independent of the steady window.

        A local sink receipt excludes decoding and display. Its read may start
        after side authentication. Never infer a V1 ACK from a later picture.
        """
        if not self.captures or not self.packets or self.packets[0][1] != 'V1' or b'V' not in self.first_media:
            return None
        origin = self.captures[0][0] - self.captures[0][1] / 1000

        def ms(when):
            return round((when-origin)*1000, 2) if when is not None else None

        def arrival(kind):
            item = self.first_arrivals.get(kind)
            if item and kind in self.first_media and self.first_media[kind][0] == item[0]:
                return ms(item[1])
            return None

        seq, preview = self.first_media[b'V']
        ack = self.first_receipt
        video = self.first_media.get(b'H')
        cost = next((elapsed for when, elapsed, count, _ in self.encodes if count and when <= preview), None)
        return dict(origin='first_capture_start', preview_bytes=self.packets[0][2],
                    preview_encode_ms=round(cost, 2) if cost is not None else None,
                    preview_budget_wait_ms=round(self.timings[0][1], 2) if self.timings else None,
                    preview_written_ms=ms(preview), preview_received_ms=arrival(b'V'),
                    preview_ack_ms=ms(ack[1]) if ack and ack[0] == seq else None,
                    h1_written_ms=ms(video[1]) if video else None, h1_received_ms=arrival(b'H'))

    def startup(self):
        # Packet fragments and cursor-only batches are never fresh desktop images.
        pictures = [(when, label) for when, label, _, visible in self.packets if visible]
        if not pictures:
            return None
        origin, first = pictures[0]

        def ms(at):
            return None if at is None else round((at - origin) * 1000, 2)

        h1 = next((at for at, tag in pictures if tag == 'H1'), None)
        # The worker call includes time in its queue and any remaining library load.
        cost = None if h1 is None else next(
            (round(elapsed, 2) for at, elapsed, count, _ in reversed(self.encodes) if count and at <= h1), None)
        second, following = pictures[1] if len(pictures) > 1 else (None, None)
        return dict(first=first, next=following, second_ms=ms(second),
                    first_ack_ms=ms(self.acks[0][0]) if self.acks else None,
                    first_h1_ms=ms(h1), first_h1_encode_ms=cost, reader_ready_ms=ms(self.reader_start))

    def window(self, start, end):
        if not 0 <= start < end or self.started is None:
            raise ValueError('Invalid observation window')
        duration = end - start
        lo, hi = self.started + start, self.started + end
        packets = [p for p in self.packets if lo <= p[0] < hi]
        acks = [ms for t, ms in self.acks if lo <= t < hi]
        photos = [when for when, _, _, pixels in packets if pixels]
        # Include empty intervals touching both boundaries, even if not a
        # single complete picture arrived. Never count cursor-only messages.
        boundaries = [lo, *photos, hi]
        before = [f for f in self.flights if f[0] < lo]
        flights = before[-1:] + [f for f in self.flights if lo <= f[0] < hi]
        gaps = [(a - self.started, b - a) for a, b in zip(boundaries, boundaries[1:])]
        first = self.started
        all_pictures = [t for t, _, _, pixels in self.packets if t < hi and pixels]
        first_gap = next((round(a - first, 3) for a, b in
                          zip([first, *all_pictures], all_pictures + [hi]) if b - a >= .25), None)
        details = {}
        for tag in sorted({p[1] for p in packets}):
            group = [p for p in packets if p[1] == tag]
            details[tag] = dict(packets=len(group), bytes=sum(p[2] for p in group),
                                pictures=sum(p[3] for p in group))
        spans = list(self.spans)
        if self.blocked is not None:
            spans.append(('ack_gate', self.blocked, hi))
        for name in ('ack_gate', 'budget_wait', 'drain'):
            details[name + '_ms'] = round(1000 * sum(max(0, min(b, hi) - max(a, lo))
                                                      for key, a, b in spans if key == name), 2)
        caps = [ms for t, ms in self.captures if lo <= t < hi]
        enc = [(ms, count, reason) for t, ms, count, reason in self.encodes if lo <= t < hi]
        waits = [ms for t, ms in self.sent_times if lo <= t < hi]
        timings = [(budget, drain) for t, budget, drain in self.timings if lo <= t < hi]
        avc = Counter(f'{fps}Hz/{rate//1000}kbps' for t, fps, rate in self.clocks if lo <= t < hi)
        return dict(seconds=[start, end], captures_s=round(len(caps)/duration, 2),
                    encoded_s=round(sum(count > 0 for _, count, _ in enc)/duration, 2),
                    pictures_s=round(len(photos)/duration, 2), acks_s=round(len(acks)/duration, 2),
                    longest_gap_ms=round(max(gap for _, gap in gaps)*1000, 2),
                    first_gap_250ms_s=first_gap,
                    inflight_peak=[max((x[idx] for x in flights), default=0) for idx in (1, 2)],
                    tls_down_B_s=round(sum(size for t, size in self.delivered if lo <= t < hi)/duration),
                    tls_peak_B=peak_bytes(self.delivered, lo, hi),
                    media_B_s=round(sum(p[2] for p in packets)/duration),
                    capture_ms=percentiles(caps), encode_ms=percentiles(ms for ms, _, _ in enc),
                    send_ms=percentiles(waits), ack_ms=percentiles(acks),
                    budget_per_picture_ms=percentiles(b for b, _ in timings),
                    drain_per_picture_ms=percentiles(d for _, d in timings),
                    avc_nominal=dict(avc), reasons=dict(Counter(reason for _, _, reason in enc)), **details)


class _Timing(dict):
    """Observe the production writer's actual sleep/drain intervals per chunk."""
    def __init__(self, trace, timing):
        super().__init__(timing)
        self.trace = trace

    def __setitem__(self, key, value):
        self.trace.waited(key, clock(), value - self[key])
        super().__setitem__(key, value)


class MeasuredHost(Loopback):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trace = Trace()
        self.batch = 0
        self.batch_start = None

    async def _read(self, reader):
        req = await super()._read(reader)
        if req['type'] == 'config' and self.trace.config is None:
            self.trace.config = {k: req[k] for k in ('width', 'height', 'display', 'role', 'adapt',
                                 'video', 'strategy', 'rate_kbps', 'input', 'timing', 'tile_codec') if k in req}
            if req.get('device_kind') == 'ipad':
                self.trace.config['device_kind'] = 'ipad'
        if req['type'] == 'ack':
            self.trace.ack(clock(), req['sequence'])
        return req

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        if typ not in MEDIA:
            return await super()._write(writer, lock, typ, value, *args, **kwargs)
        trace = self.trace
        if not self.batch:
            self.batch_start = clock()
        self.batch += len(value) + 5
        previous = kwargs.get('queued')
        if previous is not None:
            seq = struct.unpack_from('!I', value, 2)[0]

            def on_queue():
                previous()
                trace.sent(clock(), seq, self.batch)

            kwargs['queued'] = on_queue
        timing = kwargs['timing']
        kwargs['timing'] = _Timing(trace, timing)
        try:
            await super()._write(writer, lock, typ, value, *args, **kwargs)
        finally:
            timing.update(kwargs['timing'])
        done = clock()
        if trace.started is None:
            trace.alpn = writer.get_extra_info('ssl_object').selected_alpn_protocol()
        trace.written(done, typ, value)
        if previous is not None:
            trace.sent_times.append((done, (done - self.batch_start) * 1000))
            trace.timings.append((done, timing['budget_wait']*1000, timing['drain']*1000))
            self.batch = 0


@contextmanager
def observe(trace):
    # The harness runs one synthetic host per process. No instrumented code
    # or data is shipped with the production receiver.
    read, encode = Capture.read, server._EncoderWorker.encode
    gate = server.AdaptivePolicy.can_capture
    h264 = server.AdaptiveEncoder._h264

    def record_clock(encoder, *args, **kwargs):
        result = h264(encoder, *args, **kwargs)
        if result:
            trace.clocks.append((clock(), encoder.video_fps, encoder.video_parameters[2]))
        return result

    async def capture(source):
        started = clock()
        result = await read(source)
        finished = clock()
        trace.captures.append((finished, (finished - started)*1000))
        return result

    async def compress(worker, image, cursor):
        trace.pc_cadence = getattr(worker, 'pc_cadence', False)
        started = clock()
        result = await encode(worker, image, cursor)
        finished = clock()
        reason = worker.last_snapshot.get('reason')
        trace.encodes.append((finished, (finished - started)*1000, len(result),
                              reason if reason in server.STATUS_REASONS else 'other'))
        return result

    def allowed(policy, *args, **kwargs):
        decision = gate(policy, *args, **kwargs)
        if not decision and trace.blocked is None:
            trace.blocked = clock()
        elif decision and trace.blocked is not None:
            trace.spans.append(('ack_gate', trace.blocked, clock()))
            trace.blocked = None
        return decision

    with patch.object(server.AdaptiveEncoder, '_h264', record_clock), \
            patch.object(Capture, 'read', capture), patch.object(server._EncoderWorker, 'encode', compress), \
            patch.object(server.AdaptivePolicy, 'can_capture', allowed):
        yield


def credentials(root, host, mobile, view_only):
    key, cert = identity()
    folder = root/'credentials'
    folder.mkdir()
    pem = serialization.Encoding.PEM
    (folder/'cert.pem').write_bytes(cert.public_bytes(pem))
    (folder/'key.pem').write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                     serialization.NoEncryption()))
    pin = sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    if mobile:
        key, cert = identity()
        (root/'client.pk8').write_bytes(key.private_bytes(serialization.Encoding.DER,
                                         serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        (root/'client.der').write_bytes(cert.public_bytes(serialization.Encoding.DER))
        device = dict(name='Synthetic display', enabled=True, cert=cert.public_bytes(pem).decode('ascii'))
        (root/'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device]}}), 'utf8')
    else:
        key = pc_pairing.identity(root/'client', create=True)
        host.pc_pairs._store({}, pc_pairing.public_id(key), 'Synthetic display',
                             pc_pairing.Access(control=not view_only))
    return pin


def channels(root, host, mobile, pin, config, stack):
    if host.host != '127.0.0.1' or host.port <= 0:
        raise ValueError('Only temporary loopback hosts are allowed')

    def connect(session=None):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.load_verify_locations(str(root/'credentials'/'cert.pem'))
        if session is None:
            context.set_alpn_protocols([server.MOBILE_60_ALPN])
        raw = stack.enter_context(socket.create_connection((host.host, host.port), timeout=12))
        sock = stack.enter_context(context.wrap_socket(raw))
        if sha256(sock.getpeercert(binary_form=True)).hexdigest() != pin:
            raise ValueError('Unexpected synthetic endpoint')
        return sock, authenticate(sock, root, 'input-v1' if session else 'adaptive-v4', session)

    if mobile:
        screen, nonce = connect()
        send(screen, config)
        reply = until(screen, 'ready')
        if config['input']:
            side, _ = connect(nonce)
            until(side, 'input_ready')
    else:
        peer = Peer(root/'client', host.host, host.port)
        pc_pairing.write_map(peer.book, {peer.address: pin})
        channel = peer.connect('adaptive-v3', split=True, dict_tiles='tile_codec' in config,
                               device_hints='device_kind' in config)
        screen = stack.enter_context(channel.sock)
        channel.send(config)
        reply = channel.receive('ready')
        if config['input']:
            side = stack.enter_context(peer.connect_input(channel.nonce).sock)
    if reply.get('codec') != 'adaptive-v4':
        raise RuntimeError('Split display negotiation failed')
    return (screen, side) if config['input'] else (screen,)


def collect(sockets, trace, end, ack_delay_ms):
    """Respond only on the originating channel. No input, no retries."""
    stop = threading.Event()
    errors = []

    def drain(sock):
        try:
            if sock is sockets[0]:
                trace.reader_start = clock()
            while not stop.is_set():
                kind, body = receive(sock)
                if kind in MEDIA and body[1] & 2:
                    seq = struct.unpack_from('!I', body, 2)[0]
                    if sock is sockets[0] and body[0] == 1:
                        trace.received(clock(), kind, seq)
                    if ack_delay_ms:
                        stop.wait(ack_delay_ms / 1000)
                    send(sock, dict(type='ack', sequence=seq))
                elif kind == b'J' and body.get('type') == 'ping':
                    send(sock, {'type': 'pong', **{k: body[k] for k in ('probe', 'fence') if k in body}})
        except Exception as exc:
            if not stop.is_set():
                errors.append(type(exc).__name__)
                stop.set()

    workers = [threading.Thread(target=drain, args=(sock,), daemon=True) for sock in sockets]
    try:
        timeout = clock() + 15
        for worker in workers:
            worker.start()
        while not stop.wait(.01):
            if trace.started is None:
                if clock() > timeout:
                    raise TimeoutError('No first packet')
            elif clock() >= trace.started + end:
                break
        if errors:
            raise RuntimeError('Local sink failed: ' + errors[0])
    finally:
        stop.set()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for worker in workers:
            worker.join(2)


def run(route, *, start=2, end=18, rtt_ms=4, down_kbps=10000, ack_delay_ms=0,
        view_only=False, legacy_pc=False, pc_hints=False,
        desktop_size=DEFAULT_DESKTOP, request_size=DEFAULT_DESKTOP):
    for size in (desktop_size, request_size):
        if size not in FIXTURE_SIZES.values() or any(type(n) is not int for n in size):
            raise ValueError('Unsupported synthetic fixture size')
    if route not in ROUTES or not 0 <= start < end <= 120 or not 0 <= ack_delay_ms <= 1000:
        raise ValueError('Invalid synthetic test')
    protocol, strategy = route.split('-')
    mobile = protocol == 'mobile'
    if pc_hints and (mobile or legacy_pc):
        raise ValueError('Device hints here require a synthetic PC route with dict-v1')
    config = dict(type='config', role='display', strategy=strategy, video=strategy != 'office',
                  width=request_size[0], height=request_size[1], adapt=False,
                  rate_kbps=4096, display=True, input=not view_only,
                  tile_codec='dict-v1')
    if mobile:
        config.update(timing='ping-v1')
    elif legacy_pc:
        del config['tile_codec']
    elif pc_hints:
        config['device_kind'] = 'ipad'
    with TemporaryDirectory() as folder:
        root = Path(folder)
        link = SyntheticLink(rtt_ms, down_kbps)
        host = MeasuredHost(root, 'video-full', link, source_fps=60, fixed_pointer=True,
                            prepared_motion=True, desktop_size=desktop_size)
        pin = credentials(root, host, mobile, view_only)
        trace = host.trace
        with observe(trace), patch.object(server.device_profiles, 'warm_up'), \
                patch.object(server.device_profiles, 'local_kind', return_value='tower'), \
                patch.object(server.device_profiles, 'remember'):
            try:
                host.start()
                with ExitStack() as stack:
                    sockets = channels(root, host, mobile, pin, config, stack)
                    collect(sockets, trace, end, ack_delay_ms)
            finally:
                host.stop()
        trace.delivered = list(link.down.delivered)
        return dict(route=route, scene='video-full-16', source_hz=60, screen=trace.screen,
                    extra_rtt_ms=rtt_ms, down_kbps=down_kbps, sink_ack_delay_ms=ack_delay_ms,
                    alpn=trace.alpn, config=trace.config, configs=host.commands['config'],
                    side=len(sockets) == 2, pc_cadence=trace.pc_cadence,
                    video_errors=host.commands['video_error'], startup=trace.startup(),
                    initial_path=trace.initial_path(), stable=trace.window(start, end),
                    warmup_and_run=trace.window(0, end))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--route', action='append', choices=ROUTES)
    parser.add_argument('--rtt-ms', type=int, default=4)
    parser.add_argument('--down-kbps', type=int, default=10000)
    parser.add_argument('--ack-delay-ms', type=int, default=0)
    parser.add_argument('--view-only', action='store_true')
    parser.add_argument('--legacy-pc', action='store_true', help='PC v4 without dictionary support')
    parser.add_argument('--pc-hints', action='store_true', help='Use a synthetic tablet on the PC tile path')
    parser.add_argument('--desktop-size', choices=FIXTURE_SIZES, default='1920x1080',
                        help='Native synthetic desktop and capture dimensions')
    parser.add_argument('--request-size', choices=FIXTURE_SIZES, default='1920x1080',
                        help='Requested dimensions in config (adapt remains false)')
    args = parser.parse_args()
    routes = args.route or (ROUTES[:3] if args.pc_hints or args.legacy_pc else ROUTES)
    if args.pc_hints and (args.legacy_pc or 'mobile-auto' in routes):
        parser.error('Use PC tile routes for --pc-hints')
    for route in routes:
        print(json.dumps(run(route, rtt_ms=args.rtt_ms, down_kbps=args.down_kbps,
                             ack_delay_ms=args.ack_delay_ms, view_only=args.view_only,
                             legacy_pc=args.legacy_pc, pc_hints=args.pc_hints,
                             desktop_size=FIXTURE_SIZES[args.desktop_size],
                             request_size=FIXTURE_SIZES[args.request_size]), separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()
