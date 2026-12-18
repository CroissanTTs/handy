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
