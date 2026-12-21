"""Exercise the actual PC approval UI against Apple-shaped TLS requests.

Run on an isolated Tk desktop with python -m tests.pc_approval_roundtrip.
Only disposable identities, an OS-assigned loopback listener, test pixels and a
mock Win32 sink are used. No real receiver, clipboard, input or firewall calls.
"""
from contextlib import contextmanager, ExitStack
import ctypes
import hashlib
from pathlib import Path
import socket
import tempfile
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from tests.host_home_smoke import invisible
from tests.test_ipad_windows_session import _Tablet, _json, _present
from tests.test_office_server import send, service
from tests.test_office_session_v3 import setup
from windows import device_profiles, devices_ui, host, log_viewer, network_access
from windows.office_input import INPUT, NativeInput, OfficeInput
from windows.pc_desktop import Decoder
from windows.pc_pairing import Access

VIEW = Access()
CONTROL = Access(control=True)
ALL = Access(control=True, files=True, clipboard=True)


def children(widget, kind):
    for child in widget.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from children(child, kind)


def button(widget, title):
    match, = [b for b in children(widget, ttk.Button) if b['text'].strip() == title]
    return match


class PrivateDialog(tk.Toplevel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        invisible(self)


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

    def forbidden(*args, **kwargs):
        raise AssertionError('Unexpected system operation')

    packets, moves = [], []

    def synthetic(count, values, size):
        assert size == ctypes.sizeof(INPUT)
        for value in values:
            if value.type == 0:
                packets.append(('mouse', value.mi.dwFlags))
            else:
                stroke = value.ki
                scan = stroke.dwFlags & 8
                extended = stroke.dwFlags & 1
                if scan:
                    assert not stroke.wVk
                    code = 0x100 | stroke.wScan | (0x80 if extended else 0)
                else:
                    assert stroke.wVk in (91, 92) and extended
                    code = stroke.wVk
                packets.append((code, not bool(stroke.dwFlags & 2)))
        return count

    def fake_input():
        driver = NativeInput(send_input=synthetic, absolute_move=lambda x, y: moves.append((x, y)) or True,
                             screen_size=lambda: (80, 80))
        assert driver._user32 is None
        return OfficeInput(driver)

    with ExitStack() as guards:
        data = Path(guards.enter_context(tempfile.TemporaryDirectory()))
        for obj, name, callback in (
            (socket.socket, 'bind', loopback), (socket.socket, 'connect', local), (socket.socket, 'sendto', forbidden),
            (host, 'TrayIcon', None), (host, 'local_addresses', lambda: ['127.0.0.1']),
            (host.HostRuntime, 'start', forbidden), (host.HostRuntime, 'pending', lambda _: []),
            (host.Companion, 'auto_start', lambda _: None), (network_access, 'packaged', lambda: False),
            (devices_ui.Devices, 'discover_once', lambda _: None), (device_profiles, 'local_kind', lambda: 'laptop'),
            (device_profiles, 'warm_up', lambda: None), (tk.Tk, 'readprofile', lambda *_: None),
            (tk, 'Toplevel', PrivateDialog), (host.messagebox, 'showwarning', forbidden),
            (host.messagebox, 'showerror', forbidden),
        ):
            guards.enter_context(patch.object(obj, name, callback) if callback else patch.object(obj, name))
        fixture = guards.enter_context(contextmanager(service.__wrapped__)(data))
        receiver = fixture[0]
        setup(receiver)
        receiver.input_factory = fake_input
        runtime = host.HostRuntime(data/'not-used.exe', data)
        runtime.office = receiver
        receiver.file_grants = runtime.file_grants
        guards.callback(runtime.stop)
        gate = runtime.file_grants.reviewing
        pairs = receiver.pc_pairs
        root = tk.Tk()
        invisible(root)
        guards.callback(root.destroy)
        errors = []
        root.report_callback_exception = lambda _t, err, _tb: errors.append(err)
        app = host.Companion(root, runtime)
        root.geometry('1100x720+30000+30000')
        root.deiconify()

        def until(predicate, limit=5):
            end = time.monotonic() + limit
            while True:
                root.update()
                assert not errors, errors
                if predicate():
                    break
                assert time.monotonic() < end, 'Synthetic approval timed out'
                time.sleep(.01)

        def pair(tablet, result, during=None):
            old = pairs.devices().get(tablet.public.hex())
            with tablet.channel('pair') as (sock, _, certificate, signature):
                until(pairs.reviews)
                rows = runtime.approval_requests()
                review, = rows
                digits = hashlib.sha256(signature).digest()[:6].hex().upper()
                assert review['check'] == ' '.join(digits[i:i+4] for i in (0, 4, 8))
                app.update_requests(rows)
                until(lambda: app.approval_prompt)
                dialog, form = app.approval_window, app.pc_access
                assert gate.is_set() and dialog and form
                assert form.access() == (pairs.require(tablet.public) if old else ALL)
                assert not form.temporary.get()
                assert pairs.devices().get(tablet.public.hex()) == old
                if old:
                    assert form.access() == VIEW
                    controls = list(children(dialog, tk.Checkbutton))
                    assert [c['state'] for c in controls] == ['normal', 'disabled', 'disabled', 'disabled']
                if during:
                    during()
                if result == VIEW:
                    button(dialog, '仅显示').invoke()
                    assert form.access() == VIEW and form.clipboard['state'] == 'disabled'
                    if not old:
                        controls = list(children(dialog, tk.Checkbutton))
                        controls[0].invoke()
                        assert form.confirm.instate(['disabled'])
                        button(dialog, '仅显示').invoke()
                if result:
                    assert not form.confirm.instate(['disabled'])
                    assert form.access() == result
                button(dialog, '允许连接' if result else '拒绝').invoke()
                assert not app.approval_prompt and not gate.is_set()
                until(lambda: not app.working)
                _json(sock, 'paired' if result else 'denied')
                if result:
                    tablet.pin = certificate
                    assert pairs.require(tablet.public) == result
                else:
                    assert pairs.devices().get(tablet.public.hex()) == old
            until(lambda: not pairs.pending)

        @contextmanager
        def screen(tablet, *, control=True, expected=CONTROL):
            with ExitStack() as channels:
                primary, nonce, *_ = channels.enter_context(tablet.channel('adaptive-v4'))
                send(primary, dict(type='config', role='display', display=True, input=control,
                                   strategy='office', width=1920, height=1080, rate_kbps=4096,
                                   video=False, adapt=False))
                ready = _json(primary, 'ready')
                assert ready['platform'] == 'windows' and not pairs.reviews()
                caps = set(ready['capabilities'])
                assert ('files-v2' in caps) == expected.files
                assert ('clipboard-v1' in caps) == (expected.clipboard and control)
                secondary = None
                if control and expected.control:
                    assert {'input', 'input-v1'} <= caps
                    secondary, *_ = channels.enter_context(tablet.channel('input-v1', session=nonce))
                    _json(secondary, 'input_ready')
                else:
                    assert not caps.intersection({'input', 'input-v1'})
                    with tablet.channel('input-v1', session=nonce) as (denied, *_):
                        assert _json(denied, 'error')['code'] < 0
                assert _json(primary, 'state')['display']
                _present(primary, Decoder(), (0, 0, False))
                yield secondary, nonce
            until(lambda: not receiver._viewer and not receiver._split_sessions)

        tablet = _Tablet(fixture)
        with tablet.channel('pair'):
            until(pairs.reviews)
            app.update_requests(runtime.approval_requests())
            until(lambda: app.approval_prompt and gate.is_set())
        until(lambda: not app.approval_prompt and not gate.is_set() and not pairs.pending, limit=3)
        assert not pairs.devices()
        pair(tablet, None)
        pair(tablet, VIEW)
        pair(tablet, VIEW)
        assert not packets and not moves
        with screen(tablet, expected=VIEW):
            assert '未授权键鼠' in log_viewer._pc_summary(runtime)
        assert not packets and not moves
        print('Tk + signed Apple fixture: cancel, deny, narrow to view, review again, reject input attachment OK')

        app.home.select_page('access')
        page = app.home.access
        page.reload()
        page.choose('pc:' + tablet.public.hex())
        switches = list(children(page.detail, ttk.Checkbutton))
        assert len(switches) == 4

        def confirm(title, text, **options):
            assert title == '更改设备权限' and '键盘与鼠标' in text and options['default'] == 'no' and gate.is_set()
            return True

        with patch.object(host.messagebox, 'askyesno', confirm):
            switches[1].invoke()
        assert not gate.is_set() and pairs.require(tablet.public) == CONTROL
        with screen(tablet, control=False):
            assert '控制端选择仅显示' in log_viewer._pc_summary(runtime)
        assert not packets and not moves

        with screen(tablet) as (side, previous):
            until(lambda: '独立输入通道已连接' in log_viewer._pc_summary(runtime))
            state = receiver.pc_input_status
            app.open_logs()
            logs = app.logs_window
            until(lambda: any('尚未收到' in w['text'] for w in children(logs, ttk.Label)))
            send(side, dict(type='move_abs', x=12, y=25))
            until(lambda: moves)
            assert moves == [(12, 25)]
            for mouse in (1, 3):
                for down in (True, False):
                    send(side, dict(type='pointer_button', x=12, y=25, button=mouse, down=down))
            expected = [('mouse', flags) for flags in (0x8003, 0x8005, 0x8009, 0x8011)]
            # Independent Mac-shaped Set 1 positions and extended Win key, never sent to the OS.
            for chord in ((0x11d, 0x12e), (91, 0x113), (0x138, 0x1cb), (0x138, 0x10f),
                          (0x19d, 0x136), (0x1b8, 0x12a), (92, 0x114)):
                for down, keys in ((True, chord), (False, reversed(chord))):
                    for code in keys:
                        send(side, dict(type='key', code=code, down=down))
                        expected.append((code, down))
            until(lambda: len(packets) >= len(expected) and state.counts() == (33, 33, 0))
            assert packets == expected
            until(lambda: any('提交 33' in w['text'] for w in children(logs, ttk.Label)))
            area, = children(logs, tk.Text)
            assert '提交 33' not in area.get('1.0', 'end')
            logs.destroy()
            print('Reconnect + input-v1: move, L/R clicks, Ctrl+C, Win+R, Alt+Left, Alt+Tab, L/R modifiers')
            print('33 received, 33 accepted by synthetic Win32 sink, no failed calls, live status separate from log')
            send(side, dict(type='key', code=0x11d, down=True))
            until(lambda: packets[-1] == (0x11d, True))

            def challenge():
                until(lambda: packets[-1] == (0x11d, False))
                assert '已暂停' in log_viewer._pc_summary(runtime)
                count = len(packets)
                send(side, dict(type='key', code=0x11c, down=True))
                send(side, dict(type='key', code=0x11c, down=False))
                until(lambda: state.counts()[0] == 36)
                assert len(packets) == count

            pair(_Tablet(fixture), None, during=challenge)
            send(side, dict(type='key', code=0x12a, down=True))
            until(lambda: packets[-1] == (0x12a, True))
        assert packets[-1] == (0x12a, False)
        count = len(packets)
        with screen(tablet) as (side, current):
            assert current != previous and not pairs.reviews()
            assert receiver.pc_input_status.counts() == (0, 0, 0)
            for down in (True, False):
                send(side, dict(type='key', code=0x113, down=down))
            until(lambda: len(packets) >= count+2)
            assert packets[count:] == [(0x113, True), (0x113, False)]
        print('Concurrent visitor review blocked existing input, released held keys, reconnect did not replay input')

        fresh = _Tablet(fixture)
        pair(fresh, ALL)
        with screen(fresh, expected=ALL):
            entry, = runtime.file_grants.entries()
            assert entry[0] == ('pc', fresh.public) and entry[1].writable and entry[2] is None
            assert receiver.pc_input_status.counts() == (0, 0, 0)
        assert not errors
        print('First reviewed desktop includes host-bound disk access, input, files and clipboard')


if __name__ == '__main__':
    run()
