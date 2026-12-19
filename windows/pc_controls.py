"""Input routing for one focused remote canvas, including optional Mac shortcuts."""
import ctypes as c
import os

from windows import pc_keymap as km, pc_win_shortcuts as win_keys
from windows.pc_clipboard import paths_from_drop
from windows.pc_ime import (CanvasComposition, CompositionReader, ImePlacement, GCS_COMPSTR,
                            WM_IME_STARTCOMPOSITION, WM_IME_COMPOSITION, WM_IME_ENDCOMPOSITION,
                            WM_IME_NOTIFY, IMN_OPENCANDIDATE, IMN_CHANGECANDIDATE)


_TK_SIDES = {
    (16, 'Shift_L'): 160, (16, 'Shift_R'): 161,
    (17, 'Control_L'): 162, (17, 'Control_R'): 163,
    (18, 'Alt_L'): 164, (18, 'Alt_R'): 165,
    (18, 'AltGr'): 165, (18, 'ISO_Level3_Shift'): 165,
}


def fallback_vk(event):
    """Tk events lack scan codes, but can name a side for generic modifiers."""
    return _TK_SIDES.get((event.keycode, getattr(event, 'keysym', None)), event.keycode)


_TK_PAD = {
    **{'KP_' + str(i): 96+i for i in range(10)},
    'KP_Multiply': 106, 'KP_Add': 107, 'KP_Subtract': 109, 'KP_Decimal': 110, 'KP_Divide': 111,
}
_TK_NAVIGATION = {
    'KP_End': (35, 0x4f), 'KP_Down': (40, 0x50), 'KP_Next': (34, 0x51), 'KP_Page_Down': (34, 0x51),
    'KP_Left': (37, 0x4b), 'KP_Begin': (12, 0x4c), 'KP_Right': (39, 0x4d), 'KP_Home': (36, 0x47),
    'KP_Up': (38, 0x48), 'KP_Prior': (33, 0x49), 'KP_Page_Up': (33, 0x49),
    'KP_Insert': (45, 0x52), 'KP_Delete': (46, 0x53),
}


def fallback_key_data(event):
    name = getattr(event, 'keysym', '')
    if name == 'KP_Enter':
        return 13, 0x11c << 16
    if name in _TK_NAVIGATION:
        vk, scan = _TK_NAVIGATION[name]
        return vk, scan << 16
    return _TK_PAD.get(name, fallback_vk(event)), 0


def physical_key(vk, params):
    scan = (params >> 16) & 255
    extended = bool(params & (1 << 24))
    if vk in (*km.SYSTEM, 0x13, 0x2c):
        return vk  # Command is VK 91/92 even when Win32 provides an E0 scan.
    if vk in km.PAD_VIRTUAL or vk in (20, 93, 144, 145):
        return km.canonical(vk)  # Explicit keypad VKs win over absent or incorrect E0.
    if vk == 13 and extended and scan in (0, 0x1c):
        return 0x19c
    if vk in range(160, 166):
        return km.canonical(vk)  # Explicit sides also work without an E0 bit.
    if vk == 16 and scan in (0x2a, 0x36):
        return 0x100 | scan  # Shift distinguishes sides by scan alone.
    if not 1 <= scan < 127:
        if extended and vk in (17, 18):
            return km.RIGHT_CTRL if vk == 17 else km.RIGHT_ALT
        return km.canonical(vk) if vk in km.OEM_VIRTUAL or vk == 45 else vk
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
    """Map a source once. More than one physical key can hold the same target."""
    def __init__(self, send, *, platform=None, mapping=None):
        self.send = send
        self.platform = platform
        self.buttons = set()
        self._pressed = {}  # physical source -> (wire code, original VK)
        self._layout = km.validate(platform or 'windows', {} if mapping is None else mapping)
        self.mapping = self._layout.copy()

    @property
    def keys(self):
        return {code: vk for code, vk in self._pressed.values()}

    @property
    def mac_shortcuts(self):
        return self.mapping.get(km.LEFT_CTRL) == km.LEFT_WIN

    @property
    def shortcut_modifier(self):
        # Explicit menu actions use the destination's conventions, independent
        # of the physical layout, including when both Ctrl keys are remapped.
        return 91 if self.platform == 'macos' or (self.platform is None and self.mac_shortcuts) else 17

    def set_mapping(self, mapping):
        layout = km.validate(self.platform or 'windows', mapping)
        # An edit to another key leaves this window's temporary Ctrl choice
        # alone. An explicit change to left Ctrl takes precedence.
        unchanged = layout.get(km.LEFT_CTRL) == self._layout.get(km.LEFT_CTRL)
        enabled = self.mac_shortcuts if unchanged else layout.get(km.LEFT_CTRL) == km.LEFT_WIN
        self._layout = layout
        self.set_mac_shortcuts(enabled)

    def set_mac_shortcuts(self, enabled):
        result = self._layout.copy()
        if enabled:
            result[km.LEFT_CTRL] = km.LEFT_WIN
        elif result.get(km.LEFT_CTRL) == km.LEFT_WIN:
            result.pop(km.LEFT_CTRL)
        if result != self.mapping:
            self.release()
            self.mapping = result

    def _source_key(self, vk, params):
        code = physical_key(vk, params)
        if self.platform == 'macos' and code not in self.mapping:
            # With Num Lock off, Windows reports the navigation VK plus a
            # non-E0 keypad scan. An explicit mapping for that pad key wins.
            if vk in km.NAVIGATION and code == (km.canonical(vk) & ~0x80):
                return km.canonical(vk)
            if vk == 12 and code in (12, 0x14c):
                return 0x1c5  # VK_CLEAR on keypad 5.

        return code

    def wire_code(self, vk, params):
        code = self._source_key(vk, params)
        return self.mapping.get(km.canonical(code), code)

    def exit_held(self):
        # This safety combination is based on the physical keyboard, even
        # when both modifiers produce one key or a different target key.
        return (any(k in self._pressed for k in km.CONTROL)
                and any(k in self._pressed for k in (km.LEFT_ALT, km.RIGHT_ALT)))

    def modified_escape(self):
        # A custom binding can change the physical Alt key to another target
        # or turn a different physical key into a modifier.
        return any(src in km.MODIFIERS or km.canonical(code) in km.MODIFIERS
                   for src, (code, _) in self._pressed.items())

    def clipboard_action(self, vk, params):
        if not self._pressed or 0 in self._pressed:
            return None
        target = km.SYSTEM if self.shortcut_modifier == 91 else km.CONTROL
        if not all(km.canonical(code) in target for code, _ in self._pressed.values()):
            return None
        return {0x12e: 67, 0x12f: 86}.get(km.canonical(self.wire_code(vk, params)))

    @staticmethod
    def accepts(vk):
        return 1 <= vk <= 254 and vk not in (0xe5, 0xe7)

    def _press(self, source, code, vk):
        # Keep the exact wire code of the first down even when a second
        # physical key uses a virtual-key fallback for the same target.
        target = km.canonical(code)
        held = next((k for k, _ in self._pressed.values() if km.canonical(k) == target), None)
        self._pressed[source] = code if held is None else held, vk
        if held is None:
            self.send(dict(type='key', code=code, down=True))

    def _lift(self, source):
        code, _ = self._pressed.pop(source)
        if code not in self.keys:
            self.send(dict(type='key', code=code, down=False))
        return code

    def key(self, vk, params, down, *, with_system=False):
        if not self.accepts(vk):
            return
        # Keep the physical source independent of Num Lock and the target
        # chosen on key-down. A later key-up can carry a different VK.
        source = km.canonical(physical_key(vk, params))
        if (source not in self._pressed and vk in km.NAVIGATION and self.platform == 'macos'
                and (not down or params & (1 << 30))):
            other = source ^ 0x80  # Remote keyboards sometimes lose E0 on one edge.
            if other in self._pressed and self._pressed[other][1] == vk:
                source = other
        if not down:
            if source not in self._pressed:
                return
            code = self._lift(source)
            # Source zero belongs only to the one-shot menu action. Never
            # release a physical Win/Command key on another key's 'up'.
            if 0 in self._pressed and (len(self._pressed) == 1 or (
                    km.canonical(code) not in km.MODIFIERS and
                    all(km.canonical(k) in km.MODIFIERS for k in self.keys))):
                self._lift(0)
            return
        if source in self._pressed:
            code, _ = self._pressed[source]
            if (source in km.MODIFIERS or km.canonical(code) in km.MODIFIERS
                    or vk in (20, 144, 145) or km.canonical(code) in (0x13a, 0x146, 0x1c5)
                    or sum(k == code for k, _ in self._pressed.values()) > 1):
                return
            self.send(dict(type='key', code=code, down=False))
            self.send(dict(type='key', code=code, down=True))
            return
        if params & (1 << 30):  # An OS repeat after focus loss or a layout change.
            return
        code = self.wire_code(vk, params)
        if with_system and code not in km.SYSTEM and not set(self.keys).intersection(km.SYSTEM):
            self._press(0, km.LEFT_WIN, 0)
        self._press(source, code, vk)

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
        self._pressed.clear()
        for button in self.buttons:
            self.send(dict(type='button', button=button, down=False))
        self.buttons.clear()


class WindowMessages:
    """Subclass only our own HWNDs, on Tk's UI thread. Keep callbacks alive until detach."""
    alt_escape = False
    def __init__(self, window, drop, canvas=None, key=None, commit=None):
        self._enabled = self.win_shortcuts = False
        self.shortcut_gate = self.release_keys = self.can_forward = None
        self.composition = self.placement = None
        self.canvas = canvas
        self.handles = []
        if os.name != 'nt':
            return
        if key is not None and commit is not None and canvas is not None:
            try:
                self.composition = CanvasComposition(CompositionReader(), commit, drop)
            except (OSError, AttributeError):
                drop('本机输入法暂不可用，仍可使用实体按键')
            try:
                self.placement = ImePlacement(canvas.winfo_id())
            except (OSError, AttributeError):
                pass  # Keep the Tk caret and the independent result reader.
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
            # Tk's FocusOut can arrive after Win32 has changed the foreground
            # window. Disarm before returning to the shell or a local dialog.
            if (self.win_shortcuts or self.alt_escape) and self.enabled and (
                    (msg == 0x0008 and wp not in self.handles) or  # WM_KILLFOCUS
                    (msg == 0x001c and not wp) or                  # WM_ACTIVATEAPP
                    (msg == 0x0082 and hwnd == self.root)):       # WM_NCDESTROY
                self.enabled = False
                if self.release_keys:
                    self.release_keys()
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
                self._clear_ime()
            if self.enabled and key:
                if (self.shortcut_gate is not None and self.shortcut_gate.active
                        and msg in (0x0211, 0x0231, 0x001f, WM_IME_STARTCOMPOSITION)):
                    self.shortcut_gate.cancel()  # menu, move/size, cancel, IME
                if self.composition is not None:
                    if msg in (WM_IME_STARTCOMPOSITION, WM_IME_ENDCOMPOSITION, WM_IME_COMPOSITION):
                        consumed = self.composition.process(hwnd, msg, lp)
                        if self.placement and self.enabled:
                            if self.composition.owner is None:
                                self.placement.restore()
                            elif self.composition.owner == hwnd and (
                                    msg == WM_IME_STARTCOMPOSITION or lp & GCS_COMPSTR):
                                self.placement.apply(hwnd)
                        if consumed:
                            return 0
                    if (msg == WM_IME_NOTIFY and wp in (IMN_OPENCANDIDATE, IMN_CHANGECANDIDATE)
                            and self.placement and self.composition.owner == hwnd):
                        self.placement.apply(hwnd, lp or 1)
                    if msg == 0x0286:  # WM_IME_CHAR, result already handled above
                        return 0
                    if msg in (0x100, 0x104) and self.composition.owner is not None:
                        # The IME owns conversion, selection and navigation. Releases
                        # for existing PC keys must still be allowed through.
                        return 0
                if msg in (0x100, 0x101, 0x104, 0x105):
                    if self.shortcut_gate is not None and self.shortcut_gate.pending:
                        self.shortcut_gate.dispatch(before_alt_down=wp in (18, 164, 165) and msg in (0x100, 0x104))
                    if self.enabled:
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
            if canvas is not None and key:
                self.shortcut_gate = win_keys.WinShortcuts(
                    self.root, self.handles, key, allowed=self._shortcuts_allowed)

    def position_ime(self, anchor):
        # UI thread only. The window proc must never call Tk reentrantly.
        if not self.enabled or self.composition is None:
            return
        if self.placement:
            if self.placement.anchor == anchor:
                return
            self.placement.anchor = anchor
        from tkinter import TclError
        x, y, height = anchor
        try:
            self.canvas.tk.call('tk', 'caret', self.canvas, '-x', x, '-y', y, '-height', height)
        except TclError:
            pass
        if self.placement and self.composition.owner in self.handles and self.enabled:
            self.placement.apply(self.composition.owner)

    def _clear_ime(self):
        if self.placement:
            self.placement.anchor = None
            self.placement.restore()

    def _shortcuts_allowed(self):
        return (self.enabled and (self.win_shortcuts or self.alt_escape) and
                (self.can_forward is None or self.can_forward()) and
                (self.composition is None or self.composition.owner is None))

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        self._enabled = bool(value)
        if self.shortcut_gate is not None:
            if self._enabled and (self.win_shortcuts or self.alt_escape):
                self.shortcut_gate.win_enabled = self.win_shortcuts
                self.shortcut_gate.alt_escape = self.alt_escape
                self.shortcut_gate.start()
            else:
                self.shortcut_gate.stop()
        if not value and self.composition is not None:
            self.composition.reset()
            self._clear_ime()

    def close(self):
        self.enabled = False
        if self.handles:
            self.shell.DragAcceptFiles(self.root, False)
            for hwnd in self.handles:
                self.remove(hwnd, self.callback, 1)
            self.handles.clear()
