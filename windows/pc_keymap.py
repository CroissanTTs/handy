"""Physical key positions and per-target preferences on the Windows controller.

Wire codes are virtual Windows keys for Win and Set 1 scans for physical keys.
Only a local user can edit this file. It is never part of device discovery.
"""
import json
from pathlib import Path
import threading

from windows.pc_pairing import write_map


LEFT_CTRL, RIGHT_CTRL = 0x11d, 0x19d
LEFT_ALT, RIGHT_ALT = 0x138, 0x1b8
LEFT_SHIFT, RIGHT_SHIFT = 0x12a, 0x136
LEFT_WIN, RIGHT_WIN = 91, 92
MODIFIERS = (LEFT_CTRL, RIGHT_CTRL, LEFT_SHIFT, RIGHT_SHIFT,
             LEFT_ALT, RIGHT_ALT, LEFT_WIN, RIGHT_WIN)
SYSTEM = (LEFT_WIN, RIGHT_WIN)
CONTROL = (LEFT_CTRL, RIGHT_CTRL)
PLATFORMS = ('windows', 'macos')

# The same positions as PCKeys.swift, including the two different Return keys.
_LETTER_SCANS = (0x1e, 0x30, 0x2e, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32,
                 0x31, 0x18, 0x19, 0x10, 0x13, 0x1f, 0x14, 0x16, 0x2f, 0x11, 0x2d, 0x15, 0x2c)
_LETTERS = {0x100 | scan: chr(65+i) for i, scan in enumerate(_LETTER_SCANS)}
_DIGITS = {0x10b if i == 0 else 0x101+i: str(i) for i in range(10)}
_FUNCTIONS = {code: 'F' + str(i+1) for i, code in enumerate((*range(0x13b, 0x145), 0x157, 0x158))}
_NORMAL = {
    **_LETTERS, **_DIGITS, **_FUNCTIONS,
    0x101: 'Esc', 0x10f: 'Tab', 0x139: '空格', 0x11c: 'Enter', 0x19c: '数字键盘 Enter',
    0x10e: 'Backspace', 0x1d3: 'Delete', 0x1c7: 'Home', 0x1cf: 'End',
    0x1c9: 'Page Up', 0x1d1: 'Page Down', 0x1cb: '←', 0x1c8: '↑', 0x1cd: '→', 0x1d0: '↓',
    0x129: '`', 0x10c: '-', 0x10d: '=', 0x11a: '[', 0x11b: ']', 0x12b: '\\',
    0x127: ';', 0x128: "'", 0x133: ',', 0x134: '.', 0x135: '/',
}
# Extended positions on a standard 104-key PC keyboard.
_WINDOWS = {0x1d2: 'Insert', 0x13a: 'Caps Lock', 0x146: 'Scroll Lock', 0x1c5: 'Num Lock',
            0x1dd: '菜单键', 0x2c: 'Print Screen', 0x13: 'Pause',
            0x147: '数字键盘 7', 0x148: '数字键盘 8', 0x149: '数字键盘 9',
            0x14b: '数字键盘 4', 0x14c: '数字键盘 5', 0x14d: '数字键盘 6',
            0x14f: '数字键盘 1', 0x150: '数字键盘 2', 0x151: '数字键盘 3',
            0x152: '数字键盘 0', 0x153: '数字键盘 .', 0x1b5: '数字键盘 /',
            0x137: '数字键盘 *', 0x14a: '数字键盘 -', 0x14e: '数字键盘 +'}

# New Mac receivers advertise these physical positions in addition to the
# original 82. Ordering on the wire is still ordinary Set 1 and virtual keys.
EXTENDED_MAC = 'keyboard-104-v1'
REGIONAL_MAC = 'mac-regional-keys-v1'
# ISO, JIS yen, ro, Eisu and Kana travel as physical Set 1 positions.
# Keep this optional group separate from the common 104-key layout.
REGIONAL_POSITIONS = frozenset((0x156, 0x17d, 0x173, 0x17b, 0x179))
_MAC_EXTRA = {**_WINDOWS, 0x1d2: 'Help', 0x2c: 'F13', 0x146: 'F14',
              0x13: 'F15', 0x1c5: '数字键盘 Clear'}
PAD_TEXT = {code: label[-1] for code, label in _WINDOWS.items() if label.startswith('数字键盘 ')}
LEGACY_UNAVAILABLE = frozenset(_WINDOWS).difference(PAD_TEXT)
PAD_VIRTUAL = {
    **{96 + int(label): code for code, label in PAD_TEXT.items() if label.isdigit()},
    106: 0x137, 107: 0x14e, 109: 0x14a, 110: 0x153, 111: 0x1b5,
}
NAVIGATION = frozenset((*range(33, 41), 45, 46))
# With no scan in a Windows message, use the familiar ANSI positions.
OEM_VIRTUAL = {
    186: 0x127, 187: 0x10d, 188: 0x133, 189: 0x10c, 190: 0x134,
    191: 0x135, 192: 0x129, 219: 0x11a, 220: 0x12b, 221: 0x11b, 222: 0x128,
}
_VIRTUAL = {
    **PAD_VIRTUAL, **OEM_VIRTUAL, 12: 0x1c5, 20: 0x13a, 93: 0x1dd, 145: 0x146,
    **{ord(name): code for code, name in {**_LETTERS, **_DIGITS}.items()},
    **{112+i: code for i, code in enumerate(_FUNCTIONS)},
    16: LEFT_SHIFT, 17: LEFT_CTRL, 18: LEFT_ALT, 160: LEFT_SHIFT, 161: RIGHT_SHIFT,
    162: LEFT_CTRL, 163: RIGHT_CTRL, 164: LEFT_ALT, 165: RIGHT_ALT,
    8: 0x10e, 9: 0x10f, 13: 0x11c, 27: 0x101, 32: 0x139, 33: 0x1c9, 34: 0x1d1,
    35: 0x1cf, 36: 0x1c7, 37: 0x1cb, 38: 0x1c8, 39: 0x1cd, 40: 0x1d0,
    45: 0x1d2, 46: 0x1d3, 144: 0x1c5,
}
_LOCK = threading.RLock()


def canonical(code):
    """Keep virtual-only fallbacks compatible with a physical assignment."""
    return _VIRTUAL.get(code, code)


def legacy_mac(receiver):
    return (receiver.platform == 'macos' and
            not (hasattr(receiver, 'supports') and receiver.supports(EXTENDED_MAC)))


def legacy_pad_tap(code, held):
    """Old Macs cannot distinguish keypad positions. Keep a shortcut a chord.

    A tap is complete in this batch. Never release a physically held key, send a
    literal with a modifier down or use the clipboard for a keypad digit.
    """
    char = PAD_TEXT[code]
    active = {canonical(number) for kind, number in held if kind == 'code'}
    if active.isdisjoint(MODIFIERS):
        return (dict(type='text', text=char),)
    main = {'/': 0x135, '*': 0x109, '-': 0x10c, '+': 0x10d, '.': 0x134}.get(char, canonical(ord(char)))
    if main in active:
        return ()
    shift = char in ('*', '+') and active.isdisjoint((LEFT_SHIFT, RIGHT_SHIFT))
    keys = (LEFT_SHIFT, main) if shift else (main,)
    return tuple(dict(type='key', code=key, down=down) for down in (True, False)
                 for key in (keys if down else reversed(keys)))


def key_names(platform):
    mac = platform == 'macos'
    pairs = ('Control' if mac else 'Ctrl', 'Shift', '⌥ Option' if mac else 'Alt', '⌘ Command' if mac else 'Win')
    result = {code: ('右 ' if i % 2 else '左 ') + pairs[i//2] for i, code in enumerate(MODIFIERS)}
    result.update(_NORMAL)
    result.update(_MAC_EXTRA if mac else _WINDOWS)
    return result


def validate(platform, mapping):
    if platform not in PLATFORMS or not isinstance(mapping, dict):
        raise ValueError('不支持的目标平台或键位设置')
    sources, targets = key_names('windows'), key_names(platform)
    for source, target in mapping.items():
        if (type(source) is not int or type(target) is not int or source not in sources
                or (target not in targets and target != source)):
            raise ValueError('键位设置含有不支持的按键')
    return {src: dst for src, dst in mapping.items() if src != dst}


class Layouts:
    """Small override lists, isolated by receiver platform. No input history."""
    def __init__(self, directory):
        self.path = Path(directory) / 'handy-keymap.json'

    def _read(self):
        try:
            with self.path.open('rb') as stream:
                data = stream.read(16385)
            if len(data) > 16384:
                return {}
            records = json.loads(data)
            if (not isinstance(records, dict) or type(records.get('version')) is not int
                    or records['version'] != 1):
                return {}
            result = {}
            for platform in PLATFORMS:
                rows = records.get(platform, [])
                if not isinstance(rows, list) or not all(isinstance(row, list) and len(row) == 2 for row in rows):
                    continue
                try:
                    table = dict(rows)
                    if len(table) == len(rows):
                        result[platform] = validate(platform, table)
                except (TypeError, ValueError):
                    continue
            return result
        except (TypeError, ValueError, OSError, RecursionError):
            return {}

    def read(self, platform):
        with _LOCK:
            return self._read().get(platform, {})

    def save(self, platform, mapping):
        values = validate(platform, mapping)
        with _LOCK:
            current = self._read()
            current[platform] = values
            write_map(self.path, {'version': 1, **{key: sorted(table.items()) for key, table in current.items()}})
        return values
