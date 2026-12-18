"""Viewer session switching with generated pixels and a local Tk shell substitute."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from tests.test_pc_multi_windows import Value, pair_of_windows
from tests.test_pc_viewer_pause import CAP, PAUSE, PAUSED, RESUME, RESUMED, STATE
from windows.pc_desktop import ReceiverFeatures
from windows.pc_viewer import performance_text


def session(tmp_path, *, legacy=False):
    hub, view, other = pair_of_windows(tmp_path)
    view.desktop.pause_supported = not legacy
    view.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'files-v1', CAP]))
    view.desktop._display_state(STATE)
    view.paint_ack = 'waiting'
    view.background, view.marker = 1, 2
    view.photo = view.rendered = object()
    view.info, view.reconnect_option = Value(), Value(True)
    view.job.resume = None
    view.window.geometry.return_value = '640x480+4+8'
    view.last_status, view.active_until = float('inf'), 0
    view.connected_at = 0
    view.cursor = Mock()
    return hub, view, other


def test_switch_revokes_captured_drag_system_chord_and_all_delayed_input(tmp_path):
    hub, view, other = session(tmp_path)
    desk = view.desktop
    point = SimpleNamespace(x=10, y=20)
    view.click(point, 1, True)
    view.win_next = True
    view.key(68, 0, True)
    assert [e['type'] for e in desk._take_commands()] == ['pointer_button', 'key', 'key']
    draft = view.actions_panel = Mock()
    view.pending_move = (55, 12)
    view.pending_clipboard = ('clipboard', 86)
    view.events.put(view.pending_clipboard)
    view.events.put(['synthetic-drop'])
    view.clip_job = SimpleNamespace(peer=Mock())
    clip = view.clip_job.peer
    view.set_foreground(False)
    assert not view.foreground and not view.native.enabled and not view.engaged
    assert not view.controls.keys and not view.controls.buttons and not view.win_next
    assert not view.pending_move and not view.pending_clipboard and view.events.empty()
    assert view.frame is view.photo is view.rendered is view.paint_ack is None
    assert clip.cancel.called and view.clip_job is None and draft.stop.called
    assert not draft.close.called  # A local draft is retained.
    assert desk._take_commands() == [
        dict(type='key', code=68, down=False), dict(type='key', code=91, down=False),
        dict(type='button', button=1, down=False), PAUSE]
    view.focused()
    view.click(point, 1, True)
    view.key(65, 0, True)
    view.chord((91, 67))
    view.commit(dict(type='text', text='old'))
    view.open_files(['late-drop'])
    view.paint = Mock()
    view.poll()
    assert not view.paint.called and not desk._take_commands()
    assert other.foreground and not other.desktop._take_commands()
    desk._display_paused(PAUSED)
    view.set_foreground(True)
    assert desk._take_commands() == [RESUME]
    desk._display_paused(RESUMED)
    view.click(point, 1, True)
    assert not desk._take_commands()
    desk._pending[5] = (desk._started, 0)
    view.frame, view.paint_ack = other.frame, 'new'
    view.confirm_paint(5, 0)
    assert desk.waiting_for_frame and view.paint_ack == 'new'
    view.confirm_paint(5)
    assert not view.native.enabled and not view.engaged
    assert desk._take_commands() == [dict(type='ack', sequence=5)]
    view.click(point, 1, True)
    assert view.native.enabled and view.engaged
    assert desk._take_commands() == [dict(type='pointer_button', x=10, y=20, button=1, down=True)]


@pytest.mark.parametrize('temporary', [False, True])
def test_legacy_reconnect_is_explicit_pinned_and_never_promotes_view_only(tmp_path, temporary):
    hub, view, other = session(tmp_path, legacy=True)
    view.interactive = False
    view.job.peer.temporary = temporary
    view.close = Mock()
    view.set_foreground(False)
    view.set_foreground(True)
    assert '兼容模式' in view.note.get() and '重连' in view.note.get()
    assert view.desktop.legacy_wait and not view.desktop._take_commands()
    assert not view.close.called and not hub.retries
    view.reconnect_legacy()
    if temporary:
        assert not view.close.called
    else:
        plan = view.close.call_args.kwargs['plan']
        assert plan.address == view.address and plan.fingerprint == view.job.peer.fingerprint
        assert plan.config['input'] is False and not plan.config['adapt']
        assert plan.public_id == view.job.peer.public_id


@pytest.mark.parametrize('legacy', [False, True])
def test_hidden_transport_failure_never_dials_again_or_closes_other_session(tmp_path, legacy):
    hub, view, other = session(tmp_path, legacy=legacy)
    view.set_foreground(False)
    view.job.retryable = True
    view.job.error = '模拟中断'
    view.job.done.set()
    view.poll()
    assert not hub.retries and view.closed and hub.viewers == {other.address: other}
    assert not other.job.peer.cancelled.is_set()
    assert '模拟中断' in hub.note.get()
    if legacy:
        assert '兼容模式' in hub.note.get()


def test_visible_session_title_and_menu_use_device_labels_not_addresses(tmp_path):
    hub, view, other = session(tmp_path)
    hub.device_label = lambda addr: '办公室' if addr == view.address else '办公室 2'
    view.tab_bar = object()
    view.computers = Mock()
    view.refresh_title()
    title = view.window.title.call_args.args[0]
    assert '办公室' in title and view.address not in title
    view.computer_menu()
    entries = {c.kwargs['label']: c.kwargs for c in view.computers.add_command.call_args_list}
    assert '办公室 2' in entries and '并排显示' not in entries
    hub.switch = Mock()
    entries['办公室 2']['command']()
    hub.switch.assert_called_once_with(other)


def test_minimize_notifies_once_without_stealing_focus_on_ordinary_map(tmp_path):
    hub, view, other = session(tmp_path)
    hub.viewer_hidden = Mock(side_effect=lambda v: v.set_foreground(False))
    hub.switch = Mock(side_effect=lambda v: v.set_foreground(True))
    window_event, child_event = [SimpleNamespace(widget=item) for item in (view.window, view.canvas)]
    view.window.state.return_value = 'normal'
    view.mapped(window_event)
    view.window.state.return_value = 'iconic'
    view.unmapped(child_event)
    assert not hub.viewer_hidden.called and not hub.switch.called
    view.unmapped(window_event)
    view.unmapped(window_event)
    hub.viewer_hidden.assert_called_once_with(view)
    assert not view.foreground and view.desktop._take_commands() == [PAUSE]
    view.window.state.return_value = 'normal'
    view.mapped(window_event)
    view.mapped(window_event)
    hub.switch.assert_called_once_with(view)
    assert view.foreground


def test_diagnostics_separate_preconfirmation_traffic(tmp_path):
    _, view, _ = session(tmp_path)
    stats = dict(view.desktop.metrics(), pause_inflight_bytes=1425, pause_inflight_frames=3)
    text = performance_text({}, stats, 4096)
    assert '暂停确认前' in text and '1.43 KB' in text and '3 帧' in text


def test_old_native_callbacks_and_late_clipboard_worker_cannot_reenter_new_frame(tmp_path):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    with patch('windows.pc_viewer.WindowMessages') as native:
        view.install_native()
        _, drop, _, key, commit = native.call_args.args
        before = desk.input_generation
        view.set_foreground(False)
        assert desk._take_commands() == [PAUSE]
        desk._display_paused(PAUSED)
        view.set_foreground(True)
        assert desk._take_commands() == [RESUME]
        desk._display_paused(RESUMED)
        desk._pending[1] = (desk._started, 0)
        view.confirm_paint(1)
        desk._take_commands()
        view.frame = object()
        view.native.enabled = view.engaged = True
        drop(['synthetic-drop'])
        key(65, 0, True)
        commit(dict(type='text', text='late'))
        assert not desk.send_actions([dict(type='text', text='late')], generation=before)
        assert not desk._take_commands() and view.events.empty()
        native.call_args.args[3](66, 0, True)
        assert desk._take_commands() == [dict(type='key', code=66, down=True)]


def test_action_window_title_tracks_renames_and_stop_retires_current_work(tmp_path):
    from windows.pc_actions import Actions
    hub, view, _ = session(tmp_path)
    hub.device_label = lambda _: '设计室'
    actions = view.actions_panel = Actions.__new__(Actions)
    actions.viewer = view
    actions.window, actions.target, actions.player = Mock(), Mock(), Mock()
    actions.listen_button, actions.finish_button, actions.voice_label = Mock(), Mock(), Mock()
    actions._timers = {}
    recorder = actions.recorder = Mock()
    actions.closed = False
    view.refresh_title()
    assert '设计室' in actions.window.title.call_args.args[0]
    assert '设计室' in actions.target.configure.call_args.kwargs['text']
    view.set_foreground(False)
    assert recorder.cancel.called and actions.player.cancel.called
    assert actions.recorder is None and not actions.closed


def test_closing_palette_retires_poll_focus_and_combo_callbacks(tmp_path):
    from windows.pc_actions import Actions
    _, view, _ = session(tmp_path)
    actions = view.actions_panel = Actions.__new__(Actions)
    actions.viewer = view
    actions._timers = {}
    actions.window, actions.player = Mock(), Mock()
    actions.closed, actions.recorder = False, None
    actions.window.after.side_effect = ['poll', 'step']
    actions.window.after_idle.return_value = 'focus'
    actions.poll()
    actions.focus_out(None)
    actions.schedule_step(300, lambda: pytest.fail('stale combo'))
    actions.close()
    assert {call.args[0] for call in actions.window.after_cancel.call_args_list} == {'poll', 'step', 'focus'}
    assert not actions._timers


def test_switch_back_to_already_closed_socket_never_retries_a_background_failure(tmp_path):
    hub, view, other = session(tmp_path)
    view.set_foreground(False)
    view.job.retryable = True
    view.job.error = '模拟中断'
    view.job.done.set()
    view.set_foreground(True)
    view.poll()
    assert not hub.retries and view.closed and hub.viewers == {other.address: other}
    assert not other.job.peer.cancelled.is_set()


def test_windows_split_viewer_keeps_input_closed_until_correct_lane_confirmed(tmp_path):
    from contextlib import nullcontext
    from windows.pc_client import Channel
    hub, view, other = session(tmp_path)
    desk = view.desktop
    desk.receiver.platform = 'windows'
    desk.split_input = True
    view.set_foreground(False)
    assert desk._take_commands() == [PAUSE]
    desk._display_paused(PAUSED)
    view.set_foreground(True)
    assert desk._take_commands() == [RESUME]
    desk._display_paused(RESUMED)
    desk._pending[2] = (desk._started, 0)
    view.frame = other.frame
    view.confirm_paint(2)
    assert view.frame_wait and '输入通道' in view.note.get()
    assert desk._take_commands() == [dict(type='ack', sequence=2)]
    click = SimpleNamespace(x=20, y=20)
    view.click(click, 1, True)
    assert not view.engaged and not desk._take_commands()
    side = Channel(nullcontext())
    side.duplex = lambda *args, **kwargs: iter([(b'J', dict(type='ping'))])
    desk._input_stream(side, None, None)
    assert desk._take_commands() == [dict(type='pong')] and desk.waiting_for_fence
    fence = '11111111-2222-3333-4444-555555555555'
    side.duplex = lambda *args, **kwargs: iter([(b'J', dict(type='ping', fence=fence))])
    desk._input_stream(side, None, None)
    view.paint = Mock()
    view.last_status = float('inf')
    view.poll()
    assert not view.frame_wait and not desk.waiting_for_fence
    view.click(click, 1, True)
    assert desk._take_commands() == [dict(type='pong', fence=fence),
                                     dict(type='pointer_button', x=20, y=20, button=1, down=True)]


def test_resume_replaces_idle_poll_without_waiting_for_background_interval(tmp_path):
    _, view, _ = session(tmp_path)
    view.set_foreground(False)
    view.poll()
    timer = view.timer
    view.set_foreground(True)
    assert view.window.after_cancel.call_args.args[0] == timer
    assert view.window.after.call_args.args == (1, view.poll)


def test_missing_windows_input_fence_times_out_without_sending_keys(tmp_path, monkeypatch):
    from windows import pc_desktop
    from windows.pc_client import PeerError
    _, view, _ = session(tmp_path)
    desk = view.desktop
    desk.receiver.platform = 'windows'
    desk.split_input = True
    view.set_foreground(False)
    assert desk._take_commands() == [PAUSE]
    desk._display_paused(PAUSED)
    view.set_foreground(True)
    assert desk._take_commands() == [RESUME]
    desk._display_paused(RESUMED)
    desk._pending[1] = desk._started, 0
    assert desk.presented(1)
    assert desk._take_commands() == [dict(type='ack', sequence=1)]
    monkeypatch.setattr(pc_desktop.time, 'monotonic', lambda: desk._fence_since + 16)
    desk.send(dict(type='key', code=88, down=True))
    assert not desk.commands.qsize()
    with pytest.raises(PeerError, match='输入通道'):
        desk._take_commands()


def test_fallback_input_preserves_right_modifier_and_ignores_it_after_switch(tmp_path):
    _, view, _ = session(tmp_path)
    view.native.enabled = True
    right = SimpleNamespace(keycode=17, keysym='Control_R')
    assert view.fallback_key(right, True) == 'break'
    assert view.desktop._take_commands() == [dict(type='key', code=0x19d, down=True)]
    view.set_foreground(False)
    view.fallback_key(right, True)
    assert view.desktop._take_commands() == [dict(type='key', code=0x19d, down=False), PAUSE]
