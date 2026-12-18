"""Offscreen Windows workspace. Synthetic records, no sockets, clipboard or live windows."""

import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import tkinter as tk

from tests.host_home_smoke import invisible, PrivateDialog, render
from windows import host, pc_pairing, visuals, device_profiles
from windows.file_grants import RememberedGrants
from windows.mobile_sync import ClipboardGrants
from windows.access_page import records
from windows.pc_client import FilePage, FileRoot, Location
from tests.test_pairing_state import certificate
import json


def run(scale=1.0, width=1200, height=760):
    root = tk.Tk()
    invisible(root)
    errors = []
    root.report_callback_exception = lambda kind, value, tb: errors.append((kind, value, tb))
    root.tk.call('tk', 'scaling', scale * 4 / 3)
    try:
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            host, 'local_addresses', return_value=['192.0.2.12', '192.0.2.20']
        ), patch.object(host, 'TrayIcon'), patch.object(
            host.network_access, 'packaged', return_value=False
        ), patch.object(
            root, 'after', return_value='ignored'
        ), patch.object(
            root, 'after_cancel'
        ), patch.object(
            host.ssl, 'PEM_cert_to_DER_cert', return_value=b'test'
        ), patch.object(
            device_profiles, 'local_kind', return_value='laptop'
        ), patch.object(
            device_profiles, 'warm_up'
        ), patch.object(
            tk, 'Toplevel', PrivateDialog
        ):
            data = Path(tmp)
            (data / 'credentials').mkdir()
            (data / 'credentials/cert.pem').write_text(certificate('test'))
            grants = RememberedGrants(data)
            runtime = SimpleNamespace(
                data=data,
                file_grants=grants,
                clipboard_grants=ClipboardGrants(data),
                pc_pairs=grants.pc_pairs,
                clipboard_receiver=None,
                connection_timeout_ms=10000,
                stream_mode='desktop',
                office=None,
                client=object(),
                process=SimpleNamespace(poll=lambda: None),
            )
            app = host.Companion(root, runtime)
            app.status.set(app.READY_HINT)
            root.geometry(f'{width}x{height}+30000+30000')
            root.deiconify()
            home = app.home

            def snapshot(name):
                root.update()
                if errors:
                    _, error, tb = errors[0]
                    raise error.with_traceback(tb)
                assert root.attributes('-alpha') == 0
                assert home.canvas.winfo_width() > 390
                render(root, f'v2-{width}-{name}')

            assert home.current == 'devices'
            snapshot('empty')
            hub = app.pc_hub
            assert hub and not hub.viewers
            test = [
                ('192.0.2.16', '工作室主机', 'tower'),
                ('192.0.2.28', 'MacBook Pro', 'pro'),
                ('198.51.100.8', '随身笔记本', 'laptop'),
                ('192.0.2.42', 'iMac', 'imac'),
            ]
            known = {ip: str(i + 1) * 64 for i, (ip, _, _) in enumerate(test)}
            pc_pairing.write_map(data / 'pc-peers.json', known)
            for ip, name, kind in test:
                key = 'host:' + known[ip]
                device_profiles.remember(data, key, kind)
                home.prefs.update(key, label=name)
            hub.nearby = list(known)[:3]
            hub.refresh()
            assert hub.address.get() == test[0][0]
            snapshot('devices')
            hub.query.set('iMac')
            root.update()
            assert len(hub.rows) == 1 and not hub.job
            hub.query.set('')
            hub.choose(test[1][0])
            assert not hub.job and hub.address.get() == test[1][0]
            snapshot('mac')
            home.select_page('share')
            snapshot('share')
            assert not app.qr_label.winfo_ismapped()
            home.toggle_qr()
            root.update()
            assert app.qr_label.winfo_ismapped()
            snapshot('qr')
            pairs = [
                ('iPhone', 'iphone'),
                ('iPad Air', 'ipad'),
                ('MacBook Pro', 'pro'),
                ('设计用平板', 'matepad'),
                ('折叠屏手机', 'fold'),
            ]
            pc_pairing.write_map(
                runtime.pc_pairs.path,
                {str(i + 1) * 64: dict(name=name, clipboard=False) for i, (name, _) in enumerate(pairs)},
            )
            for i, (_, kind) in enumerate(pairs):
                device_profiles.remember(data, 'pc:' + str(i + 1) * 64, kind)
            state = {
                'root': {
                    'named_devices': [
                        dict(
                            name='随身手机',
                            uuid='00000000-0000-0000-0000-000000000001',
                            enabled=True,
                            cert=certificate('android'),
                        )
                    ]
                }
            }
            (data / 'paired-state.json').write_text(json.dumps(state))
            assert len(records(runtime)) == 6
            for name in ['files', 'combos', 'access', 'settings', 'share']:
                home.select_page(name)
                if name == 'access':
                    home.access.choose('pc:' + '4' * 64)
                snapshot(name)
                assert not app.qr_label.winfo_ismapped()
            home.change_mode('light')
            assert visuals.Preferences(data).mode == 'light'
            for name in ['share', 'devices', 'settings', 'access', 'combos', 'files']:
                home.select_page(name)
                snapshot('light-' + name)
            home.select_page('access')
            home.access.choose(next(r.key for r in records(runtime) if not r.access))
            snapshot('mobile-permission')
            home.change_mode('dark')
            assert str(home.address_area['bg']).lower() == str(visuals.PANEL).lower()
            assert app.pc_hub is hub and hub.address.get() == test[1][0]
            home.select_page('devices')
            hub.edit_look()
            hub.look_dialog.deiconify()
            root.update()
            assert hub.look_dialog.winfo_exists()
            render(hub.look_dialog, 'v2-appearance-' + str(width))
            hub.look_dialog.destroy()
            file_workspace(home, hub, snapshot)
            assert not app.working and not errors, errors
            hub.close()
            assert root.winfo_exists()
            print('Verified offline desktop and themes', width, height, scale)
    finally:
        root.destroy()


def file_workspace(home, hub, snapshot):
    with patch('windows.pc_ui.WindowMessages'), patch(
        'windows.pc_ui.Job', side_effect=AssertionError('No jobs')
    ):
        addr = hub.selected()
        here = Location('V', ('项目',))
        roots = (FileRoot('transfer', '传输目录', True), FileRoot('V', '资料盘', True))
        listing = FilePage(
            here,
            roots,
            [
                ('设计素材', None),
                ('会议记录', None),
                ('桌面预览.png', 2401902),
                ('迭代计划.pdf', 880024),
                ('产品资料.zip', 15688413),
                ('说明.md', 8294),
            ],
            False,
            True,
        )
        home.select_page('files')
        hub.files(addr, listing, expected_pin='2' * 64, expected_public_id='a' * 64)
        panel = hub.transfers[addr]
        assert panel.window is home.root and panel.page is listing
        panel.items.selection_set('file2', 'file3')
        snapshot('inline')
        assert panel.selected_names() == ['桌面预览.png', '迭代计划.pdf']
        panel.add_files()
        panel.drop(['本地示例.md'])
        snapshot('inline-upload')
        assert len(panel.queued) == 2 and panel.upload_btn.instate(['!disabled'])
        home.select_page('devices')
        home.select_page('files')
        assert home.files.active is None and home.files.address is None
        assert home.files.visible is home.files.picker
        home.files.browse_device(addr)
        assert home.files.active is panel and len(panel.queued) == 2
        panel.record(Mock(), '上传', '示例电脑 / 工作目录', ['本地示例.md'], ['本地示例.md'])
        home.root.update()
        assert panel.tip_label.winfo_ismapped()
        assert len(home.files.history_rows) == 1
        panel.duplicate()
        second = next(b for b in hub.transfers.values() if b is not panel)
        second.record(Mock(), '下载', '工作目录', ['演示文件'], ['演示文件'])
        second.close()
        assert len(home.files.history_rows) == 2
        home.files.history()
        snapshot('history')
        home.files.refresh()
        panel.display(FilePage(here, (FileRoot('V', '资料盘', False),), [('只读资料', None)], False, False))
        assert panel.upload_btn.instate(['disabled'])
        hub.files(addr, paths=['不可加入.md'], expected_pin='3' * 64)
        assert '身份' in panel.note.get() and len(panel.pending) == 1
        assert len(panel.queued) == 2
        home.change_mode('light')
        snapshot('inline-light')
        with patch('tkinter.messagebox.askyesno', return_value=True):
            panel.close()
        assert addr not in hub.transfers and home.root.winfo_exists()
        assert not panel.receipt.trace_info()
        home.change_mode('dark')


if __name__ == '__main__':
    for args in [(1, 1200, 760), (1, 780, 540), (1.25, 1150, 720), (1.5, 1536, 864), (1.5, 800, 650)]:
        run(*args)
