"""A-057 / A-058 from docs/collaboration/handy-design-v2.html#v80.

Only synthetic targets, in-memory transports, isolated files, and hidden Tk windows.
"""
from dataclasses import replace
import gc
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.test_pc_multi_windows import WIN, MAC, picker
from tests.test_workspace_sessions import devices
from windows import devices_ui, host_ui, pc_client as pc, pc_notice_ui as notices
from windows import pc_pairing, pc_presence_ui as presence, pc_recovery, pc_ui, visuals
from windows.pc_desktop import configuration


PIN, OTHER = 'a' * 64, 'b' * 64


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('No transport, host profiling, discovery or OS settings in UI tests')
    monkeypatch.setattr(pc.Peer, 'connect', forbidden)
    monkeypatch.setattr(pc_ui, 'discover', forbidden)
    monkeypatch.setattr(pc.device_profiles, 'warm_up', forbidden)
    monkeypatch.setattr(notices, 'reduced_motion', lambda: True)
    monkeypatch.setattr(host_ui, 'watch_captions', lambda _: None)


@pytest.fixture
def directory(tmp_path, monkeypatch):
    now = [0.]
    revision = [1]
    workers, calls = [], []
    monkeypatch.setattr(pc_recovery, 'record_revision', lambda _: revision[0])
    def status(peer, pin):
        calls.append((peer.address, pin))
        return 'idle' if peer.address == WIN else 'unknown'
    monkeypatch.setattr(pc.Peer, 'desktop_status', status)
    status_book = presence.DirectoryPresence(tmp_path, clock=lambda: now[0], launch=workers.append)
    return status_book, now, revision, workers, calls


def test_visible_bound_rows_only_serial_debounced_and_cancelled(directory):
    book, clock, revision, workers, calls = directory
    local = '192.0.2.88'
    known = {WIN: PIN, MAC: OTHER, local: PIN, '127.0.0.1': PIN, 'invalid host': PIN,
             '192.0.2.93': {}, '192.0.2.92': 'bad'}
    visible = [*known, WIN, '192.0.2.91']
    def update(rows=visible, sessions=(), manual=False):
        return book.step(known, rows, [local], sessions, manual=manual)
    update(None)
    update()
    assert not workers
    clock[0] = .2
    update()
    update(manual=True)
    assert len(workers) == 1 and book.value(WIN, PIN) == 'checking'
    workers.pop()()
    assert update() == {WIN}
    assert book.value(WIN, PIN) == 'idle' and calls == [(WIN, PIN)]
    clock[0] += .10
    update()
    assert not workers
    clock[0] += .03
    update()
    assert book.running.peer.address == MAC and len(workers) == 1
    probe = book.running
    update(None)
    assert probe.peer.cancelled.is_set()
    update()
    clock[0] += .21
    update()
    assert len(workers) == 1  # Wait for the prior worker, even after cancellation.
    workers.pop()()
    update()
    assert not workers and calls == [(WIN, PIN)]
    clock[0] += .13
    update(sessions={MAC})
    assert not workers
    book.close()
    update(manual=True)
    assert not workers and not book.cache


@pytest.mark.parametrize('change', ['filter', 'session', 'pin', 'key', 'background', 'close'])
def test_late_result_never_returns_to_new_owner(directory, change):
    book, clock, revision, workers, calls = directory
    known = {WIN: PIN}
    book.step(known, [WIN], (), ())
    clock[0] = 1
    book.step(known, [WIN], (), ())
    workers.pop()()
    assert calls == [(WIN, PIN)]
    if change == 'pin':
        known[WIN] = OTHER
    if change == 'key':
        revision[0] += 1
    if change == 'close':
        book.close()
    rows = None if change == 'background' else [] if change == 'filter' else [WIN]
    book.step(known, rows, (), {WIN} if change == 'session' else ())
    assert book.value(WIN, PIN) == book.value(WIN, OTHER) == 'checking'


def test_foreground_refresh_freshness_expiry_and_old_host_backoff(directory):
    book, clock, _, workers, calls = directory
    known = {WIN: PIN, MAC: OTHER}
    def poll(t, rows=known, manual=False):
        clock[0] = t
        book.step(known, rows, (), (), manual=manual)
    poll(0)
    poll(.2)
    workers.pop()()
    poll(.21)
    poll(.34)
    workers.pop()()
    poll(.35)
    assert book.value(WIN, PIN) == 'idle' and book.value(MAC, OTHER) == 'unknown'
    poll(4, None)
    poll(5)
    poll(5.5)
    poll(20.19)
    assert not workers
    poll(20.22)
    assert len(workers) == 1 and book.value(WIN, PIN) == 'idle'
    poll(46)
    assert book.value(WIN, PIN) == 'checking'
    assert book.value(MAC, OTHER) == 'unknown'
    poll(47, None)
    workers.pop()()
    poll(48, [MAC])
    poll(49, [MAC])
    assert len(calls) == 2 and not workers
    poll(119, [MAC])
    assert not workers
    poll(120.36, [MAC])
    assert len(workers) == 1


def test_delayed_ui_callback_cannot_renew_an_expired_idle_sample(directory):
    book, clock, _, workers, _ = directory
    known = {WIN: PIN}
    book.step(known, [WIN], (), ())
    clock[0] = 1
    book.step(known, [WIN], (), ())
    workers.pop()()
    clock[0] = 47
    book.step(known, [WIN], (), ())
    assert book.value(WIN, PIN) == 'checking'


def test_no_key_no_probe_and_manual_refresh_does_not_flash(directory):
    book, clock, revision, workers, _ = directory
    known = {WIN: PIN}
    revision[0] = None
    book.step(known, [WIN], (), ())
    clock[0] = 2
    book.step(known, [WIN], (), ())
    assert not workers and book.value(WIN, PIN) == 'unpaired'
    revision[0] = 1
    book.step(known, [WIN], (), ())
    workers.pop()()
    book.step(known, [WIN], (), ())
    clock[0] = 3
    book.step(known, [WIN], (), (), manual=True)
    assert len(workers) == 1 and book.value(WIN, PIN) == 'idle'


def test_standalone_picker_updates_only_the_bound_cell(tmp_path, directory, monkeypatch):
    book, clock, _, workers, calls = directory
    hub = picker(tmp_path)
    hub.presence, hub._status_due = book, 0
    hub.known, hub._status_rows = {WIN: PIN}, {WIN: 'saved', MAC: 'nearby'}
    hub.devices = Mock()
    monkeypatch.setattr(notices, 'foreground', lambda _: True)
    hub._table_status(manual=True)
    clock[0] = 1
    hub._table_status(manual=True)
    workers.pop()()
    hub._table_status(manual=True)
    assert calls == [(WIN, PIN)]
    hub.devices.set.assert_called_once_with('saved', 'record', '●  空闲')
    hub.devices.delete.assert_not_called()
    hub.devices.focus_set.assert_not_called()


def test_menu_popdown_and_background_are_not_foreground():
    window = Mock()
    window.winfo_viewable.return_value = True
    window.grab_current.return_value = None
    window.focus_get.return_value.winfo_toplevel.return_value = window
    assert notices.foreground(window)
    window.focus_get.side_effect = KeyError('popdown')
    assert not notices.foreground(window)
    window.focus_get.side_effect = None
    window.focus_get.return_value = None
    assert not notices.foreground(window)


def test_authenticated_end_before_first_paint_preserves_view_only_scope(tmp_path):
    hub, offer = offer_hub(tmp_path)
    hub._clear_offer()
    hub.config = configuration()
    peer = SimpleNamespace(address=WIN, fingerprint=PIN, public_id=offer.public_id, temporary=False)
    desk = SimpleNamespace(receiver=SimpleNamespace(supports=lambda _: False))
    hub._interrupted_before_paint(SimpleNamespace(peer=peer, end_reason='network'), desk)
    item = hub.interruptions[WIN]
    assert item.retryable and not item.plan.keyboard
    assert not item.plan.auto_retry
    assert item.plan.config['input'] is False and item.plan.config['adapt'] is False
    assert hub._pending_notice is item


@pytest.mark.parametrize('state,text,light,dark', [
    ('idle', '空闲', '#16734F', '#76CDA5'),
    ('controlled', '控制中', '#935200', '#FFBD67'),
    ('busy', '忙碌', '#935200', '#FFBD67'),
    ('offline', '离线', '#60636A', '#A4A6AF'),
    ('unknown', '状态未知', '#3F617D', '#9ABADA'),
    ('checking', '检测中', '#3F617D', '#9ABADA'),
    ('unpaired', '需核对配对', '#A12C22', '#FF9287'),
    ('locked', '访问受限', '#A12C22', '#FF9287'),
    ('restricted', '权限受限', '#A12C22', '#FF9287'),
    ('identity_changed', '身份已变化', '#A12C22', '#FF9287'),
])
def test_readable_status_in_both_palettes(monkeypatch, state, text, light, dark):
    for mode, color in [('dark', dark), ('light', light)]:
        monkeypatch.setattr(visuals, 'MODE', mode)
        assert presence.badge(state) == (text, color)


def offer_hub(tmp_path):
    hub = picker(tmp_path)
    hub.connect_button = Mock()
    peer = pc.Peer(tmp_path, WIN)
    peer.public_id = pc_pairing.public_id(pc_pairing.identity(tmp_path))
    peer.fingerprint = PIN
    pc_pairing.write_map(peer.book, {WIN: PIN})
    offer = hub.busy_offer = pc.DesktopOffer(peer, 'x' * 43, 'y' * 43, reason='desktop_active')
    hub._show_release = Mock()
    hub.start = Mock()
    return hub, offer


@pytest.mark.parametrize('event', ['changed', 'denied', 'expired', 'cancel', 'target', 'transfer', 'owner', 'ok'])
def test_owner_check_bound_to_original_offer_and_pair(tmp_path, monkeypatch, event):
    hub, offer = offer_hub(tmp_path)
    requests = []
    def lookup(peer, item):
        requests.append((peer, item))
        if event in ('denied', 'owner'):
            raise pc.PeerError('sensitive')
        return '书房平板'
    monkeypatch.setattr(pc.Peer, 'desktop_owner', lookup)
    hub._confirm_release(offer)
    hub._confirm_release(offer)
    assert hub._owner_job.done.wait(2)
    assert len(requests) == 1 and requests[0][1] is offer
    if event == 'changed':
        pc_pairing.write_map(hub.book, {WIN: OTHER})
    elif event == 'expired':
        offer.expires = 0
    elif event == 'cancel':
        hub.cancel()
    elif event == 'target':
        hub.address.set(MAC)
        hub._target_changed()
    elif event == 'transfer':
        hub.transfers['secondary'] = SimpleNamespace(address=WIN)
    hub._poll_owner()
    hub._poll_owner()
    hub.start.assert_not_called()
    if event == 'ok':
        hub._show_release.assert_called_once_with(offer, '书房平板')
    else:
        hub._show_release.assert_not_called()
        assert hub.busy_offer is None
    assert '书房平板' not in str(hub.note.get()) and 'sensitive' not in str(hub.note.get())


@pytest.mark.parametrize('error,reason,manual', [
    (pc.DesktopReplaced(), 'replaced', False),
    (pc.DesktopEnded(), 'ended', False),
    (pc.AccessRevoked(), 'permission', False),
    (pc.AuthorizationRequired(), 'permission', False),
    (pc.IdentityChanged(), 'identity', False),
    (pc.HostLocked(), 'locked', False),
    (pc.SessionBusy('secret'), 'busy', False),
    (TimeoutError(), 'network', True),
    (pc.StreamLost('secret'), 'transport', True),
    (pc.PeerError('secret'), 'unknown', True),
])
def test_notice_classification_uses_only_typed_evidence(error, reason, manual):
    assert notices.cause(error) == reason
    interrupted = notices.Interruption(WIN, notices.target_label(WIN, WIN), reason, object(), True)
    assert interrupted.retryable == manual
    assert 'secret' not in interrupted.explanation and WIN not in interrupted.explanation
    assert '接管' not in interrupted.explanation or reason == 'replaced'
    assert not replace(interrupted, plan=None).retryable


def test_failed_parked_tab_stays_addressable_without_stealing_focus():
    hub, active, parked, events = devices()
    item = parked.interruption = notices.Interruption(parked.address, '办公', 'replaced')
    hub.viewer_closed(parked, '机密', plan=object())
    assert hub.interruptions == {parked.address: item}
    assert hub._pending_notice is None and hub.current_viewer is active
    assert not events and not hub.note.set.called
    hub.window.lift.assert_not_called()
    hub.viewer_closed(parked, '迟到的回调')
    assert hub.interruptions[parked.address] is item
    changed = replace(item, reason='identity')
    hub._record_interruption(changed, foreground=False)
    hub.dismiss_interruption(item)
    assert hub.interruptions[parked.address] is changed
    hub.dismiss_interruption(changed)
    assert not hub.interruptions and not events


def test_no_owner_information_or_destructive_prompt_in_plain_conflict():
    assert '另一台设备' in notices.occupancy('工作电脑', 'desktop_active', 'account@example.org')
    for reason in [*pc.DESKTOP_CONFLICTS, 'host_locked', 'unspecified']:
        text = notices.occupancy('工作电脑', reason)
        assert '工作电脑' in text and '继续将断开' not in text


@pytest.mark.parametrize('end', ['cancel', 'success', 'exhausted', 'replaced', 'permission', 'identity'])
def test_no_interruption_until_last_retry_or_terminal_reason(tmp_path, monkeypatch, end):
    from tests.test_pc_recovery import interrupted
    monkeypatch.setattr(pc_recovery, 'under_pressure', lambda: False)
    hub, attempt, screen = interrupted(tmp_path, monkeypatch)
    assert not hub.interruptions
    hub.open_viewer = Mock()
    if end == 'cancel':
        hub.cancel_retry(WIN)
    else:
        for _ in range(3 if end == 'exhausted' else 1):
            hub.window.after.call_args.args[1]()
            attempt = hub.retries[WIN]
            job = attempt.job
            if end == 'success':
                job.peer.fingerprint = attempt.plan.fingerprint
                job.peer.public_id = attempt.plan.public_id
                attempt.desktop.receiver = SimpleNamespace(platform='macos', supports=lambda _: True)
                attempt.desktop.frames.put((1, object(), (0, 0, False)))
            else:
                job.end_reason = 'network' if end == 'exhausted' else end
                job.error = 'sensitive'
                job.retryable = end == 'exhausted'
                job.done.set()
            hub.poll_retries()
            if hub.retries:
                assert not hub.interruptions
    assert not hub.retries
    assert hub.open_viewer.called == (end == 'success')
    if end in ('success', 'cancel'):
        assert not hub.interruptions and hub._pending_notice is None
    else:
        alert = hub.interruptions[WIN]
        assert hub._pending_notice is alert and alert.retryable == (end == 'exhausted')
        assert ('自动重连未成功' in alert.explanation) == (end == 'exhausted')
        assert 'sensitive' not in alert.explanation
    screen.close.assert_called_once()


@pytest.mark.parametrize('end', ['user', 'replaced', 'ended', 'permission', 'network'])
def test_stopped_viewer_never_recaptures_a_replacement(tmp_path, monkeypatch, end):
    from tests.test_pc_recovery import displayed
    monkeypatch.setattr(pc_recovery, 'under_pressure', lambda: False)
    hub, view, other = displayed(tmp_path)
    if end == 'user':
        view.close()
        assert not hub.interruptions
    else:
        view.job.error = 'sensitive'
        view.job.end_reason = end
        view.job.retryable = True  # A terminal receipt must still win.
        view.reconnect_option.set(end != 'network')
        view.job.done.set()
        view.poll()
        item = hub.interruptions[WIN]
        assert item.reason == end and item.retryable == (end == 'network')
        if end == 'network':
            assert not item.plan.auto_retry  # Manual retry keeps the user's Auto reconnect switch off.
        assert 'sensitive' not in item.explanation
        assert not view._last_presented and not view._still
    assert not hub.retries and other.current()


@pytest.mark.parametrize('change', ['same', 'key', 'target', 'replacement'])
def test_manual_resume_rechecks_identity_and_never_replays(tmp_path, change):
    hub, offer = offer_hub(tmp_path)
    hub._clear_offer()
    plan = pc_ui.Reconnect(WIN, PIN, configuration(), False, False, attempts=3, public_id=offer.public_id)
    item = notices.Interruption(WIN, '工作电脑', 'network', plan, True)
    hub.interruptions[WIN] = hub._visible_notice = item
    if change == 'key':
        pc_pairing.write_map(hub.book, {WIN: OTHER})
    elif change == 'target':
        hub.address.set(MAC)
    elif change == 'replacement':
        hub.interruptions[WIN] = replace(item)
    hub._retry_interruption(item)
    hub._retry_interruption(item)
    if change == 'same':
        hub.start.assert_called_once_with('desktop', resume=replace(plan, attempts=0))
        assert not hub.interruptions
    else:
        hub.start.assert_not_called()
        if change == 'key':
            assert hub.interruptions[WIN].reason == 'identity'


def test_local_animation_respects_preference_and_interrupts_its_previous_timer(monkeypatch):
    calls = []
    widget = SimpleNamespace(after=Mock(return_value='frame-1'), after_cancel=Mock(), bind=Mock(),
                             winfo_viewable=lambda: True)
    notices.animate(widget, 140, calls.append)
    assert calls == [1.] and not widget.after.called
    monkeypatch.setattr(notices, 'reduced_motion', lambda: False)
    notices.animate(widget, 140, calls.append)
    assert widget.after.called and calls[-1] < 1.
    notices.animate(widget, 0, calls.append)
    widget.after_cancel.assert_called_once_with('frame-1')
    assert calls[-1] == 1. and widget._motion_timer is None


def test_press_face_uses_subpixel_borders_for_97_5_percent():
    assert notices._insets(160, 40, 0) == (0, 0)
    assert notices._insets(160, 40, 1) == (6, 2)
    assert notices._insets(240, 80, 1) == (9, 3)


def test_failed_manual_reconnect_does_not_enable_automatic_retries(tmp_path):
    hub = picker(tmp_path)
    plan = pc_ui.Reconnect(WIN, PIN, configuration(), True, False, public_id='c' * 64, auto_retry=False)
    hub.job = SimpleNamespace(peer=pc.Peer(tmp_path, WIN), resume=plan, done=Mock(), note='连接中',
                              error='sensitive', end_reason='network', retryable=True)
    hub.mode = 'desktop'
    hub.poll()
    assert not hub.retries
    item = hub.interruptions[WIN]
    assert item.retryable and not item.exhausted and item.plan is plan
    assert 'sensitive' not in hub.note.get()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows Tk')
def test_hidden_notice_is_persistent_only_for_its_device(tmp_path, monkeypatch, request):
    import tkinter as tk
    gc.collect()  # Retire prior Tcl interpreter cycles on the Tk thread before creating another.
    request.addfinalizer(gc.collect)
    root = tk.Tk()
    root.withdraw()
    try:
        host_ui.Theme(root, 1.)
        hub, offer = offer_hub(tmp_path)
        hub.window = root
        hub._clear_offer()
        plan = pc_ui.Reconnect(WIN, PIN, configuration(), True, False, public_id=offer.public_id)
        item = notices.Interruption(WIN, '「工作电脑」', 'network', plan, True)
        hub._record_interruption(item, foreground=True)
        hub._poll_notice()
        assert hub._notice_dialog is None  # Hidden window cannot steal focus.
        monkeypatch.setattr(notices, 'foreground', lambda _: True)
        hub._poll_notice()
        box = hub._notice_dialog
        assert box.title() == '连接中断  ·  Handy'
        assert box.explanation.cget('text') == item.explanation
        assert box.back.cget('text') == '返回' and box.primary.cget('text') == '重新连接'
        base = box.primary.cget('style')
        initial = box.primary.winfo_reqwidth(), box.primary.winfo_reqheight()
        skin = notices._pressed_skin(root.handy_theme, str(base), 6, 2)
        assert skin == notices._pressed_skin(root.handy_theme, str(base), 6, 2)
        box.primary.configure(style=skin)
        root.update_idletasks()
        assert (box.primary.winfo_reqwidth(), box.primary.winfo_reqheight()) == initial
        box.primary.configure(style=base)
        hub._poll_notice()
        assert hub._notice_dialog is box
        box.back.invoke()
        assert not box.winfo_exists() and not hub.interruptions
        hub._record_interruption(replace(item, reason='replaced'), foreground=True)
        hub._poll_notice()
        assert hub._notice_dialog.primary is None
        hub._notice_dialog.back.invoke()
        hub.start.assert_not_called()
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows Tk')
@pytest.mark.parametrize('scale', [1, 1.25])
def test_hidden_device_page_has_stable_rows_and_narrow_navigation(tmp_path, monkeypatch, scale, request):
    import tkinter as tk
    gc.collect()
    request.addfinalizer(gc.collect)
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda _, error, tb: errors.append(error)
    hub = None
    try:
        theme = host_ui.Theme(root, scale)
        prefs = visuals.Preferences(tmp_path)
        pc_pairing.write_map(tmp_path / 'pc-peers.json', {WIN: PIN, MAC: OTHER})
        prefs.devices['host:' + PIN] = {'label': '工作电脑', 'kind': 'tower'}
        home = SimpleNamespace(root=root, theme=theme, prefs=prefs, current='devices',
                               canvas=Mock(), _wheel=Mock())
        page = tk.Frame(root)
        page.pack(fill='both', expand=True)
        hub = devices_ui.Devices(home, page, [], autoscan=False)
        hub.resize(theme.u(924))
        root.update_idletasks()
        assert not errors and hub.hero.winfo_manager() and hub.list_panel.winfo_manager()
        selected = hub.rows[WIN]
        height = selected.winfo_reqheight()
        assert height == theme.u(75)
        assert hub.state.cget('text') == selected.status.cget('text') == '●  检测中'
        hub.presence.cache[WIN] = PIN, 'idle', hub.presence.clock()
        hub._paint_status({WIN})
        hub.refresh()
        root.update_idletasks()
        assert not errors and hub.rows[WIN] is selected and selected.winfo_reqheight() == height
        assert hub.state.cget('text') == selected.status.cget('text') == '●  空闲'
        assert hub.state.cget('fg') == selected.status.cget('fg') == presence.badge('idle')[1]
        hub.resize(theme.u(500))
        assert hub.list_panel.winfo_manager() and not hub.hero.winfo_manager()
        hub.choose(MAC)
        assert hub.hero.winfo_manager() and not hub.list_panel.winfo_manager()
        hub._back_to_list()
        assert hub.list_panel.winfo_manager() and not hub.hero.winfo_manager()
        assert hub.selected() == MAC and not errors
    finally:
        if hub is not None:
            hub.close()
        root.destroy()
