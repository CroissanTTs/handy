"""Run in a dedicated process: python -m tests.pc_display_phase_probe --phase on

The real Windows encoder, PC TLS protocol and CPU decoder operate only on the
W-028 fixture. A 60 Hz sampling model is NOT an iPad layer or a touch test.
"""
import argparse
from bisect import bisect_left
from contextlib import ExitStack
import json
import math
from pathlib import Path
import socket
import struct
from tempfile import TemporaryDirectory
import threading
from time import perf_counter as clock
from unittest.mock import patch

from PIL import Image, ImageChops, ImageStat

from tests import video_path_probe as path
from tests.pc_display_phase import CAPABILITY, display_trial
from windows.pc_desktop import Decoder


class NativeBufferDecoder(Decoder):
    """Decode H1 to YUV. Skip full RGB copies on this V1/H1-only path."""
    def h264(self, raw, w, h, reset):
        import av
        if reset:
            self.video = av.CodecContext.create('h264', 'r')
            self.video.thread_count = 2
            self.video.thread_type = 'SLICE'
            self.video.options = {'err_detect': 'explode'}
        frame, = self.video.decode(av.Packet(raw))
        if (frame.is_corrupt or (reset and not frame.key_frame) or (frame.width, frame.height) != (w, h)):
            raise ValueError('Invalid synthetic AVC picture')
        return frame


def sample(image):
    if not isinstance(image, Image.Image):
        plane = image.reformat(width=96, height=54, format='rgb24', interpolation='POINT').planes[0]
        return Image.frombytes('RGB', (96, 54), plane, 'raw', 'RGB', plane.line_size, 1)
    return image.resize((96, 54), Image.Resampling.NEAREST)


class Host(path.MeasuredHost):
    def __init__(self, root, link):
        super().__init__(root, 'video-full', link, source_fps=60, fixed_pointer=True, prepared_motion=True)
        self.source = self.capture_factory()
        self.capture_factory = lambda: self.source
        self.reference = {id(img): sample(img) for img, _ in self.source.prepared}
        self.actual = []
        self.frame = {}
        self.finished = {}
        async def capture():
            now = clock()
            # Match Apple Film.read exactly. TLS and fixture warm-up
            # must not pick a different first picture on each run.
            origin = self.actual[0][0] if self.actual else now
            pair = self.source.frame_at(int((now-origin) * 60))
            self.actual.append((now, self.reference[id(pair[0])]))
            return pair

        self.source.read = capture

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        final = typ in path.MEDIA and value[1] & 2
        if final:
            sequence, = struct.unpack_from('!I', value, 2)
            self.frame[sequence] = self.actual[-1]
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if final:
            self.finished[sequence] = clock()


def channels(host, root, pin, view_only, resources):
    if host.host != '127.0.0.1' or host.port <= 0:
        raise ValueError('Expected the temporary loopback host')
    peer = path.Peer(root/'client', host.host, host.port)
    path.pc_pairing.write_map(peer.book, {peer.address: pin})
    display = peer.connect('adaptive-v3', split=True, dict_tiles=True, device_hints=True)
    sockets = [resources.enter_context(display.sock)]
    display.send(dict(type='config', role='display', strategy='auto', video=True, width=1920,
                      height=1080, adapt=False, rate_kbps=4096, display=True, input=not view_only,
                      tile_codec='dict-v1', device_kind='ipad'))
    ready = display.receive('ready')
    if ready.get('codec') != 'adaptive-v4' or ready.get('fps_limit') != 60:
        raise RuntimeError('Wrong synthetic session')
    if not view_only:
        sockets.append(resources.enter_context(peer.connect_input(display.nonce).sock))
    return sockets, ready.get('capabilities', []).count(CAPABILITY)


def tick(at, origin):
    index = math.floor((at-origin)*60) + 1
    next_tick = origin + index/60
    return next_tick, min(16666, max(0, int((next_tick-at)*1e6)))


def receive(host, sockets, *, end, feedback, offset_ms, rgb):
    # The sampling grid stays fixed after the first capture. ACK immediately
    # upon successful decode, without waiting for the synthetic refresh.
    rows = []
    errors = []
    stop = threading.Event()

    def drain(sock):
        decoder = (Decoder if rgb else NativeBufferDecoder)(dict_tiles=True)
        try:
            if sock is sockets[0]:
                host.trace.reader_start = clock()
            while not stop.is_set():
                kind, packet = path.receive(sock)
                arrived = clock()
                if kind in path.MEDIA:
                    if sock is not sockets[0] or packet[0] != 1 or (not rgb and kind == b'F'):
                        raise RuntimeError('Unexpected synthetic picture')
                    seq, pixels, _ = decoder.decode(kind, packet)
                    if not (packet[1] & 2):
                        continue
                    if pixels is None:
                        raise RuntimeError('Missing decoded pixels')
                    decoded = clock()
                    deadline, hint = tick(decoded, host.actual[0][0]+offset_ms/1000)
                    ack = dict(type='ack', sequence=seq)
                    if feedback and kind == b'H':
                        ack['refresh_us'] = hint
                    path.send(sock, ack)
                    host.trace.received(arrived, kind, seq)
                    if kind != b'F' or len(packet) > path.server.TILE_HEADER.size:
                        rows.append((seq, kind, arrived, decoded, deadline, sample(pixels)))
                elif kind == b'J' and packet.get('type') == 'ping':
                    path.send(sock, {'type': 'pong', **{k: packet[k] for k in ('probe', 'fence') if k in packet}})
        except Exception as exc:
            if not stop.is_set():
                errors.append(exc)
                stop.set()

    readers = [threading.Thread(target=drain, args=(sock,), daemon=True) for sock in sockets]
    for reader in readers:
        reader.start()
    try:
        timeout = clock() + 15
        while not stop.wait(.01):
            if host.trace.started is None:
                if clock() > timeout:
                    raise TimeoutError('Missing first packet')
            elif clock() >= host.trace.started + end:
                break
    finally:
        stop.set()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for reader in readers:
            reader.join(2)
    if errors:
        raise errors[0]
    if not rows or any(t.is_alive() for t in readers):
        raise RuntimeError('Incomplete synthetic decode')
    return rows


def gaps(times, lo, hi):
    markers = [lo, *(t for t in times if lo <= t < hi), hi]
    return round(1000*max(b-a for a, b in zip(markers, markers[1:])), 2)


def report(host, rows, trial, start, end):
    trace = host.trace
    origin = host.actual[0][0]
    lo, hi = trace.started+start, trace.started+end
    stable = trace.window(start, end)
    ticks = {row[4]: row for row in rows}  # latest completion wins at each tick
    selected = [row for when, row in ticks.items() if lo <= when < hi]
    captures = [t for t, _ in host.actual]
    misses, wakeups = [], []
    for scheduled, resumed in trial.targets:
        i = bisect_left(captures, resumed)
        if i < len(captures) and lo <= captures[i] < hi:
            misses.append((captures[i]-scheduled)*1000)
            wakeups.append((resumed-scheduled)*1000)
    colors, pixel_errors, sampled_ms, send_ms, decode_ms = [], [], [], [], []
    for seq, kind, _, decoded, at, pixels in selected:
        captured, expected = host.frame[seq]
        sampled_ms.append((at-captured)*1000)
        decode_ms.append((decoded-captured)*1000)
        if seq in host.finished:
            send_ms.append((host.finished[seq]-captured)*1000)
        if kind == b'H':
            colors.append(ImageStat.Stat(ImageChops.difference(pixels, expected)).mean)
            pixel_errors.append(sum(colors[-1])/3)
    first = {}
    for seq, kind, _, decoded, _, _ in rows:
        name = kind.decode('ascii')
        if name in first:
            continue
        # The earliest decoded frame of a kind can be replaced before its
        # next refresh. Report the first surviving tick, or no tick at all.
        modeled = next((row[4] for row in ticks.values() if row[1] == kind), None)
        first[name] = [round((t-origin)*1000, 2) if t is not None else None
                       for t in (host.finished.get(seq), decoded, modeled)]
    return dict(
        config=trace.config, video_errors=host.commands['video_error'],
        hints=trial.hints, accepted=trial.phase.valid, adjustments=len(trial.phase.shifts),
        delay_us=sum(v for _, v in trial.phase.shifts), first_send_decode_tick_ms=first,
        first_second_gap_ms=gaps(ticks, trace.started, trace.started+1),
        longest_ms=gaps(ticks, lo, hi), whole_gap_ms=gaps(ticks, trace.started, hi),
        tls_B_s=stable['tls_down_B_s'], peak_B=path.peak_bytes(trace.delivered, 0, float('inf')),
        sent_s=stable['pictures_s'], decoded_s=round(sum(lo <= r[3] < hi for r in rows)/(end-start), 3),
        modeled_changes_s=round(len(selected)/(end-start), 3),
        p50_p95_ms=dict(wake_error=path.percentiles(wakeups), capture_error=path.percentiles(misses),
                       capture_send=path.percentiles(send_ms), capture_decode=path.percentiles(decode_ms),
                       capture_model=path.percentiles(sampled_ms),
                       decode=path.percentiles((r[3]-r[2])*1000 for r in rows if lo <= r[3] < hi)),
        sampled_h1_rgb_mae=[round(sum(c)/len(c), 3) for c in zip(*colors)],
        sampled_h1_mae_p95=path.quantile(pixel_errors, .95), avc=stable['avc_nominal'])


def run(*, phase, weak=False, view_only=False, offset_ms=0., rgb=False, start=2, end=18):
    if phase not in ('off', 'on', 'silent') or not 0 <= start < end <= 30 or end < 1 or not 0 <= offset_ms < 1000/60:
        raise ValueError('Invalid synthetic trial')
    rtt, down = (180, 1800) if weak else (4, 10000)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        link = path.SyntheticLink(rtt, down)
        host = Host(root, link)
        pin = path.credentials(root, host, False, view_only)
        profiles = path.server.device_profiles
        with path.observe(host.trace), display_trial(host, enabled=phase != 'off') as trial, \
                patch.object(profiles, 'warm_up'), \
                patch.object(profiles, 'local_kind', return_value='tower'), patch.object(profiles, 'remember'):
            try:
                host.start()
                with ExitStack() as resources:
                    sockets, offered = channels(host, root, pin, view_only, resources)
                    if offered != int(phase != 'off'):
                        raise RuntimeError('Unexpected capability count')
                    rows = receive(host, sockets, end=end, feedback=bool(offered) and phase == 'on',
                                   offset_ms=offset_ms, rgb=rgb)
            finally:
                host.stop()
        host.trace.delivered = list(link.down.delivered)
        return dict(phase=phase, weak=weak, offset_ms=offset_ms, rgb=rgb, stable_s=[start, end], side=len(sockets) == 2,
                    **report(host, rows, trial, start, end))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('off', 'on', 'silent'), required=True)
    parser.add_argument('--view-only', action='store_true')
    parser.add_argument('--weak', action='store_true')
    parser.add_argument('--rgb', action='store_true', help='Include full Windows RGB conversion and copy')
    parser.add_argument('--offset-ms', type=float, default=0.)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
