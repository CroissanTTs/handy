"""Windows LRO desktop. Decode every delta, publish only complete frames to Tk."""
from collections import OrderedDict, deque
import io
import queue
import threading
import time
import weakref

from PIL import Image

from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, COPY, PATCH, TILE, MAX_FRAME
from windows.office_input_queue import LatestInputQueue
from windows.pc_client import PeerError, StreamWake
from windows.pc_controls import fit


def configuration(strategy='auto', adapt=False, rate=4096):
    return dict(type='config', width=1920, height=1080, display=True, adapt=adapt,
                video=strategy != 'office', strategy=strategy, rate_kbps=rate, role='display')


def rectangle(x, y, w, h, width, height):
    if not (w > 0 and h > 0 and x + w <= width and y + h <= height):
        raise PeerError('画面区域越界')
    return x, y, x + w, y + h


def pixels(raw, fmt, size):
    with Image.open(io.BytesIO(raw), formats=[fmt]) as image:
        if image.size != size:
            raise PeerError('图像尺寸异常')
        return image.convert('RGB')


def update_box(image, previous, size):
    """Bound a delta in display pixels, only if its exact base is visible."""
    delta = getattr(image, '_handy_delta', None)
    if previous is None or delta is None or delta[0]() is not previous:
        return None
    x0, y0, x1, y1 = delta[1]
    width, height = size
    if size != image.size:
        # The scaled image uses a bilinear filter. Include a full sample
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


class VideoError(Exception):
    pass


class ReceiverFeatures:
    """Optional UI hints. The host still enforces its own permissions."""
    def __init__(self, ready=None):
        ready = ready or {}
        self.platform = ready.get('platform', '')
        features = ready.get('capabilities')
        if 'capabilities' in ready:
            if (not isinstance(features, list) or len(features) > 64
                    or any(not isinstance(name, str) or len(name) > 64 for name in features)):
                raise PeerError('接收端功能列表无效')
            self.features = frozenset(features)
        else:
            self.features = None
        limit = ready.get('fps_limit')
        self.fps_limit = limit if type(limit) is int and 0 < limit <= 240 else None

    def supports(self, name):
        if self.features is not None:
            return name in self.features
        # The early four-fps Apple prototype closes its stream on a second
        # config. Do not infer a keyboard mapping from a frame rate.
        if self.platform == 'macos' or (self.fps_limit == 4 and not self.platform):
            return name == 'input'
        return name in ('input', 'files-v1', 'clipboard-v1', 'display-mode', 'reconfigure', 'h264')


class Decoder:
    def __init__(self):
        self.canvas = self.snapshot = self.video = self.partial = None
        self._native_frame = None
        self._rgb = self._scaled_rgb = None
        self.tiles = {}
        self.dirty = False
        self._box = None

    def _changed(self, box):
        if self._box is None:
            self._box = box
        else:
            l, t, r, b = self._box
            self._box = min(l, box[0]), min(t, box[1]), max(r, box[2]), max(b, box[3])

    def decode(self, kind, raw):
        header = HEADER if kind == b'F' else VIDEO_HEADER
        if not header.size <= len(raw) <= MAX_FRAME:
            raise PeerError('画面包长度异常')
        version, flags, seq, w, h, x, y, visible, *counts = header.unpack_from(raw)
        if (version != 1 or flags > 3 or visible > 1 or x >= w or y >= h
                or max(w, h) > 4096 or w * h > 8847360):
            raise PeerError('画面参数异常')
        if self.partial is not None and (kind != b'F' or self.partial != seq or flags & 1):
            raise PeerError('画面分片不连续')
        size = (w, h)
        if kind == b'F':
            if flags & 1:
                self.canvas = Image.new('RGB', size)
                self.tiles.clear()
                self.dirty = True
                self._box = (0, 0, w, h)
                self.video = None
            if self.canvas is None or self.canvas.size != size:
                raise PeerError('缺少首帧')
            copies, patches = counts
            if copies > 1 or patches > 4096:
                raise PeerError('画面块数量异常')
            # A queued JPEG, AVC or tile snapshot can still be on the UI
            # thread. Detach exactly once, only when a delta writes pixels.
            if (copies or patches) and self.canvas is self.snapshot:
                self.canvas = self.canvas.copy()
            offset = HEADER.size
            for _ in range(copies):
                if offset + COPY.size > len(raw):
                    raise PeerError('画面复制块不完整')
                sx, sy, dx, dy, cw, ch = COPY.unpack_from(raw, offset)
                offset += COPY.size
                part = self.canvas.crop(rectangle(sx, sy, cw, ch, w, h))
                target = rectangle(dx, dy, cw, ch, w, h)
                self.canvas.paste(part, target)
                self._changed(target)
            for _ in range(patches):
                if offset + PATCH.size > len(raw):
                    raise PeerError('画面块头不完整')
                px, py, tw, th, cid, length = PATCH.unpack_from(raw, offset)
                offset += PATCH.size
                box = rectangle(px, py, tw, th, w, h)
                if not 1 <= cid <= 256 or max(tw, th) > TILE or offset + length > len(raw):
                    raise PeerError('无效的画面块')
                if length:
                    self.tiles[cid] = pixels(raw[offset:offset+length], 'PNG', (tw, th))
                    offset += length
                tile = self.tiles.get(cid)
                if tile is None or tile.size != (tw, th):
                    raise PeerError('图像缓存不匹配')
                self.canvas.paste(tile, box)
                self._changed(box)
            if offset != len(raw):
                raise PeerError('画面数据不完整')
            self.dirty |= bool(copies or patches)
            if not flags & 2:
                self.partial = seq
                return None
            self.partial = None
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
            if kind == b'V':
                self.video = None
                self._native_frame = None
                self.canvas = pixels(payload, 'JPEG', size)
            elif kind == b'H':
                try:
                    self.canvas = self.h264(payload, w, h, flags & 1)
                except Exception as exc:
                    self.video = None
                    raise VideoError() from exc
            else:
                raise PeerError('未知的画面格式')
            self.tiles.clear()
            self.snapshot = self.canvas
        return seq, self.snapshot, (x, y, bool(visible))

    def h264(self, raw, w, h, reset):
        import av
        if reset:
            self.video = av.CodecContext.create('h264', 'r')
            # Slice threading keeps one-picture-in/one-picture-out latency.
            self.video.thread_count = 2
            self.video.thread_type = 'SLICE'
            self._rgb = av.video.reformatter.VideoReformatter()
            self._scaled_rgb = av.video.reformatter.VideoReformatter()
        frame, = self.video.decode(av.Packet(raw))
        if frame.width != w + w % 2 or frame.height != h + h % 2:
            raise ValueError()
        self._native_frame = frame
        plane = self._rgb.reformat(frame, format='rgb24', threads=2).planes[0]
        return Image.frombytes('RGB', (w, h), plane, 'raw', 'RGB', plane.line_size, 1)

    def preview(self, size):
        """Prepare the exact viewport on the decoder thread. Preserve the full canvas."""
        if self.snapshot.size == size:
            return self.snapshot
        frame = self._native_frame
        if frame is not None and (frame.width, frame.height) == self.snapshot.size:
            try:
                scaled = self._scaled_rgb.reformat(frame, width=size[0], height=size[1],
                                                    format='rgb24', interpolation='BILINEAR', threads=2)
                plane = scaled.planes[0]
                return Image.frombytes('RGB', size, plane, 'raw', 'RGB', plane.line_size, 1)
            except (ValueError, OverflowError, RuntimeError):
                pass
        # Odd frame dimensions can include a padded row/column in the video.
        return self.snapshot.resize(size, Image.Resampling.BILINEAR)


class Desktop:
    def __init__(self, peer, *, ack_on_paint=False):
        self.peer = peer
        self.commands = LatestInputQueue(256)
        self.frames = queue.Queue(1)
        self.status = {}
        self.receiver = ReceiverFeatures()
        self.codec = ''
        self.error = None
        self.wake = None
        self.ack_on_paint = ack_on_paint
        self.viewport = None
        self.preview = None, None
        self._lock = threading.Lock()
        self._pending = OrderedDict()
        self._shown = deque(maxlen=240)
        self._started = time.perf_counter()
        self._media = self._skipped = 0

    def send(self, event):
        action = event.get('type')
        if action == 'config' and not self.receiver.supports('reconfigure'):
            return
        if action not in ('ack', 'pong', 'video_error', 'stop', 'config') and not self.receiver.supports('input'):
            return
        if not self.peer.cancelled.is_set():
            try:
                self.commands.put_nowait(event)
                wake = self.wake
                if wake:
                    wake.notify()
            except queue.Full:
                self.error = PeerError('网络拥堵，已断开以释放按键')
                self.peer.cancel()

    def presented(self, sequence):
        """Confirm an applied frame cumulatively. Never ACK a resize or stale callback."""
        now = time.perf_counter()
        with self._lock:
            if sequence not in self._pending or self.peer.cancelled.is_set():
                return False
            while self._pending:
                key, (received, decode) = self._pending.popitem(last=False)
                if key == sequence:
                    break
            self._shown.append((now, now - received, decode))
        self.send(dict(type='ack', sequence=sequence))
        return True

    def metrics(self):
        now = time.perf_counter()
        with self._lock:
            while self._shown and self._shown[0][0] <= now - 2:
                self._shown.popleft()
            count = len(self._shown)
            interval = max(.25, min(2, now - self._started))
            return dict(fps=round(count / interval),
                        local_ms=round(1000 * sum(f[1] for f in self._shown) / max(1, count)),
                        decode_ms=round(1000 * sum(f[2] for f in self._shown) / max(1, count)),
                        skipped=self._skipped, media_bytes=self._media)

    def _decode(self, packets, wake):
        decoder = Decoder()
        fallback = False
        decode = 0
        try:
            while not self.peer.cancelled.is_set():
                item = packets.get()
                if item is None:
                    return
                wake.notify()
                kind, value, received = item
                start = time.perf_counter()
                try:
                    frame = decoder.decode(kind, value)
                except VideoError:
                    if not fallback:
                        self.send(dict(type='video_error'))
                        fallback = True
                    decode = 0
                    continue
                decode += time.perf_counter() - start
                if frame is None:
                    continue
                # A cursor packet can overlay JPEG/AVC without changing pixels.
                if kind != b'F' or len(value) > HEADER.size or value[1] & 1:
                    self.codec = {b'H': 'h264', b'V': 'jpeg', b'F': 'png'}[kind]
                if kind != b'H':
                    fallback = False
                viewport = self.viewport
                if viewport and min(viewport) > 1:
                    size = fit(frame[1].size, viewport)[2:]
                    source, scaled = self.preview
                    if size == frame[1].size:
                        self.preview = None, None
                    elif source is not frame[1] or scaled.size != size:
                        self.preview = frame[1], decoder.preview(size)
                # Only replace completed snapshots. All reference frames and
                # tile fragments reach the decoder, in order, before this point.
                try:
                    stale = self.frames.get_nowait()
                except queue.Empty:
                    stale = None
                with self._lock:
                    if stale is not None:
                        self._pending.pop(stale[0], None)
                        self._skipped += 1
                    self._pending[frame[0]] = received, decode
                    if len(self._pending) > 64:
                        self._pending.popitem(last=False)
                decode = 0
                self.frames.put_nowait(frame)
                if not self.ack_on_paint:
                    self.presented(frame[0])
        except Exception as exc:
            self.error = exc if isinstance(exc, PeerError) else PeerError('画面解码失败')
            self.peer.cancel()
            wake.notify()

    def run(self, config):
        channel = self.peer.connect('adaptive-v3')
        packets = queue.Queue(maxsize=4)
        wake = self.wake = StreamWake()
        worker = None
        try:
            with channel.sock:
                channel.send(config)
                ready = channel.receive('ready')
                if ready.get('codec') != 'adaptive-v3' or ready.get('tile') != 64:
                    raise PeerError('接收端没有启用兼容的桌面协议')
                self.receiver = ReceiverFeatures(ready)
                self._started = time.perf_counter()
                worker = threading.Thread(target=self._decode, args=(packets, wake),
                                          name='Handy desktop decoder', daemon=True)
                worker.start()
                for kind, value in channel.duplex(self.commands, self.peer.cancelled,
                                                  wake, lambda: not packets.full()):
                    if kind == b'J':
                        if value['type'] == 'ping':
                            self.send(dict(type='pong'))
                        elif value['type'] == 'status':
                            self.status = value
                        continue
                    with self._lock:
                        self._media += len(value) + 5
                    packets.put_nowait((kind, value, time.perf_counter()))
        finally:
            self.peer.cancel()
            self.wake = None
            if worker is not None and worker.is_alive():
                try:
                    packets.put_nowait(None)
                except queue.Full:
                    pass  # The active decoder checks cancellation before every read.
                worker.join(.5)
            wake.close()
            if self.error:
                raise self.error
