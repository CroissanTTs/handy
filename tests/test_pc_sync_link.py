"""Exercise real PC viewer logic through isolated TLS with memory-only clipboards."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
import time
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_apple_conflicts import advertise_mac
from tests.test_pc_clipboard_shortcuts import active, command
from tests.test_pc_input_clipboard import FULL
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from tests.test_pc_sync import Memory, uid
from tests.test_pc_sync_host import SYNC, host_board
from windows import pc_clipboard, pc_sync_link
from windows.pc_client import Peer, PeerError
from windows.pc_controls import Controls
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


def offered(platform='macos', version='adaptive-v4', skip=(), control=True):
    names = ('input', 'input-v1', 'clipboard-v1', SYNC)
    return ReceiverFeatures(dict(platform=platform, codec=version, capabilities=[x for x in names if x not in skip]),
                            request_control=control)


def test_synchronization_requires_v4_and_paired_display_input_and_clipboard():
    assert offered().supports(SYNC) and offered('windows').supports(SYNC)
    assert not offered(version='adaptive-v3').supports(SYNC)
    assert not offered(control=False).supports(SYNC)
    for permission in ('input', 'input-v1', 'clipboard-v1', SYNC):
        assert not offered(skip=[permission]).supports(SYNC)


@pytest.mark.parametrize('case', ['visitor', 'uncoupled', 'missing-key', 'missing-session'])
def test_cannot_open_independent_or_guest_sync_before_dial(tmp_path, monkeypatch, case):
    peer = Peer(tmp_path, '127.0.0.1', temporary=case == 'visitor')
    if case != 'uncoupled':
        peer.expected_pin = '0'*64
    if case != 'missing-key':
        peer.expected_public_id = '1'*64
    from windows import pc_pairing
    monkeypatch.setattr(pc_pairing, 'read_map', Mock(side_effect=AssertionError('must not prepare standalone sync')))
    with pytest.raises(PeerError):
        peer.connect(SYNC, session='x'*43 if case != 'missing-session' else None)


@contextmanager
def connected(tmp_path, service, monkeypatch, *, mac=False):
    host, _, _, _, inputs, *_ = service
    remote = host_board(host)
    if mac:
        advertise_mac(host, monkeypatch)
    peer = scoped(service, FULL)
    desktop = Desktop(peer, ack_on_paint=True)
    hub, other, view = active(tmp_path)
    hub.data = peer.data
    del hub.viewers[view.address]
    view.address = peer.address
    hub.viewers[view.address] = view
    view.job.peer, view.desktop = peer, desktop
    local = Memory('控制端已有内容')
    monkeypatch.setattr(pc_sync_link, 'pc_sync_native', local)
    monkeypatch.setattr(pc_sync_link, 'available', lambda: local.live)
    monkeypatch.setattr(pc_clipboard, 'clipboard', Mock(side_effect=AssertionError('no fallback or routine read')))
    monkeypatch.setattr(pc_clipboard, 'sequence', Mock(side_effect=AssertionError('legacy path used')))
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desktop.run, configuration())
        try:
            picture = desktop.frames.get(timeout=5)
            assert desktop.receiver.supports(SYNC) and desktop.split_input
            view.controls = Controls(desktop.send, platform=desktop.receiver.platform)
            assert desktop.sync_session(desktop.input_generation) is None
            assert desktop.presented(picture[0])
            view.frame = picture
            view.focused()
            view.poll()
            link = view._sync_link
            assert link and link.ready.wait(3) and not link.failed.is_set()
            assert not local.reads and not remote.reads and not inputs[0].events
            yield local, remote, view, link, inputs[0].events
            assert not pc_clipboard.clipboard.called and not pc_clipboard.sequence.called
        finally:
            view.lost_focus()
            desktop.cancel()
        task.result(5)


def keys(events):
    return [(e['code'], e['down']) for e in events if e['type'] == 'key']


@pytest.mark.parametrize('mac,modifier', [(True, 91), (False, 17)])
def test_ordinary_copy_and_paste_deliver_only_native_edges_and_sync_exactly_once(
        service, tmp_path, monkeypatch, mac, modifier):
    with connected(tmp_path, service, monkeypatch, mac=mac) as (local, remote, view, link, events):
        local.copy('甲👋\n')
        wait_for(lambda: remote.writes == ['甲👋\n'])
        assert not events  # Automatic changes never inject a key.
        wait_for(lambda: link.model._sent is None)
        for _ in range(2):
            view.clipboard_shortcut(86)
        wait_for(lambda: len(keys(events)) == 8)
        assert keys(events) == [(modifier, True), (86, True), (86, False), (modifier, False)]*2
        remote.copy('乙')  # Remote application's menu.
        wait_for(lambda: local.writes == ['乙'])
        view.clipboard_shortcut(86)
        wait_for(lambda: len(keys(events)) == 12)
        assert remote.value == '乙'
        if mac:
            command(view, 67)  # Physical Cmd+C with balanced modifier.
        else:
            view.clipboard_shortcut(67)
        # Physical C retains its scan code. The menu uses the virtual key.
        copy_code = 0x12e if mac else 67
        wait_for(lambda: (copy_code, False) in keys(events))
        assert keys(events)[-4:] == [(modifier, True), (copy_code, True), (copy_code, False), (modifier, False)]
        remote.copy('丙')
        wait_for(lambda: local.value == '丙')
        local.copy('甲👋\n')
        wait_for(lambda: remote.writes == ['甲👋\n', '甲👋\n'])
        assert remote.reads == [23, 26] and local.writes == ['乙', '丙']
        assert view.clip_job is None and not link.failed.is_set()


@pytest.mark.parametrize('case', ['ack', 'blur', 'switch', 'off', 'exit', 'newer'])
def test_one_explicit_paste_obeys_confirmation_and_viewer_lifetime(service, tmp_path, monkeypatch, case):
    with connected(tmp_path, service, monkeypatch, mac=True) as (local, remote, view, link, events):
        release, started = threading.Event(), threading.Event()

        def stall():
            started.set()
            assert release.wait(3)

        remote.before_write = stall
        local.copy('待确认')
        try:
            view.mac_shortcut((91, 86))
            assert started.wait(2)
            view.mac_shortcut((91, 86))
            assert not events and view.clip_job is None
            if case == 'blur':
                view.window.focus_get.return_value = None
                view.canvas_focus_out()
            elif case == 'switch':
                view.hub.release_others(next(v for v in view.hub.viewers.values() if v is not view))
            elif case == 'off':
                view.clip_option.set(False)
                view.toggle_clipboard()
            elif case == 'exit':
                view.desktop.cancel()
            elif case == 'newer':
                local.copy('后来复制')
        finally:
            release.set()
        if case in ('ack', 'newer'):
            wait_for(lambda: remote.writes and link.model._sent is None)
            if case == 'newer':
                wait_for(lambda: remote.value == '后来复制')
            view.poll()
            view.poll()
            if case == 'ack':
                wait_for(lambda: len(keys(events)) == 4)
                assert keys(events) == [(91, True), (86, True), (86, False), (91, False)]
                assert remote.writes == ['待确认']
            else:
                assert not events
        else:
            assert link.done.wait(2) and not events


def test_reentry_rebases_both_boards_no_writes_or_delayed_keys(service, tmp_path, monkeypatch):
    with connected(tmp_path, service, monkeypatch) as (local, remote, view, link, events):
        view.window.focus_get.return_value = None
        view.canvas_focus_out()
        assert link.done.wait(2)
        wait_for(lambda: next(iter(service[0]._split_sessions.values())).clipboard_sync is None)
        local.copy('暂时离开时复制')
        remote.copy('离开期间在另一端复制')
        view.window.focus_get.return_value = view.canvas
        view.canvas_focus_in()
        view.poll()
        second = view._sync_link
        assert second is not link and second.ready.wait(2)
        time.sleep(.25)
        assert not local.writes and not remote.writes and not events
        local.copy('新的')
        wait_for(lambda: remote.value == '新的')
        assert not events


def test_failed_sync_isolated_and_never_falls_back_to_resending_local_text(service, tmp_path, monkeypatch):
    with connected(tmp_path, service, monkeypatch) as (local, remote, view, link, events):
        local.live = False
        assert link.done.wait(2) and link.failed.is_set()
        local.copy('不应发送')
        view.poll()
        view.clipboard_shortcut(86)
        wait_for(lambda: len(keys(events)) == 4)
        assert view._sync_link is link and not view.clip_job and not remote.writes
        assert not view.desktop.peer.cancelled.is_set()


def test_no_write_after_local_trust_is_removed(service, tmp_path, monkeypatch):
    with connected(tmp_path, service, monkeypatch) as (local, remote, view, link, events):
        view.job.peer.book.unlink()
        remote.copy('小心')
        assert link.done.wait(2) and link.failed.is_set()
        assert not local.writes and not events


@pytest.mark.parametrize('when', ['before_receipt', 'after_receipt', 'locked'])
def test_local_change_of_trust_invalidates_a_deferred_paste(service, tmp_path, monkeypatch, when):
    with connected(tmp_path, service, monkeypatch, mac=True) as (local, remote, view, link, events):
        started, release = threading.Event(), threading.Event()

        def stall():
            started.set()
            assert release.wait(3)

        remote.before_write = stall
        local.copy('临时测试')
        try:
            view.mac_shortcut((91, 86))
            assert started.wait(2)
            if when == 'before_receipt':
                view.job.peer.book.unlink()
        finally:
            release.set()
        wait_for(lambda: link.done.is_set() or (remote.writes and link.model._sent is None))
        if when == 'after_receipt':
            view.job.peer.book.unlink()
        if when == 'locked':
            local.live = False
        delivered = Mock(wraps=view.desktop.send_actions)
        monkeypatch.setattr(view.desktop, 'send_actions', delivered)
        view.poll()
        assert not delivered.called and not events


def test_immediate_focus_return_has_one_new_baseline(service, tmp_path, monkeypatch):
    with connected(tmp_path, service, monkeypatch) as (local, remote, view, link, events):
        for n in range(4):
            view.window.focus_get.return_value = None
            view.canvas_focus_out()
            local.copy('离开' + str(n))
            view.window.focus_get.return_value = view.canvas
            view.canvas_focus_in()
            view.poll()
            current = view._sync_link
            assert current is not link and current.ready.wait(2) and not current.failed.is_set()
            link = current
        remote.copy('返回')
        wait_for(lambda: local.value == '返回')
        assert not events and not remote.writes and local.writes == ['返回']


def in_memory_view(tmp_path, monkeypatch, mac):
    from windows import pc_sync
    hub, other, view = active(tmp_path, offered('macos' if mac else 'windows'))
    desk = view.desktop
    desk.peer.public_id = '1'*64
    desk.split_input = True
    desk._sync_parent = 'b'*43
    desk._painted_generation = desk.input_generation
    board = Memory('旧')
    monkeypatch.setattr(pc_sync_link, 'pc_sync_native', board)
    monkeypatch.setattr(pc_sync_link, 'available', lambda: True)
    monkeypatch.setattr(Peer, '_check_binding', lambda *args: None)
    monkeypatch.setattr(pc_sync_link.Link, '_run', lambda self: None)
    monkeypatch.setattr(pc_clipboard, 'sequence', Mock(side_effect=AssertionError('unexpected legacy read')))
    view.poll()
    link = view._sync_link
    assert link
    now = [0.]
    model = link.model = pc_sync.Controller(link, link.check, dict(type='sync_ready', rev=uid()), clock=lambda: now[0])
    link.ready.set()
    return view, other, model, board, now


def packet_chords(commands, mac):
    from windows import pc_keymap as km
    down, combined = set(), []
    modifiers = km.SYSTEM if mac else km.CONTROL
    for item in commands:
        if item['type'] != 'key':
            continue
        code = km.canonical(item['code'])
        if item['down']:
            if code == km.canonical(86):
                combined.append(bool(down.intersection(modifiers)))
            down.add(code)
        else:
            down.discard(code)
    assert not down
    return combined


@pytest.mark.parametrize('mac', [True, False])
@pytest.mark.parametrize('release', [True, False])
@pytest.mark.parametrize('pending', [True, False])
def test_held_modifier_never_sends_a_bare_v_or_loses_two_physical_pastes(
        tmp_path, monkeypatch, mac, release, pending):
    view, _, model, board, now = in_memory_view(tmp_path, monkeypatch, mac)
    modifier, scan = (91, 0x15b) if mac else (17, 0x1d)
    if pending:
        board.copy('新')
    for i in range(2):
        if i == 0 or release:
            view.key(modifier, scan << 16, True)
        view.key(86, 0x2f << 16, True)
        view.key(86, 0x2f << 16, False)
        if i == 1 or release:
            view.key(modifier, scan << 16, False)
    view.poll()
    if pending:
        assert not model.poll()
        now[0] += .1
        old = model.poll()
        model.receive(dict(type='sync_result', id=old['id'], rev=uid(), result='ok'))
        view.poll()
    assert packet_chords(view.desktop._take_commands(), mac) == [True] * (1 if pending else 2)


@pytest.mark.parametrize('retired', ['click', 'tab', 'blur', 'switch', 'input', 'close', 'click-queued'])
def test_change_of_focus_invalidates_even_a_queued_deferred_chord(tmp_path, monkeypatch, retired):
    from types import SimpleNamespace
    view, other, model, board, now = in_memory_view(tmp_path, monkeypatch, True)
    board.copy('待确认')
    view.clipboard_shortcut(86)
    assert not model.poll()
    now[0] += .1
    msg = model.poll()

    def receipt():
        model.receive(dict(type='sync_result', id=msg['id'], rev=uid(), result='ok'))
        view.poll()

    if retired in ('click-queued', 'blur', 'switch', 'close'):
        receipt()
        assert view.desktop.commands.qsize()
    if retired == 'switch':
        view.hub.release_others(other)
    elif retired == 'blur':
        view.lost_focus()
    elif retired == 'close':
        view._sync_link.close()
    elif retired == 'input':
        view.commit({'type':'text', 'text':'X'})
        receipt()
    elif retired == 'tab':
        view.key(9, 0x0f << 16, True)
        view.key(9, 0x0f << 16, False)
        receipt()
    else:
        for edge in (True, False):
            view.click(SimpleNamespace(x=25, y=25), 1, edge)
        if retired == 'click':
            receipt()
    assert not packet_chords(view.desktop._take_commands(), True)


def test_reentry_when_retired_write_is_still_blocked_has_a_new_baseline(service, tmp_path, monkeypatch):
    with connected(tmp_path, service, monkeypatch) as (local, remote, view, link, events):
        started, release = threading.Event(), threading.Event()

        def stall():
            started.set()
            assert release.wait(3)

        remote.before_write = stall
        try:
            local.copy('失效写入')
            assert started.wait(2)
            view.window.focus_get.return_value = None
            view.canvas_focus_out()
            assert link.done.wait(1)
            local.copy('离开时')
            view.window.focus_get.return_value = view.canvas
            view.canvas_focus_in()
            view.poll()
            current = view._sync_link
            assert current is not link and current.ready.wait(1.5)
        finally:
            release.set()
        remote.copy('新会话复制')
        wait_for(lambda: local.value == '新会话复制')
        assert remote.writes == [] and local.writes == ['新会话复制'] and not events


@pytest.mark.parametrize('mac', [False, True])
@pytest.mark.parametrize('when', ['opening', 'ready', 'cancel', 'other_press', 'switch', 'fresh', 'disabled'])
def test_return_from_another_app_does_not_send_until_explicit_paste(tmp_path, monkeypatch, mac, when):
    view, _, first, board, clock = in_memory_view(tmp_path, monkeypatch, mac)
    desktop = view.desktop
    view.window.focus_get.return_value = None
    view.canvas_focus_out()
    prior = board.copy('从本机应用复制')
    if when == 'switch':
        view.lost_focus()
        view.engaged = True
    if when == 'disabled':
        view.cross_keys = False
    view.window.focus_get.return_value = view.canvas
    view.canvas_focus_in()
    if when == 'disabled':
        assert view._sync_link is None and not board.reads
        return
    view.poll()
    link = view._sync_link
    assert link is not None and not link.ready.is_set()
    assert not board.reads
    desktop._take_commands()
    def shortcut():
        key, scan = (91, 0x15b) if mac else (17, 0x1d)
        view.key(key, scan << 16, True)
        view.key(86, 0x2f << 16, True)
        view.key(86, 0x2f << 16, False)
        view.key(key, scan << 16, False)
    if when in ('opening', 'cancel', 'other_press', 'fresh'):
        shortcut()
        assert not packet_chords(desktop._take_commands(), mac)
        if when == 'cancel':
            view.cancel_pending_paste()
        if when == 'other_press':
            view.key(65, 0x1e0000, True)
            view.key(65, 0x1e0000, False)
            desktop._take_commands()
        if when == 'fresh':
            board.copy('第二次')
    link._activate(dict(type='sync_ready', rev=uid()))
    if when in ('cancel', 'other_press', 'switch', 'fresh'):
        assert not link.model.poll() and not board.reads
        view.poll()
        assert not desktop._take_commands()
        return
    if when == 'ready':
        assert not link.model.poll() and not board.reads
        shortcut()
        assert not packet_chords(desktop._take_commands(), mac)
    assert not board.reads
    put = link.model.poll()
    assert put['text'] == '从本机应用复制' and board.reads == [prior]
    view.poll()
    assert not desktop._take_commands()
    link.model.receive(dict(type='sync_result', id=put['id'], rev=uid(), result='ok'))
    view.poll()
    assert packet_chords(desktop._take_commands(), mac) == [True]
    shortcut()
    assert packet_chords(desktop._take_commands(), mac) == [True]
    assert not link.model.poll() and board.reads == [prior]


@pytest.mark.parametrize('mac', [False, True])
def test_quick_return_background_copy_over_real_channel_requires_paste(service, tmp_path, monkeypatch, mac):
    with connected(tmp_path, service, monkeypatch, mac=mac) as (local, remote, view, link, events):
        view.window.focus_get.return_value = None
        view.canvas_focus_out()
        assert link.done.wait(2)
        wait_for(lambda: next(iter(service[0]._split_sessions.values())).clipboard_sync is None)
        local.copy('只贴这一次')
        view.window.focus_get.return_value = view.canvas
        view.canvas_focus_in()
        view.poll()
        assert view._sync_link.ready.wait(2)
        time.sleep(.25)
        assert not local.reads and not remote.writes and not events
        view.clipboard_shortcut(86)
        wait_for(lambda: remote.writes == ['只贴这一次'] and not view._sync_link.model._sent)
        assert not events
        view.poll()
        wait_for(lambda: len(keys(events)) == 4)
        assert packet_chords(events, mac) == [True]
        assert remote.writes == ['只贴这一次'] and len(local.reads) == 1
