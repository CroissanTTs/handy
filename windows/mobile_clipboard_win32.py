"""Small Win32 adapter. No hook, history enumeration, window title or control text queries."""
from contextlib import contextmanager
import ctypes as c
from ctypes.wintypes import RECT
from dataclasses import dataclass
from functools import lru_cache
import time

from windows.mobile_clipboard_uia import focused_element

_PTR, _U, _I = c.c_void_p, c.c_uint32, c.c_int32
_EM_GETPASSWORDCHAR, _EM_GETLIMITTEXT = 0x00D2, 0x00D5
_EM_REPLACESEL, _WM_PASTE = 0x00C2, 0x0302
_WM_GETTEXTLENGTH, _EM_GETSEL = 0x000E, 0x00B0
_EDITS = {'edit', 'richedit', 'richedit20w', 'richedit20a', 'richedit50w', 'richedit50a',
          'richeditd2d', 'richeditd2dpt'}


class ClipboardBusy(OSError):
    pass


@dataclass(frozen=True)
class Focus:
    window: tuple
    kind: str
    element: tuple = ()
    single_line: bool = False
    limit: int = 0
    occupied: int = 0
    selection: int = -1


class _GuiThreadInfo(c.Structure):
    _fields_ = [('cbSize', _U), ('flags', _U), ('hwndActive', _PTR), ('hwndFocus', _PTR),
                ('hwndCapture', _PTR), ('hwndMenuOwner', _PTR), ('hwndMoveSize', _PTR),
                ('hwndCaret', _PTR), ('rcCaret', RECT)]


class Desktop:
    def __init__(self, user=None, kernel=None, probe=focused_element, sleep=time.sleep):
        self.user = u = user if user is not None else c.WinDLL('user32', use_last_error=True)
        self.kernel = k = kernel if kernel is not None else c.WinDLL('kernel32', use_last_error=True)
        self.probe, self.sleep = probe, sleep
        for fn, args, result in (
            (u.GetClipboardSequenceNumber, [], _U),
            (u.GetClipboardOwner, [], _PTR),
            (u.CreateWindowExW, [_U, c.c_wchar_p, c.c_wchar_p, _U, _I, _I, _I, _I,
                                _PTR, _PTR, _PTR, _PTR], _PTR),
            (u.DestroyWindow, [_PTR], _I), (u.OpenClipboard, [_PTR], _I), (u.CloseClipboard, [], _I),
            (u.RegisterClipboardFormatW, [c.c_wchar_p], _U),
            (u.IsClipboardFormatAvailable, [_U], _I), (u.GetClipboardData, [_U], _PTR),
            (u.EmptyClipboard, [], _I), (u.SetClipboardData, [_U, _PTR], _PTR),
            (k.GlobalAlloc, [_U, c.c_size_t], _PTR), (k.GlobalLock, [_PTR], _PTR),
            (k.GlobalSize, [_PTR], c.c_size_t), (k.GlobalUnlock, [_PTR], _I),
            (k.GlobalFree, [_PTR], _PTR), (u.GetForegroundWindow, [], _PTR),
            (u.GetWindowThreadProcessId, [_PTR, c.POINTER(_U)], _U),
            (u.GetGUIThreadInfo, [_U, c.POINTER(_GuiThreadInfo)], _I),
            (u.GetClassNameW, [_PTR, c.c_wchar_p, _I], _I),
            (u.GetWindowLongW, [_PTR, _I], _I), (u.IsWindowEnabled, [_PTR], _I),
            (u.GetAsyncKeyState, [_I], c.c_short),
            (u.SendMessageTimeoutW, [_PTR, _U, c.c_size_t, c.c_ssize_t, _U, _U,
                                     c.POINTER(c.c_size_t)], c.c_ssize_t)):
            fn.argtypes, fn.restype = args, result

    def sequence(self):
        return self.user.GetClipboardSequenceNumber()

    @lru_cache(maxsize=64)
    def _format(self, name):
        fmt = name if type(name) is int else self.user.RegisterClipboardFormatW(name)
        if not fmt:
            raise OSError('Clipboard format unavailable')
        return fmt

    @contextmanager
    def open(self, check, *, writing, published=None):
        u = self.user
        check()
        # Message-only owner for immediate writes. A reader needs no window.
        owner = None
        if writing:
            owner = u.CreateWindowExW(0, 'STATIC', '', 0, 0, 0, 0, 0, _PTR(-3), None, None, None)
            if not owner:
                raise OSError('Clipboard owner unavailable')
        try:
            for attempt in range(8):
                if attempt:
                    self.sleep(.02)
                check()
                if u.OpenClipboard(owner):
                    break
            else:
                raise ClipboardBusy('Clipboard in use')
            try:
                yield
            finally:
                closed = u.CloseClipboard()
            # Only after a successful publication, while the unique owner HWND
            # is still alive. Readers and ordinary mobile writes do nothing.
            if closed and owner and published is not None:
                published(owner)
        finally:
            if owner:
                u.DestroyWindow(owner)

    def has(self, fmt):
        return bool(self.user.IsClipboardFormatAvailable(self._format(fmt)))

    def read_bytes(self, fmt, limit):
        handle = self.user.GetClipboardData(self._format(fmt))
        if not handle:
            return None
        size = self.kernel.GlobalSize(handle)
        if not 0 < size <= limit:
            return None
        pointer = self.kernel.GlobalLock(handle)
        if not pointer:
            raise OSError('Clipboard memory unavailable')
        try:
            return c.string_at(pointer, size)
        finally:
            self.kernel.GlobalUnlock(handle)

    def publish(self, data, check):
        """Preallocate, then mark private before publishing any sensitive bytes."""
        u, k = self.user, self.kernel
        formats = [(self._format('ExcludeClipboardContentFromMonitorProcessing'), bytes(4)),
                   (self._format('CanIncludeInClipboardHistory'), bytes(4)),
                   (self._format('CanUploadToCloudClipboard'), bytes(4))]
        html = self._format('HTML Format') if data.html else None
        if html:
            formats.append((html, data.html))
        formats.append((13, data.unicode))
        owned = {}
        try:
            for fmt, raw in formats:
                handle = k.GlobalAlloc(0x42, len(raw))  # GMEM_MOVEABLE | GMEM_ZEROINIT
                if not handle:
                    raise OSError('Clipboard allocation failed')
                owned[fmt] = handle
                address = k.GlobalLock(handle)
                if not address:
                    raise OSError('Clipboard allocation failed')
                try:
                    c.memmove(address, raw, len(raw))
                finally:
                    k.GlobalUnlock(handle)
            check()
            if not u.EmptyClipboard():
                raise OSError('Clipboard not writable')
            for fmt, _ in formats:
                if u.SetClipboardData(fmt, owned[fmt]):
                    del owned[fmt]  # Windows now owns the immediate data.
                elif fmt != html:
                    u.EmptyClipboard()
                    raise OSError('Clipboard publish failed')
            return bool(html and html not in owned)
        finally:
            for handle in owned.values():
                k.GlobalFree(handle)

    def keys_down(self):
        # Do not compound a physical mouse gesture, modifier or paste chord.
        return any(self.user.GetAsyncKeyState(code) & 0x8000
                   for code in (1, 2, 4, 0x10, 0x11, 0x12, 0x5b, 0x5c, 0x56))

    def _window(self):
        u = self.user
        top = u.GetForegroundWindow()
        info, pid = _GuiThreadInfo(), _U()
        info.cbSize = c.sizeof(info)
        thread = u.GetWindowThreadProcessId(top, c.byref(pid)) if top else 0
        if (not thread or not u.GetGUIThreadInfo(thread, c.byref(info)) or info.hwndActive != top
                or not info.hwndFocus or info.flags & 0x1e):
            return (top, None, thread, pid.value), None
        owner = u.GetWindowThreadProcessId(info.hwndFocus, c.byref(pid))
        return (top, info.hwndFocus, owner, pid.value), info if owner else None

    def same_window(self, focus):
        return self._window()[0] == focus.window

    def _message(self, hwnd, message, param=0, pointer=0, timeout=100):
        result = c.c_size_t()
        # SMTO_BLOCK | SMTO_ABORTIFHUNG | SMTO_ERRORONEXIT
        if not self.user.SendMessageTimeoutW(hwnd, message, param, pointer, 0x23, timeout, c.byref(result)):
            raise OSError('Editor unavailable')
        return result.value

    def focus(self):
        identity, gui = self._window()
        _, hwnd, _, pid = identity
        if gui is None:
            return Focus(identity, 'other')
        u = self.user
        name = c.create_unicode_buffer(256)
        if not u.GetClassNameW(hwnd, name, len(name)):
            return Focus(identity, 'other')
        cls = name.value.lower()
        edit = cls in _EDITS or cls.startswith('windowsforms10.edit.')
        single_line, limit, occupied, selection = False, 0, 0, -1
        if edit:
            style = u.GetWindowLongW(hwnd, -16)
            if style & 0x20 or self._message(hwnd, _EM_GETPASSWORDCHAR):
                return Focus(identity, 'password')
            if style & 0x800 or not u.IsWindowEnabled(hwnd):
                return Focus(identity, 'other')
            single_line = not (style & 0x4)
            limit = self._message(hwnd, _EM_GETLIMITTEXT)
            if limit:
                # A full EDIT may silently accept only a prefix, even half a
                # surrogate pair. Probe lengths and offsets only, after checking
                # for password fields. No retrieval of text or selected bytes.
                occupied = self._message(hwnd, _WM_GETTEXTLENGTH)
                selection = self._message(hwnd, _EM_GETSEL) & 0xffffffff
                first, last = selection & 0xffff, selection >> 16
                if selection != 0xffffffff and first <= last <= occupied:
                    occupied -= last - first
                # EM_GETSEL returns -1 for offsets beyond 16 bits. In that
                # case the decision conservatively counts the entire document.
            if gui.hwndCaret == hwnd and gui.rcCaret.bottom > gui.rcCaret.top:
                return Focus(identity, 'edit', single_line=single_line, limit=limit,
                             occupied=occupied, selection=selection)
        # Browser / Electron virtual controls can share a single Win32 HWND.
        # A caret alone never authorizes delivery to a generic window.
        kind, element = self.probe(pid)
        if kind == 'uia' and (not element or not u.IsWindowEnabled(hwnd)):
            return Focus(identity, 'other')
        result = Focus(identity, kind, element, single_line, limit, occupied, selection)
        if not self.same_window(result):
            return Focus(identity, 'changed')
        return result

    def replace(self, focus, text):
        buffer = c.create_unicode_buffer(text)
        self._message(focus.window[1], _EM_REPLACESEL, 1, c.addressof(buffer), timeout=500)

    def paste(self, focus):
        self._message(focus.window[1], _WM_PASTE, timeout=500)
