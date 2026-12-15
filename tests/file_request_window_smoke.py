"""Run explicitly on Windows. Hidden Tk only, without any incoming file prompts.

No Companion or HostRuntime initialization, listener, tray, discovery, clipboard,
native picker, device identity, input injection, disk enumeration or filesystem fixture.
"""
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from windows import host


class Hidden(tk.Toplevel):
    """Withdraw before Tk can process its first map request."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.withdraw()
        self.escape = None

    def bind(self, sequence=None, func=None, add=None):
        if sequence == '<Escape>' and func is not None:
            self.escape = func
        return super().bind(sequence, func, add)

    def deiconify(self):
        raise AssertionError('the smoke window must remain withdrawn')


class LocalUI:
    """Replace both Tcl commands in this private interpreter, including global grabs."""
    def __init__(self, root):
        self.owner = self.focused = ''
        root.tk.createcommand('grab', self.grab)
        root.tk.createcommand('focus', self.focus)
        self.pending = {}
        self.serial = 0

    def grab(self, command, *args):
        if command == 'current':
            return self.owner
        assert len(args) == 1 and args[0].startswith('.'), 'native/global grab forbidden'
        if command == 'set':
            assert not self.owner
            self.owner = args[0]
        else:
            assert command == 'release' and self.owner == args[0]
            self.owner = self.focused = ''
        return ''

    def focus(self, *args):
        if not args or args[0] in ('-displayof', '-lastfor'):
            return self.focused
        assert len(args) == 1 and args[0].startswith('.'), 'forced system focus forbidden'
        self.focused = args[0]
        return ''

    def after(self, delay, callback, *args):
        self.serial += 1
        token = f'after#{self.serial}'
        self.pending[token] = delay, callback, args
        return token

    def cancel(self, token):
        self.pending.pop(token, None)


def widgets(parent, kind):
    for widget in parent.winfo_children():
        if isinstance(widget, kind):
            yield widget
        yield from widgets(widget, kind)


def companion(root):
    # Deliberately omit all startup code, callbacks and native services.
    app = host.Companion.__new__(host.Companion)
    app.root = root
    grants = Mock()
    grants.pending_revoke.return_value = False
    grants.unavailable = False
    app.runtime = SimpleNamespace(office=None, file_grants=grants, clipboard_grants=None, clipboard_receiver=None)
    app.closed = app.closing = app.approval_prompt = False
    app.on_tray_action = Mock()
    app.show_approval_prompt = Mock()
    app.requests = ttk.Combobox(root)
    app.allow_button, app.reject_button = ttk.Button(root), ttk.Button(root)
    app.grant_button, app.clipboard_button = ttk.Button(root), ttk.Button(root)
    app.pending, app.seen_requests = [], set()
    app.selection, app.request_summary = tk.StringVar(root), tk.StringVar(root)
    return app


def text(window):
    return '\n'.join(label['text'] for label in widgets(window, tk.Label))


def check_caption(app):
    assert not hasattr(app, 'poll_disk_requests')
    grants = app.runtime.file_grants
    for count in (0, 2, 1, 0):
        grants.summary.return_value = [('模拟设备', False, 30)] * count
        app.update_files()
        assert app.grant_button['text'] == (f'文件访问 · {count}' if count else '文件访问')
        assert str(app.grant_button['style']) == ('Accent.TButton' if count else 'TButton')
    grants.unavailable = True
    app.update_files()
    assert '检查' in str(app.grant_button['text'])
    grants.unavailable = False
    grants.pending_revoke.return_value = True
    app.update_files()
    assert '重试' in str(app.grant_button['text'])
    app.on_tray_action.assert_not_called()


def check_network_options(app, ui):
    # Use the real dialog, no executable, shell, rules, sockets or OS grants.
    app.status = tk.StringVar(app.root)
    app.start, app.withdraw_network = Mock(), Mock()
    app.runtime.process = SimpleNamespace(poll=lambda: None)
    app.working = False
    app.network_options()
    assert '请先' in app.status.get() and not list(widgets(app.root, Hidden))
    app.runtime.process = None
    app.working = True
    app.network_options()
    assert '请先完成' in app.status.get() and not list(widgets(app.root, Hidden))
    app.working = False
    for choice in ('返回', 'escape', 'close', '检查授权并启动接收', '仅本次使用已有规则', '撤销本目录的接收规则'):
        app.network_options()
        window, = widgets(app.root, Hidden)
        buttons = {str(b['text']):b for b in widgets(window, ttk.Button)}
        assert len(buttons) == 4 and window.state() == 'withdrawn' and ui.owner == str(window)
        assert 'HandyNetwork' in text(window) and '不开放管理端口' in text(window)
        if choice == 'escape':
            window.escape(None)
        elif choice == 'close':
            window.tk.call(window.protocol('WM_DELETE_WINDOW'))
        else:
            buttons[choice].invoke()
        assert not window.winfo_exists() and not ui.owner
        if choice == '检查授权并启动接收':
            app.start.assert_called_once_with()
        elif choice == '仅本次使用已有规则':
            app.start.assert_called_once_with(existing=True)
        else:
            app.start.assert_not_called()
        assert app.withdraw_network.call_count == int(choice == '撤销本目录的接收规则')
        app.start.reset_mock()
        app.withdraw_network.reset_mock()


def main():
    # Tk normally probes the user's home for .Tk.py and .Tk.tcl at startup.
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda _, error, __: errors.append(error)
    try:
        ui = LocalUI(root)
        with patch.object(tk, 'Toplevel', Hidden), patch.object(tk.Misc, 'after', ui.after), \
                patch.object(tk.Misc, 'after_cancel', ui.cancel):
            app = companion(root)
            check_caption(app)
            check_network_options(app, ui)
            assert root.state() == 'withdrawn' and not list(widgets(root, Hidden))
            assert not ui.owner and not errors, errors
    finally:
        root.destroy()
    print('Hidden local access indicator, no remote prompts, offline revoke warning and network options OK')


if __name__ == '__main__':
    main()
