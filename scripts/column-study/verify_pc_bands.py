"""Opt-in offline exercise of matched kernels. Never use an installed peer."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from PIL import Image

import pc_bands as study


class NativeScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        cls.peer = study.load_peer(folder)
        cls.native = study.Native(folder)
        cls.addClassCleanup(cls.native.close)

    def test_toolchains_do_not_require_apple_counters_for_windows(self):
        self.assertEqual(study.library_options('darwin'), ('.dylib', ['-fPIC', '-dynamiclib']))
        self.assertEqual(study.library_options('win32'), ('.dll', ['-shared']))
        with self.assertRaises(ValueError):
            study.library_options('unknown')
        with mock.patch.object(study.sys, 'platform', 'win32'):
            self.assertEqual(self.native.usage(), (0,) * 4)

    def test_frozen_image_with_multiple_blocks_keeps_the_original_comparison(self):
        # The default Pillow allocator splits the two 17 MB images. A machine
        # with a larger block setting may instead expose contiguous buffers.
        ref = self.peer.delta._changed_bands
        first = study.picture(2560, 1660)
        second = first.copy()
        second.putpixel((2559, 1659), (22, 29, 30))
        second._handy_frozen = True
        try:
            study.na.c_array(first)
            study.na.c_array(second)
        except ValueError:
            split = True
        else:
            split = False
        for mode in ('c', 'rust', 'copy'):
            start = self.native.fallbacks
            probe = self.native.scanner(ref, mode)
            self.assertEqual(probe(first, second), ref(first, second))
            self.assertEqual(self.native.fallbacks - start, int(split))

    def test_rejects_invalid_lengths_before_any_read(self):
        ffi = self.native.ffi
        result = ffi.new('unsigned int[8]')
        tiny = ffi.new('unsigned char[1]')
        for scan in self.native.kernels.values():
            for w, h, n in ((0, 4096, 1), (4097, 1080, 1), (512, 512, 1), (1, 1, 0)):
                self.assertEqual(scan(tiny, n, tiny, n, w, h, result), -2)
            self.assertEqual(scan(ffi.NULL, 1048576, tiny, 1, 512, 512, result), -2)

    def test_every_visible_pixel_and_merged_ranges_match_the_peer(self):
        ref = self.peer.delta._changed_bands
        for width, height in ((513, 512), (1366, 768), (1661, 1080)):
            first = study.picture(width, height)
            step = 131072 // (4 * width)
            for ys in ((), (0,), (height - 1,), (step - 1, step), (step, 4 * step),
                       tuple(range(0, height, step * 2)), tuple(range(height // 3))):
                after = first.copy()
                for i, y in enumerate(ys):
                    after.putpixel((width - 1 if i % 2 == 0 else 0, y), (10, 2, 3))
                after._handy_frozen = True
                expected = ref(first, after)
                for mode in ('c', 'rust', 'copy'):
                    probe = self.native.scanner(ref, mode)
                    self.assertEqual(probe(first, after), expected, (width, mode, ys[:2]))

    def test_padded_bgrx_import_preserves_the_last_column_and_ignored_row_bytes(self):
        w, h, pitch = 1366, 768, 5504
        row = bytes([31, 29, 22, 0]) * w
        raw = bytearray((row + bytes(pitch - 4 * w)) * h)

        def capture():
            image = Image.frombytes('RGB', (w, h), memoryview(raw), 'raw', 'BGRX', pitch, 1)
            image._handy_frozen = True
            return image

        a = capture()
        for y in range(h):
            raw[y * pitch + 4 * w:y * pitch + pitch] = b'\xff' * (pitch - 4 * w)
        b = capture()
        raw[(h - 1) * pitch + 4 * (w - 1)] ^= 1
        c = capture()
        self.assertEqual(a.getpixel((w - 1, h - 1)), (22, 29, 31))
        self.assertEqual(c.getpixel((w - 1, h - 1)), (22, 29, 30))
        for mode in ('c', 'rust', 'copy'):
            scan = self.native.scanner(self.peer.delta._changed_bands, mode)
            start = self.native.native_calls
            self.assertEqual(scan(a, b), [])
            self.assertEqual(scan(b, c), [(759, 768)])
            self.assertEqual(self.native.native_calls - start, 2)

    def test_four_disjoint_bands_fit_and_a_fifth_requires_the_full_diff(self):
        first = study.picture(2048, 1024)
        ref = self.peer.delta._changed_bands
        for count in (4, 5):
            candidate = first.copy()
            for i in range(count):
                candidate.putpixel((0, 32 * i), (20, 22, 34))
            candidate._handy_frozen = True
            bands = ref(first, candidate)
            expected = [(32*i, 32*i+16) for i in range(count)] if count == 4 else [(0, 1024)]
            self.assertEqual(bands, expected)
            for mode in ('c', 'rust', 'copy'):
                self.assertEqual(self.native.scanner(ref, mode)(first, candidate), expected)

    def test_large_motion_exits_before_export_and_never_certifies_equality(self):
        first = study.picture(1180, 820)
        second = Image.new('RGB', first.size, (255, 0, 255))
        second._handy_frozen = True
        ref = self.peer.delta._changed_bands
        with mock.patch.object(study.na, 'c_array', side_effect=AssertionError('unnecessary export')):
            for mode in ('c', 'rust', 'copy'):
                self.assertEqual(self.native.scanner(ref, mode)(first, second), [(0, 820)])

    def test_non_native_layouts_and_invalid_inputs_defer_to_the_peer(self):
        def fallback(old, new):
            return 'original'
        probe = self.native.scanner(fallback, 'rust')
        frozen = study.picture(640, 480)
        self.assertEqual(probe(frozen, frozen.copy()), 'original')
        self.assertEqual(probe(frozen, study.picture(641, 480)), 'original')
        small = study.picture(192, 128)
        self.assertEqual(probe(small, small), 'original')
        bad = frozen.convert('L')
        bad._handy_frozen = True
        self.assertEqual(probe(bad, bad), 'original')
        with mock.patch.object(study.na, 'c_array', side_effect=ValueError('split')):
            self.assertEqual(probe(frozen, study.picture(640, 480)), 'original')

    def test_renewal_checks_each_replacement_and_skips_the_following_23(self):
        for mode in ('rc30', 'c', 'rust', 'copy'):
            row = study.run(self.peer, self.native, mode, (1180, 820), 'renewal', 'auto', 96)
            self.assertEqual(row['native_calls'], 0 if mode == 'rc30' else 4)
            self.assertEqual(row['sent_ticks'], 32)
            self.assertEqual(row['fallbacks'], 0)

    def test_summary_requires_identical_packets_and_balanced_order(self):
        rows = [dict(size=(1180, 820), pattern='equal', samples=24, strategy='auto', mode=mode,
                     cpu_ms=2 if mode == 'rc30' else 1, elapsed_ms=2, mJ=1, million_instructions=8,
                     packets='1' * 64, sent_ticks=8, native_calls=0 if mode == 'rc30' else 24,
                     fallbacks=0, performance_core_share=1) for mode in study.order()]
        self.assertEqual(study.summarize(rows)['metrics']['cpu_ms']['rust'], 1)
        rows[1]['mJ'] = None
        self.assertNotIn('mJ', study.summarize(rows)['metrics'])
        for changes in (dict(packets='f' * 64), dict(fallbacks=1), dict(size=(1920, 1080)),
                        dict(native_calls=7), dict(cpu_ms=float('nan')), dict(sent_ticks=3)):
            bad = [rows[0], dict(rows[1], **changes), *rows[2:]]
            with self.assertRaises(ValueError):
                study.summarize(bad)
        for bad in (rows[::-1], rows[:12], rows[4:] + rows[:4]):
            with self.assertRaises(ValueError):
                study.summarize(bad)

    def test_packets_and_cadence_match_without_gaining_an_input_path(self):
        for pattern in ('once', 'equal', 'edge'):
            outputs = [study.run(self.peer, self.native, mode, (1180, 820), pattern, 'office', 24)
                       for mode in ('rc30', 'c', 'rust', 'copy')]
            self.assertEqual(len({o['packets'] for o in outputs}), 1)
            self.assertEqual(outputs[0]['sent_ticks'], 24 if pattern == 'edge' else 8)
            for row in outputs[1:]:
                self.assertEqual(row['native_calls'], 1 if pattern == 'once' else 24)
                self.assertEqual(row['fallbacks'], 0)
        for row in outputs:
            self.assertGreaterEqual(row['cpu_ms'], 0)
            self.assertGreater(row['elapsed_ms'], 0)


if __name__ == '__main__':
    unittest.main()
