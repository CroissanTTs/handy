"""Opt-in Windows rendering check. Offscreen, transparent Tk and only fake state.

No registered tray, application data, native input, networking or desktop capture.
Run from the source root with "python -m tests.host_home_smoke".
"""
import ctypes as c
from ctypes import wintypes as wt
from pathlib import Path
import os
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.cache/win-home'


def render(surface, name):
    """Print the private test surface's own client area into an in-memory DIB."""
    assert surface.attributes('-alpha') == 0 and surface.winfo_rootx() >= 25000
    # Tk draws the parent background on its private Win32 wrapper.
    user = c.WinDLL('user32')
    user.GetParent.argtypes = [wt.HWND]
    user.GetParent.restype = wt.HWND
    hwnd = user.GetParent(surface.winfo_id())
    width, height = surface.winfo_width(), surface.winfo_height()
    gdi = c.WinDLL('gdi32')
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, c.POINTER(wt.DWORD)]
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, c.byref(pid))
    assert pid.value == os.getpid()
    gdi.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi.CreateCompatibleDC.restype = wt.HDC
    gdi.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi.SelectObject.restype = wt.HGDIOBJ
    gdi.CreateDIBSection.argtypes = [wt.HDC, c.c_void_p, wt.UINT, c.POINTER(c.c_void_p), wt.HANDLE, wt.DWORD]
    gdi.CreateDIBSection.restype = wt.HBITMAP
    gdi.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi.DeleteDC.argtypes = [wt.HDC]
    user.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    info = (c.c_int32 * 10)(40, width, -height, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    bits = c.c_void_p()
    dc = gdi.CreateCompatibleDC(None)
    bitmap = gdi.CreateDIBSection(dc, info, 0, c.byref(bits), None, 0)
    assert bitmap and bits.value
    previous = gdi.SelectObject(dc, bitmap)
    try:
        assert user.PrintWindow(hwnd, dc, 1)
        gdi.GdiFlush()
        pixels = c.string_at(bits, width * height * 4)
        image = Image.frombytes('RGB', (width, height), pixels, 'raw', 'BGRX')
        OUT.mkdir(exist_ok=True, parents=True)
        image.save(OUT / (name + '.png'))
        assert image.getbbox()
    finally:
        gdi.SelectObject(dc, previous)
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(dc)


def invisible(root):
    root.withdraw()
    root.overrideredirect(True)
    root.attributes('-alpha', 0.0)
    root.geometry('+30000+30000')


class PrivateDialog(tk.Toplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        invisible(self)

    def grab_set(self):
        self.grabbed = True

    def grab_release(self):
        self.grabbed = False


def first_grant(home, root):
    from windows.pc_pairing import Access, WINDOWS_NAME_PREFIX

    all_allowed = Access(control=True, files=True, clipboard=True)
    for device in ('Handy Android v2', 'Handy Apple', WINDOWS_NAME_PREFIX + 'W' * 47):
        dialog = PrivateDialog(root)
        try:
            form = home.approval(dialog, dict(
                name=device, address='192.0.2.22', check='0000 0000 0000', previous_access=None
            ), lambda _: None)
            dialog.deiconify()
            root.update()
            assert form.access() == all_allowed and form.file_mode() == 'write'
            assert form.allow_visit and not form.temporary.get()
            def bounds():
                root.update()
                assert form.confirm.winfo_ismapped()
                return (dialog.winfo_width(), dialog.winfo_height(), form.confirm.winfo_rootx(),
                        form.confirm.winfo_rooty())
            initial = bounds()
            for index, mode in enumerate(('write', 'read', 'transfer')):
                form.scope.current(index)
                form.changed()
                assert bounds() == initial, (initial, bounds(), mode)
                assert form.file_mode() == mode and form.scope.winfo_ismapped()
            form.temporary.set(True)
            form.changed()
            assert bounds() == initial, (initial, bounds(), 'temporary')
            assert form.access() == Access(control=True) and not form.scope.winfo_ismapped()
            assert form.confirm['text'] == '仅允许本次'
            form.temporary.set(False)
            form.changed()
            assert form.access() == all_allowed and form.file_mode() == 'transfer'
            form.view_only()
            assert bounds() == initial, (initial, bounds(), 'view only')
            assert form.access() == Access() and not form.scope.winfo_ismapped()
        finally:
            dialog.destroy()


def approvals(app, name):
    from windows.pc_pairing import Access
    pc = dict(id='pc-example', name='设计室 Mac', address='192.0.2.22',
              expires=time.time()+90, check='3A1B 18A6 C023')
    legacy = dict(id='old', name='旧版或无效请求（只能拒绝）', legacy=True)
    phone = dict(id='mobile', name='演示手机', address='192.0.2.25', expires=time.time()+90)
    root = app.root
    with patch.object(tk, 'Toplevel', PrivateDialog), patch.object(root, 'after_cancel'), \
            patch.object(app, 'on_tray_action'), patch.object(app, 'allow_request') as allow, \
            patch.object(app, 'reject_request') as reject, patch.object(tk.Misc, 'focus_set'):
        first_grant(app.home, root)
        app.home.select(0)
        app.seen_requests.update([pc['id'], phone['id']])
        app.update_requests([legacy, pc, phone])
        root.update()
        assert app.allow_button.instate(['disabled']) and not app.reject_button.instate(['disabled'])
        assert app.home.review.winfo_ismapped() and not app.home.empty.winfo_ismapped()
        app.requests.current(1)
        app.home.request_state()
        app.update_requests([pc, phone])
        root.update()
        assert app.requests.current() == 0 and not app.allow_button.instate(['disabled'])
        assert app.allow_button.winfo_width() == app.allow_button.winfo_reqwidth()
        if name == 'home':
            render(root, 'home-request')
        app.allow_button.invoke()
        window = app.approval_window
        assert app.pc_access.access() == Access() and window.grabbed and app.approval_prompt
        window.deiconify()
        root.update()
        assert window.winfo_height() <= 580 and window.winfo_width() <= 760
        if name == 'home':
            render(window, 'approval')
        allow.assert_not_called()
        app.respond_to_request(pc['id'], True)
        allow.assert_called_once_with(pc['id'], access=Access())
        assert not window.grabbed and not app.approval_prompt
        app.update_requests([phone])
        app.pair()
        window = app.approval_window
        window.deiconify()
        root.update()
        assert not app.pc_access and window.grabbed
        if name == 'home':
            render(window, 'approval-phone')
        window.tk.call(window.protocol('WM_DELETE_WINDOW'))
        reject.assert_called_once_with(phone['id'])
        assert not window.grabbed and not app.approval_prompt


def check(scale, width, height, name):
    from windows import host
    from tests.test_login_item import Registry
    login = host.LoginItem(Registry(), r'C:\Program Files\Handy\Handy.exe')
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
    invisible(root)
    errors = []
    root.report_callback_exception = lambda _t, error, _tb: errors.append(error)
    root.tk.call('tk', 'scaling', scale * 4 / 3)
    try:
        with tempfile.TemporaryDirectory(dir=OUT) as directory, \
                patch.object(host, 'local_addresses', return_value=['192.0.2.12', '192.0.2.30']), \
                patch.object(host, 'TrayIcon'), patch.object(host.network_access, 'packaged', return_value=True), \
                patch.object(host.LoginItem, 'installed', return_value=login), \
                patch.object(host.network_access, 'NetworkAccess'), \
                patch.object(root, 'after', return_value='suppressed'), \
                patch.object(root, 'winfo_screenwidth', return_value=1920), \
                patch.object(root, 'winfo_screenheight', return_value=1080), \
                patch.object(host.ssl, 'PEM_cert_to_DER_cert', return_value=b'synthetic certificate'):
            data = Path(directory)
            (data / 'credentials').mkdir()
            (data / 'credentials/cert.pem').write_text('synthetic only')
            grants = Mock(unavailable=False)
            grants.reviewing.is_set.return_value = grants.pending_revoke.return_value = False
            grants.summary.return_value = []
            runtime = SimpleNamespace(data=data, file_grants=grants, clipboard_grants=None,
                                      clipboard_receiver=None, connection_timeout_ms=10000,
                                      stream_mode='desktop', office=None, client=object(),
                                      process=SimpleNamespace(poll=lambda: None))
            host.network_access.NetworkAccess.return_value.auto_receive.return_value = True
            host.network_access.NetworkAccess.return_value.paused.return_value = True
            app = host.Companion(root, runtime)
            assert root.handy_theme is app.home.theme
            assert app.home.current == 'devices'
            app.home.select_page('share')
            app.status.set(app.READY_HINT)
            app.update_files()
            root.geometry(f'{width}x{height}+30000+30000')
            assert root.attributes('-alpha') == 0
            root.deiconify()

            def snapshot(suffix=''):
                root.update()
                assert not errors, errors
                frame = app.home
                print(name+suffix, root.winfo_geometry(), frame.canvas.winfo_height(), frame.content.winfo_reqheight())
                render(root, name+suffix)

            snapshot()
            assert app.qr_image and not app.home.review.winfo_ismapped()
            assert app.home.canvas.winfo_height() >= app.home.content.winfo_reqheight()
            assert app.home.copy.winfo_width() == app.home.copy.winfo_reqwidth()
            assert not app.home.regenerate.winfo_ismapped()
            app.home.toggle_qr()
            root.update()
            assert app.home.regenerate.winfo_ismapped()
            assert app.home.regenerate.winfo_width() == app.home.regenerate.winfo_reqwidth()
            app.home.toggle_qr()
            if name == 'home':
                runtime.process = runtime.client = None
                app.clear_qr('接收端就绪后显示二维码')
                app.home.sync()
                app.auto_start()
                assert '开始接收' in str(app.home.toggle['text']) and app.home.refresh.instate(['disabled'])
                snapshot('-start')
                with patch.object(tk, 'Toplevel', PrivateDialog), patch.object(tk.Misc, 'focus_set'):
                    app.network_options()
                    dialog, = [child for child in root.winfo_children() if isinstance(child, PrivateDialog)]
                    dialog.deiconify()
                    root.update()
                    assert dialog.winfo_height() <= 580 and dialog.winfo_width() <= 760
                    render(dialog, 'network')
                    dialog.tk.call(dialog.protocol('WM_DELETE_WINDOW'))
                    app.network.ensure.assert_not_called()
                    app.network.withdraw.assert_not_called()
                runtime.process = SimpleNamespace(poll=lambda: None)
                runtime.client = object()
                app.status.set(app.READY_HINT)
                app.update_qr()
                app.home.sync()
            app.home.tabs[1].invoke()
            snapshot('-devices')
            assert app.home.canvas.winfo_height() >= app.home.content.winfo_reqheight()
            app.home.tabs[2].invoke()
            snapshot('-settings')
            def descendants(parent):
                for widget in parent.winfo_children():
                    yield widget
                    yield from descendants(widget)
            options = {str(w['text']).strip():w for w in descendants(app.home.pages[2]) if 'text' in w.keys()}
            launch = options['未登记']
            assert any('接收已暂停' in title for title in options) and not login.registry.writes
            assert not errors and launch.winfo_width() >= launch.winfo_reqwidth()
            launch.invoke()
            root.update()
            assert login.snapshot()[0] == login.REGISTERED and str(launch['text']).strip() == '已登记'
            launch.invoke()
            assert login.snapshot()[0] == login.OFF
            app.network.ensure.assert_not_called()
            assert app.home.canvas.winfo_height() >= app.home.content.winfo_reqheight()
            approvals(app, name)
            app.update_requests([])
            # Active permissions remain visible on Home, without accepting
            # either kind of request through the notification itself.
            with patch('windows.mobile_sync_ui.summary', return_value=('手机剪贴板 · 待允许', True)), \
                    patch.object(app, 'manage_clipboard') as clipboard:
                app.update_files()
                root.update()
                assert app.home.attention.winfo_ismapped()
                assert '待允许' in app.home.attention['text']
                app.home.attention.invoke()
                clipboard.assert_called_once_with()
            with patch.object(app, 'manage_files') as files:
                grants.pending_revoke.return_value = True
                app.update_files()
                root.update()
                assert '重试' in app.home.attention['text']
                app.home.attention.invoke()
                files.assert_called_once_with()
            grants.pending_revoke.return_value = False
            app.update_files()
            root.update()
            assert not app.home.attention.winfo_ismapped()
            app.address.set('192.0.2.30')
            assert app.qr_source is None and not app.qr_image
            with patch.object(root, 'clipboard_clear') as clear, patch.object(root, 'clipboard_append') as append:
                app.home.copy.invoke()
                clear.assert_called_once_with()
                append.assert_called_once_with('192.0.2.30')
            app.home.regenerate.invoke()
            assert app.qr_source and app.qr_image
            starting = app.desktop_mode.get()
            app.home.saving.invoke()
            assert app.desktop_mode.get() != starting and runtime.stream_mode == 'desktop'
            app.home.show_viewer((None, None, '192.0.2.44'))
            root.update()
            assert app.pc_banner.winfo_ismapped() and '192.0.2.44' in app.pc_banner['text']
            app.home.show_viewer(None)
            app.home.select(2)
            root.geometry('780x540+30000+30000')
            root.update()
            assert not app.pc_banner.winfo_ismapped()
            assert app.home.tabs[2].winfo_width() >= app.home.tabs[2].winfo_reqwidth()
            assert app.home.network.winfo_ismapped()
            app.home.select(0)
            root.update()
            assert app.home.address.get() == '192.0.2.30' and app.qr_image
            assert not errors, errors
    finally:
        root.destroy()


def pc_check(*args):
    from tests.pc_share_window_smoke import check
    check(*args)


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True, parents=True)
    check(1, 960, 710, 'home')
    check(1, 800, 650, 'compact')
    check(1.25, 1200, 888, 'scaled125')
    check(1.5, 800, 650, 'compact150')
    pc_check(1, 960, 710, 'pc')
    pc_check(1.5, 800, 650, 'pc-compact150')
