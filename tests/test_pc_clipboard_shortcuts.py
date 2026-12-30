"""PC clipboard shortcuts with synthetic peers and in-memory clipboards only."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock
import threading

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_apple_conflicts import advertise_mac
from tests.test_pc_multi_windows import pair_of_windows, Value
from tests.test_pc_remote import approved, wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_clipboard, pc_viewer
from windows.pc_controls import Controls
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


def features(platform='macos', *extra):
    return ReceiverFeatures(dict(platform=platform, capabilities=['input', 'clipboard-v1', *extra]))


@pytest.mark.parametrize('platform', ['macos', 'windows'])
def test_approved_display_defaults_to_shortcuts_and_reconnect_respects_opt_out(platform):
    caps = features(platform)
    assert pc_viewer.clipboard_default(caps)
    assert not pc_viewer.clipboard_default(caps, SimpleNamespace(cross_keys=False))
    for claims in (None, [], ['input'], ['clipboard-v1']):
        ready = dict(platform=platform)
        if claims is not None:
            ready['capabilities'] = claims
        assert not pc_viewer.clipboard_default(ReceiverFeatures(ready))
    assert not pc_viewer.clipboard_default(ReceiverFeatures(
        dict(platform=platform, capabilities=['input', 'clipboard-v1']), request_control=False))


def active(tmp_path, caps=None):
    hub, other, view = pair_of_windows(tmp_path)
    view.desktop.receiver = caps or features()
    view.controls = Controls(view.desktop.send, platform=view.desktop.receiver.platform)
    view.cross_keys = pc_viewer.clipboard_default(view.desktop.receiver)
    view.clip_option = Value(view.cross_keys)
    view.clip_keys = '⌘C / ⌘V'
    view.last_status, view.active_until = float('inf'), 0
    view.paint = Mock()
    view.engaged = True
    view.focused()
    return hub, other, view


@pytest.mark.parametrize('case', ['enabled', 'unadvertised', 'blur', 'pending', 'no-control', 'guest'])
def test_manual_paste_uses_confirmed_plain_text_even_with_shortcuts_off(tmp_path, monkeypatch, case):
    _, _, view = active(tmp_path)
    view.exchange = Mock()
    view.cross_keys = False
    view.foreground = case != 'blur'
    view.interactive = case != 'no-control'
    view.job.peer.temporary = case == 'guest'
    view.resume_wait = case == 'pending'
    if case == 'unadvertised':
        view.desktop.receiver = ReceiverFeatures()
    revision = Mock(return_value=20)
    monkeypatch.setattr(pc_clipboard, 'sequence', revision)
    view.paste_local_text()
    if case == 'enabled':
        view.exchange.assert_called_once_with(True, paste=True, text_sequence=20)
    else:
        view.exchange.assert_not_called()
        revision.assert_not_called()


def test_return_to_same_canvas_does_not_need_another_click_or_read(tmp_path, monkeypatch):
    _, _, view = active(tmp_path)
    monkeypatch.setattr(pc_clipboard, 'clipboard', Mock(side_effect=AssertionError('unsolicited read')))
    view.window.focus_get.return_value = None
    view.canvas_focus_out()
    assert not view.engaged and not view.native.enabled
    view.window.focus_get.return_value = view.canvas
    view.canvas_focus_in()
    assert view.engaged and view.native.enabled and not view.desktop._take_commands()
    view.clip_option.set(False)
    view.toggle_clipboard()
    assert not view.reconnect_plan().cross_keys


@pytest.mark.parametrize('reason', ['local_widget', 'release', 'different_viewer', 'disconnected',
                                    'disabled', 'resuming', 'hidden', 'generation'])
def test_focus_does_not_arm_other_contexts(tmp_path, reason):
    hub, other, view = active(tmp_path)
    view.window.focus_get.return_value = Mock() if reason == 'local_widget' else None
    view.canvas_focus_out()
    if reason == 'release':
        view.lost_focus()
    elif reason == 'different_viewer':
        hub.release_others(other)
    elif reason == 'disconnected':
        view.job.done.set()
    elif reason == 'disabled':
        view.keyboard.set(False)
    elif reason == 'resuming':
        view.resume_wait = True
    elif reason == 'hidden':
        view.foreground = False
    elif reason == 'generation':
        view.desktop._generation += 1
    view.window.focus_get.return_value = view.canvas
    view.canvas_focus_in()
    assert not view.engaged and not view.native.enabled


def command(view, key):
    view.key(91, 0x15b << 16, True)
    view.key(key, (0x2f if key == 86 else 0x2e) << 16, True)
    view.key(key, 0, False)
    view.key(91, 0, False)
    view.poll()


def test_mac63_copy_keeps_native_paste_until_windows_changes(tmp_path, monkeypatch):
    _, _, view = active(tmp_path)
    view.exchange = Mock()
    sequence = [51]
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: sequence[0])
    command(view, 67)
    command(view, 86)
    assert not view.exchange.called
    assert [(e['code'], e['down']) for e in view.desktop._take_commands() if e['code'] != 91] == [
        (67, True), (67, False), (86, True), (86, False)]
    sequence[0] += 1
    command(view, 86)
    assert view.exchange.call_count == 1 and view.exchange.call_args.kwargs['paste']


def test_mac_menu_respects_toggle_and_never_turns_control_c_into_command(tmp_path, monkeypatch):
    _, _, view = active(tmp_path, features('macos', 'clipboard-copy-v1'))
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 19)
    view.exchange = Mock()
    view.mac_shortcut((91, 67))
    assert view.exchange.call_args.kwargs['copy']
    view.mac_shortcut((91, 86))
    assert view.exchange.call_args.kwargs['paste']
    view.mac_shortcut((17, 67))
    view.cross_keys = False
    view.mac_shortcut((91, 86))
    assert view.exchange.call_count == 2
    assert [e['code'] for e in view.desktop._take_commands()] == [17, 67, 67, 17, 91, 86, 86, 91]


@pytest.mark.parametrize('split,inline', [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize('entry', ['physical', 'menu', 'remapped_ctrl', 'queued_win'])
def test_windows_copy_to_macos_pastes_once_after_ack(service, monkeypatch, tmp_path, split, inline, entry):
    host, _, _, _, inputs, *_ = service
    setup_display(host)
    advertise_mac(host, monkeypatch)
    requests = record_requests(host, monkeypatch)
    if inline:
        send = host._write

        async def announce(writer, lock, kind, value, *args, **kwargs):
            if kind == b'J' and value.get('type') == 'ready':
                assert {'input-v1', 'clipboard-v1'} <= set(value['capabilities'])
                value = dict(value, capabilities=[*value['capabilities'], 'clipboard-input-v1'])
            return await send(writer, lock, kind, value, *args, **kwargs)

        monkeypatch.setattr(host, '_write', announce)
    peer = approved(service, clipboard=True)
    desk = Desktop(peer, ack_on_paint=True, split=split)
    hub, other, view = active(tmp_path)
    hub.data = peer.data
    del hub.viewers[view.address]
    view.address = peer.address
    hub.viewers[view.address] = view
    view.job.peer, view.desktop = peer, desk
    view.controls = Controls(desk.send, platform='macos')
    if entry == 'remapped_ctrl':
        view.controls.set_mac_shortcuts(True)
    text = '示例文本 ✓\r\n第二行 🥐'
    written, release, calls = threading.Event(), threading.Event(), []
    revision = [101]

    def memory(value=None, *, text_guard=None):
        if text_guard:
            text_guard()
        if value is None:
            calls.append('read')
            return text
        calls.append(value)
        written.set()
        assert release.wait(5)

    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: revision[0])
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.split_input == split and desk.receiver.platform == 'macos'
            assert pc_viewer.clipboard_default(desk.receiver)
            view.window.focus_get.return_value = None
            view.canvas_focus_out()
            revision[0] += 1  # Ctrl+C in another Windows application.
            view.window.focus_get.return_value = view.canvas
            view.canvas_focus_in()
            assert view.native.enabled and not calls
            if entry == 'physical':
                command(view, 86)
            elif entry == 'queued_win':
                from tests.test_pc_win_shortcuts import FakeApi
                from windows.pc_win_shortcuts import WinShortcuts
                api = FakeApi()
                gate = WinShortcuts(101, [103], view.key, api=api)
                assert gate.start()
                offer = api.filters[0]
                assert offer(91, True) and offer(86, True) and offer(86, True)
                assert offer(86, False) and offer(91, False)
                assert not calls  # The callback can never access the clipboard.
                gate.dispatch()
                gate.stop()
                view.poll()
            elif entry == 'menu':
                view.mac_shortcut((91, 86))
            else:
                for key, scan, down in ((17, 0x1d, True), (86, 0x2f, True), (86, 0x2f, False), (17, 0x1d, False)):
                    view.key(key, scan << 16, down)
                view.poll()
            job = view.clip_job
            assert job and written.wait(3), view.note.get()
            assert calls == ['read', text]
            view.poll()
            assert not any(e['code'] in (86, 0x12f) for e in inputs[0].events)
            release.set()
            assert job.done.wait(4) and not job.error, job.error
            view.poll()
            view.poll()
            wait_for(lambda: sum(e['code'] == 86 for e in inputs[0].events) == 2)
            expected = [(91, True), (86, True), (86, False), (91, False)]
            if entry != 'menu':
                expected[:0] = [(91, True), (91, False)]  # Balance the physical modifier.
            wait_for(lambda: len(inputs[0].events) >= len(expected))
            assert [(e['code'], e['down']) for e in inputs[0].events] == expected
            assert view.native.enabled and not other.desktop._take_commands()
            channels = [v['codec'] for _, v in requests if v.get('type') == 'pc_auth']
            assert channels.count('clipboard-v1') == 1
            assert not any(v.get('type') == 'clipboard_write' for _, v in requests)
        finally:
            release.set()
            view.cancel_clip()
            desk.cancel()
        task.result(timeout=5)


@pytest.mark.parametrize('reason', ['read_denied', 'changed', 'files', 'failed_ack', 'extra_ack',
                                    'late_change', 'no_pin', 'switched', 'cancelled', 'utf8_limit', 'wire_limit'])
def test_do_not_paste_stale_or_unsupported_content(tmp_path, monkeypatch, reason):
    _, _, view = active(tmp_path)
    revision = [73]
    channel = Mock()
    channel.__enter__ = Mock(return_value=channel)
    channel.__exit__ = Mock(return_value=False)

    def connect(peer, codec):
        assert codec == 'clipboard-v1'
        if reason == 'read_denied':
            raise ValueError('denied')
        if reason == 'changed':
            revision[0] += 1
        return channel

    def local(*, text_guard):
        text_guard()
        if reason == 'files':
            return [tmp_path/'never-sent.txt']
        if reason == 'utf8_limit':
            return 'a' * 16381 + '🙂'
        if reason == 'wire_limit':
            return '\n' * 16384
        return 'pending'

    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: revision[0])
    monkeypatch.setattr(pc_clipboard, 'clipboard', local)
    monkeypatch.setattr(pc_viewer.Peer, 'connect', connect)
    upload = Mock(side_effect=AssertionError('unexpected file upload'))
    monkeypatch.setattr(pc_viewer.Peer, 'upload', upload)
    channel.receive.return_value = {'type': 'done'}
    if reason == 'failed_ack':
        channel.receive.side_effect = ConnectionError()
    if reason == 'extra_ack':
        channel.receive.return_value = {'type': 'done', 'extra': True}
    if reason == 'late_change':
        def changed(*args):
            revision[0] += 1
            return {'type': 'done'}
        channel.receive.side_effect = changed
    if reason == 'no_pin':
        view.job.peer.fingerprint = None
    view.mac_shortcut((91, 86))
    if reason == 'no_pin':
        assert view.clip_job is None
    else:
        job = view.clip_job
        assert job and job.done.wait(3)
        if reason == 'cancelled':
            assert not job.error
            job.peer.cancel()  # The auxiliary link expired just before the UI observed completion.
        elif reason == 'switched':
            assert not job.error
            view.desktop._generation += 1
        else:
            assert job.error
            if reason in ('utf8_limit', 'wire_limit'):
                assert ('16 KiB' if reason == 'utf8_limit' else '32 KiB') in job.error
        view.poll()
    assert not view.desktop._take_commands() and not upload.called
    if reason not in ('failed_ack', 'extra_ack', 'late_change', 'switched', 'cancelled'):
        assert not channel.send.called


@pytest.mark.parametrize('platform,modifier', [('macos', 91), ('windows', 17)])
@pytest.mark.parametrize('reply', ['text', 'files', 'changed', 'cancelled'])
def test_copy_waits_for_receiver_and_protects_newer_local_data(tmp_path, monkeypatch, platform, modifier, reply):
    _, _, view = active(tmp_path, features(platform, 'clipboard-copy-v1'))
    order = []
    version = [7]
    received = []

    class Copy:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send(self, packet):
            assert packet == dict(type='copy')
            order.append('copy')

        def receive(self, *expected):
            if expected == ('copy_ready',):
                assert not view.desktop._take_commands()
                order.append('ready')
                return dict(type='copy_ready')
            events = view.desktop._take_commands()
            assert [e['code'] for e in events] == [modifier, 67, 67, modifier]
            order.append('chord')
            if reply == 'files':
                return dict(type='names', names=['never.txt'])
            if reply == 'changed':
                version[0] += 1
            if reply == 'cancelled':
                self.peer.cancel()
            return dict(type='text', text='确认的选区')

    def connect(peer, codec):
        assert codec == 'clipboard-v1'
        channel = Copy()
        channel.peer = peer
        return channel

    def write(value, *, text_guard):
        text_guard()
        received.append(value)

    monkeypatch.setattr(pc_viewer.Peer, 'connect', connect)
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: version[0])
    monkeypatch.setattr(pc_clipboard, 'clipboard', write)
    view.clipboard_shortcut(67)
    job = view.clip_job
    assert job.done.wait(3)
    assert order == ['copy', 'ready', 'chord']
    assert received == (['确认的选区'] if reply == 'text' else [])
    assert not (tmp_path/'Transfers').exists()


def test_menu_raw_command_is_preserved_when_mac_did_not_grant_access(tmp_path, monkeypatch):
    _, _, view = active(tmp_path, ReceiverFeatures(dict(platform='macos', capabilities=['input'])))
    monkeypatch.setattr(pc_clipboard, 'sequence', Mock(side_effect=AssertionError('no grant')))
    assert not view.cross_keys
    view.mac_shortcut((91, 86))
    assert [e['code'] for e in view.desktop._take_commands()] == [91, 86, 86, 91]
    assert view.clip_job is None


@pytest.mark.parametrize('platform,modifier,extra', [
    ('macos', 91, ('clipboard-copy-v1',)), ('macos', 91, ()), ('windows', 17, ())])
def test_one_write_per_local_copy_preserves_remote_menu_copy(tmp_path, monkeypatch, platform, modifier, extra):
    _, _, view = active(tmp_path, features(platform, *extra))
    revision = [0x80000001]
    writes, pasted = [], []
    remote = ['']
    channel = Mock()
    channel.__enter__ = Mock(return_value=channel)
    channel.__exit__ = Mock(return_value=False)
    channel.receive.return_value = {'type': 'done'}

    def sent(message):
        assert message == {'type': 'text', 'text': '甲'}
        writes.append(message['text'])
        remote[0] = message['text']

    def memory(*, text_guard=None):
        if text_guard:
            text_guard()
        return '甲'

    def finish():
        if view.clip_job:
            assert view.clip_job.done.wait(3) and not view.clip_job.error
        view.poll()
        assert [e['code'] for e in view.desktop._take_commands()] == [modifier, 86, 86, modifier]
        pasted.append(remote[0])

    channel.send.side_effect = sent
    monkeypatch.setattr(pc_viewer.Peer, 'connect', lambda peer, codec: channel)
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: revision[0])
    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    view.clipboard_shortcut(86)
    finish()
    remote[0] = '乙'  # Copied on the remote using its own application menu.
    view.clipboard_shortcut(86)
    finish()
    view.clip_option.set(False)
    view.toggle_clipboard()
    view.clip_option.set(True)
    view.toggle_clipboard()
    view.clipboard_shortcut(86)
    finish()
    assert pasted == ['甲', '乙', '乙'] and writes == ['甲']
    revision[0] += 1  # A new copy may have the exact same bytes.
    view.clipboard_shortcut(86)
    finish()
    assert writes == ['甲', '甲']
    view.paste_local_text()  # Explicit menu command always sends.
    finish()
    assert writes == ['甲', '甲', '甲']


@pytest.mark.parametrize('origin', ['shortcut', 'get', 'send'])
@pytest.mark.parametrize('changed', [False, True])
def test_exchange_tracks_exact_revision_and_does_not_consume_a_later_copy(
        tmp_path, monkeypatch, origin, changed):
    _, _, view = active(tmp_path, features('macos', 'clipboard-copy-v1'))
    sequence = [70]
    channel = Mock()
    channel.__enter__ = Mock(return_value=channel)
    channel.__exit__ = Mock(return_value=False)
    channel.receive.side_effect = lambda kind, *_: (
        {'type': 'text', 'text': '乙'} if kind == 'text' else {'type': kind})

    def memory(value=None, *, text_guard=None):
        if text_guard:
            text_guard()
        if value is None:
            return '甲'
        assert value == '乙'
        sequence[0] += 5  # More than one clipboard format may have changed.
        return sequence[0]

    monkeypatch.setattr(pc_viewer.Peer, 'connect', lambda peer, codec: channel)
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: sequence[0])
    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    if origin == 'shortcut':
        view.clipboard_shortcut(67)
    else:
        view.exchange(origin == 'send')
    assert view.clip_job.done.wait(2) and not view.clip_job.error
    if changed:
        sequence[0] += 1  # Between the worker returning and the UI seeing its result.
    view.poll()
    view.desktop._take_commands()
    view.exchange = Mock()
    view.clipboard_shortcut(86)
    assert view.exchange.called == changed
    expected = [] if changed else [91, 86, 86, 91]
    assert [e['code'] for e in view.desktop._take_commands()] == expected


def test_changed_locally_after_receipt_never_delivers_a_late_paste(tmp_path, monkeypatch):
    _, _, view = active(tmp_path, features('macos', 'clipboard-copy-v1'))
    sequence = [23]
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: sequence[0])
    monkeypatch.setattr(pc_clipboard, 'exchange', lambda *a, **kw: kw['text_sequence'])
    view.clipboard_shortcut(86)
    assert view.clip_job.done.wait(2)
    sequence[0] += 1
    view.poll()
    assert not view.desktop._take_commands()
    view.exchange = Mock()
    view.clipboard_shortcut(86)
    assert view.exchange.called


def test_unavailable_clipboard_counter_never_transfers_unversioned_text(tmp_path, monkeypatch):
    _, _, view = active(tmp_path, features('macos', 'clipboard-copy-v1'))
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 0)
    view.exchange = Mock()
    view.clipboard_shortcut(67)
    view.clipboard_shortcut(86)
    assert not view.exchange.called
    assert [e['code'] for e in view.desktop._take_commands()] == [91, 67, 67, 91, 91, 86, 86, 91]


@pytest.mark.parametrize('change', ['clipboard', 'session'])
def test_legacy_shortcut_cannot_send_a_newer_copy_from_a_buffered_press(tmp_path, monkeypatch, change):
    _, _, view = active(tmp_path, features('macos', 'clipboard-copy-v1'))
    version = [41]
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: version[0])
    view.exchange = Mock()
    view.key(91, 0x15b << 16, True)
    view.key(86, 0x2f << 16, True)
    view.key(86, 0x2f << 16, False)
    view.key(91, 0x15b << 16, False)
    if change == 'clipboard':
        version[0] += 1
    else:
        view.desktop._generation += 1
    view.poll()
    assert not view.exchange.called and not any(e['code'] in (86, 0x12f)
                                                for e in view.desktop._take_commands())
