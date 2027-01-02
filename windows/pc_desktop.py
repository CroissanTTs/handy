"""Windows LRO desktop. Decode every delta, publish only complete frames to Tk."""
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import io
from math import gcd
import os
import queue
import threading
import time
import weakref
import zlib

from PIL import Image

from windows import device_profiles, pc_keymap, pc_pairing, pc_picture
from windows.office_adaptive import VIDEO_HEADER
from windows.office_collaboration import validate_collaboration_input
from windows.office_delta import HEADER, COPY, PATCH, TILE, MAX_FRAME
from windows.office_input import validate_input
from windows.office_input_queue import LatestInputQueue
from windows.pc_client import (AccessRevoked, AuthorizationRequired, DesktopEnded, DesktopReplaced,
                               IdentityChanged, PeerError, ResumeBusy, SessionBusy, StreamLost, StreamWake,
                               STREAM_TIMEOUT)
from windows.pc_controls import fit
from windows.pc_ime import caret_hint


MEDIA_PONG_INTERVAL = 3.0
INPUT_FENCE_TIMEOUT = 15.0
END_GRACE = .20
MEDIA_COMMANDS = frozenset(('ack', 'pong', 'video_error', 'stop', 'config', 'display_pause'))
RETIRE_DECODER = object()
_DEFERRED_PASTE = object()
_DEFERRED_RESTART = object()
LOGIN_FEATURES = frozenset(('login-v1', 'input', 'input-v1', 'display-pause-v1'))
LOGIN_INPUTS = frozenset(('key', 'button', 'move', 'move_abs', 'wheel', 'pointer_button', 'pointer_wheel'))
CONTROL_FEATURES = frozenset(('input', 'input-v1', 'display-mode', 'viewport', 'clipboard-v1', 'ime-caret-v1',
                              'clipboard-text-read-v1', 'clipboard-runs-v1', 'clipboard-input-v1',
                              pc_pairing.CLIPBOARD_SYNC, pc_pairing.MICROPHONE,
                              pc_keymap.EXTENDED_MAC, pc_keymap.REGIONAL_MAC))


def configuration(strategy='auto', adapt=False, rate=4096):
    return dict(type='config', width=1920, height=1080, display=True, adapt=adapt,
                video=strategy != 'office', strategy=strategy, rate_kbps=rate, role='display')


def _frame_fields(header, raw):
    """Apply the same geometry limits to prefixes and complete frames."""
    version, flags, seq, w, h, x, y, visible, *counts = header.unpack_from(raw)
    if (version != 1 or flags > 3 or visible > 1 or x >= w or y >= h
            or max(w, h) > 4096 or w * h > 8847360):
        return None
    return flags, seq, w, h, x, y, visible, counts


def rectangle(x, y, w, h, width, height):
    if not (w > 0 and h > 0 and x + w <= width and y + h <= height):
        raise PeerError('画面区域越界')
    return x, y, x + w, y + h


def pixels(raw, fmt, size):
    with Image.open(io.BytesIO(raw), formats=[fmt]) as image:
        if image.size != size:
            raise PeerError('图像尺寸异常')
        if image.mode == 'RGB':
            # convert('RGB') would duplicate the entire RGB preview. Retain
            # only the loaded pixels, without an ImageFile, file or metadata.
            image.load()
            try:
                return Image.Image()._new(image.im)
            except (AttributeError, TypeError, NotImplementedError):
                pass
        return image.convert('RGB')


_raw_decoder = getattr(Image.core, 'raw_decoder', None)


def _paste_rgb(canvas, box, raw):
    """Expand one validated, tightly packed RGB tile into an unpublished canvas."""
    if _raw_decoder is not None:
        try:
            unpack = _raw_decoder('RGB', 'RGB', 0, 1)
            unpack.setimage(canvas.im, box)
        except (AttributeError, TypeError, NotImplementedError):
            pass
        else:
            consumed, error = unpack.decode(raw)
            if consumed >= 0 or error:
                raise PeerError('压缩图块像素无效')
            return
    # Public Pillow fallback. The temporary tile never enters the cache.
    left, top, right, bottom = box
    canvas.paste(Image.frombytes('RGB', (right-left, bottom-top), raw), box)


def _rgb_buffer(size):
    """Private decoder storage. All pixels must be filled before publication."""
    # When available, allocate the same contiguous store Pillow's Tk bridge
    # otherwise copies into on the UI thread. Keep a public-API fallback.
    try:
        return Image.Image()._new(Image.core.new_block('RGB', size))
    except (AttributeError, TypeError, NotImplementedError, MemoryError):
        return Image.new('RGB', size, None)


def _rgb_canvas(size, plane):
    image = _rgb_buffer(size)
    image.frombytes(plane, 'raw', 'RGB', plane.line_size, 1)
    return image


def _scale_filter(image, size, text_detail):
    shrink = size[0] <= image.width and size[1] <= image.height
    return Image.Resampling.HAMMING if text_detail and shrink else Image.Resampling.BILINEAR


def scale_canvas(image, size, text_detail=False):
    """Resize the original RGB composite once. Never filter a 1:1 presentation."""
    if image.size == size:
        return image
    # Like bilinear, Hamming's kernel stops at one sample radius. Its
    # non-negative weights keep text edges crisp without bright/dark rings.
    return image.resize(size, _scale_filter(image, size, text_detail))


# One lazy worker shared by all sessions. Never queue frames or block a
# second desktop behind the first. Pillow releases the GIL while filtering.
_scale_gate = threading.Lock()
_scale_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='HandyScale')


def _preview_split(source, dest):
    """An integer source edge with identical floating-point sample positions."""
    step = dest // gcd(source, dest)
    if step & (step - 1):
        return None
    edge = (dest // (2 * step)) * step
    if edge * 3 < dest:
        return None
    return edge, edge * source // dest


def _scale_preview(image, size, text_detail):
    """Decoder only. Both halves read the full source, including filter halos."""
    w, h = size
    if (not 384_000 <= w*h <= 2_500_000 or w >= image.width or h >= image.height
            or (os.cpu_count() or 1) < 4):
        return scale_canvas(image, size, text_detail)
    split = _preview_split(image.height, h)
    if split is None or not _scale_gate.acquire(blocking=False):
        return scale_canvas(image, size, text_detail)
    try:
        row, source_row = split
        method = _scale_filter(image, size, text_detail)
        # Force any lazy Pillow input to load on its owner before sharing it.
        image.load()
        top = _scale_worker.submit(image.resize, (w, row), method, (0, 0, image.width, source_row))
        try:
            lower = image.resize((w, h-row), method, (0, source_row, image.width, image.height))
        finally:
            upper = top.result()
        result = _rgb_buffer(size)
        result.paste(upper, (0, 0))
        result.paste(lower, (0, row))
        return result
    except (RuntimeError, MemoryError, OSError, ValueError, TypeError):
        # A worker may be unavailable during shutdown or on a constrained host.
        pass
    finally:
        _scale_gate.release()
    return scale_canvas(image, size, text_detail)


def update_box(image, previous, size):
    """Bound a delta in display pixels, only if its exact base is visible."""
    delta = getattr(image, '_handy_delta', None)
    if previous is None or delta is None or delta[0]() is not previous:
        return None
    x0, y0, x1, y1 = delta[1]
    width, height = size
    if size != image.size:
        # Both RGB filters use a one-sample radius. Include a full sample
        # footprint on either side, also for reductions and rounded aspect fits.
        def span(lo, hi, source, dest):
            margin = 1 + (dest + source - 1) // source
            return (max(0, lo * dest // source - margin),
                    min(dest, (hi * dest + source - 1) // source + margin))
        x0, x1 = span(x0, x1, image.width, width)
        y0, y1 = span(y0, y1, image.height, height)
    if (x1-x0) * (y1-y0) * 3 > width * height:
        return None
    return x0, y0, x1, y1


def _resample_span(lo, hi, source, dest):
    """Use integer source boundaries with the full resize's sample centers."""
    step = dest // gcd(source, dest)
    # Exact binary ratios allow an integer offset. Otherwise keep the same
    # origin so floating-point rounding is identical to a full resample.
    start = 0 if step & (step-1) else lo // step * step
    end = (hi + step - 1) // step * step
    return start, end, start * source // dest, end * source // dest


def _scaled_delta(image, previous, scaled, size, text_detail):
    """Redraw a small edit over the exact previous preview, preserving that preview."""
    if (scaled is None or scaled.size != size or previous is None or previous.size != image.size
            or size[0] >= image.width or size[1] >= image.height):
        return None
    region = update_box(image, previous, size)
    if region is None:
        return None
    left, right, x0, x1 = _resample_span(region[0], region[2], image.width, size[0])
    top, bottom, y0, y1 = _resample_span(region[1], region[3], image.height, size[1])
    width, height = right-left, bottom-top
    if width * height * 3 > size[0] * size[1]:
        return None
    # Pass box to the filter instead of cropping: it needs adjacent source
    # pixels on both sides. A queued UI paint can still be reading scaled.
    method = Image.Resampling.HAMMING if text_detail else Image.Resampling.BILINEAR
    patch = image.resize((width, height), method, box=(x0, y0, x1, y1))
    result = scaled.copy()
    result.paste(patch, (left, top))
    return result


class VideoError(Exception):
    pass


class ReceiverFeatures:
    """Optional UI hints. The host still enforces its own permissions."""
    def __init__(self, ready=None, *, request_control=True):
        ready = ready or {}
        self._request_control = request_control
        self.platform = ready.get('platform', '')
        if not isinstance(self.platform, str) or len(self.platform) > 64:
            raise PeerError('接收端平台信息无效')
        features = ready.get('capabilities')
        if 'capabilities' in ready:
            if (not isinstance(features, list) or len(features) > 64
                    or any(not isinstance(name, str) or len(name) > 64 for name in features)):
                raise PeerError('接收端功能列表无效')
            self.features = frozenset(features)
        else:
            self.features = None
        # A sign-in offer must never fall back to an ordinary desktop.
        self.login = 'login-v1' in (self.features or ())
        if self.login and self.platform != 'windows':
            raise PeerError('当前版本不支持此设备的登录界面')
        self.split = ready.get('codec') == 'adaptive-v4'
        if self.split:
            if self.platform not in ('windows', 'macos'):
                raise PeerError('双通道桌面接收端不兼容')
            self.features = self.features or frozenset()
            if not {'input', 'input-v1'} <= self.features:
                self.features = self.features.difference(CONTROL_FEATURES)
        if self.login:
            # A contradictory ready must never enable restart or a side channel at sign-in.
            self.features = self.features.intersection(LOGIN_FEATURES)
        elif self.features and self.platform != 'windows':
            self.features = self.features.difference(('restart-v1',))
        if not self.split and self.features:
            self.features = self.features.difference((pc_pairing.MICROPHONE,))
        if self.features and pc_pairing.CLIPBOARD_SYNC in self.features:
            if ready.get('codec') != 'adaptive-v4' or not {'input', 'input-v1', 'clipboard-v1'} <= self.features:
                self.features = self.features.difference((pc_pairing.CLIPBOARD_SYNC,))
        limit = ready.get('fps_limit')
        self.fps_limit = limit if type(limit) is int and 0 < limit <= 240 else None

    def supports(self, name):
        if name == 'restart-v1':
            return (self.platform == 'windows' and not self.login and self.features is not None
                    and name in self.features and self.supports('input'))
        # A legacy v3 endpoint can omit the platform. Its pause and input
        # ordering is unknown even if a capability string is present.
        if name in ('display-pause-v1', 'desktop-end-v1') and self.platform not in ('windows', 'macos'):
            return False
        if not self._request_control and name in CONTROL_FEATURES:
            return False
        if name == pc_keymap.EXTENDED_MAC and (self.platform != 'macos' or not self.supports('input')):
            return False
        if name == pc_keymap.REGIONAL_MAC and not self.supports(pc_keymap.EXTENDED_MAC):
            return False
        if self.features is not None:
            return name in self.features
        # The early four-fps Apple prototype closes its stream on a second
        # config. Do not infer a keyboard mapping from a frame rate.
        if self.platform == 'macos' or (self.fps_limit == 4 and not self.platform):
            return name == 'input'
        return name in ('input', 'files-v1', 'clipboard-v1', 'display-mode', 'reconfigure', 'h264')

    @property
    def viewport_modes(self):
        return (self.platform == 'windows' and self.features is not None
                and all(self.supports(key) for key in ('input', 'reconfigure', 'display-mode', 'viewport')))


@dataclass
class _VideoSample:
    """Successful local H.264 output. Never hold a frame or pixel buffer."""
    queued: float
    decode_ns: int
    rgb_ns: int
    wait_ms: float = 0.
    replaced: bool = False


def _move_region(image, source, target, *, published):
    """Apply one validated COPY without changing an image held by the viewer."""
    width, height = image.size
    left, top, right, bottom = target
    if not published or (right - left) * (bottom - top) * 4 < width * height * 3:
        if published:
            image = image.copy()
        image.paste(image.crop(source), target)
        return image

    # For a large scroll, translating once and restoring the small margins
    # avoids a full clone followed by another nearly full-size temporary.
    dx, dy = source[0] - left, source[1] - top
    moved = _rgb_buffer(image.size)
    moved.paste(image, (-dx, -dy))
    # All pixels in target came from the validated source. No translated
    # pixels or uninitialized borders may remain outside target.
    for box in ((0, 0, width, top), (0, bottom, width, height),
                (0, top, left, bottom), (right, top, width, bottom)):
        if box[0] < box[2] and box[1] < box[3]:
            moved.paste(image.crop(box), box)
    return moved


class Decoder:
    def __init__(self, *, source_platform='', dict_tiles=False, require_reset=False):
        self._restart_after_tiles = source_platform == 'macos'
        self.canvas = self.snapshot = self.video = self.partial = None
        self._native_frame = None
        self.video_stages = None
        self._rgb = self._scaled_rgb = None
        self.tiles = {}
        # Only packed patches supply exact dictionary bytes. Decoded PNG, JPEG and
        # video pixels must never silently become a basis for another patch.
        self._dictionaries = {} if dict_tiles else None
        self.packed_frame = False
        self.dirty = False
        self._box = None
        self._require_reset = require_reset
        self._coverage = None

    def _changed(self, box):
        if self._box is None:
            self._box = box
        else:
            l, t, r, b = self._box
            self._box = min(l, box[0]), min(t, box[1]), max(r, box[2]), max(b, box[3])

    def _clear_tiles(self):
        self.tiles.clear()
        if self._dictionaries is not None:
            self._dictionaries.clear()

    def trim_converters(self):
        """Free rebuildable conversion scratch, never the predictor or current frame."""
        self._rgb = self._scaled_rgb = None

    def _packed_tile(self, source, slot, payload, width, height):
        expected = width * height * 3
        if (self._dictionaries is None or not 1 <= source <= 257
                or not 6 <= len(payload) <= expected + 128):
            raise PeerError('无效的压缩图块')
        # zlib accepts an unused zdict on a plain stream. Require the wire
        # dictionary flag and Adler-32 to agree with the source slot.
        if bool(payload[1] & 0x20) != (source != 257):
            raise PeerError('压缩图块字典不匹配')
        basis = None
        if source != 257:
            basis = self._dictionaries.get(source)
            if basis is None or int.from_bytes(payload[2:6], 'big') != zlib.adler32(basis):
                raise PeerError('压缩图块字典不匹配')
        try:
            stream = zlib.decompressobj(zdict=basis) if basis is not None else zlib.decompressobj()
            raw = stream.decompress(payload, expected + 1)
        except zlib.error as exc:
            raise PeerError('压缩图块解码失败') from exc
        if len(raw) != expected or not stream.eof or stream.unused_data or stream.unconsumed_tail:
            raise PeerError('压缩图块长度异常')
        # The replaced slot may also have been the source for this packet.
        # Keep the packed bytes once, with just dimensions in the tile map.
        self._dictionaries[slot] = raw
        return width, height

    def decode(self, kind, raw):
        self.video_stages = None
        header = HEADER if kind == b'F' else VIDEO_HEADER
        if not header.size <= len(raw) <= MAX_FRAME:
            raise PeerError('画面包长度异常')
        fields = _frame_fields(header, raw)
        if fields is None:
            raise PeerError('画面参数异常')
        flags, seq, w, h, x, y, visible, counts = fields
        if self.partial is not None and (kind != b'F' or self.partial != seq or flags & 1):
            raise PeerError('画面分片不连续')
        if self.partial is None:
            self.packed_frame = False
            if self._require_reset and kind != b'V' and not flags & 1:
                raise PeerError('恢复画面时缺少独立首帧')
        size = (w, h)
        if kind == b'F':
            # Mac stops its encoder even for a cursor-only tile packet. Retain
            # the displayed pixels for patches, but retire the AVC predictor.
            if flags & 1 or self._restart_after_tiles:
                self.video = None
                self.trim_converters()
            if flags & 1:
                self.canvas = Image.new('RGB', size)
                if self._require_reset:
                    # A reset is independent only when its fragments supply
                    # every pixel. Repeated or overlapping tiles count once.
                    self._coverage = Image.new('1', size)
                self._clear_tiles()
                self.dirty = True
                self._box = (0, 0, w, h)
            if self.canvas is None or self.canvas.size != size:
                raise PeerError('缺少首帧')
            copies, patches = counts
            if copies > 1 or patches > 4096:
                raise PeerError('画面块数量异常')
            # A queued JPEG, AVC or tile snapshot can still be on the UI
            # thread. Detach exactly once, only when a delta writes pixels.
            offset = HEADER.size
            if copies:
                if offset + COPY.size > len(raw):
                    raise PeerError('画面复制块不完整')
                sx, sy, dx, dy, cw, ch = COPY.unpack_from(raw, offset)
                offset += COPY.size
                source_box = rectangle(sx, sy, cw, ch, w, h)
                target = rectangle(dx, dy, cw, ch, w, h)
                self.canvas = _move_region(self.canvas, source_box, target,
                                           published=self.canvas is self.snapshot)
                if self._coverage is not None:
                    self._coverage.paste(self._coverage.crop(source_box), target)
                self._changed(target)
            elif patches and self.canvas is self.snapshot:
                self.canvas = self.canvas.copy()
            for _ in range(patches):
                if offset + PATCH.size > len(raw):
                    raise PeerError('画面块头不完整')
                px, py, tw, th, identifier, length = PATCH.unpack_from(raw, offset)
                offset += PATCH.size
                box = rectangle(px, py, tw, th, w, h)
                source, cid = identifier >> 16, identifier & 0xffff
                if (not 1 <= cid <= 256 or max(tw, th) > TILE or length > 65536
                        or offset + length > len(raw)):
                    raise PeerError('无效的画面块')
                if source:
                    self.tiles[cid] = self._packed_tile(source, cid, raw[offset:offset+length], tw, th)
                    self.packed_frame = True
                elif length:
                    self.tiles[cid] = pixels(raw[offset:offset+length], 'PNG', (tw, th))
                    if self._dictionaries is not None:
                        self._dictionaries.pop(cid, None)
                offset += length
                tile = self.tiles.get(cid)
                if isinstance(tile, tuple):
                    if tile != (tw, th):
                        raise PeerError('图像缓存不匹配')
                    _paste_rgb(self.canvas, box, self._dictionaries[cid])
                elif tile is None or tile.size != (tw, th):
                    raise PeerError('图像缓存不匹配')
                else:
                    self.canvas.paste(tile, box)
                if self._coverage is not None:
                    self._coverage.paste(1, box)
                self._changed(box)
            if offset != len(raw):
                raise PeerError('画面数据不完整')
            self.dirty |= bool(copies or patches)
            if not flags & 2:
                self.partial = seq
                return None
            self.partial = None
            if self._coverage is not None:
                if not self._coverage.getextrema()[0]:
                    raise PeerError('恢复画面时图块未覆盖整个桌面')
                self._coverage = None
            if self.dirty:
                # Never retain a chain of old canvases. A stale base, resize,
                # full reset or a change from an AVC scaler requires a full paint.
                if (self.snapshot is not None and self._native_frame is None
                        and self._box != (0, 0, w, h)):
                    self.canvas._handy_delta = (weakref.ref(self.snapshot), self._box)
                self._native_frame = None
                self.snapshot = self.canvas
                self._box = None
                self.dirty = False
        else:
            payload = raw[header.size:]
            if not flags & 2 or len(payload) != counts[0]:
                raise PeerError('视频包不完整')
            self._clear_tiles()
            if kind == b'V':
                self.video = None
                self.trim_converters()
                self._native_frame = None
                self.canvas = pixels(payload, 'JPEG', size)
            elif kind == b'H':
                try:
                    self.canvas = self.h264(payload, w, h, flags & 1)
                except Exception as exc:
                    self.video = None
                    self.trim_converters()
                    raise VideoError() from exc
            else:
                raise PeerError('未知的画面格式')
            self.snapshot = self.canvas
        self._require_reset = False
        return seq, self.snapshot, (x, y, bool(visible))

    def h264(self, raw, w, h, reset):
        import av
        if reset:
            self.video = av.CodecContext.create('h264', 'r')
            # With this FFmpeg build, parallel slice decoding can conceal
            # missing slices without setting is_corrupt. Keep RGB conversion
            # parallel, but decode one full access unit on one worker.
            self.video.thread_count = 1
            self.video.thread_type = 'SLICE'
            self.video.options = {'err_detect': 'explode'}
            self.trim_converters()
        if self.video is None:
            raise ValueError('Missing AVC reference')
        packet = av.Packet(raw)
        start = time.perf_counter_ns()
        frame, = self.video.decode(packet)
        decoded = time.perf_counter_ns() - start
        if frame.is_corrupt or (reset and not frame.key_frame):
            raise ValueError('Invalid AVC picture')
        if frame.width != w + w % 2 or frame.height != h + h % 2:
            raise ValueError()
        start = time.perf_counter_ns()
        if self._rgb is None:
            self._rgb = av.video.reformatter.VideoReformatter()
        plane = self._rgb.reformat(frame, format='rgb24', threads=2).planes[0]
        converted = time.perf_counter_ns() - start
        image = _rgb_canvas((w, h), plane)
        self._native_frame = frame
        self.video_stages = decoded, converted
        return image

    def preview(self, size, *, text_detail=False):
        """Prepare the exact viewport on the decoder thread. Preserve the full canvas."""
        if self.snapshot.size == size:
            return self.snapshot
        frame = self._native_frame
        if frame is not None and (frame.width, frame.height) == self.snapshot.size:
            # Preserve the video fast path. Do not run a second RGB pass
            # over every frame of a playing movie.
            try:
                if self._scaled_rgb is None:
                    import av
                    self._scaled_rgb = av.video.reformatter.VideoReformatter()
                scaled = self._scaled_rgb.reformat(frame, width=size[0], height=size[1],
                                                    format='rgb24', interpolation='BILINEAR', threads=2)
                plane = scaled.planes[0]
                return _rgb_canvas(size, plane)
            except (ValueError, OverflowError, RuntimeError):
                pass
        # Odd frame dimensions can include a padded row/column in the video.
        return _scale_preview(self.snapshot, size, text_detail)


class SessionTraffic:
    """One desktop connection. Retain counters only, never payloads or input."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._received = self._sent = self._media = self._pending = 0
        self._input_pending = 0
        self._unclassified = 0
        self._decoded = self._presented = 0
        self._base = self._since = self._rates = None

    def begin(self, *, buffered=0):
        # Start at the first state. Bytes coalesced behind it in the same
        # read belong in the first rate sample. Handshake bytes stay in totals.
        with self._lock:
            if self._base is None:
                self._base = (self._received - buffered, self._sent, 0, 0, 0)
                self._since = self._clock()

    def record(self, *, received=0, sent=0, media=0, decoded=0, presented=0,
               pending=None, unclassified=None, input_pending=None):
        with self._lock:
            if pending is not None:
                self._pending = pending
            if input_pending is not None:
                self._input_pending = input_pending
            classified = unclassified is not None and unclassified < self._unclassified
            if unclassified is not None:
                self._unclassified = unclassified
            active = received or sent or media or decoded or presented or classified
            if self._since is None and self._base is not None and active:
                self._since = self._clock()
            self._received += received
            self._sent += sent
            self._media += media
            self._decoded += decoded
            self._presented += presented

    def snapshot(self):
        with self._lock:
            if self._since is not None:
                now = self._clock()
                elapsed = now - self._since
                if elapsed >= 1:
                    # Include partial headers in raw totals immediately. Assign
                    # their downlink and media rates to the same sample.
                    totals = (self._received - self._unclassified, self._sent, self._media,
                              self._decoded, self._presented)
                    delta = [new - old for new, old in zip(totals, self._base)]
                    self._rates = {name: n / elapsed for name, n in
                                   zip(('down', 'up', 'media', 'decoded', 'presented'), delta)}
                    self._base = totals
                    self._since = now if any(delta) else None
            return dict(received_bytes=self._received, sent_bytes=self._sent, media_bytes=self._media,
                        decoded_frames=self._decoded, presented_frames=self._presented,
                        pending_bytes=self._pending+self._input_pending,
                        rates=self._rates.copy() if self._rates else None)


class _InputTraffic:
    """Share totals without changing the media reader's partial-packet accounting."""
    def __init__(self, traffic):
        self.traffic = traffic

    def record(self, *, received=0, sent=0, pending=None, **unused):
        self.traffic.record(received=received, sent=sent, input_pending=pending)


class Desktop:
    def __init__(self, peer, *, ack_on_paint=False, split=True, dict_tiles=True, device_hints=False):
        self.peer = peer
        self.commands = LatestInputQueue(256)
        self.frames = queue.Queue(1)
        self.status = {}
        self.ime_hint = None
        self.receiver = ReceiverFeatures()
        self.codec = ''
        self.error = None
        self.wake = None
        self.input_wake = None
        self._local_stop = threading.Event()
        self.prefer_split = split
        self.prefer_dict_tiles = dict_tiles
        self.device_hints = device_hints
        self.dict_tiles = False
        self.split_input = False
        self._sync_parent = self._mic_parent = self._painted_generation = None
        self._paste_epoch = self._paste_queued = 0
        self._restart_queued = False
        self._restart_submitted = False
        self._media_commands = None
        self._input_error = None
        self._input_deadline = 0
        self.input_active_until = 0.
        self._ending = False
        self._opening = False
        self.ack_on_paint = ack_on_paint
        self.viewport = None
        self.preview = None, None
        self.text_detail = False
        self._lock = threading.RLock()
        self._geometry = None
        self._received_source = False
        self.surface_revision = 0
        self.display_result = None
        self.local_display_override = False
        self.picture = None
        self.explicit_resolution = None
        self._generation = 0
        self._held = {}
        self._repair_progress = None
        self._repair_sequence = None
        self._video_fallback = False
        self._last_media_pong = None
        self.waiting_for_frame = False
        self.pause_supported = self.paused = self.legacy_wait = False
        self._foreground = True
        self._display_stage = False
        self._pause_pending = self._pause_since = None
        self._pause_sent = False
        self._last_sequence = self._resume_sequence = None
        self._require_reset = False
        self._resume_fence = False
        self._fence_since = None
        self._inflight_bytes = self._inflight_frames = 0
        self._pending = OrderedDict()
        self._shown = deque(maxlen=240)
        self._video_samples = OrderedDict()
        self._last_queued = None
        self._started = time.perf_counter()
        self._skipped = 0
        self.traffic = SessionTraffic()
        self._packets = None

    def record_status(self, value):
        # A second status with just traffic statistics can arrive before Tk
        # paints the frame. Keep one immutable hint, never a queue of edits.
        if 'caret' in value:
            with self._lock:
                if (not self._suspended() and not self.waiting_for_frame
                        and self.receiver.supports('input') and self.receiver.supports('ime-caret-v1')):
                    self.ime_hint = caret_hint(value)
                else:
                    self.ime_hint = None
            value = {k: v for k, v in value.items() if k != 'caret'}
        self.status = value

    def set_text_detail(self, enabled):
        """Local scaling preference, separate from the remote desktop config."""
        with self._lock:
            if self.text_detail != enabled:
                self.text_detail = enabled
                self.preview = None, None

    def send(self, event):
        action = event.get('type')
        if not isinstance(action, str) or action in ('display_pause', 'display_paused', 'restart'):
            return  # Session transitions have dedicated, guarded entry points.
        if action == 'config':
            if not self.receiver.supports('reconfigure'):
                return
            can_resize = self.receiver.supports('display-mode')
            if 'display_target' in event and not self.receiver.viewport_modes:
                can_resize = False
            event = self._configuration(event, can_resize)
        with self._lock:
            if self._suspended() and action not in ('pong', 'stop'):
                return
            if action not in MEDIA_COMMANDS:
                if self._opening or self._input_error or self.waiting_for_frame or not self.receiver.supports('input'):
                    return
                if self.receiver.login:
                    if action not in LOGIN_INPUTS or self._painted_generation != self._generation:
                        return
                    try:
                        event = validate_collaboration_input(event)
                    except ValueError:
                        return
                if (action == 'key' and event.get('code') in pc_keymap.REGIONAL_POSITIONS
                        and not self.receiver.supports(pc_keymap.REGIONAL_MAC)):
                    return
            self._enqueue(event)

    def _suspended(self):
        return (self._ending or self._input_error is not None or not self._foreground
                or self._pause_pending is not None or self.paused or self.legacy_wait)

    def set_foreground(self, active):
        """Retire local input and pictures immediately, even while an ACK is in flight."""
        if type(active) is not bool:
            raise ValueError('无效的前台状态')
        with self._lock:
            if self._foreground == active or self.peer.cancelled.is_set():
                return
            if not active and not self._suspended():
                self._generation += 1
                self._invalidate_locked(suspending=True)
                self._repair_progress = self._resume_sequence = None
                self._require_reset = self._video_fallback = False
                if self._packets is not None:
                    # Release retained canvases, codec contexts and dictionary
                    # storage even if this tab stays paused for a long time.
                    while True:
                        try:
                            self._packets.get_nowait()
                        except queue.Empty:
                            break
                    self._packets.put_nowait(RETIRE_DECODER)
            self._foreground = active
            self._request_pause_locked()

    def _request_pause_locked(self):
        if not self._display_stage or self._pause_pending is not None:
            return
        target = not self._foreground
        if target == self.paused:
            return
        if not self.pause_supported:
            # Do not ACK hidden pixels. Legacy delta streams need a fresh
            # pinned connection, initiated by the user on return.
            self.legacy_wait = True
            return
        self._pause_pending = target
        self._pause_since = time.monotonic()
        self._pause_sent = False
        self._enqueue(dict(type='display_pause', paused=target))

    def _display_paused(self, receipt):
        paused = receipt.get('paused')
        with self._lock:
            if (not self.pause_supported or not self._display_stage or not self._pause_sent
                    or type(paused) is not bool or paused is not self._pause_pending):
                raise PeerError('无效的画面暂停确认')
            self.paused = paused
            self._pause_pending = self._pause_since = None
            self._pause_sent = False
            if not paused and self._foreground:
                self._generation += 1
                self._require_reset = True
                # Windows split sessions drain pre-pause input through a
                # separate ping.fence after the first fresh presentation.
                # Other senders need only the ordinary presentation ACK.
                self._resume_fence = self.split_input and self.receiver.platform == 'windows'
                if self._last_sequence is not None:
                    self._resume_sequence = (self._last_sequence + 1) & 0xffffffff
                self._repair_progress = time.monotonic()
            # A quick switch may have changed the requested state several times.
            self._request_pause_locked()

    def _queue_picture(self, kind, value):
        with self._lock:
            if self._local_stop.is_set():
                return
            if not self._display_stage:
                self._display_stage = True  # A few senders omit the initial state.
                self._request_pause_locked()
            if self.paused:
                raise PeerError('接收端确认暂停后仍在发送画面')
            if self.pause_supported and len(value) >= 6:
                self._last_sequence = int.from_bytes(value[2:6], 'big')
            if self._suspended():
                if self._pause_pending is True:
                    self._inflight_bytes += len(value) + 5
                    self._inflight_frames += int(len(value) >= 2 and bool(value[1] & 2))
                return
            if self._require_reset:
                if len(value) < 6 or (self._resume_sequence is not None and
                                      self._last_sequence != self._resume_sequence):
                    raise PeerError('恢复画面时首帧序号不连续')
                # A damaged first AVC packet may trigger fallback. Keep
                # checking until we actually decode an independent picture.
                self._resume_sequence = (self._last_sequence + bool(value[1] & 2)) & 0xffffffff
            self._packets.put_nowait((kind, value, time.perf_counter(), self._generation))
            self._received_source = True

    @staticmethod
    def _configuration(config, allow_resize):
        # The verified connection selects these immutable settings once.
        result = dict(config)
        result.pop('input', None)
        result.pop('tile_codec', None)
        result.pop('device_kind', None)
        if not allow_resize:
            result.update(adapt=False)
            result.pop('display_target', None)
        return result

    @property
    def input_generation(self):
        with self._lock:
            return self._generation

    def mic_session(self, generation):
        """A foreground, painted PC desktop with a live independent input channel."""
        with self._lock:
            if (generation == self._generation == self._painted_generation and self._mic_parent
                    and self.ack_on_paint and self.split_input and not self._opening and not self._suspended()
                    and not self._local_stop.is_set() and not self.waiting_for_frame
                    and not self.peer.cancelled.is_set() and not self.peer.temporary and not self.peer.visit
                    and self.peer.fingerprint and self.peer.public_id and self.peer.input_peer is not None
                    and not self.peer.input_peer.cancelled.is_set() and self.receiver.supports(pc_pairing.MICROPHONE)):
                return self._mic_parent

    def sync_session(self, generation):
        """Only the acknowledged foreground presentation owns a clipboard side link."""
        with self._lock:
            if (generation == self._generation == self._painted_generation and self._sync_parent
                    and self.split_input and not self._opening and not self._suspended()
                    and not self.waiting_for_frame and not self.peer.cancelled.is_set()
                    and not self.peer.temporary and not self.peer.visit
                    and self.receiver.supports(pc_pairing.CLIPBOARD_SYNC)):
                return self._sync_parent

    @property
    def waiting_for_fence(self):
        return self._fence_since is not None

    def cancel_paste(self):
        with self._lock:
            self._paste_epoch += 1

    def can_restart(self, generation):
        """Only a confirmed, visible frame on this regular Windows input stream qualifies."""
        with self._lock:
            return (not self._restart_queued and not self._restart_submitted
                    and self.receiver.supports('restart-v1') and self.ack_on_paint and self._display_stage
                    and generation == self._generation == self._painted_generation
                    and not self._opening and not self._suspended() and not self._local_stop.is_set()
                    and not self.waiting_for_frame and not self.waiting_for_fence
                    and self.receiver.split == self.split_input == (self._media_commands is not None)
                    and not self.peer.cancelled.is_set() and not self.peer.temporary and not self.peer.visit
                    and bool(self.peer.fingerprint and self.peer.public_id))

    def request_restart(self, generation, guard):
        """Queue only a one-shot intent. The input TLS owner constructs the fixed command."""
        with self._lock:
            if (not callable(guard) or self._restart_queued or not self.can_restart(generation)
                    or self.commands.qsize() >= self.commands.maxsize):
                return False
            self._restart_queued = True
            self._enqueue(dict(type=_DEFERRED_RESTART, generation=generation,
                               expires=time.monotonic() + 2, guard=guard))
            return True

    def send_actions(self, events, *, generation=None, paste_guard=None):
        """Accept a complete short key/text step or enqueue none of it."""
        if self.receiver.login or not isinstance(events, (list, tuple)) or not 1 <= len(events) <= 32:
            return False
        try:
            batch = [validate_input(event) for event in events]
        except ValueError:
            return False
        held = []
        for event in batch:
            if event['type'] == 'text':
                if held or not event['text']:
                    return False
            elif event['type'] == 'key':
                code = event['code']
                # The visual keyboard also offers physical positions (e.g.
                # right Ctrl, punctuation and keypad Enter). They must be
                # named keys supported by this particular destination.
                if code in pc_keymap.REGIONAL_POSITIONS:
                    if not self.receiver.supports(pc_keymap.REGIONAL_MAC):
                        return False
                elif not 1 <= code <= 254 and code not in pc_keymap.key_names(self.receiver.platform):
                    return False
                if (pc_keymap.canonical(code) in pc_keymap.LEGACY_UNAVAILABLE
                        and pc_keymap.legacy_mac(self.receiver)):
                    return False  # Don't send even the modifiers of an unsupported shortcut.
                if event['down']:
                    if any(pc_keymap.canonical(code) == pc_keymap.canonical(k) for k in held):
                        return False
                    held.append(code)
                elif not held or held.pop() != code:
                    return False
            else:
                return False
        with self._lock:
            if generation is not None and generation != self._generation:
                return False
            if (held or self._opening or self._input_error or self.waiting_for_frame or not self.receiver.supports('input')
                    or self.peer.cancelled.is_set()
                    or self.commands.qsize() + len(batch) > self.commands.maxsize):
                return False
            if paste_guard is not None:
                if (not callable(paste_guard) or self._suspended() or len(batch) > 4
                        or any(e['type'] != 'key' for e in batch)):
                    return False
                # A single private entry lets a focus change retire all edges
                # atomically until the input TLS owner actually drains its queue.
                self.commands.put_nowait(dict(type=_DEFERRED_PASTE, epoch=self._paste_epoch,
                                              guard=paste_guard, keys=batch))
                self._paste_queued += 1
            else:
                for event in batch:
                    self.commands.put_nowait(event)
            self.input_active_until = time.perf_counter() + .08
            wake = self.input_wake or self.wake
            if wake:
                wake.notify()
            return True

    def _enqueue(self, event):
        if not self.peer.cancelled.is_set():
            try:
                if self._media_commands is not None and event['type'] in MEDIA_COMMANDS:
                    self._media_commands.put_nowait(event)
                    wake = self.wake
                else:
                    self.commands.put_nowait(event)
                    if event['type'] in ('pointer_wheel', 'pointer_button', 'key', 'text'):
                        self.input_active_until = time.perf_counter() + .08
                    wake = self.input_wake or self.wake
                if wake:
                    wake.notify()
            except queue.Full:
                self.error = PeerError('网络拥堵，已断开以释放按键')
                self.peer.cancel()

    def _check_repair(self, now):
        if self._repair_progress is not None and now - self._repair_progress > STREAM_TIMEOUT:
            raise StreamLost('远端长时间未提供新画面，连接已中断')

    def _receiving(self, kind, prefix, size, age):
        """An incomplete frame can make progress without being safe to ACK."""
        # A Windows sender cannot insert ping into a single large media
        # packet. Its independent peer lease keeps running during that write.
        windows = self.receiver.platform == 'windows' and age >= MEDIA_PONG_INTERVAL
        if not windows and self._repair_progress is None:
            return
        header = HEADER if kind == b'F' else VIDEO_HEADER
        if len(prefix) <= header.size:
            return
        fields = _frame_fields(header, prefix)
        if fields is None:
            return
        flags, seq, w, h, _, _, _, counts = fields
        if kind == b'F':
            copies, patches = counts
            if (copies > 1 or patches > 4096 or not (copies or patches)
                    or size < HEADER.size + copies * COPY.size + patches * PATCH.size):
                return
        else:
            if not flags & 2 or size != VIDEO_HEADER.size + counts[0]:
                return
            start = bytes(prefix[header.size:header.size + 4])
            if kind == b'V' and not start.startswith(b'\xff\xd8'):
                return
            if kind == b'H' and not start.startswith((b'\x00\x00\x01', b'\x00\x00\x00\x01')):
                return
        with self._lock:
            if self._geometry is not None and self._geometry != (w, h):
                return
            now = time.monotonic()
            self._check_repair(now)
            if self._repair_progress is not None:
                if self._repair_sequence is not None:
                    if kind != b'F' or seq != self._repair_sequence or flags & 1:
                        return
                elif kind != b'V' and not flags & 1:
                    return
                if self._video_fallback and kind == b'H':
                    return
                self._repair_progress = now
            if windows and (self._last_media_pong is None
                            or now - self._last_media_pong >= MEDIA_PONG_INTERVAL):
                self._last_media_pong = now
                self.send(dict(type='pong'))

    def _take_commands(self):
        """Only the TLS owner takes batches. Track dispatched downs, not UI intent."""
        return self._take(self.commands)

    def _take_media(self):
        return self._take(self._media_commands)

    def _take(self, commands):
        with self._lock:
            if self._ending:
                return []
            if self._input_error is not None:
                if commands is self._media_commands and time.monotonic() < self._input_deadline:
                    return []  # Read the other lane's terminal receipt without sending input.
                raise self._input_error
            if self._pause_since is not None and time.monotonic() - self._pause_since > STREAM_TIMEOUT:
                raise StreamLost('远端未确认画面暂停或恢复，连接已中断')
            if self._fence_since is not None and time.monotonic() - self._fence_since > INPUT_FENCE_TIMEOUT:
                raise PeerError('远端未确认输入通道，请重新连接')
            if self._repair_progress is not None:
                self._check_repair(time.monotonic())
            batch = []
            legacy = commands is self.commands and pc_keymap.legacy_mac(self.receiver)
            for _ in range(commands.qsize()):
                # A shortcut fallback needs up to four edges. Keep those
                # together and use the very same held-state as pause/release.
                if len(batch) >= (29 if legacy or (self._paste_queued and commands is self.commands) else 32):
                    break
                event = commands.get(block=False)
                kind = event['type']
                if kind is _DEFERRED_RESTART:
                    self._restart_queued = False
                    if (commands is self.commands and time.monotonic() < event['expires']
                            and event['guard']() and self.can_restart(event['generation'])
                            and time.monotonic() < event['expires']):
                        # Once handed to TLS the outcome is unknown. A local
                        # pause, repair or second menu must never resubmit it.
                        self._restart_submitted = True
                        batch.append({'type': 'restart', 'action': 'request'})
                    continue
                if kind is _DEFERRED_PASTE:
                    self._paste_queued -= 1
                    if event['epoch'] == self._paste_epoch and event['guard']():
                        batch.extend(event['keys'])
                    continue
                if legacy and kind == 'key':
                    code = pc_keymap.canonical(event['code'])
                    if code in pc_keymap.PAD_TEXT:
                        if event['down']:
                            batch.extend(pc_keymap.legacy_pad_tap(code, self._held))
                        continue
                    if code in pc_keymap.LEGACY_UNAVAILABLE:
                        continue
                batch.append(event)
                if kind == 'display_pause':
                    self._pause_sent = True
                    break  # The pause request must finish this TLS batch.
                if kind in ('key', 'button', 'pointer_button'):
                    field = 'code' if kind == 'key' else 'button'
                    identity = field, event[field]
                    if event['down']:
                        self._held[identity] = None
                    else:
                        self._held.pop(identity, None)
            return batch

    def _discard_pictures_locked(self):
        self._pending.clear()
        self._shown.clear()
        self._video_samples.clear()
        self._last_queued = None
        self.preview = None, None
        try:
            self.frames.get_nowait()
        except queue.Empty:
            pass

    def _invalidate_locked(self, *, suspending=False):
        self.input_active_until = 0.
        self.ime_hint = None
        # A partially written TLS packet must finish. Release its held controls
        # without coordinates and discard stale actions still in our own queue.
        self.waiting_for_frame = True
        self._resume_fence = not suspending and (self._resume_fence or self.waiting_for_fence)
        self._fence_since = None
        self._repair_sequence = None
        # A repeated state change or ping is not progress. A large multipart
        # image may take much longer than the stall limit on a slow link.
        if self._repair_progress is None:
            self._repair_progress = time.monotonic()
        self._discard_pictures_locked()
        queued = [self.commands.get(block=False) for _ in range(self.commands.qsize())]
        self._paste_queued = 0
        self._restart_queued = False
        if self._media_commands is not None:
            # Only the side socket writes pongs to this queue. A superseding
            # state may invalidate the fence, but never change its destination.
            side_replies = [event for event in queued if event['type'] == 'pong']
            queued = [self._media_commands.get(block=False) for _ in range(self._media_commands.qsize())]
            for event in side_replies:
                self.commands.put_nowait(event)
        for field, number in reversed(self._held):
            kind = 'key' if field == 'code' else 'button'
            self._enqueue({'type': kind, field: number, 'down': False})
        for event in queued:
            if event['type'] in ('pong', 'stop') or (not suspending and event['type'] in ('config', 'video_error')):
                self._enqueue(event)

    def _display_state(self, state):
        w, h = state.get('width'), state.get('height')
        if (state.get('display') is not True or type(w) is not int or type(h) is not int
                or min(w, h) < 1 or max(w, h) > 4096 or w * h > 8847360):
            raise PeerError('桌面尺寸无效')
        with self._lock:
            reason = state.get('reason')
            if reason == 'user_changed':
                self.local_display_override = True
            self.display_result = (w, h, reason if isinstance(reason, str) and len(reason) <= 32 else '')
            if not self._display_stage:
                self._display_stage = True
                self._request_pause_locked()
            # A Mac can replace its source while retaining the same pixel size.
            # Treat a new state *after media* as one boundary. Duplicate state
            # receipts before new data, status samples, and ordinary full frames
            # do not retire a surface. Earlier senders keep their resize path.
            replacement = (self.receiver.platform == 'macos' and self.pause_supported
                           and self._received_source)
            if not self._suspended() and (replacement or self._geometry is not None and self._geometry != (w, h)):
                self._generation += 1
                self._invalidate_locked()
                if replacement:
                    self._require_reset = True
                    if self._last_sequence is not None:
                        self._resume_sequence = (self._last_sequence + 1) & 0xffffffff
                    self._video_fallback = False
                    self.surface_revision = self._generation
                self._received_source = False
            self._geometry = w, h

    def pending_picture(self, sequence):
        with self._lock:
            return sequence in self._pending and not self._suspended()

    def presented(self, sequence):
        """Confirm an applied frame cumulatively. Never ACK a resize or stale callback."""
        now = time.perf_counter()
        with self._lock:
            if self._suspended() or sequence not in self._pending or self.peer.cancelled.is_set():
                return False
            while self._pending:
                key, (received, decode) = self._pending.popitem(last=False)
                if key == sequence:
                    break
            self._shown.append((now, now - received, decode))
            self._painted_generation = self._generation
            self.traffic.record(presented=1)
            if self._resume_fence:
                self._resume_fence = False
                self._fence_since = time.monotonic()
            self.waiting_for_frame = self.waiting_for_fence
            if getattr(self.peer, 'phase', None) == 'frame':
                self.peer.stage('stream')
            self.send(dict(type='ack', sequence=sequence))
            return True

    def frame_slot(self, sequence, earliest, generation):
        """Return the matching publication time, never that of a later frame."""
        with self._lock:
            if generation != self._generation or sequence not in self._pending:
                return None
            # Measure only the wait imposed by the slot, excluding Tk and ACK.
            sample = self._video_samples.get(sequence)
            if (earliest is not None and sample is not None
                    and not sample.replaced and sample.queued < earliest):
                sample.wait_ms = (earliest - sample.queued) * 1000
            if self._last_queued is not None and self._last_queued[0] == sequence:
                return self._last_queued[1]
            return None

    def _video_metrics_locked(self, now):
        samples = self._video_samples
        while samples and next(iter(samples.values())).queued <= now - 2:
            samples.popitem(last=False)
        if not samples or self._suspended() or self.peer.cancelled.is_set():
            return None
        count = len(samples)
        waits = [sample.wait_ms for sample in samples.values() if sample.wait_ms > 0]
        return dict(samples=count,
                    decode_ms=sum(s.decode_ns for s in samples.values()) / (count * 1e6),
                    rgb_ms=sum(s.rgb_ns for s in samples.values()) / (count * 1e6),
                    waits=len(waits), max_wait_ms=max(waits, default=0),
                    replaced=sum(s.replaced for s in samples.values()))

    def metrics(self):
        now = time.perf_counter()
        with self._lock:
            while self._shown and self._shown[0][0] <= now - 2:
                self._shown.popleft()
            count = len(self._shown)
            interval = max(.25, min(2, now - self._started))
            packets = self._packets
            pending = self.commands.qsize()
            if self._media_commands is not None:
                pending += self._media_commands.qsize()
            return dict(fps=round(count / interval),
                        video_stages=self._video_metrics_locked(now),
                        local_ms=round(1000 * sum(f[1] for f in self._shown) / max(1, count)),
                        decode_ms=round(1000 * sum(f[2] for f in self._shown) / max(1, count)),
                        pending_commands=pending, pending_paints=len(self._pending), split_input=self.split_input,
                        pause_inflight_bytes=self._inflight_bytes, pause_inflight_frames=self._inflight_frames,
                        dict_tiles=self.dict_tiles,
                        pending_packets=packets.qsize() if packets is not None else 0,
                        skipped=self._skipped, **self.traffic.snapshot())

    def _new_decoder(self):
        return Decoder(source_platform=self.receiver.platform, dict_tiles=self.dict_tiles,
                       require_reset=self._require_reset)

    def _decode(self, packets, wake):
        decoder = self._new_decoder()
        generation = 0
        decode = 0
        try:
            while not self.peer.cancelled.is_set():
                # A blocking get must not pin a superseded canvas, dropped
                # publication or compressed payload throughout an idle period.
                item = value = frame = preview = source = scaled = stale = None
                if decoder is not None and (decoder._rgb is not None or decoder._scaled_rgb is not None):
                    try:
                        item = packets.get(timeout=1.)
                    except queue.Empty:
                        decoder.trim_converters()
                        continue  # Next read blocks without further idle polling.
                else:
                    item = packets.get()
                if item is None:
                    return
                wake.notify()
                if item is RETIRE_DECODER:
                    decoder = None
                    generation, decode = -1, 0
                    continue
                kind, value, received, revision = item
                if revision != self._generation:
                    continue
                if revision != generation:
                    generation, decoder, decode = revision, self._new_decoder(), 0
                # After a failed video packet, only JPEG or a complete PNG
                # reset can restore a canvas. Ignore queued prediction data.
                if self._video_fallback and decoder.partial is None and kind != b'V':
                    if kind != b'F' or len(value) < HEADER.size or not value[1] & 1:
                        continue
                start = time.perf_counter()
                try:
                    frame = decoder.decode(kind, value)
                except VideoError:
                    with self._lock:
                        if revision != self._generation:
                            continue
                        self._invalidate_locked()
                        self._video_fallback = True
                        decoder = self._new_decoder()
                        self.send(dict(type='video_error'))
                    decode = 0
                    continue
                except Exception:
                    if revision != self._generation:
                        continue
                    raise
                decode += time.perf_counter() - start
                if frame is None:
                    with self._lock:
                        if revision != self._generation:
                            continue
                        if self._geometry is not None and decoder.canvas.size != self._geometry:
                            raise PeerError('画面与桌面尺寸不匹配')
                        if self._repair_progress is not None:
                            self._repair_sequence = decoder.partial
                            if len(value) > HEADER.size:
                                self._repair_progress = time.monotonic()
                    continue
                viewport = self.viewport
                text_detail = self.text_detail
                preview = None, None
                if viewport and min(viewport) > 1:
                    size = fit(frame[1].size, viewport)[2:]
                    source, scaled = self.preview
                    if size != frame[1].size:
                        if source is not frame[1] or scaled.size != size:
                            scaled = _scaled_delta(frame[1], source, scaled, size, text_detail)
                            if scaled is None:
                                scaled = decoder.preview(size, text_detail=text_detail)
                        preview = frame[1], scaled
                # Only replace completed snapshots. All reference frames and
                # tile fragments reach the decoder, in order, before this point.
                with self._lock:
                    if revision != self._generation:
                        continue
                    if self._geometry is not None and frame[1].size != self._geometry:
                        raise PeerError('画面与桌面尺寸不匹配')
                    self._geometry = frame[1].size
                    if text_detail == self.text_detail:
                        self.preview = preview
                    self._repair_progress = None
                    self._repair_sequence = None
                    self._video_fallback = False
                    self._require_reset = False
                    self._resume_sequence = None
                    self.traffic.record(decoded=1)
                    if kind != b'F':
                        self.codec = 'h264' if kind == b'H' else 'jpeg'
                    elif len(value) > HEADER.size or value[1] & 1:
                        self.codec = 'rgb/zlib' if decoder.packed_frame else 'png'
                    try:
                        stale = self.frames.get_nowait()
                    except queue.Empty:
                        stale = None
                    if stale is not None:
                        self._pending.pop(stale[0], None)
                        old_sample = self._video_samples.get(stale[0])
                        if old_sample is not None:
                            old_sample.replaced = True
                        self._skipped += 1
                    ready = time.perf_counter()
                    self._last_queued = frame[0], ready
                    if kind == b'H' and decoder.video_stages is not None:
                        self._video_samples[frame[0]] = _VideoSample(ready, *decoder.video_stages)
                        if len(self._video_samples) > 240:
                            self._video_samples.popitem(last=False)
                    self._pending[frame[0]] = received, decode
                    if len(self._pending) > 64:
                        self._pending.popitem(last=False)
                    self.frames.put_nowait(frame)
                    if not self.ack_on_paint:
                        self.presented(frame[0])
                decode = 0
        except Exception as exc:
            self.error = exc if isinstance(exc, PeerError) else PeerError('画面解码失败')
            self.peer.cancel()
            wake.notify()

    def _input_stream(self, channel, wake, media_wake):
        try:
            with channel.sock:
                for _, ping in channel.duplex(self._take_commands, self.peer.cancelled, wake, desktop_stream=True):
                    # A resize confirmation must follow all earlier controls,
                    # including a partially written TLS batch. Never redirect
                    # it to the media queue or push it ahead of a click.
                    with self._lock:
                        if self._ending:
                            continue
                        try:
                            self.commands.put_nowait(dict(ping, type='pong'))
                            if 'fence' in ping and self.waiting_for_fence:
                                # New input is ordered behind this exact reply.
                                self._fence_since = None
                                self.waiting_for_frame = False
                        except queue.Full:
                            raise PeerError('操作确认队列已满') from None
        except Exception as exc:
            with self._lock:
                if not self.peer.cancelled.is_set():
                    self._input_error = exc
                    self.waiting_for_frame = True
                    if isinstance(exc, (OSError, StreamLost, DesktopEnded)) and not isinstance(exc, DesktopReplaced):
                        self._input_deadline = time.monotonic() + END_GRACE
                    media_wake.notify()

    def _end_reason(self, media, input_worker):
        """A deliberate remote end outranks a transport error on the sibling lane."""
        with self._lock:
            self._ending = self.waiting_for_frame = True
        if (input_worker is not None and not self._local_stop.is_set()
                and not self.peer.cancelled.is_set() and self._input_error is None
                and isinstance(media, (OSError, StreamLost, DesktopEnded))
                and not isinstance(media, DesktopReplaced)):
            input_worker.join(END_GRACE)
        for category in (DesktopReplaced, (IdentityChanged, AccessRevoked, AuthorizationRequired), DesktopEnded):
            for reason in (media, self._input_error):
                if isinstance(reason, category):
                    return reason
        return media

    def _discard_login_input(self):
        if self.receiver.login:
            with self._lock:
                self._held.clear()
                while self.commands.qsize():
                    self.commands.get(block=False)

    def cancel(self):
        # Detach both TCP streams now. A full decode queue can leave the TLS
        # owner waiting on its local signal rather than on the display socket.
        self._local_stop.set()
        signals = self.wake, self.input_wake
        self.peer.cancel()
        self._discard_login_input()
        for signal in signals:
            if signal is not None:
                signal.notify()
        # A cancelled viewer may still have pending UI callbacks. Do not keep
        # decoded pixels alive through them or let a late decode republish one.
        with self._lock:
            self._generation += 1
            self.waiting_for_frame = True
            self.ime_hint = None
            self._discard_pictures_locked()

    def prepare_picture(self, config):
        """Called only after Peer.connect verifies the current desktop identity."""
        self.picture = self.explicit_resolution = None
        if not (self.device_hints and self.ack_on_paint and config.get('role') == 'display'
                and config.get('display') is True):
            return config
        peer = self.peer
        if config.get('adapt'):
            # Even an explicit 1080p checkbox waits for live negotiated permissions.
            self.explicit_resolution = (1920, 1080)
            config.update(adapt=False, width=1920, height=1080)
            config.pop('display_target', None)
        if getattr(peer, 'temporary', False) or getattr(peer, 'visit', None):
            self.explicit_resolution = None
            return config
        pin = getattr(peer, 'fingerprint', None)
        if pin:
            self.picture = pc_picture.select(peer.data, peer.address, pin)
        if self.picture and not getattr(peer, 'resume_pin', None) and self.picture.value.strategy:
            strategy = self.picture.value.strategy
            config.update(strategy=strategy, video=strategy != 'office')
        return config

    def run(self, config):
        split = self.prefer_split and config.get('role') == 'display' and config.get('display') is True
        control = config.get('input', True)
        if type(control) is not bool:
            raise PeerError('无效的控制请求')
        config = self._configuration(config, control)
        self._opening = True
        if self.ack_on_paint and getattr(self.peer, 'resume_pin', None):
            # A retry may have a read-only preview. Only a fresh ACK on this
            # verified transport can make a new display an input target.
            self.waiting_for_frame = True
        if self.device_hints:
            device_profiles.warm_up()
        channel = self.peer.connect('adaptive-v3', traffic=self.traffic, split=split,
                                    dict_tiles=split and self.prefer_dict_tiles, device_hints=self.device_hints)
        packets = self._packets = queue.Queue(maxsize=4)
        wake = self.wake = StreamWake()
        worker = input_worker = side = None
        try:
            with channel.sock:
                config = self.prepare_picture(config)
                v4 = channel.codec == 'adaptive-v4'
                if v4:
                    config['input'] = control
                    if channel.dict_tiles:
                        config['tile_codec'] = 'dict-v1'
                if channel.device_hints:
                    config['device_kind'] = device_profiles.local_kind()
                channel.send(config)
                try:
                    ready = channel.receive('ready')
                except SessionBusy as exc:
                    # The previous input owner can still be releasing keys.
                    # Spend only the remaining pinned display retries. Never
                    # evict the owner or retry a fresh/manual connection.
                    pin = self.peer.resume_pin
                    if (exc.possible_release and pin and self.peer.fingerprint == pin
                            and not self.peer.cancelled.is_set() and not self.peer.temporary
                            and config.get('role') == 'display' and config.get('display') is True):
                        raise ResumeBusy(str(exc)) from exc
                    raise
                if ready.get('codec') != channel.codec or ready.get('tile') != 64:
                    raise PeerError('接收端没有启用兼容的桌面协议')
                self.receiver = ReceiverFeatures(ready, request_control=control)
                if self.receiver.login:
                    if (config.get('role') != 'display' or config.get('display') is not True
                            or not self.receiver.supports('input') or self.peer.temporary or self.peer.visit
                            or not self.peer.fingerprint or not self.peer.public_id):
                        raise PeerError('Windows 登录需要已配对的设备和桌面控制权限')
                    self.waiting_for_frame = True
                if (config.get('role') == 'display' and config.get('display') is True
                        and self.receiver.supports('desktop-end-v1')):
                    channel.send({'type': 'desktop_end_support'})
                self.pause_supported = (config.get('role') == 'display' and config.get('display') is True
                                        and channel.codec in ('adaptive-v3', 'adaptive-v4')
                                        and self.receiver.supports('display-pause-v1'))
                if self.ack_on_paint and self.pause_supported and self.receiver.platform == 'macos':
                    self.waiting_for_frame = True
                self.dict_tiles = v4 and channel.dict_tiles
                if v4 and self.receiver.supports('input'):
                    side = self.peer.connect_input(channel.nonce, traffic=_InputTraffic(self.traffic))
                    self._media_commands = LatestInputQueue(256)
                    self.input_wake = StreamWake()
                    input_worker = threading.Thread(target=self._input_stream, args=(side, self.input_wake, wake),
                                                    name='Handy desktop input', daemon=True)
                    input_worker.start()
                    self.split_input = True
                    if split and control and self.receiver.supports(pc_pairing.MICROPHONE):
                        self._mic_parent = channel.nonce
                    if split and self.receiver.supports(pc_pairing.CLIPBOARD_SYNC):
                        self._sync_parent = channel.nonce
                self._opening = False
                self.peer.stage('frame')
                self._started = time.perf_counter()
                worker = threading.Thread(target=self._decode, args=(packets, wake),
                                          name='Handy desktop decoder', daemon=True)
                worker.start()
                if self.device_hints and not getattr(self.peer, 'temporary', False):
                    device_profiles.remember_host(self.peer.data, self.peer.fingerprint, self.receiver.platform,
                                                  ready.get('device_kind') if channel.device_hints else None,
                                                  background=True)
                take = self._take_media if self.split_input else self._take_commands
                for kind, value in channel.duplex(take, self.peer.cancelled,
                                                  wake, lambda: not packets.full(), desktop_stream=True,
                                                  on_partial=self._receiving):
                    if kind == b'J':
                        if value['type'] == 'ping':
                            self.send(dict(type='pong'))
                        elif value['type'] == 'status':
                            self.record_status(value)
                        elif value['type'] == 'state':
                            self._display_state(value)
                        elif value['type'] == 'display_paused':
                            self._display_paused(value)
                        continue
                    self._queue_picture(kind, value)
        except (OSError, PeerError) as exc:
            # shutdown can race a TLS write already inside the OS. Only a
            # local stop retires this class of error. Denials still propagate.
            reason = self._end_reason(exc, input_worker)
            if isinstance(reason, (DesktopEnded, AccessRevoked, AuthorizationRequired, IdentityChanged)):
                # A decoder failure in cleanup cannot turn this into a retry.
                self.error = reason
                raise reason
            if not self._local_stop.is_set() or not isinstance(reason, (OSError, StreamLost)):
                raise
        finally:
            self.peer.cancel()
            self._discard_login_input()
            if self.input_wake is not None:
                self.input_wake.notify()
            if input_worker is not None and input_worker.is_alive():
                input_worker.join(1)
            if side is not None:
                side.sock.close()
            if self.input_wake is not None:
                self.input_wake.close()
                self.input_wake = None
            self.wake = None
            self._packets = None
            if worker is not None and worker.is_alive():
                try:
                    packets.put_nowait(None)
                except queue.Full:
                    pass  # The active decoder checks cancellation before every read.
                worker.join(.5)
            wake.close()
            if self.error:
                raise self.error
