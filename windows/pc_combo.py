"""A small, user-authored action language shared with the phone. No executable code."""
from dataclasses import dataclass
import json
import re
import threading
import uuid

from windows import pc_keymap as km
from windows.office_input import validate_input
from windows.pc_client import Channel, PeerError
from windows.pc_pairing import read_map, write_map

KEYS = {
    **{name:ord(name) for name in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'},
    **{f'F{i}':111+i for i in range(1,13)},
    'SHIFT':16, 'CTRL':17, 'CONTROL':17, 'ALT':18, 'OPTION':18,
    'META':91, 'WIN':91, 'CMD':91, 'COMMAND':91,
    'LEFT':37, 'UP':38, 'RIGHT':39, 'DOWN':40, 'ENTER':13, 'ESC':27,
    'TAB':9, 'SPACE':32, 'BACKSPACE':8, 'DELETE':46, 'HOME':36, 'END':35,
    'PAGEUP':33, 'PAGEDOWN':34, 'INSERT':45,
}
# Existing recipes retain virtual codes. New names use the same physical
# positions as the keyboard editor where the old syntax lacked precision.
KEYS.update({
    'RCTRL': km.RIGHT_CTRL, 'RSHIFT': km.RIGHT_SHIFT, 'RALT': km.RIGHT_ALT,
    'ROPTION': km.RIGHT_ALT, 'RWIN': km.RIGHT_WIN, 'RCMD': km.RIGHT_WIN,
    'GRAVE': 0x129, 'MINUS': 0x10c, 'EQUAL': 0x10d, 'LBRACKET': 0x11a, 'RBRACKET': 0x11b,
    'BACKSLASH': 0x12b, 'SEMICOLON': 0x127, 'QUOTE': 0x128, 'COMMA': 0x133,
    'DOT': 0x134, 'SLASH': 0x135, 'CAPSLOCK': 0x13a, 'MENU': 0x1dd, 'SCROLLLOCK': 0x146,
    'PAUSE': 0x13, 'PRINTSCREEN': 0x2c, 'NUMLOCK': 0x1c5, 'NUMENTER': 0x19c, 'NUMDIV': 0x1b5,
    'NUMMUL': 0x137, 'NUMMINUS': 0x14a, 'NUMPLUS': 0x14e, 'NUMDOT': 0x153,
    **{'NUM'+label[-1]: code for code, label in km.key_names('windows').items()
       if label.startswith('数字键盘 ') and label[-1].isdigit()},
})
# Persist these selections under their Mac names. They share physical
# positions, but a Mac F13 button must not trigger a Windows screenshot.
MAC_ONLY = {'HELP': 0x1d2, 'CLEAR': 0x1c5, 'F13': 44, 'F14': 0x146, 'F15': 19}
_POSITION_NAMES = {km.canonical(code): name for name, code in KEYS.items()}
_POSITION_NAMES.update({km.LEFT_CTRL: 'CONTROL', km.LEFT_ALT: 'ALT', km.RIGHT_ALT: 'RALT',
                        km.LEFT_WIN: 'WIN', km.RIGHT_WIN: 'RWIN'})
_MAC_NAMES = {**_POSITION_NAMES, km.LEFT_CTRL: 'CONTROL', km.LEFT_WIN: 'CMD', km.RIGHT_WIN: 'RCMD',
              km.LEFT_ALT: 'OPTION', km.RIGHT_ALT: 'ROPTION',
              **{code: name for name, code in MAC_ONLY.items()}}


def key_argument(selected, platform):
    """Serialize a visual selection without changing the legacy CTRL preference."""
    if platform not in km.PLATFORMS or not selected or len(selected) > 5:
        raise ValueError('请选择 1 到 5 个按键')
    names = _MAC_NAMES if platform == 'macos' else _POSITION_NAMES
    try:
        value = '+'.join(names[k] for k in selected)
    except (KeyError, TypeError):
        raise ValueError('键盘上没有此键') from None
    chord(value, mac=platform == 'macos')
    return value


def single_key(source):
    """Only a lone key step can be shown as a one-click shortcut."""
    lines = [line for line in source.replace('\r\n', '\n').split('\n') if line.strip()]
    if len(lines) == 1:
        name, _, keys = lines[0].partition(' ')
        if name.lower() in ('key', '按键') and keys.strip():
            return keys.strip()
    return None


def key_positions(value, platform, map_ctrl=True):
    events = chord(value, mac=platform == 'macos', map_ctrl=map_ctrl)
    return tuple(km.canonical(e['code']) for e in events if e['down'])


PRESETS = (
    ('保存','key CTRL+S'),
    ('撤销','key CTRL+Z'),
    ('全选复制','key CTRL+A\nwait 100\nkey CTRL+C'),
    ('查找','key CTRL+F'),
    ('命令面板','key CTRL+SHIFT+P'),
    ('选中当前行','key HOME\nkey SHIFT+END'),
)
_LOCK = threading.RLock()


@dataclass(frozen=True)
class Step:
    delay: int = 0
    events: tuple = ()


class _TargetKeyError(ValueError):
    """A chord can be valid for only one target or Ctrl mapping."""


def chord(value, *, mac=False, map_ctrl=True):
    # CTRL follows the local shortcut preference. CONTROL always means the
    # physical Control key, including on a Mac with automatic mapping enabled.
    names = value.strip().upper().split('+')
    if not mac and not MAC_ONLY.keys().isdisjoint(names):
        raise _TargetKeyError('此键仅适用于 Mac，请在 Windows 键盘中另选按键')
    keys = {**KEYS, **MAC_ONLY, 'CTRL': 91 if map_ctrl else 17} if mac else KEYS
    try:
        codes = [keys[key] for key in names]
    except KeyError:
        raise ValueError('无法识别按键，请使用 CTRL+S 等格式') from None
    positions = [km.canonical(code) for code in codes]
    if len(positions) != len(set(positions)):
        raise _TargetKeyError('映射后的按键不能重复，请检查目标设备的修饰键设置')
    if not 1 <= len(codes) <= 5 or any(code not in km.MODIFIERS for code in positions[:-1]):
        raise ValueError('组合键最多 5 个，修饰键在前，不能重复')
    if mac:
        supported = km.key_names('macos')
        for code in positions:
            if code not in supported:
                name = km.key_names('windows')[code]
                raise ValueError(f'Mac 不支持 {name} 键')
    return tuple(dict(type='key',code=code,down=down) for down in (True,False)
                 for code in (codes if down else reversed(codes)))


def text_event(value):
    """Validate the complete transmitted text message before queueing any input."""
    if not value:
        raise ValueError('请输入要发送的文字')
    event = validate_input(dict(type='text', text=value))
    if any(0x80 <= ord(char) <= 0x9f for char in value):
        raise ValueError('文字含不支持的控制字符')
    try:
        # Raw UTF-8 and the escaped, compact JSON body have independent limits.
        Channel.encode(event)
    except PeerError:
        raise ValueError('文字编码后超过 32 KiB，请分段发送') from None
    return event


def compile_steps(source, *, mac=False, map_ctrl=True):
    if not isinstance(source,str) or len(source) > 65536:
        raise ValueError('组合过长')
    try:
        if len(source.encode('utf-16-le')) > 131072:
            raise ValueError('组合过长')
    except UnicodeError:
        raise ValueError('组合包含无效文字') from None
    steps = []
    wait = total = 0
    for number,line in enumerate(source.replace('\r\n','\n').split('\n'),1):
        if not line.strip():
            continue
        cmd, _, arg = line.partition(' ')
        cmd = {'文字':'text','等待':'wait','按键':'key'}.get(cmd,cmd.lower())
        if not arg or '\r' in arg:
            raise ValueError(f'第 {number} 行缺少有效参数')
        if cmd=='key':
            step = Step(events=chord(arg,mac=mac,map_ctrl=map_ctrl))
        elif cmd=='text':
            event = text_event(arg)
            total += len(arg.encode('utf8'))
            if total > 16384:
                raise ValueError('所有文字合计不可超过 16 KiB')
            step = Step(events=(event,))
        elif cmd=='wait' and re.fullmatch('[0-9]{1,5}',arg):
            wait += int(arg)
            if wait>60000:
                raise ValueError('累计等待不可超过 60 秒')
            step = Step(delay=int(arg))
        else:
            raise ValueError(f'第 {number} 行需使用按键、文字或等待，等待时间以毫秒填写')
        steps.append(step)
        if len(steps)>100:
            raise ValueError('最多 100 步')
    if not steps:
        raise ValueError('请先添加步骤')
    return tuple(steps)


def compile_target(source, receiver, map_ctrl=True):
    steps = compile_steps(source, mac=receiver.platform == 'macos', map_ctrl=map_ctrl)
    if km.legacy_mac(receiver):
        for step in steps:
            for event in step.events:
                if event['type'] == 'key' and km.canonical(event['code']) in km.LEGACY_UNAVAILABLE:
                    name = km.key_names('windows')[km.canonical(event['code'])]
                    raise ValueError(f'当前 Mac 版本不支持 {name}，请更新 Mac 或更换按键')
    return steps


class Entries(dict):
    """A snapshot for one keyboard. Only unnamed shortcuts use an opaque key."""
    def __init__(self, platform, items=(), automatic=()):
        super().__init__(items)
        self.platform = platform
        self.automatic = set(automatic)
        self.saved_key = None

    def copy(self):
        return Entries(self.platform, self, self.automatic)

    def label(self, key):
        return '' if key in self.automatic else key

    def shortcuts(self):
        return [key for key, source in self.items() if single_key(source)]


class Favorites:
    """Only deliberately saved recipes are persisted. Multi-window edits are checked."""
    revision = 0

    def __init__(self, data, platform='windows'):
        if platform not in km.PLATFORMS:
            raise ValueError('不支持的目标平台')
        self.path = data/'handy-actions.json'
        self.platform = platform

    @staticmethod
    def check(label, macro):
        if not isinstance(label,str) or not 1 <= len(label.strip()) <= 40 or any(ord(c)<32 for c in label):
            raise ValueError('请填写不超过 40 个字的名称')
        # Shared recipes and legacy keys must validate as a whole under one
        # mapping. The editor and player still validate the active target.
        try:
            compile_steps(macro)
        except _TargetKeyError:
            compile_steps(macro, mac=True)

    def _read_all(self):
        # No eager migration. A flat, shared book is the starting point for
        # both keyboards until an explicit save commits a single atomic file.
        if not self.path.exists():
            return {p: Entries(p, PRESETS) for p in km.PLATFORMS}
        if self.path.stat().st_size > 4*1024*1024:
            raise ValueError('收藏文件异常')
        data = read_map(self.path)
        if isinstance(data.get('version', ''), str):
            if len(data) > 48:
                raise ValueError('收藏数量异常')
            for key, value in data.items():
                self.check(key, value)
            return {p: Entries(p, data) for p in km.PLATFORMS}

        shared = data.get('shared')
        if (type(data.get('version')) is not int or data['version'] != 2 or
                set(data) != {'version', 'shared', *km.PLATFORMS} or not isinstance(shared, dict)):
            raise ValueError('收藏文件格式异常')
        for key, source in shared.items():
            self.check(key, source)
            if single_key(source):
                raise ValueError('组合记录异常')
        books = {}
        for platform in km.PLATFORMS:
            rows = data[platform]
            if not isinstance(rows, dict) or len(rows) > 48:
                raise ValueError('收藏数量异常')
            entries = books[platform] = Entries(platform)
            if {key for key, value in rows.items() if value is None} != shared.keys():
                raise ValueError('组合记录异常')
            for key, source in rows.items():
                if source is None:
                    entries[key] = shared[key]
                    continue
                if isinstance(source, dict) and set(source) == {'auto'}:
                    entries.automatic.add(key)
                    source = source['auto']
                self.check(key, source)
                if not single_key(source):
                    raise ValueError('快捷键记录异常')
                entries[key] = source
        return books

    def _write_all(self, books):
        # Share multi-step content once, preserving its slots in both lists.
        shared = {}
        data = {'version': 2, 'shared': shared}
        for platform, entries in books.items():
            if len(entries) > 48:
                raise ValueError('最多保存 48 组操作')
            rows = data[platform] = {}
            for key, source in entries.items():
                if not single_key(source):
                    shared[key] = source
                    rows[key] = None
                else:
                    rows[key] = {'auto': source} if key in entries.automatic else source
        # Keep legacy readers working while both books can still be represented
        # by one flat map. Never discard per-platform order or automatic flags.
        left, right = (books[p] for p in km.PLATFORMS)
        if not left.automatic and not right.automatic and list(left.items()) == list(right.items()):
            data = dict(left)
        if len(json.dumps(data, ensure_ascii=False).encode('utf-8')) > 4*1024*1024:
            raise ValueError('收藏文件过大，未更改原有记录')
        write_map(self.path, data)
        Favorites.revision += 1
        return books[self.platform]

    def read(self):
        with _LOCK:
            return self._read_all()[self.platform]

    def reorder(self, previous, order):
        """Move only buttons. Reject stale drafts without undoing unrelated edits."""
        order = list(order)
        with _LOCK:
            books = self._read_all()
            entries = books[self.platform]
            keys = entries.shortcuts()
            if (previous.platform != self.platform or keys != previous.shortcuts()
                    or any(previous[k] != entries[k] for k in keys) or entries.automatic != previous.automatic):
                raise ValueError('另一窗口已更改快捷键，请刷新后重试')
            if len(order) != len(keys) or set(order) != set(keys):
                raise ValueError('快捷键顺序无效')
            if order == keys:
                return entries
            moves = dict(zip(keys, order))
            reordered = (moves.get(k, k) for k in entries)
            books[self.platform] = Entries(self.platform, ((k, entries[k]) for k in reordered), entries.automatic)
            return self._write_all(books)

    def bind_shortcut(self, previous, original, name, argument):
        """Save one button in the existing book. No text, wait or script expansion."""
        if not isinstance(argument, str) or not argument.strip() or '\n' in argument or '\r' in argument:
            raise ValueError('请选择一组按键')
        if original is not None and not single_key(previous.get(original, '')):
            raise ValueError('请从组合操作编辑多步内容')
        name = name.strip()
        automatic = not name
        if automatic:
            name = original if original in getattr(previous, 'automatic', ()) else uuid.uuid4().hex
        if name != original and name in previous:
            raise ValueError('已有同名快捷操作，请更换名称')
        result = self.change(previous, name, '按键 ' + argument.strip(), original=original, automatic=automatic)
        result.saved_key = name
        return result

    def change(self, previous, name, macro, *, original=None, automatic=False):
        name = name.strip()
        with _LOCK:
            books = self._read_all()
            entries = books[self.platform]
            other = books['macos' if self.platform == 'windows' else 'windows']
            if (getattr(previous, 'platform', self.platform) != self.platform or
                    entries.get(name) != previous.get(name) or
                    (original is not None and entries.get(original) != previous.get(original))):
                raise ValueError('另一窗口已更改这个组合，请刷新收藏后重试')
            if macro is not None:
                self.check(name, macro)
            old = original if original is not None else name
            shared = old in entries and not single_key(entries[old])
            if shared and (macro is None or old != name or single_key(macro)):
                other.pop(old, None)
            entries.automatic.discard(old)
            if macro is None:
                entries.pop(name,None)
            else:
                if original is not None and original != name:
                    renamed = ((name if k == original else k, v) for k, v in entries.items())
                    entries = books[self.platform] = Entries(self.platform, renamed, entries.automatic)
                entries[name] = macro
                if not single_key(macro):
                    if name in other and not (shared and name == old):
                        raise ValueError('另一个平台已有同名快捷键，请更换名称')
                    other[name] = macro
                elif automatic:
                    entries.automatic.add(name)
            return self._write_all(books)


class Player:
    """One immutable run, bound to the exact live viewer and focused panel."""
    def __init__(self, schedule, ready, send, inform):
        self.schedule, self.ready, self.send, self.inform = schedule, ready, send, inform
        self.run = None

    def cancel(self):
        if self.run is not None:
            self.run = None
            self.inform('已停止，剩余步骤不会发送')

    def play(self, steps):
        if self.run is not None:
            return
        token = self.run = object()
        def tick(index):
            if self.run is not token:
                return
            if not self.ready():
                self.cancel()
                return
            if index == len(steps):
                self.run = None
                self.inform('操作已发送')
                return
            step = steps[index]
            if step.events and not self.send(step.events):
                self.cancel()
                return
            self.inform(f'执行中    {index+1} / {len(steps)}')
            self.schedule(32 if step.events else max(1,step.delay), lambda:tick(index+1))
        tick(0)
