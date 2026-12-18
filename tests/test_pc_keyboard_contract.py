"""Replay documented PC keyboard messages. Use a fake Windows sink on every OS."""
import ctypes
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from windows import pc_controls, pc_keymap as km
from windows.office_input import INPUT, NativeInput, OfficeInput, validate_input
from windows.pc_controls import Controls
from windows.pc_viewer import MAC_SHORTCUTS


DATA = json.loads((Path(__file__).resolve().parents[1]/'docs'/'protocol'/'pc-v3-keys.json')
                  .read_text(encoding='utf-8'))


def test_unique_keyboard_examples():
    assert DATA['schema'] == 1
    cases = DATA['windows_to_mac'] + DATA['apple_to_windows']
    assert len(cases) == len({row['id'] for row in cases}) == 24
    assert all(row['wire'] for row in cases)


@pytest.mark.parametrize('vk,scan,source', [
    (160, 0x12a, km.LEFT_SHIFT), (161, 0x136, km.RIGHT_SHIFT),
    (162, 0x11d, km.LEFT_CTRL), (163, 0x01d, km.RIGHT_CTRL),
    (164, 0x138, km.LEFT_ALT), (165, 0x038, km.RIGHT_ALT),
    (16, 0x12a, km.LEFT_SHIFT), (16, 0x136, km.RIGHT_SHIFT),
    (91, 0x15b, km.LEFT_WIN), (92, 0x15c, km.RIGHT_WIN),
])
def test_side_specific_keys_survive_incomplete_or_extra_e0(vk, scan, source):
    assert pc_controls.physical_key(vk, scan << 16) == source
    if vk != 16:
        assert pc_controls.physical_key(vk, 0) == source


@pytest.mark.parametrize('platform', km.PLATFORMS)
def test_every_modifier_can_be_remapped_without_changing_its_pair(tmp_path, platform):
    # Distinct ordinary destinations make a left/right collision observable.
    targets = [0x11e, 0x130, 0x12e, 0x120, 0x112, 0x121, 0x122, 0x123]
    layout = dict(zip(km.MODIFIERS, targets))
    km.Layouts(tmp_path).save(platform, layout)
    sent = []
    keys = Controls(lambda item: sent.append(validate_input(item)),
                    platform=platform, mapping=km.Layouts(tmp_path).read(platform))
    for vk, scan in [(17, 0x1d), (17, 0x11d), (16, 0x2a), (16, 0x36),
                     (18, 0x38), (18, 0x138), (91, 0x15b), (92, 0x15c)]:
        keys.key(vk, scan << 16, True)
    for vk, scan in [(162, 0x1d), (163, 0x1d), (160, 0x2a), (161, 0x136),
                     (164, 0x38), (165, 0x38), (91, 0), (92, 0)]:
        keys.key(vk, scan << 16, False)
    assert [(e['code'], e['down']) for e in sent] == [
        (code, down) for down in (True, False) for code in targets]
    assert not keys.keys


@pytest.mark.parametrize('vk,keysym,expected', [
    (16, 'Shift_L', km.LEFT_SHIFT), (16, 'Shift_R', km.RIGHT_SHIFT),
    (17, 'Control_L', km.LEFT_CTRL), (17, 'Control_R', km.RIGHT_CTRL),
    (18, 'Alt_L', km.LEFT_ALT), (18, 'Alt_R', km.RIGHT_ALT),
    (18, 'ISO_Level3_Shift', km.RIGHT_ALT), (18, 'AltGr', km.RIGHT_ALT),
    (91, 'Win_L', km.LEFT_WIN), (92, 'Win_R', km.RIGHT_WIN),
    (17, '', 17), (65, 'A', 65), (65, 'Control_R', 65),
])
def test_tk_fallback_retains_the_side_of_generic_modifiers(vk, keysym, expected):
    event = SimpleNamespace(keycode=vk, keysym=keysym)
    assert pc_controls.physical_key(pc_controls.fallback_vk(event), 0) == expected


def test_temporary_left_command_never_erases_a_saved_custom_ctrl():
    saved = {km.LEFT_CTRL: km.RIGHT_ALT, km.RIGHT_CTRL: km.RIGHT_WIN}
    sent = []
    keys = Controls(sent.append, platform='macos', mapping=saved)
    keys.key(17, 0x1d0000, True)
    keys.set_mac_shortcuts(True)
    assert keys.mapping == {km.LEFT_CTRL: km.LEFT_WIN, km.RIGHT_CTRL: km.RIGHT_WIN}
    keys.key(17, 0x1d0000, True)
    keys.set_mac_shortcuts(False)
    assert [(e['code'], e['down']) for e in sent] == [
        (code, down) for code in (km.RIGHT_ALT, km.LEFT_WIN) for down in (True, False)]
    assert keys.mapping == saved and not keys.keys
    keys.set_mac_shortcuts(True)
    keys.set_mapping({**saved, km.RIGHT_SHIFT: km.LEFT_ALT})
    assert keys.mac_shortcuts
    keys.set_mac_shortcuts(False)
    assert keys.mapping == {**saved, km.RIGHT_SHIFT: km.LEFT_ALT}
    keys.set_mac_shortcuts(True)
    keys.set_mapping({km.LEFT_CTRL: km.RIGHT_SHIFT})
    assert not keys.mac_shortcuts and keys.mapping == {km.LEFT_CTRL: km.RIGHT_SHIFT}


def test_session_can_disable_a_persisted_left_command_without_changing_other_keys():
    saved = {km.LEFT_CTRL: km.LEFT_WIN, km.RIGHT_ALT: km.LEFT_SHIFT}
    keys = Controls(None, platform='macos', mapping=saved)
    keys.set_mac_shortcuts(False)
    assert keys.mapping == {km.RIGHT_ALT: km.LEFT_SHIFT}
    keys.set_mapping({**saved, km.LEFT_WIN: km.RIGHT_CTRL})
    assert keys.mapping == {km.RIGHT_ALT: km.LEFT_SHIFT, km.LEFT_WIN: km.RIGHT_CTRL}
    keys.set_mac_shortcuts(True)
    assert keys.mapping == {**saved, km.LEFT_WIN: km.RIGHT_CTRL}


@pytest.mark.parametrize('row', DATA['windows_to_mac'], ids=lambda row: row['id'])
def test_windows_key_sequence_against_apple_contract(row):
    sent = []
    controls = Controls(lambda item: sent.append(validate_input(item)))
    if 'shortcut' in row:
        assert tuple(row['shortcut']) in {keys for _, keys in MAC_SHORTCUTS}
        controls.chord(*row['shortcut'])
    else:
        controls.set_mac_shortcuts(row['mac_shortcuts'])
        for event in row['physical']:
            if event == {'release': True}:
                controls.release()
                continue
            params = event['scan'] << 16 | int(event['extended']) << 24
            controls.key(event['vk'], params, event['down'])
    assert sent == row['wire']
    assert not controls.keys
    assert len(row['mac_keycodes']) == len(sent)
    # The Apple test compares this table to PCKeys.macKey. Here check release
    # order and prevent confusing the valid Mac key code zero with a missing key.
    held = []
    for event, mac in zip(sent, row['mac_keycodes']):
        assert type(mac) is int and 0 <= mac <= 127
        pair = event['code'], mac
        if event['down']:
            held.append(pair)
        else:
            assert held.pop() == pair
    assert not held


@pytest.mark.parametrize('row', DATA['apple_to_windows'], ids=lambda row: row['id'])
def test_apple_wire_becomes_expected_windows_key_packets(row):
    packets = []

    def sink(count, values, stride):
        assert stride == ctypes.sizeof(INPUT)
        for index in range(count):
            assert values[index].type == 1
            entry = values[index].ki
            packets.append(dict(vk=entry.wVk, scan=entry.wScan, flags=entry.dwFlags))
        return count

    target = OfficeInput(native=NativeInput(send_input=sink))
    for message in row['wire']:
        target.apply(message)
    assert not target.keys
    assert target.release_all()
    assert packets == row['win_input']
