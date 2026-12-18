"""Opt-in Windows UI → loopback TLS test with synthetic keys, frames and input.

Run as python -m tests.temporary_roundtrip. The workspace is invisible and all
listeners are bound to 127.0.0.1 on OS-assigned ports. Never launch Sunshine.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
import socket
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

from tests.host_home_smoke import invisible
from tests.test_office_server import service
from tests.test_office_session_v2 import FakeDisplay
from tests.test_pc_permissions import scoped
from windows import device_profiles, devices_ui, host, network_access, pc_pairing, pc_share
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


def run():
    if not __debug__:
        raise RuntimeError('Run without optimization')
    bind, connect = socket.socket.bind, socket.socket.connect

    def loopback(current, endpoint):
        assert endpoint[:2] == ('127.0.0.1', 0)
        return bind(current, endpoint)

    def local(current, endpoint):
        assert endpoint[0] == '127.0.0.1'
        return connect(current, endpoint)

    def forbidden(*_args, **_kwargs):
        raise AssertionError('No real receiver, network grant or input in this test')

    with ExitStack() as guards:
        data = Path(guards.enter_context(tempfile.TemporaryDirectory()))
        for obj, key, callback in (
            (socket.socket, 'bind', loopback), (socket.socket, 'connect', local), (socket.socket, 'sendto', forbidden),
            (host, 'TrayIcon', None), (host, 'local_addresses', lambda: ['10.1.0.1']),
            (host.HostRuntime, 'start', forbidden), (host.HostRuntime, 'probe_local_address', lambda *_: None),
            (tk.Tk, 'readprofile', lambda *_: None), (pc_share, 'TemporaryRule', forbidden),
            (device_profiles, 'local_kind', lambda:'laptop'), (device_profiles, 'warm_up', lambda:None),
            (devices_ui.Devices, 'discover_once', lambda *_:None), (pc_share, 'pad_bounds', lambda *_:None),
            (host.messagebox, 'askyesno', lambda *a, **kw: True), (network_access, 'packaged', lambda: False),
        ):
            guards.enter_context(patch.object(obj, key, callback) if callback else patch.object(obj, key))
        initial = guards.enter_context(contextmanager(service.__wrapped__)(data))
        regular, _, _, captures, inputs, *_ = initial
        scoped(initial, pc_pairing.Access())
        original = regular.pc_pairs.path.read_bytes()
        runtime = host.HostRuntime(data/'not-used.exe', data)
        runtime.office = regular

        class Local(pc_share.OneSessionReceiver):
            def __init__(self, data, bind, peer, **kw):
                assert bind == '10.1.0.1' and peer == '10.1.0.2'
                super().__init__(data, '127.0.0.1', '127.0.0.1', port=0, **kw,
                                 capture_factory=regular.capture_factory, input_factory=regular.input_factory,
                                 display_factory=lambda _: FakeDisplay(), readonly_display_factory=lambda _: FakeDisplay())

        guards.enter_context(patch.object(pc_share, 'OneSessionReceiver', Local))
        root = tk.Tk()
        invisible(root)
        errors = []
        root.report_callback_exception = lambda _t, err, _tb: errors.append(err)
        app = host.Companion(root, runtime)
        guards.callback(lambda: None if app.closed else root.destroy())
        app.network = network_access.NetworkAccess(data, command=forbidden)
        home, temp = app.home, app.temporary
        home.select_page('share')
        home.temporary_tab.invoke()
        temp.peer.delete(0, 'end')
        temp.peer.insert(0, '10.1.0.2')
        temp.minutes.set('13')
        temp.mode.current(1)
        temp.files.current(2)
        temp.changed()
        root.geometry('1100x720+30000+30000')
        root.deiconify()

        def until(predicate, limit=7):
            end = time.monotonic() + limit
            while not predicate():
                assert time.monotonic() < end, 'Timed out during synthetic roundtrip'
                root.update()
                assert not errors, errors
                time.sleep(.01)

        pool = guards.enter_context(ThreadPoolExecutor(2))
        guards.callback(runtime.stop)
        home.toggle.invoke()
        until(lambda: temp.server is not None)
        server = temp.server
        assert regular._listener is None and app.network.paused()
        assert server.seconds == 780 and not server.scope.clipboard and server.scope.control
        guest = Peer(data/'guest', server.host, server.port)
        guards.callback(guest.cancel)
        prompts = []
        pairing = pool.submit(guest.prepare, prompts.append)
        until(lambda: temp.review and not temp.yes.instate(['disabled']))
        assert prompts and temp.code['text'] in prompts[0]
        temp.yes.invoke()
        until(pairing.done)
        pairing.result()
        desktop = Desktop(guest, ack_on_paint=True, device_hints=True)
        running = pool.submit(desktop.run, configuration('office'))
        until(lambda: running.done() or not desktop.frames.empty())
        if running.done():
            running.result()
        seq, frame, _ = desktop.frames.get_nowait()
        assert frame.size == (80, 80) and desktop.presented(seq)
        desktop.send({'type':'key','code':65,'down':True})
        until(lambda: inputs and inputs[0].events and temp.test_pad.winfo_ismapped())
        assert captures and inputs[0].events[0]['code'] == 65
        assert guest.temporary and not guest.book.exists()
        other = guest.visit.borrow()
        try:
            other.device_name(guest.fingerprint)
        except PeerError:
            pass
        else:
            raise AssertionError('Guest reached the device directory')
        assert other.places().roots[0].key == 'transfer'
        path = guest.data/'test.txt'
        path.write_text('private fixture', encoding='utf8')
        other.upload(path, lambda *_:None)
        assert path.read_bytes() == (data/'Transfers'/path.name).read_bytes()
        home.toggle.invoke()
        # The shared input arbiter releases this owner's exact key, not the entire driver.
        until(lambda: not temp.active and running.done() and len(inputs[0].events) >= 2)
        assert inputs[0].events[-1] == dict(type='key', code=65, down=False)
        assert not runtime.office and server.ended.is_set() and server._listener is None
        assert regular.pc_pairs.path.read_bytes() == original
        print('Real Tk controls and loopback TLS: temporary guest, synthetic frame, key, file and stop OK')
        temp.devices.current(1)
        temp.mode.current(2)
        temp.changed()
        home.toggle.invoke()
        until(lambda: temp.server is not None)
        server = temp.server
        assert not server.scope.view and not server.scope.control and not temp.review
        pinned = Peer(data/'client', server.host, server.port)
        assert not pinned.places().roots[0].writable
        app.on_tray_action('exit')
        until(lambda: app.closed)
        assert server.ended.is_set() and server._listener is None and not runtime.office
        assert app.network.paused() and regular.pc_pairs.path.read_bytes() == original
        assert not errors, errors
        print('Paired key: read-only files, tray exit, paused autostart, unchanged permanent grants OK')


if __name__ == '__main__':
    run()
