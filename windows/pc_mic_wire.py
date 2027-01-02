"""A-085 raw Opus. M and R belong only on a bound microphone side channel."""
from collections import deque
from fractions import Fraction
import math
import struct

RATE = 48000
SAMPLES = 960
PCM_BYTES = SAMPLES * 2
FRAME = .020
WINDOW = 6
AGE = .060
GAP = .160
_LIMIT = 512
_HEADER = struct.Struct('!IcI')


def _number(n):
    if type(n) is not int or not 0 <= n <= 0xffffffff:
        raise ValueError('invalid sequence')
    return n


def _step(n, previous):
    delta = _number(n) - (previous or 0)
    if (previous is None and n != 0) or (previous is not None and not 1 <= delta <= WINDOW):
        raise ValueError('stale sequence')
    return delta


def _opus(payload):
    if not 1 <= len(payload) <= _LIMIT or payload[0] & 7:
        raise ValueError('invalid mono packet')
    config = payload[0] >> 3
    twenty = config % 4 == 1 if config < 12 else config % 2 == 1 if config < 16 else config % 4 == 3
    if not twenty:
        raise ValueError('invalid duration')
    return payload


def frame(n, payload):
    return _HEADER.pack(5 + len(_opus(payload)), b'M', _number(n)) + payload


def body_size(header):
    if len(header) != 5 or header[4:5] != b'M':
        raise ValueError('expected audio')
    count = int.from_bytes(header[:4], 'big')
    if not 6 <= count <= 5 + _LIMIT:
        raise ValueError('invalid frame size')
    return count - 1


def unpack_frame(data):
    if len(data) != 5 + body_size(data[:5]):
        raise ValueError('truncated or trailing audio')
    return int.from_bytes(data[5:9], 'big'), _opus(data[9:])


def ack(n):
    return _HEADER.pack(5, b'R', _number(n))


def unpack_ack(data):
    if len(data) != 9 or data[:5] != b'\0\0\0\5R':
        raise ValueError('invalid receipt')
    return int.from_bytes(data[5:], 'big')


class Window:
    """Numbers only. Ignore missed capture slots, never queue a recording."""
    def __init__(self):
        self.pending = deque()
        self.last = None

    def admit(self, number):
        _step(number, self.last)
        if len(self.pending) >= WINDOW:
            return False
        self.last = number
        self.pending.append(number)
        return True

    def confirm(self, number):
        if not self.pending or self.pending[0] != _number(number):
            raise ValueError('unexpected receipt')
        self.pending.popleft()


class Clock:
    """Tolerate clock drift without treating old samples as fresh."""
    def __init__(self):
        self.last = None
        self.arrived = self.delivered = self.expected = 0.

    def accept(self, number, now):
        delta = _step(number, self.last)
        due = now if self.last is None else self.expected + delta * FRAME
        fresh = now - due <= AGE
        if (not math.isfinite(now) or now < self.arrived or now < due - AGE
                or self.last is not None and now - self.arrived > GAP
                or not fresh and now - self.delivered > GAP):
            raise ValueError('stale microphone')
        self.last, self.arrived = number, now
        self.expected = due + min(.00002, max(-.00002, now - due))
        if fresh:
            self.delivered = now
        return fresh


class Encoder:
    def __init__(self):
        import av
        codec = av.CodecContext.create('libopus', 'w')
        codec.sample_rate, codec.layout, codec.format = RATE, 'mono', 's16'
        codec.bit_rate, codec.time_base = 28000, Fraction(1, RATE)
        codec.options = {'application': 'voip', 'frame_duration': '20'}
        codec.open()
        if codec.frame_size != SAMPLES:
            raise ValueError('unsupported audio frame size')
        self.codec = codec

    def __call__(self, pcm):
        import av
        if len(pcm) != PCM_BYTES:
            raise ValueError('invalid capture size')
        audio = av.AudioFrame(format='s16', layout='mono', samples=SAMPLES)
        audio.sample_rate = RATE
        audio.planes[0].update(pcm)
        packet, = self.codec.encode(audio)
        return _opus(bytes(packet))


class Decoder:
    def __init__(self):
        import av
        codec = av.CodecContext.create('opus', 'r')
        # Raw packets, mono with no Ogg pre-skip. Never accept stream parameters from a peer.
        codec.extradata = b'OpusHead' + struct.pack('<BBHIhB', 1, 1, 0, RATE, 0, 0)
        codec.open()
        self.codec = codec
        self.convert = av.AudioResampler(format='s16', layout='mono', rate=RATE)

    def __call__(self, packet):
        import av
        decoded, = self.codec.decode(av.Packet(_opus(packet)))
        if decoded.samples != SAMPLES or decoded.sample_rate != RATE or len(decoded.layout.channels) != 1:
            raise ValueError('unexpected audio format')
        audio, = self.convert.resample(decoded)
        if audio.samples != SAMPLES:
            raise ValueError('invalid audio length')
        return bytes(audio.planes[0])[:PCM_BYTES]
