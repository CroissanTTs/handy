"""CPU-only synthetic H.264 encode/decode; never capture a real desktop."""
import io
import random

import av
import pytest
from PIL import Image, ImageDraw

from windows.office_video import H264Encoder, _pack_rgb


@pytest.mark.parametrize('size', [(2, 2), (322, 182), (640, 360), (1278, 720), (1920, 1080)])
def test_chunked_plane_and_reuse_preserve_every_rgb_row(size):
    frame = av.VideoFrame(*size, format='rgb24')
    for n in (0, 1):
        raw = random.Random(n).randbytes(3 * size[0] * size[1])
        _pack_rgb(Image.frombytes('RGB', size, raw), frame)
        plane = frame.planes[0]
        assert Image.frombytes('RGB', size, plane, 'raw', 'RGB', plane.line_size, 1).tobytes() == raw


def test_partial_rgb_write_recovers_same_access_units_and_stays_on_fallback(monkeypatch):
    from windows import office_video
    enc = H264Encoder(641, 361)
    ref = H264Encoder(641, 361)
    ref._pack = False
    failures = []
    def incompatible(image, frame):
        failures.append(1)
        memoryview(frame.planes[0])[:50] = bytes(50)
        raise ValueError('Simulated unavailable raw encoder')
    try:
        for n, image in enumerate(clip(641, 361, 6)):
            if n == 2:
                assert enc._pack
                monkeypatch.setattr(office_video, '_pack_rgb', incompatible)
            assert enc.encode(image) == ref.encode(image)
        assert not enc._pack and failures == [1]
    finally:
        enc.close()
        ref.close()
    assert enc._rgb is ref._rgb is None


def clip(width=321, height=181, count=45):
    for index in range(count):
        image = Image.new('RGB', (width, height), '#18344a')
        draw = ImageDraw.Draw(image)
        for x in range(0, width, 12):
            draw.line((x, 0, x, height), fill='#425a70')
        draw.rectangle((index * 3, 20, index * 3 + 90, 130), fill='#e9aa44')
        yield image


def test_cpu_annex_b_roundtrip_odd_padding_and_synthetic_byte_comparison():
    encoder = H264Encoder(321, 181)
    decoder = av.CodecContext.create('h264', 'r')
    encoded, jpeg_bytes, decoded = [], 0, []
    for image in clip():
        unit = encoder.encode(image)
        assert unit.startswith(b'\0\0\0\1')
        encoded.append(unit)
        decoded.extend(decoder.decode(av.Packet(unit)))
        stream = io.BytesIO()
        image.save(stream, 'JPEG', quality=85, subsampling=0)
        jpeg_bytes += len(stream.getvalue())
    encoder.close()
    assert len(decoded) == 45
    assert {(frame.width, frame.height) for frame in decoded} == {(322, 182)}
    assert len(b''.join(encoded)) < jpeg_bytes  # Synthetic clip only, no real-video claim.
    assert decoded[0].key_frame and not decoded[1].key_frame
    assert decoder.profile == 'Constrained Baseline'
    encoder.close()
    with pytest.raises(RuntimeError):
        encoder.encode(next(clip()))


@pytest.mark.parametrize('width,height', [(0, 10), (4097, 10), (4096, 4096)])
def test_reject_invalid_dimensions(width, height):
    with pytest.raises(ValueError):
        H264Encoder(width, height)


def test_reject_size_change_before_encode():
    encoder = H264Encoder(80, 80)
    try:
        with pytest.raises(ValueError):
            encoder.encode(Image.new('RGB', (81, 80)))
    finally:
        encoder.close()


def test_cpu_gop_emits_periodic_idr_with_repeat_headers():
    encoder = H264Encoder(80, 80, fps=5)
    decoder = av.CodecContext.create('h264', 'r')
    frames = []
    try:
        for index in range(12):
            unit = encoder.encode(Image.new('RGB', (80, 80), (index * 10, 20, 30)))
            frames.extend(decoder.decode(av.Packet(unit)))
            if index in (0, 10):
                # Periodic IDRs are independently decodable with in-band SPS/PPS.
                independent = av.CodecContext.create('h264', 'r').decode(av.Packet(unit))
                assert len(independent) == 1 and independent[0].key_frame
        assert [index for index, frame in enumerate(frames) if frame.key_frame] == [0, 10]
    finally:
        encoder.close()


@pytest.mark.parametrize('strategy,limit,sampling,expected', [
    ('auto', 4096, 60, 45), ('video', 4096, 60, 60),
    ('video', 4096, 48, 45), ('auto', 4096, 35, 30),
    ('auto', 2048, 60, 30), ('video', 512, 60, 30)])
def test_rate_control_only_accelerates_on_high_bandwidth_and_healthy_feedback(
        strategy, limit, sampling, expected):
    from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER
    e = AdaptiveEncoder(enable_video=True)
    e.configure_strategy(strategy, limit)
    e.policy.fps, e.policy.quality = sampling, 92
    image = Image.new('RGB', (640, 360), (130, 34, 180))
    cursor = (0, 0, False)
    try:
        _, first = e._h264(image, cursor, 0)[0]
        assert first[1] == 3
        assert e.video_encoder.codec.framerate == e.video_fps == expected
        e.policy.fps = 30
        assert e._h264(image, cursor, .05)[0][1][1] == 2
        assert e.video_fps == expected
        _, next_packet = e._h264(image, cursor, 2.01)[0]
        assert next_packet[1] == (2 if expected == 30 else 3)
        assert e.video_fps == 30
        e.policy.drained(65536, .8)
        _, recovery = e._h264(image, cursor, 2.02)[0]
        assert recovery[1] == 3 and e.video_parameters[2] == 500000
        assert e.video_fps == 30
        picture, = av.CodecContext.create('h264', 'r').decode(av.Packet(recovery[VIDEO_HEADER.size:]))
        assert (picture.width, picture.height) == image.size
    finally:
        e.close()
