"""Apple 69 / Windows desktop offers with disposable controller and receiver keys."""
from concurrent.futures import ThreadPoolExecutor
import secrets
import socket
import sys
import time
from unittest.mock import Mock

import pytest

from tests.test_android_pc import host
from tests.test_office_server import receive, send
from tests.test_pc_multi_windows import WIN, MAC, picker
from windows import pc_client as pc, pc_pairing, pc_ui
from windows.pc_desktop import configuration

ACK = {'type': 'desktop_released'}


def refusal(**overrides):
    return dict({'type': 'error', 'code': -3, 'reason': 'desktop_active',
                 'release': secrets.token_urlsafe(32)}, **overrides)


def read_offer(peer, message, config=None):
    with pytest.raises(pc.SessionBusy) as caught:
        pc.Channel.decode(pc.Channel.encode(message)[4:], desktop_offer=True)
    error = caught.value
    assert not pc.transient(error)
    return error.desktop_offer(peer, config or configuration())


def admitted(root, pin='b'*64):
    peer = pc.Peer(root, WIN)
    peer.public_id = pc_pairing.public_id(pc_pairing.identity(root))
    peer.fingerprint, peer.phase = pin, 'auth'
    pc_pairing.write_map(peer.book, {WIN: pin})
    return peer


@pytest.mark.parametrize('overrides', [
    {'reason': 'approval_pending'}, {'reason': 'transfer_active'}, {'reason': 'desktop_transition'},
    {'reason': 'controller_active'}, {'reason': 'temporary_access'}, {'reason': None},
    {'reason': 'unknown'}, {'extra': True}, {'release': 'a'*42}, {'release': 'x'*43+'='},
    {'release': 'a'*42+'/'}, {'release': None}, {'release': True}, {'release': []},
])
def test_no_command_for_ineligible_or_malformed_conflict(tmp_path, overrides):
    assert read_offer(admitted(tmp_path), refusal(**overrides)) is None


@pytest.mark.parametrize('case', ['resume', 'first', 'renew', 'guest', 'view', 'control', 'frame'])
def test_no_command_without_new_saved_controlled_desktop(tmp_path, case):
    p, cfg = admitted(tmp_path), configuration()
    if case == 'resume':
        p.resume_pin = p.fingerprint
    if case == 'first':
        p._approval = ((p.address, p.port), p.fingerprint, p.public_id)
    if case == 'renew':
        p.renewal = (p.address, p.fingerprint, p.public_id)
    if case == 'guest':
        p.temporary = True
    if case == 'view':
        cfg['input'] = False
    if case == 'control':
        cfg['display'] = False
    if case == 'frame':
        p.phase = 'frame'
    assert read_offer(p, refusal(), cfg) is None


@pytest.mark.parametrize('case', ['address', 'port', 'new-key', 'new-pin', 'guest', 'expired', 'cancel'])
def test_modified_context_cannot_open_release_socket(tmp_path, monkeypatch, case):
    p = admitted(tmp_path)
    offer = read_offer(p, refusal())
    new = pc.Peer(tmp_path, WIN)
    if case == 'address':
        new.address = MAC
    if case == 'port':
        new.port += 1
    if case == 'new-key':
        path = tmp_path / 'credentials' / 'pc-client.key'
        path.write_bytes(secrets.token_bytes(32))
    if case == 'new-pin':
        pc_pairing.write_map(p.book, {WIN: 'f'*64})
    if case == 'guest':
        new.temporary = True
    if case == 'expired':
        offer.expires = 0
    if case == 'cancel':
        new.cancel()
    connect = Mock(side_effect=AssertionError)
    monkeypatch.setattr(socket, 'create_connection', connect)
    with pytest.raises(pc.PeerError):
        new.release_desktop(offer)
    with pytest.raises(pc.PeerError):
        pc.Peer(tmp_path, WIN).connect('desktop-release-v1', session=secrets.token_urlsafe(32))
    connect.assert_not_called()


@pytest.mark.parametrize('case', ['keep', 'only', 'connect', 'changed', 'expired', 'dropped', 'extra',
                                  'wrong', 'denied', 'replaced', 'resumed', 'read-only', 'deadline'])
def test_hub_two_step_pinned_release_and_no_replay(tmp_path, monkeypatch, case):
    # The address stays a documentation-only address in the picker. The fake
    # transport is the sole outgoing endpoint, with an independent TLS socket
    # per admission. The final admission can lose a race to a third viewer.
    tls, pin = host(tmp_path, 'test-apple')
    original = admitted(tmp_path, pin)
    hub = picker(tmp_path)
    hub.connect_button = Mock()
    message = refusal(reason='desktop_paused' if case == 'only' else 'desktop_active')
    token = message['release']
    real_connect = socket.create_connection
    observed, dials = [], []
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(5)

        def dial(endpoint, **kwargs):
            assert endpoint == (WIN, pc.PORT)
            dials.append(endpoint)
            return real_connect(server.getsockname(), **kwargs)

        monkeypatch.setattr(socket, 'create_connection', dial)
        monkeypatch.setattr(pc_ui.pc_pairing, 'windows_name', lambda: 'Synthetic')
        monkeypatch.setattr(pc.device_profiles, 'warm_up', lambda: None)

        def serve(index):
            raw, _ = server.accept()
            with raw, tls.wrap_socket(raw, server_side=True) as wire:
                wire.settimeout(3)
                nonce = secrets.token_urlsafe(32)
                send(wire, dict(type='hello', host=pin, nonce=nonce))
                if case == 'deadline' and index == 1:
                    with pytest.raises((OSError, EOFError)):
                        receive(wire)
                    return
                kind, auth = receive(wire)
                assert kind == b'J' and auth['key'] == original.public_id
                pc_pairing.verify(auth, pin, nonce)
                observed.append(auth['codec'])
                if index != 1:
                    assert auth['codec'] == 'adaptive-v3' and 'session' not in auth
                    assert receive(wire)[1]['type'] == 'config'
                    send(wire, message if index == 0 else refusal())
                else:
                    assert wire.selected_alpn_protocol() is None
                    assert auth['codec'] == 'desktop-release-v1' and auth['session'] == token
                    assert set(auth) == {'type', 'key', 'signature', 'name', 'codec', 'session'}
                    if case == 'dropped':
                        return
                    if case == 'replaced':
                        pc_pairing.write_map(original.book, {WIN: 'e'*64})
                    send(wire, {'extra': dict(ACK, extra=True), 'wrong': {'type': 'done'},
                                'denied': {'type': 'error', 'code': -4}}.get(case, ACK))

        def collect():
            assert hub.job and hub.job.done.wait(5)
            hub.poll()
            assert hub.job is None and not hub.retries and token not in hub.note.get()

        first = pool.submit(serve, 0)
        resume = (pc_ui.Reconnect(WIN, pin, configuration(), True, False, public_id=original.public_id)
                  if case == 'resumed' else None)
        hub.start('desktop', control=case != 'read-only', resume=resume)
        collect()
        first.result()
        assert len(dials) == 1
        if case in ('resumed', 'read-only'):
            assert hub.busy_offer is None
            return
        offer = hub.busy_offer
        assert offer is not None and token not in repr(offer)
        assert ('后台' if case == 'only' else '正在使用') in hub.note.get()
        hub.transfers['other-window'] = Mock(address=WIN)
        assert not hub._current_offer(offer)
        del hub.transfers['other-window']
        hub.recover_button.configure.assert_called_with(text='处理占用')
        if case in ('keep', 'changed', 'expired'):
            if case == 'keep':
                hub._clear_offer()
            if case == 'changed':
                hub.address.set(MAC)
                hub._target_changed()
                hub.address.set(WIN)
            if case == 'expired':
                offer.expires = 0
                hub.window.after.call_args_list[0].args[1]()
            hub.start('desktop', release=offer)
            assert hub.job is None and hub.busy_offer is None and len(dials) == 1
            return
        if case == 'deadline':
            original_stage = pc.Peer.stage

            def expiry(peer, stage):
                if stage == 'auth':
                    offer.expires = 0
                original_stage(peer, stage)

            monkeypatch.setattr(pc.Peer, 'stage', expiry)
        second = pool.submit(serve, 1)
        third = pool.submit(serve, 2) if case == 'connect' else None
        hub.start('release' if case == 'only' else 'desktop', release=offer)
        collect()
        second.result()
        if third:
            third.result()
        assert len(dials) == (3 if third else 2)
        assert hub.busy_offer is None and not hub.renewal
        if case == 'only':
            assert hub.note.get() == '已断开原桌面'
        elif case == 'connect':
            assert '正在使用' in hub.note.get()
        elif case in ('extra', 'dropped', 'wrong'):
            assert '未能确认' in hub.note.get()
        elif case == 'denied':
            assert '状态已变化' in hub.note.get()
        else:
            assert '已变化' in hub.note.get()
        with pytest.raises(pc.PeerError):
            pc.Peer(tmp_path, WIN).release_desktop(offer)
        assert len(dials) == (3 if third else 2)


def test_disconnect_is_terminal_on_both_lanes():
    with pytest.raises(pc.DesktopEnded) as caught:
        pc.Channel.decode(pc.Channel.encode({'type':'disconnect'})[4:], desktop_stream=True)
    assert not pc.transient(caught.value)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows Tk theme')
def test_real_hidden_confirmation_opens_cancels_and_routes_each_action(tmp_path, monkeypatch, request):
    """Exercise the actual ttk labels, buttons and modal lifecycle without a network."""
    import gc
    import tkinter as tk
    from tkinter import ttk
    from windows import host_ui, pc_notice_ui
    monkeypatch.setattr(host_ui, 'watch_captions', lambda _: None)
    monkeypatch.setattr(pc_notice_ui, 'reduced_motion', lambda: True)
    monkeypatch.setattr(pc.Peer, 'desktop_owner', lambda *_: '书房平板')
    monkeypatch.setattr(pc.Peer, 'connect', lambda *_a, **_kw: pytest.fail('unexpected network'))
    gc.collect()  # Keep retirement of any previous hidden Tk session ahead of Tcl startup.
    # After the test frame releases hub, widgets and callbacks, retire the
    # Tcl interpreter on its creator thread before any receiver threads run.
    request.addfinalizer(gc.collect)
    root = tk.Tk()
    root.withdraw()
    try:
        hub = picker(tmp_path)
        hub.window = root
        root.handy_theme = pc_ui.Theme(root, 1.25)
        hub.start = Mock()
        hub.device_label = lambda _: '工作电脑'
        hub.connect_button = Mock()
        for name, mode in [('返回', None), ('断开并连接', 'desktop')]:
            hub.busy_offer = offer = read_offer(admitted(tmp_path), refusal())
            hub._confirm_release(offer)
            assert hub._owner_job.done.wait(2)
            hub._poll_owner()
            box = hub.busy_dialog
            box.withdraw()
            root.update_idletasks()
            buttons = {w.cget('text'): w for row in box.winfo_children() for w in row.winfo_children()
                       if isinstance(w, ttk.Button)}
            assert set(buttons) == {'返回', '断开并连接'}
            assert box.explanation.cget('text') == '「书房平板」正在控制「工作电脑」。继续将断开它的桌面连接。'
            assert box.back is buttons['返回']
            assert box.winfo_reqwidth() <= 720
            hub._confirm_release(offer)
            assert hub.busy_dialog is box
            hub.start.assert_not_called()
            buttons[name].invoke()
            if mode is None:
                hub.start.assert_not_called()
                assert hub.busy_dialog is hub.busy_offer is None
            else:
                buttons[name].invoke()  # Repeated activation is a no-op while connecting.
                hub.start.assert_called_once_with(mode, release=offer)
                hub.start.reset_mock()
                hub._clear_offer()
            assert not box.winfo_exists()
    finally:
        root.destroy()
