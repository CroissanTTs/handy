"""Lossless LRO1 tile encoder; no screen, input, or network side effects."""
from collections import OrderedDict
from functools import cached_property
import hashlib
import io
import struct
import zlib
from PIL import Image, ImageChops

HEADER = struct.Struct('!BBIHHHHBHH')
COPY = struct.Struct('!HHHHHH')
PATCH = struct.Struct('!HHHHII')
MAX_FRAME = 1048576
BATCH_TARGET = 65536
VIDEO_COST_LIMIT = 32768
TILE = 64
_SHORT_RGB_BYTES = TILE * 16 * 3
_SCROLL_SAMPLE_WIDTH = 128


def is_frozen(image):
    # Only the capture owner marks frames it never modifies after publication.
    return getattr(image, '_handy_frozen', False)


def snapshot(image):
    # Callers using ordinary mutable Pillow images still get an independent copy.
    return image if is_frozen(image) else image.copy()


def _changed_bands(old, new):
    """Find a few narrow bands by exact comparison, or use the full diff."""
    w, h = old.size
    full = [(0, h)]
    if (old.mode != 'RGB' or new.mode != 'RGB' or new.size != old.size
            or w * h < 512 * 512 or max(w, h) > 4096):
        return full
    # RGBX is a fast lossless copy from Pillow's RGB storage. A different
    # padding byte can only enlarge the band; the pixel diff ignores it.
    stride = 4 * w
    rows = (128 * 1024) // stride
    bands, dirty = [], 0
    try:
        before, after = old.load(), new.load()
        # A few changed samples can send motion straight to the full diff.
        # Matching samples never authorize skipping any rows.
        changed = 0
        for y in range(h // 32, h, h // 16):
            if any(before[x, y] != after[x, y] for x in range(w // 16, w, w // 8)):
                changed += 1
                if changed >= 3:
                    return full
        a = Image.core.raw_encoder('RGB', 'RGBX', 0, 1)
        b = Image.core.raw_encoder('RGB', 'RGBX', 0, 1)
        a.setimage(old.im, (0, 0, w, h))
        b.setimage(new.im, (0, 0, w, h))
        for top in range(0, h, rows):
            end = min(h, top + rows)
            n, status, left = a.encode(rows * stride)
            m, other, right = b.encode(rows * stride)
            # Never infer equality from a short block, early end or error.
            expected = (end - top) * stride
            if (not isinstance(left, bytes) or not isinstance(right, bytes)
                    or n != expected or m != expected or len(left) != expected or len(right) != expected
                    or status != other or status != int(end == h)):
                return full
            if left != right:
                dirty += end - top
                if bands and bands[-1][1] == top:
                    bands[-1] = bands[-1][0], end
                else:
                    bands.append((top, end))
                # Bound both the size and number of cropped differences.
                # Full diffs are cheaper for widespread motion.
                if dirty * 8 > h or len(bands) > 4:
                    return full
    except (AttributeError, BufferError, TypeError, ValueError, RuntimeError, OverflowError, OSError):
        # The optional raw encoder varies across Pillow builds.
        return full
    return bands


def _same_rgb(old, new, source, dest_y):
    """Prove a rectangle unchanged or vertically translated, with bounded scratch."""
    x, y, r, b = source
    if old.size != new.size or old.mode != 'RGB' or new.mode != 'RGB':
        return False
    height = b - y
    if not (0 <= x < r <= old.width and 0 <= y < b <= old.height and
            0 <= dest_y <= old.height - height):
        return False
    # Compare every byte. A difference in RGBX padding may cause a fallback,
    # never a false match. Keep both rolling buffers within 128 KiB.
    stride = (r - x) * 4
    rows = max(1, 65536 // stride)
    try:
        a = Image.core.raw_encoder('RGB', 'RGBX', 0, 1)
        b = Image.core.raw_encoder('RGB', 'RGBX', 0, 1)
        a.setimage(old.im, source)
        b.setimage(new.im, (x, dest_y, r, dest_y + height))
        for top in range(0, height, rows):
            end = min(height, top + rows)
            n, status, left = a.encode(rows * stride)
            m, other, right = b.encode(rows * stride)
            expected = (end - top) * stride
            if (not isinstance(left, bytes) or not isinstance(right, bytes)
                    or not n == m == len(left) == len(right) == expected
                    or not status == other == int(end == height) or left != right):
                return False
        return True
    except (AttributeError, BufferError, TypeError, ValueError, RuntimeError, OverflowError, OSError):
        return False


def unchanged_outside(old, new, window):
    """Verify every pixel outside an existing AVC region, skipping only its interior."""
    x, y, width, height = window
    w, h = old.size
    right, bottom = x + width, y + height
    if (old.mode != 'RGB' or new.mode != 'RGB' or old.size != new.size
            or not (0 <= x < right <= w and 0 <= y < bottom <= h)):
        return False
    return ((y == 0 or _same_rgb(old, new, (0, 0, w, y), 0)) and
            (bottom == h or _same_rgb(old, new, (0, bottom, w, h), bottom)) and
            (x == 0 or _same_rgb(old, new, (0, y, x, bottom), y)) and
            (right == w or _same_rgb(old, new, (right, y, w, bottom), y)))


def _scroll_column(old, new, hint):
    """Limit arithmetic to a moving pane only after proving both margins static."""
    w, h = old.size
    x, _, _, _, width, height = hint
    left, right = max(x-16, 0), min(x+width+16, w)
    if (w*h >= 1024*512 and height*3 >= h and 0 < right-left <= w//2
            and (left == 0 or _same_rgb(old, new, (0, 0, left, h), 0))
            and (right == w or _same_rgb(old, new, (right, 0, w, h), 0))):
        return left, right
    return 0, w


class FrameChange:
    """Reuse a pixel comparison only for the same pair of source objects."""
    def __init__(self, old, new, *, hint=None, window=None, pc_hint=None):
        self.old, self.new = old, new
        self._left = self._step = 0
        self._bands, self.box = [], None
        self._deferred = None
        self._dirty_height = 0
        if old is new:
            return
        if window and unchanged_outside(old, new, window):
            self._left, top, width, height = window
            right, bands = self._left + width, [(top, top + height)]
        else:
            bands, right = _changed_bands(old, new), old.width
            if (hint or pc_hint) and bands == [(0, old.height)]:
                if self._repeated_scroll(hint or pc_hint, not hint):
                    return
                if hint:
                    self._left, right = _scroll_column(old, new, hint)
                    self._step = hint[1] - hint[3]
        for top, end in bands:
            if top == 0 and end == old.height and not self._left and right == old.width:
                delta = ImageChops.difference(old, new)
            else:
                band = (self._left, top, right, end)
                delta = ImageChops.difference(old.crop(band), new.crop(band))
            bounds = delta.getbbox()
            if bounds:
                self._bands.append((top, delta))
                x, y, r, b = bounds
                x, r = self._left + x, self._left + r
                self._dirty_height += b - y
                if self.box:
                    # Bands are disjoint and ordered from top to bottom.
                    self.box = min(x, self.box[0]), self.box[1], max(r, self.box[2]), top + b
                else:
                    self.box = x, top + y, r, top + b

    def _repeated_scroll(self, hint, require_vote):
        # The old copy nominates a region, never authorizes one. Only an
        # exact current bounding box would reuse this shift in scroll().
        old, new = self.old, self.new
        sx, sy, x, y, w, h = hint
        step = sy - y
        top, right, bottom = min(sy, y), x + w, max(sy, y) + h
        if (not 0 < abs(step) < TILE or sx != x or min(w, h) < TILE
                or not (0 <= x < right <= old.width and 0 <= top < bottom <= old.height)
                or w * h < 512 * 512 or old.size != new.size or old.mode != 'RGB' or new.mode != 'RGB'
                or not (is_frozen(old) and is_frozen(new))):
            return False
        # A change on every edge makes the exact bounding box unambiguous.
        # Two opposite corners often suffice. Otherwise check thin edges.
        a, b = old.load(), new.load()
        if a[x, top] == b[x, top] or a[right-1, bottom-1] == b[right-1, bottom-1]:
            for edge in ((x, top, right, top+1), (x, bottom-1, right, bottom),
                         (x, top, x+1, bottom), (right-1, top, right, bottom)):
                if ImageChops.difference(old.crop(edge), new.crop(edge)).getbbox() is None:
                    return False
        if not (_same_rgb(old, new, (x, sy, right, sy+h), y)
                and unchanged_outside(old, new, (x, top, w, bottom-top))):
            return False
        # The PC wire path always chooses the longest sampled run. A
        # verified shift alone could pick a different move on repeating rows.
        if (require_vote and
                TileEncoder._scroll_candidate(old, new, (x, top, right, bottom), proven_step=step) != hint):
            return False
        # Exact COPY covers the overlap. The tile writer only asks about
        # the newly exposed rows, but other callers can still request the
        # original same-coordinate delta (both capture objects are frozen).
        strip = (x, y+h, right, bottom) if step > 0 else (x, top, right, y)
        self._bands.append((strip[1], ImageChops.difference(old.crop(strip), new.crop(strip))))
        self._left, self._step, self._dirty_height = x, step, bottom-top
        self.box = x, top, right, bottom
        self._deferred = x, y, right, y+h
        self.scroll = x, sy, x, y, w, h
        return True

    def _include_moved(self, box):
        x, y, right, end = self._deferred
        if box[1] < end and y < box[3] and box[0] < right and x < box[2]:
            delta = ImageChops.difference(self.old.crop(self._deferred), self.new.crop(self._deferred))
            self._bands.insert(0 if y < self._bands[0][0] else 1, (y, delta))
            self._deferred = None

    def crop_delta(self, box):
        # Keep desktop coordinates even for a tile crossing several bands.
        # Gaps are unchanged, so their exact differences are zero.
        if self._deferred:
            self._include_moved(box)
        x, y, r, b = box
        if len(self._bands) == 1:
            top, delta = self._bands[0]
            return delta.crop((x - self._left, y - top, r - self._left, b - top))
        out = Image.new(self.old.mode, (r - x, b - y))
        for top, delta in self._bands:
            if top < b and top + delta.height > y:
                out.paste(delta, (self._left - x, top - y))
        return out

    def has_changes(self, box):
        # Avoid allocating empty tiles between two widely separated edits.
        if self._deferred:
            self._include_moved(box)
        x, y, r, b = box
        for top, delta in self._bands:
            if top < b and top + delta.height > y:
                if delta.crop((x - self._left, y - top, r - self._left, b - top)).getbbox() is not None:
                    return True
        return False

    def changed_box(self, box):
        """Return the exact bounds of edits inside a desktop rectangle."""
        if self._deferred:
            self._include_moved(box)
        x, y, r, b = box
        result = None
        for top, delta in self._bands:
            if top >= b:
                break
            if top + delta.height <= y:
                continue
            dirty = delta.crop((x - self._left, y - top, r - self._left, b - top)).getbbox()
            if dirty is not None:
                # Bands are disjoint and ordered. Keep the untouched gaps
                # out of the search, including gaps between distant edits.
                left, first, right, last = dirty
                if result:
                    left, first, right = min(left, result[0]), result[1], max(right, result[2])
                result = left, first, right, last
        if result:
            return x + result[0], y + result[1], x + result[2], y + result[3]
        return None

    @cached_property
    def delta(self):
        """Materialize the full difference only for callers requesting it."""
        if self.old is self.new:
            return None
        if len(self._bands) == 1 and self._bands[0][1].size == self.old.size:
            return self._bands[0][1]
        return self.crop_delta((0, 0, *self.old.size))

    def _trim_rails(self, pane, first, last):
        # A copied span suppresses every tile in its destination rows. The
        # caller proved both margins unchanged between first and last. Keep
        # edits at either end of either margin in the normal patch stream.
        left, sy, _, top, width, height = pane
        stop = top + height
        for a, b in ((self.box[0], left), (left+width, self.box[2])):
            if a >= b:
                continue
            if top < first:
                edit = self.changed_box((a, top, b, first))
                if edit:
                    top = edit[3]
            if stop > last:
                edit = self.changed_box((a, last, b, stop))
                if edit:
                    stop = edit[1]
        if stop-top >= TILE:
            return left, sy+top-pane[3], left, top, width, stop-top
        return None

    def confirm_page_shift(self):
        """Recover an ambiguous row vote before promoting a page jump to video.

        Search at most 64 KiB per picture, one candidate per direction.
        Repeated labels can match the entire sample. Only a byte comparison
        of the full overlap qualifies the frame for a real tile measurement.
        """
        if (not self.box or self.old.mode != 'RGB' or self.new.mode != 'RGB'
                or self.old.size != self.new.size or self.scroll is not None):
            return False
        x, top, right, bottom = self.box
        h = bottom-top
        if right-x < 2*TILE or h < 3*TILE:
            return False
        width = min(24, 65536 // (3*h))
        if not width:
            return False
        band = (x, top, x+width, bottom)
        a, b = self.old.crop(band).tobytes(), self.new.crop(band).tobytes()
        stride = 3*width
        for old, new, down in ((a, b, False), (b, a, True)):
            offset = old.find(new[:stride*TILE], stride)
            if offset < 0 or offset % stride:
                continue
            shift = offset // stride
            height = h-shift
            if height < max(2*TILE, h//5):
                continue
            sy, dy = (top, top+shift) if down else (top+shift, top)
            if _same_rgb(self.old, self.new, (x, sy, right, sy+height), dy):
                # With little overlap, splitting across a copy boundary can
                # cost more than the existing dictionary of whole tiles.
                if 4*height >= 3*h:
                    self.scroll = x, sy, x, dy, right-x, height
                return True
        return False

    def _scroll_with_fixed_rail(self):
        """Retry once when a header/footer edit extends into a stationary rail."""
        x, y, right, bottom = self.box
        if right-x < 2*TILE or bottom-y < 3*TILE:
            return None
        inset = min(2*TILE, (bottom-y)//4)
        first, last = y+inset, bottom-inset
        # Cheap rejection for ordinary video. Only the exact bounds below
        # may exclude pixels from the copy; the two probes prove nothing.
        if (self.has_changes((x, first, x+8, last)) and
                self.has_changes((right-8, first, right, last))):
            return None
        body = self.changed_box((x, first, right, last))
        if not body or body[2]-body[0] < TILE or body[3]-body[1] < TILE:
            return None
        # Keep small differences in line length inside the verified pane.
        left = body[0] if body[0]-x >= 8 else x
        end = body[2] if right-body[2] >= 8 else right
        pane = TileEncoder._scroll(self.old, self.new, (left, y, end, bottom))
        if not pane:
            return None
        pane = self._trim_rails(pane, first, last)
        if pane:
            top, stop = pane[3], pane[3]+pane[5]
            # Repeating blank rows can match perfectly without moving a
            # single changed pixel. The first and last dirty rows are known.
            if (top <= body[1] < stop or top < body[3] <= stop or
                    self.has_changes((left, top, end, stop))):
                return pane
        return None

    @cached_property
    def scroll(self):
        # _scroll requires at least 64 differing rows. Exclude proven gaps.
        if self._dirty_height < 64:
            return None
        # Try the previous shift before searching again. The hint only
        # selects a candidate. Every destination pixel must compare equal.
        if 0 < abs(self._step) < TILE:
            x, y, r, b = self.box
            h = b - y - abs(self._step)
            sy = y + max(self._step, 0)
            dy = y + max(-self._step, 0)
            if h >= TILE and _same_rgb(self.old, self.new, (x, sy, r, sy+h), dy):
                return x, sy, x, dy, r-x, h
        copy = TileEncoder._scroll(self.old, self.new, self.box)
        if copy is None:
            return self._scroll_with_fixed_rail()
        # Repeated lines between an animated icon and new text can match
        # a vertical shift perfectly while the destination never moved.
        # _scroll requires 64 changed rows. If those could all lie outside
        # the copy, confirm that it would replace at least one pixel.
        _, _, x, y, w, h = copy
        if self.box[3] - self.box[1] - h >= TILE:
            moved = self.changed_box((x, y, x+w, y+h))
            if moved is None:
                return None
            # A changing toolbar icon can widen the diff into a fixed
            # sidebar. One narrower search may recover the entire pane
            # instead of retransmitting rows next to stationary labels.
            left, right = max(x, moved[0]-4), min(x+w, moved[2]+4)
            if w - (right-left) >= TILE and right-left >= TILE:
                pane = TileEncoder._scroll(self.old, self.new, (left, self.box[1], right, self.box[3]))
                if pane and pane[3] <= y and pane[3]+pane[5] >= y+h and pane[5] > h:
                    extended = self._trim_rails(pane, y, y+h)
                    if extended and extended[5] > h:
                        return extended
        return copy


class TileEncoder:
    def __init__(self):
        self.previous = None
        self.last_scroll = None
        self.cursor = None
        self.sequence = 0
        self.cache = OrderedDict()
        self.dictionary = False
        self.sources = {}
        self.destinations = {}
        self.patterns = {}
        self.search_bytes = 0
        self.stats = {'frames': 0, 'bytes': 0, 'pngs': 0, 'references': 0, 'copies': 0}

    @staticmethod
    def _scroll_candidate(old, new, box, *, proven_step=0):
        """Find the longest matching run in the sampled rows. This is not proof."""
        left, top, right, bottom = box
        w, h = right - left, bottom - top
        width = min(w, _SCROLL_SAMPLE_WIDTH)
        stride = width * 3

        def sample(image, start, end):
            area = left, start, right, end
            raw = image.resize((width, end-start), Image.Resampling.NEAREST, box=area).tobytes()
            return [raw[i:i + stride] for i in range(0, len(raw), stride)]

        ar = sample(old, top, bottom)
        # Only _repeated_scroll passes a step, after comparing every RGB
        # pixel of the overlap. Nearest-neighbour sampling changes width
        # alone, so the sampled rows are also identical. Keep all votes,
        # including ambiguous or repeating rows, in their original order.
        if proven_step > 0:
            br = ar[proven_step:] + sample(new, bottom-proven_step, bottom)
        elif proven_step < 0:
            br = sample(new, top, top-proven_step) + ar[:proven_step]
        else:
            br = sample(new, top, bottom)
        # Small animations and text updates do not justify searching static
        # background rows for an otherwise redundant copy.
        if sum(old_row != new_row for old_row, new_row in zip(ar, br)) < 64:
            return None
        positions = {}
        for y, row in enumerate(ar):
            positions.setdefault(row, []).append(y)
        # A bounded histogram avoids repeated counter lookups for adjacent
        # identical scanlines. Negative indices occupy the upper half.
        offsets = [0] * 1025
        order = []
        # Blank rows are too ambiguous to vote for an offset. They are still
        # included when checking the length of a matching run.
        for y in range(0, h, 2):
            matches = positions.get(br[y], ())
            if len(matches) > 64:
                continue
            for sy in matches:
                step = sy - y
                if step and -512 <= step <= 512:
                    if not offsets[step]:
                        order.append(step)
                    offsets[step] += 1
        best = (0, 0, 0)
        for delta in sorted(order, key=offsets.__getitem__, reverse=True)[:6]:
            # Only a strictly longer run can replace the current candidate.
            if h - abs(delta) <= best[2]:
                continue
            start, end, run = max(0, -delta), min(h, h - delta), 0
            if delta == proven_step or ar[start+delta:end+delta] == br[start:end]:
                best = start+delta, start, end-start
                continue
            for y in range(start, end):
                if ar[y + delta] == br[y]:
                    run += 1
                    if run > best[2]:
                        best = (y - run + 1 + delta, y - run + 1, run)
                else:
                    run = 0
        if best[2] >= TILE:
            sy, dy, height = best
            return left, top + sy, left, top + dy, w, height
        return None

    @staticmethod
    def _scroll(old, new, box):
        move = TileEncoder._scroll_candidate(old, new, box)
        if move is None:
            return None
        x, sy, _, dy, width, height = move
        if width > _SCROLL_SAMPLE_WIDTH:
            # Row samples only locate a candidate. Compare every RGB byte
            # in bounded strips, avoiding two full crops plus a diff image.
            rows = min(128, 65536 // width)
            for y in range(0, height, rows):
                end = min(y + rows, height)
                src = old.crop((x, sy + y, x + width, sy + end))
                dst = new.crop((x, dy + y, x + width, dy + end))
                if src.tobytes() != dst.tobytes():
                    return None
        return move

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

    def encode(self, image, cursor=(0, 0, False), *, change=None, trim_tiles=False):
        self.search_bytes = 0
        cursor = self.validate(image, cursor)
        if image.mode != 'RGB':
            image = image.convert('RGB')
        w, h = image.size
        cx, cy, visible = cursor
        reset = self.previous is None or self.previous.size != image.size
        if not reset and (change is None or change.old is not self.previous or change.new is not image):
            change = FrameChange(self.previous, image)
        box = None if reset else change.box
        if not reset and box is None:
            # After exact comparison, follow the latest immutable surface.
            # DXGI returns it again on idle ticks and pointer-only updates.
            if self.previous is not image and is_frozen(image):
                self.previous = image
            if cursor == self.cursor:
                return []
        copies = []
        copy = None
        if reset:
            self.clear()
        elif box is not None:
            copy = change.scroll
            if copy:
                copies.append(COPY.pack(*copy))
                dy, ch = copy[3], copy[5]
        self.last_scroll = copy
        patches = []
        region = (0, 0, w, h) if reset else box or (0, 0, 0, 0)
        for y in range(region[1] // TILE * TILE, region[3], TILE):
            top, bottom = max(y, region[1]), min(y + TILE, region[3])
            if copy:
                # A verified vertical move covers every changed pixel in
                # its rows and at least one tile in height. At most one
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
                area = x, top, tile_box[2], bottom
                if trim_tiles and not reset:
                    patch = self._changed_patch(image, change, tile_box, area)
                    if patch is None:
                        continue
                elif not reset and not change.has_changes(area):
                    continue
                else:
                    patch = self._patch(image, tile_box)
                patches.append(patch)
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

    def _changed_patch(self, image, change, tile_box, area=None):
        """Only for an exact base. A scroll may have painted part of this tile."""
        dirty = change.changed_box(area or tile_box)
        if dirty is None:
            return None
        if dirty != tile_box:
            # Undo and scroll-back often recover an entire cached tile.
            reference = self._patch(image, tile_box, references_only=True)
            if reference is not None:
                return reference
        return self._patch(image, dirty, compact=self.dictionary)

    def clear(self):
        self.cache.clear()
        self.sources.clear()
        self.destinations.clear()
        self.patterns.clear()
        self.search_bytes = 0

    def _compact(self, x, y, raw, cid, key):
        """Re-use exact bytes already sent on this canvas, never decoded video pixels."""
        grid = x // TILE, y // TILE
        previous = self.sources.get(grid)
        entry = self.cache.get(previous) if previous else None
        basis = entry if entry and previous == self.destinations.get(entry[0], (None,None))[1] else None
        old = self.destinations.pop(cid, None)
        self.patterns.pop(cid, None)
        if old and self.sources.get(old[0]) == old[1]:
            self.sources.pop(old[0])
        if key is None:
            return
        self.sources[grid] = key
        self.destinations[cid] = grid, key
        if basis is None or len(raw) < 64:
            source, packed = 257, zlib.compress(raw, 6 if len(raw) <= _SHORT_RGB_BYTES else 5)
        else:
            source, packed = basis[0], self._deflate(raw, basis[1])

        # Moving icons and cursors often resemble an older image more than
        # the preceding one. A small color-pair sketch picks at most one
        # alternate dictionary from this grid. Cap the CPU work per picture
        # and skip cheap text and incompressible data. The sketch never grants
        # a cache hit or changes the pixels, even if two sketches collide.
        if (len(packed) >= 384 and len(packed)*4 < len(raw)*3
                and self.search_bytes + len(raw) <= 12288):
            self.search_bytes += len(raw)
            labels = {zlib.crc32(raw[i:i+6]) & 1023 for i in range(0,len(raw)-3,3)}
            sketch = sum(1 << label for label in labels)
            best = None
            distance = 1025
            for slot, old_sketch in self.patterns.items():
                if self.destinations[slot][0] != grid:
                    continue
                diff = (old_sketch ^ sketch).bit_count()
                if diff < distance:
                    best, distance = slot, diff
            self.patterns[cid] = sketch
            if best is not None and best != source:
                other = self.cache.get(self.destinations[best][1])
                if other is not None and other[0] == best:
                    candidate = self._deflate(raw, other[1])
                    if len(candidate) < len(packed):
                        source, packed = best, candidate
        return source, packed

    @staticmethod
    def _deflate(raw, dictionary):
        # Up to 16 rows of a 64-wide tile. A slightly deeper match search
        # catches repeated strips of text. Keep the smaller hash table local
        # to these edits, and leave the full-window zdict and wire format intact.
        if len(raw) <= _SHORT_RGB_BYTES:
            stream = zlib.compressobj(6, memLevel=6, zdict=dictionary)
        else:
            stream = zlib.compressobj(5, zdict=dictionary)
        return stream.compress(raw) + stream.flush()

    def _lookup(self, image, tile_box):
        """Pack the validated tile directly, deferring a crop until a PNG miss."""
        x, y, r, b = tile_box
        width, height = r-x, b-y
        if (image.mode == 'RGB' and 0 <= x < r <= image.width and 0 <= y < b <= image.height
                and width <= TILE and height <= TILE):
            try:
                image.load()
                encoder = Image.core.raw_encoder('RGB', 'RGB', 0, 1)
                encoder.setimage(image.im, tile_box)
                length = width * height * 3
                count, status, raw = encoder.encode(length)
                if status == 1 and isinstance(raw, bytes) and count == len(raw) == length:
                    key = (width, height, hashlib.sha256(raw).digest())
                    return None, raw, key, self.cache.get(key)
            except (AttributeError, BufferError, TypeError, ValueError, RuntimeError, OverflowError, OSError):
                pass
        tile = image.crop(tile_box)
        raw = tile.tobytes()
        key = (*tile.size, hashlib.sha256(raw).digest())
        return tile, raw, key, self.cache.get(key)

    def video_tile_cost(self, image, change, limit=VIDEO_COST_LIMIT):
        """Capped byte cost for a lossy PC analysis canvas, never wire data.

        Match encode()'s full untrimmed tiles and batch headers up to the
        decision threshold. Keep visiting the cache in raster order after it.
        The caller commits the picture only once video encoding succeeds.
        """
        if (type(limit) is not int or not 0 < limit <= MAX_FRAME
                or self.previous is None or self.previous is not change.old or image is not change.new
                or change.box != (0, 0, *image.size) or change.scroll is not None):
            raise ValueError('Expected a bounded full-frame video probe without a copy')
        self.last_scroll = None
        self.search_bytes = 0
        cost = packet_size = HEADER.size
        count = 0
        w, h = image.size
        for y in range(0, h, TILE):
            for x in range(0, w, TILE):
                box = x, y, min(w, x + TILE), min(h, y + TILE)
                if not change.has_changes(box):
                    continue
                part = self._patch(image, box, cache_only=cost >= limit)
                if part is None:
                    continue
                if count and (packet_size + len(part) > BATCH_TARGET or count == 4096):
                    cost += HEADER.size
                    packet_size = HEADER.size
                    count = 0
                cost += len(part)
                packet_size += len(part)
                count += 1
        return min(limit, cost)

    def _patch(self, image, tile_box, *, references_only=False, compact=False, cache_only=False):
        x, y = tile_box[:2]
        tile, raw, key, entry = self._lookup(image, tile_box)
        tw, th = tile_box[2] - x, tile_box[3] - y
        # Compare bytes as well: content hashes alone never establish equality.
        if entry is not None and entry[1] == raw:
            cid = entry[0]
            png = b''
            self.cache.move_to_end(key)
            self.stats['references'] += 1
        else:
            if references_only:
                return None
            if entry is not None:
                # A hash collision replaces that key's own slot, never
                # another live slot still referenced by a different key.
                cid = entry[0]
                del self.cache[key]
            elif len(self.cache) == 256:
                _, (cid, _) = self.cache.popitem(last=False)
            else:
                cid = len(self.cache) + 1
            if compact:
                source, png = self._compact(x, y, raw, cid, key)
                self.cache[key] = (cid, raw)
                cid |= source << 16
                self.stats['packed'] = self.stats.get('packed', 0) + 1
            else:
                if self.destinations:
                    self._compact(x, y, raw, cid, None)
                if cache_only:
                    self.cache[key] = (cid, raw)
                    return None
                stream = io.BytesIO()
                if tile is None:
                    tile = image.crop(tile_box)
                tile.save(stream, format='PNG', compress_level=3)
                png = stream.getvalue()
                self.cache[key] = (cid, raw)
                self.stats['pngs'] += 1
        if cache_only:
            return None
        return PATCH.pack(x, y, tw, th, cid, len(png)) + png


class TileRepair:
    """Refine a PC visual in small passes. Keep coordinates, never stale pixels."""

    MAX_TILES = 64

    @classmethod
    def large_scroll(cls, change):
        # The cost of a copy plus its newly exposed strip assumes an exact
        # canvas. During repair the receiver would instead need all the rows.
        left, top, right, bottom = change.box
        area = cls.MAX_TILES * TILE * TILE
        if (right - left) * (bottom - top) <= area:
            return False
        copy = change.scroll
        return copy is not None and copy[4] * copy[5] > area

    def __init__(self, size, region=None):
        # An acknowledged exact desktop behind a localized preview only
        # owes repairs inside that window. Later edits can occur anywhere.
        self.region = region
        left, top, w, h = region or (0, 0, *size)
        self.background = OrderedDict.fromkeys(
            (x, y) for y in range(top, top + h, TILE) for x in range(left, left + w, TILE))
        self.edits = OrderedDict()
        self.edit_streak = 0

    @staticmethod
    def moved_content(change):
        """A copy covering blank or repeating rows can involve only a few actual edits."""
        copy = change.scroll
        if copy is None:
            return False
        _, _, x, y, width, height = copy
        rect = change.changed_box((x, y, x + width, y + height))
        if not rect or rect[3] - rect[1] < TILE or rect[2] - rect[0] < TILE:
            return False
        changed = 0
        for v in range(rect[1], rect[3], TILE):
            for u in range(rect[0], rect[2], TILE):
                if change.has_changes((u, v, min(rect[2], u+TILE), min(rect[3], v+TILE))):
                    changed += 1
                    if changed >= 12:
                        return True
        return False

    def next_batch(self, tiles, image, change, cursor, target, *, refine_edits=False):
        w, h = image.size
        tiles.search_bytes = 0
        if refine_edits and not getattr(self, '_centered', False):
            self._centered = True
            # Refine the reading area first on large desktops.
            cx, cy = cursor[:2] if cursor[2] else (w / 2, h / 2)
            self.background = OrderedDict.fromkeys(sorted(self.background, key=lambda pos:
                (pos[0] + TILE/2 - cx)**2 + 2*(pos[1] + TILE/2 - cy)**2))
        # If an earlier batch couldn't drain the live edits, reserve one
        # in six slots for untouched background. Carry the turn across calls:
        # even a noisy tile that fills a batch cannot starve the rest of the
        # screen. New edits still get the first slot on an idle canvas.
        share = refine_edits and bool(self.edits)
        if not share:
            self.edit_streak = 0
        # While the base is lossy a scroll copy could move old JPEG artifacts.
        # Only paint complete, current tiles.
        if change.box is not None:
            left, top, right, bottom = change.box
            for y in range(top // TILE * TILE, bottom, TILE):
                for x in range(left // TILE * TILE, right, TILE):
                    box = (x, y, min(x + TILE, w), min(y + TILE, h))
                    if not change.has_changes(box):
                        continue
                    key = x, y
                    # v4 requires complete tiles until *every* JPEG tile
                    # has been repaired, even on a tile already sent before.
                    # Coalesce changes by key and encode the newest full tile.
                    self.background.pop(key, None)
                    self.edits[key] = None
        # Cache slots are committed only for transmitted patches. Finish a
        # whole tile if it straddles the byte target. The per-session token
        # bucket still charges the actual bytes, including that last tile.
        patches = []
        size = HEADER.size
        while (self.edits or self.background) and size < target and len(patches) < self.MAX_TILES:
            pending = self.edits or self.background
            if share and self.edits and self.background:
                self.edit_streak += 1
                if self.edit_streak == 6:
                    pending = self.background
                    self.edit_streak = 0
            (x, y), _ = pending.popitem(last=False)
            area = (x, y, min(x+TILE, w), min(y+TILE, h))
            patch = tiles._patch(image, area, compact=refine_edits and tiles.dictionary)
            patches.append(patch)
            size += len(patch)
        tiles.sequence = (tiles.sequence + 1) & 0xffffffff
        payload = HEADER.pack(1, 2, tiles.sequence, w, h, *cursor, 0, len(patches))
        tiles.stats['frames'] += 1
        tiles.stats['bytes'] += size
        return payload + b''.join(patches), not (self.edits or self.background)
