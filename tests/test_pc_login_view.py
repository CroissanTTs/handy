"""Synthetic Windows viewer sessions. No windows, networking, user data or system actions."""
from contextlib import nullcontext
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from tests.test_pc_multi_windows import Value
from tests.test_pc_viewer_pause import CAP, STATE, tiles
from tests.test_pc_viewer_tabs import session
from windows import pc_desktop, pc_login_view, pc_pairing, pc_recovery, pc_ui, pc_viewer
from windows.office_input_queue import LatestInputQueue
from windows.pc_client import Channel, Peer, PeerError
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


RESTART = 'restart-v1'
LOGIN = 'login-v1'
REQUEST = {'type': 'restart', 'action': 'request'}
ENTRY = '重启 Windows…'
EXTRAS = ('files-v1', 'files-v2', 'clipboard-v1', 'clipboard-copy-v1', 'clipboard-input-v1',
          'clipboard-runs-v1', 'clipboard-text-read-v1', pc_pairing.CLIPBOARD_SYNC,
          'ime-caret-v1', 'reconfigure', 'display-mode', 'viewport', 'voice-v1')


def receiver(*features, platform='windows', control=True, split=False):
    return ReceiverFeatures(dict(platform=platform, codec='adaptive-v4' if split else 'adaptive-v3',
                                 capabilities=list(features)), request_control=control)


@pytest.fixture
def view(tmp_path, monkeypatch):
    hub, viewer, _ = session(tmp_path)
    hub.device_label = lambda _: '书房电脑'
    viewer.window.focus_get.return_value = viewer.canvas
    viewer.window.grab_current.return_value = None
    viewer.window.after_idle.side_effect = lambda fn, *args: fn(*args)
    viewer.canvas.winfo_toplevel.return_value = viewer.window
    viewer.toolbar = Mock()
    viewer.clip_option = Value(False)
    peer, desk = viewer.job.peer, viewer.desktop
    peer.public_id = 'b' * 64
    desk.receiver = receiver('input', RESTART, CAP)
    desk.ack_on_paint = True
    viewer._binding = pc_recovery.Binding.current(peer, desk.receiver)
    monkeypatch.setattr(pc_recovery, 'paired', Mock(return_value=True))
    monkeypatch.setattr(pc_recovery, 'under_pressure', lambda: False)
    monkeypatch.setattr(pc_viewer.notices, 'Notice', Mock())
    dialog = pc_viewer.notices.Notice.return_value
    dialog.focus_get.return_value = dialog.back
    dialog.grab_current.return_value = dialog
    dialog.back.winfo_toplevel.return_value = dialog
    return viewer


def paint(view):
    desk = view.desktop
    desk._pending[1] = desk._started, 0
    view.confirm_paint(1)
    take = desk._take_media if desk.split_input else desk._take_commands
    assert take() == [dict(type='ack', sequence=1)]


def menu(view):
    view.computers = Mock()
    view.computer_menu()
    return {call.kwargs['label']: call.kwargs['command']
            for call in view.computers.add_command.call_args_list}


def prompt(view):
    command = menu(view)[ENTRY]
    command()
    notice = pc_viewer.notices.Notice
    notice.assert_called_once()
    parent, _, title, detail, cancel, label, confirm = notice.call_args.args
    assert parent is view.window and '重启' in title and '重启' in label
    assert all(part in detail for part in ('书房电脑', view.address, '未保存', '断开', '重新连接', '30 秒', '取消'))
    assert not view.native.enabled and not view.engaged
    return command, cancel, confirm


@pytest.mark.parametrize('features', [
    ReceiverFeatures(), ReceiverFeatures(dict(platform='windows')),
    receiver('input'), receiver(RESTART), receiver('input', RESTART, platform=''),
    receiver('input', RESTART, platform='macos'), receiver('input', RESTART, control=False),
    receiver('input', RESTART, split=True), receiver('input-v1', RESTART, split=True),
    receiver('input', LOGIN, RESTART),
])
def test_no_restart_from_inference_incomplete_grants_or_other_platforms(view, features):
    view.desktop.receiver = features
    paint(view)
    assert not features.supports(RESTART)
    assert ENTRY not in menu(view)


@pytest.mark.parametrize('blocked', ['unpainted', 'guest', 'visit', 'control-only', 'no-display',
                                     'no-input', 'resume', 'paused', 'recovery', 'other', 'pin', 'local-id',
                                     'invalid-pair', 'fence', 'clipboard', 'failed-input', 'ended'])
def test_restart_requires_current_authorized_visible_desktop(view, blocked):
    desk, peer = view.desktop, view.job.peer
    if blocked != 'unpainted':
        paint(view)
    if blocked == 'guest':
        peer.temporary = True
    elif blocked == 'visit':
        peer.visit = object()
    elif blocked == 'control-only':
        view.config.update(role='controller')
    elif blocked == 'no-display':
        view.config.update(display=False)
    elif blocked == 'no-input':
        view.config.update(input=False)
    elif blocked == 'resume':
        view.resume_wait = True
    elif blocked == 'paused':
        desk.paused = True
    elif blocked == 'recovery':
        view._recovery = object()
    elif blocked == 'other':
        view.foreground = False
    elif blocked == 'pin':
        peer.fingerprint = 'f' * 64
    elif blocked == 'local-id':
        peer.public_id = None
    elif blocked == 'invalid-pair':
        pc_recovery.paired.return_value = False
    elif blocked == 'fence':
        desk._fence_since = desk._started
    elif blocked == 'clipboard':
        view.clip_job = object()
    elif blocked == 'failed-input':
        desk._input_error = OSError()
    elif blocked == 'ended':
        view.job.done.set()
    assert ENTRY not in menu(view)


@pytest.mark.parametrize('split', [True, False])
def test_one_explicit_confirmation_uses_only_this_desktops_input_owner(view, split):
    desk = view.desktop
    if split:
        desk.receiver = receiver('input', 'input-v1', RESTART, split=True)
        desk.split_input = True
        desk._media_commands = LatestInputQueue()
    paint(view)
    desk.send(REQUEST)
    desk.send(dict(REQUEST, extra='ignored'))
    assert not desk.send_actions([REQUEST])
    assert not desk._take_commands()
    view.engaged = view.native.enabled = True
    command, _, confirm = prompt(view)
    view.canvas_focus_out()  # Focus moves from the disarmed canvas to its own dialog.
    dialog = pc_viewer.notices.Notice.return_value
    bindings = {call.args[0]: call.args[1] for call in dialog.bind.call_args_list}
    bindings['<FocusOut>'](SimpleNamespace(widget=dialog))  # The cancel button now owns focus.
    assert not desk._take_commands()
    confirm()
    confirm()
    command()
    assert pc_viewer.notices.Notice.call_count == 1
    assert desk._take_commands() == [REQUEST]
    assert not desk._take_commands()
    # A freshly opened menu on the same desktop must not offer a second
    # request, even after the first command left the local queue.
    assert ENTRY not in menu(view)
    assert not desk.request_restart(desk.input_generation, lambda: True)
    assert not desk._take_commands()
    if split:
        assert not desk._take_media()
    assert all(not v.desktop._take_commands() for v in view.hub.viewers.values())
    assert 'restart' not in str(view.reconnect_plan().config)


@pytest.mark.parametrize('reason', ['cancel', 'blur', 'unfocused', 'other-grab', 'timeout', 'generation', 'replacement',
                                    'identity', 'grant', 'job', 'frame', 'suspended', 'busy'])
def test_confirmation_cannot_outlive_its_target_or_be_replayed(view, reason):
    paint(view)
    desk = view.desktop
    _, cancel, confirm = prompt(view)
    dialog = pc_viewer.notices.Notice.return_value
    if reason == 'cancel':
        cancel()
    elif reason == 'blur':
        bindings = {call.args[0]: call.args[1] for call in dialog.bind.call_args_list}
        dialog.focus_get.return_value = None
        bindings['<FocusOut>'](SimpleNamespace(widget=dialog))
        dialog.focus_get.return_value = dialog.back
    elif reason == 'unfocused':
        dialog.focus_get.return_value = None
    elif reason == 'other-grab':
        dialog.grab_current.return_value = Mock()
    elif reason == 'timeout':
        dialog.after.call_args.args[1]()
    elif reason == 'generation':
        desk._generation += 1
        paint(view)
    elif reason == 'replacement':
        view.hub.viewers[view.address] = object()
    elif reason == 'identity':
        pc_recovery.paired.return_value = False
    elif reason == 'grant':
        desk.receiver = receiver('input')
    elif reason == 'job':
        view.job.done.set()
    elif reason == 'frame':
        view.frame = None
    elif reason == 'suspended':
        desk.waiting_for_frame = True
    elif reason == 'busy':
        desk.commands = LatestInputQueue(1)
        desk.send({'type': 'pong'})
    confirm()
    confirm()
    assert not view.job.peer.cancelled.is_set()
    assert desk._take_commands() == ([{'type': 'pong'}] if reason == 'busy' else [])


@pytest.mark.parametrize('change', ['focus', 'generation', 'cancel', 'peer', 'permission', 'expiry'])
def test_deferred_restart_is_retired_before_tls_drain(view, monkeypatch, change):
    paint(view)
    desk = view.desktop
    _, _, confirm = prompt(view)
    confirm()
    assert desk.commands.qsize() == 1
    if change == 'focus':
        view.lost_focus()
    elif change == 'generation':
        desk._generation += 1
        desk._painted_generation = desk._generation
    elif change == 'cancel':
        desk.peer.cancelled.set()
    elif change == 'peer':
        desk.peer.address = '192.0.2.88'
    elif change == 'permission':
        pc_recovery.paired.return_value = False
    else:
        monkeypatch.setattr(pc_desktop, 'time', SimpleNamespace(monotonic=lambda: float('inf')))
    assert not desk._take_commands()


def test_unsent_restart_can_be_reconfirmed_but_a_submitted_one_cannot(view):
    paint(view)
    desk = view.desktop
    generation = desk.input_generation
    assert desk.request_restart(generation, lambda: False)
    assert not desk.can_restart(generation)
    assert ENTRY not in menu(view)
    assert not desk._take_commands()
    assert desk.can_restart(generation)
    assert desk.request_restart(generation, lambda: True)
    assert desk._take_commands() == [REQUEST]
    desk._generation += 1
    paint(view)
    assert not desk.can_restart(desk.input_generation)
    assert not desk.request_restart(desk.input_generation, lambda: True)
    assert not desk._take_commands()


@pytest.mark.parametrize('change', ['hidden', 'another-window', 'other-grab', 'generation', 'expired'])
def test_menu_command_still_requires_focus_and_its_original_presentation(view, change, monkeypatch):
    paint(view)
    command = menu(view)[ENTRY]
    if change == 'hidden':
        view.window.winfo_viewable.return_value = False
    elif change == 'another-window':
        view.window.focus_get.return_value = Mock()
    elif change == 'other-grab':
        view.window.grab_current.return_value = Mock()
    elif change == 'generation':
        view.desktop._generation += 1
        paint(view)
    else:
        monkeypatch.setattr(pc_login_view, 'time', SimpleNamespace(monotonic=lambda: float('inf')))
    command()
    assert not pc_viewer.notices.Notice.called and not view.desktop._take_commands()


@pytest.mark.parametrize('step', ['minimize', 'close', 'wait', 'focus', 'child-blur', 'top-level-focus'])
def test_window_lifecycle_retires_dialog_or_pending_request(view, step):
    paint(view)
    _, _, confirm = prompt(view)
    if step == 'minimize':
        view.set_foreground(False)
    elif step == 'close':
        view.close()
    elif step == 'wait':
        view.desktop.waiting_for_frame = True
        view.wait_for_display()
    elif step == 'focus':
        view.lost_focus()
    elif step == 'child-blur':
        dialog = pc_viewer.notices.Notice.return_value
        dialog.focus_get.return_value = None
        bindings = {call.args[0]: call.args[1] for call in dialog.bind.call_args_list}
        bindings['<FocusOut>'](SimpleNamespace(widget=dialog.back))
        dialog.focus_get.return_value = dialog.back
    else:
        confirm()
        view.restart_focus_out(SimpleNamespace(widget=view.window))
    assert view._restart_prompt is None
    confirm()
    assert REQUEST not in view.desktop._take_commands()


@pytest.mark.parametrize('split', [False, True])
def test_login_only_accepts_individual_keys_and_pointer_and_never_promotes_a_still(view, split):
    desk = view.desktop
    features = desk.receiver = receiver('input', 'input-v1', LOGIN, CAP, *EXTRAS, split=split)
    assert features.supports(LOGIN) and features.supports('input') and features.supports(CAP)
    assert all(not features.supports(name) for name in (*EXTRAS, RESTART))
    assert not pc_viewer.clipboard_default(features)
    assert not features.viewport_modes
    paint(view)
    view.refresh_title()
    assert 'Windows 登录' in view.window.title.call_args.args[0]
    assert view._last_presented is None
    view._last_presented = view.frame[1]
    assert pc_recovery.Still.remember(view) is None
    assert not pc_recovery.Still(view._binding, view.frame[1]).matches(view.job.peer, features)
    assert ENTRY not in menu(view)
    for event in (dict(type='text', text='synthetic'), dict(type='clipboard_write', text='synthetic'),
                  REQUEST, dict(type='key', code=17, down=True, extra='invalid')):
        desk.send(event)
    assert not desk.send_actions([dict(type='text', text='synthetic')])
    assert not desk.send_actions([dict(type='key', code=65, down=down) for down in (True, False)])
    assert not desk._take_commands()
    point = SimpleNamespace(x=10, y=20)
    for down in (True, False):
        view.click(point, 1, down)
    assert view.native.enabled and view.ime_anchor is None
    assert not view.native.position_ime.called
    assert 'Windows 登录' in view.note.get()
    for down in (True, False):
        view.key(65, 0, down)
    assert desk._take_commands() == [
        *[dict(type='pointer_button', button=1, x=10, y=20, down=down) for down in (True, False)],
        *[dict(type='key', code=65, down=down) for down in (True, False)]]


def test_login_does_not_open_local_ime_files_clipboard_or_action_preview(view, monkeypatch):
    desk = view.desktop
    desk.receiver = receiver('input', 'input-v1', LOGIN, *EXTRAS, split=True)
    paint(view)
    monkeypatch.setattr(pc_viewer, 'WindowMessages', Mock())
    pc_viewer.WindowMessages.return_value.handles = []
    monkeypatch.setattr(pc_ui, 'Transfers', Mock(side_effect=AssertionError('files')))
    monkeypatch.setattr(pc_viewer.pc_clipboard, 'sequence', Mock(side_effect=AssertionError('clipboard')))
    monkeypatch.setattr(pc_viewer.pc_sync_link, 'Link', Mock(side_effect=AssertionError('sync')))
    monkeypatch.setattr('windows.pc_actions.open_actions', Mock(side_effect=AssertionError('actions')))
    view.install_native()
    _, drop, _, _, commit = pc_viewer.WindowMessages.call_args.args
    assert commit is None and view.native.shortcut_gate is None
    drop(['synthetic-drop'])
    assert view.events.empty()
    view.engaged = view.native.enabled = True
    view.commit(dict(type='text', text='synthetic'))
    view.open_files()
    view.hub.files(view.address)
    assert 'Windows 登录' in view.hub.note.get()
    view.open_actions()
    view.clip_option.set(True)
    view.toggle_clipboard()
    assert not view.cross_keys and not view.clip_option.get()
    view.exchange(True)
    view.paste_local_text()
    view.clipboard_shortcut(86)
    view.poll_sync()
    view.chord((17, 86))
    assert not desk._take_commands()


@pytest.mark.parametrize('modifier,key', [(17, 86), (163, 86), (16, 45), (91, 86)])
def test_login_drops_paste_shortcuts_even_if_a_stale_sync_preference_is_true(view, monkeypatch, modifier, key):
    desk = view.desktop
    desk.receiver = receiver('input', LOGIN)
    paint(view)
    view.engaged = view.native.enabled = view.cross_keys = True
    monkeypatch.setattr(pc_viewer.pc_clipboard, 'sequence', Mock(side_effect=AssertionError('clipboard')))
    for down, code in ((True, modifier), (True, key), (False, key), (False, modifier)):
        view.key(code, 0, down)
    events = desk._take_commands()
    assert [e['down'] for e in events] == [True, False]
    assert not view.controls.keys and not desk._held and view.events.empty()
    view.key(86, 0, True)
    view.key(86, 0, False)
    assert desk._take_commands() == [dict(type='key', code=86, down=down) for down in (True, False)]


def test_sign_in_context_and_drops_are_disabled_only_for_viewer_handles(monkeypatch):
    native = SimpleNamespace(handles=[15, 16], root=15, shell=Mock())
    api = Mock()
    monkeypatch.setattr(pc_login_view, 'c', api)
    pc_login_view.restrict_native(native)
    native.shell.DragAcceptFiles.assert_called_once_with(15, False)
    associate = api.WinDLL.return_value.ImmAssociateContext
    assert [entry.args for entry in associate.call_args_list] == [(15, None), (16, None)]


def test_login_allows_altgr_combinations_for_ordinary_typing(view):
    view.desktop.receiver = receiver('input', LOGIN)
    paint(view)
    view.engaged = view.native.enabled = True
    for code in (17, 165, 86):
        view.key(code, 0, True)
    for code in (86, 165, 17):
        view.key(code, 0, False)
    assert [item['down'] for item in view.desktop._take_commands()] == [True] * 3 + [False] * 3


@pytest.mark.parametrize('platform,login', [('windows', True), ('windows', False), ('macos', False)])
def test_real_viewer_builder_omits_local_input_surfaces_only_during_sign_in(view, monkeypatch, platform, login):
    class Variable(Value):
        def __init__(self, parent, value=None):
            super().__init__(value)
        def trace_add(self, *args):
            pass

    desk = view.desktop
    desk.receiver = receiver('input', 'clipboard-v1', 'files-v1', *([LOGIN] if login else []), platform=platform)
    tk = Mock()
    tk.BooleanVar = tk.StringVar = tk.IntVar = Variable
    tk.Toplevel.return_value.winfo_screenwidth.return_value = 1280
    tk.Toplevel.return_value.winfo_screenheight.return_value = 960
    monkeypatch.setattr(pc_viewer, 'tk', tk)
    monkeypatch.setattr(pc_viewer.window_caption, 'private_preview', Mock())
    monkeypatch.setattr(pc_viewer.ImageTk, 'PhotoImage', Mock())
    monkeypatch.setattr(pc_viewer, 'pointer_image', Mock(return_value=(None, 4)))
    monkeypatch.setattr(pc_viewer, 'SessionBar', Mock())
    monkeypatch.setattr(pc_viewer, 'WindowMessages', Mock(return_value=Mock(handles=[])))
    monkeypatch.setattr(pc_viewer.pc_keymap.Layouts, 'read', Mock(return_value={}))
    v = pc_viewer.Viewer(view.hub, desk, view.job, view.config)
    menus = [call.args[0] for call in v.toolbar.menu.call_args_list]
    buttons = [call.args[0] for call in v.toolbar.button.call_args_list]
    assert ('剪贴板' in menus) is not login
    assert ('文件传输' in buttons) is not login
    assert ('快捷操作' in buttons) is not login
    assert v.cross_keys is not login and v.clip_option.get() is not login
    assert pc_viewer.pc_keymap.Layouts.read.called is not login
    assert (pc_viewer.WindowMessages.call_args.args[-1] is None) is login
    if login:
        assert 'Windows 登录' in v.note.get()


def test_cancelled_login_discards_unsent_and_held_keys(view):
    desk = view.desktop
    desk.receiver = receiver('input', LOGIN)
    paint(view)
    desk.send(dict(type='key', code=17, down=True))
    assert desk._take_commands()
    desk.send(dict(type='key', code=17, down=False))
    desk.cancel()
    assert not desk._held and not desk.commands.qsize()


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('platform', ['macos', '', 'unknown'])
@pytest.mark.parametrize('control', [False, True])
@pytest.mark.parametrize('extra', [(), ('clipboard-v1', 'files-v1', 'files-v2'), (RESTART,)])
def test_unsupported_login_cannot_open_an_ordinary_desktop(split, platform, control, extra):
    base = ('input', 'display-pause-v1', 'input-v1') if split else ('input', 'display-pause-v1')
    with pytest.raises(PeerError, match='不支持此设备的登录界面'):
        receiver(*base, LOGIN, *extra, platform=platform, control=control, split=split)


def test_macos_and_normal_windows_keep_existing_capabilities():
    for platform in ('windows', 'macos'):
        features = receiver('input', 'input-v1', *EXTRAS, RESTART, platform=platform, split=True)
        assert features.supports(RESTART) == (platform == 'windows')
        assert all(features.supports(name) for name in EXTRAS)
        assert pc_viewer.clipboard_default(features)
    mac = receiver('input', 'files-v1', RESTART, platform='macos')
    assert mac.supports('files-v1') and mac.supports('input')
    assert not mac.supports(LOGIN) and not mac.supports(RESTART)


def test_login_waits_for_real_presentation_on_existing_display_path(tmp_path, monkeypatch):
    peer = Peer(tmp_path, 'synthetic.invalid')
    peer.fingerprint, peer.public_id = 'a' * 64, 'b' * 64
    desk = Desktop(peer, ack_on_paint=True)
    channel = Channel(nullcontext())
    channel.codec = 'adaptive-v3'
    channel.send = Mock()
    channel.receive = lambda _: dict(type='ready', platform='windows', tile=64, codec=channel.codec,
                                     capabilities=[LOGIN, 'input'])
    peer.connect = Mock(return_value=channel)
    monkeypatch.setattr(pc_desktop, 'StreamWake', Mock())

    def stream(take, *args, **kwargs):
        yield b'J', STATE
        yield b'F', tiles(4)
        frame = desk.frames.get(timeout=2)
        key = dict(type='key', code=13, down=True)
        desk.send(key)
        assert not take() and desk.waiting_for_frame
        assert desk.presented(frame[0])
        desk.send(key)
        assert take() == [dict(type='ack', sequence=4), key]

    channel.duplex = stream
    desk.run(configuration('office'))
    assert peer.connect.call_count == 1 and peer.connect.call_args.args == ('adaptive-v3',)


@pytest.mark.parametrize('invalid', ['guest', 'visit', 'unpaired', 'controller', 'view-only', 'no-input'])
def test_prelogin_rejects_invalid_session_before_starting_input(view, monkeypatch, invalid):
    peer = view.job.peer
    peer.temporary = invalid == 'guest'
    if invalid == 'unpaired':
        peer.public_id = None
    if invalid == 'visit':
        peer.visit = object()
    channel = Channel(nullcontext())
    channel.codec = 'adaptive-v4'
    channel.send = Mock()
    features = [LOGIN, 'input'] if invalid == 'no-input' else [LOGIN, 'input', 'input-v1']
    channel.receive = lambda _: dict(type='ready', platform='windows', tile=64, codec=channel.codec,
                                     capabilities=features)
    channel.duplex = Mock(side_effect=AssertionError('unexpected stream'))
    peer.connect = Mock(return_value=channel)
    peer.connect_input = Mock(side_effect=AssertionError('unexpected input connection'))
    monkeypatch.setattr(pc_desktop, 'StreamWake', Mock())
    config = configuration()
    if invalid == 'controller':
        config.update(role='controller', display=False)
    if invalid == 'view-only':
        config.update(input=False)
    with pytest.raises(PeerError, match='Windows 登录'):
        Desktop(peer, ack_on_paint=True).run(config)


@pytest.mark.parametrize('login', [True, False])
def test_split_desktop_uses_bound_input_stream_and_never_sends_request_as_media(view, monkeypatch, login):
    """Drive the actual media and input workers with generated tiles and memory-only channels."""
    peer = view.job.peer
    desk = view.desktop = Desktop(peer, ack_on_paint=True)
    view.controls.send = desk.send
    media, side = Channel(nullcontext()), Channel(MagicMock())
    media.codec, side.codec, media.nonce = 'adaptive-v4', 'input-v1', 'demo-session'
    media.send = Mock()
    media.receive = lambda _: dict(type='ready', platform='windows', tile=64, codec=media.codec,
                                   capabilities=[LOGIN if login else RESTART, 'input', 'input-v1', CAP])
    peer.connect, peer.connect_input = Mock(return_value=media), Mock(return_value=side)
    monkeypatch.setattr(pc_desktop, 'StreamWake', Mock())
    queued, drained, inputs = threading.Event(), threading.Event(), []

    def input_stream(take, *args, **kwargs):
        if queued.wait(3):
            inputs.extend(take())
            inputs.extend(take())
        drained.set()
        return ()

    def video_stream(take, *args, **kwargs):
        yield b'J', STATE
        yield b'F', tiles(9)
        view.frame = desk.frames.get(timeout=2)
        assert ENTRY not in menu(view)
        view.confirm_paint(9)
        if login:
            assert ENTRY not in menu(view)
            view.engaged = view.native.enabled = True
            view.key(13, 0, True)
            view.key(13, 0, False)
        else:
            _, _, confirm = prompt(view)
            confirm()
        queued.set()
        assert drained.wait(3)
        assert take() == [dict(type='ack', sequence=9)] and not take()

    media.duplex, side.duplex = video_stream, input_stream
    desk.run(configuration('office'))
    assert peer.connect.call_count == peer.connect_input.call_count == 1
    assert peer.connect_input.call_args.args == (media.nonce,)
    assert inputs == ([dict(type='key', code=13, down=down) for down in (True, False)] if login else [REQUEST])
