"""Render temporary sharing inside the real workspace, offscreen with synthetic state.

Run with python -m tests.pc_share_window_smoke. No receiver, network, tray, input,
firewall, or real device records are used.
"""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest.mock import Mock, patch

from tests import host_home_smoke as hs
from windows import device_directory, device_names, device_profiles, host, pc_pairing, pc_share


def check(scale, width, height, name):
    with ExitStack() as scope:
        scope.enter_context(patch.object(tk.Tk, 'readprofile', lambda *_: None))
        root = tk.Tk()
        hs.invisible(root)
        errors = []
        root.report_callback_exception = lambda _t, err, _tb: errors.append(err)
        root.tk.call('tk', 'scaling', scale * 4 / 3)
        folder = Path(scope.enter_context(TemporaryDirectory()))
        scope.callback(root.destroy)
        for obj, key, value in (
                (host, 'local_addresses', ['100.64.0.12','10.0.0.12']), (host, 'TrayIcon', Mock()),
                (host.network_access, 'packaged', False), (device_profiles, 'local_kind', 'laptop'),
                (device_profiles, 'warm_up', None), (root, 'after', 'skip'), (root, 'after_cancel', None),
                (root, 'winfo_screenwidth', 1920), (root, 'winfo_screenheight', 1080)):
            scope.enter_context(patch.object(obj, key, return_value=value))
        scope.enter_context(patch.object(pc_share, 'TemporaryRule', side_effect=AssertionError('firewall')))
        scope.enter_context(patch.object(pc_share.ViewReceiver, 'start', side_effect=AssertionError('listener')))
        scope.enter_context(patch.object(pc_share.ViewReceiver, 'reserve_endpoint', side_effect=AssertionError('bind')))
        confirm = scope.enter_context(patch('tkinter.messagebox.askyesno', return_value=False))
        key = '21'*32
        pc_pairing.write_map(folder/'pc-authorized.json', {key: {'name':'书房的 Mac'}})
        with device_names._store(folder, write=True) as db:
            db.execute('INSERT INTO links(identity,node,ip,seen) VALUES(?,?,?,?)',
                       ('pc:'+key, 'a'*64, '100.64.0.25', device_directory.now_ms()))
        runtime = host.HostRuntime(folder/'unused.exe', folder)
        runtime.process, runtime.client = Mock(), Mock()
        runtime.process.poll.return_value = None

        def prepare(token, config, **options):
            assert runtime._is_current(token)
            runtime.process, runtime.client = None, None
            server = pc_share.OneSessionReceiver(folder, config.bind, config.peer, scope=config.scope,
                                                 selected=config.selected, file_scope=config.file_scope,
                                                 seconds=config.seconds)
            server.deadline = time.monotonic() + server.seconds
            runtime.office = runtime.temporary = server
            return server

        prepare = scope.enter_context(patch.object(runtime, 'prepare_temporary', side_effect=prepare))
        app = host.Companion(root, runtime)
        scope.callback(app.pc_hub.close)
        home = app.home
        root.geometry(f'{width}x{height}+30000+30000')
        root.deiconify()
        home.select_page('share')
        root.update()
        t = home.temporary
        assert not t.active and not home.temporary_selected
        home.temporary_tab.invoke()
        root.update()
        assert home.temporary_selected and t.setup.winfo_ismapped() and not home.address_panel.winfo_ismapped()
        assert t.minutes.get() == '7' and t.mode.current() == t.files.current() == 0
        assert not t.opt.get() and not t.clipboard.get()
        assert '书房的 Mac' in t.devices['values'][1]
        assert home.toggle.winfo_ismapped() and not t.yes.winfo_ismapped()
        assert not errors, errors
        t.devices.current(1)
        t.devices.event_generate('<<ComboboxSelected>>')
        root.update()
        assert t.peer.get() == '100.64.0.25' and not t.firewall.instate(['disabled'])
        t.devices.current(0)
        t.devices.event_generate('<<ComboboxSelected>>')
        root.update()
        assert not t.peer.get()
        t.devices.current(1)
        t.bind.set('100.64.0.12')
        t.peer.delete(0,'end')
        t.peer.insert(0, '100.64.0.25')
        t.minutes.set('x')
        home.toggle.invoke()
        assert not t.active and not prepare.called and not confirm.called
        t.minutes.set('23')
        t.mode.current(2)
        t.changed()
        assert t.files.current() == 1 and t.config().scope == pc_pairing.Access(view=False,files=True)
        t.mode.current(1)
        t.files.current(4)
        t.changed()
        t.clipboard.set(True)
        assert t.config().scope.clipboard and t.config().selected == key
        t.files.current(0)
        t.devices.current(0)
        t.changed()
        assert not t.clipboard.get()
        root.update()

        def snapshot(suffix):
            root.update()
            assert not errors, errors
            for widget in (home.toggle, home.regular_tab, home.temporary_tab):
                assert widget.winfo_ismapped() and widget.winfo_width() >= widget.winfo_reqwidth()
            hs.render(root, name + suffix)

        assert '整数' not in app.status.get()
        snapshot('-setup')
        home.change_mode('light')
        snapshot('-light')
        home.change_mode('dark')
        home.toggle.invoke()
        assert confirm.called and not t.active and runtime.client and not prepare.called
        assert not runtime.file_grants.reviewing.is_set()
        confirm.return_value = True

        def finish():
            deadline = time.monotonic() + 3
            while app.working and time.monotonic() < deadline:
                app.pump()
                root.update()
                time.sleep(.01)
            assert not app.working and not errors, errors

        home.toggle.invoke()
        finish()
        assert t.active and not t.setup.winfo_ismapped()
        server = runtime.temporary
        assert server and server.seconds == 1380 and server.scope == pc_pairing.Access(control=True)
        home.regular_tab.invoke()
        assert home.temporary_selected and not home.can_share
        server.pc_pairs.pending['pc-demo'] = [
            dict(id='pc-demo', check='AE02 164C 85CA', name='访客的电脑', address='100.64.0.25',
                 expires=time.time()+90), '31'*32, None]
        home.select_page('devices')
        t.tick()
        assert t.review == 'pc-demo' and home.current == 'share'
        assert t.yes.instate(['disabled'])
        t.decide(True)
        assert server.pc_pairs.selected is None
        t.delay = 0
        t.tick()
        snapshot('-review')
        assert not t.yes.instate(['disabled']) and t.yes.winfo_ismapped() and t.no.winfo_ismapped()
        for widget in (t.yes, t.no, home.toggle, t.code):
            assert widget.winfo_rooty() + widget.winfo_height() <= root.winfo_rooty() + root.winfo_height()
        t.yes.invoke()
        assert server.pc_pairs.selected.public.hex() == '31'*32
        server.counts.update(tcp=3, hello=3, shown=1, paired=1, ready=1)
        t.tick()
        snapshot('-active')
        assert not t.yes.winfo_ismapped() and t.test_pad.winfo_ismapped()
        home.toggle.invoke()
        finish()
        assert not t.active and server.ended.is_set() and runtime.office is None
        assert t.mode.current() == t.files.current() == t.devices.current() == 0
        assert not t.opt.get() and not t.clipboard.get()
        assert not runtime.process and not runtime.client and not home.can_share
        assert t.previous.winfo_ismapped()
        t.previous.invoke()
        root.update()
        assert 'TCP 3' in t.receipt['text'] and '目标' in t.receipt['text']
        assert 'AE02' not in t.receipt['text'] and '100.64' not in t.receipt['text']
        t.devices.current(1)
        home.toggle.invoke()
        finish()
        assert runtime.temporary and runtime.temporary.pc_pairs.selected.public.hex() == key
        runtime.temporary.finish('expired')
        t.tick()
        finish()
        assert not t.active and '到期' in app.status.get()
        home.regular_tab.invoke()
        root.update()
        assert home.address_panel.winfo_ismapped() and not t.setup.winfo_ismapped()
        assert not errors, errors
        print(name, 'unified sharing: theme, scope, cancel, confirm, pause, approval, stop, expiry OK')


def main():
    for args in ((1,1200,760,'temporary'), (1,780,540,'temporary-small'),
                 (1.25,1150,720,'temporary125'), (1.5,800,650,'temporary150')):
        check(*args)


if __name__ == '__main__':
    main()
