"""Replay documented PC keyboard messages. Use a fake Windows sink on every OS."""
import ctypes
import json
from pathlib import Path

import pytest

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
