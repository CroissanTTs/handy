"""Shared appearance tokens and cosmetic state. This module never grants access."""

from functools import lru_cache
import json
from pathlib import Path
import re
import os
import tempfile
import unicodedata

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / 'docs/handy-design'
ASSETS = DESIGN / 'assets'
ART = Path(__file__).resolve().parent / 'art'
PALETTES = json.loads((DESIGN / 'tokens.json').read_text('utf8'))
DB = json.loads((DESIGN / 'devices.json').read_text('utf8'))
MODELS = DB['models']
MODE = 'dark'
IDENTITY = re.compile(r'local|(?:host|pc|mobile):[0-9a-f]{64}')


def set_mode(mode):
    global MODE
    MODE = 'light' if mode == 'light' else 'dark'


class Color:
    """Tk converts option values at draw time. Imported role references stay valid."""

    def __init__(self, role):
        self.role = role

    def __str__(self):
        return PALETTES[MODE][self.role]


(
    BASE,
    RAIL,
    PANEL,
    SOFT,
    LINE,
    THIN,
    CONTROL,
    INK,
    TEXT,
    MUTED,
    ACCENT,
    ON_ACCENT,
    ACCENT_HOVER,
    TINT,
    HOVER,
    ACTIVE,
    GREEN,
    RED,
    BLUE,
    MENU,
) = map(
    Color,
    (
        'base',
        'rail',
        'panel',
        'soft',
        'border',
        'thin',
        'control',
        'ink',
        'second',
        'muted',
        'accent',
        'onAccent',
        'accentHover',
        'tint',
        'hover',
        'active',
        'green',
        'red',
        'blue',
        'menu',
    ),
)


def clean(value, maximum=36):
    if not isinstance(value, str):
        return ''
    return ''.join(c for c in value if unicodedata.category(c)[0] != 'C').strip()[:maximum]


def normalized(kind, finish=''):
    key = kind if isinstance(kind, str) and kind in MODELS else 'unknown'
    choices = MODELS[key]['finishes']
    return key, finish if finish in choices else choices[0]


def model_name(kind):
    return MODELS[normalized(kind)[0]]['title']


@lru_cache(maxsize=40)
def device_image(kind, finish='', small=False):
    key, paint = normalized(kind, finish)
    stem = key if paint == MODELS[key]['finishes'][0] else key + '--' + paint
    path = ASSETS / 'devices' / ('small' if small else 'png') / (stem + '.png')
    with Image.open(path) as source:
        return source.convert('RGBA')


@lru_cache(maxsize=1)
def masks():
    names = json.loads((ART / 'icons.json').read_text('utf8'))
    with Image.open(ART / 'icons.png') as bitmap:
        return {
            name: bitmap.getchannel('A').crop((i % 8 * 72, i // 8 * 72, i % 8 * 72 + 72, i // 8 * 72 + 72))
            for i, name in enumerate(names)
        }


def symbol(name, color, size):
    if name.startswith('tool-'):
        # Transparent spacing keeps the underlying text intact for native
        # menus, screen readers and keyboard navigation.
        icon = symbol(name[5:], color, size)
        image = Image.new('RGBA', (size + round(size * .37), size))
        image.paste(icon)
        return image
    if name in ('expand', 'shrink'):
        image = Image.new('RGBA', (72, 72))
        pen = ImageDraw.Draw(image)
        corner, side = (26, 10) if name == 'expand' else (10, 26)
        for dx in (-1, 1):
            for dy in (-1, 1):
                x, y = 36 + dx*corner, 36 + dy*corner
                pen.line([(x, 36 + dy*side), (x, y), (36 + dx*side, y)], fill=str(color), width=6)
        return image.resize((size, size), Image.Resampling.LANCZOS)
    if name == 'brand':
        with Image.open(ASSETS / 'brand/windows/Handy.ico') as bitmap:
            return bitmap.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
    icon = {
        'out': 'move-up-right',
        'refresh': 'refresh-cw',
        'shield': 'shield-check',
        'stop': 'square',
        'phone': 'smartphone',
        'log': 'file-text',
        'transfer': 'arrow-right-left',
    }.get(name, name)
    image = Image.new('RGBA', (size, size), str(color))
    image.putalpha(masks()[icon].resize(image.size, Image.Resampling.LANCZOS))
    return image


def wordmark(width):
    variant = 'ivory' if MODE == 'light' else 'graphite'
    with Image.open(ART / f'wordmark-{variant}.png') as bitmap:
        return bitmap.convert('RGBA').resize(
            (width, round(width * bitmap.height / bitmap.width)), Image.Resampling.LANCZOS
        )


class Preferences:
    """A separate local file keyed by peer proof or the local machine. Never by name/IP."""

    def __init__(self, data):
        self.path = Path(data) / 'handy-ui.json'
        self.mode = 'dark'
        self.devices = {}
        try:
            with self.path.open('rb') as f:
                value = json.loads(f.read(512 * 1024 + 1))
        except (OSError, ValueError, RecursionError):
            return
        if not isinstance(value, dict):
            return
        self.mode = 'light' if value.get('mode') == 'light' else 'dark'
        records = value.get('devices')
        if isinstance(records, dict):
            for identity, item in records.items():
                if not IDENTITY.fullmatch(identity) or not isinstance(item, dict):
                    continue
                kind = clean(item.get('kind'))
                self.devices[identity] = dict(
                    label=clean(item.get('label')),
                    kind=kind if kind in MODELS else '',
                    finish=clean(item.get('finish')),
                    seen=clean(item.get('seen'), 16),
                )

    def label(self, key):
        return self.devices.get(key, {}).get('label', '')

    def look(self, key, detected):
        item = self.devices.get(key, {})
        return normalized(item.get('kind') or detected, item.get('finish', ''))

    def update(self, key, **values):
        if not isinstance(key, str) or not IDENTITY.fullmatch(key):
            raise ValueError('配对完成后才能保存设备外观')
        if values.keys() - {'label', 'kind', 'finish', 'seen'}:
            raise ValueError('未知的设备设置')
        if 'kind' in values and (
            not isinstance(values['kind'], str) or values['kind'] != '' and values['kind'] not in MODELS
        ):
            raise ValueError('未知的设备类型')
        devices = self.devices.copy()
        record = dict(devices.pop(key, {}))
        record.update({name: clean(text) for name, text in values.items()})
        devices[key] = record
        if len(devices) > 1024:
            devices.pop(next(k for k in devices if k != 'local'))
        self._save(self.mode, devices)

    def set_mode(self, mode):
        if mode not in ('dark', 'light'):
            raise ValueError('未知的外观主题')
        self._save(mode, self.devices)

    def _save(self, mode, devices):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = tempfile.NamedTemporaryFile(
            'w', encoding='utf8', dir=self.path.parent, prefix='handy-ui-', suffix='.tmp', delete=False
        )
        try:
            with f:
                json.dump(dict(mode=mode, devices=devices), f, ensure_ascii=False)
            os.replace(f.name, self.path)
        finally:
            Path(f.name).unlink(missing_ok=True)
        self.mode, self.devices = mode, devices
