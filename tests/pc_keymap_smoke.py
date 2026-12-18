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
            mac.key(17, 0x1d0000, True)
            mac.edit_keys()
            dialog = mac.key_editor
            if compact:
                dialog.window.geometry('800x620+27000+27000')
            root.update()
            assert not mac.native.enabled
            assert [(e['code'], e['down']) for e in mac.desktop._take_commands()] == [(0x11d, True), (0x11d, False)]
            assert set(dialog.modifiers) == set(km.MODIFIERS)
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
