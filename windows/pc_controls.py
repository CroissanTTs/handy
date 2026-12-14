"""Input routing scoped to a focused remote canvas. No system-wide hooks."""
import ctypes as c
import os

from windows.pc_clipboard import paths_from_drop
from windows.pc_ime import (CanvasComposition, CompositionReader, WM_IME_STARTCOMPOSITION,
                            WM_IME_COMPOSITION, WM_IME_ENDCOMPOSITION)


def physical_key(vk, params):
    scan = (params >> 16) & 255
    extended = bool(params & (1 << 24))
    if vk in (0x13, 0x2c) or not 1 <= scan < 127:
        return vk  # Pause, PrintScreen, or a virtual-only key
    return 0x100 | (0x80 if extended else 0) | scan


def fit(size, bounds):
    width, height = size
    scale = min(bounds[0] / width, bounds[1] / height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    return (bounds[0] - w) // 2, (bounds[1] - h) // 2, w, h


def map_point(bounds, size, x, y, clamp=False):
    left, top, width, height = fit(size, bounds)
    x -= left
    y -= top
    if not clamp and not (0 <= x < width and 0 <= y < height):
        return None
    def coord(value, source, target):
        return max(0, min(target-1, round(value * (target-1) / max(1, source-1))))
    return coord(x, width, size[0]), coord(y, height, size[1])


class Controls:
    def __init__(self, send):
        self.send = send
        self.keys = {}
        self.buttons = set()
        self.mac_shortcuts = False

    @property
    def shortcut_modifier(self):
        return 0x5b if self.mac_shortcuts else 17

    def set_mac_shortcuts(self, enabled):
        # Key-up must be sent in the same layout as the corresponding key-down.
        if bool(enabled) != self.mac_shortcuts:
            self.release()
            self.mac_shortcuts = bool(enabled)

    def wire_code(self, vk, params):
        # Left Ctrl acts as Command. Right Ctrl (E0 1D) stays a genuine Control
        # key for terminals and Ctrl-click.
        if self.mac_shortcuts and (vk == 0xa2 or (vk == 17 and not params & (1 << 24))):
            return 0x5b
        return physical_key(vk, params)

    def key(self, vk, params, down):
        if not 1 <= vk <= 254 or vk in (0x5b, 0x5c, 0xe5, 0xe7):
            return
        code = self.wire_code(vk, params)
        if down:
            if code in self.keys:
                if vk in (16, 17, 18, 20, 144, 145, *range(160, 166)):
                    return
                self.send(dict(type='key', code=code, down=False))
            self.keys[code] = vk
        elif self.keys.pop(code, None) is None:
            return
        self.send(dict(type='key', code=code, down=down))

    def chord(self, *keys):
        self.release()
        for down, group in ((True, keys), (False, reversed(keys))):
            for code in group:
                self.send(dict(type='key', code=code, down=down))

    def button(self, number, down, point):
        if not down and number not in self.buttons:
            return
        if down:
            self.buttons.add(number)
        else:
            self.buttons.discard(number)
        self.send(dict(type='pointer_button', x=point[0], y=point[1], button=number, down=down))

    def release(self):
        for code in reversed(self.keys):
            self.send(dict(type='key', code=code, down=False))
        self.keys.clear()
        for button in self.buttons:
            self.send(dict(type='button', button=button, down=False))
        self.buttons.clear()


class WindowMessages:
    """Subclass only our own HWNDs, on Tk's UI thread. Keep callbacks alive until detach."""
    def __init__(self, window, drop, canvas=None, key=None, commit=None):
        self._enabled = False
        self.composition = None
        self.handles = []
        if os.name != 'nt':
            return
        if key is not None and commit is not None and canvas is not None:
            try:
                self.composition = CanvasComposition(CompositionReader(), commit, drop)
            except (OSError, AttributeError):
                drop('本机输入法暂不可用，仍可使用实体按键')
        user = c.WinDLL('user32')
        user.GetAncestor.argtypes, user.GetAncestor.restype = [c.c_void_p, c.c_uint], c.c_void_p
        self.root = user.GetAncestor(window.winfo_id(), 2)
        if not self.root:
            return
        self.shell = c.WinDLL('shell32')
        self.shell.DragAcceptFiles.argtypes = [c.c_void_p, c.c_int]
        self.shell.DragFinish.argtypes = [c.c_void_p]
        common = c.WinDLL('comctl32')
        args = [c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t]
        callback = c.WINFUNCTYPE(c.c_ssize_t, *args, c.c_size_t, c.c_size_t)
        common.SetWindowSubclass.argtypes = [c.c_void_p, callback, c.c_size_t, c.c_size_t]
        common.RemoveWindowSubclass.argtypes = [c.c_void_p, callback, c.c_size_t]
        common.DefSubclassProc.argtypes, common.DefSubclassProc.restype = args, c.c_ssize_t
        self.remove = common.RemoveWindowSubclass

        def handle(hwnd, msg, wp, lp, ident, data):
            if msg == 0x233:  # WM_DROPFILES
                try:
                    drop(paths_from_drop(wp))
                except (ValueError, OSError) as exc:
                    drop(str(exc))
                finally:
                    self.shell.DragFinish(wp)
                return 0
            if self.composition is not None and msg == 0x0008:  # WM_KILLFOCUS
                self.composition.reset()
            if self.enabled and key:
                if self.composition is not None:
                    if msg in (WM_IME_STARTCOMPOSITION, WM_IME_ENDCOMPOSITION, WM_IME_COMPOSITION):
                        if self.composition.process(hwnd, msg, lp):
                            return 0
                    if msg == 0x0286:  # WM_IME_CHAR, result already handled above
                        return 0
                    if msg in (0x100, 0x104) and self.composition.owner is not None:
                        # The IME owns conversion, selection and navigation. Releases
                        # for existing PC keys must still be allowed through.
                        if wp not in (0x5b, 0x5c):
                            return 0
                if msg in (0x100, 0x101, 0x104, 0x105):
                    if wp not in (0x5b, 0x5c):
                        key(wp, lp, msg in (0x100, 0x104))
                        return 0
                if msg in (0x102, 0x103, 0x106, 0x107):
                    return 0
            return common.DefSubclassProc(hwnd, msg, wp, lp)

        self.callback = callback(handle)
        handles = {self.root, window.winfo_id()}
        if canvas is not None:
            handles.add(canvas.winfo_id())
        for hwnd in handles:
            if common.SetWindowSubclass(hwnd, self.callback, 1, 0):
                self.handles.append(hwnd)
        if self.root in self.handles:
            self.shell.DragAcceptFiles(self.root, True)

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        self._enabled = bool(value)
        if not value and self.composition is not None:
            self.composition.reset()

    def close(self):
        self.enabled = False
        if self.handles:
            self.shell.DragAcceptFiles(self.root, False)
            for hwnd in self.handles:
                self.remove(hwnd, self.callback, 1)
            self.handles.clear()
