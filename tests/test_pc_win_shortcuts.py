"""Exercise only a fake HWND and a simulated shortcut callback. No hardware or UI."""
import pytest

from tests.test_pc_physical_keys import canvas
from windows import pc_win_shortcuts as ws
from windows.pc_controls import WindowMessages


class FakeApi:
    def __init__(self):
        self.foreground, self.focus = 101, 103
        self.removed = []
        self.filters = []
        self.busy = False

    def owns_focus(self, root, handles):
        return root == self.foreground and self.focus in handles and not self.busy

    def install(self, handler):
        self.filters.append(handler)
        return 400 + len(self.filters)

    def remove(self, hook):
        self.removed.append(hook)


def setup(mapping=None):
    v, wire = canvas(mapping=mapping)
    api = FakeApi()
    gate = ws.WinShortcuts(101, [101, 102, 103], v.key, api=api)
    assert gate.start()
    return v, wire, gate, api


@pytest.mark.parametrize('win', [91, 92])
@pytest.mark.parametrize('key,scan', [(32, 0x39), (9, 0x0f)])
def test_physical_spotlight_and_switcher_have_one_ordered_pair_each(win, key, scan):
    v, wire, gate, api = setup()
    handler = api.filters[0]
    for vk, down in ((win, True), (win, True), (key, True), (key, True), (key, False), (win, False)):
        assert handler(vk, down)
    assert not wire  # The system callback cannot do network or GUI work.
    gate.dispatch()
    assert wire == [(win, True), (0x100 | scan, True), (0x100 | scan, False), (win, False)]
    assert not v.controls.keys
    assert not handler(key, True) and not handler(key, False)
    gate.stop()
    assert api.removed == [401]


def test_up_in_reverse_order_and_custom_sides_use_existing_layout():
    v, wire, gate, api = setup({91: 0x11d, 92: 91, 0x139: 0x11c})
    for vk, down in ((92, True), (32, True), (92, False), (32, False), (91, True), (91, False)):
        assert api.filters[0](vk, down)
    gate.dispatch()
    assert wire == [(91, True), (0x11c, True), (91, False), (0x11c, False), (0x11d, True), (0x11d, False)]
    assert not v.controls.keys


def test_other_keys_stay_in_normal_window_procedure_and_win_can_modify_them():
    v, wire, gate, api = setup()
    handler = api.filters[0]
    for vk in range(256):
        if vk not in (91, 92):
            assert not handler(vk, True) and not handler(vk, False)
    assert handler(91, True)
    gate.dispatch()
    assert not handler(65, True) and not handler(65, False)
    v.key(65, 0x1e0000, True)
    v.key(65, 0x1e0000, False)
    assert handler(91, False)
    gate.dispatch()
    assert wire == [(91, True), (0x11e, True), (0x11e, False), (91, False)]


@pytest.mark.parametrize('field,other', [('foreground', 501), ('focus', 104), ('focus', None), ('busy', True)])
def test_foreign_window_local_fields_and_menus_cannot_receive_or_consume_shortcuts(field, other):
    v, wire, gate, api = setup()
    handler = api.filters[0]
    assert handler(91, True)
    setattr(api, field, other)
    assert not handler(32, True) and not handler(92, True)
    gate.dispatch()
    assert not wire and not v.controls.keys


def test_deactivation_drops_queued_keys_and_callbacks_even_on_same_window():
    v, wire, gate, api = setup()
    old = api.filters[0]
    assert old(91, True)
    gate.dispatch()
    assert old(32, True)
    gate.stop()
    v.release()
    gate.stop()
    assert not old(91, True)
    v.native.enabled = True  # The canvas has been granted focus again.
    assert gate.start() and gate.start()
    assert not old(92, True)
    assert api.filters[1](92, True)
    assert wire == [(91, True), (91, False)]
    gate.dispatch()
    assert wire[-1] == (92, True)
    assert not api.filters[1](91, False)
    gate.stop()
    v.release()
    assert api.removed == [401, 402] and not v.controls.keys


def test_no_system_registration_or_full_message_queue_falls_back_without_false_press():
    _, wire, gate, api = setup()
    for _ in range(32):
        assert api.filters[0](91, True)
        assert api.filters[0](91, False)
    assert not api.filters[0](91, True)
    assert not api.filters[0](32, True)
    gate.dispatch()
    assert not wire and not gate.pending and gate.failed
    gate.stop()
    api.install = lambda handler: 0
    assert not gate.start()
    gate.stop()
    assert api.removed == [401]


def test_native_routing_stops_on_focus_loss_and_does_not_hold_keys():
    v, wire, gate, api = setup()
    gate.stop()
    n = WindowMessages.__new__(WindowMessages)
    v.native = n
    n.handles = []
    n._enabled = False
    n.shortcut_gate = gate
    n.win_shortcuts = False
    n.composition = None
    n.enabled = True
    assert not gate.active
    n.win_shortcuts = True
    n.enabled = True
    assert gate.active
    assert api.filters[-1](91, True)
    gate.dispatch()
    assert api.filters[-1](32, True)
    v.release()
    gate.dispatch()
    assert not gate.active and not v.controls.keys
    assert wire == [(91, True), (91, False)]
    n.enabled = True
    assert gate.active
    n.close()
    assert not gate.active


def test_shortcut_cancel_on_local_menu_or_ime_releases_only_delivered_keys():
    v, wire, gate, api = setup()
    handler = api.filters[0]
    v.key(17, 0x1d0000, True)
    assert handler(91, True)
    gate.dispatch()
    assert handler(32, True)
    gate.cancel()
    assert wire == [(0x11d, True), (91, True), (91, False)]
    assert not gate.pending and not handler(32, False) and not handler(91, False)
    assert handler(92, True) and handler(9, True)
    gate.dispatch()
    gate.cancel()
    assert wire[-4:] == [(92, True), (0x10f, True), (0x10f, False), (92, False)]
    assert set(v.controls.keys) == {0x11d}


def test_ineligible_session_cannot_claim_win_even_with_focus():
    v, wire, gate, api = setup()
    gate.allowed = lambda: False
    assert not api.filters[0](91, True) and not api.filters[0](32, True)
    gate.allowed = lambda: True
    assert api.filters[0](91, True) and api.filters[0](32, True)
    gate.allowed = lambda: False
    gate.dispatch()
    assert not wire and not v.controls.keys


def test_local_win_switch_does_not_forward_raw_logo_messages_either():
    v, wire = canvas()
    v.win_option = object()
    v.native.win_shortcuts = False
    for vk in (91, 92):
        v.key(vk, 0, True)
        v.key(vk, 0, False)
    assert not wire
    v.key(17, 0, True)
    v.key(17, 0, False)
    assert wire == [(17, True), (17, False)]


@pytest.mark.parametrize('platform', ['macos', 'windows'])
@pytest.mark.parametrize('alt,scan', [(164, 0x38), (165, 0x138)])
@pytest.mark.parametrize('alt_first', [False, True])
def test_alt_escape_is_remote_only_and_releases_in_either_order(platform, alt, scan, alt_first):
    v, wire = canvas(target=platform)
    v.immersive = v.full = v.engaged = True
    api = FakeApi()
    gate = ws.WinShortcuts(101, [101, 103], v.key, api=api)
    gate.win_enabled = False
    gate.alt_escape = True
    assert gate.start()
    send = api.filters[0]
    assert not send(91, True) and not send(9, True, True)  # Win and Alt+Tab stay local.
    assert not send(27, True) and not send(27, False)  # Standalone Esc remains an ordinary key.
    assert not send(alt, True)
    assert send(27, True, True)
    gate.dispatch(before_alt_down=True)
    assert not wire
    v.key(alt, scan << 16, True)
    gate.dispatch()
    assert send(27, True, True) and not gate.pending
    if alt_first:
        v.key(alt, scan << 16, False)
    assert send(27, False, not alt_first)
    gate.dispatch()
    if not alt_first:
        v.key(alt, scan << 16, False)
    expected_alt = 0x100 | (0x38 if alt == 164 else 0xb8)
    ups = [(0x101, False), (expected_alt, False)]
    assert wire == [(expected_alt, True), (0x101, True)] + (ups[::-1] if alt_first else ups)
    assert not v.controls.keys and v.events.empty() and v.immersive and v.engaged
    gate.stop()
    assert not send(27, True, True)


def test_alt_escape_ignores_lost_focus_ime_and_late_events():
    v, wire, gate, api = setup()
    v.immersive = v.engaged = True
    gate.alt_escape = True
    send = api.filters[0]
    for flag, value in [('foreground', 0), ('focus', 201), ('busy', True)]:
        previous = getattr(api, flag)
        setattr(api, flag, value)
        assert not send(27, True, True)
        setattr(api, flag, previous)
    gate.allowed = lambda: False
    assert not send(27, True, True)
    gate.allowed = lambda: True
    assert send(27, True, True)
    gate.dispatch()  # Alt was already down before focus reached our window.
    assert send(27, False, False)
    gate.dispatch()
    assert v.events.empty() and v.engaged and v.immersive and not wire


@pytest.mark.parametrize('alt,wire_code', [(0x138, 0x11d), (0x1b8, 91)])
def test_modified_escape_obeys_layout_and_esc_up_does_not_exit_after_alt_up(alt, wire_code):
    v, wire = canvas(mapping={alt: wire_code})
    v.immersive = v.engaged = True
    scan = 0x38 if alt == 0x138 else 0x138
    v.key(18, scan << 16, True)
    v.key(27, (0x01 << 16) | (1 << 29), True)
    v.key(18, scan << 16, False)
    v.key(27, 0x01 << 16, False)
    assert wire == [(wire_code, True), (0x101, True), (wire_code, False), (0x101, False)]
    assert v.engaged and v.immersive and v.events.empty() and not v.controls.keys
