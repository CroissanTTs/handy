"""Explicit hidden controls only. No actual connection, firewall, input or host data."""
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from tests.pc_window_smoke import Hidden
from windows import pc_pairing, pc_share


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def main():
    errors = []
    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda _, e, __: errors.append(e)
    with tempfile.TemporaryDirectory() as folder, patch.object(tk, 'Toplevel', Hidden), \
            patch.object(Hidden, 'grab_set'), patch.object(pc_share.OfficeReceiver, 'start') as real_start:
        data = Path(folder)
        app = pc_share.Share(root, data, data)
        def layout():
            root.update_idletasks()
            assert not root.winfo_viewable()
            assert root.winfo_reqheight() <= 650 and root.winfo_reqwidth() <= 900
        layout()
        assert not app.selected and app.scope == pc_pairing.Access()
        assert not app.opt.get() and app.server is app.rule is None
        assert app.compare_btn['state'] == 'disabled'
        with patch.object(Hidden, 'deiconify'), \
                patch('windows.pc_mouse_check.NativeInput', side_effect=AssertionError('unexpected system input')):
            app.mouse_check()
            check = app.diagnostic
            assert check is not None and not check.active and not check.root.winfo_viewable()
            assert check.surface.root and check.surface.local_check() == (4,4)
            assert app.check_btn['state'] == app.start_btn['state'] == 'disabled'
            with patch.object(pc_share.ViewReceiver, 'start') as start:
                app.mouse_check()
                app.start()
                app.connect()
                app.options()
                assert app.diagnostic is check and app.hub is None and not app.server
                start.assert_not_called()
            app.close_check()
            assert app.diagnostic is None and app.start_btn['state'] == 'normal'
        app.options()
        assert '仅显示' in app.head['text']
        key = 'a'*64
        pc_pairing.write_map(data/'pc-authorized.json', {key: {'name':'演示设备'}})
        app.options()
        popup, = list(widgets(root, Hidden))
        choice, disk = list(widgets(popup, ttk.Combobox))
        assert disk.instate(['disabled']) and disk.current() == 0
        _, control, files, both = list(widgets(popup, tk.Radiobutton))
        confirm, _, _ = list(widgets(popup, ttk.Button))
        assert choice.current() == -1
        confirm.invoke()
        assert not app.selected
        choice.current(0)
        both.invoke()
        assert disk.instate(['readonly']) and disk.current() == 0
        disk.current(2)
        files.invoke()
        assert disk.instate(['readonly']) and disk.current() == 2
        confirm.invoke()
        assert app.scope.files and app.file_scope == 'write' and '磁盘可上传' in app.scope_info['text']
        app.options()
        popup, = list(widgets(root, Hidden))
        choice, disk = list(widgets(popup, ttk.Combobox))
        _, control, files, both = list(widgets(popup, tk.Radiobutton))
        confirm, _, _ = list(widgets(popup, ttk.Button))
        choice.current(0)
        files.invoke()
        disk.current(1)
        control.invoke()
        assert disk.instate(['disabled']) and disk.current() == 0
        confirm.invoke()
        assert app.selected == key and app.scope == pc_pairing.Access(control=True)
        assert app.file_scope == 'transfer' and '磁盘' not in app.scope_info['text']
        assert app.test_pad.winfo_manager() and '等待连接' in app.test_pad['text']
        layout()
        assert not app.review_area.winfo_manager()
        app.pad_event(1,True)
        assert app.pad_keys == 0 and '等待连接' in app.test_pad['text']
        with patch.object(pc_share.OneSessionReceiver, 'start'), \
                patch.object(pc_share.OneSessionReceiver, 'stop'), \
                patch.object(pc_share.ViewReceiver, 'start') as read_only_start, \
                patch.object(pc_share.ViewReceiver, 'stop'), \
                patch.object(pc_share, 'pad_bounds', return_value=(2,2,52,52)):
            app.addresses[0].set('100.64.0.1')
            app.addresses[1].set('100.64.0.2')
            app.start()
            assert app.check_btn['state'] == 'disabled'
            app.mouse_check()
            assert app.diagnostic is None
            app.pad_event(3,True)
            assert app.server.pc_input_totals.pad_snapshot() == ((0,0,0,0),)*2
            app.server.counts['shown'] = 1
            app.render_counts(app.server)
            layout()
            meter = app.server.pc_input_totals
            assert app.test_pad.winfo_manager() and not app.review_area.winfo_manager()
            for number in (1,3):
                for down in (True,False):
                    meter.targeted(4,7,number,down)
                    app.pad_event(number,down)
            assert meter.pad_snapshot() == ((1,1,1,1),(1,1,1,1))
            assert '左键  目标 1/1   窗口 1/1' in root.title()
            assert '左键  已收到' in app.test_pad['text'] and '右键  已收到' in app.test_pad['text']
            with patch.object(root,'focus_get',return_value=app.test_pad):
                app.pad_key()
            with patch.object(root,'focus_get',return_value=app.head):
                app.pad_key()
            assert app.pad_keys == 1 and '按键响应  1' in app.test_pad['text']
            app.stop()
            assert '本次测试已结束' in app.test_pad['text']
            layout()
            app.pad_event(1,True)
            app.pad_key()
            assert app.pad_keys == 1
            assert meter.pad_snapshot() == ((1,1,1,1),(1,1,1,1))
            app.start()
            read_only_start.assert_called_once_with()
            assert type(app.server) is pc_share.ViewReceiver
            assert not app.test_pad.winfo_manager() and app.review_area.winfo_manager()
            assert not app.pad_keys and app.server.pc_input_totals is None
            app.stop()
        app.stop()
        assert not app.selected and app.scope == pc_pairing.Access()
        app.addresses[0].set('100.64.0.1')
        app.addresses[1].set('100.64.0.2')
        app.connect()
        assert app.hub.address.get() == '100.64.0.2' and not app.hub.job and not app.hub.searching
        assert app.hub.home.current=='devices' and not app.hub.auto_discover
        app.hub.home.select_page('files')
        assert app.hub.home.files.hub is app.hub
        app.hub.home.select_page('devices')
        picker=app.hub.window
        app.mouse_check()
        assert not app.diagnostic
        # No actual listener creation even if the receiver button is pressed.
        with patch.object(pc_share.ViewReceiver, 'start') as start:
            app.start()
            start.assert_not_called()
        app.hub.close()
        assert not picker.winfo_exists() and root.winfo_exists()
        with patch.object(pc_share.ViewReceiver, 'start'), patch.object(pc_share.ViewReceiver, 'stop'):
            app.start()
            app.server._host_hash = '0'*64
            app.compare()
            assert '00:00:00' in ''.join(l['text'] for l in widgets(root, tk.Label))
            app.stop()
        with patch.object(pc_share.ViewReceiver, 'start') as begin, \
                patch.object(pc_share.ViewReceiver, 'reserve_endpoint') as reserve, \
                patch.object(pc_share.ViewReceiver, 'stop') as stop, \
                patch.object(pc_share, 'TemporaryRule') as rule:
            app.opt.set(True)
            app.start()
            reserve.assert_called_once_with()
            begin.assert_not_called()
            pending = rule.return_value
            assert app.preparing and not app.opt.get()
            pending.poll.return_value = False, '待确认'
            pending.enforced = False
            app.tick()
            begin.assert_not_called()
            pending.enforced = True
            app.tick()
            app.tick()
            begin.assert_called_once_with()
            assert not app.preparing and app.server
            pending.poll.return_value = True, '已结束'
            app.tick()
            stop.assert_called_once_with()
            assert not app.server and not app.rule
            app.opt.set(True)
            app.start()
            app.tick()
            assert not app.preparing and not app.server and not app.rule
            begin.assert_called_once_with()
            assert stop.call_count==2
        root.update_idletasks()
        assert not app.selected and not app.opt.get() and not errors, errors
        assert not app.server and not app.rule
        real_start.assert_not_called()
        root.destroy()
    print('Hidden PC receiver, session scope reset, local certificate and offline picker OK')


if __name__ == '__main__':
    main()
