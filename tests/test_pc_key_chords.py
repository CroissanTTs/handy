"""Custom key chords on the Windows controller. No OS keyboard, desktop or network."""
import pytest

from windows import pc_keymap as km


CTRL, CMD, ALT, SHIFT = km.LEFT_CTRL, km.LEFT_WIN, km.LEFT_ALT, km.LEFT_SHIFT
SPACE, S = 0x139, 0x11f


@pytest.mark.parametrize('platform', km.PLATFORMS)
def test_visual_keyboard_exposes_all_positions_once_without_overlap(platform):
    from windows import pc_keyboard as board
    caps = board.geometry(platform)
    all_codes = [key.code for key in caps]
    assert len(all_codes) == len(set(all_codes))
    assert set(all_codes) == set(km.key_names(platform))
    for i, key in enumerate(caps):
        assert key.label and key.x >= 0 and key.y >= 0
        assert key.x+key.w <= board.width(platform)+.001
        assert key.y+key.h <= board.HEIGHT+.001
        for other in caps[:i]:
            assert (key.x+key.w <= other.x+.001 or other.x+other.w <= key.x+.001
                    or key.y+key.h <= other.y+.001 or other.y+other.h <= key.y+.001)


@pytest.mark.parametrize('platform', km.PLATFORMS)
def test_all_selectable_keys_have_round_trip_favorite_names(platform):
    from windows import pc_combo
    for code in km.key_names(platform):
        arg = pc_combo.key_argument((code,), platform)
        assert '+' not in arg and ' ' not in arg
        line = '按键 ' + arg
        pc_combo.Favorites.check('演示', line)
        for auto in [True, False]:
            (step,) = pc_combo.compile_steps(line, mac=platform == 'macos', map_ctrl=auto)
            assert [(km.canonical(e['code']), e['down']) for e in step.events] == [(code, True), (code, False)]
            assert pc_combo.key_positions(arg, platform, auto) == (code,)


def test_click_selection_is_explicit_and_keeps_precise_sides():
    from windows import pc_combo
    assert pc_combo.key_argument((CMD, SPACE), 'macos') == 'CMD+SPACE'
    assert pc_combo.key_argument((CTRL, SPACE), 'macos') == 'CONTROL+SPACE'
    assert pc_combo.key_argument((CTRL, SHIFT, S), 'windows') == 'CONTROL+SHIFT+S'
    assert pc_combo.key_positions('Ctrl+S', 'macos', True) == (CMD, S)
    assert pc_combo.key_positions('Ctrl+S', 'macos', False) == (CTRL, S)
    keys = (km.RIGHT_CTRL, km.RIGHT_SHIFT, km.RIGHT_ALT, km.RIGHT_WIN, SPACE)
    for platform in km.PLATFORMS:
        arg = pc_combo.key_argument(keys, platform)
        assert pc_combo.key_positions(arg, platform, True) == keys
    assert [event['code'] for event in pc_combo.chord('RCMD+SPACE', mac=True)] == [92, 32, 32, 92]
    assert pc_combo.key_positions('NUM7', 'macos') == (0x147,)
    with pytest.raises(ValueError):
        pc_combo.chord('CMD+WIN+P', mac=True)


def test_clicks_only_change_the_combination_and_toggle_off():
    from windows import pc_keyboard as kb
    assert kb.toggle((SPACE,), CMD) == (CMD, SPACE)
    assert kb.toggle((CMD, SPACE), S) == (CMD, S)
    assert kb.toggle((CMD, S), CMD) == (S,)
    assert kb.toggle((S,), S) == ()
    with pytest.raises(ValueError):
        kb.toggle((CTRL, SHIFT, ALT, CMD, S), km.RIGHT_CTRL)


def test_saved_button_is_literal_even_with_temporary_ctrl_mapping(tmp_path):
    from windows import pc_combo
    db = pc_combo.Favorites(tmp_path)
    arg = pc_combo.key_argument((CTRL, SHIFT, S), 'windows')
    name = '自定义按键'
    db.change(db.read(), name, '按键 '+arg)
    button = db.read()[name]
    assert pc_combo.single_key(button) == arg
    for auto in (False, True):
        (step,) = pc_combo.compile_steps(button, mac=True, map_ctrl=auto)
        assert [(km.canonical(e['code']), e['down']) for e in step.events] == [
            (CTRL, True), (SHIFT, True), (S, True), (S, False), (SHIFT, False), (CTRL, False)]
    assert pc_combo.single_key('Key CTRL+A\n') == 'CTRL+A'
    for other in ['text 你好', '等待 100', '按键 CMD+SPACE\n文字 你好', 'key S\nwait 1\nkey S']:
        assert pc_combo.single_key(other) is None


@pytest.mark.parametrize('platform', km.PLATFORMS)
def test_complete_chords_accepted_by_viewer_queue_only_for_named_physical_keys(tmp_path, platform):
    from windows import pc_combo
    from tests.test_pc_multi_windows import pair_of_windows
    _, viewer, _ = pair_of_windows(tmp_path)
    desk = viewer.desktop
    from windows.pc_desktop import ReceiverFeatures
    desk.receiver = ReceiverFeatures(dict(platform=platform, capabilities=['input', km.EXTENDED_MAC]))
    for code in km.key_names(platform):
        arg = pc_combo.key_argument((code,), platform)
        batch = pc_combo.chord(arg, mac=platform == 'macos')
        assert desk.send_actions(batch), (arg, code)
        assert desk._take_commands() == list(batch)
    for invalid in [0x100, 0x1ff, 0x1fa, 0x145, -1, True]:
        assert not desk.send_actions([dict(type='key', code=invalid, down=d) for d in (True,False)])
    assert not desk._take_commands()


def test_bound_shortcut_can_be_renamed_without_overwriting_another_or_breaking_multi_steps(tmp_path):
    from windows.pc_combo import Favorites
    db = Favorites(tmp_path)
    old = db.read()
    saved = db.bind_shortcut(old, None, '搜索', 'CMD+SPACE')
    with pytest.raises(ValueError):
        db.bind_shortcut(saved, None, '搜索', 'S')
    with pytest.raises(ValueError):
        db.bind_shortcut(saved, '搜索', '保存', 'S')
    for argument in ('A\n文字 secret', 'A\n等待 1', '', 'CTRL+CTRL'):
        with pytest.raises(ValueError):
            db.bind_shortcut(saved, '搜索', '新名称', argument)
    renamed = db.bind_shortcut(saved, '搜索', '聚焦搜索', 'CMD+SPACE')
    assert db.read() == renamed and '搜索' not in renamed
    assert renamed['聚焦搜索'] == '按键 CMD+SPACE'
    assert all(renamed[key] == value for key, value in old.items())
    with pytest.raises(ValueError, match='另一窗口'):
        db.bind_shortcut(saved, '搜索', '过期', 'S')
    assert db.read() == renamed


def test_quick_button_uses_current_focused_session_and_never_runs_changed_or_multi_step_entries(tmp_path):
    from unittest.mock import Mock
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_actions import Actions
    from windows.pc_combo import Favorites
    _, left, right = pair_of_windows(tmp_path)
    tools = Actions.__new__(Actions)
    tools.viewer, tools.window, tools.note = left, Mock(master=left.window), Mock()
    tools.closed = False
    tools.page = 2
    tools.shortcut = Mock()
    tools.shortcut.get.return_value = True
    left.desktop.receiver.platform = 'macos'
    field = Mock()
    field.winfo_toplevel.return_value = tools.window
    left.window.focus_get.return_value = field
    db = tools.favorites = Favorites(tmp_path)
    saved = db.change(db.read(), '搜索', '按键 CMD+SPACE')
    tools.presets = saved
    left.controls.set_mapping({CMD: SHIFT})
    tools.run_key('搜索', saved['搜索'])
    assert [(e['code'], e['down']) for e in left.desktop._take_commands()] == [
        (CMD, True), (32, True), (32, False), (CMD, False)]
    assert not right.desktop._take_commands()
    for prop, value in (('interactive', False), ('foreground', False), ('resume_wait', True)):
        before = getattr(left, prop)
        setattr(left, prop, value)
        tools.run_key('搜索', saved['搜索'])
        setattr(left, prop, before)
    left.window.focus_get.return_value = right.canvas
    tools.run_key('搜索', saved['搜索'])
    left.window.focus_get.return_value = field
    tools.page = 0
    tools.run_key('搜索', saved['搜索'])
    tools.page = 2
    tools.run_key('全选复制', saved['全选复制'])
    db.change(saved, '搜索', '按键 CMD+Q')
    tools.run_key('搜索', saved['搜索'])
    assert not left.desktop._take_commands() and not right.desktop._take_commands()


@pytest.mark.parametrize('keys, platform', [
    ('CMD+SPACE','macos'), ('CTRL+CONTROL+S','macos'), ('CMD+INSERT','windows'),
    ('CTRL+CMD+K','windows'), ('CTRL+S','windows'), ('RCTRL+RCMD+S','macos')])
def test_legacy_favorites_preview_always_uses_a_compatible_layout(keys, platform):
    from windows import pc_combo, pc_keyboard
    pc_combo.Favorites.check('原有收藏','按键 '+keys)
    assert pc_keyboard.suggested_platform(keys) == platform
    assert pc_keyboard.format_key(keys, platform)


def test_windows_picker_includes_full_number_pad_and_num_lock_is_explicit():
    from windows import pc_combo, pc_keyboard
    from windows.pc_controls import physical_key
    assert len(pc_keyboard.geometry('windows')) == 104
    assert pc_combo.key_positions('NUMLOCK', 'windows') == (0x1c5,)
    assert km.canonical(144) == 0x1c5
    assert physical_key(144, 0x145 << 16) == 0x1c5
    assert pc_combo.key_positions('NUMLOCK', 'macos') == (0x1c5,)
    assert pc_keyboard.format_key('NUMLOCK', 'macos') == '数字键盘 Clear'
