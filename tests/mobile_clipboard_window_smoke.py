"""Hidden Tk layout and consent checks. No listener, real peer or clipboard."""
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch

from windows import mobile_sync_ui
from windows.host import Companion
from windows.host_runtime import HostRuntime


class Surface(tk.Frame):
    """Simulate a resizable client area inside the withdrawn root."""
    def geometry(self, value):
        width, height = map(int, value.split('x'))
        self.place(x=0, y=0, width=width, height=height)

    def title(self, text):
        pass

    def transient(self, root):
        pass

    def minsize(self, width, height):
        self.minimum = f'{width}x{height}'

    def after(self, ms, action):
        self.poll = action


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def check(root, folder, scale):
    # The Tk scaling factor is private to this hidden Tcl interpreter.
    root.tk.call('tk', 'scaling', scale * 96 / 72)
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=('Segoe UI', 11))
    style.configure('TButton', padding=(14, 9), borderwidth=0)
    runtime = HostRuntime(folder/'unused.exe', folder)
    gate = runtime.clipboard_grants
    phone = SimpleNamespace(fingerprint=lambda _: bytes([3])*32)
    saved = gate.attach(phone, 'ab'*32, '已记住手机')
    assert gate.decide(saved, allow=True, remember=True)
    gate.detach(saved)
    gate.revoke(forget=False)
    with patch.object(tk, 'Toplevel', Surface):
        view = mobile_sync_ui.manage(root, runtime)
    buttons = [item for item in descendants(view) if isinstance(item, ttk.Button)]
    canvas = next(item for item in descendants(view) if isinstance(item, tk.Canvas))
    assert len(buttons) == 5

    def find(text):
        return next(item for item in buttons if item.cget('text') == text)

    def enabled():
        return {item.cget('text') for item in buttons if item.instate(['!disabled'])}

    def inspect(size):
        view.geometry(size)
        root.update_idletasks()
        assert not view.winfo_ismapped() and root.state() == 'withdrawn'
        assert canvas.winfo_height() > 60 and canvas.winfo_width() > 100
        for button in buttons:
            parent = button.master
            x, y = button.winfo_x(), button.winfo_y()
            width, height = button.winfo_width(), button.winfo_height()
            assert x >= 0 and y >= 0
            assert x+width <= parent.winfo_width() and y+height <= parent.winfo_height()
            assert width >= button.winfo_reqwidth(), (scale, size, button.cget('text'), width, button.winfo_reqwidth())
            assert height >= button.winfo_reqheight()
        if size == view.minimum:
            assert canvas.yview()[1] < 1
            canvas.yview_moveto(1)
            assert canvas.yview()[1] == 1
            canvas.yview_moveto(0)

    # Exercise only the host's caption update on a hidden 244px side panel.
    host_button = ttk.Button(root, text='手机剪贴板')
    host_button.place(x=0, y=0, width=244)
    owner = SimpleNamespace(runtime=runtime, closed=False, closing=False, clipboard_button=host_button,
                            grant_button=ttk.Button(root), root=SimpleNamespace(after=lambda *args:None),
                            update_files=lambda:None)
    def check_caption(status):
        root.update_idletasks()
        Companion.update_files(owner)
        root.update_idletasks()
        assert status in host_button.cget('text')
        assert host_button.winfo_reqwidth() <= host_button.winfo_width()

    check_caption('已授权')
    assert enabled() == {'收回所有授权', '完成'}
    inspect('760x530')
    inspect(view.minimum)
    with patch.object(gate, '_save', side_effect=PermissionError()):
        find('收回所有授权').invoke()
    assert gate.pending_revoke() and enabled() == {'重试收回', '完成'}
    check_caption('待收回')
    inspect(view.minimum)
    find('重试收回').invoke()
    assert not gate.granted() and not gate.pending_revoke() and enabled() == {'完成'}
    runtime.office = SimpleNamespace(clipboard_grants=gate)
    stale = gate.attach(phone, 'ab'*32, '同名手机')
    view.poll()
    assert enabled() == {'本次允许', '允许并记住', '拒绝', '完成'}
    check_caption('待允许')
    gate.detach(stale)
    fresh = gate.attach(phone, 'ab'*32, '同名手机')
    find('本次允许').invoke()
    assert not fresh.allowed.is_set()
    view.poll()
    find('本次允许').invoke()
    assert fresh.allowed.is_set() and not gate.remembered()
    check_caption('同步中')
    assert enabled() == {'允许并记住', '停止同步', '收回所有授权', '完成'}
    inspect('720x470')
    find('允许并记住').invoke()
    assert gate.remembered(fresh)
    assert enabled() == {'停止同步', '收回所有授权', '完成'}
    gate.detach(fresh)
    pending = gate.attach(phone, 'cd'*32, '另一台手机')
    view.poll()
    runtime.request_stop()
    find('允许并记住').invoke()  # stop requested before the worker has shut down
    assert not pending.allowed.is_set()
    assert enabled() == {'收回所有授权', '完成'}
    runtime.office = None
    view.poll()
    find('收回所有授权').invoke()
    assert not gate.granted() and pending.denied.is_set()
    assert not HostRuntime(folder/'unused.exe', folder).clipboard_grants.remembered()
    owner.grant_button.destroy()
    host_button.destroy()
    view.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    root.withdraw()
    try:
        with tempfile.TemporaryDirectory() as folder:
            for scale in (1, 1.25, 1.5, 1.75, 2):
                check(root, Path(folder), scale)
                print(f'Hidden clipboard controls at {scale:.0%} passed')
    finally:
        root.destroy()
