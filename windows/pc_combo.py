"""A small, user-authored action language shared with the phone. No executable code."""
from dataclasses import dataclass
import re
import threading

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


class Favorites:
    """Only deliberately saved recipes are persisted. Multi-window edits are checked."""
    def __init__(self, data):
        self.path = data/'handy-actions.json'

    @staticmethod
    def check(label, macro):
        if not isinstance(label,str) or not 1 <= len(label.strip()) <= 40 or any(ord(c)<32 for c in label):
            raise ValueError('请填写不超过 40 个字的名称')
        # Favorites are shared across targets. One mapping must validate the
        # entire recipe. The editor and player still validate the active target.
        try:
            compile_steps(macro)
        except _TargetKeyError:
            compile_steps(macro, mac=True)

    def read(self):
        with _LOCK:
            if not self.path.exists():
                return dict(PRESETS)
            if self.path.stat().st_size > 4*1024*1024:
                raise ValueError('收藏文件异常')
            entries = read_map(self.path)
            if len(entries)>48:
                raise ValueError('收藏数量异常')
            for key, value in entries.items():
                self.check(key,value)
            return entries

    def bind_shortcut(self, previous, original, name, argument):
        """Save one button in the existing book. No text, wait or script expansion."""
        if not isinstance(argument, str) or not argument.strip() or '\n' in argument or '\r' in argument:
            raise ValueError('请选择一组按键')
        if original is not None and not single_key(previous.get(original, '')):
            raise ValueError('请从组合操作编辑多步内容')
        name = name.strip()
        if name != original and name in previous:
            raise ValueError('已有同名快捷操作，请更换名称')
        return self.change(previous, name, '按键 ' + argument.strip(), original=original)

    def change(self, previous, name, macro, *, original=None):
        name = name.strip()
        with _LOCK:
            entries = self.read()
            if (entries.get(name) != previous.get(name) or
                    (original is not None and entries.get(original) != previous.get(original))):
                raise ValueError('另一窗口已更改这个组合，请刷新收藏后重试')
            if macro is None:
                entries.pop(name,None)
            else:
                self.check(name,macro)
                if original is not None and original != name:
                    entries = {name if k == original else k: v for k, v in entries.items()}
                entries[name] = macro
                if len(entries)>48:
                    raise ValueError('最多保存 48 组操作')
            write_map(self.path,entries)
            return entries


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
