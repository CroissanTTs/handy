"""Forward Win, Win+Space and Win+Tab only for the focused Mac control surface.

Windows handles language switching before WM_KEYDOWN reaches the client. A
foreground-only filter withholds the two logo keys from the shell. Space and
Tab follow the same queue only as part of that chord. All text, IME, letters
and other keys still go through the viewer's normal window procedure.
"""
from collections import deque
import ctypes as c
from ctypes import wintypes as w


_WIN = (91, 92)
_SCAN = {91: 0x15b, 92: 0x15c, 32: 0x39, 9: 0x0f}


class WinShortcuts:
    """The filter, shortcut queue and the viewer live on the same UI thread."""
    def __init__(self, root, handles, key, *, allowed=None, api=None):
        self.root, self.handles, self.key = root, handles, key
        self.allowed = allowed
        self.api = api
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
                self.api = _Windows(self.root, self.handles)
            self._hook = self.api.install(lambda vk, down: self._offer(epoch, vk, down))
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
            vk, _ = self._delivered.popitem()
            self.key(vk, _SCAN[vk] << 16, False)

    def _focused(self):
        return (self.active and not self.failed and (self.allowed is None or self.allowed())
                and self.api.owns_focus(self.root, self.handles))

    def _offer(self, epoch, vk, down):
        if epoch is not self._epoch or vk not in _SCAN or not self._focused():
            return False
        if down:
            if vk in self._held:
                return True  # A held Space must not keep toggling Spotlight.
            if vk not in _WIN and self._held.isdisjoint(_WIN):
                return False
        elif vk not in self._held:
            return False
        if len(self._pending) >= 64:
            self.failed = True  # The viewer releases any held keys in poll().
            return False
        self._pending.append((vk, down))
        if down:
            self._held.add(vk)
        else:
            self._held.remove(vk)
        return True

    @property
    def pending(self):
        return bool(self._pending)

    def dispatch(self):
        # No PostMessage carrying shortcut data, and no nested Tk calls.
        # The normal viewer loop checks logical canvas focus first. Also
        # drain before WM_KEYDOWN so a letter cannot overtake Win-down.
        while self._pending:
            if not self._focused():
                self.failed = True
                self._pending.clear()
                return
            vk, down = self._pending.popleft()
            if down:
                self._delivered[vk] = True
            else:
                self._delivered.pop(vk, None)
            self.key(vk, _SCAN[vk] << 16, down)


class _ThreadInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('flags', w.DWORD), ('active', w.HWND), ('focus', w.HWND),
                ('capture', w.HWND), ('menu', w.HWND), ('move', w.HWND), ('caret', w.HWND),
                ('rect', w.RECT)]


class _Windows:
    """No Tk, locks, disk, socket writes or input injection in this callback."""
    def __init__(self, root, handles):
        self.root, self.handles = root, handles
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
                    if vk in _SCAN and not w.DWORD.from_address(address + 8).value & 0x12:
                        if handler(vk, message in (0x100, 0x104)):
                            return 1
            except Exception:
                pass  # A callback failure must leave the keyboard local.
            return self.next(None, code, message, address)

        self.callback = self.prototype(callback)
        return self.attach(13, self.callback, self.module, 0)  # WH_KEYBOARD_LL
