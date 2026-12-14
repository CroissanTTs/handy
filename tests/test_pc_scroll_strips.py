"""Lossless PC scrolls on synthetic screens, with real tile and cache decoding."""
from contextlib import contextmanager
import time

import pytest
from PIL import ImageChops

from tests.test_office_server import FakeCapture, receive, send, service, until
from tests.test_office_session_v3 import configured
from tests.test_office_session_v2 import FakeDisplay
from tests.test_pc_remote import approved
from tests.test_pc_tile_repair import apply, document, sender
from tests.test_pc_frame_comparison import texture
from windows.office_budget import MediaBudget
from windows.office_delta import COPY, HEADER, PATCH, TILE, FrameChange, TileEncoder
from windows.pc_desktop import Decoder


def inspect_scroll(bodies, expected):
    """Validate one atomic frame independently of the viewer."""
    result = []
    sequence = HEADER.unpack_from(bodies[0])[2]
    for i, body in enumerate(bodies):
        version, flags, seq, w, h, _, _, _, copies, count = HEADER.unpack_from(body)
        assert version == 1 and seq == sequence and flags == (2 if i + 1 == len(bodies) else 0)
        assert copies == int(i == 0)
        offset = HEADER.size
        if copies:
            assert COPY.unpack_from(body, offset) == expected
            offset += COPY.size
        for _ in range(count):
            x, y, width, height, slot, length = PATCH.unpack_from(body, offset)
            assert 1 <= width <= TILE and 1 <= height <= TILE and 1 <= slot <= 256
            assert x + width <= w and y + height <= h
            if length:
                # A full tile can still be referenced, but no new PNG may
                # duplicate pixels inside the copied destination.
                assert y + height <= expected[3] or y >= expected[3] + expected[5]
            result.append((x, y, width, height, length))
            offset += PATCH.size + length
        assert offset == len(body)
    return result


def decode(viewer, bodies):
    for body in bodies[:-1]:
        assert viewer.decode(b'F', body) is None
    return viewer.decode(b'F', bodies[-1])


@pytest.mark.parametrize('dy', [-129, -65, -64, -63, -17, -1, 1, 11, 63, 64, 65, 129])
def test_unaligned_both_directions_and_split_packet_sequence_wrap(dy):
    old = document((975, 537))
    x, y, w, h = 39, 51, 877, 409
    pane = texture((w, h), 19)
    old.paste(pane, (x, y))
    new = old.copy()
    new.paste(ImageChops.offset(pane, 0, dy), (x, y))
    encoder, viewer = TileEncoder(), Decoder()
    encoder.sequence = 0xfffffffe
    _, before, _ = decode(viewer, encoder.encode(old))
    src, dst = y + max(0, -dy), y + max(0, dy)
    point = (x + 40, y + 6, True)
    bodies = encoder.encode(new, point, trim_tiles=True)
    patches = inspect_scroll(bodies, (x, src, x, dst, w, h - abs(dy)))
    assert all(x <= left and left + width <= x + w for left, _, width, _, _ in patches)
    assert sum(width * height for _, _, width, height, length in patches if length) <= w * abs(dy)
    if abs(dy) == 1:
        assert sum(map(len, bodies)) < 4200
    if abs(dy) >= 63:
        assert len(bodies) > 1
    seq, shown, cursor = decode(viewer, bodies)
    assert seq == 0 and cursor == point and shown.tobytes() == new.tobytes()
    assert before.tobytes() == old.tobytes()
    assert not encoder.encode(new, point, trim_tiles=True)


@pytest.mark.parametrize('width', [1, 87])
def test_minimum_copy_height_in_a_narrow_band_at_the_right_edge(width):
    page = document((1283, 1025))
    pane = texture((width, 73), 49)
    x = page.width - width
    page.paste(pane, (x, 665))
    encoder, viewer = TileEncoder(), Decoder()
    decode(viewer, encoder.encode(page))
    page.paste(ImageChops.offset(pane, 0, -9), (x, 665))
    bodies = encoder.encode(page, trim_tiles=True)
    parts = inspect_scroll(bodies, (x, 674, x, 665, width, 64))
    assert sum(w * h for _, _, w, h, length in parts if length) == width * 9
    assert decode(viewer, bodies)[1].tobytes() == page.tobytes()


def test_exposed_rows_at_both_ends_ignore_unchanged_pixels():
    w, h = 257, 354
    old = texture((w, h), 18)
    new = old.copy()
    new.paste(old.crop((0, 42, w, 320)), (0, 13))
    new.putpixel((0, 3), (11, 79, 201))
    new.putpixel((w - 1, h - 4), (25, 18, 127))
    encoder, viewer = TileEncoder(), Decoder()
    decode(viewer, encoder.encode(old))
    bodies = encoder.encode(new, trim_tiles=True)
    parts = inspect_scroll(bodies, (0, 42, 0, 13, w, 278))
    assert [p[:4] for p in parts] == [(0, 3, 1, 1), (w - 1, h - 4, 1, 1)]
    assert decode(viewer, bodies)[1].tobytes() == new.tobytes()


def test_scroll_back_can_reference_the_original_full_tiles_without_new_pngs():
    old = texture((384, 256), 64)
    moved = ImageChops.offset(old, 0, 1)
    encoder, viewer = TileEncoder(), Decoder()
    decode(viewer, encoder.encode(old))
    forward = encoder.encode(moved, trim_tiles=True)
    assert decode(viewer, forward)[1].tobytes() == moved.tobytes()
    count = encoder.stats['pngs']
    back = encoder.encode(old, trim_tiles=True)
    parts = inspect_scroll(back, (0, 1, 0, 0, 384, 255))
    assert len(parts) == 6 and all(part[2:] == (64, 64, 0) for part in parts)
    assert encoder.stats['pngs'] == count
    assert decode(viewer, back)[1].tobytes() == old.tobytes()
    repeated = encoder.encode(moved, trim_tiles=True)
    parts = inspect_scroll(repeated, (0, 0, 0, 1, 384, 255))
    assert len(parts) == 6 and all(part[2:] == (64, 1, 0) for part in parts)
    assert decode(viewer, repeated)[1].tobytes() == moved.tobytes()


def test_partial_strips_survive_slot_reuse_and_are_retired_by_resize():
    sheet = texture((512, 512), 40)
    encoder, viewer = TileEncoder(), Decoder()
    for i in range(45):
        page = sheet.crop((0, i, 512, 320 + i))
        bodies = encoder.encode(page, trim_tiles=True)
        if i:
            parts = inspect_scroll(bodies, (0, 1, 0, 0, 512, 319))
            assert len(parts) == 8 and all(p[3] == 1 for p in parts)
        assert decode(viewer, bodies)[1].tobytes() == page.tobytes()
    assert encoder.stats['pngs'] > 256 and len(encoder.cache) == len(viewer.tiles) == 256
    page = sheet.crop((0, 0, 512, 320))
    assert decode(viewer, encoder.encode(page, trim_tiles=True))[1].tobytes() == page.tobytes()
    small = page.crop((17, 2, 123, 63))
    reset = encoder.encode(small, trim_tiles=True)
    assert reset[0][1] & 1
    assert decode(viewer, reset)[1].tobytes() == small.tobytes()
    assert len(encoder.cache) == len(viewer.tiles) == 2


def test_mismatched_pixel_outside_row_samples_disables_copy_for_dense_edits():
    old = texture((512, 293), 11)
    new = ImageChops.offset(old, 0, 3)
    pixel = new.getpixel((1, 128))
    new.putpixel((1, 128), (pixel[0] ^ 1, *pixel[1:]))
    assert FrameChange(old, new).scroll is None
    encoder, reference, viewer = TileEncoder(), TileEncoder(), Decoder()
    decode(viewer, encoder.encode(old))
    reference.encode(old)
    bodies = encoder.encode(new, trim_tiles=True)
    assert bodies == reference.encode(new)
    assert decode(viewer, bodies)[1].tobytes() == new.tobytes()


@contextmanager
def exact_desktop(mode='auto', rate=256, pc=True, video=True, failed=False):
    page = document((960, 540))
    pane = texture((512, 320), 542)
    page.paste(pane, (38, 14))
    encoder, viewer = sender(rate, mode, pc), Decoder()
    try:
        encoder.configure_video(video, decode_failed=failed)
        if failed:
            encoder.request_reset()
        for i in range(200):
            batch = encoder.encode(page, now=i * .5)
            if batch:
                _, shown, _ = apply(viewer, batch)
                if not encoder.lossy:
                    break
        assert not encoder.lossy and shown.tobytes() == page.tobytes()
        yield encoder, viewer, page, pane, i * .5 + 3
    finally:
        encoder.close()


@pytest.mark.parametrize('mode,rate,video,failed', [
    ('office', 256, False, False), ('auto', 256, True, False), ('video', 512, True, False),
    ('auto', 4096, False, False), ('auto', 1024, False, True),
])
def test_exact_pc_base_uses_actual_strip_cost_and_keeps_edits_exact(mode, rate, video, failed):
    with exact_desktop(mode, rate, video=video, failed=failed) as (encoder, viewer, page, pane, t):
        seq = encoder.sequence
        for i in range(1, 5):
            page.paste(ImageChops.offset(pane, 0, i), (38, 14))
            point = 110 + i, 210, True
            batch = encoder.encode(page, point, now=t + i * .08)
            (kind, raw), = batch
            assert kind == b'F' and len(raw) < 3000
            parts = inspect_scroll([raw], (38, 14, 38, 15, 512, 319))
            assert sum(w * h for _, _, w, h, length in parts if length) == 512
            n, shown, cursor = apply(viewer, batch)
            assert n == seq + i and cursor == point and not encoder.lossy
            assert shown.tobytes() == page.tobytes()
        page.putpixel((163, 202), (3, 45, 98))
        n, shown, _ = apply(viewer, encoder.encode(page, point, now=t + .5))
        assert n == seq + 5 and shown.tobytes() == page.tobytes()


def test_auto_can_keep_up_with_small_steps_without_an_initial_burst():
    with exact_desktop(rate=256) as (encoder, viewer, page, pane, t):
        clock = [t]
        budget = MediaBudget(256, clock=lambda: clock[0])
        assert budget.delay_for(budget.burst_bytes) == 0
        for i in range(1, 13):
            clock[0] = t + i * .08
            page.paste(ImageChops.offset(pane, 0, i), (38, 14))
            (kind, raw), = encoder.encode(page, now=clock[0])
            assert kind == b'F' and budget.delay_for(len(raw)) == 0
            assert viewer.decode(kind, raw)[1].tobytes() == page.tobytes()


def test_non_pc_office_keeps_original_full_tiles():
    with exact_desktop('office', pc=False) as (encoder, viewer, page, pane, t):
        reference = encoder._copy_tiles(encoder.tiles)
        page.paste(ImageChops.offset(pane, 0, 1), (38, 14))
        batch = encoder.encode(page, now=t)
        bodies = reference.encode(page)
        assert batch == [(b'F', body) for body in bodies]
        assert sum(map(len, bodies)) > 64000
        assert apply(viewer, batch)[1].tobytes() == page.tobytes()


def media(sock, messages):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        kind, raw = receive(sock)
        if kind != b'J':
            return kind, raw
        assert raw['type'] in ('ping', 'state', 'status', 'keepalive')
        if raw['type'] == 'ping':
            send(sock, dict(type='pong'))
        else:
            messages.append(raw)
    pytest.fail('No complete visual arrived')


def test_signed_desktop_sends_one_narrow_batch_per_move(service):
    page = document((960, 540))
    pane = texture((512, 320), 542)
    page.paste(pane, (38, 14))
    class Screen(FakeCapture):
        image = page

        async def read(self):
            self.reads += 1
            return self.image, (0, 0, False)

    class Monitor(FakeDisplay):
        async def configure(self, width, height, enabled=True, **kwargs):
            return dict(width=page.width, height=page.height, adapted=False, reason='disabled')

    screen, viewer = Screen(), Decoder()
    host = service[0]
    host.display_factory = lambda _: Monitor()
    host.capture_factory = lambda: screen
    with approved(service).connect('adaptive-v3').sock as sock:
        sock.settimeout(6)
        send(sock, configured(role='display', display=True, width=960, height=540,
                              strategy='office', video=False, rate_kbps=4096))
        until(sock, 'ready')
        assert until(sock, 'state')['display']
        for expected in (1, 2):
            result = None
            while result is None:
                result = viewer.decode(*media(sock, []))
            assert result[0] == expected
            send(sock, dict(type='ack', sequence=expected))
        assert result[1].tobytes() == page.tobytes()
        for i in range(1, 4):
            frame = page.copy()
            frame.paste(ImageChops.offset(pane, 0, i), (38, 14))
            screen.image = frame
            kind, raw = media(sock, [])
            assert kind == b'F' and len(raw) < 3000
            inspect_scroll([raw], (38, 14, 38, 15, 512, 319))
            n, shown, _ = viewer.decode(kind, raw)
            assert n == i + 2 and shown.tobytes() == frame.tobytes()
            send(sock, dict(type='ack', sequence=n))
        # Editing a copied row must not retransmit a whole tile of texture.
        edited = frame.copy()
        edited.putpixel((162, 199), (10, 64, 99))
        for expected, image in enumerate((edited, frame), 6):
            screen.image = image
            kind, raw = media(sock, [])
            assert kind == b'F' and len(raw) < 120
            assert HEADER.unpack_from(raw)[-2:] == (0, 1)
            assert PATCH.unpack_from(raw, HEADER.size)[:4] == (162, 199, 1, 1)
            n, shown, _ = viewer.decode(kind, raw)
            assert n == expected and shown.tobytes() == image.tobytes()
            send(sock, dict(type='ack', sequence=n))
        send(sock, dict(type='stop'))
