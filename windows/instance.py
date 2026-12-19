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
            try:
                if action == 0 and on_close() is not False:
                    self.active = False
                elif action == 1 and on_show() is not False:
                    self.api.signal(self.shown)
            finally:
                if self.active:
                    root.after(100, poll)

        root.after(0, poll)


def _claim(api, mutex, key, restore, approve):
    if api.wait((mutex,), 0) == 0:
        return True
    with api.opened(key + '.shown', 0x100000) as shown:  # SYNCHRONIZE only
        if shown:
            api.wait((shown,), 0)  # Discard any abandoned launch's acknowledgement.
        if shown and restore and api.notify(restore):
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
            if shown and not approve():
                return False
            sent = shown and api.notify(key + '.retire')
            if api.wait((mutex,), _OWNER_MS) is None:
                if sent:
                    api.withdraw(key + '.retire')
                raise OSError('旧版 Handy 尚未退出，请先退出旧版再重试。')
    return True


@contextmanager
def handover(edition, data, version, *, legacy=True, confirm=None, include_pc=False):
    """Serialize launch decisions and keep each profile reserved through cleanup.

    Same build restores the existing UI. A different build must have explicit
    consent before the first exit request. No GUI is started on cancellation.
    """
    if edition not in ('full', 'pc') or not isinstance(version, str) or not version.strip():
        raise ValueError('Invalid Handy GUI identity')
    products = ('full', 'pc') if edition == 'full' and include_pc else (edition,)
    keys = {product: _namespace(product, data) for product in products}
    api = _Windows()
    accepted = False

    def approve():
        nonlocal accepted
        if not accepted:
            accepted = confirm is not None and confirm() is True
        return accepted

    with ExitStack() as lifetime:
        with ExitStack() as negotiation:
            # Lock full first, then the retired independent PC edition. Profiles
            # in other directories and accounts have entirely separate keys.
            for key in keys.values():
                gate = api.mutex(negotiation, key + '.gate')
                if api.wait((gate,), _GATE_MS) is None:
                    raise OSError(_BUSY)
                negotiation.callback(api.release, gate)
            owner = None
            restore = keys[edition] + '.restore.' + _digest(version)
            for product, key in keys.items():
                mutex = api.mutex(lifetime, key + '.owner')
                if not _claim(api, mutex, key, restore if product == edition else None, approve):
                    break
                lifetime.callback(api.release, mutex)
            else:
                # Older releases only have verified native tray/window actions.
                # None means the user declined, while zero means no match.
                if not legacy or all(legacy_handy.retire(p, confirm=approve) is not None for p in products):
                    owner = _Owner(api, lifetime, keys[edition], restore)
        yield owner


def _switch_dialog(root, version, decide):
    """Build the startup prompt before any receiver, tray or auto-connect exists."""
    import tkinter as tk
    from windows import visuals as v
    from windows.host_ui import Theme
    scale = min(1.5, max(1, round(float(root.tk.call('tk', 'scaling')) * .75 * 8) / 8))
    t = Theme(root, scale)
    u = t.u
    root.title('Handy · 切换版本')
    root.configure(bg=v.BASE)
    root.resizable(False, False)
    mark = t.icon('brand', v.BASE, 34)
    root.iconphoto(True, mark)
    body = tk.Frame(root, bg=v.BASE, padx=u(26), pady=u(22))
    body.pack(fill='both', expand=True)
    header = tk.Frame(body, bg=v.BASE)
    header.pack(fill='x')
    tk.Label(header, image=mark, bg=v.BASE, borderwidth=0).pack(side='left')
    t.label(header, '切换 Handy 版本', 20, v.INK, v.BASE, True).pack(side='left', padx=u(11))
    t.label(body, '即将打开  ·  Windows ' + version, 14, v.ACCENT, v.BASE, True).pack(
        anchor='w', pady=(u(20), u(8)))
    t.label(body, '另一个版本正在运行，退出后将自动打开新版。\n'
            '连接和文件传输会中断，请先保存工作。', 14, v.TEXT, v.BASE, wraplength=u(400)).pack(anchor='w')
    buttons = tk.Frame(body, bg=v.BASE)
    buttons.pack(fill='x', pady=(u(23), 0))
    switch = t.button(buttons, '关闭旧版并打开新版', lambda: decide(True), 'Primary.TButton', default='active')
    switch.pack(side='right')
    keep = t.button(buttons, '保留旧版', lambda: decide(False), 'Outline.TButton')
    keep.pack(side='right', padx=(0, u(10)))
    root.protocol('WM_DELETE_WINDOW', lambda: decide(False))
    root.bind('<Escape>', lambda event: decide(False))
    root.bind('<Return>', lambda event: decide(event.widget is not keep))
    return switch, keep


def confirm_switch(data, version):
    import tkinter as tk
    from windows import visuals
    old_mode, accepted = visuals.MODE, False
    root = None

    def decide(value):
        nonlocal accepted
        accepted = value
        root.quit()

    try:
        root = tk.Tk()
        root.withdraw()
        visuals.set_mode(visuals.Preferences(data).mode)
        switch, _ = _switch_dialog(root, version, decide)
        root.update_idletasks()
        root.tk.call('tk::PlaceWindow', root, 'center')
        root.deiconify()
        root.lift()
        switch.focus_set()
        root.mainloop()
    except (OSError, tk.TclError) as exc:
        raise OSError('无法显示版本切换提示，已保留正在运行的 Handy。') from exc
    finally:
        visuals.set_mode(old_mode)
        if root is not None:
            root.destroy()
    return accepted


def launch(edition, data, version, start, *, legacy=True):
    """Check every Windows GUI, including a development build using the same data."""
    import sys
    from tkinter import messagebox

    if os.name != 'nt':
        return start(None)
    expected = EXECUTABLE if edition == 'full' else 'HandyPC.exe'
    migrate = legacy and getattr(sys, 'frozen', False) and Path(sys.executable).name.casefold() == expected.casefold()
    with ExitStack() as running:
        try:
            owner = running.enter_context(handover(
                edition, data, version, legacy=migrate, include_pc=legacy and edition == 'full',
                confirm=lambda: confirm_switch(data, version)))
        except OSError as exc:
            messagebox.showerror('Handy 暂时无法启动', str(exc))
            return
        if owner is not None:
            return start(owner)


def watch(owner, root, app):
    if owner is None:
        return

    def show():
        if app.closing or app.closed:
            return False
        root.deiconify()
        root.lift()
        return True

    def retire():
        if not app.closing and not app.closed:
            app.close()
        # Companion.stop can fail asynchronously. Keep listening until
        # mainloop actually exits, so the user can fix the cause and retry.
        return False

    owner.watch(root, retire, show)
