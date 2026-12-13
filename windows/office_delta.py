"""Lossless LRO1 tile encoder; no screen, input, or network side effects."""
from collections import Counter, OrderedDict
from functools import cached_property
import hashlib
import io
import struct
from PIL import Image, ImageChops

HEADER = struct.Struct('!BBIHHHHBHH')
COPY = struct.Struct('!HHHHHH')
PATCH = struct.Struct('!HHHHII')
MAX_FRAME = 1048576
BATCH_TARGET = 65536
TILE = 64


def snapshot(image):
    # Only the capture owner marks frames it never modifies after publication.
    # Callers using ordinary mutable Pillow images still get an independent copy.
    return image if getattr(image, '_handy_frozen', False) else image.copy()


class FrameChange:
    """Reuse a pixel comparison only for the same pair of source objects."""
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.delta = None if old is new else ImageChops.difference(old, new)
        self.box = self.delta.getbbox() if self.delta is not None else None

    @cached_property
    def scroll(self):
        if self.box is None or self.box[3] - self.box[1] < 64:
            return None
        return TileEncoder._scroll(self.old, self.new, self.box)


class TileEncoder:
    def __init__(self):
        self.previous = None
        self.cursor = None
        self.sequence = 0
        self.cache = OrderedDict()
        self.stats = {'frames': 0, 'bytes': 0, 'pngs': 0, 'references': 0, 'copies': 0}

    @staticmethod
    def _scroll(old, new, box):
        """Find candidates on narrow rows, then verify every pixel before copying."""
        left, top, right, bottom = box
        w, h = right - left, bottom - top
        width = min(w, 128)
        stride = width * 3
        a, b = (im.resize((width, h), Image.Resampling.NEAREST, box=box).tobytes()
                for im in (old, new))
        ar = [a[i:i + stride] for i in range(0, len(a), stride)]
        br = [b[i:i + stride] for i in range(0, len(b), stride)]
        # Small animations and text updates do not justify searching static
        # background rows for an otherwise redundant copy.
        if sum(old_row != new_row for old_row, new_row in zip(ar, br)) < 64:
            return None
        positions = {}
        for y, row in enumerate(ar):
            positions.setdefault(hash(row), []).append(y)
        offsets = Counter()
        # Blank rows are too ambiguous to vote for an offset. They are still
        # included when checking the length of a matching run.
        for y in range(0, h, 2):
            matches = positions.get(hash(br[y]), ())
            if len(matches) > 64:
                continue
            for sy in matches:
                if 0 < abs(sy - y) <= 512:
                    offsets[sy - y] += 1
        best = (0, 0, 0)
        for delta, _ in offsets.most_common(6):
            # Only a strictly longer run can replace the current candidate.
            if h - abs(delta) <= best[2]:
                continue
            start, run = max(0, -delta), 0
            for y in range(start, min(h, h - delta)):
                if ar[y + delta] == br[y]:
                    run += 1
                    if run > best[2]:
                        best = (y - run + 1 + delta, y - run + 1, run)
                else:
                    run = 0
        if best[2] >= 64:
            sy, dy, height = best
            if width != w:
                # Row samples only locate a candidate. Compare every RGB byte
                # in bounded strips, avoiding two full crops plus a diff image.
                rows = min(128, 65536 // w)
                for y in range(0, height, rows):
                    end = min(y + rows, height)
                    src = old.crop((left, top + sy + y, right, top + sy + end))
                    dst = new.crop((left, top + dy + y, right, top + dy + end))
                    if src.tobytes() != dst.tobytes():
                        return None
            return (left, top + sy, left, top + dy, w, height)
        return None

    @staticmethod
    def validate(image, cursor):
        w, h = image.size
        if not (0 < w <= 4096 and 0 < h <= 4096 and w * h <= 8847360):
            raise ValueError('Unsupported desktop size')
        if not isinstance(cursor, (tuple, list)) or len(cursor) != 3:
            raise ValueError('Invalid cursor')
        cx, cy, visible = cursor
        if type(cx) is not int or type(cy) is not int or type(visible) is not bool:
            raise ValueError('Invalid cursor')
        if visible and not (0 <= cx < w and 0 <= cy < h):
            raise ValueError('Invalid cursor position')
        if not visible:
            cx = cy = 0
        return cx, cy, visible

    def encode(self, image, cursor=(0, 0, False), *, change=None):
        cursor = self.validate(image, cursor)
        if image.mode != 'RGB':
            image = image.convert('RGB')
        w, h = image.size
        cx, cy, visible = cursor
        reset = self.previous is None or self.previous.size != image.size
        if not reset and (change is None or change.old is not self.previous or change.new is not image):
            change = FrameChange(self.previous, image)
        box = None if reset else change.box
        if not reset and box is None and cursor == self.cursor:
            return []
        copies = []
        copy = None
        if reset:
            self.cache.clear()
        elif box is not None:
            copy = change.scroll
            if copy:
                copies.append(COPY.pack(*copy))
                dy, ch = copy[3], copy[5]
        patches = []
        region = (0, 0, w, h) if reset else box or (0, 0, 0, 0)
        for y in range(region[1] // TILE * TILE, region[3], TILE):
            top, bottom = max(y, region[1]), min(y + TILE, region[3])
            if copy:
                # A verified vertical move spans the entire width of the
                # difference box and at least one tile in height. At most one
                # uncovered strip can remain per tile row. Test that strip in
                # the existing diff, without composing a second full desktop.
                if top < dy:
                    bottom = min(bottom, dy)
                else:
                    top = max(top, dy + ch)
                if top >= bottom:
                    continue
            for x in range(region[0] // TILE * TILE, region[2], TILE):
                tile_box = (x, y, min(x + TILE, w), min(y + TILE, h))
                if not reset and change.delta.crop((x, top, tile_box[2], bottom)).getbbox() is None:
                    continue
                tile = image.crop(tile_box)
                raw = tile.tobytes()
                tw, th = tile.size
                key = (tw, th, hashlib.sha256(raw).digest())
                entry = self.cache.get(key)
                # Compare bytes as well: content hashes alone never establish equality.
                if entry is not None and entry[1] == raw:
                    cid = entry[0]
                    png = b''
                    self.cache.move_to_end(key)
                    self.stats['references'] += 1
                else:
                    if entry is not None:
                        # A hash collision replaces that key's own slot, never
                        # another live slot still referenced by a different key.
                        cid = entry[0]
                        del self.cache[key]
                    elif len(self.cache) == 256:
                        _, (cid, _) = self.cache.popitem(last=False)
                    else:
                        cid = len(self.cache) + 1
                    stream = io.BytesIO()
                    tile.save(stream, format='PNG', compress_level=3)
                    png = stream.getvalue()
                    self.cache[key] = (cid, raw)
                    self.stats['pngs'] += 1
                patches.append(PATCH.pack(x, y, tw, th, cid, len(png)) + png)
        self.sequence = (self.sequence + 1) & 0xffffffff
        chunks = []
        batch, size = [], HEADER.size + sum(map(len, copies))
        groups = []
        for patch in patches:
            if batch and (size + len(patch) > BATCH_TARGET or len(batch) == 4096):
                groups.append(batch)
                batch, size = [], HEADER.size
            batch.append(patch)
            size += len(patch)
        groups.append(batch)
        for index, batch in enumerate(groups):
            flags = (1 if reset and index == 0 else 0) | (2 if index == len(groups) - 1 else 0)
            batch_copies = copies if index == 0 else []
            chunks.append(HEADER.pack(1, flags, self.sequence, w, h, cx, cy, visible,
                                      len(batch_copies), len(batch)) + b''.join(batch_copies + batch))
        if reset or box is not None:
            self.previous = snapshot(image)
        self.cursor = cursor
        self.stats['frames'] += 1
        self.stats['bytes'] += sum(map(len, chunks))
        self.stats['copies'] += len(copies)
        return chunks
