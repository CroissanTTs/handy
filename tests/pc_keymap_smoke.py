"""Explicit Tk test on a private desktop. No live session, input injection or clipboard."""
import ctypes
from pathlib import Path
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from windows import pc_keymap as km
from windows.host_ui import Theme
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration
from windows.pc_viewer import Viewer


def run(scale=1.0, compact=False):
    with patch.object(tk.Tk, 'readprofile', lambda *_: None), tempfile.TemporaryDirectory() as data:
        root = tk.Tk()
        root.withdraw()
        try:
            Theme(root, scale)
            hub = SimpleNamespace(window=root, data=Path(data), viewers={}, closed=False,
                                  release_others=Mock())

            def open_view(platform='macos', control=True, local_only=False):
                address = '192.0.2.' + str(len(hub.viewers)+1)
                peer = Peer(hub.data, address)
                job = SimpleNamespace(peer=peer, done=threading.Event(), error=None)
                desk = Desktop(peer)
                desk.receiver = ReceiverFeatures(dict(platform=platform, capabilities=['input'] if control else []),
                                                 request_control=not local_only)
                desk.frames.put((1, Image.new('RGB', (100, 80)), (12, 12, True)))
                config = configuration()
                if local_only:
                    config['input'] = False
                viewer = Viewer(hub, desk, job, config)
                hub.viewers[address] = viewer
                viewer.window.geometry('800x540+27000+27000')
                viewer.paint()
                root.update()
                return viewer

            mac = open_view()
            assert mac.controls.shortcut_modifier == 91 and not mac.mac_keys.get()
            assert mac.native.root and mac.canvas.winfo_id() in mac.native.handles
            # Deliver ordinary window messages to our synthetic HWND only.
            send = ctypes.WinDLL('user32').SendMessageW
            send.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
            send.restype = ctypes.c_ssize_t
            mac.engaged = mac.native.enabled = True
            for msg in (0x100, 0x101):
                for code in (91, 92):
                    send(mac.canvas.winfo_id(), msg, code, (code | 0x100) << 16)
            assert [(e['code'], e['down']) for e in mac.desktop._take_commands()] == [
                (91, True), (92, True), (91, False), (92, False)]
            for down in (True, False):
                mac.fallback_key(SimpleNamespace(keycode=17, keysym='Control_R'), down)
                mac.fallback_key(SimpleNamespace(keycode=18, keysym='ISO_Level3_Shift'), down)
                send(mac.canvas.winfo_id(), 0x104 if down else 0x105, 164, 0x380000)
            assert [(e['code'], e['down']) for e in mac.desktop._take_commands()] == [
                (code, down) for down in (True, False) for code in (km.RIGHT_CTRL, km.RIGHT_ALT, km.LEFT_ALT)]
            mac.key(17, 0x1d0000, True)
            mac.edit_keys()
            dialog = mac.key_editor
            if compact:
                dialog.window.geometry('800x620+27000+27000')
            root.update()
            assert not mac.native.enabled
            assert [(e['code'], e['down']) for e in mac.desktop._take_commands()] == [(0x11d, True), (0x11d, False)]
            assert set(dialog.modifiers) == set(km.MODIFIERS)
            assert all(dialog.modifiers[src].get() == km.key_names('macos')[src] for src in km.MODIFIERS)
            assert all(part in dialog.note.get() for part in ('Win → ⌘ Command', 'Ctrl → Control', 'Alt → ⌥ Option'))
            assert '左右' in dialog.side_hint.cget('text') and 'Ctrl + Alt + Home' in dialog.escape_hint.cget('text')
            for label in [dialog.hint, dialog.side_hint, dialog.escape_hint]:
                assert label.winfo_ismapped() and label.winfo_width() >= label.winfo_reqwidth(), label
            for item in [*dialog.modifiers.values(), dialog.source, dialog.target, dialog.save_button,
                         dialog.reset_button, dialog.cancel_button, dialog.add_button, dialog.table]:
                x = item.winfo_rootx()-dialog.window.winfo_rootx()
                y = item.winfo_rooty()-dialog.window.winfo_rooty()
                assert item.winfo_ismapped() and x >= 0 and y >= 0, (item, x, y)
                assert x+item.winfo_width() <= dialog.window.winfo_width()+1
                assert y+item.winfo_height() <= dialog.window.winfo_height()+1
                assert item.winfo_height() > 12
            dialog.modifiers[km.RIGHT_CTRL].set('右 ⌘ Command')
            dialog.modifiers[km.RIGHT_SHIFT].set('A')
            dialog.source.set('C')
            dialog.target.set('D')
            dialog.add_button.invoke()
            dialog.save_button.invoke()
            root.update()
            want = {km.RIGHT_CTRL: 92, km.RIGHT_SHIFT: 0x11e, 0x12e: 0x120}
            assert mac.controls.mapping == want and mac.key_editor is None
            assert not mac.desktop._take_commands()
            win = open_view('windows')
            assert not win.controls.mapping and win.controls.shortcut_modifier == 17
            again = open_view()
            assert again.controls.mapping == want
            again.edit_keys()
            again.key_editor.reset_button.invoke()
            again.key_editor.cancel_button.invoke()
            assert again.controls.mapping == want
            again.edit_keys()
            again.key_editor.reset_button.invoke()
            again.key_editor.save_button.invoke()
            assert mac.controls.mapping == again.controls.mapping == km.Layouts(hub.data).read('macos') == {}
            # Save distinct destinations for all four pairs. Opening the editor
            # during a temporary override must still show the saved left Ctrl.
            positions = [0x11e, 0x130, 0x12e, 0x120, 0x112, 0x121, 0x122, 0x123]
            want = dict(zip(km.MODIFIERS, positions))
            mac.edit_keys()
            for source, target in want.items():
                mac.key_editor.modifiers[source].set(km.key_names('macos')[target])
            mac.key_editor.save_button.invoke()
            assert mac.controls.mapping == again.controls.mapping == want
            mac.mac_keys.set(True)
            mac.change_keys()
            mac.edit_keys()
            assert mac.key_editor.modifiers[km.LEFT_CTRL].get() == 'A'
            assert '本次' in mac.key_editor.note.get()
            mac.key_editor.modifiers[km.RIGHT_ALT].set('右 ⌘ Command')
            mac.key_editor.save_button.invoke()
            want[km.RIGHT_ALT] = km.RIGHT_WIN
            assert km.Layouts(hub.data).read('macos') == again.controls.mapping == want
            assert mac.controls.mapping == {**want, km.LEFT_CTRL: km.LEFT_WIN}
            mac.mac_keys.set(False)
            mac.change_keys()
            assert mac.controls.mapping == want and win.controls.mapping == {}
            mac.engaged = mac.native.enabled = True
            for vk, scan, source in [(162, 0x1d, km.LEFT_CTRL), (163, 0x1d, km.RIGHT_CTRL),
                                     (160, 0x2a, km.LEFT_SHIFT), (161, 0x136, km.RIGHT_SHIFT),
                                     (164, 0x38, km.LEFT_ALT), (165, 0x38, km.RIGHT_ALT),
                                     (91, 0x15b, km.LEFT_WIN), (92, 0x15c, km.RIGHT_WIN)]:
                for msg in ((0x104, 0x105) if vk in (164, 165) else (0x100, 0x101)):
                    send(mac.canvas.winfo_id(), msg, vk, scan << 16)
                assert [(e['code'], e['down']) for e in mac.desktop._take_commands()] == [
                    (want[source], True), (want[source], False)]
            # Explicit restore also removes a temporary left Ctrl override,
            # even when the saved layout already uses the default left Ctrl.
            mac.edit_keys()
            mac.key_editor.reset_button.invoke()
            mac.key_editor.save_button.invoke()
            mac.mac_keys.set(True)
            mac.change_keys()
            mac.edit_keys()
            mac.key_editor.reset_button.invoke()
            mac.key_editor.cancel_button.invoke()
            assert mac.mac_keys.get() and mac.controls.mac_shortcuts
            mac.edit_keys()
            mac.key_editor.reset_button.invoke()
            mac.key_editor.save_button.invoke()
            assert not mac.mac_keys.get() and not mac.controls.mapping
            blocked, view = open_view(control=False), open_view(local_only=True)
            for v in (blocked, view):
                v.edit_keys()
                assert v.key_editor is None and not v.native.enabled
                v.key(91, 0x15b0000, True)
                assert not v.desktop._take_commands()
            assert '未授权' in blocked.note.get() and '选择' in view.note.get()
            for v in tuple(hub.viewers.values()):
                v.close()
            root.update()
            print('Keyboard editor, real private HWND messages, release, restore, per-platform layouts, view-only OK', scale)
        finally:
            root.destroy()


if __name__ == '__main__':
    run()
    run(1.25)
    run(1.5, compact=True)
