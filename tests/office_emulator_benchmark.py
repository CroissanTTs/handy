"""Measure an installed Handy lab build. See tests/android/README.md.

No device discovery, installation, system input, real desktop or shared folders.
All host state is local and disposable. Only target an empty HandyPure012, HandyPure013 or HandyPerf014 AVD.
"""
import argparse
import asyncio
import base64
from collections import Counter, deque
from contextlib import contextmanager, ExitStack
import io
import json
import math
import os
from pathlib import Path
import re
import select
import socket
import struct
import threading
import subprocess
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from tests.office_workload_benchmark import SCENES, Settings, Workload
from tests.test_office_server import FakeInput, identity
from windows import device_profiles, pc_pairing
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, COPY, PATCH
from windows.office_server import OfficeReceiver
from windows.pc_pairing import Access

MIX = ((0, 'coding'), (7, 'scroll'), (14, 'video-window'), (24, 'video-full'),
       (34, 'typing'), (41, 'static'), (48, 'coding'))
AFTER_VIDEO = ((0, 'video-full'), (10, 'coding'))
WINDOWED = ((0, 'static'), (8, 'video-window'), (15, 'static'))
PROBE = 'org.handy.fixture/.HandyAppProbe'


def sections_for(scene):
    if scene == 'mixed':
        return MIX
    if scene == 'scroll-to-static':
        return ((0, 'scroll'), (10, 'static'))
    if scene == 'video-to-static':
        return ((0, 'video-full'), (6, 'static'))
    if scene in ('window-on-editor', 'window-fallback'):
        return WINDOWED
    return AFTER_VIDEO if scene == 'video-to-code' else ((0, scene),)
OFFICE = 'tcp:47993'


def local_target(serial, port):
    if not re.fullmatch(r'(?:emulator-|127\.0\.0\.1:)[1-9][0-9]{3,4}',serial) or not 1024 <= port <= 65535:
        raise ValueError('Specify a local, dedicated Android emulator and ADB port.')
    target = int(re.split('[-:]', serial)[-1])
    if target > 65535 or target < 1024:
        raise ValueError('Invalid local port.')
    return serial


class Lab:
    def __init__(self, serial, port):
        local_target(serial, port)
        self.adb = [str(Path(os.environ['ANDROID_HOME'])/'platform-tools/adb'),
                    '-H', '127.0.0.1', '-P', str(port), '-s', serial]
        if (self.execute('shell','getprop','ro.kernel.qemu') != '1'
                or self.execute('shell','getprop','ro.boot.qemu.avd_name') not in ('HandyPure012','HandyPure013','HandyPerf014')):
            raise RuntimeError('Only a HandyPure012, HandyPure013 or HandyPerf014 test AVD is accepted.')

    def execute(self, *args):
        result = subprocess.run(self.adb + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=185, encoding='utf-8', errors='replace')
        if result.returncode:
            raise RuntimeError('Cannot reach the dedicated fixture. Check the AVD, app.apk and test.apk.')
        return result.stdout.strip()

    def instrument(self, fixture, **fields):
        command = ['shell', 'am', 'instrument', '-w', '-e', 'fixture', fixture]
        for key, value in fields.items():
            # Every argument is a test constant, integer, base64 DER or hex.
            if not re.fullmatch(r'[a-zA-Z0-9/+=]+', str(value)):
                raise ValueError('Invalid test parameter.')
            command.extend(['-e', key, str(value)])
        result = self.execute(*command, PROBE)
        values = dict(re.findall(r'INSTRUMENTATION_RESULT:\s+([A-Za-z0-9]+)=([^\r\n]+)',result))
        if 'INSTRUMENTATION_CODE: -1' not in result or 'failure' in values:
            detail = {k: values[k][:110] for k in ('failure','stage','check','location','imeGap','keyTop','keyHeight','insetPx','winH','draftHeight','crop','geometry') if k in values}
            raise RuntimeError('Fixture did not complete: '+fixture+' '+repr(detail))
        return values


class Direction:
    """Small FIFO shared by both TLS connections in this direction."""
    def __init__(self, one_way_ms, kbps):
        if not 0 <= one_way_ms <= 750 or not 0 <= kbps <= 50000:
            raise ValueError('Use 0–1500 ms of round-trip delay and 0–50000 kbps.')
        self.propagation = one_way_ms / 1000
        self.kbps = kbps
        self.free = self.total = 0
        self.delivered = []
        self.lock = threading.Lock()

    def kb_per_second(self, start, end):
        return round(sum(size for when, size in self.delivered if start <= when < end)
                     / (1000*(end-start)), 2)

    def due(self, size, now):
        with self.lock:
            self.total += size
            duration = size * 8 / (1000 * self.kbps) if self.kbps else 0.0
            self.free = max(self.free, now) + duration
            return self.free + self.propagation

    def deliver(self, source, dest, stop):
        # Propagation may overlap. Reserve only a few ms of serialization at
        # a time so a large media write cannot monopolize the simulated line.
        pending = deque()
        sending_until = 0
        eof = False
        timer = None
        if os.name == 'nt':
            # Ordinary Windows Event.wait(0.004) can take 15.6 ms. Use the
            # app's private high-resolution timer without changing system policy.
            try:
                from windows.office_pointer_wait import PointerWait
                timer = PointerWait()
            except OSError:
                pass
        def pause(seconds):
            if timer:
                timer.wait(time.perf_counter() + seconds)
            else:
                stop.wait(seconds)
        try:
            while not stop.is_set():
                now = time.perf_counter()
                if pending and pending[0][0] <= now:
                    _, data = pending.popleft()
                    dest.sendall(data)
                    with self.lock:
                        self.delivered.append((time.perf_counter(),len(data)))
                    continue
                if eof and not pending:
                    break
                wait = min(.025, pending[0][0] - now) if pending else .025
                backoff = sending_until - now - .004
                if eof or len(pending) >= 512:
                    pause(wait)
                elif backoff > 0:
                    pause(min(wait, backoff))
                elif select.select([source], [], [], 0.0 if pending and timer else wait)[0]:
                    data = source.recv(1440)
                    if not data:
                        eof = True
                    else:
                        due = self.due(len(data), time.perf_counter())
                        pending.append((due, data))
                        sending_until = due - self.propagation
                elif pending and timer:
                    pause(min(wait, .002))
        except OSError:
            pass  # Closing either endpoint wakes an in-progress send/receive.
        finally:
            if timer:
                timer.close()
            try:
                dest.shutdown(socket.SHUT_WR)
            except OSError:
                pass


class SyntheticLink:
    """Insert a local socket pair inside the test receiver. No extra listener."""
    def __init__(self, rtt_ms, down_kbps):
        self.up = Direction(rtt_ms / 2, 0)
        self.down = Direction(rtt_ms / 2, down_kbps)

    @contextmanager
    def attach(self, raw):
        app, link = socket.socketpair()
        stop = threading.Event()
        workers = []
        with app, link:
            app.setblocking(False)
            raw.setblocking(True)
            try:
                for sock in (app, link, raw):
                    if sock.family == socket.AF_INET:
                        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                for line, src, dst in ((self.up, raw, link), (self.down, link, raw)):
                    task = threading.Thread(target=line.deliver, args=(src, dst, stop), daemon=True)
                    task.start()
                    workers.append(task)
                yield app
            finally:
                stop.set()
                for sock in (link, raw):
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                for task in workers:
                    task.join(.5)
                    if task.is_alive():
                        raise RuntimeError('Synthetic link did not stop.')


DEFAULT_DESKTOP = (1920, 1080)


class Desktop:
    def __init__(self, size=DEFAULT_DESKTOP):
        self.size = size

    async def configure(self, width, height, enabled=False, **_):
        if enabled:
            raise RuntimeError('Only synthetic geometry is supported.')
        return dict(width=self.size[0], height=self.size[1], adapted=False, reason='disabled')

    async def close(self):
        pass


class EchoInput(FakeInput):
    """Change the lab marker only after a release reaches the in-memory driver."""
    def __init__(self):
        super().__init__()
        self.color = (0,0,255)
        self.position, self.pressed = None, None

    def apply(self, value):
        super().apply(value)
        if value['type'] == 'move_abs':
            self.position = value['x'],value['y']
        elif value['type'] == 'button':
            hit = self.position == (32,32)
            if value['down']:
                self.pressed = value['button'] if hit else None
            else:
                if hit and self.pressed == value['button']:
                    self.color = (255,0,0) if value['button'] == 1 else (0,255,0)
                self.pressed = None


def verify_echo(info, events):
    raw = info.get('echoUs','')
    if info.get('echoPending')!='false' or info.get('echoFailed')!='false':
        raise RuntimeError('A synthetic click was not drawn before the probe timeout.')
    if info.get('v4') != 'true':
        raise RuntimeError('Echo requires the independent v4 control channel.')
    if info.get('side') != 'true' or not re.fullmatch(r'[1-9][0-9]{0,8}(?:,[1-9][0-9]{0,8}){3,399}', raw):
        raise RuntimeError('Missing or malformed synthetic draw timings.')
    samples = [int(part)/1000 for part in raw.split(',')]
    # Each press is positioned atomically by the server. Some releases also position it.
    if any(e.get('type') not in ('move_abs','button') for e in events):
        raise RuntimeError('Unexpected synthetic action.')
    buttons, positioned = [], False
    for event in events:
        if event['type'] == 'move_abs':
            if (event.get('x'),event.get('y')) != (32,32):
                raise RuntimeError('Click missed the colored marker.')
            positioned = True
        elif not positioned:
            raise RuntimeError('No marker position before click.')
        else:
            buttons.append((event.get('button'),event.get('down')))
            if not event.get('down'):
                positioned = False
    pairs = [(1 if i%2==0 else 3,down) for i in range(len(samples)) for down in (True,False)]
    if buttons != pairs:
        raise RuntimeError('Missing, reordered or unmatched click and draw.')
    return dict(samples=len(samples), p50_ms=quantile(samples,.50), p95_ms=quantile(samples,.95),
                left_p50_ms=quantile(samples[::2],.50), right_p50_ms=quantile(samples[1::2],.50),
                left_p95_ms=quantile(samples[::2],.95), right_p95_ms=quantile(samples[1::2],.95))


class Capture:
    def __init__(self, scene, *, source_fps=30, avatar_fps=12, fixed_pointer=False, prepared_motion=False, echo=None,
                 stop_motion=None, desktop_size=DEFAULT_DESKTOP):
        self.echo = echo
        self.stop_motion = stop_motion
        if type(source_fps) is not int or source_fps not in (30,60):
            raise ValueError("Choose the 30 Hz or 60 Hz fixture clock.")
        self.fps = source_fps
        if type(avatar_fps) is not int or not 1 <= avatar_fps <= source_fps:
            raise ValueError("Avatar updates must not exceed the source clock.")
        if prepared_motion and (scene not in ("video-full","video-window") or echo or not fixed_pointer):
            raise ValueError("Prepared motion requires one fixed-pointer video and no click injection.")
        self.fixed_pointer = fixed_pointer
        self.segments = sections_for(scene)
        self.scenes = {key: Workload(Settings(size=desktop_size, fps=source_fps, avatar_fps=avatar_fps), key) for _, key in self.segments}
        # Prepare at most 16 immutable images (about 127 MiB at 1080p).
        # A ping-pong traversal never repeats an end frame.
        self.prepared = ()
        if prepared_motion:
            self.prepared = tuple(self.frame_at(i) for i in range(16))
        self.started = time.perf_counter()

    def frame_at(self, index):
        cache = self.prepared
        if cache:
            step = index % 30
            return cache[min(step, 30-step)]
        start, scene = max(pair for pair in self.segments if pair[0]*self.fps <= index)
        if self.stop_motion is not None and self.stop_motion.is_set():
            start, scene = 0, 'static'
        picture, pointer = self.scenes[scene].frame(index-self.fps*start)
        if self.echo is not None:
            # A still source reuses its bitmap. Never write into an already submitted frame.
            if picture is self.scenes[scene].base:
                picture = picture.copy()
            picture.paste(self.echo.color, (0,0,64,64))
            picture._handy_frozen = True
        return picture, (0,0,False) if self.fixed_pointer else pointer

    async def read(self):
        index = int((time.perf_counter()-self.started)*self.fps)
        if self.prepared:
            return self.frame_at(index)
        return await asyncio.to_thread(self.frame_at, index)

    def close(self):
        self.prepared = ()


class Loopback(OfficeReceiver):
    fixture_codecs = ('adaptive-v3','adaptive-v4','input-v1')
    fixture_alpn = None

    def __init__(self, path, scene, link=None, *, source_fps=30, avatar_fps=12, fixed_pointer=False,
                 prepared_motion=False, echo=False, stop_motion=None, desktop_size=DEFAULT_DESKTOP):
        self.link = link
        self.packets, self.feedback, self.events = [], [], []
        self.caps, self.modes = [], []
        self.issued = {}
        self.commands = Counter()
        self.versions = Counter()
        self.keys = EchoInput() if echo else FakeInput()
        self.first = None
        super().__init__(path, host='127.0.0.1', port=0,
                         capture_factory=lambda: Capture(scene, source_fps=source_fps, avatar_fps=avatar_fps, fixed_pointer=fixed_pointer,
                                                         prepared_motion=prepared_motion, echo=self.keys if echo else None,
                                                         stop_motion=stop_motion, desktop_size=desktop_size),
                         input_factory=lambda: self.keys, display_factory=lambda _: Desktop(desktop_size),
                         readonly_display_factory=lambda _: Desktop(desktop_size))

    def _prepare_endpoint(self):
        listener, context = super()._prepare_endpoint()
        try:
            if self.fixture_alpn is not None:
                context.set_alpn_protocols([self.fixture_alpn])
            return listener, context
        except Exception:
            listener.close()
            raise

    async def _connection(self, raw):
        if self.link is None:
            return await super()._connection(raw)
        with raw, self.link.attach(raw) as local:
            await super()._connection(local)

    def _log(self, event):
        if event.startswith(('session_failed','session_rejected','startup_first','view_config',
                             'codec_negotiated','split_input')):
            self.events.append(event)

    async def _status(self, writer, lock, view):
        if self.first is not None and view.feedback:
            cap = view.feedback.video_limit()
            if not self.caps or self.caps[-1][-1] != cap:
                self.caps.append((round(time.perf_counter()-self.first, 3),cap))
        return await super()._status(writer, lock, view)

    async def _read(self, reader):
        request = await super()._read(reader)
        command = request['type']
        if command in ('auth','pc_auth') and request.get('codec') not in self.fixture_codecs:
            raise ValueError('This host only accepts synthetic desktop and input sessions.')
        self.commands[command] += 1
        if command == 'config':
            self.modes.append(request.get('display'))
        if command == 'ack':
            start = self.issued.pop(request['sequence'], None)
            if start is not None:
                now = time.perf_counter()
                self.feedback.append((now, request['sequence'], (now-start)*1000, len(self.issued)))
        return request

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        media = typ in (b'F',b'V',b'H')
        if media and value[1] & 2:
            self.issued[struct.unpack_from('!I', value, 2)[0]] = time.perf_counter()
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if media:
            self.versions[typ.decode('ascii')+str(value[0])] += 1
            now = time.perf_counter()
            if self.first is None:
                self.first = now
            self.packets.append((now-self.first, typ.decode('ascii'), len(value)+5,
                                 typ != b'F' or len(value)>19, bool(value[1]&1)))


def quantile(values, q):
    return round(sorted(values)[math.ceil(len(values)*q)-1], 2) if values else None


def interval(packets, receipts, start, end):
    if not 0 <= start < end:
        raise ValueError('Invalid sampling interval.')
    frames = [x for x in packets if start <= x[0] < end]
    durations = [x[2] for x in receipts if start <= x[0] < end]
    seconds = end-start
    return dict(start=start, end=end, media_kB_s=round(sum(x[2] for x in frames)/(1000*seconds),2),
                envelopes_s=round(len(frames)/seconds,2), pixel_envelopes_s=round(sum(x[3] for x in frames)/seconds,2),
                acknowledgments_s=round(len(durations)/seconds,2), video=sum(x[1]=='H' for x in frames),
                send_to_ack_p50_ms=quantile(durations,.5), send_to_ack_p95_ms=quantile(durations,.95))


def editor_reference(image, width=1920, *, full=False):
    """Hash all static editor rows in the full-resolution Android bitmap."""
    import hashlib
    if image.mode != 'RGB' or image.size != (1920, 1080):
        raise ValueError('The accuracy fixture requires the native 1080p source.')
    sha = hashlib.sha256()
    for top, bottom in ([(0,1080)] if full else [(68,544), (608,1080)]):
        sha.update(image.crop((0,top,width,bottom)).tobytes())
    return sha.hexdigest()


def final_editor_reference(*, full):
    # Only the coding workload removes a line to make room for animated typing.
    source = Workload(Settings(), 'static' if full else 'coding')
    return editor_reference(source.base, full=full)


def check_pc_config(first, alpn, rate, view_only, legacy):
    """Reject a late policy correction or a display grant inferred from a hint."""
    expected = dict(type='config', width=1920, height=1080, display=True, role='display', adapt=False,
                    video=not legacy, strategy='office' if legacy else 'auto', rate_kbps=rate, input=not view_only)
    if legacy:
        if alpn != pc_pairing.PC_SPLIT_ALPN:
            raise RuntimeError('Did not exercise the plain PC v4 compatibility path.')
    else:
        if alpn not in (pc_pairing.PC_TILES_ALPN, device_profiles.PC_TILES):
            raise RuntimeError('PC dictionary protocol was not negotiated.')
        expected['tile_codec'] = 'dict-v1'
        if alpn == device_profiles.PC_TILES:
            if first.get('device_kind') not in ('android', 'fold', 'droidpad', 'harmony', 'matepad'):
                raise RuntimeError('Unexpected synthetic Android device hint.')
            expected['device_kind'] = first['device_kind']
    if first != expected or any(type(first[k]) is not type(v) for k,v in expected.items()):
        raise RuntimeError('Unexpected first PC config. Check the policy, grants and negotiated extensions.')


def reject_h1(body):
    """Change one SPS profile byte in the lab. Android rejects before submitting to MediaCodec."""
    if (len(body) < VIDEO_HEADER.size or body[:2] != b'\x01\x03'
            or VIDEO_HEADER.unpack_from(body)[-1] != len(body)-VIDEO_HEADER.size):
        raise ValueError('Need an independent H1 picture.')
    # Escaped Annex B payloads cannot contain an unescaped start code.
    match = re.search(rb'\0\0\x01[\x27\x47\x67]\x42', body[VIDEO_HEADER.size:])
    if not match:
        raise ValueError('Expected a Baseline SPS at the start of the synthetic stream.')
    profile = VIDEO_HEADER.size + match.end() - 1
    return body[:profile] + b'\x4d' + body[profile+1:]


def h1_window(receipts, start, end):
    if not 0 <= start < end:
        raise ValueError('Invalid H1 sampling interval.')
    times = [t for t in receipts if start <= t < end]
    edges = [start, *times, end]
    return dict(h1_acks=len(times), h1_acks_s=round(len(times)/(end-start), 2),
                h1_ack_gap_ms=round(max(b-a for a, b in zip(edges, edges[1:]))*1000, 2))


def h1_reset_gaps(pictures, received, start, end):
    """H-to-H reset ACK gaps on the host clock. Excludes startup, tiles and missing receipts."""
    previous = None
    gaps = []
    for seq, (tag, reset) in pictures.items():
        now = received.get(seq) if tag == 'H1' else None
        if (reset and previous is not None and now is not None and start <= previous <= now < end):
            gaps.append(round((now-previous)*1000, 2))
        previous = now
    return gaps


def device_window(info, window_ms):
    """Android presentation callbacks on the device clock, independent of all host ACK timing."""
    raw = base64.b64decode(info.pop('deviceNs', ''), validate=True)
    count = int(info.get('deviceCount', 0))
    polls = int(info.get('devicePolls', 0))
    if window_ms <= 2000 or len(raw) != 8*count or count < 1 or polls < 2:
        raise RuntimeError('Missing device callback samples. Rebuild the Android test fixture.')
    times = [ns for ns, in struct.iter_unpack('!Q', raw)]
    start, end = 2_000_000_000, window_ms*1_000_000
    if times[0] != 0 or times[-1] >= end or any(a >= b for a,b in zip(times, times[1:])):
        raise RuntimeError('Unordered or out-of-window Android callbacks.')
    stable = [t for t in times if t >= start]
    bins = [0]*((window_ms-2000+999)//1000)
    for t in stable:
        bins[(t-start)//1_000_000_000] += 1
    intervals = [(b-a)/1_000_000 for a,b in zip(stable,stable[1:])]
    edges = [start, *stable, end]
    return dict(clock='android_ns_from_first_presentation', seconds=[2, window_ms/1000],
                callbacks=len(stable), callbacks_s=round(len(stable)*1000/(window_ms-2000), 2),
                per_second=bins, interval_p95_ms=quantile(intervals,.95),
                longest_gap_ms=round(max(b-a for a,b in zip(edges,edges[1:]))/1_000_000, 2),
                polls=polls)


def mac_packets(cursor=False, reject=False, reject_base=False):
    """Odd-sized, multi-slice Mac fixture. There are no user-selected files."""
    from PIL import Image

    def solid(size, fmt, rgb):
        out = io.BytesIO()
        Image.new('RGB', size, rgb).save(out, fmt)
        return out.getvalue()

    if reject and reject_base:
        raise ValueError('Use only one Mac recovery point.')
    path = Path(__file__).resolve().parents[1]/'docs/protocol/pc-v3-video.json'
    packets = json.loads(path.read_text('utf8'))['packets']
    w, h = 321, 181
    preview = solid((w,h), 'JPEG', (89,31,46))
    yield b'V', VIDEO_HEADER.pack(1,3,1,w,h,0,0,0,len(preview))+preview
    for seq in (2,3):
        body = base64.b64decode(packets[seq+1]['wire_base64'], validate=True)[5:]
        version, flags, _, width, height, *rest = VIDEO_HEADER.unpack_from(body)
        if (version, flags, width, height) != (1, 3 if seq == 2 else 2, w, h):
            raise ValueError('Unexpected synthetic Mac picture.')
        yield b'H', VIDEO_HEADER.pack(1, flags, seq, w, h, *rest) + body[VIDEO_HEADER.size:]
        if reject:
            # The media owner waits for video_error, not an ACK of the rejected picture.
            # A falsely acknowledged but unapplied replacement must not retain the startup JPEG.
            if cursor:
                # Already in flight at rejection. The client must still validate
                # wire order, without displaying or acknowledging this cursor.
                yield b'F', HEADER.pack(1,2,3,w,h,13,17,1,0,0)
            preview = solid((w,h), 'JPEG', (40,190,84))
            yield b'V', VIDEO_HEADER.pack(1,3,3+int(cursor),w,h,0,0,0,len(preview))+preview
            break
    seq = 4 + int(cursor and reject)
    if cursor and not reject:
        yield b'F', HEADER.pack(1,2,seq,w,h,13,17,1,0,0)
        seq += 1
    # The second video picture's moving orange block is now at (110,76).
    # The PNG is deliberately unlike either the initial JPEG or the video.
    moved = COPY.pack(94,60,190,60,32,32)
    if reject_base:
        # First patch needs the already ACKed H1 as its canvas. Include a
        # second dependent image in flight before waiting for video_error.
        damaged = solid((32,32), 'PNG', (248,3,9))
        yield b'F', (HEADER.pack(1,2,seq,w,h,13,17,1,1,1) + moved +
                     PATCH.pack(0,0,32,32,1,len(damaged)) + damaged)
        yield b'F', (HEADER.pack(1,2,seq+1,w,h,13,17,1,0,1) +
                     PATCH.pack(256,64,32,32,1,len(damaged)) + damaged)
        preview = solid((w,h), 'JPEG', (40,190,84))
        yield b'V', VIDEO_HEADER.pack(1,3,seq+2,w,h,0,0,0,len(preview))+preview
        seq += 3
    patch = solid((32,32), 'PNG', (132,29,232))
    yield b'F', (HEADER.pack(1,2,seq,w,h,13,17,1,1,1) + moved +
                 PATCH.pack(0,0,32,32,1,len(patch)) + patch)


async def replay_mac(host, writer, lock, encoder, closing, ready, args):
    await host._write(writer, lock, b'J', dict(type='ready', width=321, height=181, tile=64,
                      codec='adaptive-v4', platform='macos', capabilities=[], fps_limit=24))
    await host._write(writer, lock, b'J', dict(type='state', display=True, width=321, height=181,
                      adapted=False, reason='disabled'))
    readback = args.reject_mac_base
    for kind, body in mac_packets(args.mac_cursor, args.reject_first_h1, readback):
        seq = struct.unpack_from('!I', body, 2)[0]

        def queued():
            encoder.policy.sent(seq, len(body) + 5)
            ready.set()

        await host._write(writer, lock, kind, body, queued=queued, timing=dict(budget_wait=0., drain=0.))
        # The rejected H plus cursor, or failed readback plus second
        # dependent patch, have no ACK. The next reset needs a real error.
        inflight = (args.reject_first_h1 and args.mac_cursor) or readback
        if inflight and seq == host.rejected_seq:
            continue
        # Use the real Android ACK or error, never a timer, to release the next picture.
        after_fault = (host.rejected_seq is not None and seq == host.rejected_seq + int(inflight))
        while not closing.is_set():
            if after_fault:
                if host.commands['video_error']:
                    break
            elif seq in host.received:
                break
            await asyncio.sleep(.005)
        if closing.is_set():
            return
        if readback and (seq == 3 or after_fault):
            # Only AFTER actual ACK/error. Leave the latched video and then
            # the paused renderer observable to the instrumentation.
            await asyncio.sleep(.6)
        elif kind == b'H' and seq != host.rejected_seq:
            await asyncio.sleep(.2)  # Leave the live surface visible through one UI sampling interval.
    await closing.wait()


def packed_count(body):
    """Count actual dictionary-format tiles independently of the ALPN offer."""
    copies, patches = HEADER.unpack_from(body)[-2:]
    offset = HEADER.size + copies * COPY.size
    total = 0
    for _ in range(patches):
        slot, size = PATCH.unpack_from(body, offset)[-2:]
        total += int(bool(slot >> 16))
        offset += PATCH.size + size
    return total


def pc_host(root, args, link, stack, **params):
    # Lazy import: the sender-side probe itself uses this module's Capture and Loopback.
    from unittest.mock import patch
    from tests.video_path_probe import MeasuredHost, observe

    class Host(MeasuredHost):
        def __init__(self):
            self.stop_motion = threading.Event() if args.reject_first_h1 and args.scene == 'video-to-static' else None
            super().__init__(root, args.scene, link, stop_motion=self.stop_motion, **params)
            self.auth = Counter()
            self.initial = None
            self.received = {}
            self.pictures = {}
            self.patched_pictures = set()
            self.rejected_seq = None
            self.error_after_injection = False
            self.before_error = ()
            self.packed = Counter()
            if args.pc_legacy:
                self.fixture_alpn = pc_pairing.PC_SPLIT_ALPN
            elif args.scene == 'mac-patch':
                self.fixture_alpn = pc_pairing.PC_TILES_ALPN

        async def _read(self, reader):
            req = await super()._read(reader)
            if req['type'] == 'pc_auth':
                self.auth[req['codec']] += 1
            elif req['type'] == 'config' and self.initial is None:
                self.initial = dict(req)  # The server removes negotiated fields in place.
            elif req['type'] == 'ack':
                self.received.setdefault(req['sequence'], time.perf_counter())
            elif req['type'] == 'video_error':
                self.error_after_injection = self.rejected_seq is not None
                self.before_error = tuple(self.received)
            return req

        async def _write(self, writer, lock, typ, value, *rest, **kwargs):
            if typ in (b'F', b'H', b'V'):
                seq = struct.unpack_from('!I', value, 2)[0]
                if typ == b'F':
                    if HEADER.unpack_from(value)[-1]:
                        self.patched_pictures.add(seq)
                        if args.reject_mac_base and self.rejected_seq is None:
                            self.rejected_seq = seq
                    count = packed_count(value)
                    if count:
                        self.packed[seq] += count
                if typ == b'H' and args.reject_first_h1 and self.rejected_seq is None:
                    value = reject_h1(value)
                    self.rejected_seq = seq
                    if self.stop_motion is not None:
                        # This tests recovery with no further motion. Never use
                        # this run as a sample of moving-video throughput.
                        self.stopped_at = time.perf_counter()-self.first if self.first is not None else 0
                        self.stop_motion.set()
                # One logical picture can span several F1 packets. Only the
                # first carries reset. Never count the individual fragments as ACKs.
                self.pictures.setdefault(seq, (typ.decode()+str(value[0]), bool(value[1]&1)))
            await super()._write(writer, lock, typ, value, *rest, **kwargs)

        async def _frames_v2(self, writer, lock, encoder, closing, ready, view):
            if args.scene == 'mac-patch':
                return await replay_mac(self, writer, lock, encoder, closing, ready, args)
            await super()._frames_v2(writer, lock, encoder, closing, ready, view)

    host = Host()
    stack.enter_context(observe(host.trace))
    for name, result in [('warm_up', None), ('local_kind', 'tower'), ('remember', None)]:
        stack.enter_context(patch.object(device_profiles, name, return_value=result))
    return host


def verify_pc_scroll(rate, confirmed_tiles, pictures, receipts, info, patched_pictures):
    if str(info.get('matchedPixels')) != '2073600':
        raise RuntimeError('Incomplete final editor comparison.')
    if confirmed_tiles:
        return
    # At the lowest video rate Windows may handle the entire scroll as H1,
    # followed by aligned PNG repair batches. These do not use packed RGB.
    if rate == 1024 and info.get('sawVideo') == 'true':
        confirmed_h = repaired = False
        for seq, (tag, reset) in pictures.items():
            if tag == 'H1' or reset:
                confirmed_h = tag == 'H1' and seq in receipts
                repaired = False
            elif tag == 'F1' and confirmed_h and seq in receipts and seq in patched_pictures:
                # A later reset would discard this base. Cursor-only F1 and
                # copies without patches do not prove lossless pixel repair.
                repaired = True
        if repaired:
            return
    raise RuntimeError('No acknowledged dict-v1 tiles or verified 1024 kbps video repair.')


def pc_report(host, info, args):
    trace = host.trace
    check_pc_config(host.initial or {}, trace.alpn, args.rate, args.view_only, args.pc_legacy)
    expected = Counter({'adaptive-v4': 1})
    if not args.view_only:
        expected['input-v1'] = 1
    if (host.auth != expected or info.get('v4') != 'true' or host.commands['auth'] or
            info.get('side') != str(not args.view_only).lower()):
        raise RuntimeError('Unexpected PC authentication or input channel.')
    if args.view_only and (host.keys.events or set(host.commands)-{'pc_auth','config','ack','pong','video_error','stop'}):
        raise RuntimeError('Unexpected command or input on the display-only PC link.')
    mac = args.scene == 'mac-patch'
    if (trace.screen != ([321,181] if mac else [1920,1080]) or not host.received
            or set(host.versions)-{'H1','F1','V1'}):
        raise RuntimeError('Expected PC frames in native geometry and at least one ACK.')
    h1 = [seq for seq, (tag, _) in host.pictures.items() if tag == 'H1']
    if args.pc_legacy and (h1 or host.packed or trace.pc_cadence):
        raise RuntimeError('Video or dictionary traffic on the plain PC connection.')
    confirmed_tiles = sum(n for seq,n in host.packed.items() if seq in host.received)
    if not args.pc_legacy and args.scene == 'scroll-to-static' and args.verify_editor:
        verify_pc_scroll(args.rate, confirmed_tiles, host.pictures, host.received, info, host.patched_pictures)
    recovery = None
    errors = host.commands['video_error']
    drained = {3} if mac and args.mac_cursor and args.reject_first_h1 else set()
    if drained and (host.pictures.get(3) != ('F1', False) or 3 in host.received):
        raise RuntimeError('Cursor-only F1 before PC recovery must be drained without ACK.')
    if args.reject_mac_base:
        first = 4 + int(args.mac_cursor)
        # Both video frames and the optional cursor are already acknowledged.
        # A new JPEG starts a clean canvas. No failed delta may be presented.
        before = tuple(range(1, first))
        drained = {first, first+1}
        if (not mac or host.rejected_seq != first or h1 != [2,3] or host.before_error != before
                or errors != 1 or not host.error_after_injection or info.get('enabled') != 'false'
                or not all(info.get(k) == 'true' for k in ('sawVideo','baseUnavailable','baseWaiting','baseRecovered'))
                or tuple(host.received) != (*before, first+2, first+3)
                or any(host.pictures.get(seq) != ('F1', False) for seq in (*drained, first+3))
                or host.pictures.get(first+2) != ('V1', True)):
            raise RuntimeError('Missing independent Mac readback recovery or out-of-order ACK.')
        recovery = 'V1'
    elif args.reject_first_h1:
        # In-flight H1 pictures sent before the error reached the sender do not
        # count as recovery. Require a new, independently decodable bitmap.
        if (not h1 or h1[0] != host.rejected_seq or not host.error_after_injection or errors != 1 or info.get('enabled') != 'false'
                or info.get('sawVideo') != 'false' or any(seq in host.received for seq in h1)):
            raise RuntimeError('Expected one rejected H1 with no presentation ACK.')
        restored = [(seq, tag, reset) for seq, (tag, reset) in host.pictures.items()
                    if seq > host.rejected_seq and tag != 'H1' and seq not in drained]
        if (not restored or not restored[0][2] or restored[0][0] not in host.received
                or h1[-1] > restored[0][0]):
            raise RuntimeError('Missing independent, acknowledged V1/F1 recovery.')
        recovery = restored[0][1]
    elif errors:
        raise RuntimeError('Unexpected PC video error.')
    elif not args.pc_legacy and args.scene in ('video-full','video-to-code','video-to-static','mac-patch'):
        if not h1 or info.get('sawVideo') != 'true' or not any(seq in host.received for seq in h1):
            raise RuntimeError('Missing Android H1 presentation.')
    if mac:
        # The trace deliberately ends in a still patch. Verify *all* scripted
        # receipts rather than imposing the moving-video cadence on this scene.
        if (set(host.pictures)-{host.rejected_seq}-drained != set(host.received)
                or info.get('macPatch') != 'true' or host.versions['F1'] != 1 + int(args.mac_cursor) + 2*int(args.reject_mac_base)):
            raise RuntimeError('Incomplete Mac AVC to non-reset F1 replay.')
    times = [when-trace.started for seq, when in host.received.items()
             if host.pictures.get(seq, (None,))[0] == 'H1']
    trace.delivered = list(host.link.down.delivered)

    def stats(start):
        end = args.ms/1000
        result = trace.window(start, end)
        result.update(h1_window(times, start, end))
        result['h1_reset_ack_gaps_ms'] = h1_reset_gaps(host.pictures,host.received,
                                                    trace.started+start,trace.started+end)
        result['tls_up_B_s'] = round(sum(n for t,n in host.link.up.delivered
                                         if trace.started+start <= t < trace.started+end)/(end-start))
        return result

    client = device_window(info, args.ms) if args.scene == 'video-full' and not args.pc_legacy else None
    return dict(alpn=trace.alpn, config={k:v for k,v in host.initial.items() if k != 'type'},
                configs=host.commands['config'], side=not args.view_only, pc_cadence=trace.pc_cadence,
                screen=trace.screen, packed_tiles=sum(host.packed.values()), acknowledged_packed_tiles=confirmed_tiles,
                video_errors=errors, recovery=recovery,
                startup=trace.startup(), stable=stats(2), warmup_and_run=stats(0), client=client)


def validate_pc_options(args):
    if not getattr(args, 'pc_video', False):
        if (getattr(args,'pc_legacy',False) or getattr(args,'reject_first_h1',False) or
                getattr(args,'mac_cursor',False) or getattr(args,'reject_mac_base',False)
                or args.scene in ('mac-patch','scroll-to-static','video-to-static')):
            raise ValueError('This synthetic scenario requires --pc-video.')
        return
    args.pc = True
    if args.mode != 0 or args.rate < 1024 or args.switch_purpose or args.echo_clicks:
        raise ValueError('PC video requires mode 0, >=1024 kbps and no input/role experiments.')
    if args.scene == 'mac-patch' and (not args.view_only or args.pc_legacy or args.verify_editor):
        raise ValueError('The scripted Mac test requires --pc-video --view-only without editor verification.')
    if args.reject_mac_base and (args.scene != 'mac-patch' or args.reject_first_h1):
        raise ValueError('Reject an imported Mac base only on the scripted Mac path after successful H1.')
    if args.mac_cursor and args.scene != 'mac-patch':
        raise ValueError('Use --mac-cursor with --scene mac-patch.')
    if args.reject_first_h1 and (args.pc_legacy or args.scene not in ('video-to-static','mac-patch')):
        raise ValueError('Reject H1 only on a PC video-to-static or mac-patch run.')
    if args.reject_first_h1 and args.scene == 'video-to-static' and not args.verify_editor:
        raise ValueError('Use --verify-editor to prove that recovery restores all static text.')


def verify_delivery(result, *, switching=False):
    """A retained first frame alone cannot pass a moving desktop benchmark."""
    if switching:  # Intentional periods with the display suspended.
        return
    grace = max(3., 2*result['rtt_ms']/1000+1.)
    pc = result.get('pc_delivery')
    if pc and pc.get('client') is not None:
        client, stable = pc['client'], pc['stable']
        if not stable['h1_acks'] or stable['h1_ack_gap_ms'] > grace*1000:
            raise RuntimeError('PC H1 ACKs stalled in the steady window.')
        if not client['callbacks'] or client['longest_gap_ms'] > grace*1000:
            raise RuntimeError('Android presentation callbacks stalled in the steady window.')
    for section in result['steady']:
        name, start, end = section['scene'], section['start'], section['end']
        if name in ('static', 'cursor') or end-start < 2:
            continue
        # Use only packets that carry pixels. Idle pointer and heartbeat
        # traffic may continue even after the decoder has stopped.
        changes = [t for t, _, _, visual, _ in result['packets'] if visual and start <= t < end]
        receipts = [t for t, *_ in result['ack'] if start <= t < end]
        # Allow propagation at the boundaries, not an unbounded stale tail.
        for label, events in (('pixels', changes), ('feedback', receipts)):
            edges = [start, *events, end]
            if not events or max(b-a for a, b in zip(edges, edges[1:])) > grace:
                raise RuntimeError(f'Presentation stalled in {name} ({label}, {start}..{end}s).')


def verify_switches(info, modes, events):
    if modes != [True,False,True] or any(info.get(key) != 'true' for key in ('switched','bounced','paused')):
        raise RuntimeError('Expected one acknowledged pause and one restart.')
    held, sequence, texts = set(), [], 0
    for event in events:
        kind = event['type']
        if kind == 'text' and event['text'] == 'Handy 端侧合成校验':
            texts += 1
            continue
        if kind == 'move_abs' and held == {'key'}:
            # A v3+ positioned mouse-down moves the fake driver before pressing.
            continue
        if kind not in ('key','button') or event['down'] == (kind in held):
            raise RuntimeError('Unexpected synthetic input during canvas change.')
        if event['down']:
            held.add(kind)
        else:
            held.remove(kind)
        sequence.append((kind, event['down']))
    if texts < 3 or sequence != [('key',True), ('button',True), ('button',False), ('key',False)]:
        raise RuntimeError('Incomplete input sequence across the canvas change.')


def run(lab, args):
    validate_pc_options(args)
    pc_video = getattr(args, 'pc_video', False)
    with tempfile.TemporaryDirectory(prefix='handy-avd-') as tmp, ExitStack() as stack:
        root = Path(tmp)
        switching = getattr(args, "switch_purpose", False)
        echo = getattr(args, "echo_clicks", False)
        if echo and (args.scene not in ('coding','static','scroll') or switching or args.view_only or args.ms < 10000):
            raise ValueError('Echo needs a desktop controller and at least 10 s of coding, static or scroll.')
        if switching and (args.view_only or args.ms < 8000):
            raise ValueError('Purpose switching requires at least 8 s and a control grant.')
        key, cert = identity()
        folder = root/'credentials'
        folder.mkdir()
        encoding = serialization.Encoding
        (folder/'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (folder/'key.pem').write_bytes(key.private_bytes(encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                        serialization.NoEncryption()))
        options = dict(hostTestPublic=base64.b64encode(cert.public_bytes(encoding.DER)).decode('ascii'))
        if pc_video:
            if int(lab.execute('shell','getprop','ro.build.version.sdk')) < 29:
                raise ValueError('PC video ALPN requires Android 10 (API 29) or later.')
            options.update(pcVideo='true')
            if args.scene == 'video-full' and not args.pc_legacy:
                options.update(measurePcCallbacks='true')
            if args.scene == 'mac-patch':
                options.update(macPatch='readback' if args.reject_mac_base else
                               'recovery' if args.reject_first_h1 else 'video')
        if getattr(args,"immersive",False):
            if args.view_only or switching:
                raise ValueError("The viewer already uses full screen. Do not combine immersive and role testing.")
            options.update(immersive="true")
        if getattr(args, "software_bitmap", False):
            options.update(softwareBitmap="true")
        if getattr(args, "whole_bitmap", False):
            if options.get("softwareBitmap") or getattr(args, "compare_editor", False):
                raise ValueError("Use only one presentation comparison at a time.")
            options.update(wholeBitmap="true")
        compare = getattr(args, "compare_editor", False)
        if compare:
            if (args.scene != "static" or not args.view_only or args.pc or args.mode != 0
                    or not args.fixed_pointer or args.ms < 6000 or options.get("softwareBitmap")):
                raise ValueError("Compare a fixed, static, native mobile viewer for at least 6 seconds.")
            options.update(compareEditor="true")
        windowed = args.scene in ('window-on-editor', 'window-fallback')
        if windowed:
            if args.ms < 23000 or args.pc or switching:
                raise ValueError('Window composition needs a mobile desktop and 23 s or more.')
            editor = Workload(Settings(), 'static').base
            options.update(windowSha=editor_reference(editor))
            if args.scene == 'window-fallback':
                options.update(fallbackSha=editor_reference(editor, width=832))
        exact = getattr(args, 'verify_editor', False)
        full_editor = pc_video and args.scene in ('static','scroll-to-static','video-to-static')
        if exact:
            if pc_video:
                if (not full_editor and args.scene != 'video-to-code') or args.ms < (6000 if args.scene=='static' else 18000):
                    raise ValueError('Use a static PC editor (6 s) or a motion-to-editor trial (18 s).')
                if full_editor:
                    options.update(fullEditor='true')
            elif args.scene != 'video-to-code' or args.mode != 0 or args.ms < 25000 or args.pc or switching:
                raise ValueError('Use the native Android video-to-code scene, at least 25 s, without switching.')
            options.update(editorSha=final_editor_reference(full=full_editor))
        rtt = getattr(args, "rtt_ms", 0)
        capacity = getattr(args, "down_kbps", 0)
        link = SyntheticLink(rtt, capacity) if rtt or capacity or pc_video else None
        avatar_fps = getattr(args, "avatar_fps", 12)
        fixed_pointer = getattr(args, "fixed_pointer", False)
        source_fps = getattr(args, "source_fps", 30)
        if source_fps not in (30, 60) or avatar_fps > source_fps:
            raise ValueError('Choose a valid source clock and avatar cadence.')
        prepared = getattr(args,"prepared_motion",False)
        if prepared and (args.scene not in ("video-full","video-window") or not fixed_pointer or switching or echo):
            raise ValueError("Use one fixed-pointer video with no role switches or click injection.")
        params = dict(source_fps=source_fps, avatar_fps=avatar_fps, prepared_motion=prepared,
                      fixed_pointer=fixed_pointer, echo=echo)
        if pc_video:
            host = pc_host(root, args, link, stack, **params)
        else:
            host = Loopback(root, args.scene, link, **params)
            if args.pc:
                host.fixture_alpn = pc_pairing.PC_SPLIT_ALPN
        try:
            if args.pc:
                public = lab.instrument('pcIdentity', **options)['testPcPublic']
                if not re.fullmatch(r'[a-f0-9]{64}', public):
                    raise ValueError('Invalid synthetic peer.')
                options.update(testPcPublic=public)
                host.pc_pairs._store({}, public, 'AVD fixture', Access(control=not args.view_only))
            else:
                der = base64.b64decode(lab.instrument('identity')['testPublic'], validate=True)
                client = x509.load_der_x509_certificate(der)
                if not isinstance(client.public_key(), rsa.RSAPublicKey):
                    raise ValueError('Invalid AVD identity.')
                device = dict(name='AVD fixture', enabled=True, cert=client.public_bytes(encoding.PEM).decode('ascii'))
                (root/'paired-state.json').write_text(json.dumps({'root':{'named_devices':[device]}}), encoding='utf8')
            host.start()
            if host.host != '127.0.0.1' or host.port <= 0:
                raise RuntimeError('Loopback unavailable.')
            lab.execute('reverse','--no-rebind',OFFICE,'tcp:'+str(host.port))
            try:
                info = lab.instrument('media', mode=args.mode, readonly=str(args.view_only).lower(),
                                      switching=str(switching).lower(), echo=str(echo).lower(),
                                      windowMs=args.ms, rate=args.rate, **options)
            finally:
                lab.execute('reverse','--remove',OFFICE)
        finally:
            try:
                host.stop()
            finally:
                if 'testPcPublic' in options:
                    if lab.instrument('pcForget', testPcPublic=options['testPcPublic']).get('removed') != 'true':
                        raise RuntimeError('Synthetic PC identity removal was not confirmed.')
    if not host.packets or info.get('shown') != 'true' or info.get('endedEarly') != 'false':
        summary = {name: info.get(name) for name in ('shown','endedEarly','side','v4','firstMs')}
        if echo:
            summary.update(draws=len(info.get('echoUs','').split(',')) if info.get('echoUs') else 0,
                           buttons=sum(e.get('type') == 'button' for e in host.keys.events))
        raise RuntimeError('No continuous presentation. '+repr(summary)+' '+repr(host.events[:8]))
    if windowed and (info.get('windowVisible') != 'true' or info.get('matchedPixels') != str(1920*(1080-68-64))):
        raise RuntimeError('No proof of local video and exact recovery.')
    if args.scene == 'window-fallback':
        if (host.commands['video_error'] != 1 or info.get('fallbackIssued') != 'true'
                or host.versions['V2'] < 3 or host.versions['V1'] > 2 or info.get('enabled') != 'false'):
            raise RuntimeError('Missing repeated local JPEG fallback: '+repr(host.versions))
        if any(kind=='H' for _, kind, *_ in host.packets):
            raise RuntimeError('AVC after synthetic failure')
    elif windowed and (host.versions['V2'] < 1 or host.versions['H3']+host.versions['H4'] < 3):
        raise RuntimeError('Incomplete regional codec transition: '+repr(host.versions))
    if compare:
        checked = {k: int(info[k]) for k in ('comparedPixels','differentPixels','maxChannelError','edgePixels','edgeDifferent','edgeMax')}
        if (checked['comparedPixels'] < 100000 or checked['edgePixels'] < 1000 or
                checked['differentPixels'] or checked['maxChannelError'] or checked['edgeMax']):
            raise RuntimeError('Tiled and whole-image rendering disagree: '+repr(checked))
    if exact and info.get('matchedPixels') != str(1920*(1080 if full_editor else 1080-68-64)):
        raise RuntimeError('No confirmation of an exact editor bitmap.')
    if 'testPublic' in info or 'testPcPublic' in info:
        raise RuntimeError('Wrong fixture response.')
    draw_times = None
    if echo:
        draw_times = verify_echo(info, host.keys.events)
    elif args.view_only:
        if host.keys.events or info.get('side') != 'false':
            raise RuntimeError('Unexpected input on a view-only stream.')
    elif switching and info.get('side') == 'true':
        verify_switches(info, host.modes, host.keys.events)
    elif (info.get('side') != 'true' or not host.keys.events
          or any(e.get('text') != 'Handy 端侧合成校验' for e in host.keys.events)):
        raise RuntimeError('Synthetic input missing or out of scope.')
    receipts = [(t-host.first, seq, delay, n) for t,seq,delay,n in host.feedback]
    sections = sections_for(args.scene)
    if pc_video and host.stop_motion is not None and host.stop_motion.is_set():
        sections = ((0,'video-full'), (host.stopped_at,'static'))
    steady = []
    for i,(t,name) in enumerate(sections):
        begin = t+(2 if t==0 else 1)
        last = min(args.ms//1000, sections[i+1][0] if i+1<len(sections) else args.ms//1000)
        if last > begin:
            stats = dict(scene=name, **interval(host.packets,receipts,begin,last))
            if link:
                stats.update(tls_down_kB_s=link.down.kb_per_second(host.first+begin,host.first+last),
                             tls_up_kB_s=link.up.kb_per_second(host.first+begin,host.first+last))
            steady.append(stats)
    times = [int(item) for item in re.findall(r'([0-9]+) ms',info.get('meter',''))]
    return dict(scene=args.scene, rate=args.rate, mode=args.mode, pc=args.pc, view=args.view_only,
                pc_delivery=pc_report(host, info, args) if pc_video else None,
                source_fps=source_fps, avatar_fps=avatar_fps, fixed_pointer=fixed_pointer, prepared_motion=prepared, click_to_draw=draw_times,
                bitmap_draws_s=round(int(info.get('bitmapDraws',0))/(args.ms/1000-2),2),
                instrument=info, events=host.events[:16], counts=host.commands, versions=host.versions, seconds=args.ms/1000,
                rtt_ms=rtt, down_kbps=capacity, tls_down_bytes=link.down.total if link else None,
                tls_up_bytes=link.up.total if link else None,
                packets=host.packets, ack=receipts, steady=steady, video_caps=host.caps, modes=host.modes,
                media_bytes=sum(x[2] for x in host.packets),
                ping_p50_ms=quantile(times,.5), ping_p95_ms=quantile(times,.95))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--server-port',type=int,required=True)
    parser.add_argument('--scene',choices=(*SCENES,'mixed','video-to-code','window-on-editor','window-fallback',
                                           'scroll-to-static','video-to-static','mac-patch'), default='mixed')
    parser.add_argument('--whole-bitmap', action='store_true', help='use the GPU without the tile cache')
    parser.add_argument('--compare-editor', action='store_true',
                        help='check both GPU bitmap paths inside a static synthetic viewer')
    parser.add_argument('--source-fps', type=int, choices=(30,60), default=30)
    parser.add_argument('--immersive', action='store_true',help='press the desktop full-screen button once')
    parser.add_argument('--software-bitmap', action='store_true',
                        help='force compatible software bitmap composition inside this synthetic fixture only')
    parser.add_argument('--prepared-motion', action='store_true',
                        help='isolation only, cycle 16 precomputed video frames with --fixed-pointer')
    parser.add_argument('--avatar-fps',type=int, choices=range(1,61), default=12, metavar='1..60')
    parser.add_argument('--verify-editor',action='store_true',help='verify all unchanging rows of the final editor in Android')
    parser.add_argument('--fixed-pointer',action='store_true',help='hide and park the cursor to exclude cursor-only updates')
    parser.add_argument('--echo-clicks', action='store_true', help='measure synthetic button enqueue to Android draw')
    parser.add_argument('--pc',action='store_true',help='dedicated Ed25519 PC identity on the legacy office path')
    parser.add_argument('--pc-video',action='store_true',help='PC adaptive-v4 auto with dictionary ALPN (implies --pc)')
    parser.add_argument('--pc-legacy',action='store_true',help='offer only plain PC v4 to the auto client')
    parser.add_argument('--reject-first-h1',action='store_true',help='deliver one incompatible SPS, then require independent V1/F1 recovery')
    parser.add_argument('--reject-mac-base',action='store_true',help='lose the displayed base at the first Mac patch after two H1 ACKs')
    parser.add_argument('--mac-cursor',action='store_true',help='insert a cursor-only F1 in the synthetic Mac replay')
    parser.add_argument('--view-only',action='store_true')
    parser.add_argument('--switch-purpose',action='store_true',help='exercise pause, releases and resume with a mock driver')
    parser.add_argument('--mode',type=int,choices=range(5),default=0)
    parser.add_argument('--rate',type=int,choices=(256,512,1024,2048,4096),default=4096)
    parser.add_argument('--ms',type=int,default=55600)
    parser.add_argument('--rtt-ms', type=int, default=0, help='additional symmetric RTT in ms (0–1500)')
    parser.add_argument('--down-kbps', type=int, default=0, help='simulated shared downlink, 0 disables shaping')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    try:
        validate_pc_options(args)
    except ValueError as error:
        parser.error(str(error))
    if args.avatar_fps > args.source_fps:
        parser.error('Avatar cadence must not exceed source fps.')
    if args.output.exists() or not 4000 <= args.ms <= 120000 or (args.pc and args.mode != 0):
        parser.error('Use a new output path, 4–120 s per trial and mode 0 for the PC path.')
    if not 0 <= args.rtt_ms <= 1500 or (args.down_kbps and not 128 <= args.down_kbps <= 50000):
        parser.error('Use 0–1500 ms RTT and 128–50000 kbps, or 0 for unlimited.')
    lab = Lab(args.serial, args.server_port)
    result = run(lab, args)
    with args.output.open('x', encoding='utf8') as dest:
        json.dump(result,dest,ensure_ascii=False)
    print(json.dumps(result['steady'], ensure_ascii=False, indent=2))
    print("Screen Hz / high refresh negotiated / bitmap draws/s (video excluded):",
          result['instrument'].get('screenHz'), result['instrument'].get('highRefresh'), result['bitmap_draws_s'])
    print("Direct / tiled composition:",result['instrument'].get('directBitmap'),
          result['instrument'].get('tiledBitmap','false'))
    if args.compare_editor:
        print("Hardware comparison:",{k:result['instrument'][k] for k in ('comparedPixels','differentPixels','maxChannelError','edgePixels','edgeDifferent','edgeMax')})
    if args.verify_editor:
        print('Verified static 1080p editor pixels:',result['instrument']['matchedPixels'])
    if result['click_to_draw']:
        print(json.dumps(result['click_to_draw']))
    if args.pc_video:
        print(json.dumps(result['pc_delivery'], ensure_ascii=False, indent=2))
    if args.scene != 'mac-patch':
        verify_delivery(result, switching=args.switch_purpose)
    if args.scene == 'window-fallback':
        print('Verified one injected decoder failure and local JPEG recovery:', result['versions'])
    elif args.reject_mac_base:
        print('Verified missing Mac video base and independent recovery:', result['pc_delivery']['recovery'])
    elif args.reject_first_h1:  # pc_report already checked both the rejection and the recovery ACK.
        print('Verified one incompatible H1 and independent recovery:', result['pc_delivery']['recovery'])
    elif result['counts'].get('video_error'):
        raise SystemExit('Video fallback detected. See fixture results.')


if __name__ == '__main__':
    main()
