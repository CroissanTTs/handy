"""Windows A-038 with generated pixels, temporary bindings and synthetic receivers only."""

from contextlib import nullcontext
from types import SimpleNamespace
import threading
from unittest.mock import Mock, call

import pytest
from PIL import Image

from tests.test_pc_multi_windows import WIN, MAC, Value, picker
from tests.test_pc_viewer_pause import CAP, KEY, PAUSE, PAUSED, RESUME, RESUMED, STATE, tiles
from tests.test_pc_viewer_tabs import session
from windows import pc_pairing, pc_recovery as recovery, pc_ui, pc_viewer
from windows.pc_client import Channel, Peer
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


@pytest.fixture(autouse=True)
def resources(monkeypatch):
    monkeypatch.setattr(recovery, 'under_pressure', lambda: False)


def displayed(tmp_path, *, platform='windows', control=True):
    hub, view, other = session(tmp_path)
    view.diagnostics = Value(False)
    # session() constructs a Viewer without Tk. Model the same toolbar that
    # Viewer.__init__ attaches before showing a recovery curtain.
    view.toolbar = Mock(spec=pc_viewer.SessionBar)
    peer, desk = view.job.peer, view.desktop
    peer.public_id = pc_pairing.public_id(pc_pairing.identity(tmp_path))
    pc_pairing.write_map(peer.book, {peer.address: peer.fingerprint})
    desk.receiver = ReceiverFeatures(dict(platform=platform, capabilities=[CAP, 'input']), request_control=control)
    view.interactive = control
    desk._pending[1] = (desk._started, 0)
    view.confirm_paint(1)
    assert desk._take_commands() == [dict(type='ack', sequence=1)]
    return hub, view, other


@pytest.mark.parametrize('platform', ['windows', 'macos'])
@pytest.mark.parametrize('control', [False, True])
def test_resume_shows_only_confirmed_pixels_until_a_new_real_paint(tmp_path, monkeypatch, platform, control):
    _, v, other = displayed(tmp_path, platform=platform, control=control)
    desk = v.desktop
    prior = v.frame[1]
    # A newer frame has reached Tk but its idle confirmation has not run.
    v.frame = (2, Image.new('RGB', (80, 80), 'red'), (1, 1, True))
    desk._pending[2] = (desk._started, 0)
    screen = Mock()
    def resume(view, still):
        assert (still.image is prior) if platform=='windows' else (still is None)
        return screen
    monkeypatch.setattr(recovery, 'resuming', resume)
    v.set_foreground(False)
    assert v.frame is v.photo is v.rendered is v._last_presented is None
    assert (v._still.image is prior) if platform=='windows' else (v._still is None)
    assert not other._still and v._recovery is None
    assert desk._take_commands() == [PAUSE]
    desk._display_paused(PAUSED)
    v.set_foreground(True)
    assert desk._take_commands() == [RESUME] and v._recovery is screen
    v.toolbar.recovering.assert_called_once_with(True)
    desk._display_paused(RESUMED)
    v.confirm_paint(2, 0)
    v.click(SimpleNamespace(x=8, y=8), 1, True)
    v.key(65, 0, True)
    v.chord((17, 86))
    v.commit(dict(type='text', text='old'))
    desk.send(KEY)
    assert not v.engaged and not v.native.enabled and not desk._take_commands()
    assert desk.metrics()['presented_frames'] == 1 and not screen.close.called
    # A new size must be fitted from the new image, not applied to the still.
    desk._display_state(dict(STATE, width=96, height=48))
    fresh = Image.new('RGB', (96, 48), 'navy')
    desk._pending[3] = (desk._started, 0)
    desk.frames.put_nowait((3, fresh, (2, 4, False)))
    monkeypatch.setattr(pc_viewer.ImageTk, 'PhotoImage', Mock())
    v.paint()
    assert v.frame[1] is fresh and not screen.close.called
    v.toolbar.recovering.assert_called_once_with(True)
    v.canvas.coords.assert_called_with(v.background, 0, 20)
    v.confirm_paint(3, v._epoch)
    screen.close.assert_called_once()
    assert v.toolbar.recovering.call_args_list == [call(True), call(False)]
    assert v._still is v._recovery is None
    assert v._last_presented is (fresh if platform=='windows' else None)
    assert desk.metrics()['presented_frames'] == 2
    assert desk._take_commands() == [dict(type='ack', sequence=3)]
    v.click(SimpleNamespace(x=4, y=40), 1, True)
    assert bool(desk._take_commands()) is control
    assert {f.name for f in tmp_path.rglob('*') if f.is_file()} == {'pc-client.key', 'pc-peers.json'}


def test_quick_switch_carries_one_picture_but_close_and_late_callbacks_cannot_restore_it(tmp_path, monkeypatch):
    hub, v, other = displayed(tmp_path)
    screens = [Mock(), Mock()]
    monkeypatch.setattr(recovery, 'resuming', Mock(side_effect=screens))
    v.set_foreground(False)
    picture = v._still
    v.set_foreground(True)
    v.set_foreground(False)
    assert v._still is picture and screens[0].close.called
    v.set_foreground(True)
    assert v._recovery is screens[1]
    v.close()
    v.confirm_paint(1, 0)
    assert v.toolbar.recovering.call_args_list == [call(True), call(False)] * 2
    assert screens[1].close.called and v._still is v._recovery is v._last_presented is None
    assert v.frame is v.photo is v.rendered is None
    assert not hub.retries and other.current()


def test_superseded_paint_callback_never_promotes_a_different_image(tmp_path):
    _, view, _ = displayed(tmp_path)
    prior = view._last_presented
    view.desktop._pending[2] = view.desktop._started, 0
    view.frame = (3, Image.new('RGB', (80, 80), 'red'), (0, 0, False))
    view.paint_ack = 'current'
    view.confirm_paint(2, view._epoch)
    assert view._last_presented is prior and view.paint_ack == 'current'
    assert not view.desktop._take_commands()


@pytest.mark.parametrize('change', ['removed', 'pin', 'key', 'host', 'port', 'grant', 'temporary'])
def test_return_revalidates_pair_and_permissions_before_obscured_pixels_are_visible(tmp_path, change):
    hub, v, other = displayed(tmp_path)
    v.set_foreground(False)
    assert v._still is not None
    p = v.job.peer
    if change == 'removed':
        pc_pairing.write_map(p.book, {})
    elif change == 'pin':
        pc_pairing.write_map(p.book, {p.address: 'e'*64})
    elif change == 'key':
        (tmp_path/'credentials'/'pc-client.key').write_bytes(b'changed')
    elif change == 'host':
        p.address = MAC
    elif change == 'port':
        p.port += 1
    elif change == 'grant':
        v.desktop.receiver = ReceiverFeatures(dict(platform='windows', capabilities=[CAP]))
    else:
        p.temporary = True
    v.set_foreground(True)
    assert v.closed and v._still is v._recovery is None
    assert not v.native.enabled and not hub.retries and other.current()


@pytest.mark.parametrize('mode', ['guest', 'no-local-key', 'unconfirmed', 'low-memory'])
def test_no_guest_credential_unconfirmed_image_or_memory_pressure_snapshot(tmp_path, monkeypatch, mode):
    _, v, _ = displayed(tmp_path)
    if mode == 'guest':
        v.job.peer.temporary = True
    elif mode == 'no-local-key':
        (tmp_path/'credentials'/'pc-client.key').unlink()
    elif mode == 'unconfirmed':
        v._last_presented = None
    else:
        monkeypatch.setattr(recovery, 'under_pressure', lambda: True)
    v.set_foreground(False)
    assert v._still is None and v._last_presented is None
    if mode == 'no-local-key':
        assert not (tmp_path/'credentials'/'pc-client.key').exists()


@pytest.mark.parametrize('paused', [True, False])
def test_memory_warning_releases_parked_pixels_without_granting_input(tmp_path, monkeypatch, paused):
    _, view, _ = displayed(tmp_path)
    screen = Mock()
    monkeypatch.setattr(recovery, 'resuming', lambda *_: screen)
    view.set_foreground(False)
    assert view._still
    if not paused:
        view.set_foreground(True)
    monkeypatch.setattr(recovery, 'under_pressure', lambda: True)
    view._next_preview_check = 0
    view.poll()
    assert not view._still and not view.closed and view.desktop.waiting_for_frame
    assert not view.native.enabled
    assert screen.discard.called is not paused
    pc_pairing.write_map(view.job.peer.book, {})
    if paused:
        view.set_foreground(True)
    else:
        view.confirm_paint(8)
    assert view.closed and view._recovery is None


def test_large_canvas_is_bounded_without_changing_live_source(tmp_path):
    _, viewer, _ = displayed(tmp_path)
    viewer._last_presented = source = Image.new('RGB', (2560, 1440))
    still = recovery.Still.remember(viewer)
    assert still.image.size == (1920, 1080) and source.size == (2560, 1440)


@pytest.mark.parametrize('platform', ['windows', 'macos'])
def test_reconnecting_display_drops_all_input_until_fresh_post_auth_paint(tmp_path, platform):
    p = Peer(tmp_path, WIN, resume_pin='a'*64)
    channel = Channel(nullcontext())
    channel.codec = 'adaptive-v3'
    channel.send = lambda config: None
    channel.receive = lambda *_: dict(type='ready', codec=channel.codec, tile=64, platform=platform,
                                     capabilities=['input', CAP])
    p.connect = lambda *args, **kw: channel
    desk = Desktop(p, ack_on_paint=True, split=False)
    def stream(take, *args, **kw):
        yield b'J', STATE
        yield b'F', tiles(7)
        frame = desk.frames.get(timeout=2)
        desk.send(KEY)
        assert not desk.send_actions([dict(type='text', text='old')])
        assert not take() and desk.waiting_for_frame
        assert not desk.presented(6) and desk.waiting_for_frame
        assert desk.presented(frame[0]) and not desk.waiting_for_frame
        desk.send(KEY)
        assert take() == [dict(type='ack', sequence=7), KEY]
    channel.duplex = stream
    desk.run(configuration())


def interrupted(tmp_path, monkeypatch, platform='windows'):
    hub, v, other = displayed(tmp_path,platform=platform)
    v.full, v.immersive, v._windowed = True, True, '900x520+10+20'
    v.desktop.set_text_detail(True)
    v.diagnostics.set(True)
    screen = Mock()
    screen.check_retry.return_value = True
    def show(hub, viewer, plan):
        screen.still = recovery.Still.remember(viewer)
        return screen
    monkeypatch.setattr(recovery, 'reconnecting', show)
    monkeypatch.setattr(pc_ui, 'Job', lambda p, op: SimpleNamespace(
        peer=p, done=threading.Event(), retryable=False, error='mock'))
    v.job.retryable = True
    v.job.error = '连接中断'
    v.job.done.set()
    v.poll()
    attempt = hub.retries[WIN]
    assert v.closed and v._still is v._last_presented is None
    assert attempt.plan.geometry == '900x520+10+20' and attempt.plan.immersive and attempt.plan.full
    assert attempt.plan.diagnostics and attempt.plan.text_detail
    assert all(not isinstance(value, (Image.Image, recovery.Still)) for value in vars(attempt.plan).values())
    assert attempt.screen is screen and (screen.still is not None)==(platform=='windows') and other.current()
    return hub, attempt, screen


@pytest.mark.parametrize('platform',['windows','macos'])
def test_short_disconnect_preserves_screen_through_retries_then_detaches_new_paint(tmp_path, monkeypatch,platform):
    hub, first, screen = interrupted(tmp_path, monkeypatch,platform)
    hub.window.after.call_args.args[1]()
    first.job.retryable = True
    first.job.done.set()
    hub.poll_retries()
    second = hub.retries[WIN]
    assert second is not first and second.screen is screen and not screen.close.called
    hub.window.after.call_args.args[1]()
    p = second.job.peer
    p.fingerprint, p.public_id = p.resume_pin, p.expected_public_id
    second.desktop.receiver = ReceiverFeatures(dict(platform=platform, capabilities=['input']))
    second.desktop.frames.put_nowait((1, Image.new('RGB', (80, 80)), (0, 0, False)))
    inherited = []
    hub.open_viewer = lambda _, job, config: inherited.append(getattr(job,'recovery_picture',None))
    hub.poll_retries()
    assert inherited == [screen.still] and second.job.recovery_picture is None
    assert not hub.retries and screen.close.called and not hub.job


@pytest.mark.parametrize('changed', ['pin', 'public', 'address', 'temporary'])
def test_late_success_cannot_migrate_a_frozen_screen_to_another_identity(tmp_path, monkeypatch, changed):
    hub, attempt, screen = interrupted(tmp_path, monkeypatch)
    hub.window.after.call_args.args[1]()
    peer = attempt.job.peer
    peer.fingerprint, peer.public_id = peer.resume_pin, peer.expected_public_id
    if changed == 'pin':
        peer.fingerprint = 'f' * 64
    elif changed == 'public':
        peer.public_id = '1' * 64
    elif changed == 'address':
        peer.address = MAC
    else:
        peer.temporary = True
    attempt.desktop.frames.put_nowait((1, Image.new('RGB', (8, 8)), (0, 0, False)))
    hub.open_viewer = Mock()
    hub.poll_retries()
    assert not hub.retries and peer.cancelled.is_set() and not hub.open_viewer.called
    assert screen.close.called and hub.viewers[MAC].current()


@pytest.mark.parametrize('reason', ['cancel', 'owner-change', 'denied', 'exhausted', 'background'])
def test_failed_or_cancelled_retry_always_retires_its_screen(tmp_path, monkeypatch, reason):
    hub, attempt, screen = interrupted(tmp_path, monkeypatch)
    start = hub.window.after.call_args.args[1]
    if reason == 'cancel':
        hub.cancel_retry(WIN)
        start()
        assert attempt.job is None
    elif reason in ('owner-change', 'background'):
        screen.check_retry.return_value = False
        hub.poll_retries()
        start()
        assert attempt.job is None
    else:
        count = 1 if reason == 'denied' else 3
        for _ in range(count):
            hub.window.after.call_args.args[1]()
            attempt = hub.retries[WIN]
            attempt.job.retryable = count == 3
            attempt.job.done.set()
            hub.poll_retries()
    screen.close.assert_called_once()
    assert not hub.retries and hub.viewers[MAC].current()


def test_opening_discloses_target_only_with_a_pairing_request_and_cancel_fences_first_frame(tmp_path, monkeypatch):
    hub = picker(tmp_path)
    hub.device_label = lambda address: '测试电脑'
    screen = Mock()
    monkeypatch.setattr(recovery, 'opening', lambda *_: screen)
    monkeypatch.setattr(recovery.window_caption, 'private_preview', Mock())
    monkeypatch.setattr(pc_ui, 'Job', lambda p, op: SimpleNamespace(
        peer=p, done=threading.Event(), note='正在连接'))
    hub.start('desktop')
    job, desktop = hub.job, hub.desktop
    title, hint = recovery.opening_text(hub, job)
    assert '连接' in title and WIN not in hint and '测试电脑' not in hint and not hub.viewers
    job.peer.phase, job.note = 'pair', '核对测试码'
    hub.poll()
    title, hint = screen.show.call_args.args
    assert '核对' in title and '测试电脑' in hint and WIN in hint and '测试码' in hint
    assert '测试码' not in hub.note.get()
    job.peer.phase = 'identity'
    assert '测试码' not in recovery.opening_text(hub, job)[1]
    hub.cancel()
    desktop.frames.put_nowait((7, Image.new('RGB', (4, 4)), (1, 2, True)))
    hub.poll()
    assert screen.close.called and hub._connecting is None and not hub.viewers and job.peer.cancelled.is_set()


def test_overlay_draws_to_local_label_reflows_and_releases_on_pressure(tmp_path, monkeypatch):
    _, viewer, _ = displayed(tmp_path)
    still = recovery.Still.remember(viewer)
    parent, theme, popup = Mock(), Mock(), Mock()
    popup.state.return_value = 'normal'
    theme.u.side_effect = lambda x: x
    for name in ('Frame', 'Label'):
        monkeypatch.setattr(recovery.tk, name, Mock())
    monkeypatch.setattr(recovery.ttk, 'Progressbar', Mock())
    images = []
    def photo(image, master):
        images.append(image.size)
        return SimpleNamespace(width=lambda: image.width, height=lambda: image.height)
    monkeypatch.setattr(recovery.ImageTk, 'PhotoImage', photo)
    screen = recovery.Curtain(parent, theme, Mock(), still=still, popup=popup)
    screen.restoring()
    screen._resize(SimpleNamespace(width=480, height=98))
    assert screen._compact and screen.stop.grid.call_args.kwargs['row'] == 0
    screen._resize(SimpleNamespace(width=800, height=350))
    assert not screen._compact and screen.stop.grid.call_args.kwargs['row'] == 3
    screen.shell.winfo_width.return_value = 160
    screen.shell.winfo_height.return_value = 90
    screen._draw()
    screen.shell.winfo_width.return_value = 68
    screen._draw()
    assert images == [(90, 90), (68, 68)]
    assert screen.check_retry(tmp_path, viewer.reconnect_plan(), force=True)
    monkeypatch.setattr(recovery, 'under_pressure', lambda: True)
    assert screen.check_retry(tmp_path, viewer.reconnect_plan(), force=True)
    assert screen.still is screen.photo is None
    popup.state.return_value = 'iconic'
    assert not screen.check_retry(tmp_path, viewer.reconnect_plan())
    screen.close()
    screen.close()
    popup.destroy.assert_called_once()


def test_close_clears_overlay_before_unmap_and_stale_cancel_never_cancels_another_job(tmp_path, monkeypatch):
    hub = picker(tmp_path)
    hub.window = Mock(spec=recovery.tk.Toplevel)
    hub.job = job = SimpleNamespace(peer=Peer(tmp_path, WIN), note='')
    screen = Mock()
    constructor = Mock(return_value=screen)
    monkeypatch.setattr(recovery, 'Curtain', constructor)
    monkeypatch.setattr(pc_ui, '_theme', Mock())
    monkeypatch.setattr(recovery.window_caption, 'private_preview', Mock())
    hub._connecting = recovery.opening(hub, job)
    unmap = screen.shell.bind.call_args.args[1]
    cancel = constructor.call_args.args[2]
    hub.cancel = Mock()
    unmap(None)
    hub.cancel.assert_called_once()
    hub.cancel.reset_mock()
    screen.close.side_effect = lambda: unmap(None)
    hub._finish_opening()
    hub.job = SimpleNamespace(peer=Peer(tmp_path, WIN), note='')
    cancel()
    assert not hub.cancel.called


def test_parked_tab_checks_for_record_changes_without_continually_loading_credentials(tmp_path, monkeypatch):
    hub, view, other = displayed(tmp_path)
    view.set_foreground(False)
    assert view._still
    read = Mock(wraps=pc_pairing.identity)
    monkeypatch.setattr(pc_pairing, 'identity', read)
    for _ in range(6):
        view._next_preview_check = 0
        view.poll()
    assert read.call_count == 1 and not view.closed
    pc_pairing.write_map(view.job.peer.book, {MAC: other.job.peer.fingerprint})
    view._next_preview_check = 0
    view.poll()
    assert view.closed and view._still is view._binding is None
    assert not hub.retries and other.current()


def test_explicit_close_drops_queued_and_scaled_pixels_even_if_a_timer_survives(tmp_path):
    _, v, _ = displayed(tmp_path)
    desk = v.desktop
    desk.preview = v.frame[1], v.frame[1]
    desk.frames.put_nowait(v.frame)
    desk._pending[9] = desk._started, 0
    before = desk.input_generation
    v.close()
    desk._queue_picture(b'F', tiles(10))
    assert desk.input_generation > before and desk.frames.empty()
    assert desk.preview == (None, None) and not desk._pending
    assert not desk.presented(9) and not desk.send_actions([KEY])
