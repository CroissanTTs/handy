"""Windows DWM smoke test using hidden Tk windows and generated pixels only."""
import ctypes as c
from pathlib import Path
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from tests.test_pc_multi_windows import MAC, WIN
from tests.test_pc_viewer_pause import STATE
from windows import host_ui, pc_pairing, pc_picture, pc_viewer, visuals, window_caption
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration
from windows.picture_editor import PictureEditor


class HiddenWindow(tk.Toplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.withdraw()


def viewer(hub, control):
    peer = Peer(hub.data, MAC)
    peer.fingerprint = 'b' * 64
    job = SimpleNamespace(peer=peer, done=threading.Event(), error=None, resume=None)
    desk = Desktop(peer, ack_on_paint=True, device_hints=True)
    config = configuration()
    config['input'] = control
    desk.prepare_picture(config.copy())
    assert desk.picture is not None
    capabilities = ['display-pause-v1'] + (['input'] if control else [])
    desk.receiver = ReceiverFeatures(dict(platform='macos', capabilities=capabilities))
    desk.pause_supported = True
    desk._display_state(STATE)
    view = pc_viewer.Viewer(hub, desk, job, config)
    view.window.after_cancel(view.timer)
    hub.viewers[MAC] = view
    view.cursor = Mock()
    view.bounds = lambda: (192, 108)
    window_caption.native_bar(view.window)
    return view


def paint(view, number, color):
    desk = view.desktop
    image = Image.new('RGB', (192, 108), color)
    desk._pending[number] = (desk._started, 0)
    desk.frames.put_nowait((number, image, (0, 0, False)))
    view.paint()
    view.window.update_idletasks()
    assert view.frame[0] == number and view.photo and view.rendered is image
    assert view._last_presented is view._still is None
    assert view.window.state() == 'withdrawn'


def toggle(view):
    menu = view.picture_menu
    for i in range(menu.index('end') + 1):
        if menu.type(i) == 'checkbutton' and 'Alt+Tab' in menu.entrycget(i, 'label'):
            menu.invoke(i)
            return
    raise AssertionError('Missing task switcher choice')


def check(root, data, writes):
    ancestor, _, _ = window_caption._functions()

    def wrapper(view):
        hwnd = ancestor(view.window.winfo_id(), 2)
        assert hwnd
        return hwnd

    def verify(view, private):
        hwnd = wrapper(view)
        assert writes[-2:] == [(hwnd, 7, private, 0), (hwnd, 11, private, 0)]
        assert view.window._handy_private_preview is private

    hub = SimpleNamespace(data=data, window=root, viewers={}, closed=False, viewer_closed=Mock(),
                          show=Mock(), release_others=Mock())
    pin = 'b' * 64
    pc_pairing.write_map(data/'pc-peers.json', {MAC: pin, WIN: 'a' * 64})
    view = viewer(hub, True)
    verify(view, True)
    paint(view, 1, '#ab4252')
    verify(view, False)
    count = len(writes)
    view.canvas_focus_out()
    paint(view, 2, '#006644')
    assert len(writes) == count
    verify(view, False)
    toggle(view)
    verify(view, True)
    assert not pc_picture.select(data, MAC, pin).value.task_preview
    assert pc_picture.select(data, WIN, 'a' * 64).value.task_preview
    view.close()
    assert view.frame is view.photo is None

    view = viewer(hub, False)
    paint(view, 1, '#003344')
    verify(view, True)
    assert not view.preview_option.get()
    toggle(view)
    verify(view, False)
    assert pc_picture.select(data, MAC, pin).value.task_preview
    view.desktop._received_source = True
    view.desktop._display_state(STATE)
    view.wait_for_display()
    verify(view, True)
    assert view.photo is view.rendered is view.frame is None
    paint(view, 2, '#993388')
    verify(view, False)
    hwnd = wrapper(view)
    view.close()
    assert writes[-2:] == [(hwnd, 7, 1, 0), (hwnd, 11, 1, 0)]

    editor = PictureEditor(root, root.handy_theme, data, pc_picture.select(data, MAC, pin),
                           '合成 Mac', lambda: None)
    root.update_idletasks()
    assert editor.preview.current() == 0 and editor.window.state() == 'withdrawn'
    editor.preview.current(1)
    editor.save()
    assert not pc_picture.select(data, MAC, pin).value.task_preview
    view = viewer(hub, True)
    paint(view, 1, '#555588')
    verify(view, True)
    view.close()


def main():
    ancestor, setter, parameters = window_caption._functions()
    writes = []

    def record(hwnd, key, value, size):
        result = setter(hwnd, key, value, size)
        if key in (7, 11):
            writes.append((hwnd, key, c.cast(value, c.POINTER(c.c_uint32))[0], result))
        return result

    functions = (ancestor, record, parameters)
    # No keyboard hooks, activation, screen capture or network connection.
    with (patch.object(window_caption, '_functions', return_value=functions),
          patch.object(tk, 'Toplevel', HiddenWindow),
          patch.object(pc_viewer, 'WindowMessages', side_effect=lambda *args: Mock(handles=[], enabled=False))):
        for mode in ('dark', 'light'):
            for scale in (1., 1.5, 2.):
                with tempfile.TemporaryDirectory() as folder:
                    root = tk.Tk()
                    root.withdraw()
                    try:
                        errors = []
                        root.report_callback_exception = lambda kind, value, tb: errors.append(value)
                        visuals.set_mode(mode)
                        root.handy_theme = host_ui.Theme(root, scale)
                        window_caption.watch_captions(root)
                        check(root, Path(folder), writes)
                        assert not errors, errors
                        print(mode, scale, 'preview, identity and teardown passed')
                    finally:
                        root.destroy()
    assert all(result == 0 for _, _, _, result in writes)
    print('DWM policy writes, HRESULT S_OK:', len(writes))


if __name__ == '__main__':
    main()
