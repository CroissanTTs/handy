"""Validated session-owned input; tests inject a sink and never send OS input."""

import ctypes
from contextlib import contextmanager
import os
import threading
from ctypes.wintypes import POINT


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', ctypes.c_int32), ('dy', ctypes.c_int32), ('mouseData', ctypes.c_uint32),
                ('dwFlags', ctypes.c_uint32), ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', ctypes.c_uint16), ('wScan', ctypes.c_uint16), ('dwFlags', ctypes.c_uint32),
                ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]


class INPUTUNION(ctypes.Union):
    _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ('value',)
    _fields_ = [('type', ctypes.c_uint32), ('value', INPUTUNION)]


def key_identity(code):
    # 01xx carries the PC Set 1 make code with E0 in bit 7. Android sends 80xx VKs.
    return code if 0x100 < code < 0x1ff else code & 255


class NativeInput:
    def __init__(self, send_input=None, cancelled=lambda: False, absolute_move=None, screen_size=None):
        self._user32 = None
        if send_input is None:
            if os.name != 'nt':
                raise OSError('办公输入需要 Windows')
            self._user32 = ctypes.WinDLL('user32', use_last_error=True)
            send_input = self._user32.SendInput
            send_input.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
            send_input.restype = ctypes.c_uint
        self._send = send_input
        self._cancelled = cancelled
        self._absolute_move, self._screen_size = absolute_move, screen_size

    @contextmanager
    def _physical_pixels(self):
        set_dpi = getattr(self._user32, 'SetThreadDpiAwarenessContext', None)
        previous = None
        if set_dpi is not None:
            set_dpi.argtypes = [ctypes.c_void_p]
            set_dpi.restype = ctypes.c_void_p
            previous = set_dpi(ctypes.c_void_p(-4))
        try:
            yield
        finally:
            if previous is not None and set_dpi is not None:
                set_dpi(ctypes.c_void_p(previous))

    def cursor_position(self):
        if self._user32 is None:
            return None
        get_cursor = self._user32.GetCursorPos
        get_cursor.argtypes = [ctypes.POINTER(POINT)]
        get_cursor.restype = ctypes.c_int
        with self._physical_pixels():
            point = POINT()
            if get_cursor(ctypes.byref(point)):
                return point.x, point.y
            return None

    def _primary_size(self):
        if self._screen_size is not None:
            return self._screen_size()
        if self._user32 is None:
            raise OSError('Missing primary screen size')
        metrics = self._user32.GetSystemMetrics
        metrics.argtypes = [ctypes.c_int]
        metrics.restype = ctypes.c_int
        return metrics(0), metrics(1)

    def move_abs(self, x, y):
        x, y = _integer(x, 0, 4095), _integer(y, 0, 4095)
        if self._absolute_move is not None and self._screen_size is not None:
            width, height = self._screen_size()
            if width < 1 or height < 1 or not self._absolute_move(min(x, width-1), min(y, height-1)):
                raise OSError('Absolute pointer unavailable')
            return
        if self._user32 is None:
            raise OSError('Injected bridge requires an injected absolute pointer')
        user32 = self._user32
        with self._physical_pixels():
            user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
            user32.SetCursorPos.restype = ctypes.c_int
            width, height = self._primary_size()
            if width < 1 or height < 1 or not user32.SetCursorPos(min(x,width-1), min(y,height-1)):
                raise OSError('Absolute pointer unavailable')

    def _emit(self, values):
        if not values:
            return
        packets = (INPUT * len(values))(*values)
        if self._send(len(values), packets, ctypes.sizeof(INPUT)) != len(values):
            raise OSError('Windows 输入被拒绝，或当前桌面不可操作')

    @staticmethod
    def _mouse(dx=0, dy=0, data=0, flags=0):
        value = INPUT(); value.type = 0
        value.mi = MOUSEINPUT(dx, dy, data & 0xffffffff, flags, 0, 0)
        return value

    @staticmethod
    def _key(code, scan=0, flags=0):
        value = INPUT(); value.type = 1
        value.ki = KEYBDINPUT(code, scan, flags, 0, 0)
        return value

    def move(self, dx, dy):
        self._emit([self._mouse(dx, dy, flags=0x0001)])

    @staticmethod
    def _button_flag(button, down):
        flags = {1:(0x0002,0x0004), 2:(0x0020,0x0040), 3:(0x0008,0x0010)}[button]
        return flags[0 if down else 1]

    def button(self, button, down):
        self._emit([self._mouse(flags=self._button_flag(button, down))])

    def button_at(self, x, y, button, down, cancelled):
        """Use one native mouse record for a PC pixel and its button transition."""
        x, y = _integer(x, 0, 4095), _integer(y, 0, 4095)
        with self._physical_pixels():
            width, height = self._primary_size()
            if not (0 <= x < width and 0 <= y < height):
                # A stale down must never be clamped onto an unrelated edge control.
                raise OSError('The captured desktop no longer matches the click')
            # The capture is primary-only. Aim at the centre of the destination pixel.
            nx, ny = ((2*x+1)*32768//width, (2*y+1)*32768//height)
            flags = 0x8000 | 0x0001 | self._button_flag(button, down)
            if self._cancelled() or cancelled():
                return False
            self._emit([self._mouse(nx, ny, flags=flags)])
            return True

    def key(self, code, down):
        if 0x100 < code < 0x1ff:
            flags = 8 | (1 if code & 0x80 else 0) | (0 if down else 2)
            self._emit([self._key(0, code & 0x7f, flags)])
            return
        extended = code in (*range(0x21,0x29),0x2c,0x2d,0x2e,0x5b,0x5c,0x5d,0x6f,0x90,0xa3,0xa5)
        self._emit([self._key(code, flags=(0 if down else 0x0002) | (1 if extended else 0))])

    def paste_shortcut(self):
        # A single SendInput call keeps the chord together. Release any keys
        # accepted by Windows if a partial injection occurs.
        keys = (0x11, 0x56)
        values = [self._key(k) for k in keys] + [self._key(k, flags=2) for k in reversed(keys)]
        count = self._send(4, (INPUT * 4)(*values), ctypes.sizeof(INPUT))
        if count != 4:
            if count:
                self._emit([self._key(k, flags=2) for k in reversed(keys[:min(count, 4-count)])])
            raise OSError('无法发送粘贴快捷键')

    def paste(self, value, cancelled):
        from windows.pc_clipboard import clipboard, sequence
        user = self._user32
        user.GetForegroundWindow.restype = ctypes.c_void_p
        window = user.GetForegroundWindow()
        def available():
            return (window and not cancelled() and window == user.GetForegroundWindow()
                    and not any(user.GetAsyncKeyState(k) & 0x8000
                                for k in (0x10, 0x11, 0x12, 0x5b, 0x5c, 0x56)))
        if not available():
            return 'busy'
        rich, written = clipboard(value)
        if not available() or sequence() != written:
            return 'changed'
        try:
            self.paste_shortcut()
        except OSError:
            return 'shortcut'
        return 'rich' if rich else 'plain'

    def wheel(self, vertical, horizontal):
        if vertical:
            self._emit([self._mouse(data=vertical, flags=0x0800)])
        if horizontal:
            self._emit([self._mouse(data=horizontal, flags=0x1000)])

    def text(self, text):
        encoded = text.encode('utf-16-le')
        start = 0
        while start < len(encoded):
            if self._cancelled():
                return
            end = min(start + 128, len(encoded))
            # Never split a surrogate pair across two cancellable SendInput calls.
            if end < len(encoded) and 0xD8 <= encoded[end-1] <= 0xDB:
                end -= 2
            values = []
            for position in range(start, end, 2):
                unit = int.from_bytes(encoded[position:position+2], 'little')
                values.extend((self._key(0,unit,0x0004),self._key(0,unit,0x0006)))
            self._emit(values)
            start = end


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('办公输入数值无效')
    return value


def validate_input(command):
    shapes = {'move':{'type','dx','dy'}, 'button':{'type','button','down'},
              'key':{'type','code','down'}, 'wheel':{'type','vertical','horizontal'},
              'text':{'type','text'}, 'stop':{'type'}, 'move_abs':{'type','x','y'}}
    if type(command) is not dict or not isinstance(command.get('type'),str):
        raise ValueError('办公输入结构无效')
    kind = command['type']
    if kind not in shapes or set(command) != shapes[kind]:
        raise ValueError('不支持的办公输入')
    if kind == 'move_abs':
        _integer(command['x'],0,4095); _integer(command['y'],0,4095)
    elif kind in ('move','wheel'):
        for name in (('dx','dy') if kind=='move' else ('vertical','horizontal')):
            _integer(command[name],-32768,32767)
    elif kind in ('key','button'):
        if type(command['down']) is not bool:
            raise ValueError('按键状态无效')
        if kind=='key':
            _integer(_integer(command['code'],0,65535)&255,1,254)
        else:
            _integer(command['button'],1,3)
    elif kind=='text':
        value = command['text']
        if not isinstance(value,str):
            raise ValueError('文字无效')
        if any((ord(character)<32 and character not in '\t\n\r') or ord(character)==127 for character in value):
            raise ValueError('文字含不支持的控制字符')
        try:
            if len(value.encode('utf-8'))>16384:
                raise ValueError('文字超过 16 KiB')
        except UnicodeError:
            raise ValueError('文字不是有效 UTF-8') from None
    return dict(command)


class OfficeInput:
    def __init__(self, native=None):
        self._stop = threading.Event()
        self.native = NativeInput(cancelled=self._stop.is_set) if native is None else native
        self.keys = set()
        self.buttons = set()

    def cursor_position(self):
        read = getattr(self.native, 'cursor_position', None)
        return read() if read is not None else None

    def paste(self, value, cancelled):
        return self.native.paste(value, lambda: self._stop.is_set() or cancelled())

    def output(self, value, authorize, cancelled):
        from windows import mobile_clipboard
        if self.keys or self.buttons or self._stop.is_set() or cancelled():
            return 'busy'
        return mobile_clipboard.output(value, authorize=authorize, native=self.native,
                                       cancelled=lambda: self._stop.is_set() or cancelled())

    def button_at(self, x, y, button, down, cancelled):
        button = _integer(button, 1, 3)
        if type(down) is not bool:
            raise ValueError('按键状态无效')
        if self._stop.is_set() or cancelled() or down == (button in self.buttons):
            return False
        if not self.native.button_at(x, y, button, down, cancelled):
            return False
        if down:
            self.buttons.add(button)
        else:
            self.buttons.remove(button)
        return True

    def apply(self, command):
        command = validate_input(command)
        kind = command['type']
        if self._stop.is_set() and kind != 'stop':
            return False
        if kind == 'move_abs':
            self.native.move_abs(command['x'],command['y'])
        elif kind == 'move':
            dx,dy = (_integer(command[name],-32768,32767) for name in ('dx','dy'))
            if dx or dy: self.native.move(dx,dy)
        elif kind in ('button','key'):
            down = command['down']
            if type(down) is not bool:
                raise ValueError('按键状态无效')
            if kind == 'key':
                raw = _integer(command['code'],0,65535)
                code = key_identity(raw)
                owned,send = self.keys,self.native.key
            else:
                code = _integer(command['button'],1,3)
                owned,send = self.buttons,self.native.button
            if down and code not in owned:
                send(code,True); owned.add(code)
            elif not down and code in owned:
                send(code,False); owned.remove(code)
            else:
                return False
        elif kind == 'wheel':
            vertical,horizontal = (_integer(command[name],-32768,32767) for name in ('vertical','horizontal'))
            if vertical or horizontal: self.native.wheel(vertical,horizontal)
        elif kind == 'text':
            value = command['text']
            if not isinstance(value,str):
                raise ValueError('文字无效')
            try:
                encoded = value.encode('utf-8')
            except UnicodeError:
                raise ValueError('文字不是有效 UTF-8') from None
            if len(encoded) > 16384:
                raise ValueError('文字超过 16 KiB')
            if value: self.native.text(value)
        elif kind == 'stop':
            self.release_all()

    def request_stop(self):
        self._stop.set()

    def release_all(self):
        for owned,send in ((self.keys,self.native.key),(self.buttons,self.native.button)):
            for code in sorted(owned):
                try:
                    send(code,False)
                except Exception:
                    continue
                owned.remove(code)
        return not self.keys and not self.buttons
