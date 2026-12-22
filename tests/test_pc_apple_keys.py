"""Exercise the Windows side of Mac shortcuts without touching the desktop."""
from types import SimpleNamespace
import queue

from windows import pc_clipboard
from windows.office_input import validate_input
from windows.pc_desktop import ReceiverFeatures
from windows.pc_controls import Controls
from windows.pc_viewer import Viewer, MAC_SHORTCUTS


def capture():
    events = []
    def send(value):
        value = validate_input(value)
        events.append((value['code'], value['down']))
    return Controls(send), events


def test_command_chord_and_physical_right_control():
    keys, events = capture()
    assert keys.shortcut_modifier == 17
    keys.set_mac_shortcuts(True)
    assert keys.shortcut_modifier == 91
    keys.key(17, 0x1d0000, True)
    keys.key(17, 0x1d0000, True)
    keys.key(67, 0x2e0000, True)
    keys.key(67, 0x2e0000, False)
    keys.key(17, 0x1d0000, False)
    assert events == [(91, True),(0x12e, True),(0x12e, False),(91, False)]
    events.clear()
    keys.key(17, 0x11d0000, True)
    keys.key(162, 0x1d0000, True)
    keys.release()
    assert events == [(0x19d, True),(91, True),(91, False),(0x19d, False)]


def test_switch_profile_releases_before_remap_and_ignores_late_key_up():
    keys, events = capture()
    for enable in (True, False):
        keys.key(17, 0x1d0000, True)
        keys.key(86, 0x2f0000, True)
        keys.set_mac_shortcuts(enable)
        keys.key(17, 0x1d0000, False)
        keys.key(86, 0x2f0000, False)
        assert not keys.keys
    assert events == [(k, down) for ctrl in (0x11d, 91)
                      for k, down in ((ctrl, True),(0x12f, True),(0x12f, False),(ctrl, False))]
    for _, chord in MAC_SHORTCUTS:
        events.clear()
        keys.chord(*chord)
        assert events == ([(key, True) for key in chord] +
                          [(key, False) for key in reversed(chord)])


def test_mac_mode_keeps_exit_chord_and_does_not_intercept_terminal_interrupt(monkeypatch):
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 127)
    receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'clipboard-v1']))
    keys, events = capture()
    keys.set_mac_shortcuts(True)
    view = Viewer.__new__(Viewer)
    view.controls = keys
    view.cross_keys, view.win_next = True, False
    view.native = SimpleNamespace(enabled=True)
    view.desktop = SimpleNamespace(receiver=receiver, input_generation=9)
    view.events = queue.SimpleQueue()
    view.key(17, 0x11d0000, True)
    view.key(67, 0x2e0000, True)
    view.key(67, 0x2e0000, False)
    view.key(17, 0x11d0000, False)
    assert view.events.empty() and events[-1] == (0x19d, False)
    view.key(17, 0x1d0000, True)
    view.key(67, 0x2e0000, True)
    assert view.events.get_nowait() == ('clipboard', 67, 9, 127)
    assert keys.keys == {91: 17} and events[-1] == (91, True)
    view.key(67, 0x2e0000, False)
    view.key(17, 0x1d0000, False)
    assert events[-1] == (91, False) and not keys.keys
    view.key(17, 0x1d0000, True)
    view.key(18, 0x380000, True)
    view.key(0x24, 0x1470000, True)
    assert not view.native.enabled and view.events.get_nowait() is None
    assert events[-2:] == [(0x138, False),(91, False)]


def test_held_command_is_not_released_by_the_first_letter():
    keys, events = capture()
    keys.set_mac_shortcuts(True)
    view = Viewer.__new__(Viewer)
    view.controls = keys
    view.cross_keys, view.win_next = False, False
    view.key(17, 0x1d0000, True)
    for key in (67, 86):
        view.key(key, 0, True)
        view.key(key, 0, False)
    assert keys.keys == {91:17} and len(events) == 5
    view.key(17, 0x1d0000, False)
    assert events[-1] == (91,False) and not keys.keys
