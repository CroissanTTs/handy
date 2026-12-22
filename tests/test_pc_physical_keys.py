"""Regression tests for Windows -> Apple 56/57. No system keyboard access."""
import queue
from types import SimpleNamespace

import pytest

from windows import pc_clipboard
from windows.office_input import validate_input
from windows.pc_desktop import ReceiverFeatures
from windows.pc_controls import Controls, physical_key
from windows.pc_viewer import Viewer

# VK, Set 1 scan incl. E0 flag, wire code, Apple virtual key.
MODIFIERS = [
    (91, 0x15b, 91, 55), (92, 0x15c, 92, 54),
    (17, 0x01d, 0x11d, 59), (17, 0x11d, 0x19d, 62),
    (18, 0x038, 0x138, 58), (18, 0x138, 0x1b8, 61),
    (16, 0x02a, 0x12a, 56), (16, 0x036, 0x136, 60),
]


def canvas(target='macos', mapping=None):
    v = Viewer.__new__(Viewer)
    events = []

    def send(event):
        e = validate_input(event)
        events.append((e['code'], e['down']))

    v.controls = Controls(send, platform=target, mapping=mapping)
    v.events = queue.SimpleQueue()
    v.native = SimpleNamespace(enabled=True)
    v.desktop = SimpleNamespace(send=send)
    v.cross_keys = v.win_next = False
    return v, events


@pytest.mark.parametrize('vk,scan,code,mac', MODIFIERS)
def test_physical_layout_keeps_each_side(vk, scan, code, mac):
    assert physical_key(vk, scan << 16) == code
    v, events = canvas()
    v.key(vk, scan << 16, True)
    v.key(vk, (scan << 16) | (1 << 30), True)
    v.key(vk, scan << 16, False)
    assert events == [(code, True), (code, False)]


def test_held_real_win_survives_letters_and_artificial_win():
    v, events = canvas()
    v.key(91, 0x15b0000, True)
    for n in (65, 68):
        v.key(n, 0, True)
        v.key(n, 0, False)
    v.key(91, 0x15b0000, False)
    assert events == [(91, True), (65, True), (65, False), (68, True), (68, False), (91, False)]
    events.clear()
    v.win_next = True
    v.key(16, 0x2a0000, True)
    v.key(68, 0, True)
    v.key(91, 0x15b0000, True)
    v.key(68, 0, False)
    v.key(16, 0x2a0000, False)
    assert events == [(91, True), (0x12a, True), (68, True), (68, False), (0x12a, False)]
    v.key(91, 0x15b0000, False)
    assert events[-1] == (91, False) and not v.controls.keys


def test_named_sides_and_collision_follow_last_physical_release():
    v, events = canvas(mapping={0x19d: 92, 0x136: 0x11e, 0x130: 0x11e})
    v.key(17, 0x1d0000, True)
    v.key(17, 0x11d0000, True)
    v.key(16, 0x360000, True)
    v.key(66, 0x300000, True)
    v.key(66, 0x40300000, True)
    assert events == [(0x11d, True), (92, True), (0x11e, True)]
    v.key(16, 0x360000, False)
    v.key(17, 0x1d0000, False)
    v.key(66, 0x300000, False)
    v.key(17, 0x11d0000, False)
    assert events[3:] == [(0x11d, False), (0x11e, False), (92, False)]
    assert not v.controls.keys


def test_layout_switch_releases_original_target_and_suppresses_stale_repeat():
    v, events = canvas(mapping={0x11e: 0x130})
    v.key(65, 0x1e0000, True)
    v.key(65, 0x401e0000, True)
    v.controls.set_mapping({0x11e: 0x12e})
    v.key(65, 0x401e0000, True)
    v.key(65, 0x1e0000, False)
    assert events == [(0x130, True), (0x130, False)] * 2
    v.key(65, 0x1e0000, True)
    v.release()
    v.key(65, 0x1e0000, True)
    assert events[-2:] == [(0x12e, True), (0x12e, False)]
    assert not v.controls.keys


@pytest.mark.parametrize('platform,modifier', [('macos', 91), ('windows', 17)])
def test_clipboard_menu_is_independent_of_physical_layout(platform, modifier):
    v, events = canvas(platform, {0x11d: 92, 0x12e: 0x130})
    assert v.controls.shortcut_modifier == modifier
    v.controls.chord(v.controls.shortcut_modifier, 67)
    assert events == [(modifier, True), (67, True), (67, False), (modifier, False)]


def test_mapped_remote_copy_paste_and_unmodified_control_c_on_mac(monkeypatch):
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 127)
    receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'clipboard-v1']))
    v, events = canvas(mapping={0x19d: 92})
    v.desktop.receiver, v.desktop.input_generation = receiver, 9
    v.cross_keys = True
    v.key(17, 0x1d0000, True)
    v.key(67, 0x2e0000, True)
    v.key(67, 0x2e0000, False)
    v.key(17, 0x1d0000, False)
    assert v.events.empty() and events[-1] == (0x11d, False)
    for vk, scan in [(91, 0x15b), (92, 0x15c), (17, 0x11d)]:
        v.key(vk, scan << 16, True)
        v.key(86, 0x2f0000, True)
        assert v.events.get_nowait() == ('clipboard', 86, 9, 127)
        command = 91 if vk == 91 else 92
        assert events[-1] == (command, True) and v.controls.keys == {command: vk}
        v.key(86, 0x2f0000, False)
        v.key(vk, scan << 16, False)
        assert events[-2:] == [(command, True), (command, False)] and not v.controls.keys


def test_exit_chord_is_local_even_after_both_modifiers_are_remapped():
    v, events = canvas(mapping={0x11d: 92, 0x138: 92, 0x1c7: 0x12e})
    v.key(17, 0x1d0000, True)
    v.key(18, 0x380000, True)
    v.key(36, 0x1470000, True)
    assert v.events.get_nowait() is None
    assert not v.native.enabled and events == [(92, True), (92, False)]


def test_unsupported_ime_messages_never_consume_the_one_shot_modifier():
    v, events = canvas()
    v.win_next = True
    for key in (0, 0xe5, 0xe7, 255):
        v.key(key, 0, True)
    assert not events and v.win_next
    v.key(68, 0, True)
    v.key(68, 0, False)
    assert events == [(91, True), (68, True), (68, False), (91, False)]


def test_preferences_roundtrip_scope_cancel_and_restore(tmp_path):
    from windows.pc_keymap import Layouts
    a, b = {0x19d: 92, 0x136: 0x11e}, {0x11d: 0x138}
    db = Layouts(tmp_path)
    assert db.read('macos') == db.read('windows') == {}
    db.save('macos', a)
    db.save('windows', b)
    draft = db.read('macos')
    draft.clear()
    assert Layouts(tmp_path).read('macos') == a
    db.save('macos', {})
    assert db.read('macos') == {} and db.read('windows') == b
    assert [p.name for p in tmp_path.iterdir()] == ['handy-keymap.json']
    for bad in ({True: 92}, {0x11d: False}, {91: 9000}, {0x11d: 0x1db}, {'Ctrl': 92}):
        with pytest.raises(ValueError):
            db.save('macos', bad)
    assert db.read('macos') == {}
    (tmp_path/'handy-keymap.json').write_text('{"bad":1}', encoding='utf8')
    assert db.read('windows') == {}
    assert db.read('mystery') == {}


def test_targets_match_the_physical_positions_supported_by_apple_56():
    import json
    from pathlib import Path
    from windows import pc_keymap as km
    from windows.office_input import NativeInput

    path = Path(__file__).resolve().parents[1]/'docs/protocol/pc-physical-keys-v1.json'
    document = json.loads(path.read_text(encoding='utf8'))
    pairs = dict(document['positions'])
    assert document['schema'] == 1 and document['columns'] == ['wire', 'mac_keycode']
    assert len(document['positions']) == len(pairs) == len(set(pairs.values())) == 82
    # The old 82 positions keep their exact meanings. New positions have
    # independent two-way fixtures in test_pc_keyboard_104.py.
    assert set(km.key_names('macos')).difference(km.PAD_TEXT, km.LEGACY_UNAVAILABLE) == pairs.keys()
    for vk, scan, code, mac in MODIFIERS:
        assert pairs[code] == mac
    packets = []

    def sink(count, values, size):
        assert count == 1
        k = values[0].ki
        packets.append((k.wVk, k.wScan, k.dwFlags))
        return count

    win = NativeInput(send_input=sink)
    for code in pairs:
        # Force a real source mapping for every target, including 'A' -> 'A'.
        v, events = canvas(mapping={0x11e: code})
        for down in (True, False):
            v.key(65, 0x1e0000, down)
            win.key(code, down)
        assert events == [(code, True), (code, False)]
        if code in (91, 92):
            target = (code, 0, 1)
        else:
            target = (0, code & 127, 9 if code & 128 else 8)
        assert packets[-2:] == [target, (target[0], target[1], target[2] | 2)]


def test_physical_and_virtual_aliases_of_one_target_are_coalesced():
    v, events = canvas(mapping={0x19d: 0x11d})
    v.key(17, 0, True)
    v.key(17, 0x11d0000, True)
    v.key(17, 0, False)
    assert events == [(17, True)]
    v.key(17, 0x11d0000, False)
    assert events[-1] == (17, False)


def test_keymap_does_not_cascade_and_ignores_bad_other_platform(tmp_path):
    import json
    from windows.pc_keymap import Layouts

    v, events = canvas(mapping={0x11e: 0x130, 0x130: 0x12e})
    for down in (True, False):
        v.key(65, 0x1e0000, down)
    assert events == [(0x130, True), (0x130, False)]
    db = Layouts(tmp_path)
    db.path.write_text(json.dumps(dict(version=1, windows=[[9999, False]], macos=[[0x19d, 92]])), 'utf8')
    assert db.read('macos') == {0x19d: 92} and not db.read('windows')
    db.path.write_text(json.dumps(dict(version=True, macos=[[0x19d, 92]])), 'utf8')
    assert not db.read('macos')


@pytest.mark.parametrize('vk,scan', [(37,0x4b),(39,0x4d),(38,0x48),(40,0x50)])
@pytest.mark.parametrize('extended,release_extended', [(False,False),(True,True),(False,True),(True,False)])
def test_mac_navigation_with_control_is_not_an_unknown_keypad_key(vk, scan, extended, release_extended):
    v, seen = canvas()
    v.cross_keys = True
    v.key(17,0x1d << 16,True)
    v.key(vk,(scan << 16) | (extended << 24),True)
    v.key(vk,(scan << 16) | (release_extended << 24) | (3 << 30),False)
    v.key(17,(0x1d << 16) | (3 << 30),False)
    assert seen == [(0x11d,True),(0x180|scan,True),(0x180|scan,False),(0x11d,False)]
    assert not v.controls.keys and not v.events.qsize()


def test_control_arrow_normalization_respects_explicit_keys_and_windows_numpad():
    for target,vk,mapping,expected in (
        ('macos',37,{0x1cb:0x1cd},0x1cd),
        ('macos',37,{0x14b:0x10f},0x10f),
        ('macos',100,{},0x14b),  # actual digit on the keypad
        ('windows',37,{},0x14b),
        ('windows',100,{},0x14b),
    ):
        v, seen = canvas(target, mapping)
        v.key(vk, 0x4b << 16, True)
        v.key(vk, 0x4b << 16, False)
        assert seen == [(expected,True),(expected,False)]


def test_mac_spaces_menu_uses_literal_control_even_when_physical_ctrl_maps_to_command():
    from windows.pc_viewer import MAC_SHORTCUTS
    from windows import pc_combo
    for suffix,arrow in (('LEFT',37),('RIGHT',39)):
        assert (17,arrow) in dict(MAC_SHORTCUTS).values()
        assert pc_combo.chord('CONTROL+'+suffix,mac=True) == (
            dict(type='key',code=17,down=True),dict(type='key',code=arrow,down=True),
            dict(type='key',code=arrow,down=False),dict(type='key',code=17,down=False))
