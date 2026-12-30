"""Route shell shortcuts only for the foreground remote control surface.

Windows handles language switching before WM_KEYDOWN reaches the client. A
foreground-only filter withholds the two logo keys from the shell. Only
while a forwarded Win is held do its shortcut partners take the same queue.
Ordinary typing and IME still go through the window procedure. Alt+Esc has
separate protection from local task cycling.
"""
from collections import deque
import ctypes as c
from ctypes import wintypes as w

from windows.pc_keymap import OEM_VIRTUAL, canonical


_WIN = (91, 92)
_ESC = 27
_LAYOUT = frozenset((*OEM_VIRTUAL, *range(48, 58), *range(65, 91)))
# Numpad digits and sided modifiers use explicit VKs. Only include a modifier
# pressed after Win, so e.g. Win+Shift+P cannot arrive as Win+P then Shift.
_PARTNERS = _LAYOUT.union(range(96, 106), range(160, 166), (9, 32))
_SCAN = {91: 0x15b, 92: 0x15c, _ESC: 0x01,
         **{vk: canonical(vk) & 0xff for vk in _PARTNERS}}
# Num Lock (or Shift) can change a held keypad digit to a navigation VK.
# Insert, End, Down, Page Down, Left, Clear, Right, Home, Up, Page Up.
_PAD_RELEASE = dict(zip((45, 35, 40, 34, 37, 12, 39, 36, 38, 33), range(96, 106)))


class WinShortcuts:
    """The filter, shortcut queue and the viewer live on the same UI thread."""
    def __init__(self, root, handles, key, *, allowed=None, api=None):
        self.root, self.handles, self.key = root, handles, key
        self.allowed = allowed
        self.api = api
        self.win_enabled = True
        self.alt_escape = False
        self._hook = self._epoch = None
        self._held = set()
        self._delivered = {}
        self._pending = deque()
        self.failed = False

    @property
    def active(self):
        return bool(self._hook)

    def start(self):
        if self.active:
            return True
        self.failed = False
        epoch = self._epoch = object()
        try:
            if self.api is None:
                self.api = _Windows(self.root, self.handles, self.win_chord)
            self._hook = self.api.install(
                lambda vk, down, alt=False, scan=0: self._offer(epoch, vk, down, alt, scan))
        except (OSError, AttributeError):
            self._hook = None
        return self.active

    def stop(self):
        old, self._hook = self._hook, None
        self._epoch = None
        self._pending.clear()
        self._held.clear()
        self._delivered.clear()
        self.failed = False
        if old:
            self.api.remove(old)

    def cancel(self):
        """Local IME and menu loops own new keys. Balance existing ones."""
        self._pending.clear()
        self._held.clear()
        while self._delivered:
            vk, scan = self._delivered.popitem()
            self.key(vk, scan << 16, False)

    def _focused(self):
        return (self.active and not self.failed and (self.allowed is None or self.allowed())
                and self.api.owns_focus(self.root, self.handles))

    def win_chord(self, vk):
        # A partner released after Win still owns its matching key-up.
        return self.win_enabled and (vk in self._held or not self._held.isdisjoint(_WIN))

    def _offer(self, epoch, vk, down, alt, scan):
        if epoch is not self._epoch or vk not in _SCAN:
            return False
        if vk in _PARTNERS and not self.win_chord(vk):
            return False
        if not self._focused():
            return False
        if vk == _ESC:
            # Preserve the matching up even if Alt was released first.
            if not self.alt_escape or (vk not in self._held and not alt):
                return False
        elif not self.win_enabled:
            return False
        if down:
            if vk in self._held:
                return True  # A held Space must not keep toggling Spotlight.
        elif vk not in self._held:
            return False
        if len(self._pending) >= 64:
            self.failed = True  # The viewer releases any held keys in poll().
            return False
        # A queued Win-up can overtake a partner delivered later as WM_KEYDOWN
        # or converted to text by the local IME. Keep the entire chord in order.
        # A virtual key can move on localized layouts. Preserve its down position.
        if vk not in _LAYOUT or not 0 < scan < 0x7f:
            scan = _SCAN[vk]
        self._pending.append((vk, down, scan))
        if down:
            self._held.add(vk)
        else:
            self._held.remove(vk)
        return True

    @property
    def pending(self):
        return bool(self._pending)

    def dispatch(self, *, before_alt_down=False):
        # No PostMessage carrying shortcut data, and no nested Tk calls.
        # The normal viewer loop checks logical canvas focus first. Also
        # drain before WM_KEYDOWN so a letter cannot overtake Win-down.
        while self._pending:
            if not self._focused():
                self.failed = True
                self._pending.clear()
                return
            # A fast physical chord can arrive before the ordinary Alt down
            # has reached our HWND. Keep Esc behind its real, sided modifier.
            if before_alt_down and self._pending[0][0] == _ESC:
                return
            vk, down, scan = self._pending.popleft()
            if down:
                self._delivered[vk] = scan
            else:
                scan = self._delivered.pop(vk, scan)
            self.key(vk, (scan << 16) | ((1 << 29) if vk == _ESC else 0), down)


class _ThreadInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('flags', w.DWORD), ('active', w.HWND), ('focus', w.HWND),
                ('capture', w.HWND), ('menu', w.HWND), ('move', w.HWND), ('caret', w.HWND),
                ('rect', w.RECT)]


class _Windows:
    """No Tk, locks, disk, socket writes or input injection in this callback."""
    def __init__(self, root, handles, win_chord):
        self.root, self.handles = root, handles
        self.win_chord = win_chord
        user = c.WinDLL('user32', use_last_error=True)
        module = c.WinDLL('kernel32').GetModuleHandleW
        module.argtypes, module.restype = [w.LPCWSTR], w.HMODULE
        self.module = module(None)
        args = [c.c_int, c.c_size_t, c.c_ssize_t]
        self.prototype = c.WINFUNCTYPE(c.c_ssize_t, *args)
        self.attach = user.SetWindowsHookExW
        self.attach.argtypes = [c.c_int, self.prototype, w.HMODULE, w.DWORD]
        self.attach.restype = w.HANDLE
        self.remove = user.UnhookWindowsHookEx
        self.remove.argtypes, self.remove.restype = [w.HANDLE], w.BOOL
        self.next = user.CallNextHookEx
        self.next.argtypes, self.next.restype = [w.HANDLE, *args], c.c_ssize_t
        self.foreground = user.GetForegroundWindow
        self.foreground.argtypes, self.foreground.restype = [], w.HWND
        self.info = user.GetGUIThreadInfo
        self.info.argtypes, self.info.restype = [w.DWORD, c.POINTER(_ThreadInfo)], w.BOOL

    def owns_focus(self, root, handles):
        if self.foreground() != root:
            return False
        info = _ThreadInfo(c.sizeof(_ThreadInfo))
        # Skip menu loops, window moves, resize and focus on local controls.
        return bool(self.info(0, c.byref(info)) and info.active == root
                    and info.focus in handles and not info.flags & 0x1e)

    def install(self, handler):
        def callback(code, message, address):
            try:
                if (code == 0 and address and message in (0x100, 0x101, 0x104, 0x105)
                        and self.owns_focus(self.root, self.handles)):
                    # KBDLLHOOKSTRUCT starts with three DWORDs. Ignore injected
                    # events and never translate or retain characters.
                    vk = w.DWORD.from_address(address).value
                    # Reject ordinary input before looking up any physical scan.
                    down = message in (0x100, 0x104)
                    if not down and vk in _PAD_RELEASE:
                        pad = _PAD_RELEASE[vk]
                        if (self.win_chord(pad) and not w.DWORD.from_address(address + 8).value & 1
                                and w.DWORD.from_address(address + 4).value == _SCAN[pad]):
                            vk = pad
                    if vk in _SCAN and (vk not in _PARTNERS or self.win_chord(vk)):
                        flags = w.DWORD.from_address(address + 8).value
                        if not flags & 0x12:
                            scan = w.DWORD.from_address(address + 4).value if vk in _LAYOUT else 0
                            if handler(vk, down, bool(flags & 0x20), scan):
                                return 1
            except Exception:
                pass  # A callback failure must leave the keyboard local.
            return self.next(None, code, message, address)

        self.callback = self.prototype(callback)
        return self.attach(13, self.callback, self.module, 0)  # WH_KEYBOARD_LL
