"""Frozen synthetic editor and motion assets. No user files or display capture.

The font, editor, avatar and texture below are from Handy codex/windows 0b9e163,
tests/office_workload_benchmark.py:75-173 (GPLv3). Keep the generator local
and review it on changes. Never execute code fetched from another branch.
"""
import hashlib
import json
import math
import random
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont, ImageOps

SCENES = ('static', 'coding', 'video-window', 'video-full')
SPEC = SimpleNamespace(size=(1920, 1080), window=(640, 360), seed=12)


def _font(size):
    for name in ('msyh.ttc', 'NotoSansCJK-Regular.ttc', 'DejaVuSansMono.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


class Workload:
    """Publish immutable, synthetic RGB captures with separate pointer metadata."""

    def __init__(self, spec, scene, *, font=None):
        if scene not in SCENES:
            raise ValueError('unknown scene')
        self.spec, self.scene = spec, scene
        w, h = spec.size
        self.size = max(10, min(24, h // 58))
        self.font = _font(self.size) if font is None else font
        self.base = Image.new('RGB', spec.size, '#161c26')
        self.top = max(26, h//16)
        self.left = w//6
        self.icon = min(48, self.top - 4)
        self.row = int(self.size * 1.55)
        if scene != 'video-full':
            self._editor()
        if scene.startswith('video-'):
            self._texture(spec.size if scene == 'video-full' else spec.window)

    def _editor(self):
        w, h = self.spec.size
        x, y = self.left, self.top
        draw = ImageDraw.Draw(self.base)
        draw.rectangle((0, 0, w, y), fill='#293346')
        draw.rectangle((0, y, x, h), fill='#202836')
        draw.text((12, y//2), 'Handy     /     viewer.py       •       远程桌面', '#dae6fb',
                  font=self.font, anchor='lm')
        for i, name in enumerate(('src', '  viewer.py', '  labels.py', '  motion.py', 'tests', 'README')):
            draw.text((8, y + (i+1)*self.row), name, '#94a5bc', font=self.font)
        self.pane = Image.new('RGB', (w-x, (h-y)*2), '#161c26')
        pane = ImageDraw.Draw(self.pane)
        lines = (
            ('def render_event(sample, context):', '#9dbafa'),
            ('    # 鼠标、键盘、语音与窗口分别处理', '#6dbb90'),
            ('    if sample.kind == "pointer":', '#eacd91'),
            ('        viewport.move(sample.x, sample.y)', '#c6d9f1'),
            ('    elif context.is_active:', '#c9a9ee'),
            ('        route = context.lookup(sample.name)', '#c6d9f1'),
            ('        return route.forward(sample)  # 发送到当前设备', '#6dbb90'),
            ('    return None', '#c9a9ee'),
        )
        self.typing_row = (h-y)//self.row//2
        for i in range(self.pane.height//self.row + 1):
            pos = i*self.row
            line, ink = lines[i % len(lines)]
            pane.text((8, pos), str(i+1).rjust(3), '#677991', font=self.font)
            if self.scene in ('typing', 'coding') and i == self.typing_row:
                continue
            pane.text((self.size*3, pos), line, ink, font=self.font)
        self.base.paste(self.pane, (x, y))
        self.base.paste(self._avatar(0), (w-self.icon-8, (self.top-self.icon)//2))
        if self.scene in ('typing', 'coding'):
            self.origin = (x+self.size*3, y+self.typing_row*self.row)
            self.line = Image.new('RGB', (w-self.origin[0]-4, self.row), '#161c26')
            text = 'log("正在同步窗口", sample.name, "中文与 English", context.last_update)'
            self.widths = [0] + [round(self.font.getlength(text[:i])) for i in range(1, len(text)+1)]
            self.widths = [v for v in self.widths if v < self.line.width-2]
            ImageDraw.Draw(self.line).text((0, 0), text, '#eed399', font=self.font)

    def _avatar(self, tick):
        # Antialiased motion within a single small avatar, including a status ring.
        icon = Image.new('RGB', (144, 144), '#293346')
        d = ImageDraw.Draw(icon)
        d.ellipse((8, 8, 135, 135), fill='#608cda')
        d.arc((2, 2, 141, 141), tick*19, tick*19+208, fill='#62d8bb', width=6)
        dx = round(9 * math.sin(tick*.45))
        y = 51 + round(6 * math.cos(tick*.34))
        d.ellipse((34+dx, y-29, 110+dx, y+54), '#f7c795')
        d.ellipse((31+dx, y-32, 110+dx, y-4), '#493558')
        for x in (56+dx, 84+dx):
            d.ellipse((x, y+9, x+5, y+17), '#273755')
        d.arc((59+dx, y+10, 86+dx, y+35), 15, 165, '#b25855', width=4)
        return icon.resize((self.icon, self.icon), Image.Resampling.LANCZOS)

    def _texture(self, size):
        # Original multiscale texture, panning background and independent moving objects.
        random_bytes = random.Random(self.spec.seed).randbytes

        def layer(scale):
            shape = tuple(max(2, v//scale) for v in size)
            field = Image.frombytes('L', shape, random_bytes(math.prod(shape)))
            return field.resize(size, Image.Resampling.BILINEAR)

        light = Image.blend(Image.blend(layer(48), layer(11), .35), layer(3), .18)
        self.texture = ImageOps.colorize(light, '#162849', '#fff4b0', mid='#30879a')


def bgra(image):
    return image.tobytes("raw", "BGRX")


def static_digest(image):
    """Same exclusions as RC4 (top 68 rows and the synthetic typing row)."""
    return hashlib.sha256(image.crop((0, 68, 1920, 544)).tobytes() +
                          image.crop((0, 608, 1920, 1080)).tobytes()).hexdigest()


def outside_digest(image):
    """Skip only the 640 x 360 movie at (853, 360); retain every other RGB pixel."""
    assert image.size == (1920, 1080)
    data = image.tobytes()
    key = hashlib.sha256()
    for y in range(1080):
        start = y*1920*3
        if 360 <= y < 720:
            key.update(data[start:start+853*3])
            key.update(data[start+1493*3:start+1920*3])
        else:
            key.update(data[start:start+1920*3])
    return key.hexdigest()


def prepare(folder, seconds=70, video=True, *, font=None):
    """Keep one static bitmap and small dynamic strips, never a movie on disk."""
    code = Workload(SPEC, 'coding', font=font)
    (folder / 'editor').write_bytes(bgra(code.base))
    with (folder / 'icons').open('wb') as f:
        for i in range(30 * seconds):
            f.write(bgra(code._avatar(i)))
    # Match Workload.frame: the caret alternates every half second at 8 glyphs/s.
    # Text and caret repeat independently. At eight glyphs/s an odd
    # number of half-seconds per round trip inverts the next blink.
    maximum = len(code.widths)-1
    text_period = 2*maximum
    row_count = math.lcm(text_period, 8)
    # Leave the solid, unchanged end of this line in the original editor.
    # Retain full width for any font whose neighbouring text overflows.
    x, y = code.origin
    span = min(code.line.width, max(code.widths)+2)
    if span < code.line.width:
        tail = code.base.crop((x+span, y, x+code.line.width, y+code.row))
        if tail.getextrema() != ((22, 22), (28, 28), (38, 38)):
            span = code.line.width
    with (folder / 'rows').open('wb') as f:
        for n in range(row_count):
            row = Image.new('RGB', (span, code.row), '#161c26')
            width = code.widths[maximum-abs(n % text_period-maximum)]
            row.paste(code.line.crop((0, 0, width, code.row)))
            if (n//4) % 2 == 0:
                ImageDraw.Draw(row).line((width, 0, width, code.row-2), '#71d7cf', width=2)
            f.write(bgra(row))
    info = dict(font=getattr(code.font, 'getname', lambda: ("Pillow", "default"))(),
                static=static_digest(code.base), icons=seconds*30, rows=row_count,
                x=code.origin[0], y=code.origin[1], width=span, height=code.row,
                film={})
    if video:
        # Panning offsets, sprite positions and the exact rasterized circles
        # from Workload._clip, computed once to avoid re-rendering in Python.
        for name in ('window', 'full'):
            source = Workload(SPEC, 'video-'+name, font=font)
            if name == 'window':
                (folder / 'still').write_bytes(bgra(source.base))
                info['windowStatic'] = static_digest(source.base)
                info['outside'] = outside_digest(source.base)
            w, h = source.texture.size
            (folder / (name+'-texture')).write_bytes(bgra(source.texture))
            shapes = []
            for i, color in enumerate(('#ee926a', '#f3d69a', '#6e3990', '#7cd9ce')):
                radius = h//(8+i)
                diameter = 2*radius + 1
                sprite = Image.new('RGBA', (diameter, diameter))
                ImageDraw.Draw(sprite).ellipse((0, 0, diameter-1, diameter-1), color,
                                              outline='#fbf2d6', width=max(1, h//150))
                (folder / (name+'-'+str(i))).write_bytes(sprite.tobytes("raw", "BGRA"))
                shapes.append(radius)
            frames = []
            for index in range(30 * 30):
                t = index / 30
                offsets = [round(t*w*.16) % w, round(t*h*.09) % h]
                for i, r in enumerate(shapes):
                    offsets.extend([round(w*(.50+.39*math.sin(1.3*t+i)))-r,
                                    round(h*(.50+.33*math.cos(2.1*t+i*1.3)))-r])
                frames.append(offsets)
            info['film'][name] = dict(w=w, h=h, radii=shapes, frames=frames)
    (folder / 'scene.json').write_text(json.dumps(info))
    return info
