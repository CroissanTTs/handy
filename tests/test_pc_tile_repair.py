"""PC-only, rate-limited repairs on an existing visual canvas. No OS capture."""
import random

import pytest
from PIL import Image, ImageDraw

from tests.test_office_server import service, send, receive, until
from tests.test_office_session_v3 import configured, setup
from tests.test_pc_remote import approved
from windows.office_adaptive import AdaptiveEncoder, PNG_HEADER, VIDEO_HEADER
from windows.pc_desktop import Decoder


def document(size=(1280, 720)):
    image = Image.new('RGB', size, '#eeeeee')
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], 24):
        draw.text((13, y), ('Handy - native text %04d ' % y) * 8, fill='#15163b')
    return image


def sender(rate=256, mode='auto', pc=True):
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.pc_tiles = pc
    encoder.configure_strategy(mode, rate)
    return encoder


def apply(decoder, frames):
    result = None
    for kind, payload in frames:
        result = decoder.decode(kind, payload)
    assert result is not None
    return result


def check_pass(frames, rate):
    [(kind, raw)] = frames
    assert kind == b'F'
    _, flags, _, _, _, _, _, _, copies, count = PNG_HEADER.unpack_from(raw)
    assert flags == 2 and copies == 0 and 1 <= count <= 64
    assert len(raw) <= min(8192, rate * 125 // 10) + 13000
    return count


@pytest.mark.parametrize('rate', [256, 512, 1024])
@pytest.mark.parametrize('mode', ['auto', 'video'])
def test_live_edit_overtakes_background_and_all_pixels_converge(rate, mode):
    e, d = sender(rate, mode), Decoder()
    image = document()
    e.sequence = 0xfffffffd
    try:
        first = e.encode(image, now=0)
        assert first[0][0] == b'V'
        _, preview, _ = apply(d, first)
        before = preview.tobytes()
        assert e.encode(image, now=.1) == []
        batch = e.encode(image, now=.4)
        check_pass(batch, rate)
        seq, old, _ = apply(d, batch)
        old_bits = old.tobytes()
        assert seq == 0xffffffff and e.lossy
        image.putpixel((1279, 719), (7, 61, 137))
        batch = e.encode(image, (123, 234, True), now=.45)
        check_pass(batch, rate)
        seq, updated, cursor = apply(d, batch)
        assert seq == 0 and updated.getpixel((1279, 719)) == (7, 61, 137)
        assert cursor == (123, 234, True)
        assert preview.tobytes() == before and old.tobytes() == old_bits
        image.putpixel((0, 0), (77, 13, 90))
        image.putpixel((1279, 719), (1, 2, 3))
        for i in range(150):
            batch = e.encode(image, cursor, now=.5 + i * .1)
            check_pass(batch, rate)
            seq, updated, _ = apply(d, batch)
            if not e.lossy:
                break
        assert not e.lossy and updated.tobytes() == image.tobytes()
        assert e.encode(image, cursor, now=17) == []
        image.paste('black', (270, 270, 390, 390))
        _, updated, _ = apply(d, e.encode(image, cursor, now=17.1))
        assert updated.tobytes() == image.tobytes()
    finally:
        e.close()


@pytest.mark.parametrize('pc,mode,rate', [(False, 'auto', 256), (False, 'video', 512),
                                          (True, 'office', 256), (True, 'auto', 4096)])
def test_other_receivers_and_lossless_office_keep_atomic_reset(pc, mode, rate):
    e, d = sender(rate, mode, pc), Decoder()
    image = document()
    try:
        apply(d, e.encode(image, now=0))
        full = e.encode(image, now=.4)
        assert full[0][1][1] & 1
        assert apply(d, full)[1].tobytes() == image.tobytes()
    finally:
        e.close()


@pytest.mark.parametrize('action', ['office', 'decoder_error', 'reset', 'resize', 'faster'])
def test_transition_discards_outstanding_work_and_preserves_sequence(action):
    e, d = sender(), Decoder()
    image = document()
    try:
        apply(d, e.encode(image, now=0))
        batch = e.encode(image, now=.4)
        check_pass(batch, 256)
        seq = apply(d, batch)[0]
        if action == 'office':
            e.configure_strategy('office', 256)
        elif action == 'decoder_error':
            e.configure_video(False, decode_failed=True)
        elif action == 'reset':
            e.request_reset()
        elif action == 'resize':
            image = document((841, 601))
        else:
            e.configure_strategy('auto', 2048)
        batch = e.encode(image, now=.45)
        assert batch[0][1][1] & 1
        next_seq, updated, _ = apply(d, batch)
        assert next_seq == seq + 1 and updated.size == image.size
        if action in ('resize', 'reset'):
            assert batch[0][0] == b'V'
        else:
            assert batch[0][0] == b'F' and updated.tobytes() == image.tobytes()
    finally:
        e.close()


def test_late_video_error_after_acked_pc_patch_keeps_the_latest_edit_and_next_tile():
    """Model a delayed error from a PC peer while the sender is back on F1."""
    encoder, decoder = sender(), Decoder()
    image = document()

    def deliver(source, now):
        frames = encoder.encode(source, now=now)
        seq, bitmap, _ = apply(decoder, frames)
        typ = frames[0][0]
        encoder.policy.sent(seq, sum(len(payload)+5 for _, payload in frames), now=now,
                            preview=typ == b'V', video=typ == b'H')
        assert encoder.policy.ack(seq, now=now+.01)
        return seq, bitmap, frames

    try:
        deliver(image, 0)
        deliver(image, .4)
        noisy = Image.frombytes('RGB', image.size, random.Random(138).randbytes(3*1280*720))
        assert deliver(noisy, .55)[2][0][0] == b'H'
        assert deliver(image, .72)[2][0][0] == b'H'
        assert encoder.encode(image, now=1) == []
        previous, _, update = deliver(image, 3.1)
        check_pass(update, 256)

        encoder.configure_video(False, decode_failed=True)
        edited = image.copy()
        edited.paste((91,31,233), (25,32,78,84))
        seq, bitmap, reset = deliver(edited, 3.2)
        assert seq == previous+1 and reset[0][0] == b'F' and reset[0][1][1]&1
        assert bitmap.tobytes() == edited.tobytes()
        latest = edited.copy()
        latest.paste((37,148,70), (100,110,119,127))
        seq, bitmap, patch = deliver(latest, 3.3)
        assert seq == previous+2 and patch[0][0] == b'F' and not patch[0][1][1]&1
        assert bitmap.tobytes() == latest.tobytes()
    finally:
        encoder.close()


def test_motion_interrupts_a_repair_then_h264_returns_to_exact_tiles():
    e, d = sender(), Decoder()
    image = document()
    try:
        apply(d, e.encode(image, now=0))
        apply(d, e.encode(image, now=.4))
        noisy = Image.frombytes('RGB', image.size, random.Random(138).randbytes(3 * 1280 * 720))
        video = e.encode(noisy, now=.55)
        assert video[0][0] == b'H' and video[0][1][1] == 3
        apply(d, video)
        apply(d, e.encode(image, now=.72))
        assert e.encode(image, now=1) == []
        for i in range(100):
            batch = e.encode(image, now=3.1 + i * .1)
            check_pass(batch, 256)
            _, restored, _ = apply(d, batch)
            if not e.lossy:
                break
        assert not e.lossy and restored.tobytes() == image.tobytes()
    finally:
        e.close()


@pytest.mark.parametrize('pc', [False, True])
def test_authenticated_client_kind_gates_nonreset_frame(service, pc):
    receiver, connect, auth, *_ = service
    setup(receiver)
    if pc:
        peer = approved(service)
        sock = peer.connect('adaptive-v3').sock
    else:
        sock = connect()
    with sock:
        if not pc:
            auth(sock, {'codec': 'adaptive-v3'})
        send(sock, configured(role='display', display=True, strategy='auto',
                              video=True, rate_kbps=256))
        until(sock, 'ready')
        until(sock, 'state')
        kind, preview = receive(sock)
        assert kind == b'V'
        send(sock, dict(type='ack', sequence=VIDEO_HEADER.unpack_from(preview)[2]))
        kind, body = receive(sock)
        while kind == b'J':
            kind, body = receive(sock)
        assert kind == b'F'
        assert (body[1] & 1) == int(not pc)
        assert PNG_HEADER.unpack_from(body)[-1] > 0
        send(sock, dict(type='stop'))


def test_small_updates_revisit_restored_tiles_without_reusing_stale_bytes():
    # Incompressible and odd-size tiles, mutable input, two distant edits.
    size = (269, 209)
    image = Image.frombytes('RGB', size, random.Random(71).randbytes(3 * 269 * 209))
    e, d = sender(), Decoder()
    try:
        apply(d, e.encode(image, now=0))
        old_frames = []
        for i in range(80):
            if i < 12:
                image.putpixel((1, 1), (4, 5, i))
                image.putpixel((268, 208), (i, 7, 2))
            batch = e.encode(image, (1, 1, True), now=.4 + i * .1)
            check_pass(batch, 256)
            _, updated, _ = apply(d, batch)
            if i % 6 == 0:
                old_frames.append((updated, updated.tobytes()))
            if not e.lossy:
                break
        assert not e.lossy and updated.tobytes() == image.tobytes()
        assert all(saved.tobytes() == pixels for saved, pixels in old_frames)
    finally:
        e.close()


def test_large_but_sub_128k_motion_uses_video_before_a_multisecond_png(monkeypatch):
    # A visible 4x2 grid of high-entropy tiles costs about 96 KiB losslessly.
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'unit')
    for rate, expected in ((256, b'H'), (512, b'H'), (4096, b'F')):
        e = sender(rate)
        try:
            image = Image.new('RGB', (320, 240), 'black')
            e.encode(image, now=0)
            e.encode(image, now=.4)
            assert not e.lossy
            raw = random.Random(10).randbytes(256 * 128 * 3)
            image.paste(Image.frombytes('RGB', (256, 128), raw), (0, 0))
            batch = e.encode(image, now=.55)
            assert batch[0][0] == expected
            if expected == b'F':
                assert 96000 < sum(len(value) for _, value in batch) < 131072
        finally:
            e.close()


def test_scroll_during_partial_repair_never_queues_old_rows_or_copies_lossy_text(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'unit')
    e = sender()
    source = document((1280, 1400))
    draw = ImageDraw.Draw(source)
    for y in range(0, 1400, 3):
        draw.line((0, y, 55, y), fill=(y % 255, (y * 5) % 127, (y * 3) % 235))

    def view(i):
        return source.crop((0, i * 11, 1280, 720 + i * 11))

    try:
        e.encode(view(0), now=0)
        check_pass(e.encode(view(0), now=.4), 256)
        for i in range(1, 7):
            [(kind, body)] = e.encode(view(i), now=.4 + i * .5)
            assert kind == b'H' and body[1] == (3 if i == 1 else 2)
        assert e.encode(view(6), now=3.6) == []
        check_pass(e.encode(view(6), now=5.8), 256)
        # Scroll resumes while the canvas is still being restored.
        assert e.encode(view(7), now=5.9)[0][0] == b'H'
    finally:
        e.close()
