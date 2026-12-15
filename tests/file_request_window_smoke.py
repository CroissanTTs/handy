"""Run explicitly on Windows. Hidden Tk only, with an in-memory inbox and manual clock.

No Companion or HostRuntime initialization, listener, tray, discovery, clipboard,
native picker, device identity, input injection, disk enumeration or filesystem fixture.
"""
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from windows import host
from windows.file_requests import Review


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

    def tick(self):
        # Drive just the confirmation window, never the real Tk event loop.
        ready = [key for key, (delay, _, _) in self.pending.items() if delay == 200]
        assert len(ready) == 1, 'stale timer from a closed permission prompt'
        for key in ready:
            _, callback, args = self.pending.pop(key)
            callback(*args)


class SimulatedInbox:
    def __init__(self):
        self.now = 100.
        self.item = None
        self.decisions = []

    def clock(self):
        return self.now

    def post(self, writable=False):
        self.item = Review('Handy 配对  ·  010203040506  ·  模拟设备', writable, self.now + 60)
        return self.item

    def current(self):
        if self.item is not None and self.now < self.item.expires:
            return self.item

    def decide(self, item, decision, seconds):
        if item is not self.current():
            return False
        assert decision in ('read', 'write', 'deny')
        assert decision != 'write' or item.writable
        self.decisions.append((item, decision, seconds))
        self.item = None
        return True


def widgets(parent, kind):
    for widget in parent.winfo_children():
        if isinstance(widget, kind):
            yield widget
        yield from widgets(widget, kind)


def companion(root, inbox):
    # Deliberately omit all startup code, callbacks and native services.
    app = host.Companion.__new__(host.Companion)
    app.root = root
    office = SimpleNamespace(file_requests=inbox, file_grants=Mock())
    app.runtime = SimpleNamespace(office=office, clipboard_grants=None, clipboard_receiver=None)
    app.closed = app.closing = app.approval_prompt = False
    app.disk_prompt = None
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


def prompt(app, item):
    before = app.on_tray_action.call_count
    app.poll_disk_requests()
    window = app.disk_prompt
    assert app.on_tray_action.call_count == before + 1
    app.on_tray_action.assert_called_with('open')
    assert window and window.state() == 'withdrawn' and not window.winfo_viewable()
    assert not app.root.winfo_viewable() and app.root.grab_current() is window
    buttons = {button['text']: button for button in widgets(window, ttk.Button)}
    assert set(buttons) == {'拒绝', '仅允许下载'} | ({'允许上传和下载'} if item.writable else set())
    assert app.root.focus_get() is buttons['拒绝']
    duration, = widgets(window, ttk.Combobox)
    assert duration.instate(['readonly']) and duration.get() == '15 分钟'
    assert tuple(duration['values']) == ('15 分钟', '30 分钟', '60 分钟')
    note = text(window)
    assert item.label in note and '移动盘' in note and '隐藏文件' in note
    assert '60 秒' in note and '键鼠暂停' in note
    assert ('上传' in note) is item.writable
    app.poll_disk_requests()
    assert app.disk_prompt is window and app.on_tray_action.call_count == before + 1
    return window, buttons, duration


def check_decisions(app, inbox, ui):
    for writable, action, choice, index in (
        (False, '仅允许下载', 'read', 0),
        (True, '仅允许下载', 'read', 1),
        (True, '允许上传和下载', 'write', 2),
        (True, '拒绝', 'deny', 0),
        (False, 'close', 'deny', 0),
        (True, 'escape', 'deny', 0),
    ):
        item = inbox.post(writable)
        window, buttons, duration = prompt(app, item)
        duration.current(index)
        if action == 'close':
            window.tk.call(window.protocol('WM_DELETE_WINDOW'))
        elif action == 'escape':
            assert window.bind('<Escape>') and window.escape
            window.escape(None)
        else:
            buttons[action].invoke()
        assert not window.winfo_exists() and app.root.grab_current() is None
        assert not any(delay == 200 for delay, _, _ in ui.pending.values())
        assert inbox.decisions == [(item, choice, (900, 1800, 3600)[index])]
        inbox.decisions.clear()


def check_stale(app, inbox, ui):
    item = inbox.post(True)
    window, _, _ = prompt(app, item)
    inbox.now = item.expires - .1
    ui.tick()
    assert '1 秒' in text(window)
    inbox.now = item.expires
    ui.tick()
    assert not window.winfo_exists() and not inbox.decisions
    assert app.root.grab_current() is None

    old = inbox.post(True)
    window, buttons, _ = prompt(app, old)
    new = inbox.post(True)  # Same name, deadline and requested rights, different connection.
    assert old is not new and old.label == new.label and old.expires == new.expires
    buttons['允许上传和下载'].invoke()
    assert not inbox.decisions and inbox.current() is new
    window, _, _ = prompt(app, new)
    inbox.item = None  # Peer cancelled, receiver stopped or pairing revoked.
    ui.tick()
    assert not window.winfo_exists() and not inbox.decisions and not ui.owner


def check_busy(app, inbox, ui):
    item = inbox.post()
    old = app.disk_prompt
    count = app.on_tray_action.call_count
    app.approval_prompt = True
    app.poll_disk_requests()
    app.approval_prompt = False
    ui.owner = str(app.requests)
    app.poll_disk_requests()
    assert app.disk_prompt is old and app.on_tray_action.call_count == count
    assert ui.owner == str(app.requests) and inbox.current() is item
    ui.owner = str(app.requests) + '.popdown'  # A Tcl child with no Tkinter object.
    app.poll_disk_requests()
    assert app.disk_prompt is old and app.on_tray_action.call_count == count
    ui.owner = ''
    window, buttons, _ = prompt(app, item)
    pairing = [{'id': 'pc-test', 'name': '模拟配对'}]
    app.update_requests(pairing)
    app.show_approval_prompt.assert_not_called()
    assert not app.seen_requests and app.disk_prompt is window
    buttons['拒绝'].invoke()
    app.update_requests(pairing)
    app.show_approval_prompt.assert_called_once_with(pairing[0])
    app.approval_prompt = False
    inbox.decisions.clear()
    inbox.post()
    app.closing = True
    count = app.on_tray_action.call_count
    app.poll_disk_requests()
    assert app.on_tray_action.call_count == count and not inbox.decisions
    app.closing = False
    inbox.item = None


def check_caption(app):
    grants = app.runtime.office.file_grants
    for count in (0, 2, 1, 0):
        grants.summary.return_value = [('模拟设备', False, 30)] * count
        app.update_files()
        assert app.grant_button['text'] == (f'磁盘开放 · {count}' if count else '文件访问')
        assert str(app.grant_button['style']) == ('Accent.TButton' if count else 'TButton')
    app.runtime.office = None
    app.update_files()
    assert app.grant_button['text'] == '文件访问'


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
        inbox = SimulatedInbox()
        with patch.object(tk, 'Toplevel', Hidden), patch.object(tk.Misc, 'after', ui.after), \
                patch.object(tk.Misc, 'after_cancel', ui.cancel):
            app = companion(root, inbox)
            check_decisions(app, inbox, ui)
            check_stale(app, inbox, ui)
            check_busy(app, inbox, ui)
            check_caption(app)
            check_network_options(app, ui)
            assert root.state() == 'withdrawn' and not list(widgets(root, Hidden))
            assert not ui.owner and not errors, errors
    finally:
        root.destroy()
    print('Hidden local disk approval, identity, timing, modality, focus, captions and network options OK')


if __name__ == '__main__':
    main()
