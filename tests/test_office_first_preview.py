"""Native geometry, bounded initial JPEG and subsequent source-pixel recovery."""
import io
import random

from PIL import Image
import pytest

from windows.office_adaptive import AdaptiveEncoder, MAX_FRAME, VIDEO_HEADER
from windows.pc_desktop import Decoder


def texture(size):
    return Image.frombytes('RGB', size, random.Random(97).randbytes(size[0] * size[1] * 3))


@pytest.mark.parametrize('size,rate,pattern', [
    ((1920, 1080), 256, 'noise'),
    ((3840, 2160), 256, 'photo'),
    ((4096, 2160), 512, 'noise'),
    ((2160, 3840), 1024, 'noise'),
    ((3840, 2160), 2048, 'photo'),
    ((3840, 2160), 4096, 'noise'),
    ((4095, 2159), 256, 'blocks'),
])
def test_large_preview_fits_initial_burst_plus_two_seconds_at_native_geometry(size, rate, pattern):
    w, h = size
    if pattern == 'blocks':
        image = texture((128, 68)).resize(size, Image.Resampling.NEAREST)
    elif pattern == 'photo':
        image = texture((w // 3, h // 3)).resize(size, Image.Resampling.BILINEAR)
    else:
        image = texture(size)
    image.paste('#1225ec', (0, 0, 256, 256))
    image.paste('#ed3214', (w - 256, h - 256, w, h))
    location = (w - 1, h - 2, True)
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy('auto', rate)
    preview = encoder._preview(image, location, 'first_frame')
    assert preview is not None
    (kind, raw), = preview
    assert kind == b'V'
    assert len(raw) <= min(MAX_FRAME, 65536 + rate * 125 * 2)
    seq, shown, cursor = Decoder().decode(kind, raw)
    assert seq == 1 and shown.size == size and cursor == location
    assert shown.getpixel((80, 80))[2] > 170
    assert shown.getpixel((w - 80, h - 80))[0] > 170
    assert encoder.previous.tobytes() == image.tobytes()
    assert not encoder.tiles.cache
    encoder.close()


def test_bounded_preview_does_not_pollute_snapshot_or_lossless_repaint():
    image = texture((901, 713))
    before = image.tobytes()
    encoder, viewer = AdaptiveEncoder(enable_video=True), Decoder()
    encoder.configure_strategy('office', 256)
    (kind, raw), = encoder.encode(image, now=0)
    assert kind == b'V' and len(raw) <= 65536 + 64000
    first = viewer.decode(kind, raw)[1]
    assert image.tobytes() == encoder.previous.tobytes() == before
    assert first.size == image.size and first.tobytes() != before
    frames = encoder.encode(image, now=.4)
    assert len(frames) > 1 and frames[0][1][1] & 1
    for kind, raw in frames:
        assert kind == b'F'
        shown = viewer.decode(kind, raw)
    assert shown[1].tobytes() == image.tobytes() == before
    assert not encoder.encode(image, now=1)
    encoder.close()


def test_small_initial_preview_and_video_recovery_keep_the_original_jpeg_contract():
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy('office', 256)
    image = Image.new('RGB', (1920, 1080), '#453f24')
    jpeg = encoder._startup_jpeg(image)
    (kind, raw), = encoder.encode(image, now=0)
    assert kind == b'V' and raw[VIDEO_HEADER.size:] == jpeg
    assert Image.open(io.BytesIO(jpeg)).size == image.size
    assert encoder._preview(texture((901, 713)), (0, 0, False), 'video_decode_failed', 65536) is None
    encoder.close()


@pytest.mark.parametrize('size,rate', [((2048, 1024), 2048), ((2560, 1600), 4096)])
def test_pc_can_show_live_edits_while_an_oversized_preview_is_being_restored(size, rate):
    # A repeated irregular tile exceeds the native preview budget but is cheap
    # to restore losslessly. Check every packet with the real PC decoder.
    image = Image.new('RGB', size)
    tile = texture((64, 64))
    for x in range(0, size[0], 64):
        for y in range(0, size[1], 64):
            image.paste(tile, (x, y))
    encoder, viewer = AdaptiveEncoder(enable_video=True), Decoder()
    encoder.pc_tiles = True
    encoder.configure_strategy('auto', rate)
    assert len(encoder._startup_jpeg(image)) > min(MAX_FRAME, 65536 + 250 * rate)
    (kind, raw), = encoder.encode(image, now=0)
    assert kind == b'V'
    viewer.decode(kind, raw)
    (kind, raw), = encoder.encode(image, now=.4)
    assert kind == b'F' and raw[1] == 2
    viewer.decode(kind, raw)
    # A switch between two video-capable strategies at the same rate must
    # not turn a bounded refresh back into one large atomic repaint.
    encoder.configure_strategy('video', rate)
    target = size[0] - 1, size[1] - 1
    image.putpixel(target, (5, 171, 37))
    for index in range(40):
        (kind, raw), = encoder.encode(image, now=.5 + index / 10)
        assert kind == b'F' and raw[1] == 2
        assert len(raw) <= rate * 125 // 10 + 13000
        _, shown, _ = viewer.decode(kind, raw)
        assert shown.getpixel(target) == (5, 171, 37)
        if not encoder.lossy:
            break
    assert not encoder.lossy and shown.tobytes() == image.tobytes()
    assert not encoder.encode(image, now=8)
    encoder.close()
