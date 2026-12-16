"""Windows native workspace contracts. No external desktops, identities or listeners."""

import json
from pathlib import Path

import pytest

from windows import host_ui


def test_palettes_and_all_exported_desktop_artwork():
    from windows import visuals as v

    db = json.loads((v.DESIGN / 'devices.json').read_text('utf8'))
    assert len(db['models']) == 26
    assert str(v.BASE).lower() == '#1b1c1e'
    assert str(v.ACCENT).lower() == '#ffb45f'
    try:
        v.set_mode('light')
        assert str(v.BASE).lower() == '#fcfbf8'
        assert str(v.ACCENT).lower() == '#a94320'
        assert str(host_ui.MINT) == str(v.ACCENT)
        assert host_ui.glyph('brand', v.ACCENT, 48).getbbox()
        assert host_ui.glyph('monitor', v.ACCENT, 24).getbbox()
        assert host_ui.glyph('settings', v.ACCENT, 20).getbbox()
        for key, record in db['models'].items():
            for finish in record['finishes']:
                for small, size in [(True, (144, 84)), (False, (840, 492))]:
                    assert v.device_image(key, finish, small).size == size
    finally:
        v.set_mode('dark')


def test_cosmetic_choices_do_not_move_when_an_endpoint_changes_identity(tmp_path):
    from windows.visuals import Preferences

    alice, other = 'host:' + 'a' * 64, 'host:' + 'b' * 64
    p = Preferences(tmp_path)
    assert p.mode == 'dark'
    p.set_mode('light')
    p.update(alice, label='  书房电脑   ', kind='laptop', finish='silver')
    saved = Preferences(tmp_path)
    assert saved.mode == 'light'
    assert saved.look(alice, 'pc') == ('laptop', 'silver')
    assert saved.label(alice) == '书房电脑'
    assert saved.label(other) == ''
    assert saved.look(other, 'mac') == ('mac', 'silver')
    p.update(alice, kind='', finish='')
    assert p.look(alice, 'tower')[0] == 'tower'
    assert p.label(alice) == '书房电脑'
    assert set(x.name for x in tmp_path.iterdir()) == {'handy-ui.json'}
    for key in ('', 'unknown', 'foo', '192.0.2.14', 'host:fake', 'local/..'):
        with pytest.raises(ValueError):
            p.update(key, label='bad')
    with pytest.raises(ValueError):
        p.update(alice, kind='../../sample')


def test_untrusted_or_corrupt_preferences_cannot_reference_paths(tmp_path):
    from windows.visuals import Preferences, device_image

    name = 'pc:' + '0' * 64
    file = tmp_path / 'handy-ui.json'
    file.write_text('[]')
    p = Preferences(tmp_path)
    assert p.mode == 'dark'
    file.write_text(
        json.dumps(dict(mode={}, devices={name: {'kind': [], 'label': ['bad'], 'finish': '../../'}}))
    )
    p = Preferences(tmp_path)
    assert p.mode == 'dark'
    assert p.label(name) == ''
    assert p.look(name, 'ipad')[0] == 'ipad'
    assert device_image('../../app', '../.').size == (840, 492)


def test_real_desktop_config_has_a_distinct_view_only_choice():
    from windows.pc_ui import desktop_options

    assert desktop_options(4096, True, False)['input'] is False
    assert desktop_options(4096, True, False)['adapt'] is False
    assert desktop_options(4096, True, True)['adapt'] is True
    assert desktop_options(4096, True, True)['rate_kbps'] == 4096


def test_combo_subtitle_never_prints_text_even_with_unicode_line_separator():
    from windows.workspace_pages import preview

    assert preview('text first\u2028key secret\u2029wait 10') == '文字'
    assert preview('按键 CTRL+S\r\n等待 100\n文字 内容') == 'CTRL+S   →   等待 100 ms   →   文字'
    assert preview('key invalid-value') == '无效组合'


def test_device_menu_is_bound_to_its_original_identity(monkeypatch):
    from unittest.mock import Mock
    from windows import devices_ui

    hub = devices_ui.Devices.__new__(devices_ui.Devices)
    hub.job = None
    hub.more_button = hub.note = Mock()
    hub.selected = Mock(return_value='192.0.2.15')
    hub.start = Mock()
    hub.known = {'192.0.2.15': 'a' * 64}
    actions = {}
    monkeypatch.setattr(devices_ui, 'menu_at', lambda button, choices: actions.update(choices))
    hub.more()
    hub.selected.return_value = '192.0.2.22'
    actions['仅显示']()
    hub.start.assert_not_called()
    hub.selected.return_value = '192.0.2.15'
    hub.known['192.0.2.15'] = 'b' * 64
    actions['显示与控制']()
    hub.start.assert_not_called()
    hub.more()
    actions['仅显示']()
    hub.start.assert_called_once_with('desktop', control=False)


def _incoming(tmp_path, monkeypatch):
    from windows import file_permissions, file_grants, pc_pairing

    monkeypatch.setattr(file_permissions, 'host_fingerprint', lambda _: b'test')
    runtime = file_grants.RememberedGrants(tmp_path)
    runtime.file_grants = runtime
    keys = ['1' * 64, '2' * 64]
    pc_pairing.write_map(runtime.pc_pairs.path, {key: dict(name='同名电脑', clipboard=True) for key in keys})
    return runtime, keys


def test_scopes_are_identity_bound_and_never_resurrect(tmp_path, monkeypatch):
    from windows.access_page import records, change_scope, change_access
    from windows import file_grants

    runtime, keys = _incoming(tmp_path, monkeypatch)
    first, second = records(runtime)
    assert first.key == 'pc:' + keys[0] and second.key == 'pc:' + keys[1]
    change_scope(runtime, first, 'read')
    first, second = records(runtime)
    assert first.scope == 'read' and second.scope == 'folder'
    change_scope(runtime, first, 'write')
    with pytest.raises(PermissionError):
        change_scope(runtime, first, 'folder')
    first, second = records(runtime)
    assert first.scope == 'write'
    change_access(runtime, first, 'files', False)
    first, second = records(runtime)
    assert first.scope == 'off' and not first.access.clipboard and second.access.clipboard
    with pytest.raises(PermissionError):
        change_scope(runtime, first, 'write')
    change_access(runtime, first, 'files', True)
    assert records(runtime)[0].scope == 'folder'
    assert not file_grants.RememberedGrants(tmp_path).entries()


def test_review_snapshot_expires_on_repair_and_last_permission_is_protected(tmp_path, monkeypatch):
    from windows.access_page import records, change_scope, change_access
    from windows import pc_pairing

    runtime, keys = _incoming(tmp_path, monkeypatch)
    first = records(runtime)[0]
    runtime.pc_pairs.remove(keys[0])
    pc_pairing.write_map(runtime.pc_pairs.path, {keys[0]: dict(name='同名电脑', clipboard=True)})
    with pytest.raises(PermissionError):
        change_scope(runtime, first, 'read')
    with pytest.raises(PermissionError):
        change_access(runtime, first, 'control', False)
    for perm in ['control', 'files']:
        change_access(runtime, records(runtime)[0], perm, False)
    with pytest.raises(ValueError):
        change_access(runtime, records(runtime)[0], 'view', False)
    with pytest.raises(ValueError):
        change_access(runtime, records(runtime)[0], 'clipboard', True)
    assert records(runtime)[0].access == pc_pairing.Access()
    assert not runtime.entries()
