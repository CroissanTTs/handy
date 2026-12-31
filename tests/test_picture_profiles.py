"""A-040. Local-only display settings and a synthetic, pinned device book."""
from dataclasses import replace
from unittest.mock import Mock

import pytest

from tests.test_pc_multi_windows import MAC, WIN, pair_of_windows, Value
from tests.test_apple69_display import features
from windows import device_profiles, pc_desktop, pc_pairing, pc_ui

ONE, TWO = 'a' * 64, 'b' * 64
MOVED = '192.0.2.91'


def paired(tmp_path):
    pc_pairing.write_map(tmp_path / 'pc-peers.json', {WIN: ONE, MAC: TWO})
    device_profiles.remember_host(tmp_path, ONE, 'windows', 'laptop')
    device_profiles.remember_host(tmp_path, TWO, 'macos', 'mac')
    from windows import pc_picture as picture
    return picture


def test_profile_is_local_to_controller_and_pin_never_host_or_alias(tmp_path):
    a, b = tmp_path/'left', tmp_path/'right'
    p = paired(a)
    paired(b)
    win, mac = p.select(a, WIN, ONE), p.select(a, MAC, TWO)
    assert win.windows and not mac.windows
    desired = p.Preference('office', (1440, 1080), 30)
    assert p.save(a, win, desired)
    assert not p.save(a, win, replace(desired, refresh=60))
    assert not p.save(a, mac, desired)
    assert p.select(a, MAC, TWO).value == p.Preference()
    assert p.select(b, WIN, ONE).value == p.Preference()
    pc_pairing.write_map(a/'pc-peers.json', {WIN: TWO, MOVED: ONE})
    assert p.select(a, MOVED, ONE).value == desired
    assert p.select(a, WIN, ONE) is None
    assert p.select(a, WIN, TWO).value == p.Preference()
    assert not p.save(a, mac, p.Preference('video', None, 60))
    record = (a/'pc-picture.json').read_text()
    assert MOVED not in record and MAC not in record and WIN not in record
    assert p.save(a, p.select(a, MOVED, ONE), p.Preference())
    assert ONE not in (a/'pc-picture.json').read_text()


@pytest.mark.parametrize('pin', ['', 'abc', 'X'*64, '1'*65, None, 30, 'a'*63 + '\n'])
def test_local_alias_is_never_a_trusted_picture_key(tmp_path, pin):
    p = paired(tmp_path)
    assert p.select(tmp_path, WIN, pin) is None


@pytest.mark.parametrize('name,bad', [
    ('strategy', 'local'), ('strategy', 0), ('refresh', 120), ('refresh', False), ('refresh', 30.0),
    ('task_preview', 'false'), ('task_preview', 1), ('task_preview', None),
    ('resolution', (1080, 1920)), ('resolution', (1280., 720)), ('resolution', [1280, 720])])
def test_invalid_profiles_cannot_change_display(tmp_path, name, bad):
    p = paired(tmp_path)
    snapshot = p.select(tmp_path, WIN, ONE)
    assert not p.save(tmp_path, snapshot, replace(snapshot.value, **{name:bad}))
    assert p.select(tmp_path, WIN, ONE).value == p.Preference()


def test_native_preview_preference_stays_with_the_paired_computer_only(tmp_path):
    p = paired(tmp_path)
    mac = p.select(tmp_path, MAC, TWO)
    assert mac.value.task_preview
    off = replace(mac.value, task_preview=False)
    assert p.save(tmp_path, mac, off)
    assert p.select(tmp_path, WIN, ONE).value.task_preview
    pc_pairing.write_map(tmp_path / 'pc-peers.json', {WIN: ONE, MOVED: TWO})
    assert p.select(tmp_path, MOVED, TWO).value == off
    assert not p.save(tmp_path, mac, mac.value)
    restored = p.select(tmp_path, MOVED, TWO)
    assert p.save(tmp_path, restored, replace(off, refresh=30))
    assert not p.select(tmp_path, MOVED, TWO).value.task_preview
    assert p.save(tmp_path, p.select(tmp_path, MOVED, TWO), p.Preference())
    assert TWO not in pc_pairing.read_map(tmp_path/'pc-picture.json')


def test_corrupt_record_does_not_interrupt_new_desktop_or_replace_other_data(tmp_path):
    p = paired(tmp_path)
    saved = p.select(tmp_path, WIN, ONE)
    path = tmp_path/'pc-picture.json'
    path.write_bytes(b'bad')
    assert p.select(tmp_path, WIN, ONE) is None
    assert not p.save(tmp_path, saved, p.Preference('office', None, 30))
    assert path.read_bytes() == b'bad'


def test_rc41_picture_record_defaults_to_live_and_invalid_preview_does_not_fail_open(tmp_path):
    p = paired(tmp_path)
    path = tmp_path/'pc-picture.json'
    pc_pairing.write_map(path, {TWO: {'strategy': 'office', 'resolution': None, 'refresh': 30}})
    assert p.select(tmp_path, MAC, TWO).value == p.Preference('office', None, 30, True)
    pc_pairing.write_map(path, {TWO: {'task_preview': 'false'}})
    assert p.select(tmp_path, MAC, TWO) is None


def test_forget_only_clears_last_address_of_a_pin(tmp_path, monkeypatch):
    p = paired(tmp_path)
    hub, win, _ = pair_of_windows(tmp_path)
    hub.viewers.clear()
    snapshot = p.select(tmp_path, WIN, ONE)
    setting = p.Preference('video', (1600, 900), 60)
    assert p.save(tmp_path, snapshot, setting)
    pc_pairing.write_map(hub.book, {WIN: ONE, MOVED: ONE, MAC: TWO})
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', lambda *a, **kw: True)
    hub.forget()
    assert p.select(tmp_path, MOVED, ONE).value == setting
    hub.address.set(MOVED)
    hub.forget()
    assert ONE not in pc_pairing.read_map(tmp_path/'pc-picture.json')


def test_verified_profile_changes_strategy_only_on_initial_wire_config(tmp_path):
    p = paired(tmp_path)
    _, view, _ = pair_of_windows(tmp_path)
    assert p.save(tmp_path, p.select(tmp_path, WIN, ONE), p.Preference('office', (1440, 1080), 30))
    desk = view.desktop
    desk.device_hints = desk.ack_on_paint = True
    base = pc_desktop.configuration(rate=3072)
    wire = desk.prepare_picture(dict(base))
    assert wire == dict(base, video=False, strategy='office')
    assert desk.picture.value.refresh == 30
    assert desk.picture.value.resolution == (1440, 1080)
    for field, value in [('temporary', True), ('fingerprint', TWO), ('visit', object())]:
        old = getattr(desk.peer, field)
        setattr(desk.peer, field, value)
        assert desk.prepare_picture(dict(base)) == base and desk.picture is None
        setattr(desk.peer, field, old)
    desk.peer.resume_pin = ONE
    assert desk.prepare_picture(dict(base)) == base  # Current strategy wins on a retry.
    assert desk.picture.value.refresh == 30


def remembered(tmp_path):
    p = paired(tmp_path)
    hub, view, _ = pair_of_windows(tmp_path)
    assert p.save(tmp_path, p.select(tmp_path, WIN, ONE), p.Preference('office', (1440, 1080), 30))
    desk = view.desktop
    desk.device_hints = desk.ack_on_paint = True
    desk.prepare_picture(view.config)
    desk.receiver = features()
    view.interactive = True
    view.route = lambda: None
    view.resolution = Value(0)
    view.picture_setup()
    return p, hub, view


def confirm(view, number=1):
    view.desktop._pending[number] = (0.0, 0.0)
    view.confirm_paint(number)
    commands = view.desktop._take_commands()
    assert [c for c in commands if c['type']=='ack'] == [dict(type='ack', sequence=number)]
    return [c for c in commands if c['type']=='config']


def test_arriving_frame_must_not_steal_keyboard_focus_for_saved_resolution(tmp_path):
    _, _, view = remembered(tmp_path)
    local_field = Mock()
    view.window.focus_get.return_value = local_field
    view.canvas.focus_set = Mock()
    view.route = Mock()
    change, = confirm(view)
    assert change['display_target'] == 'viewport'
    view.canvas.focus_set.assert_not_called()
    assert not view.native.enabled
    view.resolution.set(1)
    view.choose_resolution()
    view.canvas.focus_set.assert_called_once_with()


def test_saved_resolution_waits_for_real_paint_then_uses_viewport_once(tmp_path):
    p, hub, view = remembered(tmp_path)
    view.confirm_paint(1)  # No such frame.
    assert not view.desktop._take_commands()
    change, = confirm(view)
    assert (change['width'], change['height'], change['display_target']) == (1440, 1080, 'viewport')
    assert change['adapt'] and 'refresh' not in change and not hub.adapt.get()
    assert not confirm(view, 2)
    view.resolution.set(1)
    view.choose_resolution()
    assert p.select(tmp_path, WIN, ONE).value == p.Preference('office', (1280, 720), 30)
    view.resolution.set(0)
    view.choose_resolution()
    assert p.select(tmp_path, WIN, ONE).value == p.Preference('office', None, 30)
    view.resolution.set(2)
    view.choose_resolution()
    assert p.select(tmp_path, WIN, ONE).value.resolution is None


@pytest.mark.parametrize('case', ['readonly','input-disabled','guest','mac','old','manual','record-changed','revoked'])
def test_saved_resolution_never_grants_new_powers(tmp_path, case):
    p, hub, v = remembered(tmp_path)
    if case == 'readonly':
        v.interactive = False
    elif case == 'input-disabled':
        v.desktop.receiver = features(control=False)
    elif case == 'guest':
        v.job.peer.temporary = True
    elif case == 'mac':
        v.desktop.receiver = features(platform='macos')
    elif case == 'old':
        v.desktop.receiver = features(drop='viewport')
    elif case == 'manual':
        v.desktop._display_state(dict(display=True, width=1366, height=768, reason='user_changed'))
        v.desktop._display_state(dict(display=True, width=1366, height=768, reason='unchanged'))
    elif case == 'record-changed':
        assert p.save(tmp_path, p.select(tmp_path, WIN, ONE), p.Preference())
    else:
        pc_pairing.write_map(hub.book, {WIN: TWO})
    assert not confirm(v)
    if case == 'manual':
        v.resolution.set(4)
        v.choose_resolution()
        assert not v.desktop._take_commands()


def test_session_resolution_never_clobbers_a_newer_local_edit(tmp_path):
    p, hub, v = remembered(tmp_path)
    confirm(v)
    other = p.Preference('auto', (1600,900), 60)
    assert p.save(tmp_path, p.select(tmp_path, WIN, ONE), other)
    v.resolution.set(4)
    v.choose_resolution()
    assert p.select(tmp_path, WIN, ONE).value == other


def test_manual_host_override_survives_brief_reconnect(tmp_path):
    p, _, v = remembered(tmp_path)
    assert confirm(v)
    v.desktop._display_state(dict(display=True, width=1366, height=768, reason='user_changed'))
    retry = v.reconnect_plan()
    _, reconnected, _ = pair_of_windows(tmp_path)
    reconnected.job.resume = retry
    reconnected.job.peer.resume_pin = ONE
    desk = reconnected.desktop
    desk.receiver = features()
    desk.device_hints = desk.ack_on_paint = True
    desk.prepare_picture(retry.config)
    reconnected.interactive = True
    reconnected.resolution = Value(0)
    reconnected.route = lambda: None
    reconnected.picture_setup()
    assert not confirm(reconnected)
    assert not reconnected.can_resize()
    assert p.select(tmp_path, WIN, ONE).value.resolution == (1440,1080)


def test_reused_address_does_not_reuse_legacy_resolution_checkbox(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from tests.test_pc_multi_windows import picker
    paired(tmp_path)
    hub = picker(tmp_path)
    hub.adapt.set(True)
    hub.rate.set(256)
    monkeypatch.setattr(pc_ui, 'Job', lambda peer, operation: SimpleNamespace(peer=peer))
    hub.start('desktop')
    assert hub.config['adapt']
    hub.cancel()
    pc_pairing.write_map(hub.book, {WIN:TWO})
    hub.start('desktop')
    assert not hub.config['adapt'] and hub.config['rate_kbps'] == 4096
    hub.cancel()


def test_first_fresh_frame_and_time_gaps_do_not_wait_for_a_refresh_slot(tmp_path):
    p = paired(tmp_path)
    for limit in [0, 30, 60]:
        clock = p.PictureClock(limit)
        samples = []
        for tick in range(1000):
            now = tick / 1000
            if clock.due(now, 1):
                samples.append(tick)
                clock.deliver(now, 1)
        assert len(samples) == (limit or 1000)
        assert clock.due(samples[-1]/1000, 2)
        assert clock.due(5, 2)
        clock.deliver(5, 2)
        assert clock.due(5.001, 2) is (not limit)
        assert clock.due(5.001, 3)


@pytest.mark.parametrize("limit", (30, 60))
@pytest.mark.parametrize("tick_ms", (1, 3, 4, 5, 15.625))
def test_coarse_polling_does_not_accumulate_clock_drift(limit, tick_ms):
    from windows.pc_picture import PictureClock
    clock = PictureClock(limit)
    # A synthetic 60 Hz desktop with one replaceable frame. No real timers or GUI.
    shown, last = [], -1
    for tick in range(int(20_000 / tick_ms)):
        ms = tick * tick_ms
        sequence = int(ms * 60 / 1000)
        now = 60 + ms / 1000
        if sequence != last and clock.due(now, 1):
            clock.deliver(now, 1)
            shown.append(ms)
            last = sequence
    assert abs(len(shown) - 20 * limit) <= 1
    assert min(b - a for a, b in zip(shown, shown[1:])) >= 2000 / (3 * limit) - 1e-6


@pytest.mark.parametrize("limit", (30, 60))
def test_poll_takes_only_the_latest_frame_at_the_saved_rate(tmp_path, limit):
    p, _, v = remembered(tmp_path)
    desk = v.desktop
    v.paint_clock = p.PictureClock(limit)
    painted = []
    for ms in range(0, 4000, 4):
        # A complete new canvas is available for every poll. The throttle
        # leaves it replaceable and does not acknowledge an unpainted frame.
        if not desk.frames.empty():
            desk.frames.get_nowait()
        frame = (ms + 1, "canvas", (0, 0, False))
        desk.frames.put_nowait(frame)
        incoming = v.next_picture(60 + ms / 1000)
        if incoming is not None:
            assert incoming is frame
            painted.append(ms)
    assert len(painted) == limit * 4
    assert not desk._take_commands()


def test_delayed_paint_cannot_burst_or_delay_new_generation():
    from windows.pc_picture import PictureClock
    for limit in (30, 60):
        clock = PictureClock(limit)
        interval = 1 / limit
        clock.deliver(0, 1)
        # Nearly one period late. Nominal time alone would permit another
        # canvas just 1 ms later, despite being in the same input generation.
        late = 2 * interval - .001
        assert clock.due(late, 1)
        clock.deliver(late, 1)
        assert not clock.due(late + interval / 2, 1)
        assert clock.due(late, 2)
        clock.deliver(late, 2)
        assert not clock.due(late + interval * .9, 2)
        assert clock.due(30, 2)
        clock.deliver(30, 2)
        assert not clock.due(30 + interval * .9, 2)


def test_throttle_coalesces_complete_frames_without_acknowledging_stale_pixels(tmp_path):
    p, _, v = remembered(tmp_path)
    desk = v.desktop
    v.paint_clock.deliver(2, desk.input_generation)
    desk.frames.put_nowait((6, 'picture-6', (0,0,False)))
    assert v.next_picture(2.01) is None
    assert not desk._take_commands() and desk.frames.get_nowait()[0] == 6
    desk.frames.put_nowait((7, 'picture-7', (0,0,False)))
    assert v.next_picture(2.035)[0] == 7 and desk.frames.empty()
    desk.frames.put_nowait((8, 'after-resize', (0,0,False)))
    desk._generation += 1
    assert v.next_picture(2.036)[0] == 8
    assert not desk._take_commands()


def test_more_picture_editor_is_available_only_for_same_paired_device(tmp_path, monkeypatch):
    from windows import devices_ui
    paired(tmp_path)
    hub = devices_ui.Devices.__new__(devices_ui.Devices)
    hub.job = None
    hub.data, hub.book = tmp_path, tmp_path/'pc-peers.json'
    hub.address, hub.note = Value(WIN), Value()
    hub.known = pc_pairing.read_map(hub.book)
    hub.more_button, hub.edit_picture = object(), Mock()
    actions = {}
    monkeypatch.setattr(devices_ui, 'menu_at', lambda _, options: actions.update(options))
    hub.more()
    assert callable(actions.get('画面'))
    actions['画面']()
    hub.edit_picture.assert_called_once()
    hub.known.pop(WIN)
    actions['画面']()
    hub.edit_picture.assert_called_once()
    hub.more()
    assert not actions.get('画面')
