"""One-time migration for the published Windows 0.15 RC 1–5 GUI builds.

These builds predate the cooperative handoff. Never stop a process by name,
close an arbitrary owner of a port or send input to the foreground window.
"""

from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import hashlib
import math
import os
from pathlib import Path
import re
import time
from typing import NamedTuple


_FILES = {'full': 'LANRemote.exe', 'pc': 'HandyPC.exe'}
_RELEASES = {
    'full': {
        '4d681a42780c1b3a55a638faed88f329e8c29a6618162840c74cf4fc9d5853d9': 1,
        '5a5587fd5d975a8b14887e2136d6411280f9f13aa94938499f2eaec4daf524e9': 2,
        '217120c0c9168af65c31c1cc235eb80056426cec63e3d605bfdeab412c2dc2e1': 3,
        '48f9924c9889090e3520b2ea797154ec47a12c655762b0914813741a39c028ad': 4,
        'fafce3d686f909fae3e145c6a600fce60b4218e2e179cdccaaaa68549094c218': 5,
    },
    'pc': {
        '8b0591d97151e9712c15768dbfcb76c0f047bf74aa687179c5dbf2fab1f2feac': 1,
        '634b93c46d9498f5a5ef2f7dd722d3fcb5677ea4f16c88e177bcf3fc5ccb1c55': 2,
        'ce3246fb8ff835b4952f9e5a9fdbbc049f9be1cdacaf39f5ab0bdd9d390d855e': 3,
        '95b7d464aec15794fda2516b88ef4901e25e21d84c6859a4e88fff2ceee05f6d': 4,
        '68fd719b87b324641647cf69ebe96754eebde180b398c6b430d3dee1836c0628': 5,
    },
}
_TRAY = re.compile(r'LANRemote[1-9][0-9]{0,19}SystemTrayIcon')
_MANUAL = {'full': '请从系统托盘右键退出旧版 Handy 后重试。', 'pc': '请关闭旧版 Handy PC 后重试。'}


def _release(path, edition):
    if path.name.casefold() != _FILES[edition].casefold():
        return None
    try:
        with path.open('rb') as stream:
            data = stream.read(4 * 1024 * 1024 + 1)
    except OSError:
        return None
    if len(data) <= 4 * 1024 * 1024:
        return _RELEASES[edition].get(hashlib.sha256(data).hexdigest())
    return None


class _Window(NamedTuple):
    handle: int
    thread: int
    pid: int
    kind: str


class _MenuInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('bounds', w.RECT), ('menu', w.HMENU),
                ('window', w.HWND), ('flags', w.DWORD)]


class _ThreadInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('flags', w.DWORD), ('active', w.HWND), ('focus', w.HWND),
                ('capture', w.HWND), ('owner', w.HWND), ('move', w.HWND), ('caret', w.HWND),
                ('bounds', w.RECT)]


def _bind(library, name, result, *params):
    func = getattr(library, name)
    func.argtypes, func.restype = params, result
    return func


class _Windows:
    """Read-only process access and messages to verified Handy windows only."""

    def __init__(self):
        user, kernel, security = (c.WinDLL(name) for name in ('user32', 'kernel32', 'advapi32'))
        dword_out = c.POINTER(w.DWORD)
        self.callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self.desktop = _bind(user, 'GetThreadDesktop', w.HANDLE, w.DWORD)(
            _bind(kernel, 'GetCurrentThreadId', w.DWORD)())
        self.enumerate = _bind(user, 'EnumDesktopWindows', w.BOOL, w.HANDLE, self.callback, w.LPARAM)
        self.enumerate_thread = _bind(user, 'EnumThreadWindows', w.BOOL, w.DWORD, self.callback, w.LPARAM)
        self.class_name = _bind(user, 'GetClassNameW', c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.title = _bind(user, 'GetWindowTextW', c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.owner = _bind(user, 'GetWindowThreadProcessId', w.DWORD, w.HWND, dword_out)
        self.post = _bind(user, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self.gui = _bind(user, 'GetGUIThreadInfo', w.BOOL, w.DWORD, c.POINTER(_ThreadInfo))
        self.bar = _bind(user, 'GetMenuBarInfo', w.BOOL, w.HWND, c.c_long, c.c_long, c.POINTER(_MenuInfo))
        self.count = _bind(user, 'GetMenuItemCount', c.c_int, w.HMENU)
        self.item = _bind(user, 'GetMenuItemID', w.UINT, w.HMENU, c.c_int)
        self.state = _bind(user, 'GetMenuState', w.UINT, w.HMENU, w.UINT, w.UINT)
        self.label = _bind(user, 'GetMenuStringW', c.c_int, w.HMENU, w.UINT, w.LPWSTR, c.c_int, w.UINT)
        self.open = _bind(kernel, 'OpenProcess', w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.close = _bind(kernel, 'CloseHandle', w.BOOL, w.HANDLE)
        self.wait = _bind(kernel, 'WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
        self.exit_code = _bind(kernel, 'GetExitCodeProcess', w.BOOL, w.HANDLE, dword_out)
        self.image = _bind(kernel, 'QueryFullProcessImageNameW', w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, dword_out)
        self.drive = _bind(kernel, 'GetDriveTypeW', w.UINT, w.LPCWSTR)
        self.token = _bind(security, 'OpenProcessToken', w.BOOL, w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
        self.info = _bind(security, 'GetTokenInformation', w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD, dword_out)
        self.sid_bytes = _bind(security, 'GetLengthSid', w.DWORD, c.c_void_p)
        self.login = self._login(_bind(kernel, 'GetCurrentProcess', w.HANDLE)())

    def _login(self, process):
        token = w.HANDLE()
        if not self.token(process, 8, c.byref(token)):  # TOKEN_QUERY
            return None
        try:
            user = c.create_string_buffer(256)  # TOKEN_USER and its SID
            session, size = w.DWORD(), w.DWORD()
            if (self.info(token, 1, user, len(user), c.byref(size)) and
                    self.info(token, 12, c.byref(session), c.sizeof(session), c.byref(size))):
                sid = c.c_void_p.from_buffer(user).value
                return session.value, c.string_at(sid, self.sid_bytes(sid))
        finally:
            self.close(token)

    @contextmanager
    def product(self, pid, edition):
        # Keep the handle open through cleanup. No PROCESS_TERMINATE right.
        handle = self.open(0x100000 | 0x1000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        try:
            version = None
            name = c.create_unicode_buffer(32768)
            size = w.DWORD(len(name))
            if handle and self.image(handle, 0, name, c.byref(size)):
                path = Path(name.value)
                if (path.name.casefold() == _FILES[edition].casefold()
                        and self.login is not None and self._login(handle) == self.login
                        and len(path.drive) == 2 and self.drive(path.anchor) in (2, 3, 6)):
                    version = _release(path, edition)
            yield (handle, version) if version else None
        finally:
            if handle:
                self.close(handle)

    def alive(self, handle):
        return self.wait(handle, 0) == 258  # WAIT_TIMEOUT

    def wait_clean(self, handle, deadline):
        code = w.DWORD()
        remaining = max(0, math.ceil((deadline - time.monotonic()) * 1000))
        return self.wait(handle, remaining) == 0 and self.exit_code(handle, c.byref(code)) and code.value == 0

    def _window(self, hwnd):
        name = c.create_unicode_buffer(80)
        self.class_name(hwnd, name, len(name))
        kind = name.value
        if kind in ('TkTopLevel', '#32768') or _TRAY.fullmatch(kind):
            pid = w.DWORD()
            thread = self.owner(hwnd, c.byref(pid))
            if thread and pid.value:
                return _Window(hwnd, thread, pid.value, kind)

    def windows(self, thread=None):
        handles = []
        if self.desktop:
            def collect(hwnd, _):
                handles.append(hwnd)
                return True

            if thread is None:
                self.enumerate(self.desktop, self.callback(collect), 0)
            else:
                self.enumerate_thread(thread, self.callback(collect), 0)
        return [item for hwnd in handles if (item := self._window(hwnd))]

    def current(self, item):
        return self._window(item.handle) == item

    def text(self, hwnd, limit):
        text = c.create_unicode_buffer(limit + 1)
        self.title(hwnd, text, len(text))
        return text.value

    def menu_owner(self, thread):
        info = _ThreadInfo(c.sizeof(_ThreadInfo))
        if not self.gui(thread, c.byref(info)):
            return None
        if not info.flags & 0x04:  # GUI_INMENUMODE
            return 0
        return info.owner if info.flags & 0x10 else None  # GUI_POPUPMENUMODE

    def valid_menu(self, hwnd):
        details = _MenuInfo(c.sizeof(_MenuInfo))
        if not self.bar(hwnd, -4, 0, c.byref(details)):  # OBJID_CLIENT of the popup
            return False
        menu = details.menu
        if not menu or self.count(menu) != 3:
            return False
        # Default command, disabled separator, enabled exit. Highlighting
        # can vary with the pointer position and is irrelevant to the match.
        entries = ((1, '打开主窗口', 0x1000), (0, '', 0x803), (3, '退出 Handy', 0))
        for index, (item, label, expected) in enumerate(entries):
            value = c.create_unicode_buffer(32)
            self.label(menu, index, value, len(value), 0x400)  # MF_BYPOSITION
            state = self.state(menu, index, 0x400)
            if self.item(menu, index) != item or value.value != label or (state & ~0x80) != expected:
                return False
        return True


def _matches(api, window, edition, revision):
    if not api.current(window):
        return False
    version = f'0.15.0 RC {revision}'
    if edition == 'pc':
        prefix = f'Handy PC {version}  /  '
        return api.text(window.handle, len(prefix)) == prefix
    title = f'Handy  ·  Windows {version}'
    return api.text(window.handle, len(title) + 1) == title


def _exit_menu(api, handle, root, deadline):
    # Both pystray windows share a class. Only the icon handles its private
    # notification. The other window owns the native three-item popup.
    # The previous launch can still be starting its tray thread.
    end = min(time.monotonic() + 1, deadline)
    while True:
        pair = [w for w in api.windows() if w.pid == root.pid and _TRAY.fullmatch(w.kind)]
        if not api.current(root) or not api.alive(handle) or time.monotonic() >= end:
            return False
        if len(pair) >= 2:
            break
        time.sleep(.025)
    if (len(pair) != 2 or pair[0].thread != pair[1].thread or pair[0].kind != pair[1].kind
            or api.menu_owner(pair[0].thread) != 0):
        return False
    for item in pair:
        if (not api.alive(handle) or not api.current(item)
                or not api.post(item.handle, 0x40b, 0, 0x205)):  # pystray WM_USER+11, WM_RBUTTONUP
            return False
    thread = pair[0].thread
    end = min(time.monotonic() + 1.5, deadline)
    while time.monotonic() < end and api.alive(handle):
        owner = api.menu_owner(thread)
        if owner in (pair[0].handle, pair[1].handle):
            menus = [w for w in api.windows(thread)
                     if w.pid == root.pid and w.thread == thread and w.kind == '#32768']
            if len(menus) == 1 and api.current(menus[0]) and api.valid_menu(menus[0].handle):
                # WM_CHAR is addressed only to this menu. It invokes the
                # unique first character of the published Exit command.
                return (api.menu_owner(thread) == owner and api.alive(handle) and api.current(root)
                        and api.current(menus[0]) and api.post(menus[0].handle, 0x102, ord('退'), 1))
        time.sleep(.01)
    return False


def _retire(api, edition, timeout, *, confirm):
    deadline = time.monotonic() + timeout
    roots = {}
    for window in api.windows():
        if window.kind == 'TkTopLevel' and window.pid != os.getpid():
            roots.setdefault(window.pid, []).append(window)
    count = 0
    for pid, candidates in roots.items():
        with api.product(pid, edition) as verified:
            if not verified:
                continue
            handle, revision = verified
            matched = [w for w in candidates if _matches(api, w, edition, revision)]
            if not matched or not api.alive(handle):
                continue
            if len(matched) != 1 or time.monotonic() >= deadline:
                raise OSError(_MANUAL[edition])
            if count == 0:
                if confirm is None or confirm() is not True:
                    return None
                # User decision time is not part of the shutdown timeout.
                deadline = time.monotonic() + timeout
                if not api.alive(handle):
                    continue
                if not _matches(api, matched[0], edition, revision):
                    raise OSError(_MANUAL[edition])
            if edition == 'pc':
                sent = api.current(matched[0]) and api.post(matched[0].handle, 0x10, 0, 0)  # WM_CLOSE
            else:
                sent = _exit_menu(api, handle, matched[0], deadline)
            if not sent or not api.wait_clean(handle, deadline):
                raise OSError(_MANUAL[edition])
            count += 1
    return count


def retire(edition, timeout=15.0, *, confirm):
    """Return a clean exit count, or None if the user declined the change."""
    if edition not in _FILES or not 0 < timeout <= 120:
        raise ValueError('Invalid legacy handoff')
    if os.name != 'nt':
        return 0
    return _retire(_Windows(), edition, timeout, confirm=confirm)
