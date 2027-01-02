"""Bounded asyncio TLS office transport. No capture occurs before signed auth."""
import asyncio
import base64
from collections import Counter, deque
import concurrent.futures
from contextvars import ContextVar
from functools import partial
import json
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import struct
import threading
import time
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from windows import (desktop_release, device_names, device_profiles, diagnostics, file_grants, file_transfer, mobile_clipboard,
                     mobile_paste, mobile_sync, pc_pairing)
from windows import unattended
from windows.office_delta import HEADER as TILE_HEADER, TileEncoder
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.office_collaboration import SharedInputArbiter, validate_collaboration_input
from windows.office_input import key_identity
from windows.office_input_queue import LatestInputQueue
from windows.pc_input_status import DesktopInputStatus

MOBILE_EDIT_ALPN = 'handy-mobile-edit-v1'
MOBILE_REGIONS_ALPN = 'handy-mobile-regions-v1'
MOBILE_60_ALPN = 'handy-mobile-60-v1'
SPATIAL_ALPN = 'handy-spatial-v1'
DISPLAY_PAUSE = 'display-pause-v1'
DESKTOP_END = 'desktop-end-v1'
# Legacy mobile ready objects have an exact schema. Only these explicit
# offers extend the corresponding device-hint route with a capability list.
_MOBILE_PAUSE_PROTOCOLS = {
    'handy-mobile-60-pause-v1': MOBILE_60_ALPN,
    'handy-mobile-regions-pause-v1': MOBILE_REGIONS_ALPN,
    'handy-mobile-edit-pause-v1': MOBILE_EDIT_ALPN,
    'handy-spatial-pause-v1': SPATIAL_ALPN,
}
_HINT_PROTOCOLS = {
    **_MOBILE_PAUSE_PROTOCOLS,
    device_profiles.PC_TILES: pc_pairing.PC_TILES_ALPN,
    device_profiles.PC_SPLIT: pc_pairing.PC_SPLIT_ALPN,
    device_profiles.MOBILE_60: MOBILE_60_ALPN,
    device_profiles.MOBILE_REGIONS: MOBILE_REGIONS_ALPN,
    device_profiles.MOBILE_EDIT: MOBILE_EDIT_ALPN,
    device_profiles.SPATIAL: SPATIAL_ALPN,
    device_profiles.V3: None,
}
MAX_JSON = 32768
MAX_LOG = 262144
IO_TIMEOUT = 5
LISTENER_START_TIMEOUT = 2.0
LISTENER_JOIN_TIMEOUT = 1.5
SPLIT_JOIN_TIMEOUT = 30
RESIZE_CONFIRM_TIMEOUT = 15
TLS_HANDSHAKE_TIMEOUT = 10
_CLIENT_HELLO = ContextVar('handy_client_hello', default=None)
FRAME_WRITE_TIMEOUT = 120.0
MEDIA_STALL_TIMEOUT = 20.0
MEDIA_POLL_INTERVAL = .25
SLOW_WRITE_LOG_INTERVAL = 10.0
WRITE_CHUNK = 16384
HEARTBEAT_INTERVAL = 1.0
PEER_TIMEOUT = 10.0
PAUSED_HEARTBEAT_INTERVAL = 3.0
PAUSED_PEER_TIMEOUT = 15.0
DISPLAY_REASONS = {'adapted','unchanged','disabled','no_matching_mode','display_unavailable',
                   'display_failed','user_changed','closed','exact_mode','nearest_mode','exact_rejected'}
STATUS_REASONS = {'office','first_frame','motion_cost','sparse_motion','video_encode_failed',
                  'video_decode_failed','pointer_busy','video','static','control','auto',
                  'video_disabled','video_unavailable','video_priority','configured','reset',
                  'waiting','budget_limited'}


class ProtocolError(ValueError):
    pass


def _note_client_hello(_ssl_object, _server_name, _context):
    # OpenSSL calls this while processing ClientHello, including numeric
    # targets without a name. Never store names, change certificates or
    # treat progress as proof of identity.
    notify = _CLIENT_HELLO.get()
    if notify is not None:
        notify()


async def _timed(awaitable, timeout):
    """Absolute deadline without Python 3.10 wait_for's cancellation race."""
    task = asyncio.ensure_future(awaitable)
    try:
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if not done:
            raise asyncio.TimeoutError()
        return task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class _SessionError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


class _StageFailure(Exception):
    def __init__(self, stage, error):
        self.stage, self.error = stage, error
        self.phase = None


async def _at(stage, operation):
    try:
        return await operation
    except _StageFailure as exc:
        if exc.phase is None and stage in {'first_frame', 'streaming'}:
            exc.phase = stage
        raise
    except Exception as exc:
        raise _StageFailure(stage, exc) from None


def _error_class(error):
    # The selected class label is useful without exposing exception messages or
    # arbitrary names supplied by external capture/input implementations.
    name = type(error).__name__
    return name if name in {'TimeoutError', 'ProtocolError', 'RuntimeError', 'ValueError',
        'TypeError', 'OSError', 'PermissionError', 'SSLError', 'ConnectionError',
        'ConnectionResetError', 'ConnectionAbortedError', 'BrokenPipeError',
        'IncompleteReadError', 'InvalidSignature', '_SessionError'} else 'Exception'


def _json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ProtocolError('Duplicate field')
        value[key] = item
    return value


def _decode64(value, maximum):
    if not isinstance(value, str) or len(value) > maximum * 2 or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ProtocolError('Invalid encoding')
    raw = base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
    if not raw or len(raw) > maximum or base64.urlsafe_b64encode(raw).decode().rstrip('=') != value:
        raise ProtocolError('Invalid encoding')
    return raw


def _default_capture(log):
    from windows.office_capture import OfficeCapture
    return OfficeCapture(log)


def _default_input():
    from windows.office_input import OfficeInput
    return OfficeInput()


def _default_display(data):
    from windows.office_display import OfficeDisplayLease
    return OfficeDisplayLease(data)


class _ReadOnlyDisplay:
    async def configure(self, width, height, enabled=False):
        if enabled:
            raise ValueError('Controller cannot adapt display')
        def read():
            from windows.office_display import NativeDisplay
            backend = NativeDisplay()
            mode = backend.current(backend.primary())
            return dict(width=mode['width'],height=mode['height'],adapted=False,reason='disabled')
        return await asyncio.to_thread(read)

    async def close(self):
        pass


def _view_config(value, version3=False, role=None, spatial=False):
    fields = {'type','width','height','display','adapt','video'}
    if version3:
        fields |= {'strategy','rate_kbps','role'}
        if type(value) is dict and 'display_target' in value:
            fields.add('display_target')
        if spatial and type(value) is dict and 'video_scale' in value:
            fields.add('video_scale')
    if (type(value) is not dict or set(value) != fields
            or value['type'] != 'config'
            or any(type(value[k]) is not int or not 1 <= value[k] <= 4096 for k in ('width','height'))
            or any(type(value[k]) is not bool for k in ('display','adapt','video'))):
        raise ProtocolError('Invalid view configuration')
    if version3 and (value['strategy'] not in ('office','auto','video')
            or type(value['rate_kbps']) is not int or value['rate_kbps'] not in (256,512,1024,2048,4096)
            or value['role'] not in ('display','controller')
            or (role is not None and value['role'] != role)
            or (value['role'] == 'controller' and (value['display'] or value['adapt']))):
        raise ProtocolError('Invalid collaboration configuration')
    if 'video_scale' in value and (value['video_scale'] != 'compact' or value['role'] != 'display'
            or not value['display'] or not value['video'] or value['strategy'] == 'office'):
        raise ProtocolError('Invalid video scale')
    if 'display_target' in value and (
            value['display_target'] != 'viewport' or value['role'] != 'display'
            or not value['display'] or not value['adapt']
            or min(value['width'],value['height']) < 600
            or value['width']*value['height'] > 8847360):
        raise ProtocolError('Invalid display target')
    return dict(value)


class _RoundTrip:
    """Application heartbeat latency for one explicitly negotiated TLS stream."""
    def __init__(self, tls_elapsed=0, proof_elapsed=0):
        # The side connection is created after the first picture. On a long
        # path its first two pongs can arrive several seconds later. Use two
        # independent setup intervals only to *pace* that initial flight.
        # None of the provisional numbers is shown as a measured heartbeat.
        self._startup = None
        if .4 <= proof_elapsed <= 3.5 and .80 * proof_elapsed <= tls_elapsed <= 2.25 * proof_elapsed:
            estimate = round(1000 * min(tls_elapsed, proof_elapsed)) - 18
            self._startup = time.perf_counter() + min(9., 2 + 4 * proof_elapsed), estimate
        self.probe = 0
        self.pending = {}
        self.last = None
        self.last_probe = None
        self.recent = deque(maxlen=5)

    def route_ms(self):
        """Independent estimate for bounding the video window, never expanding it."""
        now = time.perf_counter()
        measured = [ms for stamp, ms in self.recent if now-stamp <= 5]
        return min(measured) if len(measured) >= 2 else None

    def pacing_ms(self):
        measured = self.route_ms()
        if measured is not None or self._startup is None:
            return measured
        now = time.perf_counter()
        until, estimate = self._startup
        if now < until:
            if self.last is None:
                return estimate
            # Keep a consistent first pong until the second independent
            # sample arrives. Never bridge a different route or a stale pong.
            stamp, elapsed = self.last
            if (len(self.recent) == 1 and now - stamp <= 5
                    and abs(elapsed - estimate) <= estimate * .30):
                return min(elapsed, estimate)
        return None

    def next(self):
        self.probe = self.probe % 0x7fffffff + 1
        number = self.probe
        recent = self.last and time.perf_counter() - self.last[0] <= 5

        def sent():
            if len(self.pending) >= 16:
                self.pending.pop(next(iter(self.pending)))
            self.pending[number] = time.perf_counter()

        return {'type':'ping','probe':number,'rtt_ms':self.last[1] if recent else -1}, sent

    def received(self, number):
        if type(number) is not int or not 0 < number <= 0x7fffffff:
            raise ProtocolError('Invalid timing probe')
        then = self.pending.pop(number,None)
        now = time.perf_counter()
        if then is not None and (self.last_probe is None or then > self.last_probe):
            self.last_probe = then
            self.last = (now, min(120000, max(0, round(1000*(now-then)))))
            self.recent.append(self.last)


class _SplitSession:
    """One authenticated display and one input TLS stream. Owned by the event loop."""
    def __init__(self, cert, view, ready, worker):
        self.cert, self.view, self.ready, self.worker = cert, view, ready, worker
        self.input_clipboard = self.clipboard_sync = None
        self.microphone = None
        self.announced, self.bound, self.finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.blocked = False
        self.replacement = self.fence = None
        self.fence_due = asyncio.Event()

    def retire_geometry(self, displaying=True):
        # Control packets may still be in flight on the previous coordinate
        # system. Discard the pending UI queue, then release this owner's
        # held keys and pointer before accepting anything for the new mode.
        self.blocked = True
        released = self.worker.invalidate_input()
        self.replacement = self.fence = None
        self.fence_due.clear()
        if not displaying:
            self.request_paused_confirmation()
        return released

    def request_paused_confirmation(self):
        # A controller-only interval has no replacement image to acknowledge.
        if self.blocked and self.replacement is None and self.fence is None:
            self._request_fence()

    def picture(self, sequence):
        if self.blocked and self.fence is None and self.replacement is None:
            self.replacement = sequence

    def presented(self, sequence):
        # Acknowledgments are cumulative, with uint32 sequence wrap.
        if self.replacement is not None and (sequence - self.replacement) % 2**32 < 2**31:
            self.replacement = None
            self._request_fence()

    def _request_fence(self):
        self.fence = str(uuid.uuid4())
        self.fence_due.set()

    async def resize_confirmations(self, send):
        while True:
            await self.fence_due.wait()
            self.fence_due.clear()
            stamp = self.fence
            if stamp is not None:
                await send({'type':'ping','fence':stamp})
                try:
                    # A final pong can arrive in the same turn as shutdown.
                    # Never consume cancellation and re-enter the unbounded wait.
                    await _timed(self.fence_due.wait(), RESIZE_CONFIRM_TIMEOUT)
                except asyncio.TimeoutError:
                    if self.fence == stamp:
                        raise _SessionError(-7, 'Input geometry confirmation timed out') from None

    def confirm(self, stamp):
        if stamp is not None and stamp == self.fence:
            self.fence = None
            self.blocked = False
            self.fence_due.set()

    def end(self):
        if not self.finished.is_set():
            self.finished.set()
            if not self.worker.closed.is_set():
                self.worker.close()

    async def lifecycle(self):
        await self.announced.wait()
        await _timed(self.bound.wait(), SPLIT_JOIN_TIMEOUT)
        await self.finished.wait()


def _split_config(value, permitted=None):
    """Remove the immutable input grant before applying the v3 display schema."""
    value = dict(value)
    control = value.pop('input', permitted)
    if (type(control) is not bool or (permitted is not None and control != permitted)
            or value.get('role') != 'display' or (permitted is None and value.get('display') is not True)):
        raise ProtocolError('Invalid split display configuration')
    if not control and (value.get('adapt') is not False or 'display_target' in value):
        raise _SessionError(-2, 'Display changes not granted')
    return value, control


class _ClipboardScope:
    """Check the same desktop and input generation for every native clipboard operation."""
    def __init__(self, receiver, split, reader, writer, lock):
        self.host, self.split, self.reader = receiver, split, reader
        self.writer, self.lock = writer, lock
        self.closed = threading.Event()

    def release(self):
        if self.host._pc_clipboard_owner is self:
            self.host._pc_clipboard_owner = None

    def close(self):
        self.closed.set()
        self.release()

    def check_session(self, retired, until, *, exclusive, refresh):
        host, side = self.host, self.split
        view, worker = side.view, side.worker
        viewer, lease, active = host.pc_viewer, view.pc_lease, host._release_desktop
        if (self.closed.is_set() or retired.is_set() or time.monotonic() >= until
                or (exclusive and host._pc_clipboard_owner is not self) or host._pc_clipboard_view is not view
                or viewer is None or viewer[0] != side.cert or viewer[1] is not view.claim or not viewer[3]
                or lease is None or lease.public != side.cert or not lease.access.clipboard
                or view.split is not side or not side.bound.is_set() or side.finished.is_set() or side.blocked
                or view.worker is not worker or not worker.ready.is_set() or not side.ready.is_set()
                or worker.closed.is_set() or worker.failed.is_set() or not view.first_packet
                or not view.config['display'] or (view.pause is not None and view.pause.blocked)
                or (active is not None and active.requested.is_set())
                or self.reader.at_eof() or self.reader.exception() is not None or self.writer.is_closing()
                or host.reviewing_files() or host.pc_pairs.reviews() or not host._desktop_available()):
            raise PermissionError('Inactive clipboard input')
        lease.check(refresh=refresh)


class _InputClipboard(_ClipboardScope):
    """One pending write on the authorized input stream. Never inject a key here."""
    def __init__(self, *args):
        super().__init__(*args)
        self.inbox = asyncio.Queue(maxsize=1)

    def authorize(self, retired, until):
        self.check_session(retired, until, exclusive=True, refresh=True)

    async def reply(self, token, result):
        await self.host._write(self.writer, self.lock, b'J',
                               dict(type='clipboard_result', id=token, result=result))

    async def submit(self, request):
        # Reserve on the receiver loop, before waiting for I/O. Never queue
        # behind another clipboard operation, including a legacy text or file read.
        host = self.host
        if host._pc_clipboard_owner is not None:
            await self.reply(request['id'], 'denied')
            return
        host._pc_clipboard_owner = self
        if host._release_desktop is not None:
            host._release_desktop.clear()
        self.inbox.put_nowait((request, self.split.worker.retired, time.monotonic() + 4))

    async def run(self):
        from windows import pc_clipboard
        while True:
            request, retired, until = await self.inbox.get()
            try:
                token = request['id']
                result = await pc_clipboard.input_write(request['text'], partial(self.authorize, retired, until))
            finally:
                # The next request can arrive before drain() returns from sending
                # the receipt. Reserve only through the native write and its checks.
                del request
                self.release()
            await self.reply(token, result)


class _ClipboardSync(_ClipboardScope):
    """One optional TLS side channel. It cannot stop or replace the input owner."""
    def __init__(self, receiver, split, reader, writer, lock, lease):
        super().__init__(receiver, split, reader, writer, lock)
        self.lease = lease
        self.retired = split.worker.retired
        self.board = receiver._sync_board
        self.exclusive = False

    def check(self, *, refresh=True):
        if (self.split.clipboard_sync is not self or self.board is not self.host._sync_board
                or not self.split.view.first_ack or not self.host.allow_input_clipboard
                or not self.host._input_clipboard_enabled or self.host.pc_pairs.temporary_guest):
            raise PermissionError()
        self.lease.check()
        self.check_session(self.retired, float('inf'), exclusive=self.exclusive, refresh=refresh)

    async def step(self, model, packet):
        # A notification never blocks a deliberate clipboard command while idle.
        # Serialize only a real change or put. Never queue a write behind a transfer.
        host = self.host
        if host._pc_clipboard_owner is not None:
            return [] if packet is None else await asyncio.to_thread(model.put, packet, writable=False)
        if packet is None and self.board.sequence() == model.number:
            return []
        host._pc_clipboard_owner = self
        self.exclusive = True
        try:
            if host._release_desktop is not None:
                host._release_desktop.clear()
            work = model.poll if packet is None else partial(model.put, packet)
            return await asyncio.wait_for(asyncio.to_thread(work), 4)
        except BaseException:
            # A blocked native worker may outlive the asyncio timeout.
            self.closed.set()
            raise
        finally:
            self.release()
            self.exclusive = False

    async def send(self, messages):
        for message in messages:
            await asyncio.to_thread(self.check, refresh='text' in message)
            await self.host._write(self.writer, self.lock, b'J', message)

    async def run(self):
        from windows import pc_sync
        # A first paint ACK travels on a different TLS socket. Do not touch
        # the clipboard until the primary reader has actually processed it.
        deadline = time.monotonic() + 1
        while not self.split.view.first_ack and not self.split.finished.is_set():
            if time.monotonic() >= deadline or self.reader.at_eof():
                raise PermissionError()
            await asyncio.sleep(.01)
        model = await asyncio.to_thread(pc_sync.Host, self.board, self.check)
        await self.send([model.ready()])
        pending = asyncio.create_task(self.host._read(self.reader))
        try:
            while True:
                await asyncio.wait((pending,), timeout=.05)
                # WTS and input desktop checks can block. Never run them on
                # the media/input loop, even when a manual transfer owns it.
                await asyncio.to_thread(self.check, refresh=False)
                if pending.done():
                    packet = pending.result()
                    pending = asyncio.create_task(self.host._read(self.reader))
                    try:
                        await self.send(await self.step(model, packet))
                    finally:
                        del packet
                else:
                    await self.send(await self.step(model, None))
        finally:
            self.close()
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


class _DisplayPause:
    """The reader blocks input immediately. The media writer confirms each change.

    paused tracks the last reply. blocked lasts through presentation of the
    resumed baseline, followed on split sessions by the existing input fence.
    """
    def __init__(self, authorize):
        self.authorize = authorize
        self.displaying = self.paused = self.blocked = False
        self.pending = self.released = self.replacement = None
        self.last_sequence = 0

    def request(self, view, paused):
        if not self.displaying or not view.config['display'] or self.pending is not None:
            raise ProtocolError('Unexpected display pause')
        self.pending = paused
        if paused and not self.paused:
            # Block both lanes synchronously, before the media task can yield.
            self.blocked = True
            self.replacement = None
            if view.split is not None:
                self.released = view.split.retire_geometry()
            elif view.worker is not None:
                self.released = view.worker.invalidate_input()
        view.delivery_changed.set()

    def picture(self, sequence):
        if self.blocked and self.pending is not True and not self.paused and self.replacement is None:
            self.replacement = sequence

    def presented(self, sequence):
        if self.blocked:
            if sequence != self.replacement:
                return False
            self.replacement = None
            self.blocked = False
        return True


class _ViewSession:
    def __init__(self, config, display):
        self.config, self.display = config, display
        self.generation, self.applied = 0, -1
        self.last_stream_change = 0
        self.capture = None
        self.version3 = 'role' in config
        self.pc_ready = {}
        self.restart_request = None
        self.restart_on_ack = None
        self.desktop_end_confirmed = None  # False once offered on the primary ready.
        self.pause = None
        self.split_control = self.split = self.round_trip = None
        self.pc_lease = None
        self.selected_visit_name = None
        self.pc_input_status = None
        self.interaction = None
        self.spatial = False
        self.mobile_60 = False
        self.claim = None
        self.worker = None
        self.mode = None
        self.budget = None
        self.media_bytes = self.encode_ms = self.send_ms = 0
        self.capture_ms = self.drain_ms = self.budget_wait_ms = 0
        self.feedback = None
        self.frames = 0
        self.frame_times = deque()
        self.started = time.monotonic()
        self.status_at = 0
        self.status_signature = None
        self.status_dirty = True
        self.video_error = False
        self.codec, self.reason = 'control', 'office'
        self.first_packet = self.first_frame_logged = self.first_ack = False
        self.mic_endpoint = None
        self.sampling_fps=0
        self.delivery_changed = asyncio.Event()

    def announced(self):
        if self.split is not None:
            self.split.announced.set()
        if DESKTOP_END in self.pc_ready.get('capabilities', ()):
            self.desktop_end_confirmed = False

    def update(self, config):
        if config != self.config:
            self.generation += 1
            # A -> paused -> A can arrive during one slow send. The client
            # still needs a final state and a complete replacement frame.
            if any(config.get(key) != self.config.get(key)
                   for key in (config.keys() | self.config.keys()) - {'strategy', 'rate_kbps'}):
                self.retire_canvas()
            self.config = config
            self.status_dirty = True
            self.delivery_changed.set()

    def retire_canvas(self):
        self.last_stream_change = self.generation
        if self.pause is not None:
            # A resize or decoder fallback may replace the freshly resumed
            # canvas before its ACK. Only the new baseline can open input.
            self.pause.replacement = None

    async def close(self):
        if self.capture is not None:
            self.capture.close()
            self.capture = None
        if self.display is not None:
            await self.display.close()


class _EncoderWorker:
    """Single-owner encoder and one pending request; never uses the TLS thread."""
    def __init__(self, adaptive=False, max_fps=60, *, pc_tiles=False, mobile_tiles=False, dict_tiles=False,
                 regions=False, mobile_60=False):
        self.adaptive = adaptive
        self.interaction = None
        self.budget = None
        self.pc_tiles = pc_tiles
        self.mobile_tiles = mobile_tiles
        self.dict_tiles = dict_tiles
        self.regions = mobile_tiles and regions
        self.mobile_60 = mobile_tiles and mobile_60
        # pc_tiles alone also covers old v3. dict_tiles here requires a
        # verified v4 split display with negotiated dict-v1 on the PC route.
        self.pc_cadence = adaptive and pc_tiles and dict_tiles and not mobile_tiles
        self._precise_wait = (self.mobile_60 or self.pc_cadence) and os.name == 'nt'
        self.policy = AdaptivePolicy(max_fps, pc_cadence=self.pc_cadence) if adaptive else None
        self.queue = queue.Queue(maxsize=1)
        self._serial = asyncio.Lock()
        self.closed = threading.Event()
        self.last_snapshot = {'codec':'control','reason':'office'}
        self.thread = threading.Thread(target=self._run, name='office-encoder', daemon=True)
        self.thread.start()

    @staticmethod
    def _deliver(future, result, error):
        if not future.done():
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(result)

    @staticmethod
    def _warm_video():
        # Only load the optional library here. The first real motion sample
        # still owns codec creation, error handling and the H1 reset.
        try:
            from windows import office_video  # noqa: F401
        except Exception:
            pass

    def _run(self):
        encoder = AdaptiveEncoder(policy=self.policy) if self.adaptive else TileEncoder()
        if self.adaptive:
            encoder.pc_tiles = self.pc_tiles
            encoder.mobile_tiles = self.mobile_tiles
            encoder.dict_tiles = self.dict_tiles
            encoder.regions = self.regions
            encoder.mobile_60 = self.mobile_60
            encoder.pc_cadence = self.pc_cadence
        warm_video = self.pc_cadence
        timer = None
        try:
            while not self.closed.is_set():
                try:
                    loop, future, operation, argument = self.queue.get(timeout=.1)
                except queue.Empty:
                    continue
                result = error = None
                try:
                    if not self.closed.is_set():
                        if operation == 'video':
                            if hasattr(encoder, 'configure_video'):
                                encoder.configure_video(argument)
                        elif operation == 'video_error':
                            encoder.configure_video(False, decode_failed=True)
                        elif operation == 'strategy':
                            encoder.configure_strategy(*argument)
                        elif operation == 'reset':
                            encoder.request_reset()
                            if argument is not None:
                                # The last encode may not have reached the socket.
                                encoder.sequence = argument
                        elif operation == 'pace':
                            # Borrow the idle encoder worker. Its private one-shot
                            # timer never blocks TLS input or changes system timers.
                            if timer is None:
                                from windows.office_pointer_wait import PointerWait
                                timer = PointerWait()
                            timer.wait(argument)
                        elif operation == 'encode':
                            image, cursor, scroll, motion = argument
                            if motion is not None:
                                result = encoder.encode(image, cursor, last_scroll=scroll, last_motion=motion)
                            elif scroll is None:
                                result = encoder.encode(image, cursor)
                            else:
                                result = encoder.encode(image, cursor, last_scroll=scroll)
                        if operation != 'pace' and hasattr(encoder, 'diagnostics'):
                            self.last_snapshot = dict(encoder.diagnostics())
                except Exception as exc:
                    error = exc
                try:
                    loop.call_soon_threadsafe(self._deliver, future, result, error)
                except RuntimeError:
                    pass
                if (warm_video and operation == 'encode' and result and error is None
                        and not self.closed.is_set() and self.last_snapshot.get('reason') == 'first_frame'
                        and result[-1][0] == b'V' and encoder.enable_video
                        and encoder.strategy in ('auto', 'video') and encoder.limit_kbps == 4096
                        and argument[0].width * argument[0].height <= 1920 * 1080):
                    # The preview has already been handed to TLS. Its delivery
                    # can overlap the first import on this encoder's own thread.
                    warm_video = False
                    self._warm_video()
                # In particular, 'reset' drops the codec's canvas on pause.
                # Do not hold a separate reference to a prior encode request
                # (or its complete reply) on this thread until the next frame.
                image = argument = future = result = error = None
        finally:
            if timer is not None:
                timer.close()
            if hasattr(encoder, 'close'):
                encoder.close()

    async def _submit(self, operation, argument):
        async with self._serial:
            if self.closed.is_set():
                raise RuntimeError('Encoder closed')
            loop = asyncio.get_running_loop()
            future = loop.create_future()
            self.queue.put_nowait((loop,future,operation,argument))
            return await future

    async def encode(self, image, cursor):
        # Snapshot an input timestamp on the loop. No event, callback or
        # worker-owned input object crosses into the encoder thread.
        scroll = self.interaction.recent_scroll() if self.adaptive and self.interaction else None
        motion = self.interaction.recent_motion() if self.pc_cadence and self.interaction else None
        if motion is not None and (self.budget is None or not self.budget.full()):
            motion = None
        return await self._submit('encode',(image,cursor,scroll,motion))

    async def wait_until(self, deadline):
        if self._precise_wait and deadline > time.perf_counter():
            try:
                return await self._submit('pace', deadline)
            except (ImportError, AttributeError, OSError):
                # Older Windows builds can reject high-resolution timers.
                self._precise_wait = False
        await asyncio.sleep(max(0, deadline - time.perf_counter()))

    async def configure_video(self, enabled, decode_failed=False):
        return await self._submit('video_error' if decode_failed else 'video',enabled)

    async def configure_strategy(self, strategy, rate_kbps, compact_video=False):
        return await self._submit('strategy',(strategy,rate_kbps,compact_video))

    async def refresh(self, last_sequence=None):
        return await self._submit('reset', last_sequence)

    def close(self):
        self.closed.set()
        try:
            loop, future, _, _ = self.queue.get_nowait()
            loop.call_soon_threadsafe(future.cancel)
        except (queue.Empty, RuntimeError):
            pass


class _FrameCadence:
    """Track the next sample, never a queue of missed desktop pictures."""
    def __init__(self):
        self.last_active = self.due = None

    def sample(self, started, fps, active):
        if active or self.last_active is None:
            self.last_active = started
        # Still desktops need occasional change detection. Resume normal
        # pacing on the first patch, cursor movement or pending repair.
        if started - self.last_active >= .75:
            return min(fps, 15)
        return fps

    def deadline(self, started, fps):
        # Relative sleeps accumulate worker and OS wake-up latency on every
        # frame. Carry small errors only, never catch up a blocked write.
        if self.due is None or abs(started - self.due) > .004:
            self.due = started
        self.due += 1 / fps
        return self.due


async def _wait_preview_ack(event, policy, started, fps):
    """An empty sample while the PC preview is outstanding has no new pixels.
    Let the first receipt restore normal pacing without waiting out the 15 Hz poll.
    """
    remaining = started + 1 / fps - time.perf_counter()
    if remaining > 0:
        try:
            await _timed(event.wait(), remaining)
        except asyncio.TimeoutError:
            return
        # Re-read the rate. A stale wake, slow route or configured ceiling
        # must not force a capture above the current limit.
        fps = policy.settings()[0]
    await asyncio.sleep(max(0, started + 1 / fps - time.perf_counter()))


class _PcMotion:
    """One input owner. Only an action time is read by the display loop."""
    def __init__(self):
        self.controls = set()
        self.left = False
        self.wheel = self.began = float('-inf')
        self.at = None

    def note(self, event, now):
        kind = event['type']
        if kind == 'stop':
            self.controls.clear()
            self.left = False
            self.wheel = float('-inf')
            self.at = None
            return
        if kind in ('pointer_wheel', 'wheel'):
            if event['vertical'] or event['horizontal']:
                if not 0 <= now - self.wheel < .120:
                    self.began = now
                    self.at = None
                elif now - self.began >= 1/60:
                    self.at = now
                self.wheel = now
            return
        if kind in ('move_abs', 'move'):
            if self.left and (kind == 'move_abs' or event['dx'] or event['dy']):
                self.at = now
            return
        if kind == 'key':
            # Virtual and physical PC Control and horizontal arrow identities.
            # Do not store typed keys, text, or pointer coordinates.
            code = key_identity(event['code'])
            if code in (17, 162, 163, 0x11d, 0x19d):
                if event['down']:
                    self.controls.add(code)
                else:
                    self.controls.discard(code)
            elif event['down'] and self.controls and code in (37, 39, 0x1cb, 0x1cd):
                self.at = now
                return
        elif kind in ('button', 'pointer_button') and event['button'] == 1:
            self.left = event['down']
        if kind == 'text' or event.get('down'):
            self.wheel = float('-inf')
            self.at = None


class _InteractionPacer:
    """Let the PC see a change soon after a discrete action, even at low adaptive FPS.

    Only the existing capture loop may sample. Media budget, ACK debt, mode,
    the configured maximum FPS and cancellation all still apply. A real scroll
    may undo the idle cap briefly, never a network or encoder limit.
    """
    def __init__(self, *, pc_motion=False):
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self._motion = _PcMotion() if pc_motion else None
        self._last = self._posted = float('-inf')
        self._wheel = self._wheel_posted = self._reset_at = float('-inf')

    def reset(self):
        self._reset_at = time.perf_counter()
        if self._motion is not None:
            self._motion = _PcMotion()
        self._last = self._wheel = float('-inf')
        self._wake.clear()

    def submitted(self, event):
        # Single input worker. The worker has completed the input call, so
        # the foreground application can now process the event.
        kind = event['type']
        motion = self._motion
        if motion is not None:
            motion.note(event, time.perf_counter())
        if kind in ('wheel', 'pointer_wheel'):
            if not (event['vertical'] or event['horizontal']):
                return  # A positioning marker, not a scroll.
            now = time.perf_counter()
            # Only coalesce wakeups. Every signed delta still reaches the
            # input owner in its original order, including reversals.
            if now - self._wheel_posted >= .032 or self._wheel_posted < self._reset_at:
                self._wheel_posted = now
                try:
                    self._loop.call_soon_threadsafe(self.signal_wheel, now)
                except RuntimeError:
                    pass
            return
        if kind in ('pointer_button', 'button'):
            if event['button'] == 3 and event['down']:
                return  # Standard context menus act on release.
        elif kind != 'text' and not (kind == 'key' and event['down']):
            return
        now = time.perf_counter()
        if now - self._posted >= .12:
            self._posted = now
            try:
                self._loop.call_soon_threadsafe(self.signal, now)
            except RuntimeError:
                pass  # Input cleanup outlived the connection's event loop.

    def signal(self, now):
        if now >= self._reset_at and now - self._last >= .12:
            self._last = now
            self._wake.set()

    def signal_wheel(self, now):
        if now >= self._reset_at:
            self._wheel = now
            self._wake.set()

    def recent_scroll(self):
        return self._wheel if time.perf_counter() - self._wheel <= 1.25 else None

    def recent_motion(self):
        at = self._motion.at if self._motion is not None else None
        return at if at is not None and 0 <= time.perf_counter() - at <= 1.25 else None

    def due(self, started, fps, maximum, *, wheel_fps=0):
        normal = started + 1 / fps
        # Allow time for the foreground app to paint the first change. Keep
        # sampling through delayed scroll animation, even if the first sample
        # was unchanged. After a real patch the normal adaptive clock takes over.
        if wheel_fps > fps and started < self._wheel + .160:
            slot = started + 1 / min(wheel_fps, maximum)
            normal = min(normal, max(slot, self._wheel + .006))
        earliest = started + 1 / min(20, maximum)
        for offset in (.020, .140):
            poll = self._last + offset
            if poll > started:
                return min(normal, max(earliest, poll))
        return normal

    async def wait(self, started, fps, maximum, *, delivery=None, wheel_fps=0):
        if fps >= min(max(20, wheel_fps), maximum):
            await asyncio.sleep(max(0, started + 1 / fps - time.perf_counter()))
            return
        while True:
            self._wake.clear()
            delay = self.due(started, fps, maximum, wheel_fps=wheel_fps) - time.perf_counter()
            if delay <= 0:
                await asyncio.sleep(0)
                break
            try:
                await _timed(self._wake.wait(), delay)
            except asyncio.TimeoutError:
                break
        # Early sampling is for an idle link. Never use it to stack another
        # picture behind a previous one that has not yet been acknowledged.
        remaining = started + 1 / fps - time.perf_counter()
        if remaining > 0 and delivery is not None:
            pending, _, constrained = delivery()
            if pending or constrained:
                await asyncio.sleep(remaining)


class _InputWorker:
    def __init__(self, factory, *, lease=None, interaction=None, reviewing=None):
        self.interaction = interaction
        self.lease = lease
        self._reviewing = reviewing.is_set if reviewing is not None else lambda: False
        self.queue = LatestInputQueue(maxsize=128)
        # A separate paste upload can take longer than a canvas replacement.
        # Invalidate its destination even if the same viewer reconnects input.
        self.retired = threading.Event()
        self.display_pause = None
        self.closed = threading.Event()
        self.failed = threading.Event()
        self.ready = threading.Event()
        self.finished = threading.Event()
        self.on_closed = None
        self.factory = factory
        self.target = None
        self.thread = threading.Thread(target=self._run, name='office-input', daemon=True)
        self.thread.start()

    def _run(self):
        target = None
        try:
            target = self.factory()
            self.target = target
            self.ready.set()
            advance_pointer = getattr(target, 'advance_pointer', None)
            while not self.closed.is_set():
                if self.lease is not None and self.lease.cancelled.is_set():
                    break
                try:
                    interval = advance_pointer() if advance_pointer is not None and not self._reviewing() else .05
                    event = self.queue.get(timeout=interval)
                except queue.Empty:
                    continue
                if not self.closed.is_set():
                    if self.lease is not None and self.lease.cancelled.is_set():
                        break
                    if event.get('type') == '_mobile_paste':
                        self._paste(target, event)
                    elif event.get('type') != 'stop' and self._reviewing():
                        # Tk set the gate before our loop could drain the queue.
                        # Still process stop so previously held inputs release.
                        continue
                    else:
                        released = event.pop('_released', None)
                        result = target.apply(event)
                        if released is not None and released.set_running_or_notify_cancel():
                            released.set_result(None)
                        if self.interaction is not None and result is None:
                            self.interaction.submitted(event)
        except Exception:
            self.failed.set()
            self.ready.set()
        finally:
            self.queue.close_timer()
            if target is not None:
                try:
                    target.release_all()
                except Exception:
                    self.failed.set()
            self.finished.set()
            if self.on_closed is not None:
                self.on_closed()

    def _paste(self, target, event):
        # Local queue item only. Never accept internal completion objects from JSON.
        done = event['done']
        if not done.set_running_or_notify_cancel():
            return
        try:
            event['authorize']()
            def cancelled():
                return (self.closed.is_set() or self._reviewing() or event['cancel'].is_set() or event['retired'].is_set()
                        or event['disconnected']())
            if cancelled():
                result = 'failed'
            elif event.get('output'):
                result = target.output(event['content'], event['authorize'], cancelled)
                if result in ('typed', 'plain', 'rich') and self.interaction is not None:
                    self.interaction.submitted({'type':'text'})
            else:
                result = target.paste(event['content'], cancelled)
        except PermissionError:
            result = 'revoked'
        except Exception:
            # A busy clipboard or invalid target must not kill the input worker.
            result = 'failed'
        done.set_result(result)

    async def paste(self, content, authorize, disconnected, *, output=False):
        done = concurrent.futures.Future()
        cancel = threading.Event()
        try:
            self.apply(dict(type='_mobile_paste', content=content, done=done, cancel=cancel,
                            retired=self.retired, authorize=authorize, disconnected=disconnected, output=output))
            return await asyncio.wait_for(asyncio.wrap_future(done), 3)
        finally:
            cancel.set()

    def apply(self, event):
        if self.failed.is_set() or self.closed.is_set():
            raise _SessionError(-6, 'Input unavailable')
        try:
            self.queue.put_nowait(event)
        except queue.Full:
            raise _SessionError(-1, 'Input queue full') from None

    def invalidate_input(self):
        self.retired.set()
        self.retired = threading.Event()
        released = concurrent.futures.Future()
        # This worker has a single queue producer (the event loop). Never
        # race a condition wait or leave a paste coroutine orphaned.
        while True:
            try:
                item = self.queue.get(block=False)
            except queue.Empty:
                break
            if item.get('type') == '_mobile_paste' and not item['done'].done():
                item['done'].set_result('failed')
            # A concurrent file review may supersede an enqueued stop. Its
            # replacement must fulfill the same outstanding release barrier.
            if '_released' in item:
                released = item['_released']
        self.apply({'type':'stop', '_released':released})
        return released

    def request_stop(self):
        self.closed.set()
        if self.target is not None and hasattr(self.target, 'request_stop'):
            self.target.request_stop()

    def close(self, on_closed=None):
        self.on_closed = on_closed
        self.request_stop()
        if self.finished.is_set() and on_closed is not None:
            on_closed()


async def _wait_claim_release(released):
    # The input worker can outlive the listener. Posting wakeups to an IOCP
    # loop concurrently with close() can access a closed handle on Windows.
    # Only a second connection waiting for an old claim has a timer.
    while not released.is_set():
        await asyncio.sleep(.005)


class OfficeReceiver:
    pc_split = True
    allow_input_clipboard = True
    allow_microphone = True
    restart = None
    login_only = False
    display_release_timeout = .4

    remember_device_hints = True

    def __init__(self, data, host=None, port=47993, capture_factory=None, input_factory=None, fps=60, display_factory=None,
                 readonly_display_factory=None):
        self.data = Path(data)
        self.host, self.port = host, port
        # Store the original request. start() replaces port zero with the
        # assigned port and tests deliberately reopen that same endpoint.
        self._ephemeral = port == 0
        self.pc_pairs = pc_pairing.PcPairs(data)
        self.file_grants = file_grants.FileGrants()
        self._control_workers = set()
        self.clipboard_grants = mobile_sync.ClipboardGrants(data)
        # A synthetic host does not inherit access to the real clipboard.
        self.mobile_clipboard = mobile_clipboard if input_factory is None else None
        self.pc_viewer = None
        self._pc_clipboard_view = None
        self._pc_clipboard_owner = None
        self._input_clipboard_enabled = input_factory is None
        from windows import pc_sync_native
        self._sync_board = pc_sync_native if input_factory is None else None
        # Never publish the capability without a verified, owner-enabled input device.
        self._mic_endpoint = None
        self.capture_factory = capture_factory or (lambda: _default_capture(self._log))
        self.input_factory = input_factory or _default_input
        self.pc_input_totals = None
        self.pc_input_status = None
        self.display_factory = display_factory or _default_display
        self.readonly_display_factory = readonly_display_factory or (lambda data: _ReadOnlyDisplay())
        self.fps = max(1, min(60, int(fps)))
        self._thread = self._loop = self._listener = self._stop_signal = None
        self._stopping = False
        self._reservation = None
        self._connections = set()
        self._tls_counts = Counter()
        self._active = False
        self._viewer = None
        self._viewer_release = None
        self._release_desktop = None
        self._release_transfers = 0
        self._desktop_available = desktop_release.desktop_available
        self._collaborators = {}
        self._mobile_sessions = {}
        self._name_sessions = {}
        self._name_files = {}
        self._split_sessions = {}
        self._shared_input = None
        self._viewer_mode = None
        self._claim_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._lifecycle = threading.Lock()
        self._last_slow_write = None

    def _log(self, event):
        # Fixed labels and numeric diagnostics only; no certificates or input.
        try:
            with self._log_lock:
                path = self.data / 'office.log'
                line = (str(int(time.time() * 1000)) + ' ' + event + '\n').encode()
                if path.exists() and path.stat().st_size + len(line) > MAX_LOG:
                    os.replace(path, self.data / 'office.log.1')
                with path.open('ab') as stream:
                    stream.write(line)
        except OSError:
            pass

    def _set_bind_options(self, listener):
        if os.name == 'nt':
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif os.name == 'posix' and self._ephemeral and self.host in ('127.0.0.1', '::1'):
            # POSIX synthetic loopback runs can leave an accepted connection
            # in TIME_WAIT. Keep the production and Windows bind policy intact.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    def _prepare_endpoint(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if ssl.HAS_SNI:
            context.sni_callback = _note_client_hello
        if ssl.HAS_ALPN:
            protocols = ([*_HINT_PROTOCOLS, pc_pairing.PC_TILES_ALPN, pc_pairing.PC_SPLIT_ALPN,
                          MOBILE_60_ALPN, MOBILE_REGIONS_ALPN, MOBILE_EDIT_ALPN, SPATIAL_ALPN, device_names.ALPN]
                         if self.pc_split else [SPATIAL_ALPN])
            if self.pc_split and self.display_release_timeout and not self.pc_pairs.temporary_guest:
                protocols.insert(0, pc_pairing.DESKTOP_STATUS_ALPN)
            context.set_alpn_protocols(protocols)
        context.load_cert_chain(self.data / 'credentials/cert.pem', self.data / 'credentials/key.pem')
        cert = x509.load_pem_x509_certificate((self.data / 'credentials/cert.pem').read_bytes())
        self._host_hash = cert.fingerprint(hashes.SHA256()).hex()
        family = socket.AF_INET6 if (self.host and ':' in self.host) or (self.host is None and socket.has_dualstack_ipv6()) else socket.AF_INET
        listener = socket.socket(family, socket.SOCK_STREAM)
        try:
            if family == socket.AF_INET6 and self.host is None:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            self._set_bind_options(listener)
            listener.bind((self.host or ('::' if family == socket.AF_INET6 else '0.0.0.0'), self.port))
            self.port = listener.getsockname()[1]
            return listener, context
        except Exception:
            listener.close()
            raise

    @property
    def listening(self):
        """Read-only liveness for the optional local discovery announcement."""
        thread, listener = self._thread, self._listener
        task = getattr(self, '_accept_task', None)
        return (not self._stopping and thread is not None and thread.is_alive() and listener is not None
                and listener.fileno() >= 0 and task is not None and not task.done())

    def reserve_endpoint(self):
        """Hold the exact endpoint without listening during temporary local approval."""
        with self._lifecycle:
            self._reap_listener()
            if self._thread is not None or self._reservation is not None:
                raise RuntimeError('Receiver already prepared')
            self._reservation = self._prepare_endpoint()

    def start(self):
        with self._lifecycle:
            self._reap_listener()
            if self._thread is not None:
                if self._stopping:
                    raise RuntimeError('Receiver is still stopping')
                return
            listener, context = self._reservation or self._prepare_endpoint()
            self._reservation = None
            try:
                listener.listen(8)
                listener.setblocking(False)
            except Exception:
                listener.close()
                raise
            self._listener, self._context = listener, context
            ready = threading.Event()
            self._stopping = False

            async def serve():
                self._stop_signal = asyncio.Event()
                self._accept_task = asyncio.create_task(self._accept())
                ready.set()
                if not self._stopping:
                    await self._stop_signal.wait()
                # A caller's join deadline must never cancel this cleanup.
                await self._shutdown()

            def run():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                self._loop = loop
                try:
                    loop.run_until_complete(serve())
                finally:
                    listener.close()
                    loop.close()
                    self._log('listener_stopped')

            self._thread = threading.Thread(target=run, name='office-tls', daemon=True)
            try:
                self._thread.start()
            except RuntimeError:
                listener.close()
                self._reap_listener()
                raise
            if not ready.wait(LISTENER_START_TIMEOUT):
                self._stop_listener()
                raise RuntimeError('Receiver startup timed out')
            self._log('listener_started')

    def _reap_listener(self):
        # Do not let a new endpoint inherit the previous loop's pending tasks.
        if self._thread is not None and not self._thread.is_alive():
            self._thread = self._loop = self._listener = self._stop_signal = None

    def _stop_listener(self):
        thread = self._thread
        if thread is None:
            return
        if not self._stopping:
            self._stopping = True
            if self._stop_signal is not None:
                try:
                    self._loop.call_soon_threadsafe(self._stop_signal.set)
                except RuntimeError:
                    if not self._loop.is_closed():
                        raise
        if thread is threading.current_thread():
            return
        thread.join(timeout=LISTENER_JOIN_TIMEOUT)
        self._reap_listener()
        if self._thread is not None:
            # Even if the loop is blocked, retire admission and held keys now.
            # Only the owner thread finishes the TLS and display teardown.
            self._listener.close()
            for worker in self._control_workers.copy():
                worker.request_stop()

    def stop(self):
        with self._lifecycle:
            self.pc_pairs.end_visit()
            self.file_grants.disconnect()
            self.clipboard_grants.revoke(forget=False)
            if self._reservation is not None:
                self._reservation[0].close()
                self._reservation = None
            self._stop_listener()

    async def _shutdown(self):
        self._accept_task.cancel()
        await asyncio.gather(self._accept_task, return_exceptions=True)
        self._listener.close()
        tasks = list(self._connections)
        for task in tasks:
            task.cancel()
        await asyncio.gather(self._accept_task, *tasks, return_exceptions=True)
        self._name_files.clear()
        self._name_sessions.clear()

    async def _accept_socket(self, loop):
        if os.name == 'nt':
            # Drain sockets already queued before posting a new AcceptEx.
            # On Windows, a reset in that queue can also leave a failed
            # cancellation helper inside Python 3.10's IOCP event loop.
            try:
                raw, _ = self._listener.accept()
            except BlockingIOError:
                pass
            else:
                try:
                    raw.setblocking(False)
                except OSError:
                    raw.close()
                    raise
                return raw
        raw, _ = await loop.sock_accept(self._listener)
        return raw

    async def _accept(self):
        loop = asyncio.get_running_loop()
        delay = 0
        while not self._stopping:
            try:
                raw = await self._accept_socket(loop)
            except OSError as error:
                if self._stopping:
                    return
                # A client that resets while queued can fail AcceptEx itself
                # (WinError 64). The listener is still bound. Keep accepting,
                # but limit CPU and log volume if the failure persists.
                if not delay:
                    self._log('listener_accept_retry class=' + _error_class(error))
                delay = min(.5, delay * 2) if delay else .01
                await asyncio.sleep(delay)
                continue
            if self._stopping:
                raw.close()
                return
            if delay:
                self._log('listener_accept_resumed')
                delay = 0
            # Keep four slots for incoming handshakes and file transfers in
            # addition to established displays, input streams and controllers.
            clip_slot = int(self.clipboard_grants.current() is not None)
            if len(self._connections) >= 4 + clip_slot + len(self._collaborators) + sum(
                    split.bound.is_set() for split in self._split_sessions.values()):
                raw.close()
            else:
                task = loop.create_task(self._connection(raw))
                self._connections.add(task)
                task.add_done_callback(self._connections.discard)
            # Queued accepts can finish synchronously. Let active streams,
            # shutdown and pending TLS work run even during a reconnect burst.
            await asyncio.sleep(0)

    async def _read(self, reader):
        prefix = await reader.readexactly(4)
        length, = struct.unpack('!I', prefix)
        if not 2 <= length <= MAX_JSON + 1:
            raise ProtocolError('Invalid packet length')
        try:
            raw = await reader.readexactly(length)
        except asyncio.IncompleteReadError as exc:
            # Once the length arrived, even an empty payload is truncated.
            raise ProtocolError('Truncated packet') from exc
        if raw[:1] != b'J':
            raise ProtocolError('Invalid packet type')
        try:
            value = json.loads(raw[1:].decode('utf-8'), object_pairs_hook=_json_object,
                               parse_constant=lambda _: (_ for _ in ()).throw(ProtocolError('Invalid constant')))
            if type(value) is dict and value.get('type') == 'clipboard_write':
                # Bound the received JSON itself, including escapes and whitespace.
                if (length - 1 > 8192 or set(value) != {'type', 'id', 'text'}
                        or not isinstance(value['id'], str)
                        or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value['id'])
                        or not isinstance(value['text'], str) or not value['text']
                        or '\0' in value['text'] or len(value['text'].encode('utf-8')) > 4096):
                    raise ProtocolError('Invalid input clipboard write')
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ProtocolError('Invalid JSON') from exc
        if type(value) is not dict:
            raise ProtocolError('Invalid message')
        return value

    async def _write(self, writer, lock, typ, value, queued=None, budget=None, timing=None):
        body = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8') if typ == b'J' else value
        async with lock:
            packet = struct.pack('!I', len(body) + 1) + typ + body
            if typ == b'J':
                writer.write(packet)
                if queued is not None:
                    queued()
                await _timed(writer.drain(), IO_TIMEOUT)
                return
            # One packet owns the lock across chunks. Slow observable delivery
            # extends only the stall window, never the overall packet budget.
            started = time.monotonic()
            deadline = started + FRAME_WRITE_TIMEOUT
            queued_bytes = 0
            try:
                for offset in range(0, len(packet), WRITE_CHUNK):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise asyncio.TimeoutError()
                    end = min(len(packet), offset + WRITE_CHUNK)
                    if budget is not None and typ in (b'F',b'V',b'H'):
                        # Charge encoded payload only; framing and JSON are free.
                        charge = end - max(offset,5)
                        while True:
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise asyncio.TimeoutError()
                            delay = budget.delay_for(charge)
                            if not delay:
                                break
                            waiting=time.perf_counter()
                            await asyncio.sleep(min(delay,remaining))
                            if timing is not None:
                                timing['budget_wait']+=max(0,time.perf_counter()-waiting)
                    writer.write(packet[offset:end])
                    queued_bytes = end
                    if end == len(packet) and queued is not None:
                        queued()
                    draining=time.perf_counter()
                    await self._media_drain(writer, deadline, typ, len(packet), queued_bytes, started)
                    if timing is not None:
                        timing['drain']+=max(0,time.perf_counter()-draining)
            except Exception as exc:
                self._media_log('media_write_failed', typ, len(packet), queued_bytes,
                                self._write_buffer_size(writer), started)
                raise _StageFailure('frame_send', exc) from None

    @staticmethod
    def _write_buffer_size(writer):
        try:
            size = writer.transport.get_write_buffer_size()
            return size if type(size) is int and size >= 0 else -1
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            return -1

    def _media_log(self, event, typ, total, queued, buffered, started):
        kind = 'F' if typ == b'F' else 'V' if typ == b'V' else 'H' if typ == b'H' else 'unknown'
        self._log(event + ' kind=' + kind + ' total_bytes=' + str(total) +
                  ' queued_bytes=' + str(queued) + ' buffer_bytes=' + str(buffered) +
                  ' elapsed_ms=' + str(max(0, int((time.monotonic() - started) * 1000))))

    async def _media_drain(self, writer, deadline, typ, total, queued, started):
        """Observe one drain task; never restart it or enqueue parallel waiters."""
        task = asyncio.ensure_future(writer.drain())
        try:
            buffered = self._write_buffer_size(writer)
            progressed = time.monotonic()
            while True:
                now = time.monotonic()
                if now >= deadline:
                    raise asyncio.TimeoutError()
                if task.done():
                    return task.result()
                current = self._write_buffer_size(writer)
                if 0 <= current < buffered:
                    progressed = now
                buffered = current
                remaining = min(deadline - now, MEDIA_STALL_TIMEOUT - (now - progressed))
                if remaining <= 0:
                    raise asyncio.TimeoutError()
                if (now - started >= SLOW_WRITE_LOG_INTERVAL and
                        (self._last_slow_write is None or now - self._last_slow_write >= SLOW_WRITE_LOG_INTERVAL)):
                    self._last_slow_write = now
                    self._media_log('media_write_slow', typ, total, queued, buffered, started)
                await asyncio.wait({task}, timeout=min(MEDIA_POLL_INTERVAL, remaining))
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def reviewing_files(self):
        return self.file_grants.reviewing.is_set()

    @property
    def desktop_in_use(self):
        """Select a non-modal status view. Never use this as an authorization check."""
        if not self._claim_lock.acquire(blocking=False):
            return True
        try:
            return bool(self._active or self._viewer is not None or self._collaborators)
        finally:
            self._claim_lock.release()

    def begin_file_review(self):
        self.file_grants.reviewing.set()
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self.pause_for_file_review)
            except RuntimeError:
                # A concurrent stop already retires these workers.
                pass

    def pause_for_file_review(self):
        if self._release_desktop is not None:
            self._release_desktop.clear()
        for worker in self._control_workers:
            if not worker.closed.is_set() and not worker.failed.is_set():
                worker.invalidate_input()

    async def _wait_display_release(self, owner, reader, writer):
        """A new connection can win the race with the old input worker's exit."""
        with self._claim_lock:
            previous = self._viewer_release
        if previous is None or previous[0] != owner or previous[1] is not asyncio.get_running_loop():
            return True
        # Never evict or alter an active display. Only the previous worker can
        # signal release. Simultaneous arrivals must still claim the slot below.
        try:
            await asyncio.wait_for(_wait_claim_release(previous[2]), timeout=self.display_release_timeout)
        except asyncio.TimeoutError:
            pass
        return not (reader.at_eof() or reader.exception() is not None or writer.is_closing())

    def approve_visit(self, token, access):
        # A checked regular review is restricted to one primary display.
        # Do not displace an existing viewer or invite a second controller.
        with self._claim_lock, pc_pairing.LOCK:
            if self._active or self._collaborators or self.pc_pairs.temporary_guest:
                self.pc_pairs.decide(token, False)
                return False
            return self.pc_pairs.decide(token, True, access=access, temporary=True)

    def _desktop_reason(self):
        # The caller holds both the slot and pairing locks, on the host loop.
        if not self.display_release_timeout or self.pc_pairs.temporary_guest or self.pc_pairs.has_visit():
            return 'temporary_access'
        if self.reviewing_files() or self.pc_pairs.reviews():
            return 'approval_pending'
        if self._release_transfers or self._pc_clipboard_owner is not None:
            return 'transfer_active'
        if self._active:
            legacy = self._name_sessions.get(self._active)
            if legacy and legacy[1].is_set() and not legacy[2].is_set():
                return 'desktop_active'
            return 'desktop_transition'
        if self._viewer is None:
            if self._collaborators:
                return 'controller_active'
            if self._release_desktop is None and self._viewer_release is None:
                return 'idle'
            return 'desktop_transition'
        if len(self._collaborators) > 1:
            return 'controller_active'
        active = self._release_desktop
        if active is None or active.view.claim is not self._viewer:
            return 'desktop_transition'
        return active.reason

    async def _desktop_query(self, public, auth):
        """Read the regular receiver's grants without entering any admission or lease path."""
        with self._claim_lock, pc_pairing.LOCK:
            if (not self.display_release_timeout or self.pc_pairs.temporary_guest
                    or self.pc_pairs.requires_invitation(auth['name'])):
                return dict(type='error', code=-2)
            try:
                access = self.pc_pairs.require(public)
            except (OSError, ValueError):
                return dict(type='error', code=-2)
            if not access.view:
                return dict(type='error', code=-6)
            if auth['codec'] == pc_pairing.DESKTOP_STATUS:
                state = self._desktop_reason() if self._desktop_available() else 'host_locked'
                return dict(type='desktop_status', state=state)
            active = self._release_desktop
            owner = self._verified_owner(active, public, auth['session'])
            if owner is None:
                return dict(type='error', code=-4)

        # The signed, paired name and the name profile are displayable sources.
        # Never consult local aliases, discovery cards or connection addresses.
        def lookup():
            profile = device_names.label(self.data, 'pc:' + owner.hex())
            return pc_pairing.desktop_owner_name(profile) or pc_pairing.desktop_owner_name(
                self.pc_pairs.saved_name(owner))

        try:
            name = await asyncio.to_thread(lookup)
        except (OSError, ValueError):
            return dict(type='error', code=-4)
        with self._claim_lock, pc_pairing.LOCK:
            if self._verified_owner(active, public, auth['session']) != owner:
                return dict(type='error', code=-4)
            return dict(type='desktop_owner', controller_name=name)

    def _verified_owner(self, active, public, token):
        # The same claim and pairing locks protect release and both sides of the lookup.
        if active is not None and self._release_desktop is active:
            eligible = self._desktop_reason() in ('desktop_active', 'desktop_paused')
            return active.owner(public, token, self._desktop_available, eligible=eligible)

    def _desktop_conflict(self, lease, control):
        # Only called for paired PC displays after the initial config. In
        # particular a v4 input:false request can never receive an offer.
        with pc_pairing.LOCK:
            try:
                lease.check(refresh=True)
            except (OSError, ValueError):
                return dict(type='error', code=-4)
            reason = self._desktop_reason()
            reply = dict(type='error', code=-3, reason=reason)
            if control and reason in ('desktop_active', 'desktop_paused'):
                offer = self._release_desktop.offer(lease, self._desktop_available)
                if offer is not None:
                    reply['release'] = offer
            return reply

    async def _request_release(self, public, token):
        with self._claim_lock, pc_pairing.LOCK:
            active = self._release_desktop
            eligible = self._desktop_reason() in ('desktop_active', 'desktop_paused')
            if active is None or not active.consume(public, token, self._desktop_available, eligible=eligible):
                return dict(type='error', code=-4)
        # The claim is not reusable until display restoration and release_all()
        # finish. A lost reply or a timeout never grants permission to retry.
        try:
            await _timed(_wait_claim_release(active.released), 3.5)
        except asyncio.TimeoutError:
            return None
        if not active.view.worker.failed.is_set():
            return dict(type='desktop_released')

    async def _terminal(self, writer, lock, message, retiring=()):
        # Do not splice a notice into an unfinished media packet. Split input
        # sends its own terminal notice even while a slow display is draining.
        def last_packet():
            for task in retiring:
                task.cancel()
        try:
            await _timed(self._write(writer, lock, b'J', message, queued=last_packet), .8)
            if retiring:
                return True
            writer.close()
            await _timed(writer.wait_closed(), .2)
        except (OSError, asyncio.TimeoutError):
            pass

    @staticmethod
    async def _close_transport(writer, raw, tasks, notified):
        for task in tasks:
            task.cancel()
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
            if notified:
                # No input callbacks remain. A late pong must not reset TLS
                # before the reader sees disconnect. The slot does not wait
                # for this grace period, only for restoration and key release.
                try:
                    await _timed(writer.wait_closed(), .8)
                except (OSError, asyncio.TimeoutError):
                    pass
        finally:
            # Stopping the host can cancel even a connection already inside
            # its cleanup. Always retire the actual TLS transport in that race.
            if writer is not None:
                writer.transport.abort()
                try:
                    await _timed(writer.wait_closed(), .2)
                except (Exception, asyncio.CancelledError):
                    pass
            else:
                raw.close()

    def _session_access(self, lease):
        return lease.access

    allow_remote_resize = True

    def _authorize(self, cert):
        if isinstance(cert, bytes):
            self.pc_pairs.require(cert)
        else:
            diagnostics.authorized_client_name(self.data, cert)

    async def _exchange_names(self, reader, writer, lock, cert, lease, address, nonce, allow_rename):
        """Require the same TLS-authenticated device and address as a real session."""
        from windows.device_directory import Session
        key = ('pc:' + cert.hex() if lease is not None else
               'mobile:' + cert.fingerprint(hashes.SHA256()).hex())
        source = (cert, address)
        file_until = self._name_files.pop(source, 0)
        active = [closing for owner, ready, closing in self._name_sessions.values()
                  if owner == source and ready.is_set() and not closing.is_set()]

        def check():
            if not any(not flag.is_set() for flag in active) and time.monotonic() >= file_until:
                raise PermissionError('当前没有已连接的设备')
            if lease is not None:
                lease.check(refresh=True)
            else:
                self._authorize(cert)

        def respond(index, request):
            nonlocal link
            with pc_pairing.LOCK:
                check()
                if index == 0:
                    link = Session(self.data, key, address, self._host_hash, nonce, server=True,
                                   allow_rename=allow_rename)
                    link.accept(request)
                    return link.hello()
                if index == 1:
                    link.receive(request)
                    return link.packet()
                return link.confirm(request)

        link = None
        try:
            for index in range(3):
                request = await _timed(self._read(reader), IO_TIMEOUT)
                reply = await asyncio.to_thread(respond, index, request)
                await self._write(writer, lock, b'J', reply)
        except PermissionError as exc:
            raise _SessionError(-4, 'No active authorized name exchange') from exc

    async def _side_input(self, reader, writer, lock, cert, session, *, selected_visit_name=None):
        split = self._split_sessions.get(session)
        if (split is None or split.cert != cert or not split.announced.is_set() or split.bound.is_set()
                or split.view.selected_visit_name != selected_visit_name
                or split.finished.is_set() or split.worker.closed.is_set()):
            raise _SessionError(-4, 'Inactive input session')
        # No await between checking the ticket and claiming it. A rejected
        # second socket must not tear down or replace the first input owner.
        split.bound.set()
        if (self.allow_input_clipboard and self._input_clipboard_enabled and
                'clipboard-input-v1' in split.view.pc_ready.get('capabilities', ())):
            split.input_clipboard = _InputClipboard(self, split, reader, writer, lock)
        last_seen = [time.monotonic()]
        tasks = []
        try:
            await self._write(writer, lock, b'J', {'type':'input_ready'})
            if split.finished.is_set():
                return
            if split.view.pc_lease is None:
                self._mobile_sessions[session] = (cert, split.ready, split.worker)
            elif split.view.pc_input_status is not None:
                split.view.pc_input_status.bound = True
            self._log('split_input_bound')
            tasks = [asyncio.create_task(self._inputs(reader, split.worker, split.ready, last_seen,
                                                      view=split.view, side=True)),
                     asyncio.create_task(self._heartbeat(writer, lock, split.bound, last_seen,
                                                         split.view.round_trip, split.view.pause)),
                     asyncio.create_task(split.resize_confirmations(
                         lambda msg: self._write(writer, lock, b'J', msg))),
                     asyncio.create_task(split.finished.wait())]
            if split.input_clipboard is not None:
                tasks.append(asyncio.create_task(split.input_clipboard.run()))
            active = self._release_desktop
            if active is not None and active.compatible and active.view is split.view:
                tasks.append(asyncio.create_task(active.requested.wait()))
            else:
                active = None
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if active is not None and active.requested.is_set():
                return await self._terminal(writer, lock, active.disconnect(), tasks)
            for task in done:
                task.result()
        finally:
            self._mobile_sessions.pop(session, None)
            if split.input_clipboard is not None:
                split.input_clipboard.close()
                split.input_clipboard = None
            split.end()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _clipboard_sync(self, reader, writer, lock, cert, session, lease):
        split = self._split_sessions.get(session)
        if (self._sync_board is None or not self._input_clipboard_enabled or not self.allow_input_clipboard
                or self.pc_pairs.temporary_guest or isinstance(lease, pc_pairing.TemporaryDesktop)
                or not lease.access.clipboard or split is None or split.cert != cert or not split.announced.is_set()
                or split.view.selected_visit_name or split.view.pc_lease is None
                or isinstance(split.view.pc_lease, pc_pairing.TemporaryDesktop)
                or pc_pairing.CLIPBOARD_SYNC not in split.view.pc_ready.get('capabilities', ())
                or not split.bound.is_set() or split.input_clipboard is None or split.blocked
                or split.finished.is_set()):
            raise _SessionError(-4, 'Inactive clipboard session')
        old = split.clipboard_sync
        if old is not None:
            # A local write on a retired socket can still be waiting for its
            # OS owner. Only take over an already dead or invalidated link.
            if not (old.closed.is_set() or old.retired.is_set() or old.reader.at_eof()
                    or old.reader.exception() is not None or old.writer.is_closing()):
                raise _SessionError(-4, 'Clipboard already active')
            old.close()
        # Claim before the first await. Only the owner can retire this slot.
        link = split.clipboard_sync = _ClipboardSync(self, split, reader, writer, lock, lease)
        try:
            await link.run()
        finally:
            link.close()
            if split.clipboard_sync is link:
                split.clipboard_sync = None

    async def _mobile_sync(self, reader, writer, lock, cert, session):
        active = self._mobile_sessions.get(session)
        split = self._split_sessions.get(session)
        if (self.mobile_clipboard is None or not active or active[0] != cert or split is None or
                not active[1].is_set() or not split.bound.is_set() or split.blocked or
                split.finished.is_set() or active[2].closed.is_set()):
            raise _SessionError(-4, 'Inactive input session')
        worker = active[2]
        retired = worker.retired

        def cancelled():
            return (retired.is_set() or worker.closed.is_set() or reader.at_eof() or
                    writer.is_closing() or reader.exception() is not None or
                    self._mobile_sessions.get(session) is not active or split.blocked or split.finished.is_set())

        async def send(note):
            await self._write(writer, lock, b'J', note)

        def authorize():
            if cancelled():
                raise PermissionError()
            self._authorize(cert)

        try:
            name = diagnostics.authorized_client_name(self.data, cert)
            ticket = self.clipboard_grants.attach(cert, self._host_hash, name)
        except PermissionError as exc:
            raise _SessionError(-4, 'Clipboard unavailable') from exc
        try:
            await mobile_sync.serve(reader, writer, lambda: self._read(reader), send, ticket,
                                    self.mobile_clipboard, authorize, cancelled)
        except (asyncio.IncompleteReadError, ConnectionError):
            return
        except PermissionError:
            pass
        finally:
            self.clipboard_grants.detach(ticket)
        # Android clears its saved opt-in on sync_closed. An input or canvas
        # replacement only retires this transport, so let the client retry it.
        if not cancelled():
            await send(dict(type='sync_closed'))

    async def _mobile_paste(self, reader, writer, lock, cert, session, *, output=False):
        # The original desktop/controller challenge binds this separate, pinned
        # TLS transfer to one live input worker. No clipboard read operation.
        active = self._mobile_sessions.get(session) if isinstance(session, str) else None
        split = self._split_sessions.get(session) if active else None
        if (self.reviewing_files() or not active or active[0] != cert or not active[1].is_set() or active[2].closed.is_set()
                or (active[2].display_pause is not None and active[2].display_pause.blocked)
                or (split is not None and split.blocked)):
            raise _SessionError(-4, 'Inactive input session')
        worker = active[2]
        retired = worker.retired
        verb = 'output' if output else 'paste'
        await self._write(writer, lock, b'J', dict(type=verb))
        sizes = await _timed(reader.readexactly(8), IO_TIMEOUT)
        text_size, html_size = struct.unpack('!II', sizes)
        if not 0 < text_size <= mobile_paste.MAX_TEXT or html_size > mobile_paste.MAX_HTML:
            raise ProtocolError('Invalid paste size')
        payload = await _timed(reader.readexactly(text_size + html_size), 20)
        try:
            content = await asyncio.to_thread(mobile_paste.prepare, payload[:text_size], payload[text_size:])
        except ValueError:
            result = 'invalid'
        else:
            def disconnected():
                return (self.reviewing_files() or reader.at_eof() or reader.exception() is not None or writer.is_closing() or
                        retired.is_set() or self._mobile_sessions.get(session) is not active or
                        not active[1].is_set() or (split is not None and (split.blocked or split.finished.is_set())))
            if disconnected():
                raise _SessionError(-4, 'Inactive input session')
            def authorize():
                if disconnected():
                    raise PermissionError()
                self._authorize(cert)
            result = await worker.paste(content, authorize, disconnected, output=output)
        await self._write(writer, lock, b'J', dict(type=verb+'_result', result=result))

    async def _accept_tls(self, raw, protocol):
        # Match the Apple client's ten-second handshake window only
        # after a ClientHello. A silent TCP probe or partial record
        # still loses its slot at five seconds. Neither deadline slides.
        loop = asyncio.get_running_loop()
        started = expired = False
        counts = self._tls_counts

        def started_tls():
            nonlocal started
            if not started:
                started = True
                counts['client_hello'] += 1

        # The SSL context is shared. Each transport's callbacks inherit
        # its own task context, never the progress of another socket.
        token = _CLIENT_HELLO.set(started_tls)
        try:
            pending = loop.create_task(loop.connect_accepted_socket(
                lambda: protocol, raw, ssl=self._context,
                ssl_handshake_timeout=TLS_HANDSHAKE_TIMEOUT))
        finally:
            _CLIENT_HELLO.reset(token)

        def check_progress():
            nonlocal expired
            if not pending.done():
                if started:
                    counts['tls_extended'] += 1
                else:
                    expired = pending.cancel()

        timer = loop.call_later(IO_TIMEOUT, check_progress)
        try:
            return await pending
        except asyncio.CancelledError:
            if expired:
                raise asyncio.TimeoutError from None
            raise
        finally:
            timer.cancel()

    async def _connection(self, raw):
        connection_started=time.monotonic()
        writer = capture = worker = encoder = None
        view = None
        tasks = []
        claimed = False
        active_desktop = None
        notified = False
        transfer = False
        visit = None
        mobile_session = split = split_control = None
        version3 = False
        closing = asyncio.Event()
        ready = asyncio.Event()
        last_seen = [time.monotonic()]
        claim = object()
        lock = asyncio.Lock()
        stage = 'tls'
        try:
            loop = asyncio.get_running_loop()
            reader = asyncio.StreamReader(limit=MAX_JSON + 5)
            protocol = asyncio.StreamReaderProtocol(reader)
            setup_started = time.perf_counter()
            transport, _ = await self._accept_tls(raw, protocol)
            tls_elapsed = time.perf_counter() - setup_started
            writer = asyncio.StreamWriter(transport, protocol, reader, loop)
            stage = 'hello'
            proof_started = time.perf_counter()
            viewer_at_hello = self.pc_viewer
            nonce = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
            await self._write(writer, lock, b'J', {'type': 'hello', 'host': self._host_hash, 'nonce': nonce})
            stage = 'auth'
            auth = await _timed(self._read(reader), IO_TIMEOUT)
            proof_elapsed = time.perf_counter() - proof_started
            fields = set(auth)
            pc = auth.get('type') == 'pc_auth'
            alpn = writer.get_extra_info('ssl_object').selected_alpn_protocol() if ssl.HAS_ALPN else None
            query = auth.get('codec') in pc_pairing.DESKTOP_QUERIES
            if query != (alpn == pc_pairing.DESKTOP_STATUS_ALPN) or (query and not pc):
                raise _SessionError(-2, 'Invalid desktop query protocol')
            name_channel = alpn == device_names.ALPN
            if name_channel != (auth.get('codec') == device_names.CODEC):
                raise _SessionError(-2, 'Invalid device name protocol')
            mobile_pause = alpn in _MOBILE_PAUSE_PROTOCOLS
            hints = alpn in _HINT_PROTOCOLS
            if self.login_only:
                self.check_login_route(auth, pc, mobile_pause)
            if hints:
                # Only the primary display/controller proof can select an extension.
                alpn = _HINT_PROTOCOLS[alpn]
                expected = 'adaptive-v3' if alpn in (None, MOBILE_EDIT_ALPN, SPATIAL_ALPN) else 'adaptive-v4'
                if (auth.get('codec') != expected or
                        (alpn and pc != (alpn in (pc_pairing.PC_TILES_ALPN, pc_pairing.PC_SPLIT_ALPN)))):
                    raise _SessionError(-2, 'Invalid display protocol')
            pc_tiles = alpn == pc_pairing.PC_TILES_ALPN
            # This opt-in applies exclusively to a PC display stream. In
            # particular, selecting it never enables pairing or side inputs.
            if pc_tiles and (not pc or auth.get('codec') != 'adaptive-v4'):
                raise _SessionError(-2, 'Invalid display protocol')
            if pc:
                try:
                    if getattr(self.pc_pairs, 'accepts_selected_visit', False):
                        cert = pc_pairing.verify(auth, self._host_hash, nonce, allow_selected=True)
                    else:
                        cert = pc_pairing.verify(auth, self._host_hash, nonce)
                except Exception as exc:
                    raise _SessionError(-2, 'Invalid PC identity') from exc
                if query:
                    stage = 'desktop_query'
                    reply = await self._desktop_query(cert, auth)
                    await self._terminal(writer, lock, reply)
                    return
                if auth['codec'] == pc_pairing.DESKTOP_RELEASE:
                    stage = 'desktop_release'
                    if alpn is not None or self.pc_pairs.requires_invitation(auth['name']):
                        reply = dict(type='error', code=-4)
                    else:
                        reply = await self._request_release(cert, auth['session'])
                    if reply is not None:
                        await self._terminal(writer, lock, reply)
                    return
                if auth['codec'] == 'pair':
                    address = writer.get_extra_info('peername')[0].removeprefix('::ffff:')
                    accepted = await self.pc_pairs.request(auth, address, reader)
                    result = self.pc_pairs.pairing_result(auth['name'], accepted)
                    try:
                        await self._write(writer, lock, b'J', result)
                    except BaseException:
                        if isinstance(accepted, pc_pairing.TemporaryDesktop):
                            self.pc_pairs.end_visit(accepted)
                        raise
                    writer.close()
                    await _timed(writer.wait_closed(), 2)
                    return
                # A borrowed channel must not fall back to pre-existing rights
                # when regular sharing resumes at the same address and port.
                if self.pc_pairs.requires_invitation(auth['name']) and not self.pc_pairs.visit():
                    raise _SessionError(-4, 'Temporary sharing required')
            has_codec = pc or fields == {'type', 'cert', 'signature', 'codec'}
            if name_channel and not has_codec:
                raise ProtocolError('Invalid name authentication')
            files = has_codec and auth['codec'] in ('files-v1', 'files-v2')
            paste = (not pc and fields == {'type','cert','signature','codec','session'}
                     and auth['codec'] == 'paste-v1')
            edit = (not pc and fields == {'type','cert','signature','codec','session'}
                    and auth['codec'] in ('mobile-output-v1','mobile-sync-v1')
                    and isinstance(auth['session'], str) and auth['session'] != nonce
                    and re.fullmatch(r'[A-Za-z0-9_-]{43}', auth['session']) is not None)
            side = (not pc and fields == {'type','cert','signature','codec','session'}
                    and auth['codec'] == 'input-v1' and isinstance(auth['session'], str)
                    and re.fullmatch(r'[A-Za-z0-9_-]{43}', auth['session']) is not None)
            sync = pc and auth['codec'] == pc_pairing.CLIPBOARD_SYNC
            mic = pc and auth['codec'] == pc_pairing.MICROPHONE
            if mic and alpn != pc_pairing.PC_SPLIT_ALPN:
                raise _SessionError(-2, 'Invalid microphone protocol')
            if pc and auth['codec'] in ('input-v1', 'adaptive-v4', pc_pairing.CLIPBOARD_SYNC):
                if not pc_tiles and alpn != pc_pairing.PC_SPLIT_ALPN:
                    raise _SessionError(-2, 'Split protocol not negotiated')
                side = auth['codec'] == 'input-v1'
            version4 = has_codec and auth['codec'] == 'adaptive-v4'
            adaptive = version4 or (has_codec and type(auth['codec']) is str and
                                    auth['codec'] in {'adaptive-v1','adaptive-v2','adaptive-v3'})
            version3 = version4 or (adaptive and auth['codec'] == 'adaptive-v3')
            version2 = version3 or (adaptive and auth['codec'] == 'adaptive-v2')
            if not pc and ((fields != {'type', 'cert', 'signature'} and not (adaptive or files or paste or side or edit or name_channel)) or auth['type'] != 'auth'):
                raise ProtocolError('Invalid authentication')
            try:
                if not pc:
                    cert = x509.load_der_x509_certificate(_decode64(auth['cert'], 16384))
                    signature = _decode64(auth['signature'], 1024)
                    key = cert.public_key()
                    if not isinstance(key, rsa.RSAPublicKey):
                        raise ValueError('Unsupported key')
                    challenge = 'LRO1\n' + self._host_hash + '\n' + nonce
                    if side:
                        challenge += '\ninput-v1\n' + auth['session']
                    elif edit:
                        challenge += '\n' + auth['codec'] + '\n' + auth['session']
                    elif name_channel:
                        challenge += '\n' + device_names.CODEC
                    elif files and auth['codec'] == 'files-v2':
                        challenge += '\nfiles-v2'
                    key.verify(signature, challenge.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
                lease = self.pc_pairs.channel_lease(cert, auth['name'], auth['codec']) if pc else None
                selected_visit_name = auth['name'] if pc and auth['name'] in pc_pairing.SELECTED_VISIT_NAMES else None
                if not pc:
                    self._authorize(cert)
                if pc:
                    access = self._session_access(lease)
                    if selected_visit_name and access.clipboard:
                        # A marked display cannot back clipboard requests, even
                        # those signed by the same key under its ordinary name.
                        access = pc_pairing.Access(view=access.view, control=access.control, files=access.files)
                    if isinstance(lease, pc_pairing.TemporaryDesktop):
                        visit = lease
                if pc and ((files and not access.files) or (side and not (access.view and access.control))):
                    raise PermissionError()
            except Exception as exc:
                raise _SessionError(-2, 'Authorization failed') from exc
            address = writer.get_extra_info('peername')[0].removeprefix('::ffff:')
            if name_channel:
                stage = 'device_names'
                await self._exchange_names(reader, writer, lock, cert, lease, address, nonce,
                                           not pc or access.control)
                writer.close()
                await _timed(writer.wait_closed(), 2)
                return
            if mic:
                stage = 'microphone'
                if visit or selected_visit_name or not access.control or not access.view:
                    raise _SessionError(-4, 'Inactive microphone session')
                from windows import pc_mic_host
                await pc_mic_host.receive(self, reader, writer, lock, cert, auth['session'], lease)
                return
            if sync:
                stage = 'clipboard_sync'
                if visit or selected_visit_name or not access.clipboard:
                    raise _SessionError(-4, 'Inactive clipboard session')
                await self._clipboard_sync(reader, writer, lock, cert, auth['session'], lease)
                return
            if side:
                stage = 'split_input'
                if visit:
                    primary = self._split_sessions.get(auth['session'])
                    if not primary or primary.view.pc_lease is not visit:
                        raise _SessionError(-4, 'Temporary desktop changed')
                notified = await self._side_input(reader, writer, lock, cert, auth['session'],
                                                  selected_visit_name=selected_visit_name)
                return
            if paste or edit:
                if edit and auth['codec'] == 'mobile-sync-v1':
                    stage = 'mobile_sync'
                    await self._mobile_sync(reader, writer, lock, cert, auth['session'])
                else:
                    stage = 'mobile_output' if edit else 'paste'
                    await self._mobile_paste(reader, writer, lock, cert, auth['session'], output=edit)
                writer.close()
                await _timed(writer.wait_closed(), 2)
                return
            clipboard = pc and auth['codec'] == 'clipboard-v1'
            if files or clipboard:
                stage = 'clipboard' if clipboard else 'files'
                viewer = self.pc_viewer
                ticket = self.file_grants.bind(cert, auth['codec']) if files else None
                def check_active(*, refresh=False):
                    try:
                        if lease is not None:
                            lease.check()
                        if ticket is not None:
                            ticket.check(refresh=refresh)
                        if clipboard and (not access.clipboard or not viewer or
                                          (self._release_desktop is not None and self._release_desktop.requested.is_set()) or
                                          self.pc_viewer is not viewer or viewer[0] != cert or not viewer[3]):
                            raise PermissionError()
                    except PermissionError as exc:
                        raise _SessionError(-8 if clipboard else -4, 'Authorization revoked') from exc

                def authorize():
                    check_active(refresh=True)
                    try:
                        if lease is not None:
                            lease.check(refresh=True)
                        else:
                            self._authorize(cert)
                    except PermissionError as exc:
                        raise _SessionError(-8 if clipboard else -4, 'Authorization revoked') from exc
                async def receive():
                    return await _timed(self._read(reader), 30)
                async def send(message):
                    await self._write(writer, lock, b'J', message)
                    if files and message.get('type') == 'files':
                        # A file browser uses short requests. Permit one exchange
                        # for this successful operation, never a recurring job.
                        now = time.monotonic()
                        self._name_files = {k: t for k, t in self._name_files.items() if t > now}
                        self._name_files[cert, address] = now + 15
                if clipboard:
                    from windows import pc_clipboard
                    authorize()
                    if self._pc_clipboard_owner is not None:
                        raise _SessionError(-8, 'Clipboard busy')
                    self._pc_clipboard_owner = claim
                    source = self._pc_clipboard_view
                    owner = source.worker if source is not None else None
                    retired = owner.retired if owner else None

                    def authorize_styled():
                        # This off-thread check also runs immediately before
                        # EmptyClipboard, after any wait for the native lock.
                        authorize()
                        if (not (access.view and access.control and access.files and access.clipboard)
                                or viewer is not viewer_at_hello or source is None
                                or self._pc_clipboard_view is not source or source.claim is not viewer[1]
                                or source.pc_lease.cancelled.is_set() or not source.first_packet
                                or not source.config['display'] or owner is None or not owner.ready.is_set()
                                or (source.pause is not None and source.pause.blocked)
                                or owner.closed.is_set() or owner.failed.is_set() or retired.is_set()
                                or reader.at_eof() or reader.exception() is not None or writer.is_closing()):
                            raise _SessionError(-8, 'Clipboard session no longer active')
                        side = source.split
                        if source.split_control and (not side or not side.bound.is_set()
                                                     or side.finished.is_set() or side.blocked):
                            raise _SessionError(-8, 'Clipboard input no longer active')

                    operation = pc_clipboard.serve(self.data, writer, receive, send, authorize,
                                                   check_active=check_active, authorize_styled=authorize_styled)
                else:
                    operation = file_transfer.serve(self.data, reader, writer, receive, send, authorize,
                                                    check_active=check_active, codec=auth['codec'],
                                                    scope=ticket.scope, writable=ticket.writable)
                transfer = True
                self._release_transfers += 1
                if self._release_desktop is not None:
                    self._release_desktop.clear()
                tasks = [loop.create_task(operation),
                         loop.create_task(self._revocation(cert, None, lambda: check_active(refresh=True), lease=lease))]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
                writer.close()
                await _timed(writer.wait_closed(), 2)
                return
            mobile_60 = version4 and not pc and alpn == MOBILE_60_ALPN
            regions = mobile_60 or (version4 and not pc and alpn == MOBILE_REGIONS_ALPN)
            spatial = version3 and (regions or alpn in (SPATIAL_ALPN, MOBILE_EDIT_ALPN))
            configuration = None
            timing = False
            if version2:
                if hints:
                    device_profiles.warm_up()
                request = await _timed(self._read(reader), IO_TIMEOUT)
                client_kind = request.pop('device_kind', None) if hints else None
                if version4:
                    timing = 'timing' in request
                    if timing and (pc or request.pop('timing') != 'ping-v1'):
                        raise ProtocolError('Unsupported channel timing')
                    dict_tiles = 'tile_codec' in request
                    if ((pc and pc_tiles != dict_tiles) or
                            (dict_tiles and request.pop('tile_codec') != 'dict-v1')):
                        raise ProtocolError('Unknown split tile codec')
                    request, split_control = _split_config(request)
                configuration = _view_config(request, version3, spatial=spatial)
                if self.login_only:
                    self.login_config(configuration, split_control)
            owner = None
            if (self.display_release_timeout and version3 and configuration['role'] == 'display'
                    and configuration['display'] and (not pc or access.view)):
                # Only a previously verified identity can wait for its own
                # session, regardless of IP. No wait on controller or file paths.
                owner = (pc, cert if pc else cert.fingerprint(hashes.SHA256()))
                if not await self._wait_display_release(owner, reader, writer):
                    return
            if pc or version2:
                # Recheck grants after the config and any release wait, while
                # still on the loop that claims the slot without yielding.
                try:
                    if pc:
                        lease.check(refresh=True)
                    else:
                        self._authorize(cert)
                except PermissionError as exc:
                    raise _SessionError(-4, 'Authorization revoked') from exc
            if pc:
                if visit and (configuration['role'] != 'display' or not configuration['display']):
                    raise _SessionError(-2, 'Temporary access requires a primary desktop')
                if not (access.control if configuration['role'] == 'controller' else access.view):
                    raise _SessionError(-2, 'Permission not granted')
                if version4:
                    split_control = split_control and access.control
                if not access.control or visit or not self.allow_remote_resize or split_control is False:
                    configuration['adapt'] = False
                    configuration.pop('display_target', None)
            # The old Android PC parser accepts exactly type/code/reason and
            # knows no disconnect. A signed label may only suppress this
            # extension. It never establishes identity or confers authority.
            release_capable = pc and not visit and not selected_visit_name and auth['name'] != 'Handy Android'
            conflict = None
            with self._claim_lock:
                current_visit = self.pc_pairs.visit()
                if visit and (current_visit is not visit or visit.claimed or self._collaborators):
                    raise _SessionError(-4, 'Temporary desktop unavailable')
                if self._active or (not version3 and self._collaborators):
                    raise _SessionError(-3, 'Office session already active')
                if current_visit and not visit:
                    conflict = dict(type='error', code=-3, reason='temporary_access')
                elif (pc and version3 and self._viewer is not None and configuration['role'] == 'display'
                        and configuration['display']):
                    conflict = self._desktop_conflict(
                        lease, release_capable and access.control and split_control is not False)
                elif version3:
                    role = configuration['role']
                    if (role == 'display' and self._viewer is not None) or (role == 'controller' and
                            sum(value == 'controller' for value in self._collaborators.values()) >= 3):
                        raise _SessionError(-3, 'Office role already active')
                    self._collaborators[claim] = role
                    if self._release_desktop is not None:
                        self._release_desktop.clear()
                    if role == 'display':
                        self._viewer = claim
                        if visit:
                            visit.claimed = True
                        if owner is not None:
                            self._viewer_release = (owner, loop, threading.Event())
                        if pc:
                            self.pc_viewer = (cert, claim, writer.get_extra_info('peername')[0].removeprefix('::ffff:'),
                                              access.clipboard and split_control is not False)
                else:
                    self._active = claim
                claimed = conflict is None
            if conflict is not None:
                await self._terminal(writer, lock, conflict)
                return
            self._log('session_authorized')
            self._log('startup_auth elapsed_ms='+str(max(0,int((time.monotonic()-connection_started)*1000))))
            self._log('codec_negotiated codec=' + (auth['codec'] if adaptive else 'png-tiles'))
            stage = 'capture'
            controller = version3 and configuration['role'] == 'controller'
            if version2:
                if self.login_only:
                    display = self.login_surface(cert, lease)
                else:
                    display = None if controller else self.display_factory(self.data)
                view = _ViewSession(configuration, display)
                view.split_control = split_control
                if pc:
                    # UI hints apply only to PC clients. Each sensitive operation
                    # still runs its own authorization and revocation checks.
                    view.pc_lease = lease
                    view.selected_visit_name = selected_visit_name
                    if not controller and self.pc_input_totals is None and not self.login_only:
                        view.pc_input_status = self.pc_input_status = DesktopInputStatus(access.control, split_control)
                    features = []
                    if access.control and split_control is not False:
                        features.append('input')
                        if version4:
                            features.append('input-v1')
                    if access.files:
                        features.extend(('files-v2',) if selected_visit_name else ('files-v1', 'files-v2'))
                    if not controller:
                        if (release_capable and self.display_release_timeout and configuration['display']
                                and access.control and split_control is not False):
                            features.append(DESKTOP_END)
                        features.append('reconfigure')
                        if access.control and not visit and self.allow_remote_resize and split_control is not False:
                            features.extend(['display-mode', 'viewport'])
                        features.append('h264')
                        endpoint = self._mic_endpoint
                        if (endpoint is not None and self.allow_microphone and not self.login_only
                                and version4 and split_control and configuration['display']
                                and access.view and access.control and not visit and not selected_visit_name
                                and not self.pc_pairs.temporary_guest and endpoint.available):
                            view.mic_endpoint = endpoint
                            features.append(pc_pairing.MICROPHONE)
                        if access.clipboard and split_control is not False:
                            features.extend(['clipboard-v1', 'clipboard-text-read-v1'])
                            if access.view and access.control and access.files:
                                features.append('clipboard-runs-v1')
                                self._pc_clipboard_view = view
                                if (split_control and configuration['display'] and not visit and not selected_visit_name
                                        and not self.pc_pairs.temporary_guest and self.allow_input_clipboard
                                        and self._input_clipboard_enabled):
                                    features.append('clipboard-input-v1')
                                    if self._sync_board is not None and version4:
                                        features.append(pc_pairing.CLIPBOARD_SYNC)
                    view.pc_ready = dict(platform='windows', capabilities=features)
                if self.login_only:
                    view.pc_ready['capabilities'] = self.login_features(view.pc_ready.get('capabilities', ()))
                if (pc or mobile_pause) and version3 and not controller and configuration['display']:
                    view.pc_ready.setdefault('capabilities', []).append(DISPLAY_PAUSE)
                    view.pause = _DisplayPause(partial(lease.check, refresh=True) if pc
                                               else partial(self._authorize, cert))
                    if not visit and not self.login_only:
                        self._offer_restart(view, cert, closing, claim)
                if hints:
                    view.pc_ready['device_kind'] = device_profiles.local_kind()
                    if self.remember_device_hints and not visit and isinstance(client_kind, str):
                        identity = 'pc:' + cert.hex() if pc else 'mobile:' + cert.fingerprint(hashes.SHA256()).hex()
                        device_profiles.remember(self.data, identity, client_kind, background=True)
                view.spatial = spatial
                view.mobile_60 = mobile_60
                if timing:
                    view.round_trip = _RoundTrip(tls_elapsed, proof_elapsed)
                view.claim = claim
                if version3:
                    from windows.office_budget import MediaBudget
                    view.budget = MediaBudget(configuration['rate_kbps'])
                    self._log_config(configuration)
            else:
                capture = self.capture_factory()
            if (not pc or access.control) and split_control is not False:
                factory = self.input_factory
                if self.login_only:
                    factory = partial(view.display.owner, claim)
                elif version3:
                    factory = partial(self._input_owner, claim, smooth=controller, pc=pc,
                                      status=view.pc_input_status)
                if (pc or version4) and version3 and not controller:
                    view.interaction = _InteractionPacer(pc_motion=pc and version4 and dict_tiles)
                worker = _InputWorker(factory, lease=lease, interaction=view.interaction if view else None,
                                      reviewing=self.file_grants.reviewing)
                worker.display_pause = view.pause if view else None
                self._control_workers.add(worker)
            if split_control:
                split = view.split = _SplitSession(cert, view, ready, worker)
                self._split_sessions[nonce] = split
            elif version3 and not version4 and not pc:
                mobile_session = nonce
                self._mobile_sessions[nonce] = (cert, ready, worker)
            if view is not None:
                view.worker = worker
            if not controller:
                # Older Android canvases require an atomic reset after a visual.
                # PC and negotiated v4 mobile canvases track exact tile debt.
                encoder = _EncoderWorker(adaptive=adaptive, max_fps=self.fps, pc_tiles=pc and version3,
                                         mobile_tiles=version4 and not pc, dict_tiles=version4 and dict_tiles,
                                         regions=regions, mobile_60=mobile_60)
            stage = 'session'
            if not visit:
                self._name_sessions[claim] = ((cert, address), ready, closing)
            media = (self._controller_frames(writer,lock,closing,ready,view) if controller else
                     self._frames_v2(writer, lock, encoder, closing, ready, view) if view else
                     self._frames(writer, lock, capture, encoder, closing, ready))
            tasks = [loop.create_task(_at('input', self._inputs(reader, worker, ready, last_seen, encoder, view))),
                     loop.create_task(_at('frame', media)),
                     loop.create_task(_at('authorization', self._revocation(cert, worker, lease=lease))),
                     loop.create_task(_at('heartbeat', self._heartbeat(writer, lock, ready, last_seen,
                         view.round_trip if view and not split_control else None, view.pause if view else None)))]
            if split is not None:
                tasks.append(loop.create_task(_at('split_input', split.lifecycle())))
            if version3 and not controller and self._viewer_release is not None:
                active_desktop = self._release_desktop = desktop_release.Desktop(
                    view, reader, closing, self._viewer_release[2], compatible=release_capable)
                if release_capable:
                    tasks.append(loop.create_task(active_desktop.requested.wait()))
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if active_desktop is not None and active_desktop.requested.is_set():
                notified = await self._terminal(writer, lock, active_desktop.disconnect(), tasks)
                if split is not None:
                    try:
                        await _timed(split.finished.wait(), 1.2)
                    except asyncio.TimeoutError:
                        pass
                return
            for task in done:
                task.result()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            phase = None
            if isinstance(exc, _StageFailure):
                phase = exc.phase
                stage, exc = exc.stage, exc.error
            code = exc.code if isinstance(exc, _SessionError) else (-5 if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) else -1)
            message = exc.message if isinstance(exc, _SessionError) else ('Connection timed out' if code == -5 else 'Invalid office request')
            error = exc.__cause__ if isinstance(exc, _SessionError) and exc.__cause__ is not None else exc
            self._log(('session_rejected' if not claimed else 'session_failed') +
                      ' stage=' + stage + ' code=' + str(code) + ' class=' + _error_class(error) +
                      (' phase=' + phase if phase else ''))
            # A blocked frame drain may own the write lock. Stop production and
            # release input before trying to send an error on that same stream.
            closing.set()
            if capture is not None:
                capture.close()
            if encoder is not None:
                encoder.close()
            if worker is not None:
                worker.close()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if writer is not None:
                try:
                    await _timed(self._write(writer, lock, b'J', {'type': 'error', 'code': code, 'message': message}), .2)
                    # Give TLS a bounded close-notify flush before aborting. Input and
                    # capture were stopped first, even when the peer never reads.
                    writer.close()
                    await _timed(writer.wait_closed(), .2)
                except (Exception, asyncio.CancelledError):
                    pass
        finally:
            closing.set()
            if claimed and visit:
                self.pc_pairs.end_visit(visit)
            if self._pc_clipboard_owner is claim:
                self._pc_clipboard_owner = None
            if transfer:
                self._release_transfers -= 1
            if active_desktop is not None and self._release_desktop is active_desktop:
                active_desktop.clear()
                self._release_desktop = None
            self._name_sessions.pop(claim, None)
            if split is not None:
                self._split_sessions.pop(nonce, None)
                self._mobile_sessions.pop(nonce, None)
                split.end()
            if mobile_session is not None:
                self._mobile_sessions.pop(mobile_session, None)
            if self.pc_viewer and self.pc_viewer[1] is claim:
                self.pc_viewer = None
                self._pc_clipboard_view = None
                if view is not None and view.pc_input_status is not None:
                    view.pc_input_status.closed = True
            if capture is not None:
                capture.close()
            if encoder is not None:
                encoder.close()
            if worker is not None:
                worker.close()
            self._control_workers.discard(worker)

            def release_claim():
                # This may run on the input thread after its event loop is gone.
                with self._claim_lock:
                    if self._active is claim:
                        self._active = False
                    self._collaborators.pop(claim,None)
                    if self._viewer is claim:
                        self._viewer = None
                        self._viewer_mode = None
                        if self._viewer_release is not None:
                            self._viewer_release[2].set()
                            self._viewer_release = None

            try:
                if view is not None:
                    await view.close()
            except Exception as exc:
                self._log('display_restore_failed class=' + _error_class(exc))
            finally:
                # OfficeDisplayLease retains its own restore on cancellation.
                # Do not strand the owner if stop arrived during that restore.
                if worker is not None:
                    worker.close(release_claim)
                elif claimed:
                    release_claim()
                await self._close_transport(writer, raw, tasks, notified)
                if claimed:
                    self._log('session_closed')

    def _offer_restart(self, view, cert, closing, owner):
        """Only a normal, authorized display can request the local countdown."""
        restart = self.restart
        if restart is None or self.pc_pairs.temporary_guest or not restart.available():
            return
        lease = view.pc_lease
        if (view.split_control is False or view.selected_visit_name or
                (lease and not (lease.access.view and lease.access.control))):
            return

        def current():
            worker = view.worker
            if (self.restart is not restart or closing.is_set() or self._stopping or
                    self._viewer is not owner or self.pc_pairs.has_visit() or self.reviewing_files()
                    or self._release_transfers or not view.config['display'] or not view.first_ack
                    or not worker or worker.failed.is_set() or worker.closed.is_set() or worker.retired.is_set()
                    or (view.pause and view.pause.blocked)
                    or (view.split and (not view.split.bound.is_set() or view.split.finished.is_set()
                                         or view.split.blocked))):
                return False
            if lease:
                lease.check(refresh=True)
            else:
                self._authorize(cert)
            return not closing.is_set() and self._viewer is owner

        issued = False

        def request_once():
            nonlocal issued
            if issued:
                return False
            issued = True
            if view.split is not None and view.first_packet and not view.first_ack:
                # Two TLS streams can deliver a button tap before its display ACK.
                # Don't block the input reader or start the timer without that ACK.
                generation, expires = view.generation, time.monotonic() + 1

                def after_ack():
                    if generation == view.generation and time.monotonic() <= expires:
                        restart.request(current)

                view.restart_on_ack = after_ack
                return False
            return restart.request(current)

        view.pc_ready.setdefault('capabilities', []).append(unattended.RESTART)
        view.restart_request = request_once

    async def _inputs(self, reader, worker, ready, last_seen, encoder=None, view=None, *, side=False):
        from windows.office_input import validate_input
        times = deque()
        while True:
            try:
                value = await self._read(reader)
            except asyncio.IncompleteReadError as exc:
                # This loop runs only after admission. EOF precisely between
                # packets ends the stream, and the owner releases all inputs.
                if exc.partial or exc.expected != 4:
                    raise
                self._log('split_input_closed' if side else 'session_peer_closed')
                return
            if view is not None and view.pc_lease is not None and view.pc_lease.cancelled.is_set():
                raise _StageFailure('authorization', _SessionError(-4, 'Authorization revoked'))
            if value.get('type') == 'desktop_end_support':
                if (side or view is None or view.desktop_end_confirmed is not False
                        or set(value) != {'type'}):
                    raise ProtocolError('Unexpected desktop end confirmation')
                view.desktop_end_confirmed = True
                continue  # Never an input, heartbeat or frame acknowledgment.
            paste = value.get('type') == 'clipboard_write'
            pong = value.get('type') == 'pong'
            ack = value.get('type') == 'ack'
            config = value.get('type') == 'config'
            video_error = value.get('type') == 'video_error'
            pause = value.get('type') == 'display_pause'
            display_pause = view.pause if view is not None else None
            if side and (config or ack or video_error):
                raise ProtocolError('Unexpected media event on input channel')
            restart = value.get('type') == 'restart'
            if restart:
                if (not unattended.restart_message(value) or view is None or not view.restart_request
                        or self.login_only or side != (view.split is not None)):
                    raise ProtocolError('Unavailable desktop action')
            elif paste:
                if not side or view is None or view.split is None or view.split.input_clipboard is None:
                    raise ProtocolError('Clipboard write requires a paired input channel')
            elif pause:
                if (side or display_pause is None or set(value) != {'type', 'paused'}
                        or type(value['paused']) is not bool):
                    raise ProtocolError('Invalid display pause')
            elif pong:
                if (view and view.round_trip is not None and side == view.split_control
                        and set(value) == {'type','probe'}):
                    view.round_trip.received(value['probe'])
                elif side and set(value) == {'type', 'fence'}:
                    stamp = value['fence']
                    if not isinstance(stamp, str) or not re.fullmatch(
                            r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', stamp):
                        raise ProtocolError('Invalid input confirmation')
                    view.split.confirm(stamp)
                elif set(value) != {'type'}:
                    raise ProtocolError('Invalid heartbeat response')
            elif ack:
                if (set(value) != {'type', 'sequence'} or type(value['sequence']) is not int
                        or not 0 <= value['sequence'] <= 0xffffffff
                        or encoder is None or encoder.policy is None):
                    raise _StageFailure('ack', ProtocolError('Invalid acknowledgment'))
            elif config:
                if view is None:
                    raise ProtocolError('View configuration requires v2')
                if view.split_control is not None:
                    value, _ = _split_config(value, view.split_control)
                value = _view_config(value,view.version3,view.config.get('role'),view.spatial)
                if self.login_only:
                    self.login_config(value, view.split_control)
                if (worker is None or isinstance(view.pc_lease, pc_pairing.TemporaryDesktop)
                        or (view.pc_lease is not None and not self.allow_remote_resize)):
                    value['adapt'] = False
                    value.pop('display_target', None)
            elif video_error:
                if view is None or set(value) != {'type'}:
                    raise ProtocolError('Invalid video fallback')
            else:
                value = validate_collaboration_input(value) if view is not None and view.version3 else validate_input(value)
                if value['type'] == 'move_abs' and view is None:
                    raise ProtocolError('Absolute pointer requires v2')
            now = time.monotonic()
            while times and times[0] <= now - 1:
                times.popleft()
            if len(times) >= 500:
                raise _SessionError(-1, 'Input rate exceeded')
            times.append(now)
            if paste:
                await view.split.input_clipboard.submit(value)
                last_seen[0] = now
                continue
            if pause:
                if value['paused']:
                    view.restart_on_ack = None
                display_pause.request(view, value['paused'])
                last_seen[0] = now
                continue
            if config:
                if display_pause is not None and display_pause.blocked and not value['display']:
                    raise ProtocolError('Inactive desktop cannot switch to controller')
                old = view.config
                if (not value['display'] and self._release_desktop is not None
                        and self._release_desktop.view is view):
                    self._release_desktop.clear()
                if worker is not None and any(old.get(k) != value.get(k) for k in ('width','height','display','adapt','display_target')):
                    worker.apply({'type':'stop'})
                view.update(value)
                if view.version3:
                    view.budget.configure(value['rate_kbps'])
                    view.status_dirty = True
                    self._log_config(value)
                last_seen[0] = now
                continue
            if video_error:
                if display_pause is not None and display_pause.blocked and display_pause.replacement is None:
                    continue
                if view.version3 and encoder is not None:
                    # Keep pong/input reads independent of CPU encoder work.
                    # The media owner applies this command on its next pass.
                    view.video_error = True
                    view.generation += 1
                    if display_pause is not None and display_pause.blocked:
                        view.retire_canvas()
                fallback = dict(view.config,video=False)
                fallback.pop('video_scale', None)
                view.update(fallback)
                if view.version3:
                    view.status_dirty = True
                last_seen[0] = now
                continue
            if ack:
                if not ready.is_set() or not encoder.policy.ack(value['sequence']):
                    raise _StageFailure('ack', ProtocolError('Unknown acknowledgment'))
                if display_pause is not None and not display_pause.presented(value['sequence']):
                    continue
                if view is not None:
                    view.delivery_changed.set()
                    if view.split is not None:
                        view.split.presented(value['sequence'])
                if view is not None and view.pc_lease is not None and self.pc_input_totals is not None:
                    self.pc_input_totals.acknowledged(value['sequence'])
                if view is not None and view.first_packet and not view.first_ack:
                    view.first_ack=True
                    if view.restart_on_ack:
                        once, view.restart_on_ack = view.restart_on_ack, None
                        once()
                    self._log('startup_first_render first_render_ack_ms='+str(max(0,int((now-view.started)*1000))))
                last_seen[0] = now
                continue
            if pong:
                last_seen[0] = now
                continue
            if value['type'] == 'stop':
                return
            if not ready.is_set():
                raise ProtocolError('Input before initial frame')
            if worker is None or (view is not None and view.split_control is not None and not side):
                raise _SessionError(-2, 'Input not granted')
            if display_pause is not None and display_pause.blocked:
                continue
            last_seen[0] = now
            if restart:
                # A rejected request is never replayed after a reconnect or pause.
                if not self.reviewing_files() and not (side and view.split.blocked):
                    view.restart_request()
                continue
            if view is not None and view.pc_input_status is not None:
                view.pc_input_status.received(value['type'])
            if self.reviewing_files() or (side and view.split.blocked):
                continue
            if self.login_only:
                self.login_input(value)
            worker.apply(value)
            if self.pc_input_totals is not None and view is not None and view.pc_lease is not None:
                self.pc_input_totals.queued(value['type'])

    def _input_owner(self, claim, *, smooth=False, pc=False, status=None):
        with self._claim_lock:
            if self._shared_input is None:
                self._shared_input = SharedInputArbiter(self.input_factory())
            return self._shared_input.owner(claim, smooth=smooth, pc=pc,
                                            observe=status.observe if status is not None else None)

    def _log_config(self, config):
        self._log('view_config role=' + config['role'] + ' strategy=' + config['strategy'] +
                  ' rate_kbps=' + str(config['rate_kbps']) + ' width=' + str(config['width']) +
                  ' height=' + str(config['height']) + ' display=' + str(int(config['display'])) +
                  ' adapt=' + str(int(config['adapt'])) + ' video=' + str(int(config['video'])) +
                  ' video_scale=' + config.get('video_scale', 'native'))

    async def _heartbeat(self, writer, lock, ready, last_seen, timing=None, pause=None):
        await ready.wait()
        last_seen[0] = time.monotonic()
        pending = None
        # Two independent probes before a large preview completes let v4
        # pace its first lossless repair. Never accelerate legacy heartbeats.
        initial = 2 if timing is not None else 0
        try:
            while True:
                paused = pause is not None and pause.paused
                interval = PAUSED_HEARTBEAT_INTERVAL if paused else HEARTBEAT_INTERVAL
                await asyncio.sleep(min(.125, interval) if initial else interval)
                if initial:
                    initial -= 1
                if pending is not None and pending.done():
                    await pending
                    pending = None
                timeout = PAUSED_PEER_TIMEOUT if paused else PEER_TIMEOUT
                if time.monotonic()-last_seen[0] >= timeout:
                    raise _SessionError(-7, 'Office peer heartbeat timed out')
                if pending is None:
                    # Queue one ping at the next packet boundary. Skipping every
                    # busy lock starves pongs during multi-packet PNG refreshes.
                    # Keep checking the lease even if the writer is stuck.
                    if timing is None:
                        pending = asyncio.create_task(self._write(writer, lock, b'J', {'type':'ping'}))
                    else:
                        msg, mark = timing.next()
                        pending = asyncio.create_task(self._write(writer, lock, b'J', msg, queued=mark))
        finally:
            if pending is not None:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    async def _frames(self, writer, lock, capture, encoder, closing, ready):
        last_sent = time.monotonic()
        first = True
        while not closing.is_set():
            start = time.monotonic()
            policy = encoder.policy
            if policy is not None:
                try:
                    allowed = policy.can_capture(start)
                except TimeoutError as exc:
                    raise _StageFailure('ack', exc) from None
                if not allowed:
                    # No capture requests or historic image queue while the UI
                    # is behind. Resume by capturing the newest desktop only.
                    await asyncio.sleep(.01)
                    continue
            image, cursor = await _at('capture', _timed(capture.read(), IO_TIMEOUT))
            frames = await _at('encode', encoder.encode(image, cursor))
            if policy is None:
                frames = [(b'F', frame) for frame in frames]
            if first:
                await _at('send', self._write(writer, lock, b'J', {'type': 'ready', 'width': image.width, 'height': image.height,
                                                     'fps_limit': 60, 'tile': 64, 'codec': 'adaptive-v1' if policy else 'png-tiles'}))
            total_bytes = sum(len(frame) + 5 for _, frame in frames)
            send_start = time.monotonic()
            for index, (kind, frame) in enumerate(frames):
                # Peer can receive the last packet before our drain resumes.
                # Mark readiness after queueing it, so its first input is legal.
                queued = None
                if index == len(frames) - 1:
                    sequence = struct.unpack_from('!I', frame, 2)[0]
                    def queued():
                        if policy is not None:
                            policy.sent(sequence, total_bytes)
                        if first:
                            ready.set()
                await _at('first_frame' if first else 'streaming',
                          self._write(writer, lock, kind, frame, queued=queued))
            if frames and policy is not None:
                policy.drained(total_bytes, time.monotonic() - send_start)
            if first:
                first = False
                ready.set()
            if frames:
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= 1:
                await self._write(writer, lock, b'J', {'type': 'keepalive'})
                last_sent = time.monotonic()
            fps = policy.settings()[0] if policy is not None else self.fps
            await asyncio.sleep(max(0, 1 / fps - (time.monotonic() - start)))

    async def _display_pause(self, writer, lock, encoder, ready, view):
        pause = view.pause
        if pause.pending is None:
            # Heartbeat, authorization and the optional input channel have
            # independent tasks. Do no media work until the reader wakes us.
            view.delivery_changed.clear()
            await view.delivery_changed.wait()
            return
        if pause.pending and not pause.paused:
            if view.capture is not None:
                view.capture.close()
                view.capture = None
            encoder.policy.reset_delivery()
            await encoder.refresh(pause.last_sequence)
            if pause.released is not None:
                await _timed(asyncio.wrap_future(pause.released), IO_TIMEOUT)
                pause.released = None
            view.frame_times.clear()
            view.status_dirty = True
        # A grant can disappear during the previous send or worker release,
        # before the periodic watchdog's next check.
        try:
            pause.authorize()
        except PermissionError as exc:
            raise _StageFailure('authorization', _SessionError(-4, 'Authorization revoked')) from exc

        def confirmed():
            # The reader may get the next request before drain() completes.
            pause.paused, pause.pending = pause.pending, None
            if pause.paused:
                ready.set()  # A pause may have arrived before the initial picture.

        await self._write(writer, lock, b'J', dict(type='display_paused', paused=pause.pending),
                          queued=confirmed)

    async def _frames_v2(self, writer, lock, encoder, closing, ready, view):
        announced = False
        applied_stream = None
        cadence = _FrameCadence() if view.mobile_60 or encoder.pc_cadence else None
        encoder.interaction = view.interaction
        encoder.budget = view.budget
        view.feedback = encoder.policy
        pause = view.pause
        last_sent = time.monotonic()
        while not closing.is_set():
            # A completed write no longer needs its pixels or packet bodies.
            # A switch to controller-only mode may never read another frame.
            image = cursor = frames = body = None
            if pause is not None and (pause.paused or pause.pending is not None):
                # This task alone owns the capture, encoder and media stream.
                # The acknowledgement therefore follows all earlier packets.
                if view.interaction is not None:
                    view.interaction.reset()
                await self._display_pause(writer, lock, encoder, ready, view)
                continue
            started = time.perf_counter()
            view.sampling_fps=encoder.policy.settings()[0]
            config = dict(view.config)
            generation = view.generation
            if view.applied != generation:
                if view.interaction is not None:
                    view.interaction.reset()
                # A strategy/rate edit must not drop unacknowledged pictures,
                # re-apply the monitor mode, or send another startup JPEG.
                stream = {key: value for key,value in config.items() if key not in ('strategy','rate_kbps')}
                stream['decode_failed'] = view.video_error
                reassert = view.version3 and stream == applied_stream
                if reassert and view.last_stream_change <= view.applied:
                    await encoder.configure_strategy(config['strategy'],config['rate_kbps'],
                                                     config.get('video_scale') == 'compact')
                    view.applied = generation
                    view.status_dirty = True
                    continue
                display_started=time.monotonic()
                if not announced:
                    initial = await _at('display',view.display.configure(config['width'],config['height'],enabled=False))
                    # This is provisional geometry; state carries the actual
                    # configured mode. A large original desktop must not stop
                    # a supported smaller session mode from being selected.
                    initial_width = max(1,min(4096,initial['width']))
                    initial_height = max(1,min(4096,initial['height'],8847360//initial_width))
                    await self._write(writer, lock, b'J', {'type':'ready','width':initial_width,'height':initial_height,
                        'fps_limit':60,'tile':64,'codec':('adaptive-v4' if view.split_control is not None else
                                                         'adaptive-v3' if view.version3 else 'adaptive-v2'),
                        **view.pc_ready}, queued=view.announced)
                    announced = True
                options = {'enabled': config['display'] and config['adapt']}
                if config.get('display_target') == 'viewport':
                    options['match_viewport'] = True
                # Every new state retires the current canvas, even a decoder
                # fallback at the same resolution. Release this owner's held
                # buttons before any asynchronous display change can take effect.
                # V4 waits for the new frame and an ordered input confirmation.
                if view.first_packet:
                    if view.split is not None:
                        view.split.retire_geometry()
                    elif view.worker is not None:
                        view.worker.invalidate_input()
                # Never reapply a monitor lease for a coalesced round trip.
                if reassert:
                    mode = view.mode
                else:
                    mode = await _at('display', view.display.configure(config['width'], config['height'], **options))
                if not view.first_packet:
                    self._log('startup_display elapsed_ms='+str(max(0,int((time.monotonic()-display_started)*1000))))
                width, height = mode['width'], mode['height']
                if (type(width) is not int or type(height) is not int or not 1 <= width <= 4096
                        or not 1 <= height <= 4096 or width*height > 8847360):
                    raise ProtocolError('Unsupported desktop size')
                if view.version3:
                    await encoder.configure_strategy(config['strategy'],config['rate_kbps'],config.get('video_scale') == 'compact')
                    view.sampling_fps=encoder.policy.settings()[0]
                if view.version3:
                    await encoder.configure_video(config['video'] and config['display'],decode_failed=view.video_error)
                else:
                    await encoder.configure_video(config['video'] and config['display'])
                await encoder.refresh()
                encoder.policy.reset_delivery()
                if not config['display']:
                    if view.capture is not None:
                        view.capture.close()
                        view.capture = None
                reason = mode.get('reason')
                if not view.version3:
                    if reason in ('exact_mode','nearest_mode'):
                        reason = 'adapted' if mode.get('adapted') else 'unchanged'
                    elif reason == 'exact_rejected':
                        reason = 'no_matching_mode'
                view.mode = dict(width=width,height=height,adapted=bool(mode.get('adapted')),
                                 reason=reason if reason in DISPLAY_REASONS else 'display_unavailable')
                if view.version3:
                    self._viewer_mode = dict(view.mode)
                    self._log('display_result width=' + str(width) + ' height=' + str(height) +
                              ' reason=' + view.mode['reason'])
                def state_queued():
                    if pause is not None:
                        pause.displaying = config['display']
                    if not config['display']:
                        ready.set()

                await self._write(writer, lock, b'J', {'type':'state','width':width,'height':height,
                    'display':config['display'],'adapted':bool(mode.get('adapted')),
                    'reason':view.mode['reason']},
                    queued=state_queued)
                if view.split is not None and not config['display'] and not view.config['display']:
                    view.split.request_paused_confirmation()
                view.applied = generation
                applied_stream = stream
                last_sent = time.monotonic()
                if view.generation != generation or (pause is not None and pause.pending is not None):
                    continue
            if not config['display']:
                if view.version3:
                    view.codec = 'control'
                    view.reason = 'office'
                    await self._status(writer,lock,view)
                if time.monotonic()-last_sent >= 1:
                    await self._write(writer, lock, b'J', {'type':'keepalive'})
                    last_sent = time.monotonic()
                await asyncio.sleep(.05)
                continue
            try:
                view.delivery_changed.clear()
                video = view.split_control is not None and view.codec == 'h264' and config.get('video')
                if view.split_control is not None and view.round_trip is not None:
                    allowed = encoder.policy.can_capture(video=video, route_ms=view.round_trip.pacing_ms(),
                                                         measuring=True)
                else:
                    allowed = encoder.policy.can_capture(video=True) if video else encoder.policy.can_capture()
            except TimeoutError as exc:
                raise _StageFailure('ack',exc) from None
            # Resume has exactly one independently decodable picture in
            # flight. A cursor receipt must never substitute for its ACK.
            # Keep checking the normal render deadline even in this state.
            if pause is not None and pause.replacement is not None:
                allowed = False
            if not allowed:
                if view.version3:
                    await self._status(writer,lock,view)
                try:
                    await _timed(view.delivery_changed.wait(), .05)
                except asyncio.TimeoutError:
                    pass  # Recheck the feedback timeout even without an ACK.
                continue
            if view.capture is None:
                view.capture = view.display.capture() if self.login_only else self.capture_factory()
            capture_started=time.monotonic()
            capture_clock=time.perf_counter()
            image, cursor = await _at('capture', _timed(view.capture.read(), IO_TIMEOUT))
            if pause is not None and pause.pending is True:
                continue
            capture_ms=max(0,int((time.perf_counter()-capture_clock)*1000))
            if (image.width,image.height) != (view.mode['width'],view.mode['height']):
                if view.interaction is not None:
                    view.interaction.reset()
                if (not 1 <= image.width <= 4096 or not 1 <= image.height <= 4096 or
                        image.width*image.height > 8847360):
                    raise ProtocolError('Unsupported desktop size')
                # A user can change the mode between config requests. Capture
                # is authoritative for current geometry; do not reapply or
                # restore a lease here and override that manual choice.
                if view.split is not None and view.first_packet:
                    view.split.retire_geometry()
                if pause is not None and pause.blocked:
                    view.retire_canvas()
                view.mode = dict(width=image.width,height=image.height,adapted=False,reason='user_changed')
                if view.version3:
                    self._viewer_mode = dict(view.mode)
                    view.status_dirty = True
                self._log('display_result width=' + str(image.width) + ' height=' + str(image.height) +
                          ' reason=user_changed')
                await self._write(writer,lock,b'J',dict(type='state',display=True,**view.mode))
            encoding = time.perf_counter()
            frames = await _at('encode', encoder.encode(image, cursor))
            if pause is not None and pause.pending is True:
                continue
            view.encode_ms = max(0,int((time.perf_counter()-encoding)*1000))
            total = sum(len(body)+5 for _,body in frames)
            sending = time.perf_counter()
            send_timing={'budget_wait':0.0,'drain':0.0}
            for index,(kind,body) in enumerate(frames):
                callback = None
                if index == len(frames)-1:
                    sequence = struct.unpack_from('!I',body,2)[0]
                    preview = (view.version3 and kind == b'V' and
                               (view.split_control is not None or encoder.last_snapshot.get('reason') == 'first_frame'))
                    def callback():
                        encoder.policy.sent(sequence,total,preview=preview,
                                            video=kind==b'H' and view.split_control is not None)
                        if pause is not None and view.last_stream_change <= generation:
                            pause.picture(sequence)
                        if view.split is not None and (pause is None or pause.pending is not True):
                            view.split.picture(sequence)
                        if (view.pc_lease is not None and self.pc_input_totals is not None and
                                any(k != b'F' or len(payload) > TILE_HEADER.size for k,payload in frames)):
                            self.pc_input_totals.picture(sequence, capture_started)
                        view.first_packet=True
                        ready.set()
                await _at('streaming' if ready.is_set() else 'first_frame',
                          self._write(writer,lock,kind,body,queued=callback,budget=view.budget,timing=send_timing))
                if view.version3:
                    view.media_bytes += len(body)
                    view.codec = {b'F':'png',b'V':'jpeg',b'H':'h264'}[kind]
                if pause is not None:
                    # A tile batch can cost minutes at low bit rates. End at
                    # a complete packet, retaining its wire sequence even if
                    # the last tile never went out and no ACK can be expected.
                    pause.last_sequence = struct.unpack_from('!I', body, 2)[0]
                    if pause.pending is True:
                        break
            if pause is not None and pause.pending is True:
                continue
            if frames:
                # Deliberate rate-budget sleep is not network congestion.
                encoder.policy.drained(total, send_timing['drain'], budget_wait=send_timing['budget_wait'])
                view.frames += 1
                view.frame_times.append(time.monotonic())
                view.capture_ms = capture_ms
                view.drain_ms = max(0,int(send_timing['drain']*1000))
                view.budget_wait_ms = max(0,int(send_timing['budget_wait']*1000))
                view.send_ms = max(0,int((time.perf_counter()-sending)*1000))
                if view.version3 and frames[0][0] == b'F' and total >= 65536:
                    encoder.policy.png_delivered(view.send_ms / 1000)
                if not view.first_frame_logged:
                    view.first_frame_logged=True
                    self._log('startup_first_frame capture_ms='+str(capture_ms)+' encode_ms='+str(view.encode_ms)+
                              ' send_ms='+str(view.send_ms)+' budget_wait_ms='+str(max(0,int(send_timing['budget_wait']*1000)))+
                              ' payload_bytes='+str(sum(len(body) for _,body in frames))+
                              ' auth_to_sent_ms='+str(max(0,int((time.monotonic()-view.started)*1000))))
                last_sent = time.monotonic()
            elif time.monotonic()-last_sent >= 1:
                await self._write(writer,lock,b'J',{'type':'keepalive'})
                last_sent = time.monotonic()
            fps = encoder.policy.settings()[0]
            if frames and view.round_trip is not None and kind in (b'F', b'H'):
                spacing = encoder.policy.startup_spacing(total, video=kind == b'H')
                if spacing:
                    fps = min(fps, 1 / spacing)
            # The PC only borrows the sampling clock during full-rate H1.
            # Keep its existing interaction pacing for tiles and idle work.
            precise = (cadence is not None and config['rate_kbps'] == 4096 and
                       (view.mobile_60 or (view.codec == 'h264' and config['video'] and
                                           config['strategy'] in ('auto', 'video') and
                                           image.width * image.height <= 1920 * 1080)))
            # Only the idle reduction below can be undone by scrolling.
            # Retain the adaptive, negotiated and startup limits above.
            wheel_fps = 0
            if precise:
                active_fps = fps
                view.sampling_fps = fps = cadence.sample(started, fps, bool(frames))
                if fps < active_fps:
                    wheel_fps = active_fps
            if view.version3:
                reason = encoder.last_snapshot.get('reason')
                view.reason = reason if reason in STATUS_REASONS else 'office'
                await self._status(writer,lock,view)
            if precise and fps >= 30 and encoder.policy.high_refresh_ready(video=view.codec == 'h264'):
                await encoder.wait_until(cadence.deadline(started, fps))
            elif (not frames and encoder.pc_cadence and view.codec == 'jpeg' and config['video']
                  and config['strategy'] in ('auto', 'video') and config['rate_kbps'] == 4096
                  and image.width * image.height <= 1920 * 1080 and encoder.policy.preview_pending()):
                await _wait_preview_ack(view.delivery_changed, encoder.policy, started, fps)
            elif view.interaction is not None:
                await view.interaction.wait(started, fps, self.fps, delivery=encoder.policy.delivery,
                                            wheel_fps=wheel_fps)
            else:
                await asyncio.sleep(max(0, 1/fps - (time.perf_counter()-started)))

    async def _status(self, writer, lock, view):
        config, mode = view.config, view.mode
        if mode is None:
            return
        with self._claim_lock:
            peers = max(1,min(4,len(self._collaborators)))
            shared = self._shared_input
        pointer_owner = shared.pointer_owner if shared is not None else None
        target = view.worker.target if view.worker is not None else None
        busy = target is not None and target.last_reason == 'pointer_busy'
        remote = config['role'] == 'display' and pointer_owner is not None and pointer_owner is not view.claim
        pending, ack_ms, constrained = view.feedback.delivery() if view.feedback else (0,0,False)
        reason = 'pointer_busy' if busy else view.reason
        signature = (view.codec,reason,config['strategy'],config['rate_kbps'],mode['width'],mode['height'],
                     mode['reason'],peers,remote,constrained)
        now = time.monotonic()
        while view.frame_times and view.frame_times[0] <= now-5:
            view.frame_times.popleft()
        if not view.status_dirty and signature == view.status_signature and now-view.status_at < 5:
            return
        value = dict(type='status',status_codec=view.codec,strategy=config['strategy'],rate_kbps=config['rate_kbps'],
                     width=mode['width'],height=mode['height'],fps=max(0,min(60,int(len(view.frame_times)/max(.001,min(5,now-view.started))))),
                     media_bytes=view.media_bytes,encode_ms=view.encode_ms,send_ms=view.send_ms,reason=reason,
                     display_reason=mode['reason'],role=config['role'],peers=peers,remote_cursor=bool(remote))
        await self._write(writer,lock,b'J',value)
        view.status_at, view.status_signature, view.status_dirty = now,signature,False
        self._log('session_status codec=' + view.codec + ' strategy=' + config['strategy'] +
                  ' rate_kbps=' + str(config['rate_kbps']) + ' role=' + config['role'] +
                  ' peers=' + str(peers) + ' media_bytes=' + str(view.media_bytes) +
                  ' fps=' + str(value['fps']) + ' encode_ms=' + str(view.encode_ms) +
                  ' sampling_fps=' + str(max(0,int(view.sampling_fps))) +
                  ' send_ms=' + str(view.send_ms) + ' reason=' + reason +
                  ' capture_ms=' + str(view.capture_ms) + ' drain_ms=' + str(view.drain_ms) +
                  ' budget_wait_ms=' + str(view.budget_wait_ms) + ' render_ack_ms=' + str(ack_ms) +
                  ' pending_bytes=' + str(pending) + ' constrained=' + str(int(constrained)))

    async def _controller_frames(self, writer, lock, closing, ready, view):
        reader = None
        try:
            if self._viewer_mode is None:
                reader = self.readonly_display_factory(self.data)
                mode = await _at('display',reader.configure(view.config['width'],view.config['height'],enabled=False))
            else:
                mode = self._viewer_mode
            width = max(1,min(4096,mode['width']))
            height = max(1,min(4096,mode['height'],8847360//width))
            await self._write(writer,lock,b'J',dict(type='ready',width=width,height=height,
                fps_limit=60,tile=64,codec='adaptive-v3',**view.pc_ready))
            fallback = dict(mode)
            was_viewer = self._viewer_mode is not None
            read_at = time.monotonic()
            while not closing.is_set():
                current = self._viewer_mode
                if current is None and (was_viewer or time.monotonic()-read_at >= 5):
                    if reader is None:
                        reader = self.readonly_display_factory(self.data)
                    fallback = await _at('display',reader.configure(view.config['width'],view.config['height'],enabled=False))
                    read_at = time.monotonic()
                was_viewer = current is not None
                mode = current or fallback
                if (type(mode['width']) is not int or type(mode['height']) is not int or
                        not 1 <= mode['width'] <= 4096 or not 1 <= mode['height'] <= 4096 or
                        mode['width']*mode['height'] > 8847360):
                    raise ProtocolError('Unsupported desktop size')
                reason = mode.get('reason')
                actual = dict(width=mode['width'],height=mode['height'],adapted=False,
                              reason=reason if reason in DISPLAY_REASONS else 'display_unavailable')
                if actual != view.mode or view.applied != view.generation:
                    view.mode = actual
                    await self._write(writer,lock,b'J',dict(type='state',display=False,**actual),queued=ready.set)
                    view.applied = view.generation
                    view.status_dirty = True
                await self._status(writer,lock,view)
                await asyncio.sleep(.05)
        finally:
            if reader is not None:
                await reader.close()

    async def _revocation(self, cert, worker, check=None, *, lease=None):
        while True:
            wait = min(1, max(0, lease.deadline - time.monotonic())) if isinstance(
                lease, pc_pairing.TemporaryDesktop) else 1
            await asyncio.sleep(wait)
            try:
                if lease is not None:
                    lease.check(refresh=True)
                if check is not None:
                    check()
                if lease is None:
                    self._authorize(cert)
            except PermissionError as exc:
                raise _SessionError(-4, 'Authorization revoked') from exc
            if worker is not None and worker.failed.is_set():
                raise _SessionError(-6, 'Input unavailable')
