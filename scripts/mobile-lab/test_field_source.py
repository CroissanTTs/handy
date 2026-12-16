"""Independent checks for the optional offline source. No device, display or network."""
import filecmp
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw, ImageFont

import field_source
import scenes


REFERENCE = field_source.ROOT/'docs/benchmarks/handy-field-source-v1.json'


def full_image(scene, tick, hz):
    """Follow the fixed-pointer reference in tests/office_workload_benchmark.py.

    The Windows reference is at 04aa46c. Only the font is fixed here. This
    path never reads serialized frame strips, panning offsets or PNG assets.
    """
    def source(name):
        return scenes.Workload(scenes.SPEC, name, font=ImageFont.load_default())

    if scene in ('coding', 'source60'):
        code = source('coding')
        image = code.base.copy()
        image.paste(code._avatar(tick), (1864, 9))
        length = len(code.widths)-1
        index = tick*8//hz
        count = length - abs(index % (2*length) - length)
        width = code.widths[count]
        image.paste(code.line.crop((0, 0, width, code.row)), code.origin)
        if int(tick/hz*2) % 2 == 0:
            x, y = code.origin
            ImageDraw.Draw(image).line((x+width, y, x+width, y+code.row-2), '#71d7cf', width=2)
        return image

    if scene not in ('window', 'full'):
        raise ValueError('unexpected reference scene')
    if scene == 'window':
        if not 8*hz <= tick < 15*hz:
            return source('static').base
        tick -= 8*hz
    t = tick/hz
    texture = source('video-'+scene).texture
    w, h = texture.size
    clip = ImageChops.offset(texture, round(t*w*.16), round(t*h*.09))
    draw = ImageDraw.Draw(clip)
    for i, color in enumerate(('#ee926a', '#f3d69a', '#6e3990', '#7cd9ce')):
        x = round(w*(.50+.39*math.sin(1.3*t+i)))
        y = round(h*(.50+.33*math.cos(2.1*t+i*1.3)))
        r = max(2, h//(8+i))
        draw.ellipse((x-r, y-r, x+r, y+r), color, outline='#fbf2d6', width=max(1, h//150))
    if scene == 'full':
        return clip
    image = source('static').base
    image.paste(clip, ((1920-w)*2//3, (1080-h)//2))
    return image


class FieldSource(unittest.TestCase):
    def test_standalone_rgb_without_browser_swift_or_system_fonts(self):
        # Independently draw each whole frame. The web and Swift paths instead
        # assemble prepared strips and transparent sprites.
        frames = json.loads(REFERENCE.read_text(encoding='utf-8'))['frames']
        self.assertEqual(len(frames), 11)
        for frame in frames:
            with self.subTest(name=frame['name']):
                image = full_image(frame['scene'], frame['tick'], frame['hz'])
                self.assertEqual(image.size, (1920, 1080))
                self.assertEqual(image.mode, 'RGB')
                self.assertEqual(hashlib.sha256(image.tobytes()).hexdigest(), frame['sha256'])

    @unittest.skipUnless(sys.platform == 'darwin', 'requires the macOS SDK')
    def test_pc_fixture_loads_only_the_matching_synthetic_code(self):
        from windows_clock import Source
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scenes.prepare(root, seconds=70, video=False, font=ImageFont.load_default())
            source = Source(root, 60)
            self.assertEqual(source.source, json.loads(REFERENCE.read_text())['id'])
            self.assertEqual(source.picture(151, 60).tobytes(), full_image('source60', 151, 60).tobytes())
            with (root/'editor').open('r+b') as stream:
                changed = stream.read(1)[0] ^ 1
                stream.seek(0)
                stream.write(bytes([changed]))
            with self.assertRaises(ValueError):
                Source(root, 30)
            (root/'icons').write_bytes(b'')
            with self.assertRaises(ValueError):
                Source(root, 60)

    def test_native_rgb_matches_reference_at_each_selected_tick(self):
        from build import LAB, compiler
        frames = json.loads(REFERENCE.read_text(encoding='utf-8'))['frames']
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            info = field_source.assets(folder)
            self.assertEqual(info['static'], scenes.static_digest(scenes.Workload(
                scenes.SPEC, 'coding', font=ImageFont.load_default()).base))
            command = [*compiler('macosx', 'macos14.0'), LAB/'Pictures.swift', LAB/'PictureCheck.swift',
                       '-o', folder/'frame-check']
            subprocess.run(command, check=True, timeout=90)
            output = subprocess.check_output([folder/'frame-check', folder, REFERENCE], text=True, timeout=30)
            self.assertEqual(len(frames), 11)
            self.assertEqual(json.loads(output), {f['name']: f['sha256'] for f in frames})

    def test_recording_intervals_follow_the_published_windows(self):
        cases = field_source.CASES
        self.assertEqual(list(cases), ['code30', 'code60', 'window', 'weak', 'full', 'echo'])
        self.assertEqual(cases['code30'], [30, 18.5, 2, 18])
        self.assertEqual(cases['code60'], [60, 18.5, 2, 18])
        self.assertEqual(cases['window'], [30, 23.7, 9, 15])
        self.assertEqual(cases['weak'], [30, 29.5, 9, 15])
        self.assertEqual(cases['full'], [30, 26, 2, 10])
        self.assertEqual(cases['echo'], [30, 40, 2, 40])

    def test_caret_clock_is_independent_of_the_text_cycle(self):
        # One text cycle takes 15.5 seconds here. The Windows source hides
        # the caret at the turn and shows it again half a second later.
        font = ImageFont.load_default()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = scenes.prepare(root, seconds=1, video=False, font=font)
            code = scenes.Workload(scenes.SPEC, 'coding', font=font)
            text = 2*(len(code.widths)-1)
            stripe = info['width']*info['height']*4
            raw = (root/'rows').read_bytes()
            for n in (0, 1, text-1, text, text+4, 2*text, 2*text+4):
                pos = n % info['rows'] * stripe
                row = Image.frombytes('RGB', (info['width'], code.row), raw[pos:pos+stripe], 'raw', 'BGRX')
                x = code.widths[text//2 - abs(n % text - text//2)]
                with self.subTest(step=n):
                    self.assertEqual(row.getpixel((x, 0)) == (113, 215, 207), n//4 % 2 == 0)
            self.assertLessEqual(info['width'], max(code.widths)+2)
            self.assertEqual(info['rows'] % 8, 0)
            self.assertEqual(info['rows'] % text, 0)

    def test_editor_uses_a_bundled_font_without_system_fallback(self):
        with patch.object(scenes, '_font', side_effect=AssertionError('system-dependent selection')):
            with tempfile.TemporaryDirectory() as tmp:
                info = field_source.assets(Path(tmp))
                self.assertEqual(tuple(info['font']), ImageFont.load_default().getname())
                self.assertEqual(info['icons'], 1200)
                self.assertEqual(len(info['film']['window']['frames']), 900)
                self.assertEqual(info['film']['window']['w'], 640)
                self.assertEqual(info['film']['window']['h'], 360)
                images, digest = field_source.pack(Path(tmp), info)
                self.assertEqual(set(images), {'editor', 'still', 'icons', 'rows',
                    'window-texture', 'full-texture', *(f'{name}-{i}' for name in ('window','full') for i in range(4))})
                self.assertEqual(len(bytes.fromhex(digest)), 32)
                self.assertEqual(scenes.static_digest(Image.open(BytesIO(images['editor']))), info['static'])
                self.assertEqual(scenes.outside_digest(Image.open(BytesIO(images['still']))), info['outside'])
                icons = Image.open(BytesIO(images['icons']))
                self.assertEqual(icons.size, (40*48, 30*48))
                rows = Image.open(BytesIO(images['rows']))
                self.assertTrue(all(n <= 4096 for n in rows.size))
                self.assertGreaterEqual(rows.width*rows.height, info['width']*info['height']*info['rows'])
                # Compare the last frame to a separately generated icon. Numeric
                # channel order and alpha must survive the BGR-to-PNG conversion.
                code = scenes.Workload(scenes.SPEC, 'coding', font=ImageFont.load_default())
                self.assertIsNone(ImageChops.difference(
                    icons.crop((39*48, 29*48, 40*48, 30*48)), code._avatar(1199)).getbbox())
                sprite = Image.open(BytesIO(images['window-0']))
                self.assertEqual(sprite.getpixel((0, 0))[3], 0)
                self.assertEqual(sprite.getpixel((45, 45)), (238, 146, 106, 255))
                page = field_source.render(info, images, digest)
                self.assertNotIn('__PAYLOAD__', page)
                self.assertNotIn(tmp, page)
                self.assertIn(digest, page)
                self.assertNotIn('https://', page)
                self.assertIn("connect-src 'none'", page)
                self.assertEqual(page.count('data:image/png;base64,'), len(images))

    def test_longer_native_runs_reuse_the_portable_assets_without_looping_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            short, long = root/'browser', root/'native'
            short.mkdir()
            long.mkdir()
            a = field_source.assets(short)
            b = field_source.native_assets(long)
            self.assertEqual(b['icons'], 2100)
            self.assertNotIn('atlasRows', b)
            self.assertEqual({k: v for k, v in a.items() if k not in ('atlasRows', 'icons')},
                             {k: v for k, v in b.items() if k != 'icons'})
            for name in ('rows', 'editor', 'still', 'window-texture', 'full-texture'):
                self.assertTrue(filecmp.cmp(short/name, long/name, shallow=False))
            with (short/'icons').open('rb') as src, (long/'icons').open('rb') as dst:
                while chunk := src.read(131072):
                    self.assertTrue(chunk == dst.read(len(chunk)))
                self.assertTrue(dst.read(1))

    def test_only_identical_exports_are_reused_and_links_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root/'test.html'
            field_source.write_once(out, 'first')
            field_source.write_once(out, 'first')
            with self.assertRaises(FileExistsError):
                field_source.write_once(out, 'second')
            self.assertEqual(out.read_text(), 'first')
            alias = root/'alias.html'
            try:
                alias.symlink_to(out)
            except OSError:
                return
            with self.assertRaises(FileExistsError):
                field_source.write_once(alias, 'first')


if __name__ == '__main__':
    unittest.main()
