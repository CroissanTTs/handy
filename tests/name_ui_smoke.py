"""Optional offscreen Tk check. Local temporary identities only; pairing and networking mocked."""

from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch

from tests.host_home_smoke import PrivateDialog, invisible
from tests.test_pairing_state import certificate
from windows import device_directory, device_names, device_profiles, host, name_ui, pc_client, pc_pairing, pc_share
from windows.file_grants import RememberedGrants
from windows.mobile_sync import ClipboardGrants


A, B, C = 'a' * 64, 'b' * 64, 'c' * 64
IP, OTHER = '192.168.2.10', '100.64.1.5'


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def button(parent, text):
    return next(item for item in widgets(parent, ttk.Button) if str(item['text']).strip() == text)


def wait_for(root, condition):
    deadline = monotonic() + 3
    while not condition():
        assert monotonic() < deadline, 'Tk did not reach the requested state'
        root.update()
        root.tk.call('after', 4)
    root.update()


def submit(root, window, value):
    field, = widgets(window, ttk.Entry)
    wait_for(root, lambda: not field.instate(['disabled']))
    field.delete(0, 'end')
    field.insert(0, value)
    button(window, '保存').invoke()
    wait_for(root, lambda: not window.winfo_exists())


def exercise_discovery(hub):
    pc = SimpleNamespace(node=A, ip='10.1.1.1', name='电脑代号', kind='laptop', host=True)
    controller = SimpleNamespace(node=C, ip='10.1.1.2', name='平板', kind='ipad', host=False)
    shared = [pc, controller]
    with patch.object(device_directory, 'discovered', return_value=shared), \
            patch.object(device_directory, 'alias', return_value=''), \
            patch.object(device_directory, 'set_alias') as save, patch.object(hub, 'start') as start:
        wrapped = hasattr(hub.home.app, '_local_dialog')
        if wrapped:
            hub.discovery()
            assert hub.home.app.runtime.file_grants.reviewing.is_set()
            window = hub.home.app.shared_directory
        else:
            window = name_ui.directory(hub)
        root = hub.window
        root.update()
        assert not start.called
        listing, = widgets(window, ttk.Treeview)
        first, second = listing.get_children()
        listing.selection_set(second)
        root.update()
        pair = button(window, '单独配对')
        assert pair.instate(['disabled'])
        entry, = widgets(window, ttk.Entry)
        entry.insert(0, '测试平板')
        button(window, '保存代号').invoke()
        save.assert_called_once_with(hub.data, C, '测试平板')
        root.update()
        listing.selection_set(listing.get_children()[0])
        root.update()
        assert not pair.instate(['disabled'])
        shared.remove(pc)
        pair.invoke()
        assert not start.called
        shared.insert(0, pc)
        button(window, '刷新本地列表').invoke()
        root.update()
        listing.selection_set(listing.get_children()[0])
        root.update()
        pair.invoke()
        start.assert_called_once_with('pair')
        assert hub.selected() == pc.ip and pc.ip not in hub.known
        if wrapped:
            assert not hub.home.app.runtime.file_grants.reviewing.is_set()


def exercise(standalone):
    with ExitStack() as scope:
        scope.enter_context(patch.object(tk.Tk, 'readprofile', lambda *_: None))
        root = tk.Tk()
        invisible(root)
        scope.callback(root.destroy)
        errors = []
        root.report_callback_exception = lambda _t, error, _tb: errors.append(error)
        root.tk.call('tk', 'scaling', 4 / 3)
        data = Path(scope.enter_context(TemporaryDirectory()))
        scope.enter_context(patch.object(host, 'local_addresses', return_value=['192.0.2.12']))
        scope.enter_context(patch.object(host, 'TrayIcon'))
        scope.enter_context(patch.object(host.network_access, 'packaged', return_value=False))
        scope.enter_context(patch.object(root, 'after', return_value='ignored'))
        scope.enter_context(patch.object(root, 'after_cancel'))
        scope.enter_context(patch.object(host.ssl, 'PEM_cert_to_DER_cert', return_value=b'test'))
        scope.enter_context(patch.object(device_profiles, 'local_kind', return_value='laptop'))
        scope.enter_context(patch.object(device_profiles, 'warm_up'))
        scope.enter_context(patch.object(tk, 'Toplevel', PrivateDialog))
        scope.enter_context(patch.object(tk.Misc, 'focus_set'))
        peer = scope.enter_context(patch.object(pc_client, 'Peer', side_effect=AssertionError('no network')))
        pc_pairing.identity(data)
        (data / 'credentials' / 'cert.pem').write_text(certificate('test'))
        pc_pairing.write_map(data / 'pc-peers.json', {IP: A, OTHER: A})
        pc_pairing.write_map(data / 'pc-authorized.json', {B: {'name': '控制器'}})
        (data / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [
            dict(name='随身手机', uuid='00000000-0000-0000-0000-000000000001', enabled=True, cert=certificate('android')),
        ]}}))
        if standalone:
            app = pc_share.Share(root, data, data)
            app.connect()
            hub = app.hub
        else:
            grants = RememberedGrants(data)
            runtime = SimpleNamespace(
                data=data, file_grants=grants, clipboard_grants=ClipboardGrants(data), pc_pairs=grants.pc_pairs,
                clipboard_receiver=None, connection_timeout_ms=10000, stream_mode='desktop',
                office=None, client=object(), process=SimpleNamespace(poll=lambda: None),
            )
            app = host.Companion(root, runtime)
            hub = app.pc_hub
        home = app.home
        root.geometry('1200x760+30000+30000')
        root.deiconify()
        root.update()
        home.rename_local()
        submit(root, home.name_editor, '测试工作站')
        assert device_names.local(data).name == '测试工作站'
        if not standalone:
            assert home.local_name['text'] == '测试工作站'
        key = 'host:' + A
        home.prefs.update(key, label='私人备注')
        hub.choose(IP)
        hub.refresh()
        hub.rename_button.invoke()
        submit(root, hub.name_editor, '书房的 Mac')
        assert home.prefs.label(key) == '私人备注'
        assert hub.details(OTHER)[3] == hub.details(IP)[3] == '书房的 Mac'
        previous = device_names.local(data)
        device_names.rename_local(data, '来自另一台设备的名称', previous.revision)
        device_names.rename_peer(data, key, '另一台设备修改的电脑')
        with patch.object(hub, 'search', side_effect=AssertionError('no automatic scan')):
            home.sync()
            assert hub.details(OTHER)[3] == hub.details(IP)[3] == '另一台设备修改的电脑'
            if standalone:
                assert '来自另一台设备的名称' in home.address_title['text']
            else:
                assert home.local_name['text'] == home.machine_name['text'] == '来自另一台设备的名称'
        hub.query.set('私人备注')
        assert set(hub.rows) == {IP, OTHER}
        hub.query.set('')
        hub.share_settings()
        toggle, = widgets(hub.name_editor, ttk.Checkbutton)
        assert not toggle.instate(['selected'])
        toggle.invoke()
        button(hub.name_editor, '保存').invoke()
        assert device_directory.sharing(data, key)
        exercise_discovery(hub)
        if not standalone:
            home.select_page('access')
            key = 'pc:' + B
            row = home.access.items[key][0]
            home.access._name(row)
            submit(root, home.access.editor, '测试控制器')
            assert home.access.titles[key] == '测试控制器'
            assert home.access.items[key][0].name == '控制器'
            device_names.rename_peer(data, key, '新控制器')
            home.sync()
            assert home.access.titles[key] == '新控制器'
            mobile = next(k for k in home.access.items if k.startswith('mobile:'))
            row = home.access.items[mobile][0]
            home.access._name(row)
            submit(root, home.access.editor, '测试平板')
            assert home.access.titles[mobile] == '测试平板'
            assert home.access.items[mobile][0].name == '随身手机'
            home.access._name(row, sharing=True)
            assert runtime.file_grants.reviewing.is_set()
            toggle, = widgets(app.sharing_settings, ttk.Checkbutton)
            toggle.invoke()
            button(app.sharing_settings, '保存').invoke()
            assert device_directory.sharing(data, mobile)
            assert not runtime.file_grants.reviewing.is_set()
        else:
            home.edit_controllers()
            tree, = widgets(home.controllers, ttk.Treeview)
            tree.selection_set(B)
            button(home.controllers, '修改名称').invoke()
            window, = widgets(home.controllers, PrivateDialog)
            submit(root, window, '测试控制器')
            assert tree.set(B, 'name') == '测试控制器'
        peer.assert_not_called()
        hub.close()
        assert not errors, errors
        print('Offline names, shared discovery and controller authorization', 'PC' if standalone else 'full', 'OK')


def run():
    for standalone in (False, True):
        exercise(standalone)


if __name__ == '__main__':
    run()
