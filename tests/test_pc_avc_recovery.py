"""Build 23 style Mac sender using local synthetic multi-slice AVC, never a real screen."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import re
import threading

from PIL import Image
import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, PATCH
from windows.pc_client import PeerError
from windows.pc_desktop import Decoder, Desktop, VideoError, configuration


@pytest.fixture(scope='module')
def video():
    path = Path(__file__).resolve().parents[1] / 'docs' / 'protocol' / 'pc-v3-video.json'
    return json.loads(path.read_text('utf8'))


def avc(item, seq=None, fault=None):
    """Use Apple's four-byte Annex B start codes and preserve all slice boundaries."""
    wire = base64.b64decode(item['wire_base64'], validate=True)
    assert wire[4:5] == b'H'
    fields = list(VIDEO_HEADER.unpack_from(wire, 5))
    if seq is not None:
        fields[2] = seq
    parts = [n for n in re.split(b'\0\0(?:\0)?\x01', wire[5 + VIDEO_HEADER.size:]) if n]
    slices = [i for i, part in enumerate(parts) if part[0] & 31 in (1, 5)]
    assert len(slices) >= 2
    if fault == 'first':
        del parts[slices[0]]
    elif fault == 'last':
        del parts[slices[-1]]
    elif fault == 'short':
        last = parts[slices[-1]]
        parts[slices[-1]] = last[:len(last) // 2]
    data = b''.join(b'\0\0\0\1' + part for part in parts)
    # A sender can miss a slice before framing. Both length fields still agree.
    return VIDEO_HEADER.pack(*fields[:-1], len(data)) + data


def assert_picture(video, item, image):
    assert list(image.size) == item['size']
    for x, y, *rgb in item['rgb_samples']:
        assert max(abs(a-b) for a, b in zip(image.getpixel((x, y)), rgb)) <= video['rgb_tolerance']


def test_four_byte_start_codes_and_odd_desktop_after_resolution_change(video):
    decoder = Decoder()
    for item in video['packets'][:5]:
        seq, image, cursor = decoder.decode(b'H', avc(item))
        assert seq == item['sequence'] and list(cursor) == item['cursor']
        assert_picture(video, item, image)
        assert decoder.preview((160, 90)).size == (160, 90)


@pytest.mark.parametrize('index', range(5))
@pytest.mark.parametrize('fault', ['first', 'last', 'short'])
def test_damaged_picture_is_not_published_even_if_decoder_can_conceal_loss(video, index, fault):
    decoder = Decoder()
    for item in video['packets'][:index]:
        decoder.decode(b'H', avc(item))
    previous = decoder.snapshot
    with pytest.raises(VideoError):
        decoder.decode(b'H', avc(video['packets'][index], fault=fault))
    assert decoder.video is None and decoder.snapshot is previous
    # A fresh independent picture can still be decoded after the failed access unit.
    reset = video['packets'][3 if index >= 3 else 0]
    assert_picture(video, reset, decoder.decode(b'H', avc(reset))[1])


def image_bytes(size, fmt):
    stream = io.BytesIO()
    Image.new('RGB', size, (40, 190, 84)).save(stream, format=fmt)
    return stream.getvalue()


def jpeg(size, seq):
    data = image_bytes(size, 'JPEG')
    return VIDEO_HEADER.pack(1, 3, seq, *size, 1, 2, 1, len(data)) + data


def tiles(size, seq, pixels):
    block = b''
    if pixels:
        data = image_bytes((32, 32), 'PNG')
        block = PATCH.pack(0, 0, 32, 32, 1, len(data)) + data
    return HEADER.pack(1, 2, seq, *size, 13, 17, 1, 0, int(pixels)) + block


@pytest.mark.parametrize('pixels', [True, False])
def test_exit_avc_retains_display_but_cannot_reuse_an_old_predictor(video, pixels):
    idr, predicted = video['packets'][:2]
    decoder = Decoder(source_platform='macos')
    _, initial, _ = decoder.decode(b'H', avc(idr))
    original = initial.tobytes()
    small = decoder.preview((320, 180))
    _, after, cursor = decoder.decode(b'F', tiles(initial.size, 2, pixels))
    assert initial.tobytes() == original and cursor == (13, 17, True)
    if pixels:
        assert after.getpixel((5, 5)) == (40, 190, 84)
        assert after.getpixel((90, 90)) == initial.getpixel((90, 90))
    else:
        assert after is initial
        assert decoder.preview(small.size).tobytes() == small.tobytes()
    with pytest.raises(VideoError):
        decoder.decode(b'H', avc(predicted, 3))
    assert decoder.snapshot is after
    assert_picture(video, idr, decoder.decode(b'H', avc(idr, 4))[1])


@pytest.mark.parametrize('platform', ['windows', ''])
def test_legacy_cursor_update_preserves_the_running_video_chain(video, platform):
    idr, predicted = video['packets'][:2]
    decoder = Decoder(source_platform=platform)
    _, image, _ = decoder.decode(b'H', avc(idr))
    decoder.decode(b'F', tiles(image.size, 2, False))
    assert_picture(video, predicted, decoder.decode(b'H', avc(predicted, 3))[1])


def test_invalid_outer_media_length_is_still_a_protocol_error(video):
    with pytest.raises(PeerError, match='不完整'):
        Decoder().decode(b'H', avc(video['packets'][0])[:-1])


@pytest.mark.parametrize('fault', ['damaged_idr', 'damaged_prediction', 'prediction_after_cursor'])
def test_exclusive_mac_h264_failure_over_tls_repairs_without_ack_or_new_motion(
        service, monkeypatch, video, fault):
    host = service[0]
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True, split=False)  # Scripted Mac v3.
    size = tuple(video['packets'][0]['size'])
    desk.viewport = (320, 180)
    fail_seq = 2 if fault == 'damaged_idr' else 4
    recovery_seq = fail_seq + 1
    seen = []
    proceed, recover, refine = (threading.Event() for _ in range(3))
    read = host._read

    async def observe(*args, **kwargs):
        event = await read(*args, **kwargs)
        if event['type'] not in ('pc_auth', 'config'):
            seen.append(event)
        return event

    async def scripted(writer, lock, encoder, closing, ready, view):
        async def emit(kind, body, seq):
            encoder.policy.sent(seq, len(body) + 5)
            await host._write(writer, lock, kind, body)
            ready.set()

        async def confirmed(seq):
            while dict(type='ack', sequence=seq) not in seen:
                await asyncio.sleep(.005)

        await host._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3', tile=64,
                          platform='macos', capabilities=['input', 'h264'], fps_limit=24))
        await host._write(writer, lock, b'J', dict(type='state', display=True, width=size[0], height=size[1]))
        await emit(b'V', jpeg(size, 1), 1)
        await confirmed(1)
        for seq in range(2, fail_seq):
            if seq == 3 and fault == 'prediction_after_cursor':
                await emit(b'F', tiles(size, seq, False), seq)
            else:
                await emit(b'H', avc(video['packets'][seq - 2], seq), seq)
            await confirmed(seq)
        while not proceed.is_set():
            await asyncio.sleep(.005)
        if fault == 'prediction_after_cursor':
            broken = avc(video['packets'][1], fail_seq)
        else:
            broken = avc(video['packets'][fail_seq - 2], fail_seq, 'last')
        await emit(b'H', broken, fail_seq)
        while not recover.is_set():
            await asyncio.sleep(.005)
        await host._write(writer, lock, b'J', dict(type='ping'))
        await emit(b'V', jpeg(size, recovery_seq), recovery_seq)
        await confirmed(recovery_seq)
        while not refine.is_set():
            await asyncio.sleep(.005)
        await emit(b'F', tiles(size, recovery_seq + 1, True), recovery_seq + 1)
        await closing.wait()

    monkeypatch.setattr(host, '_read', observe)
    monkeypatch.setattr(host, '_frames_v2', scripted)
    monkeypatch.setattr('windows.office_server.HEARTBEAT_INTERVAL', 30)
    key = dict(type='key', code=17, down=True)
    drag = dict(type='pointer_button', button=1, x=10, y=22, down=True)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration(strategy='video'))
        try:
            for seq in range(1, fail_seq):
                actual, image, cursor = desk.frames.get(timeout=4)
                assert actual == seq and desk.presented(seq)
                if seq == 3 and fault == 'prediction_after_cursor':
                    assert cursor == (13, 17, True)
                    assert_picture(video, video['packets'][0], image)
                elif seq > 1:
                    assert_picture(video, video['packets'][seq - 2], image)
            desk.send(key)
            desk.send(drag)
            wait_for(lambda: drag in seen)
            proceed.set()
            wait_for(lambda: dict(type='video_error') in seen or not desk.frames.empty() or task.done())
            assert not task.done() and desk.frames.empty() and desk.waiting_for_frame
            assert not desk.presented(fail_seq) and desk.preview == (None, None)
            assert desk.metrics()['decoded_frames'] == fail_seq - 1
            assert [event for event in seen if 'down' in event] == [
                key, drag, dict(type='button', button=1, down=False), dict(key, down=False)]
            desk.send(dict(type='text', text='stale'))
            recover.set()
            current, restored, _ = desk.frames.get(timeout=4)
            assert current == recovery_seq and desk.codec == 'jpeg'
            assert restored.getpixel((12, 12))[1] > 180 and desk.waiting_for_frame
            desk.send(dict(type='text', text='not painted'))
            assert desk.presented(current) and not desk.waiting_for_frame
            desk.send(dict(type='text', text='fresh'))
            wait_for(lambda: dict(type='text', text='fresh') in seen)
            refine.set()
            final, image, _ = desk.frames.get(timeout=4)
            assert final == current + 1 and image.getpixel((5, 5)) == (40, 190, 84)
            assert desk.presented(final)
            wait_for(lambda: dict(type='ack', sequence=final) in seen)
            assert [e['sequence'] for e in seen if e['type'] == 'ack'] == [
                *range(1, fail_seq), recovery_seq, final]
            assert seen.count(dict(type='video_error')) == seen.count(dict(type='pong')) == 1
            assert [e['text'] for e in seen if e['type'] == 'text'] == ['fresh']
            assert not task.done() and not desk.error
        finally:
            desk.peer.cancel()


@pytest.mark.parametrize('size', [(1, 1), (65, 7), (639, 360), (1661, 1079), (1920, 1080)])
def test_rgb_import_matches_every_pixel_and_owns_its_storage(size, monkeypatch):
    import av
    import random
    from windows import pc_desktop

    w, h = size
    plane = av.VideoFrame(w + w % 2, h + h % 2, 'rgb24').planes[0]
    plane.update(random.Random(66).randbytes(plane.buffer_size))
    expected = Image.frombytes('RGB', size, plane, 'raw', 'RGB', plane.line_size, 1)
    image = pc_desktop._rgb_canvas(size, plane)
    if hasattr(Image.core, 'new_block') and hasattr(image.im, 'isblock'):
        assert image.im.isblock()
    # A Pillow without the optional Tk allocation must get the same result.
    monkeypatch.delattr(Image.core, 'new_block', raising=False)
    fallback = pc_desktop._rgb_canvas(size, plane)
    plane.update(b'\xee' * plane.buffer_size)
    for result in (image, fallback):
        assert result.mode == 'RGB' and result.size == size
        assert result.tobytes() == expected.tobytes()
        assert result.tobytes('raw', 'RGBX') == expected.tobytes('raw', 'RGBX')


@pytest.mark.parametrize('length', (0, 31, 64))
def test_short_rgb_plane_cannot_publish_an_incomplete_image(length):
    from windows import pc_desktop

    class Plane(bytearray):
        line_size = 32

    with pytest.raises(ValueError):
        pc_desktop._rgb_canvas((8, 3), Plane(length))


def test_interrupted_rgb_import_keeps_previous_snapshot(video, monkeypatch):
    decoder = Decoder()
    first, second = map(avc, video['packets'][:2])
    previous = decoder.decode(b'H', first)[1]
    saved = previous.tobytes()

    def broken(*args):
        raise ValueError('interrupted')

    with monkeypatch.context() as scoped:
        scoped.setattr(Image.Image, 'frombytes', broken)
        with pytest.raises(VideoError):
            decoder.decode(b'H', second)
    assert decoder.video is None and decoder.snapshot is previous
    assert previous.tobytes() == decoder.decode(b'H', first)[1].tobytes() == saved
