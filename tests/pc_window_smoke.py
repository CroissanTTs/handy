"""Run explicitly on Windows. Hidden Tk widgets, private messages, synthetic pixels only."""
import ctypes as c
from pathlib import Path
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageTk

from windows import host, pc_ui
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer
from windows.office_delta import TileEncoder
from windows.pc_desktop import Decoder, Desktop, ReceiverFeatures, configuration
from windows.pc_viewer import Viewer


class Hidden(tk.Toplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.withdraw()

    def deiconify(self):
        # Keep picker navigation and switching inside the hidden test surfaces.
        pass


def check_file_grants(app):
    """Exercise the local controls with synthetic, same-name peers and a manual clock."""
    from tkinter import ttk
    from windows import file_grants as grants, file_grants_ui

    clock = [10.]
    devices = [grants.Device(bytes([i])*32, '同名设备') for i in (1, 2)]
    leases = {device.cert: SimpleNamespace(public=device.cert, access=SimpleNamespace(files=True),
                                           check=lambda **kwargs: None) for device in devices}
    book = grants.FileGrants(lambda: clock[0])
    receiver = SimpleNamespace(file_grants=book, pc_pairs=SimpleNamespace(lease=leases.__getitem__))
    runtime = SimpleNamespace(office=receiver)
    timers = []

    def widgets(parent):
        for child in parent.winfo_children():
            yield child
            yield from widgets(child)

    with patch.object(file_grants_ui, 'paired_devices', return_value=devices), \
            patch.object(Hidden, 'after', lambda self, ms, callback: timers.append(callback)):
        with patch.object(app, 'runtime', runtime):
            app.manage_files()
        window = app.grants_window
        assert window.state() == 'withdrawn'
        controls = list(widgets(window))
        buttons = {item['text']: item for item in controls if isinstance(item, ttk.Button)}
        picker, = [item for item in controls if isinstance(item, ttk.Combobox) and not item.get()]
        defaults = {item.get() for item in controls if isinstance(item, ttk.Combobox)}
        assert defaults == {'', '本机磁盘 · 只读', '15 分钟'}
        active, = [item for item in controls if isinstance(item, ttk.Treeview)]
        remove = buttons['收回所选']
        assert remove.instate(['disabled']) and buttons['全部收回'].instate(['disabled'])
        for index in range(2):
            picker.current(index)
            buttons['临时开放'].invoke()
        assert book.summary() == [(device.label, False, 900) for device in devices]
        first, second = active.get_children()
        active.selection_set(first)
        window.update()
        assert not remove.instate(['disabled'])
        clock[0] += 1
        timers.pop(0)()
        assert active.selection() == (first,) and active.set(first, 'remaining') == '14:59'
        assert picker.current() == 1
        remove.invoke()
        assert active.get_children() == (second,) and remove.instate(['disabled'])
        assert book.summary() == [(devices[1].label, False, 899)]

        # A replacement between selection and click must survive the stale action.
        active.selection_set(second)
        window.update()
        assert not remove.instate(['disabled'])
        grants.authorize_device(receiver, devices[1], writable=True)
        remove.invoke()
        assert book.summary() == [(devices[1].label, True, 900)]
        assert not active.selection() and remove.instate(['disabled'])
        buttons['刷新设备'].invoke()
        assert not picker.get()
        buttons['全部收回'].invoke()
        assert not book.summary() and not active.get_children()

        picker.current(0)
        buttons['临时开放'].invoke()
        active.selection_set(active.get_children()[0])
        window.update()
        runtime.office = None
        timers.pop(0)()
        assert not active.get_children() and remove.instate(['disabled'])
        assert buttons['临时开放'].instate(['disabled'])
        buttons['完成'].invoke()


def check_file_picker(win, data):
    """Only hidden widgets. No native picker, network, clipboard or disk enumeration."""
    from tkinter import ttk
    from windows.pc_client import FilePage, FileRoot, Location

    def children(window, kind):
        for child in window.winfo_children():
            if isinstance(child, kind):
                yield child
            yield from children(child, kind)

    def popup():
        box, = children(win.window, Hidden)
        assert box.state() == 'withdrawn'
        return box, {item['text']: item for item in children(box, ttk.Button)}

    roots = (FileRoot('V', '模拟盘', True), FileRoot('transfer', '传输目录', True))
    win.display(FilePage(None, roots, [], False, False))
    win.window.update()
    assert not win.window.winfo_viewable() and win.upload_btn.instate(['disabled'])
    assert win.items.set(win.items.get_children()[0], 'name') == '模拟盘'
    with patch.object(Hidden, 'grab_set'), patch.object(win, 'request_access') as request:
        win.access_btn.invoke()
        box, buttons = popup()
        read, write = children(box, ttk.Radiobutton)
        assert read.instate(['selected']) and not write.instate(['selected'])
        write.invoke()
        buttons['发送申请'].invoke()
        request.assert_called_once_with(True)
    with patch.object(win, 'navigate') as navigate:
        win.items.selection_set(win.items.get_children()[0])
        win.download_btn.invoke()
        navigate.assert_called_once_with(Location('V'))
    sources = (data/'本地资料.txt', data/'照片 🖼.jpg')
    with patch.object(pc_ui.filedialog, 'askopenfilenames', return_value=tuple(map(str, sources))):
        win.pick()
    assert win.pending == sources and win.upload_btn.instate(['disabled'])
    location = Location('V', ('工作 资料',))
    win.display(FilePage(location, roots, [('子项', None), ('01.txt', 2), ('02.txt', 0)], False, True))
    win.all_btn.invoke()
    win.window.update()
    assert win.selected_names() == ['01.txt', '02.txt'] and not win.upload_btn.instate(['disabled'])
    win.add_btn.invoke()
    assert len(win.queued) == 2
    with patch.object(Hidden, 'grab_set'), patch.object(win, 'download_files') as save:
        win.queue_btn.invoke()
        box, buttons = popup()
        tree, = children(box, ttk.Treeview)
        tree.selection_set(tree.get_children()[0])
        buttons['移除所选'].invoke()
        buttons['下载清单全部文件…'].invoke()
        assert list(save.call_args.args[0]) == [(location, '02.txt')]
    with patch.object(pc_ui.messagebox, 'askyesno', return_value=True) as prompt, patch.object(win, 'upload') as send:
        win.upload_btn.invoke()
        send.assert_called_once_with(sources)
        assert '模拟盘/工作 资料' in prompt.call_args.args[1]
    assert not win.pending and win.upload_btn.instate(['disabled'])
    win.record(None, '上传', win.where(), tuple(map(str, sources)), ['本地资料 (1).txt', '照片 🖼.jpg'])
    with patch.object(Hidden, 'grab_set'):
        win.result_btn.invoke()
        box, buttons = popup()
        tree, = children(box, ttk.Treeview)
        assert tree.set(tree.get_children()[0], 'name') == '本地资料 (1).txt'
        buttons['关闭'].invoke()
    win.invalidate()
    assert not win.items.get_children() and win.download_btn.instate(['disabled'])
    assert win.upload_btn.instate(['disabled']) and not win.access_btn.instate(['disabled'])


def main():
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda t, e, tb: errors.append(e)
    with tempfile.TemporaryDirectory() as folder, patch.object(tk, 'Toplevel', Hidden), \
            patch.object(host, 'TrayIcon'), patch.object(host, 'local_addresses', return_value=['192.0.2.254']), \
            patch.object(tk.Canvas, 'winfo_pointerxy', return_value=(-1, -1)), \
            patch.object(Peer, 'connect', side_effect=AssertionError('unexpected network request')):
        data = Path(folder)
        runtime = host.HostRuntime(data/'unused.exe', data)
        with patch.object(host.Companion, 'start', lambda self: None):
            app = host.Companion(root, runtime)
        app.trusted_pcs()
        check_file_grants(app)
        app.approval_prompt = True
        import time
        with patch.object(Hidden, 'grab_set'):
            app.show_approval_prompt(dict(id='pc-id', name='TEST', address='192.0.2.1',
                                          expires=time.time()+90, check='1234 5678 1234'))
        access = pc_ui.pc_pairing.Access
        form = app.pc_access
        assert form.access() == access()
        assert form.clipboard['state'] == 'disabled'
        with patch.object(app, 'allow_request') as approve:
            form.flags['view'].set(False)
            app.respond_to_request('pc-id', True)
            approve.assert_not_called()
            assert app.approval_prompt and app.approval_window.winfo_exists()
            for key in ('view', 'control', 'files'):
                form.flags[key].set(True)
            form.changed()
            assert form.clipboard['state'] == 'normal'
            form.flags['clipboard'].set(True)
            form.flags['files'].set(False)
            form.changed()
            assert not form.flags['clipboard'].get()
            app.respond_to_request('pc-id', True)
            approve.assert_called_once_with('pc-id', access=access(control=True))
        hub = pc_ui.Hub(root, data, [], search=False)
        assert hub.rate.get() == 4096 and not hub.adapt.get()
        assert tuple(map(int, hub.rate_box['values'])) == ALLOWED_RATES
        for index, rate in enumerate(ALLOWED_RATES):
            hub.rate_box.current(index)
            assert hub.rate.get() == rate
        assert hub.rate_box.instate(['readonly'])
        app.pc_hub = hub
        hub.files('192.0.2.1', ([('测试文件.txt', 7)], False))
        transfer = hub.transfers['192.0.2.1']
        assert transfer.items.get_children() and transfer.native.handles
        from windows.pc_client import FilePage, FileRoot, Location
        transfer.expected_pin = 'b'*64
        transfer.display(FilePage(Location('V', ('示例',)),
                         (FileRoot('transfer','传输目录',False),FileRoot('V','模拟盘',False)),
                         [('文档',None), ('试读.txt',4)], False, False))
        assert '示例' in transfer.where() and transfer.upload_btn.instate(['disabled'])
        with patch.object(transfer,'navigate') as navigate:
            transfer.items.selection_set(transfer.items.get_children()[0])
            transfer.download()
            navigate.assert_called_once_with(Location('V',('示例','文档')))
        transfer.duplicate()
        other = next(t for t in hub.transfers.values() if t is not transfer)
        assert other.location == transfer.location and other.expected_pin == transfer.expected_pin
        other.close()
        assert list(hub.transfers.values()) == [transfer]
        check_file_picker(transfer, data)
        peer = Peer(data, '192.0.2.1')
        desk = Desktop(peer)
        desk.frames.put((1, Image.new('RGB', (320, 180), '#143a60'), (12, 12, True)))
        job = SimpleNamespace(peer=peer, done=threading.Event(), error=None)
        hub.address.set(peer.address)
        hub.open_viewer(desk, job, configuration())
        viewer = hub.viewers[peer.address]
        root.update()
        menus = [control for bar in viewer.window.winfo_children()
                 for control in bar.winfo_children() if isinstance(control, tk.Menubutton)]
        picture = menus[0].nametowidget(menus[0]['menu'])
        labels = [picture.entrycget(i, 'label') for i in range(picture.index('end') + 1)
                  if picture.type(i) == 'radiobutton']
        assert [s for s in labels if s.endswith(' kbps')] == [f'{r} kbps' for r in ALLOWED_RATES]
        viewer.paint()
        assert viewer.photo and viewer.native.handles
        photo = viewer.photo
        viewer.diagnostics.set(True)
        with patch.object(desk, 'presented') as ack:
            desk.frames.put((1, Image.new('RGB', (320, 180), '#445555'), (1, 9, True)))
            viewer.paint()
            desk.frames.put((2, Image.new('RGB', (320, 180), '#338855'), (8, 9, True)))
            viewer.paint()
            assert not ack.called
            root.update_idletasks()
            ack.assert_called_once_with(2)
            assert viewer.photo is photo
            viewer.render_bounds = None
            viewer.paint()
            root.update_idletasks()
            ack.assert_called_once_with(2)
        # Exercise the real Tcl copy, including resampling, then skip a
        # dependent snapshot. The next paint must replace the entire image.
        encoder, decoder = TileEncoder(), Decoder()
        source = Image.new('RGB', (640, 360), 'navy')
        def next_delta():
            for packet in encoder.encode(source):
                frame = decoder.decode(b'F', packet)
            return frame
        def check_photo():
            view = ImageTk.getimage(viewer.photo).convert('RGB')
            assert view.tobytes() == source.resize(view.size, Image.Resampling.BILINEAR).tobytes()
        with patch.object(viewer, 'bounds', return_value=(477, 303)):
            desk.frames.put(next_delta())
            viewer.paint()
            check_photo()
            source.paste('#2af5d1', (1, 1, 50, 48))
            with patch.object(viewer.photo, 'paste', side_effect=AssertionError('unnecessary full paste')):
                desk.frames.put(next_delta())
                viewer.paint()
                check_photo()
            source.paste('#2345fe', (130, 114, 144, 124))
            next_delta()
            source.paste('#fcb821', (633, 354, 640, 360))
            desk.frames.put(next_delta())
            viewer.paint()
            check_photo()
        viewer.mac_keys.set(True)
        viewer.change_keys()
        assert viewer.controls.mac_shortcuts
        viewer.mac_keys.set(False)
        viewer.change_keys()
        assert not viewer.controls.mac_shortcuts
        send = c.WinDLL('user32').SendMessageW
        send.argtypes = [c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t]
        viewer.native.enabled = True
        hwnd = viewer.canvas.winfo_id()
        # Private test HWND; never call SendInput, SetCursorPos or OpenClipboard.
        for msg in (0x100, 0x101):
            send(hwnd, msg, 13, 0x11c0000)
        assert desk.commands.get(timeout=1) == dict(type='key', code=0x19c, down=True)
        assert desk.commands.get(timeout=1) == dict(type='key', code=0x19c, down=False)
        with patch.object(viewer.window, 'focus_get', return_value=viewer.canvas):
            viewer.arm_win()
            viewer.key(68, 0x200000, True)
            viewer.key(68, 0x200000, False)
        assert [desk.commands.get(timeout=1)['code'] for _ in range(4)] == [91, 0x120, 0x120, 91]
        viewer.controls.button(1, True, (12, 20))
        viewer.focused()
        assert desk.commands.get(timeout=1)['down']
        assert not desk.commands.qsize()
        viewer.lost_focus()
        assert not desk.commands.get(timeout=1)['down']
        viewer.mode.set('office')
        viewer.rate.set(256)
        viewer.configure()
        changed = desk.commands.get(timeout=1)
        assert changed['strategy'] == 'office' and changed['rate_kbps'] == 256
        assert hub.rate.get() == 256
        # Real subclass on our hidden window, with the OS text reader replaced.
        # Never query the system IME or send events to any other process.
        from windows.pc_ime import GCS_RESULTSTR, WM_IME_COMPOSITION
        with patch.object(viewer.window, 'focus_get', return_value=viewer.canvas), \
                patch.object(viewer, 'bounds', return_value=(320, 180)), \
                patch.object(viewer.native.composition, 'read', return_value='中文🙂') as read:
            viewer.focused()
            assert not viewer.native.enabled
            for down in (True, False):
                viewer.click(SimpleNamespace(x=160, y=90), 1, down)
            assert [desk.commands.get(timeout=1)['down'] for _ in range(2)] == [True, False]
            assert viewer.native.enabled and viewer.engaged
            send(hwnd, WM_IME_COMPOSITION, 0, GCS_RESULTSTR)
            send(hwnd, 0x286, ord('中'), 0)
            send(hwnd, 0x102, ord('中'), 0)
            read.assert_called_once_with(hwnd)
            assert desk.commands.get(timeout=1) == {'type':'text', 'text':'中文🙂'}
            viewer.lost_focus()
            viewer.focused()
            assert not viewer.native.enabled and not viewer.engaged and not desk.commands.qsize()
        root.update()
        first = viewer
        remote = Peer(data, '192.0.2.2')
        apple = Desktop(remote)
        apple.receiver = ReceiverFeatures(dict(platform='macos', capabilities=[], fps_limit=4))
        apple.frames.put((1, Image.new('RGB', (128, 64)), (17, 6, True)))
        job = SimpleNamespace(peer=remote, done=threading.Event(), error=None)
        hub.address.set(remote.address)
        hub.open_viewer(apple, job, configuration())
        viewer = hub.viewers[remote.address]
        viewer.paint()
        viewer.focused()
        assert viewer.controls.mac_shortcuts and not viewer.native.enabled
        assert viewer.point(SimpleNamespace(x=1, y=1)) is None
        assert '仅查看' in viewer.note.get()
        viewer.configure()
        assert not apple.commands.qsize()
        assert len(hub.viewers) == 2 and hub.tile_button.instate(['!disabled'])
        assert {hub.devices.set(row, 'ip') for row in hub.devices.get_children()} == set(hub.viewers)
        assert first.native.root != viewer.native.root
        assert viewer.window.state() == first.window.state() == 'withdrawn'
        first.computer_menu()
        targets = first.computers
        assert remote.address == targets.entrycget('end', 'label')
        targets.invoke('end')
        assert not first.native.enabled
        with patch.object(Hidden, 'state', return_value='withdrawn'):
            hub.tile()
        assert viewer.window.state() == first.window.state() == 'withdrawn'
        assert 'Mac' in viewer.window.title() and peer.address in first.window.title()
        assert '操作 ▾' in [item['text'] for item in menus]
        assert not any(isinstance(item, tk.Menubutton) and item['text'] == '操作 ▾'
                       for bar in viewer.window.winfo_children() for item in bar.winfo_children())
        assert not first.closed and not peer.cancelled.is_set()
        viewer.close()
        assert hub.viewers == {peer.address: first}
        assert not peer.cancelled.is_set() and hub.tile_button.instate(['disabled'])
        restored = Desktop(Peer(data, '192.0.2.3'))
        restored.frames.put((1, Image.new('RGB', (320, 180)), (12, 12, True)))
        plan = pc_ui.Reconnect(restored.peer.address, 'a'*64, configuration(), True, True, 1)
        job = SimpleNamespace(peer=restored.peer, done=threading.Event(), error=None, resume=plan)
        hub.open_viewer(restored, job, configuration())
        viewer = hub.viewers[restored.peer.address]
        viewer.bounds = lambda: (320, 180)
        viewer.paint()
        viewer.focused()
        assert viewer.resume_wait and not viewer.native.enabled and viewer.mac_keys.get()
        for down in (True, False):
            viewer.click(SimpleNamespace(x=4, y=4), 1, down)
        assert not viewer.resume_wait and not restored.commands.qsize()
        for down in (True, False):
            viewer.click(SimpleNamespace(x=7, y=4), 1, down)
        assert [restored.commands.get(block=False)['down'] for _ in range(2)] == [True, False]
        with patch.object(first.window, 'focus_get', return_value=first.canvas), \
                patch.object(viewer.window, 'focus_get', return_value=viewer.canvas), \
                patch.object(first, 'bounds', return_value=(320, 180)):
            first.click(SimpleNamespace(x=32, y=24), 1, True)
            send(hwnd, 0x100, 17, 0x1d0000)
            viewer.click(SimpleNamespace(x=16, y=8), 1, True)
            send(viewer.canvas.winfo_id(), 0x100, 17, 0x1d0000)
            assert not first.native.enabled and viewer.native.enabled
            assert [desk.commands.get(timeout=1)['down'] for _ in range(4)] == [True, True, False, False]
            assert restored.commands.get(timeout=1)['down']
            assert restored.commands.get(timeout=1) == dict(type='key', code=91, down=True)
            viewer.lost_focus()
            assert [restored.commands.get(timeout=1)['down'] for _ in range(2)] == [False, False]
            assert not desk.commands.qsize() and not restored.commands.qsize()
        assert all(window.state() == 'withdrawn' for window in (first.window, viewer.window, hub.window))
        from windows.pc_actions import open_actions
        action = open_actions(first)
        assert action.window.state() == 'withdrawn'
        with patch.object(first.window,'focus_get',return_value=action.source):
            assert first.action_ready(action.window)
            action.new()
            action.title.insert(0,'本机示例')
            action.source.insert('1.0','key CTRL+S\nwait 250\ntext 不应送出')
            action.save()
            action.play()
            assert [desk.commands.get(timeout=1)['code'] for _ in range(4)] == [17,83,83,17]
            assert not restored.commands.qsize()
        with patch.object(first.window,'focus_get',return_value=viewer.canvas):
            action.check_focus()
            assert action.player.run is None
            action.select_tab(1)
            action.draft.insert('1.0','核对过的文字')
            action.confirm()
            assert not desk.commands.qsize() and not restored.commands.qsize()
        with patch.object(first.window,'focus_get',return_value=action.draft):
            action.confirm()
            assert desk.commands.get(timeout=1)==dict(type='text',text='核对过的文字')
            assert not restored.commands.qsize()
            action.close()
        assert first.actions_panel is None and not desk.commands.qsize()
        hub.close()
        assert not hub.viewers and not hub.transfers
        assert restored.peer.cancelled.is_set()
        assert remote.cancelled.is_set()
        assert peer.cancelled.is_set()
        root.destroy()
        assert not errors, errors
    print('Hidden Windows UI, two desktops, switching, pinned input, transfer table and close OK')


if __name__ == '__main__':
    main()
