"""Measure decoded pixels across a moving mobile desktop. No capture, GPU or network."""
import random
import re
import statistics

import av
from PIL import Image, ImageChops, ImageDraw, ImageStat
import pytest

from windows.office_adaptive import AdaptiveEncoder, SCALED_VIDEO_HEADER, VIDEO_HEADER
from windows.office_budget import DEFAULT_BURST_BYTES


def moving_lines():
    # Dark 21:9 desktop with fine bright lines. A constant mean makes a
    # single bright frame visible even if most of the video is correct.
    image = Image.new('RGB', (2560, 1080), (28, 28, 28))
    draw = ImageDraw.Draw(image)
    for y in range(0, image.height, 7):
        draw.line((0, y, image.width, y), fill=(120, 120, 120))
    for x in range(0, image.width, 13):
        draw.line((x, 0, x, image.height), fill=(66, 66, 66))
    return image


def expected_luma(picture, size):
    return picture.resize(size, Image.Resampling.BILINEAR).convert('L').point(
        [16 + round(x * 219 / 255) for x in range(256)])


def luma(frame):
    plane = frame.planes[0]
    return Image.frombytes('L', (frame.width, frame.height), bytes(plane), 'raw', 'L', plane.line_size, 1)


def mobile(compact):
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.regions = encoder.mobile_60 = True
    encoder.configure_strategy('auto', 4096, compact)
    return encoder


@pytest.mark.parametrize('compact', [False, True])
def test_low_rate_wallpaper_keeps_brightness_and_detail_through_refresh(compact, monkeypatch):
    encoder = mobile(compact)
    # A low delivery ceiling with the normal 30 fps clock is distinct from
    # the 12 fps emergency path. Either can occur at the same 4096 setting.
    monkeypatch.setattr(encoder.policy, 'video_limit', lambda: 500_000)
    source = moving_lines()
    size = (1706, 720) if compact else source.size
    header = SCALED_VIDEO_HEADER if compact else VIDEO_HEADER
    decoder = av.CodecContext.create('h264', 'r')
    decoder.thread_count = 2
    mean = ImageStat.Stat(expected_luma(source, size)).mean[0]
    bias, errors, peaks, keys = [], [], [], []
    try:
        for index in range(135):
            shift = 2 * (index % 16)
            picture = ImageChops.offset(source, shift, 0)
            [(kind, packet)] = encoder._h264(picture, (0, 0, False), index / 30)
            assert (kind, packet[0], packet[1]) == (b'H', 2 if compact else 1, 3 if index == 0 else 2)
            assert encoder.video_parameters == (*size, 500_000) and encoder.video_fps == 30
            frame, = decoder.decode(av.Packet(packet[header.size:]))
            if frame.key_frame:
                keys.append(index)
            peaks.append(len(packet))
            if index and not (44 <= index <= 70 or 104 <= index <= 134):
                continue
            decoded = luma(frame)
            bias.append(abs(ImageStat.Stat(decoded).mean[0] - mean))
            # Compare edges at their current positions, including the fractional
            # shift in the compact raster. Repeated stills could otherwise pass.
            expected = expected_luma(picture, size)
            errors.append(ImageStat.Stat(ImageChops.difference(decoded, expected)).mean[0])
    finally:
        encoder.close()
    assert max(bias) < 9
    steady = errors[1:]
    assert max(steady) < statistics.median(steady) + 4
    assert keys == [0]
    assert max(peaks) < DEFAULT_BURST_BYTES


@pytest.mark.parametrize('compact', [False, True])
def test_mobile_refresh_never_pairs_parameter_sets_with_predicted_slices(compact):
    # OfficeVideoFrame rejects SPS or PPS on a non-IDR. FFmpeg alone accepts
    # this, so successful CPU decoding isn't enough to prove compatibility.
    encoder = mobile(compact)
    encoder.policy.drained(8192, .5)
    header = SCALED_VIDEO_HEADER if compact else VIDEO_HEADER
    decoder = av.CodecContext.create('h264', 'r')
    try:
        for index in range(100):  # Cross two refresh intervals at 12 fps.
            img = Image.new('RGB', (832, 720), (index * 4, 100, 40))
            [(kind, body)] = encoder._h264(img, (0, 0, False), index / 12)
            assert kind == b'H' and encoder.video_fps == 12
            unit = body[header.size:]
            types = {nal[0] & 31 for nal in re.findall(rb'\x00\x00\x01(.)', unit, re.S)}
            if index == 0:
                assert body[1] == 3 and {7, 8, 5} <= types
            else:
                assert body[1] == 2 and 1 in types and types.isdisjoint({7, 8, 5})
                if index in (48, 96):
                    assert 6 in types  # Recovery point SEI, not a disabled refresh.
            assert len(decoder.decode(av.Packet(unit))) == 1
    finally:
        encoder.close()


@pytest.mark.parametrize('emergency', [False, True])
def test_4k_first_picture_respects_dark_background_and_burst_limit(emergency, monkeypatch):
    # A star field has enough isolated highlights to exhaust the initial
    # rate-control allowance even when the full 64 KiB burst is available.
    size = (3840, 2160)
    source = Image.frombytes('L', size, random.Random(120).randbytes(size[0] * size[1]))
    source = source.point([250 if value < 26 else 5 for value in range(256)])
    target = 16 + ImageStat.Stat(source).mean[0] * 219 / 255
    encoder = mobile(False)
    monkeypatch.setattr(encoder.policy, 'video_limit', lambda: 500_000)
    if emergency:
        encoder.policy.drained(8192, .5)
    try:
        [(kind, body)] = encoder._h264(source.convert('RGB'), (0, 0, False), 0)
        assert kind == b'H' and body[1] == 3 and len(body) + 5 < DEFAULT_BURST_BYTES
        assert encoder.video_fps == (12 if emergency else 30)
        frame, = av.CodecContext.create('h264', 'r').decode(av.Packet(body[VIDEO_HEADER.size:]))
        assert (frame.width, frame.height) == size
        assert abs(ImageStat.Stat(luma(frame)).mean[0] - target) < 12
    finally:
        encoder.close()


def test_mobile_new_segment_starts_independently_and_bright_content_is_not_hidden():
    encoder = mobile(False)
    try:
        desktop = Image.new('RGB', (1280, 720), 'black')
        first = encoder._h264(desktop, (0, 0, False), 0)[0][1]
        assert first[1] == 3
        encoder.policy.drained(8192, .5)
        white = Image.new('RGB', desktop.size, 'white')
        reset = encoder._h264(white, (0, 0, False), .05)[0][1]
        assert reset[1] == 3 and encoder.video_fps == 12
        decoder = av.CodecContext.create('h264', 'r')
        frame, = decoder.decode(av.Packet(reset[VIDEO_HEADER.size:]))
        assert frame.key_frame and ImageStat.Stat(luma(frame)).mean[0] > 225
    finally:
        encoder.close()
