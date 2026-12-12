"""Lossless LRO1 tile encoder; no screen, input, or network side effects."""
from collections import OrderedDict
import hashlib
import io
import struct
from PIL import ImageChops

HEADER = struct.Struct('!BBIHHHHBHH')
COPY = struct.Struct('!HHHHHH')
PATCH = struct.Struct('!HHHHII')
MAX_FRAME = 1048576
BATCH_TARGET = 65536
TILE = 64


class TileEncoder:
    def __init__(self):
        self.previous = None
        self.cursor = None
        self.sequence = 0
        self.cache = OrderedDict()
        self.stats = {'frames': 0, 'bytes': 0, 'pngs': 0, 'references': 0, 'copies': 0}

    @staticmethod
    def _scroll(old, new, box):
        """Find a row run inside the changed pane; verify bytes after hashes."""
        left, top, _, _ = box
        old, new = old.crop(box), new.crop(box)
        w, h = new.size
        stride = w * 3
        a, b = old.tobytes(), new.tobytes()
        ar = [a[i:i + stride] for i in range(0, len(a), stride)]
        br = [b[i:i + stride] for i in range(0, len(b), stride)]
        # Small animations and text updates do not justify searching static
        # background rows for an otherwise redundant copy.
        if sum(old_row != new_row for old_row, new_row in zip(ar, br)) < 64:
            return None
        positions = {}
        for y, row in enumerate(ar):
            positions.setdefault(hash(row), []).append(y)
        offsets = set()
        # A real scroll should cover at least 64 consecutive rows; sample every 32.
        for y in range(0, h, 32):
            for sy in positions.get(hash(br[y]), ()):
                if 0 < abs(sy - y) <= 512:
                    offsets.add(sy - y)
                    if len(offsets) >= 64:
                        break
            if len(offsets) >= 64:
                break
        best = (0, 0, 0)
        for delta in offsets:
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

    def encode(self, image, cursor=(0, 0, False)):
        cursor = self.validate(image, cursor)
        image = image.convert('RGB')
        w, h = image.size
        cx, cy, visible = cursor
        reset = self.previous is None or self.previous.size != image.size
        box = None if reset else ImageChops.difference(self.previous, image).getbbox()
        if not reset and box is None and cursor == self.cursor:
            return []
        copies = []
        base = self.previous
        if reset:
            self.cache.clear()
        elif box is not None:
            copy = self._scroll(self.previous, image, box)
            if copy:
                copies.append(COPY.pack(*copy))
                sx, sy, dx, dy, cw, ch = copy
                base = self.previous.copy()
                base.paste(self.previous.crop((sx, sy, sx + cw, sy + ch)), (dx, dy))
        patches = []
        for y in range(0, h, TILE):
            for x in range(0, w, TILE):
                tile_box = (x, y, min(x + TILE, w), min(y + TILE, h))
                if not reset and (box is None or tile_box[2] <= box[0] or tile_box[0] >= box[2]
                                  or tile_box[3] <= box[1] or tile_box[1] >= box[3]):
                    continue
                tile = image.crop(tile_box)
                raw = tile.tobytes()
                if base is not None and not reset and raw == base.crop(tile_box).tobytes():
                    continue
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
        self.previous = image.copy()
        self.cursor = cursor
        self.stats['frames'] += 1
        self.stats['bytes'] += sum(map(len, chunks))
        self.stats['copies'] += len(copies)
        return chunks
