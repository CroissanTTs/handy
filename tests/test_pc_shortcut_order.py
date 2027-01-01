"""Saved shortcuts use synthetic books, mock desktops and no OS input."""
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import pc_combo, pc_keyboard, pc_keymap as km, pc_pairing


@pytest.mark.parametrize('platform,argument,mapped,title', [
    ('windows', 'CTRL+SHIFT+S', True, 'Ctrl+Shift+S'),
    ('windows', 'RSHIFT+CONTROL+RALT+RWIN+S', True, '右 Shift+Ctrl+右 Alt+右 Win+S'),
    ('windows', 'ENTER', True, 'Enter'),
    ('windows', 'RCTRL', True, '右 Ctrl'),
    ('macos', 'CMD+V', True, '⌘+V'),
    ('macos', 'RCMD+ROPTION+RCTRL+ENTER', True, '右 ⌘+右 Option+右 Control+Return'),
    ('macos', 'CTRL+S', True, '⌘+S'),
    ('macos', 'CTRL+S', False, 'Control+S'),
    ('macos', 'CONTROL+S', True, 'Control+S'),
    ('macos', 'BACKSPACE', True, 'Delete'),
    ('macos', 'DELETE', True, '向前删除'),
])
def test_titles_follow_target_and_wire_order(platform, argument, mapped, title):
    assert pc_keyboard.format_key(argument, platform, mapped) == title
    entries = pc_combo.Entries(platform, {title: 'key ' + argument, '说明': '按键 ' + argument})
    assert pc_keyboard.shortcut_labels(entries, title, platform, mapped) == (title, '')
    assert pc_keyboard.shortcut_labels(entries, '说明', platform, mapped) == ('说明', title)


def test_auto_title_is_not_identity_or_user_text(tmp_path):
    book = pc_combo.Favorites(tmp_path, 'macos')
    entries = book.bind_shortcut(book.read(), None, '  ', 'CMD+V')
    first = entries.saved_key
    entries = book.bind_shortcut(entries, None, '', 'CMD+V')
    second = entries.saved_key
    assert first != second
    entries = book.bind_shortcut(entries, None, '⌘+V', 'CMD+V')
    entries = pc_combo.Favorites(tmp_path, 'macos').read()
    for key in (first, second, '⌘+V'):
        assert pc_keyboard.shortcut_labels(entries, key, 'macos') == ('⌘+V', '')
    assert entries.label('⌘+V') == '⌘+V' and entries.label(first) == ''
    entries = book.bind_shortcut(entries, first, '', 'RCMD+V')
    assert entries.saved_key == first
    assert pc_keyboard.shortcut_labels(entries, first, 'macos') == ('右 ⌘+V', '')
    entries = book.bind_shortcut(entries, '⌘+V', '⌘+V', 'CMD+C')
    assert pc_keyboard.shortcut_labels(entries, '⌘+V', 'macos') == ('⌘+V', '⌘+C')
    entries = book.bind_shortcut(entries, '⌘+V', '', 'CMD+C')
    assert pc_keyboard.shortcut_labels(entries, entries.saved_key, 'macos') == ('⌘+C', '')
    entries = book.bind_shortcut(entries, second, '组合键', 'RCTRL+S')
    assert entries.label('组合键') == '组合键'
    assert len(entries) == len(pc_combo.PRESETS) + 3
    assert pc_combo.Favorites(tmp_path, 'windows').read() == dict(pc_combo.PRESETS)


def test_legacy_read_cancel_noop_failed_and_successful_migration(tmp_path, monkeypatch):
    win = pc_combo.Favorites(tmp_path, 'windows')
    mac = pc_combo.Favorites(tmp_path, 'macos')
    legacy = {'自定': 'key CONTROL+RSHIFT+S', '步骤': '按键 CTRL+A\n等待 1\n文字 test',
              'version': 'key CTRL+V', '自定二': '按键 RCMD+S'}
    before = json.dumps(legacy).encode()
    win.path.write_bytes(before)
    original = win.read()
    assert list(mac.read().items()) == list(original.items()) == list(legacy.items())
    order = original.shortcuts()
    assert win.reorder(original, order) == original and win.path.read_bytes() == before
    order.reverse()
    with monkeypatch.context() as patch:
        patch.setattr(pc_pairing.os, 'replace', Mock(side_effect=OSError('failed')))
        with pytest.raises(OSError):
            win.reorder(original, order)
    assert win.path.read_bytes() == before and list(tmp_path.iterdir()) == [win.path]
    assert win.reorder(original, order).shortcuts() == order
    reopened = pc_combo.Favorites(tmp_path, 'windows').read()
    assert list(reopened) == ['自定二', '步骤', 'version', '自定']
    assert reopened == legacy and list(mac.read()) == list(legacy)
    assert mac.read()['步骤'] == legacy['步骤']
    mac.change(mac.read(), '步骤', '等待 20\n按键 CTRL+X')
    assert win.read()['步骤'] == '等待 20\n按键 CTRL+X'
    assert list(win.read()) == list(reopened)
    mac.change(mac.read(), '自定', None)
    assert '自定' in win.read() and '自定' not in mac.read()


def test_reorder_rejects_stale_or_malformed_input_preserves_other_edits(tmp_path):
    win, mac = [pc_combo.Favorites(tmp_path, p) for p in km.PLATFORMS]
    draft = win.read()
    order = draft.shortcuts()[::-1]
    for bad in [order[:-1], order + order[:1], ['全选复制'] + order[1:], ['不存在'] + order[1:]]:
        with pytest.raises(ValueError):
            win.reorder(draft, bad)
    with pytest.raises(ValueError):
        mac.reorder(draft, order)
    assert not win.path.exists()
    mac.bind_shortcut(mac.read(), None, '仅 Mac', 'F13')
    mac.change(mac.read(), '共享', '等待 10')
    other = mac.read()
    saved = win.reorder(draft, order)
    assert saved['共享'] == '等待 10' and '仅 Mac' not in saved
    assert list(mac.read().items()) == list(other.items())
    with pytest.raises(ValueError, match='另一窗口'):
        win.reorder(draft, order)
    win.change(saved, '保存', 'key CTRL+T')
    with pytest.raises(ValueError, match='另一窗口'):
        win.reorder(saved, order[::-1])
    assert win.read()['保存'] == 'key CTRL+T'
    assert mac.read()['保存'] == draft['保存']


@pytest.mark.parametrize('damaged', [
    b'{', b'{"a":"key S","a":"key V"}', b'{"version":3}',
    b'{"version":2,"windows":{},"macos":{"a":{"auto":"text x"}},"shared":{}}',
    b'{"version":2,"windows":{},"macos":{},"shared":{"a":"text x"}}',
])
def test_invalid_data_never_overwritten(tmp_path, damaged):
    book = pc_combo.Favorites(tmp_path)
    previous = book.read()
    book.path.write_bytes(damaged)
    with pytest.raises(ValueError):
        book.bind_shortcut(previous, None, '', 'S')
    with pytest.raises(ValueError):
        book.reorder(previous, previous.shortcuts()[::-1])
    assert book.path.read_bytes() == damaged


def test_menu_and_session_order_literal_modifiers_and_stale_action(tmp_path):
    from tests.test_pc_multi_windows import Value, pair_of_windows
    from windows.pc_desktop import ReceiverFeatures
    _, viewer, other = pair_of_windows(tmp_path)
    viewer.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', km.EXTENDED_MAC]))
    viewer.canvas.winfo_toplevel.return_value = viewer.window
    viewer.window.grab_current.return_value = None
    viewer.window.after_idle.side_effect = lambda callback, *args: callback(*args)
    viewer.shortcut_ctrl = Value(True)
    viewer.controls.set_mapping({km.RIGHT_WIN: km.LEFT_SHIFT})
    book = pc_combo.Favorites(tmp_path, 'macos')
    win = pc_combo.Favorites(tmp_path, 'windows')
    win.bind_shortcut(win.read(), None, 'Windows 独有', 'RWIN+S')
    entries = book.bind_shortcut(book.read(), None, '', 'RCMD+V')
    key = entries.saved_key
    entries = book.reorder(entries, entries.shortcuts()[::-1])
    menu = Mock()
    viewer.shortcut_menu(menu)
    commands = [call.kwargs for call in menu.add_command.call_args_list[:-1]]
    assert [(c['label'], c['accelerator']) for c in commands] == [
        pc_keyboard.shortcut_labels(entries, k, 'macos') for k in entries.shortcuts()]
    assert commands[0]['label'] == '右 ⌘+V'
    assert all(c['label'] not in ('Windows 独有', '全选复制') for c in commands)
    assert not viewer.desktop._take_commands()
    run = commands[0]['command']
    run()
    assert [e['code'] for e in viewer.desktop._take_commands()] == [92, 86, 86, 92]
    assert viewer.controls.mapping == {km.RIGHT_WIN: km.LEFT_SHIFT}
    for field in ('interactive', 'foreground'):
        setattr(viewer, field, False)
        run()
        setattr(viewer, field, True)
    viewer.window.focus_get.return_value = None
    run()
    viewer.window.focus_get.return_value = viewer.canvas
    book.bind_shortcut(entries, key, '', 'RCMD+B')
    run()
    # A queued click on a different row also expires on a tab change.
    viewer._epoch += 1
    commands[1]['command']()
    assert not viewer.desktop._take_commands() and not other.desktop._take_commands()


@pytest.mark.skipif(os.environ.get('HANDY_TEST_HIDDEN_UI') != '1', reason='opt-in offscreen Tk')
@pytest.mark.parametrize('scale', [1, 1.5])
def test_hidden_home_editor_session_draft_and_no_input(tmp_path, monkeypatch, scale, request):
    import gc
    import tkinter as tk
    from tests.host_home_smoke import PrivateDialog, invisible
    from windows import pc_actions, workspace_pages
    from windows.host_ui import Theme
    # Release the editor's Tcl variables on this thread before the next stream test.
    request.addfinalizer(gc.collect)
    monkeypatch.setattr(tk.Tk, 'readprofile', lambda *_: None)
    monkeypatch.setattr(tk, 'Toplevel', PrivateDialog)
    monkeypatch.setattr(pc_actions.voice_input, 'available', lambda: False)
    root = tk.Tk()
    invisible(root)
    try:
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        t = Theme(root, scale)
        root.geometry('900x720+30000+30000')
        root.deiconify()
        page = tk.Frame(root)
        page.pack(fill='both', expand=True)

        def heading(parent, _):
            head = tk.Frame(parent)
            head.pack(fill='x')
            return head

        home = SimpleNamespace(theme=t, root=root, prefs=SimpleNamespace(path=tmp_path/'test'), _heading=heading)
        listing = workspace_pages.ActionsPage(home, page)
        listing.refresh()
        root.update()
        draft = listing.edit_key()
        draft.switch('macos')
        draft.choose(km.LEFT_WIN)
        draft.choose(km.canonical(86))
        root.update()
        assert draft.auto_name['text'] == '留空使用 ⌘+V'
        draft.cancel()
        assert not listing.book.path.exists()
        draft = listing.edit_key()
        draft.switch('macos')
        draft.choose(km.LEFT_WIN)
        draft.choose(km.canonical(86))
        draft.save_button.invoke()
        root.update()
        key = listing.items.shortcuts()[-1]
        assert listing.book.platform == 'macos'
        assert listing.labels(key) == ('⌘+V', '')
        draft = listing.edit(key)
        assert draft.name.get() == ''
        draft.choose(km.canonical(67))
        draft.save_button.invoke()
        root.update()
        assert listing.labels(key) == ('⌘+C', '')
        before = listing.book.path.read_bytes()
        first = listing.sort_keys()
        root.update()
        assert first.up.instate(['disabled']) and first.save_button.instate(['disabled'])
        first.down.invoke()
        first.up.invoke()
        assert first.save_button.instate(['disabled'])
        first.down.invoke()
        first.cancel()
        assert listing.book.path.read_bytes() == before

        viewer = SimpleNamespace(window=root, hub=SimpleNamespace(data=tmp_path), display_name='测试',
                                 desktop=SimpleNamespace(receiver=SimpleNamespace(platform='macos')),
                                 current=lambda: True, action_ready=lambda _: True, send_actions=Mock())
        panel = pc_actions.Actions(viewer)
        panel.window.deiconify()
        root.update()
        assert panel.buttons[key]['text'] == '⌘+C'
        assert panel.saved.get('end') == '⌘+C'
        sorter = panel.sort_keys()
        root.update()
        assert sorter.window.attributes('-alpha') == 0
        rows = sorter.rows
        ids = rows.get_children()
        y = [rows.bbox(iid)[1]+6 for iid in ids]
        rows.event_generate('<ButtonPress-1>', x=12, y=y[-1])
        rows.event_generate('<B1-Motion>', x=12, y=y[0])
        rows.event_generate('<ButtonRelease-1>', x=12, y=y[0])
        root.update()
        assert sorter.order()[0] == key and sorter.save_button.instate(['!disabled'])
        assert listing.book.path.read_bytes() == before and list(panel.buttons)[-1] == key
        sorter.down.invoke()
        assert sorter.order()[1] == key
        sorter.up.invoke()
        sorter.save_button.invoke()
        root.update()
        listing.refresh()
        assert list(panel.buttons) == listing.items.shortcuts()
        assert list(panel.buttons)[0] == key and panel.saved.get(0) == '⌘+C'
        panel.close()
        reopened = pc_actions.Actions(viewer)
        assert list(reopened.buttons) == listing.items.shortcuts()
        assert key not in pc_combo.Favorites(tmp_path, 'windows').read()
        reopened.close()
        viewer.send_actions.assert_not_called()
        assert not errors
    finally:
        root.destroy()
