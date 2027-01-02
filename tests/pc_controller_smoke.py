"""Offscreen controller checks. No remote desktop, clipboard, native input or network."""
from contextlib import contextmanager
import gc
from pathlib import Path
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from tests import host_home_smoke as test_window
from windows import host_ui, pc_viewer, session_tabs, visuals
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


class NativeDialog(tk.Toplevel):
    """Retain the window manager's normal frame without displaying test content."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.attributes('-alpha', 0.0)
        self.attributes('-toolwindow', True)


@contextmanager
def example(scale=1, *, platform='macos', control=True, login=False, theme='dark', remote=None,
            surface=test_window.PrivateDialog, resume=None):
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
    test_window.invisible(root)
    errors = []
    root.report_callback_exception = lambda _t, e, _tb: errors.append(e)
    root.tk.call('tk', 'scaling', scale * 4 / 3)
    old = visuals.MODE
    visuals.set_mode(theme)
    try:
        with tempfile.TemporaryDirectory() as data, patch.object(tk, 'Toplevel', surface), \
                patch.object(tk.Misc, 'focus_set'), patch.object(tk.Misc, 'winfo_pointerxy', return_value=(0, 0)), \
                patch.object(pc_viewer, 'WindowMessages', return_value=Mock(handles=[], enabled=False)), \
                patch.object(pc_viewer.Viewer, 'poll'):
            titles = {}
            hub = SimpleNamespace(t=host_ui.Theme(root, scale), data=Path(data), window=root, closed=False,
                                  viewers={}, interruptions={}, device_label=titles.get, names=titles,
                                  show=Mock(), switch=Mock(), end_viewer=Mock(), add_session=Mock(),
                                  session_menu=Mock(), viewer_closed=Mock(), dismiss_interruption=Mock(),
                                  show_interruption=Mock())
            hub.viewer_tabs = lambda parent, view: session_tabs.SessionTabs(parent, hub, view)
            peer = Peer(hub.data, '192.0.2.15')
            job = SimpleNamespace(peer=peer, done=threading.Event(), resume=resume)
            titles[peer.address] = 'MacBook Pro' if platform == 'macos' else '设计工作站'
            desk = Desktop(peer)
            desk.pause_supported = True
            capabilities = ['input', 'files-v2', 'clipboard-v1', 'reconfigure', 'h264'] if control else []
            if login:
                capabilities = ['input', 'login-v1']
            desk.receiver = ReceiverFeatures(dict(platform=platform, capabilities=capabilities))
            desk.status.update(remote_cursor=True, fps=60)
            desk.codec = 'H.264'
            v = pc_viewer.Viewer(hub, desk, job, configuration())
            hub.viewers[peer.address] = v
            v.window.deiconify()
            v.frame = 1, remote if remote is not None else Image.new('RGB', (1920, 1080), '#233543'), (864, 452, True)
            stats = dict(desk.metrics(), fps=60, received_bytes=2560000, sent_bytes=128000, media_bytes=2540000,
                         rates=dict(up=1000, down=24000, media=23800, decoded=60, presented=60))
            desk.metrics = lambda: stats
            v.info.set(pc_viewer.session_summary(v.frame[1].size, desk.codec, stats))
            v.window.update()
            v.tab_bar.update_tabs()
            v.window.update()
            try:
                yield v
            finally:
                assert not desk.commands.qsize()
                v.close()
        if errors:
            raise errors[0]
    finally:
        root.destroy()
        visuals.set_mode(old)


def resize(view, width, height, count=1):
    hub = view.hub
    hub.viewers.clear()
    for n in range(1, count):
        address = '192.0.2.' + str(50+n)
        hub.names[address] = ['台式工作站', '书房的电脑', 'Studio', '移动工作站', '开发服务器'][(n-1)%5]
        hub.viewers[address] = SimpleNamespace(closed=False)
    hub.viewers[view.address] = view
    view.window.geometry(f'{width}x{height}+30000+30000')
    view.tab_bar.update_tabs()
    view.window.update()
    view.paint()
    view.window.update()
    assert view.window.attributes('-alpha') == 0
    assert view.window.winfo_rootx() >= 25000
    return height-view.canvas.winfo_height()


def native_check():
    if sys.platform != 'win32':
        return
    box = '810x490+160+120'
    with example(surface=NativeDialog) as v:
        w = v.window
        assert w.attributes('-alpha') == 0 and w.state() == 'zoomed' and not w.attributes('-fullscreen')
        w.state('normal')
        w.geometry(box)
        w.update()
        assert v.reconnect_plan().geometry == box and not v._maximized
        for state in ('normal', 'zoomed'):
            w.state(state)
            w.update()
            for immersive in (False, True):
                v.fullscreen(immersive=immersive)
                w.update()
                assert w.attributes('-fullscreen')
                if immersive:
                    bounds = v.bounds()
                    v.show_chrome()
                    w.update()
                    assert v.toolbar.winfo_ismapped() and bounds == v.bounds()
                    v.hide_chrome()
                v.fullscreen()
                w.update()
                assert not w.attributes('-fullscreen') and w.state() == state
                assert v.reconnect_plan().geometry == box, (state, w.geometry(), v._windowed)
        with patch.object(v.desktop, 'set_foreground'):
            v.set_foreground(False)
            w.withdraw()
            w.update()
            v.set_foreground(True)
            w.deiconify()
            w.update()
        plan = v.reconnect_plan()
        assert w.state() == 'zoomed' and plan.maximized and plan.geometry == box
        w.state('normal')
        w.update()
        assert w.geometry() == box, w.geometry()
    with example(surface=NativeDialog, resume=plan) as v:
        assert v.window.state() == 'zoomed' and not v.full
        v.window.state('normal')
        v.window.update()
        assert v.window.geometry() == box, v.window.geometry()
    print('Native maximize, restore, both fullscreen modes, tab switch and reconnect OK')


def check():
    native_check()
    n = 0
    for scale in (1, 1.25, 1.5):
        for platform, control, login in [('macos', True, False), ('windows', False, False), ('windows', True, True)]:
            with example(scale, platform=platform, control=control, login=login) as v:
                actions = [w for w, name, *_ in v.toolbar.buttons if name in ('文件传输', '快捷操作')]
                v._show_recovery()
                assert all(w.instate(['disabled']) for w in actions)
                if actions and control:
                    actions[0].event_generate('<Enter>')
                    v.window.update()
                    assert '恢复' in v.footer.notice['text']
                    actions[0].event_generate('<Leave>')
                v.clear_recovery()
                assert all(w.instate(['disabled']) == (not control) for w in actions)
                if control and not login:
                    for width in (1280, 1366, 1440, 1920):
                        resize(v, width, 520, count=2)
                        tabs = [t for t in v.tab_bar.winfo_children() if isinstance(t, tk.Frame)]
                        assert len(tabs) == 2, (width, scale)
                        for tab in tabs:
                            assert tab.winfo_x() + tab.winfo_width() <= v.tab_bar.winfo_width()
                            assert all(w.winfo_width() >= w.winfo_reqwidth() for w in tab.winfo_children()
                                       if isinstance(w, tk.Button))
                for theme in ('dark','light'):
                    v.hub.t.change(theme)
                    for width in (480, 520, 600, 719, 790, 850, 974, 1024, 1170, 1290, 1440, 1920):
                        h = 270 if width == 480 else 430
                        used = resize(v, width, h, count=6 if width%3==0 else 1)
                        assert v.tab_bar.master is v.toolbar, 'The session switcher needs its own slot in the command row'
                        assert used <= round(80*scale), (width, scale, used)
                        assert v.tab_bar.winfo_ismapped() and v.footer.winfo_ismapped()
                        assert v.footer.notice.winfo_ismapped() and v.footer.summary.winfo_ismapped()
                        assert v.footer.notice['text'] and v.footer.summary['text']
                        assert v.footer.notice.winfo_width() >= v.footer.notice.winfo_reqwidth()
                        assert v.footer.summary.winfo_width() >= v.footer.summary.winfo_reqwidth()
                        if width >= 1024:
                            assert '60 fps' in v.footer.summary['text']
                        controls = [w for w in v.toolbar.winfo_children() if isinstance(w,(ttk.Button, ttk.Menubutton, tk.Menubutton))]
                        # Classic Tk stipples disabled images even with a supplied muted color.
                        assert not any(isinstance(w, tk.Menubutton) and str(w['state']) == 'disabled' for w in controls)
                        assert all(w.winfo_ismapped() and w.winfo_width() >= w.winfo_reqwidth() for w in controls)
                        assert all(str(w.cget('image')) for w in controls)
                        assert any(str(w['text']).startswith('文件') for w in controls) != login
                        assert any(str(w['text']) in ('快捷操作','操作') for w in controls) == (control and not login)
                        spans = sorted((w.winfo_x(),w.winfo_x()+w.winfo_width()) for w in controls+[v.tab_bar])
                        assert spans[0][0]>=0 and spans[-1][1]<=width and all(a[1]<=b[0] for a,b in zip(spans,spans[1:])), spans
                        bounds = v.bounds()
                        v.diagnostics.set(True)
                        v.window.update()
                        assert v.metrics.winfo_ismapped() and v.metrics.winfo_x() >= 0 and v.metrics.winfo_y() >= 0
                        v.note.set('设备已重新连接，画面已恢复，请点击画面后继续控制。'*3)
                        v.window.update()
                        assert v.bounds() == bounds
                        assert v.note.get() in v.metrics.body.get('1.0', 'end')
                        assert v.metrics.winfo_height() <= v.canvas.winfo_height()
                        assert v.footer.notice.winfo_width() >= v.footer.notice.winfo_reqwidth()
                        v.diagnostics.set(False)
                        v.window.update()
                        v.full_button.event_generate('<Enter>')
                        v.window.update()
                        assert '全屏' in v.footer.notice['text']
                        v.full_button.event_generate('<Leave>')
                        v.window.update()
                        assert '全屏' not in v.footer.notice['text']
                        n+=1
            del v
            gc.collect()
    print(n, 'controller layouts OK')


if __name__ == '__main__':
    check()
