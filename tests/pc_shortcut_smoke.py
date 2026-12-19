"""Run explicitly on an isolated Windows test desktop with synthetic shortcuts."""
from pathlib import Path
import tempfile
import threading
import tkinter as tk
from unittest.mock import patch

from windows import pc_keymap as km, visuals
from windows.host_ui import Theme
from windows.pc_combo import Favorites


def hidden(window):
    window.attributes('-alpha', 0)
    window.geometry('+27000+27000')
    window.deiconify()
    window.update()


def select(window, code):
    area = window.keyboard
    left, top, right, bottom = area.bounds[code]
    x, y = (left+right)//2, (top+bottom)//2
    area.event_generate('<ButtonPress-1>', x=x, y=y)
    area.event_generate('<ButtonRelease-1>', x=x, y=y)
    window.window.update()


def run(scale=1, render=lambda *_: None):
    from windows.pc_keyboard import ShortcutDialog
    visuals.set_mode('dark')
    with patch.object(tk.Tk, 'readprofile', lambda *_: None), tempfile.TemporaryDirectory() as temp:
        book = Favorites(Path(temp))
        root = tk.Tk()
        try:
            hidden(root)
            theme = Theme(root, scale)
            calls = []

            def save(name, arg):
                calls.append((name, arg))
                book.bind_shortcut(book.read(), None, name, arg)

            d = ShortcutDialog(root, 'windows', save, switchable=True)
            hidden(d.window)
            assert not d.selected and d.save_button.instate(['disabled'])
            d.name.insert(0, '命令面板')
            for code in (km.LEFT_CTRL, km.LEFT_SHIFT, 0x119):
                select(d, code)
            assert not calls and d.selected == (km.LEFT_CTRL, km.LEFT_SHIFT, 0x119)
            assert d.save_button.instate(['!disabled'])
            render(d.window, 'keyboard-win')
            normal = d.window.geometry().split('+')[0]
            d.window.geometry('%dx%d' % d.window.minsize())
            d.window.update()
            assert len(d.keyboard.bounds) == 104
            for x,y,r,b in d.keyboard.bounds.values():
                assert 0 <= x < r <= d.keyboard.winfo_width()
                assert 0 <= y < b <= d.keyboard.winfo_height()
            render(d.window,'keyboard-small')
            d.window.geometry(normal)
            d.window.update()
            select(d, 0x119)
            select(d, 0x11f)
            d.clear_button.invoke()
            assert not d.selected
            d.switch('macos')
            d.window.update()
            assert len(d.keyboard.bounds) == 104
            for code in km.key_names('macos'):
                select(d, code)
                assert d.selected == (code,), code
                d.clear_button.invoke()
                assert not d.selected
            select(d, km.RIGHT_ALT)
            select(d, 0x14e)
            assert d.selected == (km.RIGHT_ALT, 0x14e)
            render(d.window, 'keyboard-numplus')
            d.clear_button.invoke()
            d.name.delete(0, 'end')
            d.name.insert(0, '聚焦搜索')
            select(d, 0x139)
            select(d, km.LEFT_WIN)
            assert d.selected == (km.LEFT_WIN, 0x139) and not calls
            render(d.window, 'keyboard-mac')
            theme.change('light')
            d.window.update()
            render(d.window, 'keyboard-light')
            d.save_button.invoke()
            root.update()
            assert calls == [('聚焦搜索', 'CMD+SPACE')] and book.read()['聚焦搜索'] == '按键 CMD+SPACE'
            d = ShortcutDialog(root, 'macos', save, name='聚焦搜索', argument='CMD+SPACE')
            hidden(d.window)
            assert d.selected == (km.LEFT_WIN, 0x139)
            assert d.window.grab_current() is d.window
            d.window.withdraw()
            root.update()
            assert root.grab_current() is None
            hidden(d.window)
            assert d.window.grab_current() is d.window
            select(d, km.RIGHT_SHIFT)
            d.cancel()
            assert len(calls) == 1
            assert book.read()['聚焦搜索'] == '按键 CMD+SPACE'
        finally:
            root.destroy()


def session(scale=1, render=lambda *_: None):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from windows.pc_actions import open_actions
    from windows.pc_viewer import Viewer
    from windows.pc_desktop import Desktop, ReceiverFeatures
    from windows.pc_client import Peer
    from windows.workspace_pages import ActionsPage
    visuals.set_mode('dark')
    with patch.object(tk.Tk, 'readprofile', lambda *_: None), tempfile.TemporaryDirectory() as temp:
        data = Path(temp)
        root = tk.Tk()
        hidden(root)
        try:
            t = Theme(root, scale)
            page = tk.Frame(root)
            page.pack(fill='both', expand=True)

            def heading(body, title):
                top = tk.Frame(body)
                top.pack(fill='x')
                return top

            home = SimpleNamespace(theme=t, root=root, prefs=SimpleNamespace(path=data/'test'),
                                   _heading=heading)
            home_page = ActionsPage(home, page)
            home_page.refresh()
            d = home_page.edit_key()
            hidden(d.window)
            d.switch('macos')
            d.window.update()
            d.name.insert(0, '聚焦搜索')
            select(d, km.LEFT_WIN)
            select(d, 0x139)
            d.save_button.invoke()
            root.update()
            assert home_page.items['聚焦搜索'] == '按键 CMD+SPACE'
            d = home_page.edit('聚焦搜索')
            assert d.selected == (km.LEFT_WIN, 0x139)
            d.cancel()
            view = Viewer.__new__(Viewer)
            address = '192.0.2.1'
            view.window = root
            view.hub = SimpleNamespace(data=data, window=root, closed=False, viewers={address: view})
            view.address, view.closed, view.interactive = address, False, True
            view.job = SimpleNamespace(peer=Peer(data, address), done=threading.Event())
            view.desktop = Desktop(view.job.peer)
            view.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input']))
            view.engaged = view.resume_wait = view.frame_wait = False
            view.frame = True
            view.native = SimpleNamespace(enabled=False)
            view.keyboard = tk.BooleanVar(root, True)
            view.lost_focus = Mock()
            view.clip_job = None
            with patch('windows.pc_actions.voice_input.available', return_value=False):
                pad = open_actions(view)
            hidden(pad.window)
            pad.window.focus_force()
            root.update()
            assert pad.page == 2 and '聚焦搜索' in pad.buttons
            assert '全选复制' not in pad.buttons
            assert not view.desktop._take_commands()
            assert pad.window.winfo_height() < t.u(445)
            assert pad.buttons['聚焦搜索'].winfo_height() >= t.u(46)
            render(pad.window, 'shortcuts')
            pad.buttons['聚焦搜索'].invoke()
            assert [(e['code'],e['down']) for e in view.desktop._take_commands()] == [
                (91,True),(32,True),(32,False),(91,False)]
            d = pad.edit_key()
            hidden(d.window)
            d.name.insert(0, '切换应用')
            select(d, km.RIGHT_WIN)
            select(d, 0x10f)
            d.save_button.invoke()
            root.update()
            assert '切换应用' in pad.buttons and not view.desktop._take_commands()
            assert '切换应用' in pad.presets
            pad.window.focus_force()
            root.update()
            pad.buttons['切换应用'].invoke()
            assert [e['code'] for e in view.desktop._take_commands()] == [92,9,9,92]
            pad.select_tab(0)
            root.update()
            assert pad.window.winfo_height() >= min(t.u(496), root.winfo_screenheight()-88)
            pad.new()
            before = pad.source.get('1.0','end-1c')
            d = pad.choose_step()
            hidden(d.window)
            select(d, km.RIGHT_CTRL)
            select(d, 0x11f)
            d.save_button.invoke()
            root.update()
            assert pad.source.get('1.0','end-1c') == before + '按键 RCTRL+S'
            assert not view.desktop._take_commands()
            render(pad.window, 'multi')
            book = pad.favorites
            entries = book.read()
            for i in range(48-len(entries)):
                entries = book.change(entries, '组合' + str(i), 'key CTRL+S')
            pad.select_tab(2)
            root.update()
            assert pad.paging.winfo_ismapped() and len(pad.buttons) == 9
            seen = set(pad.buttons)
            while pad.next_group.instate(['!disabled']):
                pad.next_group.invoke()
                root.update()
                assert not seen.intersection(pad.buttons)
                seen.update(pad.buttons)
            assert len(seen) == 46 and not view.desktop._take_commands()
            pad.select_tab(0)
            assert pad.source.get('1.0','end-1c') == '按键 RCTRL+S'
            pad.close()
        finally:
            root.destroy()


def native_arrows(*, keypad=False, alt_escape=False):
    """Send messages only to our isolated synthetic window, never to the OS input queue."""
    import ctypes
    from tests.test_pc_physical_keys import canvas
    from windows.pc_controls import WindowMessages

    send = ctypes.WinDLL('user32').SendMessageW
    send.restype = ctypes.c_ssize_t
    send.argtypes = [ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t]
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
        bridge = None
        try:
            board = tk.Canvas(root)
            board.pack()
            hidden(root)
            view, wire = canvas()
            view.cross_keys = True
            bridge = view.native = WindowMessages(root, lambda *_: None, board, view.key)
            assert not bridge.win_shortcuts and board.winfo_id() in bridge.handles
            bridge.enabled = True
            messages = 0

            def key(vk, scan, down):
                param = (scan << 16) | 1 | (0 if down else 3 << 30)
                send(board.winfo_id(), 0x100 if down else 0x101, vk, param)

            for ctrl, source in ((0x1d,0x11d),(0x11d,0x19d)):
                for vk, scan in ((37,0x4b),(39,0x4d),(38,0x48),(40,0x50)):
                    for start in (scan,scan|0x100):
                        for end in (scan,scan|0x100):
                            key(17,ctrl,True)
                            key(vk,start,True)
                            key(vk,end,False)
                            key(17,ctrl,False)
                            assert wire == [(source,True),(scan|0x180,True),(scan|0x180,False),(source,False)]
                            assert not view.controls.keys
                            messages += len(wire)
                            wire.clear()
            assert messages == 128 and view.events.empty()
            if keypad:
                from tests.test_pc_keyboard_104 import KEYPAD, NAV
                for vk, code, *_ in KEYPAD + [(144, 0x1c5), (13, 0x19c), (13, 0x11c), (191, 0x135)]:
                    scan = (code & 127) | (0x100 if code & 128 else 0)
                    key(vk, scan, True)
                    key(vk, scan, False)
                    assert wire == [(code, True), (code, False)]
                    messages += len(wire)
                    wire.clear()
                for vk, scan, target in NAV:
                    key(vk, scan & 127, True)
                    key(vk, scan & 127, False)
                    assert wire == [(target, True), (target, False)]
                    messages += len(wire)
                    wire.clear()
                assert messages == 188 and not view.controls.keys and view.events.empty()
            if alt_escape:
                # Send native messages only to our private, off-screen HWND.
                # No hook installation or system key injection in this probe.
                view.immersive = view.engaged = True
                for alt, target in ((0x38, 0x138), (0x138, 0x1b8)):
                    for alt_first in (False, True):
                        sequence = [(18, alt, True), (27, 1, True)]
                        ups = [(27, 1, False), (18, alt, False)]
                        sequence += ups[::-1] if alt_first else ups
                        held = False
                        for vk, scan, down in sequence:
                            param = 1 | (scan << 16) | (int(held) << 29) | (0 if down else 3 << 30)
                            send(board.winfo_id(), 0x104 if down else 0x105, vk, param)
                            if vk == 18:
                                held = down
                        assert wire == [(target if key == 18 else 0x101, down) for key, _, down in sequence]
                        assert view.immersive and view.engaged and not view.controls.keys and view.events.empty()
                        messages += len(wire)
                        wire.clear()
            bridge.enabled = False
            return messages
        finally:
            if bridge:
                bridge.close()
            root.destroy()
