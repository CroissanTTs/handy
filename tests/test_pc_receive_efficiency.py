"""Windows decoder lifetime and pixels. Only synthetic packets and in-memory queues."""
import gc
import io
import queue
import random
import threading
import time
from types import SimpleNamespace
import weakref
import zlib

from PIL import Image
import pytest

from windows import pc_desktop as pc
from windows.office_delta import HEADER, PATCH
from windows.office_adaptive import VIDEO_HEADER


@pytest.mark.parametrize("source,size", [
    ((1920,1080),(1280,720)), ((1661,1080),(1107,720)), ((1619,1074),(1109,716)),
    ((2560,1440),(1920,960)), ((1399,1080),(1037,864)),
])
@pytest.mark.parametrize("detail", [False,True])
def test_parallel_preview_is_pixel_identical_including_filter_boundary(monkeypatch, source, size, detail):
    monkeypatch.setattr(pc.os, 'cpu_count', lambda: 8)
    original = pc._scale_worker.submit
    calls = []
    def record(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(pc._scale_worker, 'submit', record)
    rgb = random.Random(7456).randbytes(3*source[0]*source[1])
    decoder = pc.Decoder()
    decoder.snapshot = image = Image.frombytes('RGB', source, rgb)
    expected = pc.scale_canvas(image, size, detail)
    assert decoder.preview(size, text_detail=detail).tobytes() == expected.tobytes()
    assert len(calls) == 1
    assert image.tobytes() == rgb
    assert decoder.preview(source) is image


def test_preview_busy_worker_insufficient_cores_and_thread_failure_do_not_queue(monkeypatch):
    image = Image.new('RGB', (1440,1080), '#183022')
    target = (960,720)
    expected = pc.scale_canvas(image, target, True).tobytes()
    attempts = []
    def unavailable(*args):
        attempts.append(True)
        raise RuntimeError('worker unavailable')
    monkeypatch.setattr(pc._scale_worker, 'submit', unavailable)
    monkeypatch.setattr(pc.os, 'cpu_count', lambda: 2)
    assert pc._scale_preview(image, target, True).tobytes() == expected
    monkeypatch.setattr(pc.os, 'cpu_count', lambda: 8)
    with pc._scale_gate:
        assert pc._scale_preview(image, target, True).tobytes() == expected
    assert pc._preview_split(1080, 719) is None
    assert not attempts
    assert pc._scale_preview(image, target, True).tobytes() == expected
    assert attempts == [True] and not pc._scale_gate.locked()


@pytest.mark.parametrize('source,size', [
    ((192, 108), (128, 72)), ((240, 135), (160, 90)), ((176, 96), (140, 75)),
    ((320, 197), (192, 103)), ((512, 320), (384, 240)), ((288, 136), (72, 34)),
])
@pytest.mark.parametrize('detail', [False, True])
def test_scaled_damage_matches_full_resample_at_every_channel_and_edge(source, size, detail):
    rng = random.Random(562)
    published = Image.frombytes('RGB', source, rng.randbytes(3*source[0]*source[1]))
    previous = pc.scale_canvas(published, size, detail)
    optimized = 0
    for step in range(28):
        x, y = rng.randrange(source[0]), rng.randrange(source[1])
        if not step:
            x = y = 0
        if step in (1, 2):
            x = source[0]-1
        if step in (2, 3):
            y = source[1]-1
        w = min(source[0]-x, rng.randint(1, 21))
        h = min(source[1]-y, rng.randint(1, 17))
        box = x, y, x+w, y+h
        edited = published.copy()
        edited.paste(Image.frombytes('RGB', (w, h), rng.randbytes(3*w*h)), box)
        edited._handy_delta = weakref.ref(published), box
        old = previous.tobytes()
        new = pc._scaled_delta(edited, published, previous, size, detail)
        assert previous.tobytes() == old
        full = pc.scale_canvas(edited, size, detail)
        if new is not None:
            assert new.tobytes() == full.tobytes()
            optimized += 1
        published, previous = edited, full
    assert optimized


def test_damage_without_exact_base_or_safe_downsample_uses_full_preview():
    previous = Image.new('RGB', (320, 180), 'blue')
    current = previous.copy()
    scaled = pc.scale_canvas(previous, (160, 90))
    assert pc._scaled_delta(current, previous, scaled, scaled.size, False) is None
    current._handy_delta = weakref.ref(previous), (10, 10, 16, 16)
    assert pc._scaled_delta(current, previous.copy(), scaled, scaled.size, False) is None
    assert pc._scaled_delta(current, previous, scaled, (159, 90), False) is None
    enlarged = pc.scale_canvas(previous, (640, 360))
    assert pc._scaled_delta(current, previous, enlarged, enlarged.size, True) is None
    current._handy_delta = weakref.ref(previous), (0, 0, 320, 175)
    assert pc._scaled_delta(current, previous, scaled, scaled.size, True) is None


def test_media_worker_reuses_exact_preview_for_small_changes_without_mutating_old_pixels(monkeypatch):
    peer = SimpleNamespace(cancelled=threading.Event())
    peer.cancel = peer.cancelled.set
    desk = pc.Desktop(peer, ack_on_paint=True)
    desk.viewport, desk.dict_tiles = (32, 32), True
    previews = []
    original = pc.Decoder.preview

    def record(decoder, *args, **kwargs):
        result = original(decoder, *args, **kwargs)
        previews.append(result)
        return result

    monkeypatch.setattr(pc.Decoder, 'preview', record)
    packets = queue.Queue()
    for seq in (1, 2, 3):
        patch = rgb_patch(1, (30, 15, 3, 9), bytes([seq*60])*81)
        packets.put((b'F', picture(seq, patch, reset=seq == 1), time.perf_counter(), 0))
    packets.put(None)
    desk._decode(packets, SimpleNamespace(notify=lambda: None))
    assert desk.error is None and len(previews) == 1
    latest, scaled = desk.preview
    assert scaled.tobytes() == pc.scale_canvas(latest, scaled.size).tobytes()
    assert previews[0].tobytes() != scaled.tobytes()


def rgb_patch(slot, rect, rgb=None, basis=None):
    if rgb is None:
        source, payload = 0, b''
    elif basis is None:
        source, payload = 257, zlib.compress(rgb)
    else:
        source, previous = basis
        codec = zlib.compressobj(zdict=previous)
        payload = codec.compress(rgb) + codec.flush()
    return PATCH.pack(*rect, slot | source << 16, len(payload)) + payload


def picture(seq, *blocks, size=(64, 64), reset=False):
    return HEADER.pack(1, 2 | int(reset), seq, *size, 1, 3, 1, 0, len(blocks)) + b''.join(blocks)


@pytest.mark.parametrize('size', [(1, 1), (1, 64), (64, 1), (37, 43), (64, 64)])
@pytest.mark.parametrize('fallback', [False, True])
def test_packed_slots_use_only_one_pixel_store_and_preserve_adjacent_pixels(size, fallback, monkeypatch):
    if fallback:
        monkeypatch.setattr(pc, '_raw_decoder', None)
    w, h = size
    width, height = 137, 113
    decoder = pc.Decoder(dict_tiles=True, require_reset=True)
    source = bytes((i * 13) % 251 for i in range(w * h * 3))
    canvas = Image.new('RGB', (width, height), (1, 79, 241))
    reset = io.BytesIO()
    canvas.save(reset, 'JPEG')
    initial = reset.getvalue()
    _, old, _ = decoder.decode(b'V', VIDEO_HEADER.pack(1, 3, 1, width, height, 0, 0, 0, len(initial)) + initial)
    expected = old.copy()
    area = (width-w, height-h, w, h)
    _, first, _ = decoder.decode(b'F', picture(2, rgb_patch(256, area, source), size=canvas.size))
    original = old.tobytes()
    expected.paste(Image.frombytes('RGB', size, source), area[:2])
    first_pixels = expected.tobytes()
    assert first.tobytes() == first_pixels
    assert not isinstance(decoder.tiles[256], Image.Image)
    assert decoder._dictionaries[256] == source

    # Reuse, replace via same-slot zdict, then reference the new bytes at the edge.
    changed = bytes(255-v for v in source)
    _, second, _ = decoder.decode(b'F', picture(3, rgb_patch(256, (3, 5, w, h)),
        rgb_patch(256, (0, 0, w, h), changed, (256, source)), rgb_patch(256, area), size=canvas.size))
    expected.paste(Image.frombytes('RGB', size, source), (3, 5))
    for pos in ((0, 0), area[:2]):
        expected.paste(Image.frombytes('RGB', size, changed), pos)
    assert second.tobytes() == expected.tobytes()
    assert decoder._dictionaries[256] == changed
    assert first.tobytes() == first_pixels and old.tobytes() == original


@pytest.mark.parametrize('fmt', ['JPEG', 'PNG'])
def test_already_rgb_inputs_do_not_clone_decoded_picture_or_keep_input_metadata(fmt, monkeypatch):
    output = io.BytesIO()
    Image.new('RGB', (112, 89), (54, 28, 139)).save(output, fmt, icc_profile=b'x'*2048)
    data = output.getvalue()
    with Image.open(io.BytesIO(data)) as original:
        expected = original.convert('RGB').tobytes()
    copies = []
    convert = Image.Image.convert

    def counted(image, *args, **kwargs):
        if image.mode == 'RGB':
            copies.append(image.size)
        return convert(image, *args, **kwargs)

    monkeypatch.setattr(Image.Image, 'convert', counted)
    decoded = pc.pixels(data, fmt, (112, 89))
    assert not copies
    assert decoded.tobytes() == expected and not decoded.info
    decoded.paste('green', (4, 4, 19, 19))
    assert decoded.getpixel((6, 8)) == (0, 128, 0)


def test_indexed_png_pixels_still_convert_correctly():
    output = io.BytesIO()
    original = Image.new('P', (11, 8), 1)
    original.putpalette([0, 0, 0, 7, 19, 255])
    original.save(output, 'PNG')
    actual = pc.pixels(output.getvalue(), 'PNG', original.size)
    assert actual.mode == 'RGB' and actual.tobytes() == original.convert('RGB').tobytes()


def test_decode_loop_does_not_pin_previous_scaled_canvas_or_unpainted_frame_while_idle():
    # At the fourth get(), no other thread owns the superseded images.
    class InputQueue(queue.Queue):
        def get(self, *args, **kwargs):
            if not self.qsize():
                gc.collect()
                retained.extend(ref() is not None for ref in retired)
                return None
            return super().get(*args, **kwargs)

    class Capture(queue.Queue):
        def _put(self, value):
            if value[0] < 3:
                retired.extend(weakref.ref(image) for image in desk.preview)
            super()._put(value)

    retired, retained = [], []
    frames = InputQueue()
    peer = SimpleNamespace(cancelled=threading.Event())
    peer.cancel = peer.cancelled.set
    desk = pc.Desktop(peer, ack_on_paint=True)
    desk.frames = Capture(maxsize=1)
    desk.viewport = (40, 32)
    desk.dict_tiles = True
    for seq in range(1, 4):
        patch = rgb_patch(1, (2, 3, 10, 10), bytes([seq])*300)
        frames.put((b'F', picture(seq, patch, reset=seq == 1), time.perf_counter(), 0))
    desk._decode(frames, SimpleNamespace(notify=lambda: None))
    assert desk.error is None and not peer.cancelled.is_set()
    assert len(retained) == 4 and not any(retained)
    seq, current, _ = desk.frames.get_nowait()
    assert desk.preview[0] is current and current.getpixel((4, 4)) == (3, 3, 3)
    assert not desk.presented(2) and desk.presented(seq)


def avc_frames():
    from tests.pc_receiver_fixture import AVC
    encoder = AVC((160, 116))
    for i in (1, 2, 3):
        image = Image.new('RGB', (160, 116), (i*55, 31, 17))
        yield encoder.frame(i, i/60, i, image).chunks[0]


def test_trim_after_video_keeps_windows_predictor_pixels_and_viewport():
    packets = list(avc_frames())
    decoder = pc.Decoder(source_platform='windows')
    untouched = pc.Decoder(source_platform='windows')
    for d in (decoder, untouched):
        d.decode(b'H', packets[0])
        d.preview((70, 51))
    before = decoder.snapshot
    predictor = decoder.video
    decoder.trim_converters()
    assert decoder._rgb is decoder._scaled_rgb is None
    assert decoder.video is predictor and decoder.snapshot is before
    cursor = picture(2, size=(160, 116))
    assert decoder.decode(b'F', cursor)[1] is before
    assert decoder.preview((69, 50)).tobytes() == untouched.preview((69, 50)).tobytes()
    for packet in packets[1:]:
        _, current, _ = decoder.decode(b'H', packet)
        assert current.tobytes() == untouched.decode(b'H', packet)[1].tobytes()


def test_decoder_wait_reclaims_once_then_blocks_without_polling(monkeypatch):
    video = list(avc_frames())
    events = []

    class PausedSource:
        def get(self, timeout=None):
            events.append(timeout)
            if len(events) == 1:
                return b'H', video[0], time.perf_counter(), 0
            if len(events) == 2:
                assert decoder._rgb is not None and decoder._scaled_rgb is not None
                raise queue.Empty
            assert decoder._rgb is decoder._scaled_rgb is None
            assert decoder.video and decoder.snapshot and desk.preview[0] is decoder.snapshot
            return None

    peer = SimpleNamespace(cancelled=threading.Event())
    peer.cancel = peer.cancelled.set
    desk = pc.Desktop(peer, ack_on_paint=True)
    desk.viewport = (80, 58)
    decoder = desk._new_decoder()
    monkeypatch.setattr(desk, '_new_decoder', lambda: decoder)
    desk._decode(PausedSource(), SimpleNamespace(notify=lambda: None))
    assert not desk.error and not peer.cancelled.is_set()
    assert len(events) == 3 and events[0] is events[-1] is None and 0 < events[1] <= 5
    assert desk.presented(1) and decoder.decode(b'H', video[1])[0] == 2


def test_mac_cursor_retires_converters_but_keeps_resize_and_first_delta_correct():
    packet = next(avc_frames())
    decoder = pc.Decoder(source_platform='macos', dict_tiles=True)
    _, old, _ = decoder.decode(b'H', packet)
    pixels = old.tobytes()
    scaled = decoder.preview((81, 59)).tobytes()
    cursor = picture(2, size=old.size)
    _, reused, pos = decoder.decode(b'F', cursor)
    assert reused is old and pos == (1, 3, True)
    assert decoder.video is decoder._rgb is decoder._scaled_rgb is None
    assert decoder.preview((81, 59)).tobytes() == scaled
    change = rgb_patch(1, (0, 0, 4, 6), b'\xf0\x20\x10' * 24)
    _, edited, _ = decoder.decode(b'F', picture(3, change, size=old.size))
    assert edited.getpixel((0, 0)) == (240, 32, 16)
    assert pixels == old.tobytes() and decoder._native_frame is None
    assert edited.crop((8, 0, 160, 116)).tobytes() == old.crop((8, 0, 160, 116)).tobytes()
