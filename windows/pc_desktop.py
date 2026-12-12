"""Windows LRO desktop. Decode every delta, publish only complete frames to Tk."""
import io
import queue

from PIL import Image

from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, COPY, PATCH, TILE, MAX_FRAME
from windows.office_input_queue import LatestInputQueue
from windows.pc_client import PeerError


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


class VideoError(Exception):
    pass


class Decoder:
    def __init__(self):
        self.canvas = self.snapshot = self.video = self.partial = None
        self.tiles = {}
        self.dirty = False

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
                self.video = None
            if self.canvas is None or self.canvas.size != size:
                raise PeerError('缺少首帧')
            copies, patches = counts
            if copies > 1 or patches > 4096:
                raise PeerError('画面块数量异常')
            offset = HEADER.size
            for _ in range(copies):
                sx, sy, dx, dy, cw, ch = COPY.unpack_from(raw, offset)
                offset += COPY.size
                part = self.canvas.crop(rectangle(sx, sy, cw, ch, w, h))
                self.canvas.paste(part, rectangle(dx, dy, cw, ch, w, h))
            for _ in range(patches):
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
            if offset != len(raw):
                raise PeerError('画面数据不完整')
            self.dirty |= bool(copies or patches)
            if not flags & 2:
                self.partial = seq
                return None
            self.partial = None
            if self.dirty:
                self.snapshot = self.canvas.copy()
                self.dirty = False
        else:
            payload = raw[header.size:]
            if not flags & 2 or len(payload) != counts[0]:
                raise PeerError('视频包不完整')
            if kind == b'V':
                self.video = None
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
            self.video.thread_count = 1
        frame, = self.video.decode(av.Packet(raw))
        if frame.width != w + w % 2 or frame.height != h + h % 2:
            raise ValueError()
        plane = frame.reformat(format='rgb24').planes[0]
        return Image.frombytes('RGB', (w, h), bytes(plane), 'raw', 'RGB', plane.line_size, 1)


class Desktop:
    def __init__(self, peer):
        self.peer = peer
        self.commands = LatestInputQueue(256)
        self.frames = queue.Queue(1)
        self.status = {}
        self.error = None

    def send(self, event):
        if not self.peer.cancelled.is_set():
            try:
                self.commands.put_nowait(event)
            except queue.Full:
                self.error = PeerError('网络拥堵，已断开以释放按键')
                self.peer.cancel()

    def run(self, config):
        decoder = Decoder()
        channel = self.peer.connect('adaptive-v3')
        try:
            with channel.sock:
                channel.send(config)
                channel.receive('ready')
                fallback = False
                for kind, value in channel.duplex(self.commands, self.peer.cancelled):
                    if kind == b'J':
                        if value['type'] == 'ping':
                            self.send(dict(type='pong'))
                        elif value['type'] == 'status':
                            self.status = value
                        continue
                    try:
                        frame = decoder.decode(kind, value)
                    except VideoError:
                        if not fallback:
                            self.send(dict(type='video_error'))
                            fallback = True
                        continue
                    if frame is None:
                        continue
                    if kind != b'H':
                        fallback = False
                    self.send(dict(type='ack', sequence=frame[0]))
                    try:
                        self.frames.get_nowait()
                    except queue.Empty:
                        pass
                    self.frames.put_nowait(frame)
        finally:
            self.peer.cancel()
            if self.error:
                raise self.error
