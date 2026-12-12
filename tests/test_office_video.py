"""CPU-only synthetic H.264 encode/decode; never capture a real desktop."""
import io

import av
import pytest
from PIL import Image, ImageDraw

from windows.office_video import H264Encoder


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
