"""A-064 controls. No screen access. Use the same optional lab environment."""
import ctypes
from pathlib import Path
from random import Random
import tempfile
import sys
import json
import unittest
from unittest.mock import patch

from PIL import Image
import windows_bands as study


def captured(dxgi, size, pad=0, tail=0):
    w, h = size
    stride = (4*w+255)//256*256
    row = bytes((31, 29, 22, 0)) * w + bytes([pad]) * (stride - 4*w)
    frame = bytearray(row * h)
    frame[(h-1)*stride+4*(w-1)] ^= tail
    buf = (ctypes.c_uint8 * len(frame)).from_buffer(frame)
    return dxgi._pixels(dxgi._Mapped(ctypes.addressof(buf), stride, len(buf)), size)


class Study(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.peer = study.load_peer(Path(folder.name))
        cls.encoder, cls.delta, cls.dxgi = cls.peer

    def compare(self, a, b, *, fallback=False):
        original = self.delta._changed_bands
        expected = original(a, b)
        for mode in study.MODES[1:]:
            scan = study.Scanner(original, mode)
            self.assertEqual(scan(a, b), expected, (mode, a.size))
            self.assertEqual(scan.fallbacks, int(fallback), mode)
        return expected

    def test_surface_stride_tail_and_shared_storage(self):
        for size in study.SIZES:
            a = captured(self.dxgi, size)
            b = captured(self.dxgi, size, 255)
            c = captured(self.dxgi, size, 254, 1)
            first, again = study.borrow(a), study.borrow(a)
            self.assertEqual(first.address, again.address)
            self.assertEqual(first.slice(12, 16).address, first.address+12)
            self.assertNotEqual(study.copied(first).address, first.address)
            self.assertEqual(self.compare(a, b), [])
            w, h = size
            step = 131072//(w*4)
            self.assertEqual(self.compare(b, c), [((h-1)//step*step, h)])

    def test_narrow_bands_and_full_fallback(self):
        a = study.picture((2048, 1024))
        for count in range(6):
            b = a.copy()
            for i in range(count):
                b.putpixel((0, 32*i), (5, 8, 99))
            b._handy_frozen = True
            expected = [(32*i, 32*i+16) for i in range(count)] if count <= 4 else [(0, 1024)]
            self.assertEqual(self.compare(a, b), expected)
        b = a.copy()
        b.putpixel((0, 15), (5, 8, 99))
        b.putpixel((0, 16), (5, 8, 99))
        b._handy_frozen = True
        self.assertEqual(self.compare(a, b), [(0, 32)])

    def test_mixed_changes(self):
        rng = Random(64)
        for size in ((513, 512), (1180, 820), (1366, 768), (1661, 1080)):
            a = study.picture(size)
            for _ in range(24):
                b = a.copy()
                for _ in range(rng.randrange(16)):
                    b.putpixel(tuple(rng.randrange(v) for v in size), (10, 12, 90))
                b._handy_frozen = True
                self.compare(a, b)

    def test_no_borrow_for_changed_samples_or_mutable_input(self):
        a = study.picture((1024, 512))
        moving = Image.new('RGB', a.size, 'magenta')
        moving._handy_frozen = True
        with patch.object(study, 'borrow', side_effect=AssertionError('unexpected export')):
            self.assertEqual(self.compare(a, moving), [(0, 512)])
            self.compare(a, a.copy(), fallback=True)
            self.compare(a, study.picture((1023, 512)), fallback=True)
            luma = a.convert('L')
            luma._handy_frozen = True
            self.compare(a, luma, fallback=True)
            small = study.picture((319, 161))
            self.compare(small, small, fallback=True)

    def test_split_storage_and_failed_export(self):
        a = captured(self.dxgi, (2560, 1660))
        b = captured(self.dxgi, (2560, 1660), tail=1)
        try:
            study.borrow(a)
            study.borrow(b)
        except ValueError:
            split = True
        else:
            split = False
        self.assertTrue(self.compare(a, b, fallback=split))
        a = study.picture((1024, 512))
        for error in (ValueError, BufferError, OSError):
            with patch.object(study, 'borrow', side_effect=error('split')):
                self.assertEqual(self.compare(a, a, fallback=True), [])

    def test_unavailable_view_still_sends_last_pixel(self):
        # Force a failed export on an eligible size. An equality decision made
        # in the fallback must match the ordinary encoder, including idle ticks.
        first = study.picture((1180, 820))
        second = first.copy()
        second.putpixel((1179, 819), (22, 29, 30))
        second._handy_frozen = True

        def send():
            encoder = self.encoder(enable_video=False)
            try:
                encoder.mobile_tiles = encoder.mobile_60 = True
                encoder.configure_strategy('office', 4096)
                encoder.encode(first, now=0)
                initial = encoder.encode(first, now=.45)
                self.assertTrue(initial)
                groups = [encoder.encode(im, now=.50 + i/60)
                          for i, im in enumerate((first, second, second, first, first))]
                self.assertEqual([bool(g) for g in groups], [False, True, False, True, False])
                return initial, groups
            finally:
                encoder.close()

        baseline = send()
        for mode in study.MODES[1:]:
            scan = study.Scanner(self.delta._changed_bands, mode)
            with patch.object(self.delta, '_changed_bands', scan), \
                    patch.object(study, 'borrow', side_effect=ValueError('split')):
                self.assertEqual(send(), baseline)
            self.assertGreaterEqual(scan.fallbacks, 2)
            self.assertEqual(scan.calls, 0)

    def test_balanced_order(self):
        rows = [study.ORDER[i:i+4] for i in range(0,16,4)]
        for group in rows + list(zip(*rows)):
            self.assertEqual(set(group), set(study.MODES))
        self.assertEqual(len({p for row in rows for p in zip(row, row[1:])}), 12)

    def test_packets_and_restore(self):
        original = self.delta._changed_bands
        for strategy in ('office', 'auto'):
            for pattern in ('equal', 'edge', 'renewal'):
                rows = [study.trial(self.peer, m, (1180, 820), strategy, pattern, 96) for m in study.MODES]
                self.assertEqual(len({r['packets'] for r in rows}), 1)
                for r in rows:
                    self.assertEqual(r['updates'], 96 if pattern == 'edge' else 32)
                    count = 4 if pattern == 'renewal' else 96
                    self.assertEqual(r['comparisons'], 0 if r['mode'] == 'rc30' else count)
                    self.assertIs(self.delta._changed_bands, original)


def coverage():
    """Check real RC 30 CPU conversion on deterministic input rows, never Map a device."""
    with tempfile.TemporaryDirectory(prefix='handy-layout-') as tmp:
        _, delta, dxgi = study.load_peer(Path(tmp))
        for size in (*study.SIZES, (2048, 2048), (2560, 1660), (2560, 1600), (3840, 2160)):
            trials = 24 if size in study.SIZES else 6
            eligible = 0
            for i in range(trials):
                a = captured(dxgi, size, i % 2)
                b = captured(dxgi, size, 128+i % 2, i % 2)
                expected = delta._changed_bands(a, b)
                contiguous = 0
                for image in (a, b):
                    try:
                        first = study.borrow(image)
                        second = study.borrow(image)
                    except (BufferError, ValueError):
                        continue
                    if first.address != second.address or first.size != 4 * size[0] * size[1]:
                        raise ValueError('Cannot confirm shared storage')
                    end = image.getpixel((size[0]-1, size[1]-1))
                    if first.slice(first.size-4, 4).to_pybytes()[:3] != bytes(end):
                        raise ValueError('Unexpected last pixel')
                    del first, second
                    contiguous += 1
                for mode in study.MODES[1:]:
                    scan = study.Scanner(delta._changed_bands, mode)
                    if (scan(a, b) != expected or scan.calls != int(contiguous == 2)
                            or scan.fallbacks != int(contiguous < 2)):
                        raise ValueError('Unexpected coverage or result')
                eligible += contiguous
                del a, b, image
            print(json.dumps(dict(limit=Image.core.get_block_size(), size=size, frames=trials*2,
                                  eligible=eligible)), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--coverage']:
        coverage()
    else:
        unittest.main()
