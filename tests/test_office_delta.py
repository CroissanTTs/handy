import importlib.util
import io
import random
import struct

import pytest
from PIL import Image

HEADER = struct.Struct('!BBIHHHHBHH')
COPY = struct.Struct('!HHHHHH')
PATCH = struct.Struct('!HHHHII')


class Decoder:
    def __init__(self):
        self.image = None
        self.cache = {}
        self.sequence = None
        self.snapshot = None
        self.copies = self.refs = self.pngs = 0

    def apply(self, chunks):
        for body in chunks:
            assert len(body) <= 1048576
            version, flags, seq, w, h, cx, cy, visible, nc, np = HEADER.unpack_from(body)
            assert version == 1 and nc <= 32 and np <= 4096
            if seq != self.sequence:
                self.sequence = seq
                self.snapshot = self.image.copy() if self.image else None
            if flags & 1:
                self.image = Image.new('RGB', (w, h))
                self.cache.clear()
            pos = HEADER.size
            for _ in range(nc):
                sx, sy, dx, dy, cw, ch = COPY.unpack_from(body, pos)
                pos += COPY.size
                self.image.paste(self.snapshot.crop((sx, sy, sx + cw, sy + ch)), (dx, dy))
                self.copies += 1
            for _ in range(np):
                x, y, pw, ph, cid, size = PATCH.unpack_from(body, pos)
                pos += PATCH.size
                assert 0 < pw <= 64 and 0 < ph <= 64 and 1 <= cid <= 256 and size <= 65536
                if size:
                    tile = Image.open(io.BytesIO(body[pos:pos + size])).convert('RGB')
                    assert tile.size == (pw, ph)
                    self.cache[cid] = tile
                    self.pngs += 1
                else:
                    self.refs += 1
                pos += size
                self.image.paste(self.cache[cid], (x, y))
            assert pos == len(body)
        if chunks:
            assert chunks[-1][1] & 2
        return self.image


def encoder():
    assert importlib.util.find_spec('windows.office_delta') is not None, 'Office tile encoder is missing'
    from windows.office_delta import TileEncoder
    return TileEncoder()


def test_initial_dirty_cursor_animation_cache_and_resize_are_pixel_exact():
    e, d = encoder(), Decoder()
    a = Image.new('RGB', (137, 75), '#112233')
    assert d.apply(e.encode(a)).tobytes() == a.tobytes()
    assert e.encode(a) == []
    b = a.copy()
    b.paste('#abcdef', (3, 4, 40, 50))
    assert d.apply(e.encode(b)).tobytes() == b.tobytes()
    before = d.refs
    assert d.apply(e.encode(a)).tobytes() == a.tobytes()
    assert d.refs > before
    cursor = e.encode(a, (10, 20, True))
    assert cursor and HEADER.unpack_from(cursor[0])[-1] == 0
    assert d.apply(cursor).tobytes() == a.tobytes()
    resized = a.resize((95, 132))
    chunks = e.encode(resized)
    assert chunks[0][1] & 1
    assert d.apply(chunks).tobytes() == resized.tobytes()


def test_verified_vertical_scroll_copies_and_repairs_are_exact():
    e, d = encoder(), Decoder()
    a = Image.frombytes('RGB', (192, 300), random.Random(4).randbytes(192 * 300 * 3))
    d.apply(e.encode(a))
    b = Image.new('RGB', a.size, 'white')
    b.paste(a.crop((0, 37, 192, 300)), (0, 0))
    b.paste('red', (11, 270, 30, 280))
    chunks = e.encode(b)
    assert d.apply(chunks).tobytes() == b.tobytes()
    assert d.copies > 0


def test_random_large_frame_chunks_cache_eviction_and_unchanged_frame():
    e, d = encoder(), Decoder()
    a = Image.frombytes('RGB', (1024, 768), random.Random(9).randbytes(1024 * 768 * 3))
    chunks = e.encode(a)
    assert len(chunks) >= 3
    assert all(not (c[1] & 1) for c in chunks[1:])
    assert all(not (c[1] & 2) for c in chunks[:-1])
    assert d.apply(chunks).tobytes() == a.tobytes()
    for seed in range(3):
        b = Image.frombytes('RGB', a.size, random.Random(seed).randbytes(1024 * 768 * 3))
        assert d.apply(e.encode(b)).tobytes() == b.tobytes()
    assert e.encode(b) == []


@pytest.mark.parametrize('size,cursor', [((4097, 1), (0, 0, False)), ((1, 4097), (0, 0, False)), ((5, 5), (5, 0, True))])
def test_rejects_unrepresentable_dimensions_and_cursor(size, cursor):
    with pytest.raises(ValueError):
        encoder().encode(Image.new('RGB', size), cursor)

def test_row_hash_collisions_never_create_unverified_scroll(monkeypatch):
    import windows.office_delta as module
    monkeypatch.setattr(module, 'hash', lambda row: 0, raising=False)
    e, d = encoder(), Decoder()
    a = Image.frombytes('RGB', (64, 150), random.Random(70).randbytes(64 * 150 * 3))
    b = Image.frombytes('RGB', a.size, random.Random(71).randbytes(64 * 150 * 3))
    d.apply(e.encode(a))
    chunks = e.encode(b)
    assert HEADER.unpack_from(chunks[0])[-2] == 0
    assert d.apply(chunks).tobytes() == b.tobytes()


def test_content_hash_collisions_do_not_alias_cache_dimensions(monkeypatch):
    import windows.office_delta as module
    class ConstantDigest:
        def digest(self):
            return bytes(32)
    monkeypatch.setattr(module.hashlib, 'sha256', lambda raw: ConstantDigest())
    e, d = encoder(), Decoder()
    a = Image.new('RGB', (134, 70), 'red')
    a.paste('blue', (128, 0, 134, 64))
    a.paste('green', (0, 64, 128, 70))
    d.apply(e.encode(a))
    b = a.copy()
    b.paste('yellow', (0, 0, 64, 64))
    b.paste('blue', (64, 0, 128, 64))
    b.paste('black', (128, 64, 134, 70))
    d.apply(e.encode(b))
    c = b.copy()
    c.paste('blue', (0, 0, 64, 64))
    assert d.apply(e.encode(c)).tobytes() == c.tobytes()

def test_sparse_animation_changes_do_not_emit_redundant_scroll_copies():
    e, d = encoder(), Decoder()
    a = Image.new('RGB', (192, 300), 'white')
    d.apply(e.encode(a))
    b = a.copy()
    b.paste('blue', (10, 100, 30, 120))
    chunks = e.encode(b)
    assert HEADER.unpack_from(chunks[0])[-2] == 0
    assert d.apply(chunks).tobytes() == b.tobytes()

def test_scroll_inside_pane_with_static_full_height_sidebars_uses_narrow_copy():
    e, d = encoder(), Decoder()
    a = Image.frombytes('RGB', (320, 300), random.Random(91).randbytes(320 * 300 * 3))
    d.apply(e.encode(a))
    b = a.copy()
    b.paste(a.crop((40, 37, 280, 300)), (40, 0))
    b.paste('white', (40, 263, 280, 300))
    chunks = e.encode(b)
    assert HEADER.unpack_from(chunks[0])[-2] > 0
    copy = COPY.unpack_from(chunks[0], HEADER.size)
    assert copy[0] == copy[2] == 40
    assert copy[4] < a.width
    assert d.apply(chunks).tobytes() == b.tobytes()


def test_matching_static_code_between_edits_is_not_a_scroll():
    # The repetitive middle matches shifted copies pixel for pixel, but
    # neither it nor the surrounding rows actually moved.
    from windows.office_delta import FrameChange
    before = Image.new('RGB', (512, 540))
    for row in range(540):
        before.paste((35 + (row % 24), 42, 56), (0, row, 512, row+1))
    after = before.copy()
    after.paste('cyan', (440, 0, 512, 44))
    after.paste('white', (0, 500, 96, 540))
    assert FrameChange(before, after).scroll is None
    e, d = encoder(), Decoder()
    d.apply(e.encode(before))
    messages = e.encode(after)
    assert HEADER.unpack_from(messages[0])[-2] == 0
    assert d.apply(messages).tobytes() == after.tobytes()


def test_scrolling_text_with_a_live_title_and_patterned_full_height_rail():
    # No entire-width row run survives a shift because the stationary sidebar
    # has labels throughout, including both ends. The old wide search fails.
    from windows.office_delta import FrameChange
    rng = random.Random(921)
    w, h = 608, 480
    rail = Image.frombytes('RGB', (80, h), rng.randbytes(80*h*3))
    for x, side in ((88, 0), (0, w-80)):
        for shift in (-32, 32):
            old = Image.new('RGB', (w, h), 'white')
            old.paste(rail, (side, 0))
            old.paste(Image.frombytes('RGB', (512, h-92), rng.randbytes(512*(h-92)*3)), (x, 56))
            new = old.copy()
            new.paste(old.crop((x, 56+shift, x+512, h-36+shift)), (x, 56))
            new.paste('cyan', (side+5, 8, side+35, 40))
            new.paste('navy', (side+1, h-24, side+32, h-4))
            copy = FrameChange(old, new).scroll
            assert copy is not None and copy[0] == copy[2] == x
            assert copy[1] - copy[3] == shift and copy[4] >= 512 and copy[5] >= 340
            for trim in (True, False):
                e, d = encoder(), Decoder()
                d.apply(e.encode(old, trim_tiles=trim))
                updates = e.encode(new, trim_tiles=trim)
                assert HEADER.unpack_from(updates[0])[-2] == 1
                assert d.apply(updates).tobytes() == new.tobytes()
                for row in (56, 71, 150, 238, h-43):
                    edited = new.copy()
                    edited.putpixel((side+7, row), (1, 35, 91))
                    d.apply(e.encode(old, trim_tiles=trim))
                    assert d.apply(e.encode(edited, trim_tiles=trim)).tobytes() == edited.tobytes()


def test_scroll_continues_when_a_corner_indicator_changes_above_a_static_rail():
    # A new edit widens the diff into a neighboring sidebar. Its fixed labels
    # must not force re-sending the moving text rows beside them.
    for direction in (-5, 5):
        for right in (False, True):
            rng = random.Random(88)
            w,h = 416,520
            x = 0 if right else 160
            sidebar = 300 if right else 0
            first = Image.new('RGB',(w,h))
            first.paste(Image.frombytes('RGB',(256,h-70),rng.randbytes(256*(h-70)*3)), (x,70))
            first.paste(Image.frombytes('RGB',(80,166),rng.randbytes(80*166*3)), (sidebar,70))
            second = first.copy()
            second.paste(first.crop((x,70+direction,x+256,h+direction)), (x,70))
            second.paste('red',(sidebar,0,sidebar+64,64))
            e,d = encoder(),Decoder()
            d.apply(e.encode(first,trim_tiles=True))
            packets = e.encode(second,trim_tiles=True)
            assert d.apply(packets).tobytes() == second.tobytes()
            assert HEADER.unpack_from(packets[0])[-2] == 1
            copy = COPY.unpack_from(packets[0], HEADER.size)
            assert copy[4] >= 256 and copy[5] >= h-80
            assert sum(map(len,packets)) < 10000
            # A tiny edit anywhere in the newly covered side rail must survive.
            for y in (72,103,181,233):
                edited = second.copy()
                edited.putpixel((sidebar+7,y),(230,228,24))
                d.apply(e.encode(first,trim_tiles=True))
                assert d.apply(e.encode(edited,trim_tiles=True)).tobytes() == edited.tobytes()
