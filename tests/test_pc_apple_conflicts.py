"""Apple 60 conflict replies and local close races, with disposable peers only."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import threading
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_multi_windows import WIN, picker
from tests.test_pc_remote import approved, wait_for
from tests.test_pc_viewer_tabs import session
from windows import pc_client as pc, pc_ui
from windows.pc_desktop import Desktop, configuration


CONFLICTS = {
    'host_locked': '暂时无法接入这台 Mac',
    'desktop_active': '正在使用',
    'desktop_paused': '后台',
    'controller_active': '键鼠',
    'approval_pending': '核对',
    'temporary_access': '临时',
    'transfer_active': '文件',
    'desktop_transition': '释放',
}


def rejection(reply, *, opening=True):
    raw = pc.Channel.encode(dict(type='error', **reply))[4:]
    with pytest.raises(pc.PeerError) as caught:
        pc.Channel.decode(raw, desktop_offer=opening)
    return caught.value


@pytest.mark.parametrize('reason,part', CONFLICTS.items())
def test_only_signed_display_reply_has_specific_feedback(reason, part):
    fields = dict(code=-3, reason=reason, message='do-not-display')
    exc = rejection(fields)
    assert isinstance(exc, pc.HostLocked if reason == 'host_locked' else pc.SessionBusy)
    assert part in pc_ui.connection_error(exc, 'auth')
    assert not pc.transient(exc) and 'do-not-display' not in str(exc)
    for wrong in (dict(fields, code=-2), dict(fields, code=-4)):
        assert isinstance(rejection(wrong), pc.AuthorizationRequired if wrong['code'] == -2 else pc.AccessRevoked)
    assert '占用' in str(rejection(fields, opening=False))


@pytest.mark.parametrize('fields', [{}, {'reason': []}, {'reason': {}}, {'reason': 1},
                                    {'reason': 'injected_value'}, {'reason': None},
                                    {'message': 'desktop_transition'}])
def test_legacy_and_unrecognized_reasons_are_generic_and_not_a_manual_retry(fields):
    error = rejection(dict(code=-3, **fields))
    assert isinstance(error, pc.SessionBusy) and not pc.transient(error)
    assert '占用' in str(error) and 'injected' not in str(error)
    assert error.possible_release is ('reason' not in fields)


@pytest.mark.parametrize('code', ['-3', -3.0, True])
def test_wrong_code_type_cannot_select_a_conflict(code):
    exc = rejection(dict(code=code, reason='desktop_transition'))
    assert not isinstance(exc, pc.SessionBusy) and not pc.transient(exc)


def test_apple60_tls_reasons_never_retry_an_owner_or_request_pairing(service, monkeypatch):
    host = service[0]
    setup_display(host)
    original = approved(service)
    current = {}

    async def blocked(writer, lock, encoder, closing, ready, view):
        await host._write(writer, lock, b'J', dict(type='error', code=-3, **current))
        await closing.wait()

    monkeypatch.setattr(host, '_frames_v2', blocked)
    with ThreadPoolExecutor(1) as pool:
        for reason, expected in [*CONFLICTS.items(), ('other', '占用'), (None, '占用')]:
            current.clear()
            if reason is not None:
                current.update(reason=reason)
            for resume in (False, True):
                peer = pc.Peer(original.data, original.address, original.port,
                               resume_pin=original.fingerprint if resume else None)
                peer.expected_public_id = original.public_id
                desk = Desktop(peer, split=False)
                with pytest.raises(pc.PeerError) as result:
                    pool.submit(desk.run, configuration()).result(timeout=5)
                exc = result.value
                assert expected in pc_ui.connection_error(exc, 'auth'), reason
                assert pc.transient(exc) == (resume and reason in (None, 'desktop_transition')), reason
                assert not host.pc_pairs.reviews() and desk.frames.empty()
                wait_for(lambda: host._viewer is None)


@pytest.mark.parametrize('running', [True, False])
def test_active_close_retires_matching_retry_without_stopping_files_or_another_host(tmp_path, running):
    hub, viewer, other = session(tmp_path)
    hub.embedded = True
    address = viewer.address
    hub.transfers[address] = transfer = Mock(visit=None)
    plan = pc_ui.Reconnect(address, 'a'*64, configuration(), True, False)
    attempt = pc_ui.Retry(plan)
    if running:
        attempt.job = Mock()
    else:
        attempt.timer = 'old-timer'
    hub.retries[address] = attempt
    hub.retries[other.address] = second = Mock()
    hub.viewer_closed(viewer, '已断开')
    assert address not in hub.retries and address not in hub.viewers
    if running:
        attempt.job.peer.cancel.assert_called_once()
    else:
        hub.window.after_cancel.assert_called_once_with('old-timer')
    assert hub.viewers[other.address] is other and hub.retries[other.address] is second
    assert not second.mock_calls and not transfer.mock_calls
    # A stale close cannot cancel a new connection to the same device.
    hub.viewers[address] = replacement = Mock()
    hub.retries[address] = retry = Mock()
    hub.viewer_closed(viewer, 'old')
    assert hub.viewers[address] is replacement and not retry.mock_calls


def test_double_open_reuses_existing_tab_and_pending_start(tmp_path, monkeypatch):
    hub = picker(tmp_path)
    jobs = []
    def start(peer, fn):
        job = SimpleNamespace(peer=peer, done=threading.Event())
        jobs.append(job)
        return job
    monkeypatch.setattr(pc_ui, 'Job', start)
    hub.start('desktop')
    hub.start('desktop')
    assert len(jobs) == 1
    hub.cancel()
    assert jobs[0].peer.cancelled.is_set()
    hub.start('desktop')
    assert len(jobs) == 2 and not jobs[-1].peer.cancelled.is_set()
    hub.cancel()
    hub.viewers[WIN] = existing = Mock()
    hub.switch = Mock()
    hub.start('desktop')
    hub.switch.assert_called_once_with(existing)
    assert len(jobs) == 2


def test_cancelled_first_frame_or_retry_cannot_open_a_new_window(tmp_path):
    hub = picker(tmp_path)
    hub.embedded = True
    hub.open_viewer = Mock()
    peer = pc.Peer(tmp_path, WIN)
    peer.cancel()
    desk = Desktop(peer)
    desk.frames.put(object())
    job = SimpleNamespace(peer=peer, done=threading.Event(), note='frame')
    hub.job, hub.desktop, hub.config = job, desk, configuration()
    hub.poll()
    assert not hub.open_viewer.called
    hub.job = hub.desktop = None
    hub.retries[WIN] = pc_ui.Retry(pc_ui.Reconnect(WIN, 'a'*64, configuration(), True, False),
                                   job=job, desktop=desk)
    hub.poll_retries()
    assert not hub.open_viewer.called


def test_manual_close_wakes_both_tls_owners_and_preserves_identity(service, monkeypatch):
    host = service[0]
    setup_display(host)
    original = approved(service)
    reviews = host.pc_pairs.reviews
    with ThreadPoolExecutor(2) as pool:
        for _ in range(3):
            peer = pc.Peer(original.data, original.address, original.port)
            desk = Desktop(peer, ack_on_paint=True)
            task = pool.submit(desk.run, configuration())
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert peer.fingerprint == original.fingerprint and desk.split_input
            secondary = peer.input_peer
            a, b = desk.wake, desk.input_wake
            main, side = Mock(wraps=a.notify), Mock(wraps=b.notify)
            monkeypatch.setattr(a, 'notify', main)
            monkeypatch.setattr(b, 'notify', side)
            try:
                desk.cancel()
                assert main.called and side.called
                assert peer.cancelled.is_set() and secondary.cancelled.is_set()
            finally:
                peer.cancel()
            task.result(timeout=4)
            assert peer.sock.fileno() < 0 and secondary.sock.fileno() < 0
            assert not reviews()
            wait_for(lambda: host._viewer is None)


def test_cancel_during_wait_does_not_write_stale_batch(monkeypatch):
    # select can report writable *and* the cancellation notification.
    stopped = threading.Event()
    sock = Mock()
    sock.pending.return_value = 0
    sock.send.side_effect = AssertionError('cancelled write')
    channel = pc.Channel(sock)
    def waiting(readable, writable, exceptional, timeout):
        stopped.set()
        return [], [sock], []
    monkeypatch.setattr(pc.select, 'select', waiting)
    assert list(channel.duplex(lambda: [dict(type='ack', sequence=1)], stopped)) == []
    assert not sock.send.called and not sock.recv.called


@pytest.mark.parametrize('revoke', [False, True])
def test_handoff_waits_for_actual_release_and_revalidates_the_pair(service, monkeypatch, revoke):
    """Response may arrive before the previous input worker has finished."""
    from contextlib import ExitStack
    receiver = service[0]
    setup_display(receiver)
    releasing, finish, waiting = threading.Event(), threading.Event(), threading.Event()
    old = approved(service)
    original = Desktop(old, ack_on_paint=True)
    following = pc.Peer(old.data, old.address, old.port)
    replacement = Desktop(following, ack_on_paint=True)
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(2))
        stack.callback(finish.set)
        stack.callback(original.cancel)
        stack.callback(replacement.cancel)
        first = pool.submit(original.run, configuration())
        assert original.presented(original.frames.get(timeout=5)[0])
        owner = receiver._viewer
        target = service[4][0]
        apply = target.apply

        def slow_up(event):
            if event.get('type') == 'key' and not event['down']:
                releasing.set()
                assert finish.wait(5)
            apply(event)
        monkeypatch.setattr(target, 'apply', slow_up)
        original.send(dict(type='key', code=65, down=True))
        wait_for(lambda: target.events)
        original.cancel()
        assert releasing.wait(3)
        first.result(timeout=4)
        delay = receiver._wait_display_release

        async def hold(*args):
            waiting.set()
            return await delay(*args)
        monkeypatch.setattr(receiver, '_wait_display_release', hold)
        request = pool.submit(replacement.run, configuration())
        assert waiting.wait(3)
        assert receiver._viewer is owner and len(service[3]) == 1 and not request.done()
        if revoke:
            receiver.pc_pairs.revoke()
        finish.set()
        if revoke:
            with pytest.raises(pc.AccessRevoked):
                request.result(timeout=4)
            assert replacement.frames.empty() and len(service[3]) == 1
        else:
            assert replacement.presented(replacement.frames.get(timeout=4)[0])
            assert receiver._viewer is not owner and len(service[3]) == 2
            assert following.fingerprint == old.fingerprint
        assert not receiver.pc_pairs.reviews()


def advertise_mac(host, monkeypatch, *, extended=False):
    send = host._write

    async def mac_ready(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'ready':
            value = dict(value, platform='macos')
            if extended:
                value['capabilities'] = [*value['capabilities'], 'keyboard-104-v1']
        return await send(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(host, '_write', mac_ready)


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('extended', [False, True])
def test_spotlight_reaches_the_synthetic_input_sink_in_order(service, monkeypatch, split, extended):
    """Exercise the focused viewer, both TLS layouts and a synthetic receiver."""
    from tests.test_pc_win_shortcuts import setup
    host, _, _, _, inputs, *_ = service
    setup_display(host)
    advertise_mac(host, monkeypatch, extended=extended)
    desk = Desktop(approved(service), ack_on_paint=True, split=split)
    view, _, gate, api = setup()
    view.desktop = desk
    view.controls.send = desk.send
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.split_input == split and desk.receiver.platform == 'macos'
            assert desk.receiver.supports('keyboard-104-v1') == extended
            # Older receivers deliberately use top-row 1 for a modified keypad 1.
            keypad_one = 0x14f if extended else 0x102
            expected = []
            for win in (91, 92):
                for vk, code in ((32, 0x139), (9, 0x10f), (188, 0x133),
                                 (65, 0x11e), (67, 0x12e), (49, 0x102), (97, keypad_one)):
                    for key, down in ((win, True), (vk, True), (vk, False), (win, False)):
                        assert api.filters[0](key, down)
                    gate.dispatch()
                    expected.extend([dict(type='key', code=wire, down=down) for wire, down in
                                     ((win, True), (code, True), (code, False), (win, False))])
            # Windows' normal key path uses scans. Exercise both E0 variants on
            # the same two channels as Spotlight without involving a real OS.
            for vk,scan in ((37,0x4b),(39,0x4d)):
                for ext in (0,0x100):
                    view.key(17,0x1d << 16,True)
                    view.key(vk,(scan|ext)<<16,True)
                    view.key(vk,((scan|ext)<<16)|(3<<30),False)
                    view.key(17,(0x1d<<16)|(3<<30),False)
                    expected.extend(dict(type='key',code=key,down=down) for key,down in
                                    ((0x11d,True),(scan|0x180,True),(scan|0x180,False),(0x11d,False)))
            wait_for(lambda: inputs and len(inputs[0].events) >= len(expected))
            assert not view.controls.keys and inputs[0].events == expected
            assert not task.done()
        finally:
            gate.stop()
            desk.cancel()
        task.result(timeout=4)


@pytest.mark.parametrize('split', [False, True])
def test_mac_menu_spotlight_and_spaces_over_tls(service, monkeypatch, split, tmp_path):
    """Check the viewer menu independently of physical scans and saved buttons."""
    from tests.test_pc_multi_windows import pair_of_windows
    from windows import pc_keymap as km
    from windows.pc_controls import Controls
    from windows.pc_viewer import MAC_SHORTCUTS

    host, _, _, _, inputs, *_ = service
    setup_display(host)
    advertise_mac(host, monkeypatch)
    desk = Desktop(approved(service), ack_on_paint=True, split=split)
    _, other, viewer = pair_of_windows(tmp_path)
    viewer.desktop = desk
    viewer.controls = Controls(desk.send, platform='macos', mapping={km.LEFT_CTRL: km.LEFT_WIN})
    menu = {title.split()[0]: codes for title, codes in MAC_SHORTCUTS}
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.split_input == split and desk.receiver.platform == 'macos'
            expected = []
            for label, codes in (('聚焦搜索', (91, 32)), ('当前应用设置', (91, 0x133)),
                                 ('左侧桌面', (17, 37)), ('右侧桌面', (17, 39))):
                viewer.chord(menu[label])
                expected.extend(dict(type='key', code=code, down=down) for down in (True, False)
                                for code in (codes if down else reversed(codes)))
                wait_for(lambda: inputs and len(inputs[0].events) >= len(expected))
                assert inputs[0].events == expected and not viewer.controls.keys
            assert not other.desktop._take_commands() and not task.done()
        finally:
            desk.cancel()
        task.result(timeout=4)


@pytest.mark.parametrize('split', [False, True])
def test_favorite_buttons_over_tls_do_not_apply_physical_remapping(service, monkeypatch, split, tmp_path):
    """Use the actual editor tokens, viewer and TLS send path, with a fake input sink."""
    from tests.test_pc_multi_windows import pair_of_windows
    from windows import pc_combo, pc_keymap as km
    from windows.pc_actions import Actions

    host, _, _, _, inputs, *_ = service
    setup_display(host)
    advertise_mac(host, monkeypatch)
    desk = Desktop(approved(service), ack_on_paint=True, split=split)
    _, viewer, other = pair_of_windows(tmp_path)
    panel = Actions.__new__(Actions)
    panel.viewer, panel.window, panel.note = viewer, Mock(master=viewer.window), Mock()
    panel.closed, panel.page = False, 2
    panel.shortcut = Mock()
    panel.shortcut.get.return_value = True
    focus = Mock()
    focus.winfo_toplevel.return_value = panel.window
    viewer.window.focus_get.return_value = focus
    viewer.controls.set_mapping({km.LEFT_WIN: km.LEFT_SHIFT})
    viewer.desktop = desk
    panel.favorites = pc_combo.Favorites(tmp_path)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.split_input == split and desk.receiver.platform == 'macos'
            expected = []
            for label, keys, codes in (
                ('聚焦搜索', (km.LEFT_WIN,0x139), (91,32)),
                ('向右切换', (km.RIGHT_WIN,0x10f), (92,9)),
                ('标点', (km.RIGHT_CTRL,km.RIGHT_SHIFT,0x135), (0x19d,0x136,0x135)),
                ('保留 Control', (km.LEFT_CTRL,0x11f), (17,83)),
                ('左侧桌面', (km.LEFT_CTRL,0x1cb), (17,37)),
                ('右侧桌面', (km.LEFT_CTRL,0x1cd), (17,39)),
            ):
                token = pc_combo.key_argument(keys, 'macos')
                entries = panel.favorites.bind_shortcut(panel.favorites.read(), None, label, token)
                panel.run_key(label, entries[label])
                expected.extend(dict(type='key', code=code, down=down) for down in (True,False)
                                for code in (codes if down else reversed(codes)))
            wait_for(lambda: inputs and len(inputs[0].events) >= len(expected))
            assert inputs[0].events == expected and not other.desktop._take_commands()
            assert not task.done()
        finally:
            desk.cancel()
        task.result(timeout=4)
