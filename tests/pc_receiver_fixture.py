"""Deterministic, synthetic 1080p pictures for the opt-in A-066 receiver replay."""

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import io

import av
from PIL import Image, ImageChops, ImageDraw

from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, COPY, PATCH, TILE, TileEncoder
from windows.office_video import _pack_rgb

SIZE = W, H = 1920, 1080
FPS = 60
RATE = 4_096_000
ONE_WAY = 0.002


@dataclass(frozen=True)
class Frame:
    seq: int
    tick: float
    mark: int
    kind: bytes
    chunks: tuple

    @property
    def size(self):
        return sum(len(chunk) + 5 for chunk in self.chunks)


@dataclass
class Scene:
    name: str
    actions: list
    frames: list
    seconds: float
    expected: object = None

    def digest(self):
        digest = hashlib.sha256()
        for frame in self.frames:
            for chunk in frame.chunks:
                digest.update((len(chunk) + 1).to_bytes(4, "big") + frame.kind + chunk)
        return digest.hexdigest()[:20]


def video_due(n):
    # 775ea1d scripts/apple_video_trace.py, video_due(n, clocked=True).
    return n * 0.225 + (n % 31) / (31 * 60)


def read_mark(image):
    if image.size != SIZE:
        raise ValueError("Wrong full-resolution result")
    return sum(1 << bit for bit in range(8) if image.getpixel((48 + 32 * bit, 16))[0] > 127)


def write_mark(image, value):
    for bit in range(8):
        x = 32 + bit * 32
        image.paste("white" if value & (1 << bit) else "black", (x, 0, x + 32, 32))


def gradient():
    # One cell per 8 x 8 group from MacTestPicture.fillVideoPlane.
    return Image.frombytes(
        "RGB",
        (240, 135),
        bytes(value & 255 for y in range(135) for x in range(240) for value in (5 * x + y, 4 * y + x, x + y)),
    )


def video_plane(base, step, mark):
    moved = ImageChops.offset(base, step % 240, (step // 3) % 135)
    image = moved.resize(SIZE, Image.Resampling.NEAREST)
    write_mark(image, mark)
    return image


class AVC:
    """Software Annex B corpus only. No capture, hardware or encoder in timed runs."""

    def __init__(self, size=SIZE):
        self.size = size
        coded = tuple(d + d % 2 for d in size)
        encoder = self.encoder = av.CodecContext.create("libx264", "w")
        encoder.width, encoder.height = coded
        encoder.pix_fmt = "yuv420p"
        encoder.time_base, encoder.framerate = Fraction(1, FPS), Fraction(FPS, 1)
        encoder.bit_rate, encoder.gop_size = RATE, 2 * FPS
        encoder.max_b_frames, encoder.thread_count = 0, 1
        encoder.options = dict(
            preset="veryfast",
            tune="zerolatency",
            profile="baseline",
            **{
                "x264-params": "threads=1:slices=4:repeat-headers=1:annexb=1:"
                "scenecut=0:vbv-maxrate=4096:vbv-bufsize=480"
            },
        )
        encoder.open()
        self.rgb = av.VideoFrame(*coded, "rgb24")
        self.convert = av.video.reformatter.VideoReformatter()

    def frame(self, seq, tick, mark, image):
        _pack_rgb(image, self.rgb)
        frame = self.convert.reformat(self.rgb, format="yuv420p", threads=1)
        frame.pts = seq
        (packet,) = self.encoder.encode(frame)
        data = bytes(packet)
        header = VIDEO_HEADER.pack(1, 2 | int(packet.is_keyframe), seq, *self.size, 0, 0, 0, len(data))
        return Frame(seq, tick, mark, b"H", (header + data,))


def video(short=False, phase_ms=8, packets=None):
    seconds, warm, count = (1, 12, 4) if short else (16, 132, 71)
    actions = [(video_due(n), 120) for n in range(count)]
    applied = [at + ONE_WAY for at, _ in actions]
    frames = []
    if packets is None:
        base, codec = gradient(), AVC()
    elif len(packets) != warm + FPS * seconds:
        raise ValueError("Wrong shared corpus length")
    for n in range(-warm, FPS * seconds):
        tick = n / FPS + phase_ms / 1000
        seq, mark = len(frames) + 1, bisect_right(applied, tick)
        if packets is None:
            frames.append(codec.frame(seq, tick, mark, video_plane(base, seq, mark)))
        else:
            raw = packets[seq - 1]
            if VIDEO_HEADER.unpack_from(raw)[2:5] != (seq, W, H):
                raise ValueError("Bad shared frame index or size")
            frames.append(Frame(seq, tick, mark, b"H", (raw,)))
    return Scene("video", actions, frames, seconds)


def document(offset):
    # A fixed toolbar and sidebar surround a scrolling synthetic document.
    image = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(image)
    for y in range(0, H, 17):
        draw.rectangle((4, y, 79, y + 5), "blue")
    draw.rectangle((83, 8, W - 42, 42), "blue")
    draw.rectangle((83, H - 30, W - 42, H - 11), "blue")
    for y in range(0, H + offset, 13):
        top, bottom = max(57, y - offset), min(H - 38, y - offset + 3)
        if top <= bottom:
            draw.rectangle((83, top, W - 42 - y * 47 % (W // 2), bottom), "black")
    write_mark(image, 0)
    return image


def reset(seq, tick, mark, image):
    tiles = TileEncoder()
    tiles.sequence = seq - 1
    return Frame(seq, tick, mark, b"F", tuple(tiles.encode(image)))


def scroll_frame(seq, tick, mark, image, delta):
    # One verified COPY and PNGs for only the exposed strip and fixed marker.
    x, y, w, h, step = 83, 57, W - 124, H - 94, abs(delta)
    sy, dy, top = (y + step, y, y + h - step) if delta > 0 else (y, y + step, y)
    blocks = []
    for left, row, width, height in ((x, top, w, step), (32, 0, 256, 32)):
        for start in range(left, left + width, TILE):
            end = min(start + TILE, left + width)
            buffer = io.BytesIO()
            image.crop((start, row, end, row + height)).save(buffer, "PNG", compress_level=1)
            data = buffer.getvalue()
            blocks.append(PATCH.pack(start, row, end - start, height, len(blocks) + 1, len(data)) + data)
    header = HEADER.pack(1, 2, seq, W, H, 0, 0, 0, 1, len(blocks))
    return Frame(seq, tick, mark, b"F", (header + COPY.pack(x, sy, x, dy, w, h - step) + b"".join(blocks),))


def motion(name):
    left = document(0)
    frames = [reset(1, -0.35, 0, left)]
    if name == "space":
        actions = [(0.0, 39), (0.75, 37)]
        right = document(37)
        codec = AVC()
        for n in range(48):
            side, index = divmod(n, 24)
            tick = actions[side][0] + 0.008 + index / FPS
            x = W * ((23 - index) if side else (index + 1)) // 24
            image = Image.new("RGB", SIZE)
            image.paste(left, (-x, 0))
            image.paste(right, (W - x, 0))
            write_mark(image, n + 1)
            frames.append(codec.frame(n + 2, tick, n + 1, image))
        # A stopped desktop must be able to return to an exact tile image.
        frames.append(reset(50, 1.30, 48, image))
        return Scene(name, actions, frames, 1.6, image)
    units, step = (120, 32) if name == "scroll" else (10, 4)
    offset, actions = 0, []
    for n in range(48):
        sign = 1 if n < 24 else -1
        actions.append((n / FPS, sign * units))
        offset += sign * step
        image = document(offset)
        write_mark(image, n + 1)
        frames.append(scroll_frame(n + 2, n / FPS + 0.008, n + 1, image, sign * step))
    return Scene(name, actions, frames, 1.10, image)


def deliveries(frames, down_kbps):
    """Serialize framed application bytes. No TLS, tunnels, TCP or host feedback."""
    free, budget = float("-inf"), float("-inf")
    for frame in frames:
        # 4096 kbit/s token bucket, 64 KiB burst. Account for every fragment.
        budget = max(budget, frame.tick - 65536 * 8 / RATE) + frame.size * 8 / RATE
        depart = max(frame.tick, budget)
        free = max(free, depart) + frame.size * 8 / (down_kbps * 1000)
        yield free + ONE_WAY, frame
