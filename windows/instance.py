"""Cooperative Windows GUI handover. No network or persistent lock files."""

from contextlib import ExitStack, contextmanager
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path

from windows import EXECUTABLE, legacy_handy
from windows.office_display import _user_identity


_ACCESS = '无法联系当前的 Handy，请用同一 Windows 账户和相同权限重试。'
_BUSY = 'Handy 正在启动或退出，请稍后重试。'
_OWNER_MS = 15_000
_GATE_MS = 35_000  # Also allow for a one-time migration from older releases.


def _digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _namespace(edition, data):
    # Local\ limits the kernel objects to this logon session. Keep the SID and
    # canonical profile path out of object names and separate the two products.
    try:
        directory = os.path.normcase(Path(data).resolve())
        sid = _user_identity()
    except (OSError, RuntimeError) as exc:
        raise OSError('无法确认 Handy 的运行账户或设置目录。') from exc
    return 'Local\\Handy.GUI.' + _digest('\0'.join((sid, edition, directory)))


class _Windows:
    def __init__(self):
        kernel = c.WinDLL('kernel32', use_last_error=True)

        def bind(name, result, *params):
            function = getattr(kernel, name)
            function.argtypes, function.restype = params, result
            return function

        self._mutex = bind('CreateMutexW', w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
        self._event = bind('CreateEventW', w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
        self._open = bind('OpenEventW', w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
        self._signal = bind('SetEvent', w.BOOL, w.HANDLE)
        self._wait = bind('WaitForMultipleObjects', w.DWORD, w.DWORD, c.POINTER(w.HANDLE), w.BOOL, w.DWORD)
        self.release = bind('ReleaseMutex', w.BOOL, w.HANDLE)
        self.close = bind('CloseHandle', w.BOOL, w.HANDLE)

    def _keep(self, stack, handle):
        if not handle:
            raise OSError(_ACCESS)
        stack.callback(self.close, handle)
        return handle

    def mutex(self, stack, name):
        return self._keep(stack, self._mutex(None, False, name))

    def event(self, stack, name):
        # Auto-reset, initially clear, noninheritable. A previous owner must
        # have closed all its events before we can create the next generation.
        c.set_last_error(0)
        handle = self._event(None, False, False, name)
        if handle and c.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            self.close(handle)
            raise OSError(_BUSY)
        return self._keep(stack, handle)

    @contextmanager
    def opened(self, name, access):
        handle = self._open(access, False, name)
        if not handle and c.get_last_error() != 2:  # ERROR_FILE_NOT_FOUND
            raise OSError(_ACCESS)
        try:
            yield handle
        finally:
            if handle:
                self.close(handle)

    def signal(self, handle):
        if not self._signal(handle):
            raise OSError(_ACCESS)

    def notify(self, name):
        with self.opened(name, 2) as handle:  # EVENT_MODIFY_STATE only
            if not handle:
                return False
            self.signal(handle)
            return True

    def withdraw(self, name):
        # While the gate is held only our request can be outstanding. Don't
        # let a stalled GUI act on it much later, after this launch timed out.
        with self.opened(name, 0x100000) as handle:  # SYNCHRONIZE only
            if handle:
                self.wait((handle,), 0)

    def wait(self, handles, timeout_ms):
        items = (w.HANDLE * len(handles))(*handles)
        result = self._wait(len(items), items, False, timeout_ms)
        if result == 258:  # WAIT_TIMEOUT
            return None
        if result == 0x80:  # WAIT_ABANDONED_0: we now own the first mutex.
            return 0
        if result < len(items):
            return result
        raise OSError(_ACCESS)


class _Owner:
    def __init__(self, api, lifetime, key, restore):
        self.api = api
        self.shown = api.event(lifetime, key + '.shown')
        self.events = (api.event(lifetime, key + '.retire'), api.event(lifetime, restore))
        self.active = True
        lifetime.callback(setattr, self, 'active', False)

    def watch(self, root, on_close, on_show):
        """Dispatch both operations on the Tk thread, including tray restores."""
        def poll():
            if not self.active:
                return
            action = self.api.wait(self.events, 0)
            if action == 0:
                self.active = False
                on_close()  # The usual asynchronous cleanup owns the main loop.
                return
            try:
                if action == 1 and on_show() is not False:
                    self.api.signal(self.shown)
            finally:
                if self.active:
                    root.after(100, poll)

        root.after(0, poll)


def _claim(api, mutex, key, restore):
    if api.wait((mutex,), 0) == 0:
        return True
    with api.opened(key + '.shown', 0x100000) as shown:  # SYNCHRONIZE only
        if shown:
            api.wait((shown,), 0)  # Discard any abandoned launch's acknowledgement.
        if shown and api.notify(restore):
            # A window that is already closing may release its mutex instead
            # of acknowledging a restore. In that case continue startup.
            result = api.wait((mutex, shown), _OWNER_MS)
            if result == 1:
                return False
            if result is None:
                api.withdraw(restore)
                raise OSError('当前 Handy 窗口没有响应，请稍后重试。')
        else:
            # Another build has no matching restore event. A closing owner
            # may also have already closed its events on the way out.
            sent = shown and api.notify(key + '.retire')
            if api.wait((mutex,), _OWNER_MS) is None:
                if sent:
                    api.withdraw(key + '.retire')
                raise OSError('旧版 Handy 尚未退出，请先退出旧版再重试。')
    return True


@contextmanager
def handover(edition, data, version, *, legacy=True):
    """Hold the owner mutex until the GUI and its cleanup have both finished.

    Call on the main thread before creating Tk or starting any services.
    A second launch of the same build restores the first and yields None.
    """
    if edition not in ('full', 'pc') or not isinstance(version, str) or not version.strip():
        raise ValueError('Invalid Handy GUI identity')
    key = _namespace(edition, data)
    restore = key + '.restore.' + _digest(version)
    api = _Windows()
    with ExitStack() as lifetime:
        # Serialize only launch negotiations. The current owner never needs
        # this gate to respond to a request or to finish cleaning up.
        with ExitStack() as negotiation:
            gate = api.mutex(negotiation, key + '.gate')
            if api.wait((gate,), _GATE_MS) is None:
                raise OSError(_BUSY)
            negotiation.callback(api.release, gate)
            mutex = api.mutex(lifetime, key + '.owner')
            owner = None
            if _claim(api, mutex, key, restore):
                lifetime.callback(api.release, mutex)
                if legacy:
                    legacy_handy.retire(edition)
                # ExitStack closes all events before unlocking the owner.
                owner = _Owner(api, lifetime, key, restore)
        yield owner


def launch(edition, data, version, start, *, legacy=True):
    """Only packaged GUI entry points participate. Tooling runs outside this path."""
    import sys
    from tkinter import messagebox

    if not getattr(sys, 'frozen', False):
        return start(None)
    expected = EXECUTABLE if edition == 'full' else 'HandyPC.exe'
    legacy = legacy and Path(sys.executable).name.casefold() == expected.casefold()
    with ExitStack() as running:
        try:
            owner = running.enter_context(handover(edition, data, version, legacy=legacy))
        except OSError as exc:
            messagebox.showerror('Handy 暂时无法启动', str(exc))
            return
        if owner is not None:
            return start(owner)


def watch(owner, root, app):
    if owner is None:
        return

    def show():
        if app.closing:
            return False
        root.deiconify()
        root.lift()
        return True
    owner.watch(root, app.close, show)
