"""Native title-bar contract. These tests do not open any windows."""
import ctypes as c
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import visuals, window_caption


@pytest.fixture
def api(monkeypatch):
    outer = 0x1_0000_0001
    writes = []

    def set_attribute(hwnd, number, value, size):
        assert size == 4
        writes.append((hwnd, number, c.cast(value, c.POINTER(c.c_uint32))[0]))
        return 0

    def parameters(action, size, value, flags):
        assert action == 0x42 and size == c.sizeof(window_caption._HighContrast) and flags == 0
        config = c.cast(value, c.POINTER(window_caption._HighContrast)).contents
        assert config.cbSize == size
        config.dwFlags = 1 if functions.contrast else 0
        return 1

    functions = SimpleNamespace(
        outer=outer, ancestor=Mock(return_value=outer), set_attribute=Mock(side_effect=set_attribute),
        parameters=Mock(side_effect=parameters), contrast=False, writes=writes,
    )
    monkeypatch.setattr(window_caption, '_functions', lambda: (
        functions.ancestor, functions.set_attribute, functions.parameters))
    return functions


@pytest.mark.parametrize(('mode', 'background', 'text'), [
    ('dark', 0x1e1c1b, 0xedf0f1),
    ('light', 0xf8fbfc, 0x212322),
])
def test_palette_applies_to_the_native_wrapper_in_colorref_order(api, monkeypatch, mode, background, text):
    monkeypatch.setattr(visuals, 'MODE', mode)
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.native_bar(window)
    api.ancestor.assert_called_once_with(123, 2)
    assert api.writes == [
        (api.outer, 20, int(mode == 'dark')), (api.outer, 35, background), (api.outer, 36, text),
    ]


def test_high_contrast_restores_windows_defaults(api, monkeypatch):
    monkeypatch.setattr(visuals, 'MODE', 'dark')
    api.contrast = True
    window_caption.native_bar(SimpleNamespace(winfo_id=lambda: 123))
    assert api.writes == [(api.outer, 20, 0), (api.outer, 35, 0xffffffff), (api.outer, 36, 0xffffffff)]


def test_private_and_live_choices_survive_a_new_native_wrapper(api):
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.private_preview(window)
    assert api.writes == [(api.outer, 7, 1), (api.outer, 11, 1)]
    api.ancestor.return_value = 456
    window_caption.native_bar(window)
    assert api.writes[2:4] == [(456, 7, 1), (456, 11, 1)]
    window_caption.private_preview(window, False)
    assert api.writes[-2:] == [(456, 7, 0), (456, 11, 0)]
    api.ancestor.return_value = 789
    window_caption.native_bar(window)
    assert api.writes[-5:-3] == [(789, 7, 0), (789, 11, 0)]


@pytest.fixture
def viewer(tmp_path, api, monkeypatch):
    from tests.test_pc_multi_windows import Value
    from tests.test_pc_viewer_tabs import session
    from windows import pc_viewer

    class Variable(Value):
        def __init__(self, parent, value=None):
            super().__init__(value)

        def trace_add(self, *args):
            pass

    hub, shell, _ = session(tmp_path)
    tk = Mock(BooleanVar=Variable, StringVar=Variable, IntVar=Variable)
    tk.Toplevel.return_value = shell.window
    shell.window.winfo_id.return_value = 123
    shell.window.winfo_screenwidth.return_value = 1280
    shell.window.winfo_screenheight.return_value = 960
    shell.window.state.return_value = 'normal'
    monkeypatch.setattr(pc_viewer, 'tk', tk)
    monkeypatch.setattr(pc_viewer.ImageTk, 'PhotoImage', Mock())
    monkeypatch.setattr(pc_viewer, 'pointer_image', Mock(return_value=(None, 4)))
    monkeypatch.setattr(pc_viewer, 'SessionBar', Mock())
    monkeypatch.setattr(pc_viewer, 'WindowMessages', Mock(return_value=Mock(handles=[])))
    monkeypatch.setattr(pc_viewer.pc_keymap.Layouts, 'read', lambda *_: {})
    view = pc_viewer.Viewer(hub, shell.desktop, shell.job, shell.config)
    hub.viewers[view.address] = view
    view.frame, view.cursor = shell.frame, shell.cursor
    return view


def present(view, sequence):
    view.frame = (sequence, *view.frame[1:])
    view.desktop._pending[sequence] = (view.desktop._started, 0)
    view.confirm_paint(sequence, view._epoch)


@pytest.mark.parametrize('platform', ['windows', 'macos'])
@pytest.mark.parametrize('control', [True, False])
def test_regular_desktop_goes_live_after_a_confirmed_paint_and_stays_live_on_blur(
        api, viewer, platform, control):
    from windows.pc_desktop import ReceiverFeatures

    viewer.desktop.receiver = ReceiverFeatures(dict(platform=platform, capabilities=['input'] if control else []))
    viewer.interactive = control
    viewer.confirm_paint(1, viewer._epoch)  # No pending frame to accept.
    assert api.writes == [(api.outer, 7, 1), (api.outer, 11, 1)]
    present(viewer, 1)
    assert api.writes[-2:] == [(api.outer, 7, 0), (api.outer, 11, 0)]
    viewer.native.enabled = viewer.engaged = control
    viewer.window.focus_get.return_value = None
    viewer.canvas_focus_out()
    present(viewer, 2)
    assert not viewer.native.enabled and not viewer.engaged
    assert len(api.writes) == 4  # No native toggles per frame or when Alt+Tab takes keyboard focus.
    assert viewer.desktop._take_commands() == [dict(type='ack', sequence=i) for i in (1, 2)]
    for handle in (456, 789):
        api.ancestor.return_value = handle
        viewer.fullscreen()
        assert api.writes[-2:] == [(handle, 7, 0), (handle, 11, 0)]


@pytest.mark.parametrize('case', ['login', 'temporary', 'superseded', 'cancelled', 'finished', 'unknown'])
def test_sensitive_or_expired_desktops_never_go_live(api, viewer, case):
    from windows.pc_desktop import ReceiverFeatures

    if case == 'login':
        viewer.desktop.receiver = ReceiverFeatures(dict(platform='windows', capabilities=['input', 'login-v1']))
    elif case == 'unknown':
        viewer.desktop.receiver = ReceiverFeatures(dict(platform='other', capabilities=['input']))
    elif case == 'temporary':
        viewer.job.peer.temporary = True
    elif case == 'superseded':
        viewer.hub.viewers.pop(viewer.address)
    elif case == 'cancelled':
        viewer.job.peer.cancelled.set()
    else:
        viewer.job.done.set()
    present(viewer, 1)
    viewer.fullscreen()
    assert api.writes and all(value == 1 for _, _, value in api.writes)


def test_pause_and_resume_never_expose_a_parked_or_unacknowledged_frame(api, viewer):
    from tests.test_pc_viewer_pause import CAP, PAUSE, PAUSED, RESUME, RESUMED
    from windows.pc_desktop import ReceiverFeatures

    viewer.desktop.receiver = ReceiverFeatures(dict(platform='windows', capabilities=['input', 'input-v1', CAP]))
    viewer.desktop.split_input = True
    present(viewer, 1)
    old_epoch, old_frame = viewer._epoch, viewer.frame
    assert api.writes[-1] == (api.outer, 11, 0)
    viewer.window.state.return_value = 'iconic'
    event = SimpleNamespace(widget=viewer.window)
    viewer.unmapped(event)
    assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]
    assert viewer.frame is None and not viewer.native.enabled
    assert viewer.desktop._take_commands() == [PAUSE]
    viewer.desktop._display_paused(PAUSED)
    viewer.window.state.return_value = 'normal'
    viewer.mapped(event)
    assert viewer.desktop._take_commands() == [RESUME]
    viewer.desktop._display_paused(RESUMED)
    viewer.frame = old_frame
    viewer.confirm_paint(1, old_epoch)
    assert len(api.writes) == 6
    present(viewer, 2)
    assert viewer.desktop.waiting_for_fence and len(api.writes) == 6
    viewer.desktop._fence_since, viewer.desktop.waiting_for_frame = None, False
    viewer.paint = Mock()
    viewer.poll()
    assert api.writes[-2:] == [(api.outer, 7, 0), (api.outer, 11, 0)]
    assert not viewer.native.enabled


@pytest.mark.parametrize('controlled', [False, True])
def test_mac_live_window_preview_never_keeps_pixels_across_same_size_replacement(api, viewer, controlled):
    from tests.test_pc_viewer_pause import STATE
    from windows.pc_desktop import ReceiverFeatures
    viewer.desktop.receiver = ReceiverFeatures(dict(platform='macos',
        capabilities=['display-pause-v1']+(['input'] if controlled else [])))

    viewer.interactive = controlled
    present(viewer, 1)
    initial = viewer.frame
    assert viewer._last_presented is None
    assert api.writes[-2:] == [(api.outer, 7, 0), (api.outer, 11, 0)]
    for seq in (2, 3):  # The current protocol cannot identify the kind of replacement.
        old_epoch = viewer._epoch
        viewer.desktop._received_source = True
        viewer.desktop._display_state(STATE)
        viewer._set_preview(True, remap=True)
        assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]
        viewer.wait_for_display()
        assert viewer.frame is None
        viewer.frame = initial
        viewer.confirm_paint(1, old_epoch)
        viewer._set_preview(True, remap=True)
        assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]
        present(viewer, seq)
        viewer._set_preview(True, remap=True)
        assert viewer.frame[0]==seq and viewer._last_presented is viewer._still is None
        assert api.writes[-2:] == [(api.outer, 7, 0), (api.outer, 11, 0)]
    at_close = []
    viewer.hub.viewer_closed = lambda *_: at_close.extend(api.writes[-2:])
    viewer.close()
    viewer.confirm_paint(2, viewer._epoch)
    assert at_close == api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]


def test_mac_task_preview_toggle_never_publishes_an_unconfirmed_frame(api, viewer):
    assert viewer.desktop.receiver.platform == 'macos'
    viewer.preview_option.set(False)
    viewer.change_task_preview()
    viewer.preview_option.set(True)
    viewer.change_task_preview()
    assert all(value == 1 for _, _, value in api.writes)
    present(viewer, 1)
    assert viewer._live_preview
    viewer.preview_option.set(False)
    viewer.change_task_preview()
    assert not viewer._live_preview
    present(viewer, 2)
    viewer.fullscreen()
    assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]
    assert not viewer.reconnect_plan().task_preview
    # A static desktop may never send another picture. Reuse only the live window.
    viewer.preview_option.set(True)
    viewer.change_task_preview()
    assert viewer._live_preview and viewer._last_presented is viewer._still is None
    assert viewer.desktop._take_commands() == [dict(type='ack', sequence=i) for i in (1, 2)]
    viewer.job.peer.cancelled.set()
    viewer.change_task_preview()
    assert not viewer._live_preview


def test_saved_preview_changes_neither_resolution_nor_remote_controls(api, viewer, tmp_path):
    from dataclasses import replace
    from windows import pc_pairing, pc_picture

    peer = viewer.job.peer
    pc_pairing.write_map(tmp_path/'pc-peers.json', {viewer.address: peer.fingerprint})
    original = pc_picture.select(tmp_path, viewer.address, peer.fingerprint)
    initial = replace(original.value, strategy='office', refresh=30)
    assert pc_picture.save(tmp_path, original, initial)
    viewer.desktop.picture = pc_picture.select(tmp_path, viewer.address, peer.fingerprint)
    viewer.picture_setup()
    present(viewer, 1)
    viewer.preview_option.set(False)
    viewer.change_task_preview()
    assert not viewer._live_preview
    saved = pc_picture.select(tmp_path, viewer.address, peer.fingerprint)
    assert saved.value == replace(initial, task_preview=False)
    assert viewer.picture_selection == saved
    plan = viewer.reconnect_plan()
    assert not plan.task_preview and 'task_preview' not in plan.config
    assert viewer.desktop._take_commands() == [dict(type='ack', sequence=1)]
    viewer.job.resume = plan
    viewer.picture_setup()
    viewer._set_preview(True)
    assert not viewer._live_preview
    # A stale tab must never overwrite a newer, unrelated picture setting.
    other = replace(saved.value, refresh=60)
    assert pc_picture.save(tmp_path, saved, other)
    viewer.preview_option.set(True)
    viewer.change_task_preview()
    assert viewer._live_preview and '未能保存' in viewer.note.get()
    assert pc_picture.select(tmp_path, viewer.address, peer.fingerprint).value == other


def test_missing_profile_and_opted_out_retry_start_private(api, viewer):
    viewer.desktop.device_hints = True
    viewer.desktop.picture = None
    viewer.picture_setup()
    present(viewer, 1)
    assert not viewer._live_preview
    viewer.desktop.device_hints = False
    viewer.job.resume = SimpleNamespace(task_preview=False)
    viewer.picture_setup()
    present(viewer, 2)
    assert not viewer._live_preview and all(value == 1 for _, _, value in api.writes)


def test_recovery_curtain_stays_private_until_the_new_owner_and_paint_are_accepted(api, viewer, monkeypatch):
    from windows import pc_recovery

    present(viewer, 1)
    curtain = Mock()
    monkeypatch.setattr(pc_recovery, 'resuming', lambda *_: curtain)
    viewer._show_recovery()
    assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]
    viewer.confirm_paint(2, viewer._epoch)
    assert not curtain.close.called
    viewer._binding = Mock()
    viewer._binding.matches.return_value = False
    viewer.hub.viewer_closed = Mock()
    present(viewer, 2)
    assert viewer.closed and curtain.close.called
    assert api.writes[-2:] == [(api.outer, 7, 1), (api.outer, 11, 1)]


@pytest.mark.parametrize('interrupted', [False, True])
def test_recovery_removal_waits_for_a_clean_redraw_and_cannot_unhide_a_new_epoch(
        api, viewer, monkeypatch, interrupted):
    from windows import pc_recovery
    from windows.pc_desktop import ReceiverFeatures

    viewer.desktop.receiver=ReceiverFeatures(dict(platform='windows',capabilities=['input','display-pause-v1']))
    present(viewer, 1)
    monkeypatch.setattr(pc_recovery, 'resuming', Mock())
    viewer._show_recovery()
    viewer.desktop.waiting_for_frame = viewer.frame_wait = True
    present(viewer, 2)
    assert viewer._recovery is None
    assert api.writes[-1] == (api.outer, 11, 1)
    restore, *args = viewer.window.after_idle.call_args.args
    if interrupted:
        viewer.set_foreground(False)
    restore(*args)
    assert api.writes[-1] == (api.outer, 11, int(interrupted))


def test_root_and_two_viewers_keep_independent_choices_at_map_even_without_theme_data(api, viewer):
    from windows.pc_desktop import ReceiverFeatures

    bindings = {}
    root = SimpleNamespace(winfo_class=lambda: 'Handy', winfo_id=lambda: 1)
    root.bind_class = lambda tag, event, callback, add: bindings.setdefault(tag, callback)
    login = next(other for other in viewer.hub.viewers.values() if other is not viewer)
    viewer.desktop.receiver=ReceiverFeatures(dict(platform='windows',capabilities=['input']))
    login.window.winfo_id.return_value = 456
    login.desktop.receiver = ReceiverFeatures(dict(platform='windows', capabilities=['input', 'login-v1']))
    api.ancestor.side_effect = lambda client, _: client
    window_caption.watch_captions(root)
    window_caption.private_preview(root)
    window_caption.private_preview(login.window)
    present(viewer, 1)
    present(login, 1)
    api.writes.clear()
    api.parameters.side_effect = lambda *_: 0
    api.ancestor.side_effect = lambda client, _: client + 1000
    for tag, window in [('Handy', root), ('Toplevel', viewer.window), ('Toplevel', login.window)]:
        bindings[tag](SimpleNamespace(widget=window))
    assert api.writes == [(1001, 7, 1), (1001, 11, 1), (1123, 7, 0), (1123, 11, 0),
                          (1456, 7, 1), (1456, 11, 1)]
    viewer.job.peer.cancelled.set()
    viewer.paint = Mock()
    viewer.poll()
    assert api.writes[-2:] == [(1123, 7, 1), (1123, 11, 1)]


@pytest.mark.parametrize('mode', ['desktop', 'files', 'renew'])
def test_root_hides_approval_until_clean_redraw_and_ignores_a_stale_idle_callback(
        tmp_path, api, monkeypatch, mode):
    import threading
    from tests.test_pc_multi_windows import picker
    from windows import pc_recovery, pc_ui

    hub = picker(tmp_path)
    hub.window = Mock(spec=pc_ui.tk.Tk)
    hub.window.winfo_id.return_value = 123
    hub.embedded, hub.home = True, Mock()
    hub.home.files.requested_from = 'files'
    monkeypatch.setattr(pc_ui, 'Job', lambda peer, _: SimpleNamespace(
        peer=peer, done=threading.Event(), note='请核对测试码'))
    monkeypatch.setattr(pc_ui, '_theme', Mock())
    monkeypatch.setattr(pc_recovery, 'Curtain', Mock())
    hub.start(mode)
    assert api.writes == [(api.outer, 7, 1), (api.outer, 11, 1)]
    hub.job.peer.phase = 'pair'
    hub.note.set(hub.progress_text(hub.job))
    hub.cancel()
    assert api.writes[-1] == (api.outer, 11, 1)
    restore = hub.window.after_idle.call_args.args[0]
    hub.start(mode)
    hub.cancel()
    restore()  # The first request's cleanup cannot reveal a newer request.
    assert all(value == 1 for _, _, value in api.writes)
    hub.window.after_idle.call_args.args[0]()
    assert api.writes[-2:] == [(api.outer, 7, 0), (api.outer, 11, 0)]
    assert '测试码' not in hub.note.get()
    if mode == 'files':
        hub.home.files.detail.config.assert_called_with(text='')
    hub.start(mode)
    hub.closed = True
    hub.cancel()
    assert api.writes[-1] == (api.outer, 11, 1)


def test_live_theme_change_updates_open_dialogs_and_main_window(api, monkeypatch):
    from windows import host_ui

    monkeypatch.setattr(visuals, 'MODE', 'dark')
    root = Mock(spec=host_ui.tk.Tk)
    dialog = Mock(spec=host_ui.tk.Toplevel)
    for client, widget in enumerate((root, dialog), 1):
        widget.winfo_id.return_value = client
        widget.keys.return_value = []
    root.winfo_children.return_value = [dialog]
    dialog.winfo_children.return_value = []
    api.ancestor.side_effect = lambda handle, _: handle + 10
    theme = host_ui.Theme.__new__(host_ui.Theme)
    theme.root, theme.icons, theme.apply = root, {}, Mock()
    theme.change('light')
    theme.change('dark')
    assert [(hwnd, color) for hwnd, attr, color in api.writes if attr == 35] == [
        (11, 0xf8fbfc), (12, 0xf8fbfc), (11, 0x1e1c1b), (12, 0x1e1c1b),
    ]


def test_map_restore_and_transient_windows_resolve_the_current_handle(api):
    bindings = {}
    root = SimpleNamespace(winfo_class=lambda: 'Tk', winfo_id=lambda: 1)

    def bind(tag, event, callback, add):
        assert add == '+' and (tag, event) not in bindings
        bindings[tag, event] = callback

    root.bind_class = bind
    api.ancestor.return_value = 1  # No wrapper until the first map.
    window_caption.watch_captions(root)
    window_caption.watch_captions(root)
    assert not api.writes
    for tag, window, handle in (
        ('Tk', root, 11),
        ('Tk', root, 12),
        ('Toplevel', SimpleNamespace(winfo_id=lambda: 2), 13),
    ):
        api.ancestor.return_value = handle
        bindings[tag, '<Map>'](SimpleNamespace(widget=window))
    assert [hwnd for hwnd, attr, _ in api.writes if attr == 35] == [11, 12, 13]


def test_unsupported_color_attributes_or_no_dwm_do_not_prevent_startup(api, monkeypatch):
    api.set_attribute.side_effect = None
    api.set_attribute.return_value = -2147024809  # E_INVALIDARG on older DWM versions.
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.native_bar(window)
    monkeypatch.setattr(window_caption, '_functions', Mock(side_effect=OSError))
    window_caption.native_bar(window)
