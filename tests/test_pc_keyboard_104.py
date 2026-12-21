"""104-key interoperability. Synthetic positions only, no live keyboard or receiver."""
import json
from pathlib import Path

import pytest

from tests.test_office_server import service
from tests.test_pc_multi_windows import pair_of_windows
from windows import pc_combo, pc_keyboard, pc_keymap as km
from windows.office_input import NativeInput, validate_input
from windows.pc_controls import Controls, physical_key
from windows.pc_desktop import ReceiverFeatures


DATA = Path(__file__).resolve().parents[1] / 'docs' / 'protocol'
V2 = json.loads((DATA/'pc-physical-keys-v2.json').read_text('utf8'))
V1 = dict(json.loads((DATA/'pc-physical-keys-v1.json').read_text('utf8'))['positions'])
TABLE = dict(V2['positions'])
KEYPAD = [
    (96, 0x152, 82, '0'), (97, 0x14f, 83, '1'), (98, 0x150, 84, '2'),
    (99, 0x151, 85, '3'), (100, 0x14b, 86, '4'), (101, 0x14c, 87, '5'),
    (102, 0x14d, 88, '6'), (103, 0x147, 89, '7'), (104, 0x148, 91, '8'),
    (105, 0x149, 92, '9'), (106, 0x137, 67, '*'), (107, 0x14e, 69, '+'),
    (109, 0x14a, 78, '-'), (110, 0x153, 65, '.'), (111, 0x1b5, 75, '/'),
]
SPECIAL = [
    (144, 0x1c5, 71), (20, 0x13a, 57), (145, 0x146, 107), (93, 0x1dd, 110),
    (45, 0x1d2, 114), (44, 0x2c, 105), (19, 0x13, 113),
]
NAV = [
    (35, 0x14f, 0x1cf), (40, 0x150, 0x1d0), (34, 0x151, 0x1d1),
    (37, 0x14b, 0x1cb), (12, 0x14c, 0x1c5), (39, 0x14d, 0x1cd),
    (36, 0x147, 0x1c7), (38, 0x148, 0x1c8), (33, 0x149, 0x1c9),
    (45, 0x152, 0x1d2), (46, 0x153, 0x1d3),
]


def events(*codes):
    return [dict(type='key', code=code, down=down) for down in (True, False)
            for code in (codes if down else reversed(codes))]


def mac(tmp_path, *, extended):
    _, v, _ = pair_of_windows(tmp_path)
    d = v.desktop
    caps = ['input'] + (['keyboard-104-v1'] if extended else [])
    d.receiver = ReceiverFeatures(dict(platform='macos', capabilities=caps))
    return d


def status(code, extended=None):
    return ((code & 127) << 16) | (int(bool(code & 128) if extended is None else extended) << 24)


def test_v2_is_a_strict_extension_of_the_82_apple_positions():
    assert V2['schema'] == 2 and V2['capability'] == 'keyboard-104-v1'
    assert len(TABLE) == len(set(TABLE.values())) == len(V2['positions']) == 104
    assert TABLE.items() >= V1.items()
    assert set(TABLE) == set(km.key_names('windows')) == set(km.key_names('macos'))
    assert {k.code for k in pc_keyboard.geometry('macos')} == set(TABLE)
    assert TABLE[0x11c] == 36 and TABLE[0x19c] == 76
    assert TABLE[0x135] == 44 and TABLE[0x1b5] == 75
    assert all(TABLE[k] == mac_key for _, k, mac_key, *_ in KEYPAD + SPECIAL)


@pytest.mark.parametrize('vk,wire,mac_key', [p[:3] for p in KEYPAD] + SPECIAL)
def test_new_positions_receive_real_and_scanless_windows_keys(vk, wire, mac_key):
    for param in [0, status(wire)]:
        output = []
        ctrl = Controls(output.append, platform='macos')
        ctrl.key(vk, param, True)
        ctrl.key(vk, param, False)
        assert output == events(wire) and TABLE[wire] == mac_key and not ctrl.keys
        assert km.canonical(vk) == wire
    assert physical_key(13, 1 << 24) == 0x19c


@pytest.mark.parametrize('vk,wire,symbol', [(p[0], p[1], p[-1]) for p in KEYPAD])
@pytest.mark.parametrize('extended', [False, True])
def test_old_mac_gets_single_literal_new_mac_gets_separate_keypad_taps(tmp_path, vk, wire, symbol, extended):
    d = mac(tmp_path, extended=extended)
    ctrl = Controls(d.send, platform='macos')
    ctrl.key(vk, status(wire), True)
    ctrl.key(vk, status(wire) | (1 << 30), True)
    ctrl.release()
    expected = events(wire) if extended else [dict(type='text', text=symbol)]
    assert d._take_commands() == expected * 2
    assert not d._held and not ctrl.keys
    assert d.send_actions(events(wire))
    assert d._take_commands() == expected
    assert not d._held


@pytest.mark.parametrize('vk,source,target', NAV)
def test_num_lock_off_keeps_navigation_and_honours_a_custom_pad_override(vk, source, target):
    for mapping, result in [({}, target), ({source: 0x10f}, 0x10f)]:
        sent = []
        ctrl = Controls(sent.append, platform='macos', mapping=mapping)
        ctrl.key(vk, status(source), True)
        ctrl.key(vk, status(source), False)
        assert sent == events(result) and not ctrl.keys


def test_num_lock_changed_during_hold_and_separate_enter_keys_release_exactly_once():
    for vk, held, other in [(103, 0x147, 36), (36, 0x147, 103), (110, 0x153, 46), (12, 0x14c, 101)]:
        sent = []
        ctrl = Controls(sent.append, platform='macos')
        ctrl.key(vk, status(held), True)
        ctrl.key(other, status(held), False)
        assert len(sent) == 2 and sent[0]['code'] == sent[1]['code'] and not ctrl.keys
    sent = []
    ctrl = Controls(sent.append, platform='macos')
    ctrl.key(13, status(0x11c), True)
    ctrl.key(13, status(0x19c), True)
    ctrl.release()
    assert sent == events(0x11c, 0x19c)


def test_legacy_mac_shortcuts_do_not_turn_into_text_or_release_a_physical_modifier(tmp_path):
    d = mac(tmp_path, extended=False)
    assert d.send_actions(events(91, 0x14f))
    assert d._take_commands() == events(91, 0x102)
    assert d.send_actions(events(km.RIGHT_CTRL, 0x14e))
    assert d._take_commands() == events(km.RIGHT_CTRL, km.LEFT_SHIFT, 0x10d)
    assert d.send_actions(events(km.RIGHT_SHIFT, 0x137))
    assert d._take_commands() == events(km.RIGHT_SHIFT, 0x109)
    assert not d._held
    d.send(events(0x102)[0])
    assert d._take_commands() == events(0x102)[:1]
    assert d.send_actions(events(91, 0x14f))
    assert d._take_commands() == events(91)
    assert list(d._held) == [('code', 0x102)]


def test_unsupported_keys_fail_before_any_part_of_a_legacy_action(tmp_path):
    d = mac(tmp_path, extended=False)
    for _, wire, _ in SPECIAL:
        assert not d.send_actions(events(91, wire))
    assert not d._take_commands()
    d.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['keyboard-104-v1']), request_control=False)
    assert not d.receiver.supports('keyboard-104-v1')
    assert not d.send_actions(events(0x147))
    d.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['keyboard-104-v1']))
    assert not d.receiver.supports('keyboard-104-v1')


def test_native_mac_to_windows_all_104_key_down_and_release_packets(tmp_path):
    packets = []
    def sink(n, values, stride):
        assert n == 1
        k = values[0].ki
        packets.append((k.wVk, k.wScan, k.dwFlags))
        return 1
    host = NativeInput(send_input=sink)
    d = mac(tmp_path, extended=True)
    for code in TABLE:
        name = pc_combo.key_argument((code,), 'macos')
        command = pc_combo.chord(name, mac=True)
        assert d.send_actions(command)
        assert d._take_commands() == list(command)
        for event in events(code):
            validate_input(event)
            host.key(event['code'], event['down'])
        if code in (19, 44, 91, 92):
            down = (code, 0, int(code in (44, 91, 92)))
        else:
            down = (0, code & 127, 9 if code & 128 else 8)
        assert packets[-2:] == [down, (*down[:2], down[2] | 2)]
        assert not d._held


@pytest.mark.parametrize('name,code,vk,expected', [
    ('KP_Enter', 13, 13, 0x19c), ('Return', 13, 13, 0x11c),
    ('KP_7', 55, 103, 0x147), ('KP_Divide', 191, 111, 0x1b5),
    ('KP_Add', 187, 107, 0x14e), ('KP_Decimal', 190, 110, 0x153),
    ('KP_Home', 36, 36, 0x147), ('KP_Left', 37, 37, 0x14b),
])
def test_tk_fallback_recovers_physical_keypad_positions(name, code, vk, expected):
    from types import SimpleNamespace
    from windows.pc_controls import fallback_key_data
    value, params = fallback_key_data(SimpleNamespace(keysym=name, keycode=code))
    assert value == vk and km.canonical(physical_key(value, params)) == expected


def test_extended_capability_does_not_grant_control_on_a_display_link():
    base = dict(platform='macos', codec='adaptive-v4')
    for caps in ([], ['input'], ['input-v1'], ['input', 'input-v1']):
        for control in (False, True):
            features = ReceiverFeatures(dict(base, capabilities=caps + [km.EXTENDED_MAC]),
                                        request_control=control)
            assert features.supports(km.EXTENDED_MAC) == (len(caps) == 2 and control)
    assert not ReceiverFeatures(dict(platform='windows', capabilities=['input', km.EXTENDED_MAC])).supports(
        km.EXTENDED_MAC)


@pytest.mark.parametrize('target,codec,permissions,want', [
    ('macos', 'adaptive-v3', ('input', 'keyboard-104-v1', 'mac-regional-keys-v1'), True),
    ('macos', 'adaptive-v4', ('input', 'input-v1', 'keyboard-104-v1', 'mac-regional-keys-v1'), True),
    ('macos', 'adaptive-v4', ('input', 'keyboard-104-v1', 'mac-regional-keys-v1'), False),
    ('macos', 'adaptive-v3', ('input', 'keyboard-104-v1'), False),
    ('macos', 'adaptive-v3', ('input', 'mac-regional-keys-v1'), False),
    ('macos', 'adaptive-v3', ('keyboard-104-v1', 'mac-regional-keys-v1'), False),
    ('windows', 'adaptive-v3', ('input', 'keyboard-104-v1', 'mac-regional-keys-v1'), False),
])
def test_mac_regional_positions_are_optional_and_never_fall_back(tmp_path, target, codec, permissions, want):
    d = mac(tmp_path, extended=False)
    for control in (True, False):
        enabled = control and want
        d.receiver = ReceiverFeatures(dict(platform=target, codec=codec, capabilities=list(permissions)),
                                      request_control=control)
        assert d.receiver.supports('mac-regional-keys-v1') is enabled
        for code in (0x156, 0x17d, 0x173, 0x17b, 0x179):
            # The physical code is sent unchanged, including the up. No mapping to similar US keys.
            controller = Controls(d.send, platform=target)
            for down in (True, False):
                controller.key(0xe2, status(code), down)
            assert d._take_commands() == (events(code) if enabled else [])
            assert d.send_actions(events(91, code)) is enabled
            assert d._take_commands() == (events(91, code) if enabled else [])
            assert not d._held


def test_legacy_fallback_does_not_leak_pressed_keys_across_network_batches(tmp_path):
    d = mac(tmp_path, extended=False)
    expected = []
    for _ in range(18):
        assert d.send_actions(events(91, 0x14e))
        expected += events(91, km.LEFT_SHIFT, 0x10d)
    received = []
    while d.commands.qsize():
        packet = d._take_commands()
        assert len(packet) <= 32
        assert ('code', km.LEFT_SHIFT) not in d._held
        received.extend(packet)
    assert received == expected and not d._held


@pytest.mark.parametrize('key,wire', [
    ('HELP', 0x1d2), ('CLEAR', 0x1c5), ('F13', 44), ('F14', 0x146), ('F15', 19)
])
def test_mac_only_key_names_never_become_windows_screenshot_or_lock_buttons(tmp_path, key, wire):
    arg = pc_combo.key_argument((km.RIGHT_CTRL, wire), 'macos')
    assert arg == 'RCTRL+' + key
    book = pc_combo.Favorites(tmp_path)
    book.bind_shortcut(book.read(), None, '按钮', arg)
    saved = pc_combo.single_key(book.read()['按钮'])
    assert saved == arg and pc_keyboard.suggested_platform(saved) == 'macos'
    assert pc_keyboard.suggested_platform(key) == 'macos'
    assert pc_combo.key_positions(saved, 'macos') == (km.RIGHT_CTRL, wire)
    assert pc_combo.key_positions(key.lower(), 'macos') == (wire,)
    with pytest.raises(ValueError):
        pc_combo.compile_steps('key ' + arg)
    win = pc_combo.key_argument((wire,), 'windows')
    assert pc_combo.key_positions(win, 'windows') == (wire,)
    assert pc_combo.key_positions(win, 'macos') == (wire,)


def test_recipe_with_insert_is_valid_for_extended_mac_and_rejected_whole_on_legacy(tmp_path):
    from types import SimpleNamespace
    from windows.pc_actions import Actions
    macro = 'key CTRL+CONTROL+S\nkey INSERT'
    pc_combo.Favorites.check('跨平台', macro)
    action = Actions.__new__(Actions)
    action.shortcut = SimpleNamespace(get=lambda: True)
    action.viewer = SimpleNamespace(desktop=mac(tmp_path, extended=True))
    assert len(action.compile_recipe(macro)) == 2
    action.viewer.desktop = mac(tmp_path, extended=False)
    with pytest.raises(ValueError, match='Insert'):
        action.compile_recipe(macro)
    assert not action.viewer.desktop._take_commands()


def test_all_positions_as_custom_sources_and_targets():
    for original in TABLE:
        for target in TABLE:
            selected = km.validate('macos', {original: target})
            assert selected.get(original, original) == target


@pytest.mark.parametrize('split', [True, False])
@pytest.mark.parametrize('destination', ['legacy', 'new', 'windows'])
def test_keyboard_positions_through_authenticated_loopback(tmp_path, service, monkeypatch, split, destination):
    """Emulate handshake features only. The receiver records synthetic input in memory."""
    from concurrent.futures import ThreadPoolExecutor
    from tests.test_pc_remote import approved, setup_display, wait_for
    from windows.pc_desktop import Desktop, configuration

    host, _, _, _, inputs, *_ = service
    setup_display(host)
    send = host._write

    async def ready(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'ready' and destination != 'windows':
            extra = [km.EXTENDED_MAC] if destination == 'new' else []
            value = dict(value, platform='macos', capabilities=value.get('capabilities', []) + extra)
        return await send(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(host, '_write', ready)
    d = Desktop(approved(service, clipboard=False), ack_on_paint=True, split=split)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(d.run, configuration(strategy='office'))
        try:
            frame = d.frames.get(timeout=5)
            assert d.presented(frame[0]) and d.split_input == split
            assert d.receiver.supports('input') and not d.receiver.supports('clipboard-v1')
            assert d.receiver.supports(km.EXTENDED_MAC) == (destination == 'new')
            ctrl = Controls(d.send, platform=d.receiver.platform)
            expected = []
            for vk, wire, _, symbol in KEYPAD:
                ctrl.key(vk, status(wire), True)
                ctrl.key(vk, status(wire), False)
                expected += [dict(type='text', text=symbol)] if destination == 'legacy' else events(wire)
            wait_for(lambda: inputs and len(inputs[0].events) >= len(expected))
            assert inputs[0].events == expected and not ctrl.keys
            for i, wire in enumerate(TABLE if destination != 'legacy' else V1):
                assert d.send_actions(events(wire))
                expected.extend(events(wire))
                if i % 8 == 0:
                    wait_for(lambda: len(inputs[0].events) >= len(expected))
            ctrl.key(163, 0, True)
            ctrl.key(107, status(0x14e), True)
            ctrl.release()
            expected += (events(km.RIGHT_CTRL, km.LEFT_SHIFT, 0x10d) if destination == 'legacy'
                         else events(km.RIGHT_CTRL, 0x14e))
            wait_for(lambda: len(inputs[0].events) >= len(expected))
            assert inputs[0].events == expected and not d._held and not task.done()
        finally:
            d.cancel()
        task.result(timeout=5)
