"""Real Windows guest controls against an isolated synthetic host on loopback."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
import gc
import socket
import tempfile
import time
import tkinter as tk
from unittest.mock import Mock, patch

from tests.host_home_smoke import PrivateDialog, invisible
from tests.test_office_server import service
from tests.test_temporary_share import session
from windows import device_profiles, devices_ui, host, host_ui, network_access, pc_pairing, pc_share, pc_ui
from windows.pc_client import Peer


@contextmanager
def workspace():
    """An isolated Handy window, real Tk widgets and loopback-only sockets."""
    if not __debug__:
        raise RuntimeError('Run with assertions enabled')
    local = '10.0.0.1'
    bind, connect = socket.socket.bind, socket.socket.connect

    def loopback(current, endpoint):
        assert endpoint[:2] == ('127.0.0.1', 0)
        return bind(current, endpoint)

    def dial(current, endpoint):
        assert endpoint[0] == '127.0.0.1'
        return connect(current, endpoint)

    blocked = []

    def forbidden(*_args, **_kwargs):
        blocked.append(True)
        raise AssertionError('Unexpected access in the isolated test')

    # Finalize previously destroyed Tcl interpreters on the UI thread before
    # synthetic socket workers have a chance to trigger cyclic GC.
    gc.collect()
    with ExitStack() as guards:
        data = Path(guards.enter_context(tempfile.TemporaryDirectory()))
        fixture_menu = {}
        publisher = Mock(pending=True, active=False)
        for obj, key, callback in (
            (socket.socket, 'bind', loopback), (socket.socket, 'connect', dial), (socket.socket, 'sendto', forbidden),
            (host, 'TrayIcon', Mock()), (host, 'local_addresses', lambda: [local]),
            (host.HostRuntime, 'start', forbidden), (host.HostRuntime, 'probe_local_address', lambda *_: None),
            (tk.Tk, 'readprofile', lambda *_: None), (tk, 'Toplevel', PrivateDialog),
            (pc_share, 'TemporaryRule', forbidden),
            (device_profiles, 'local_kind', lambda:'laptop'), (device_profiles, 'warm_up', lambda:None),
            (devices_ui.Devices, 'discover_once', lambda *_:None), (pc_share, 'pad_bounds', lambda *_:None),
            (host.messagebox, 'askyesno', lambda *a, **kw: True), (network_access, 'packaged', lambda: False),
            (host_ui.bonjour, 'BonjourPublisher', lambda: publisher),
            (devices_ui, 'menu_at', lambda widget, rows: fixture_menu.update(rows)),
        ):
            guards.enter_context(patch.object(obj, key, callback))
        controller_data = data/'client'
        controller_data.mkdir()
        runtime = host.HostRuntime(controller_data/'not-used.exe', controller_data)
        root = tk.Tk()
        invisible(root)
        errors = []
        root.report_callback_exception = lambda _t, error, _tb: errors.append(error)
        app = host.Companion(root, runtime)
        guards.callback(lambda: None if app.closed else root.destroy())
        guards.callback(runtime.stop)
        app.network = network_access.NetworkAccess(controller_data, command=forbidden)
        app.network.pause()  # Synthetic controller only. Never request a firewall check.

        def until(test):
            end = time.monotonic()+10
            while not test():
                root.update()
                assert not errors, errors
                assert time.monotonic()<end, 'No progress on synthetic guest'
                time.sleep(.01)

        root.geometry('1040x720+30000+30000')
        root.deiconify()
        yield SimpleNamespace(root=root, app=app, data=data, guards=guards, local=local, fixture_menu=fixture_menu,
                              publisher=publisher, controller_data=controller_data, runtime=runtime, until=until)
        app.on_tray_action('exit')
        until(lambda: app.closed)
        assert not blocked and not errors, errors


def run(files_only=False, *, capture=None):
    remote = '192.0.2.17'
    with workspace() as lab:
        app, root, until, guards = lab.app, lab.root, lab.until, lab.guards
        controller_data, runtime, local = lab.controller_data, lab.runtime, lab.local
        publisher, fixture_menu = lab.publisher, lab.fixture_menu
        server_data = lab.data / 'host'
        server_data.mkdir()
        fixture = guards.enter_context(contextmanager(service.__wrapped__)(server_data))
        access = pc_pairing.Access(view=not files_only, control=not files_only, files=True)
        service_window = session(fixture, access, selected=False, files='folder-read')
        service_window.start()
        guards.callback(service_window.stop)

        def local_peer(directory, address, **options):
            assert directory == controller_data and address == remote
            return Peer(directory, address, service_window.port, **options)

        def target(endpoint, *args, **kwargs):
            assert endpoint == (remote, service_window.port)
            return create(('127.0.0.1', service_window.port), *args, **kwargs)

        create = socket.create_connection
        guards.enter_context(patch.object(pc_ui, 'Peer', local_peer))
        guards.enter_context(patch.object(socket, 'create_connection', target))

        home, hub = app.home, app.pc_hub
        home.select_page('share')
        app.address.set(local)
        with patch.object(runtime, 'office', Mock(listening=True,port=47993,host=None)), \
                patch.object(runtime, 'client', object()), patch.object(runtime, 'process', Mock()) as proc:
            proc.poll.return_value = None
            home.sync_discovery()
            assert not home.discover_button.instate(['disabled'])
            home.discover_button.invoke()
            publisher.update.assert_called_once_with(enabled=True, receiving=True, address=local, port=47993)
            home.discover_button.invoke()
            assert home.discovery_lease is None and publisher.stop.called
        home.select_page('devices')
        hub.add_address()
        hub.address.set(remote)
        root.update()
        assert hub.guest_button.winfo_ismapped()
        if capture:
            capture(root)
        hub.guest_button.invoke()
        assert {'临时显示与控制','临时仅显示','临时文件传输'} <= set(fixture_menu)
        fixture_menu['临时文件传输' if files_only else '临时显示与控制']()
        assert hub.job and hub.job.peer.temporary
        until(lambda: service_window.pc_pairs.reviews() or hub.job is None)
        review, = service_window.pc_pairs.reviews()
        assert review['name'] == 'Handy Windows Guest' and review['check'] in hub.job.note
        assert service_window.pc_pairs.decide(review['id'], True)
        until(lambda: hub.job is None)
        if not files_only:
            viewer = hub.viewers[remote]
            assert viewer.temporary and viewer.interactive and viewer.desktop.split_input
            assert '临时' in viewer.window.title() and '临时' in hub.details(remote)[-1]
            assert not viewer.reconnect_option.get()
            files, = [w for w, title, *_ in viewer.toolbar.buttons if title == '文件传输']
            assert not files.instate(['disabled'])
            files.invoke()
        assert remote in hub.transfers
        panel = hub.transfers[remote]
        visit = panel.visit
        assert visit
        until(lambda: panel.job is None)
        assert panel.page and panel.page.is_places and not panel.writable
        if not files_only:
            assert viewer.job.peer.visit is visit
            panel.close()
            assert not visit.borrow().cancelled.is_set()
            assert hub.current_viewer is viewer and viewer.foreground
            if viewer._recovery is not None:
                assert files.instate(['disabled'])
                files.invoke()
                assert remote not in hub.transfers
            until(lambda: viewer.frame and not viewer.desktop.waiting_for_frame and viewer._recovery is None)
            assert not files.instate(['disabled'])
            files.invoke()
            panel = hub.transfers[remote]
            assert panel.visit is visit
            until(lambda: panel.job is None)
            viewer.close()
            assert not panel.page and not hub.retries and not hub.viewers
            assert '临时访问已结束' in panel.note.get()
            panel.reload()
            assert not panel.job and '临时访问已结束' in panel.note.get()
        else:
            hub.start('desktop')
            assert not hub.job and '临时' in hub.note.get()
        panel.close()
        assert visit.borrow().cancelled.is_set()
        assert not hub.transfers and not hub.known and not hub.book.exists()
        assert not (controller_data/'credentials'/'pc-client.key').exists()
        assert not service_window.pc_pairs.path.exists()
        print('In-memory only guest and UI discovery OK', 'file-only' if files_only else 'desktop + files')


if __name__ == '__main__':
    run()
    run(True)
