"""Synthetic sender ownership, scroll equivalence and pause lifetime checks."""
import asyncio
from contextlib import closing
import random
from types import SimpleNamespace
from unittest.mock import patch
import weakref

from PIL import Image, ImageGrab
import av
import pytest

from windows import office_capture
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy, VIDEO_HEADER
from windows.office_delta import HEADER
from windows.office_server import OfficeReceiver, _EncoderWorker, _ViewSession


def source(size=(643, 365), *, frozen=True):
    image = Image.new('RGB', size, '#162433')
    if frozen:
        image._handy_frozen = True
    return image


def auto():
    codec = AdaptiveEncoder(policy=AdaptivePolicy(pc_cadence=True), enable_video=True)
    codec.pc_cadence = codec.pc_tiles = codec.dict_tiles = True
    codec.configure_strategy('auto', 4096)
    return codec


def test_requested_pause_retires_worker_local_capture_without_waiting_for_another_frame():
    async def verify():
        worker = _EncoderWorker(True, pc_tiles=True, dict_tiles=True)
        try:
            await worker.configure_strategy('auto', 4096)
            await worker.configure_video(True)
            sequence = 0
            for i in range(3):
                image = source()
                previous = weakref.ref(image)
                batches = await worker.encode(image, (i, 0, True))
                assert batches[0][1][1] & 1
                sequence += 1
                assert HEADER.unpack_from(batches[-1][1])[2] == sequence
                del batches, image
                await worker.refresh(sequence)
                await asyncio.sleep(0)
                assert previous() is None
        finally:
            worker.close()
            worker.thread.join(2)
            assert not worker.thread.is_alive()
    asyncio.run(verify())


def test_switch_to_controls_only_retires_the_last_picture_on_the_delivery_loop():
    async def verify():
        async def configure(width, height, enabled):
            return {'width': width, 'height': height, 'reason': 'disabled'}

        config = dict(width=643, height=365, display=True, adapt=False, video=False)
        view = _ViewSession(config, SimpleNamespace(configure=configure))
        worker = _EncoderWorker(True)
        old = []
        done = asyncio.Event()

        async def picture():
            frame = source()
            old.append(weakref.ref(frame))
            return frame, (1, 2, False)

        async def write(writer, lock, kind, value, *, queued=None, **extra):
            if queued:
                queued()
            if kind == b'V':
                view.update(dict(config, display=False))
            elif kind == b'J' and value['type'] == 'state' and not value['display']:
                assert view.capture is None
                assert len(old) == 1 and old[0]() is None
                done.set()

        host = SimpleNamespace(_write=write, _log=lambda msg: None, login_only=False,
                               capture_factory=lambda: SimpleNamespace(read=picture, close=lambda: None))
        try:
            await asyncio.wait_for(OfficeReceiver._frames_v2(
                host, None, None, worker, done, asyncio.Event(), view), 5)
            assert done.is_set()
        finally:
            worker.close()
            worker.thread.join(2)
    asyncio.run(verify())


@pytest.mark.parametrize('mode', ['RGB', 'RGBA'])
def test_gdi_returns_owned_immutable_rgb_without_an_extra_conversion(monkeypatch, mode):
    image = Image.new(mode, (640, 360), '#162433')
    monkeypatch.setattr(ImageGrab, 'grab', lambda **_: image)
    frame = office_capture._gdi()
    assert frame.mode == 'RGB' and frame.getpixel((639, 359)) == (22, 36, 51)
    if mode == 'RGB':
        assert frame is image
    with closing(auto()) as codec:
        codec.encode(frame, now=0)
        assert codec.previous is frame
        codec.encode(frame, now=.45)
        assert codec.previous is frame is codec.tiles.previous


def test_capture_worker_does_not_pin_completed_requests(monkeypatch):
    # No display API. The source in this test does not cache its own picture.
    monkeypatch.setattr(office_capture, '_grab', lambda _: (source(), (0, 0, False)))

    async def verify():
        capture = office_capture.OfficeCapture()
        try:
            frame, _ = await capture.read()
            old = weakref.ref(frame)
            del frame
            for _ in range(50):
                if old() is None:
                    break
                await asyncio.sleep(.01)
            assert old() is None
        finally:
            capture.close()
            capture._thread.join(2)
            assert not capture._thread.is_alive()
    asyncio.run(verify())


def test_legacy_copy_only_on_mutable_inputs_and_never_on_frozen_cursor_only_tick():
    frame = source()
    with closing(AdaptiveEncoder()) as codec:
        codec.encode(frame, now=0)
        codec.encode(frame, now=.45)
        assert codec.previous is frame is codec.tiles.previous
        with patch.object(Image.Image, 'copy', side_effect=AssertionError('extra bitmap')), \
                patch.object(Image.Image, 'convert', side_effect=AssertionError('extra conversion')):
            [(kind, body)] = codec.encode(frame, (67, 2, True), now=.51)
            assert kind == b'F' and HEADER.unpack(body)[5:] == (67, 2, True, 0, 0)
        replacement = frame.copy()
        replacement.putpixel((642, 364), (1, 2, 3))
        assert codec.encode(replacement, now=.62)
        assert codec.previous is codec.tiles.previous and codec.previous is not replacement
        replacement.putpixel((642, 364), (3, 2, 1))
        assert codec.previous.getpixel((642, 364)) == (1, 2, 3)


def test_closed_encoder_does_not_retain_preview_or_dictionary():
    codec = auto()
    image = source()
    old = weakref.ref(image)
    codec.encode(image, now=0)
    codec.encode(image, now=.40)
    assert codec.tiles.cache and codec._cost_tiles.cache
    del image
    codec.close()
    codec.close()
    assert old() is None
    assert codec.previous is codec._cost_tiles.previous is codec.tiles.previous is None
    assert not codec.tiles.cache and not codec._cost_tiles.cache


def test_idle_releases_only_scratch_rgb_and_preserves_video_prediction_and_followup_packets():
    frame = Image.frombytes('RGB', (640, 360), random.Random(83).randbytes(640 * 360 * 3))
    frame._handy_frozen = True
    with closing(auto()) as codec, closing(auto()) as reference:
        decoder = av.CodecContext.create('h264', 'r')
        for current in (codec, reference):
            current.encode(source(frame.size), now=0)
            [(kind, body)] = current.encode(frame, now=.07)
            assert kind == b'H' and body[1] & 1
            if current is codec:
                assert len(decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))) == 1
        running = codec.video_encoder
        retained = running.codec
        assert not codec.encode(frame, now=.12)
        assert running._rgb is not None
        assert not codec.encode(frame, now=1.21)
        assert running._rgb is None
        assert codec.video_encoder is running and running.codec is retained and codec.previous is frame
        # x264 bit allocation varies with worker timing. Require the same
        # original RGB bytes, wire metadata and a decodable predicted frame.
        reference.encode(frame, now=.12)
        moved = (33, 57, True)
        [(kind, body)] = codec.encode(frame, moved, now=1.23)
        [(control, expected)] = reference.encode(frame, moved, now=1.23)
        assert kind == control == b'H' and not body[1] & 1
        assert VIDEO_HEADER.unpack_from(body)[:-1] == VIDEO_HEADER.unpack_from(expected)[:-1]
        assert running.codec is retained and running._rgb.to_image().tobytes() == frame.tobytes()
        [decoded] = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
        assert (decoded.width, decoded.height) == frame.size
        assert codec.encode(frame, moved, now=2.5) == reference.encode(frame, moved, now=2.5)
        assert codec.video_encoder is None and not codec.lossy


@pytest.mark.parametrize('step', [1, -1, 12, -12, 47, -47, 63, -63])
def test_verified_scroll_reuses_sampled_overlap_and_keeps_normal_vote(step):
    from windows.office_delta import FrameChange, TileEncoder
    # Include partial rows and odd widths. Both edges move, a fixed rail does not.
    width, height = 811, 458
    screen = 1031, 642
    left, top = 21, 14
    strip = abs(step)
    noise = random.Random(16)
    pane = Image.frombytes('RGB', (width, height+strip), noise.randbytes(3*width*(height+strip)))
    old, new = source(screen), source(screen)
    old.paste(pane.crop((0, 0, width, height)), (left, top))
    new.paste(pane.crop((0, strip, width, height+strip)), (left, top))
    if step < 0:
        old, new = new, old
    hint = (left, top + max(step, 0), left, top + max(-step, 0), width, height-strip)
    expected = FrameChange(old, new)
    assert expected.scroll == hint
    sizes = []
    original = Image.Image.resize

    def resize(image, size, *args, **kwargs):
        sizes.append(size)
        return original(image, size, *args, **kwargs)

    with patch.object(Image.Image, 'resize', resize):
        repeated = FrameChange(old, new, pc_hint=hint)
        assert repeated.scroll == hint
    assert sizes == [(128, height), (128, strip)]
    # A one-channel difference between sampled columns must invalidate proof.
    altered = new.copy()
    point = (left+1, top+181)
    red, green, blue = altered.getpixel(point)
    altered.putpixel(point, (red ^ 1, green, blue))
    altered._handy_frozen = True
    change = FrameChange(old, altered, pc_hint=hint)
    assert change.scroll == FrameChange(old, altered).scroll != hint


def test_predicted_cursor_only_frame_reuses_rgb_but_real_edit_reloads_pixels():
    from windows.office_video import H264Encoder
    frame = Image.frombytes('RGB', (641, 361), random.Random(13).randbytes(641 * 361 * 3))
    frame._handy_frozen = True
    decoder = av.CodecContext.create('h264', 'r')
    with closing(auto()) as encoder:
        encoder.encode(source(frame.size), now=0)
        [(kind, body)] = encoder.encode(frame, now=.1)
        assert kind == b'H' and body[1] & 1
        [base] = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
        original = encoder.video_encoder
        with patch.object(H264Encoder, '_load_rgb', side_effect=AssertionError('unneeded RGB pack')):
            for i in range(4):
                [(kind, body)] = encoder.encode(frame, (i, 0, True), now=.2+i/60)
                assert kind == b'H' and not body[1] & 1
                [image] = decoder.decode(av.Packet(body[VIDEO_HEADER.size:]))
                assert (image.width, image.height) == (base.width, base.height) == (642, 362)
        edited = frame.copy()
        edited.putpixel((640, 360), (10, 20, 30))
        edited._handy_frozen = True
        assert encoder.encode(edited, now=.38)[0][0] == b'H'
        assert encoder.video_encoder is original
        # The last row and column are duplicated in a padded YUV 4:2:0 input.
        assert original._rgb.to_image().getpixel((641,361)) == (10, 20, 30)
