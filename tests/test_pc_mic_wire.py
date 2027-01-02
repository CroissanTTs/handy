"""Apple 105 interoperability. Synthetic PCM only, never opens a device."""
import base64
import json
import math
import struct
from pathlib import Path

import pytest

from windows import pc_mic_wire as wire

ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'protocol'
APPLE = json.loads((ROOT / 'mic-opus-v1.json').read_bytes())


def tone(seq):
    return struct.pack('<960h', *(int(8192 * math.sin(n * math.tau * 400 / 48000))
                                if seq >= 3 else 0 for n in range(960)))


def verify(packets):
    decode = wire.Decoder()
    for seq, (m, r) in enumerate(packets):
        assert wire.unpack_ack(r) == seq
        assert r == wire.ack(seq)
        number, opus = wire.unpack_frame(m)
        assert seq == number
        assert wire.frame(seq, opus) == m
        pcm = decode(opus)
        signal = [s / 32768 for s in struct.unpack('<960h', pcm)]
        energy = math.sqrt(sum(s*s for s in signal) / len(signal))
        if seq < 3:
            assert energy < .003
        if seq >= 5:
            assert .09 < energy < .32
            assert 6 <= sum(a <= 0 < b for a, b in zip(signal, signal[1:])) <= 10


def vector(doc):
    return [(base64.b64decode(p['m_base64']), base64.b64decode(p['r_base64']))
            for p in doc['packets']]


def test_apple_to_windows():
    verify(vector(APPLE))


def test_windows_peer_fixture():
    verify(vector(json.loads((ROOT / 'mic-opus-windows-v1.json').read_bytes())))


def test_windows_roundtrip():
    encode = wire.Encoder()
    verify([(wire.frame(i, encode(tone(i))), wire.ack(i)) for i in range(9)])
    for pcm in (b'', bytes(1919), bytes(1921)):
        with pytest.raises(ValueError):
            encode(pcm)


@pytest.mark.parametrize('bad', APPLE['reject'], ids=lambda p: p['reason'])
def test_reject(bad):
    with pytest.raises(ValueError):
        if 'm_base64' in bad:
            wire.unpack_frame(base64.b64decode(bad['m_base64']))
        else:
            wire.unpack_ack(base64.b64decode(bad['r_base64']))


def test_bounds():
    for n in (True, -1, 2**32, 1.2):
        with pytest.raises(ValueError):
            wire.ack(n)
    for n in (0, 5, 518, 2**32-1):
        with pytest.raises(ValueError):
            wire.body_size(struct.pack('!Ic', n, b'M'))
    assert wire.body_size(b'\0\0\2\5M') == 516
    assert wire.unpack_ack(wire.ack(2**32-1)) == 2**32-1
    for p in (b'', b'\xf8' * 513, b'\xf9', b'\xfc'):
        with pytest.raises(ValueError):
            wire.frame(0, p)


def test_window():
    w = wire.Window()
    for n in range(6):
        assert w.admit(n)
    assert not w.admit(6)
    with pytest.raises(ValueError):
        w.confirm(5)
    w.confirm(0)
    assert w.admit(7)
    for n in [1, 2, 3, 4, 5, 7]:
        w.confirm(n)
    for n in (0, 7, 14, 2**32):
        with pytest.raises(ValueError):
            w.admit(n)
    with pytest.raises(ValueError):
        w.confirm(7)


def test_local_clock():
    clock = wire.Clock()
    assert clock.accept(0, 20)
    assert clock.accept(1, 20.02)
    assert not clock.accept(2, 20.11)  # delayed speech is never replayed
    assert clock.accept(3, 20.115)
    assert clock.accept(9, 20.18)
    for seq, when in ((9, 20.18), (10, 20.17), (15, 20.19), (10, 20.35),
                      (16, 20.32), (10, math.nan), (10, math.inf)):
        with pytest.raises(ValueError):
            clock.accept(seq, when)
    with pytest.raises(ValueError):
        wire.Clock().accept(1, 1)


def test_unbroken_but_stale_speech_ends_channel():
    clock = wire.Clock()
    assert clock.accept(0, 0)
    assert not clock.accept(1, .10)
    assert not clock.accept(2, .14)
    with pytest.raises(ValueError):
        clock.accept(3, .17)
