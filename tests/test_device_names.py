"""Names are cosmetic, authenticated and versioned separately from permissions."""
import concurrent.futures
import os

import pytest

from windows import device_names as names


def test_local_name_is_authoritative_persistent_and_uses_compare_and_set(tmp_path):
    assert names.local(tmp_path) == names.Profile('', 0)
    saved = names.rename_local(tmp_path, ' 书房的 Mac  ', 0)
    assert saved == names.Profile('书房的 Mac', 1)
    assert names.local(tmp_path) == saved
    assert names.label(tmp_path, 'local') == saved.name
    assert names.rename_local(tmp_path, saved.name, 1) == saved
    stale = names.rename_local(tmp_path, '旧手机', 0)
    assert stale.status == 'conflict' and stale.name == saved.name and stale.revision == 1
    assert names.rename_local(tmp_path, '新电脑', saved.revision) == names.Profile('新电脑', 2)
    assert names.label(tmp_path, 'local') == '新电脑'


@pytest.mark.parametrize('value', [
    '', '  ', 1, True, [], 'a\u200bb', '\u202eexe', 'a\x00', 'a\tb', 'x\ny',
    '\ud800', 'x\u2028a', 'x\u2029b', '🎬'*33, 'a'*33, '\u0301', '\ufe0f',
])
def test_validation(value):
    with pytest.raises(ValueError):
        names.normalize(value)


def test_use_unicode_scalars_and_nfc():
    assert names.normalize(' 🎬'*1 + 'Cafe\u0301') == '🎬Café'
    assert names.normalize('🎬'*32) == '🎬'*32


def test_different_controllers_rename_concurrently(tmp_path):
    def attempt(i):
        return names.rename_local(tmp_path, f'新设备 {i}', 0)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(8)))
    assert sum(r.status == 'ok' for r in outcomes) == 1
    assert {r.name for r in outcomes} == {names.local(tmp_path).name}


def test_names_for_list_do_not_include_invalid_or_unknown_addresses(tmp_path):
    names.rename_local(tmp_path, '工作室', 0)
    assert names.labels(tmp_path, ['local', 'pc:' + 'a'*64, '192.0.2.1', '']) == {
        'local': '工作室', 'pc:' + 'a'*64: '', '192.0.2.1': '', '': ''}
    for key in ('local', '', 'pc:xyz', 'host:192.0.2.1', '192.0.2.1'):
        with pytest.raises(ValueError):
            names.rename_peer(tmp_path, key, '新名称')
    with pytest.raises(PermissionError):
        names.rename_peer(tmp_path, 'pc:'+'b'*64, '新名称')


def test_refuse_links_and_avoid_a_false_success_on_corruption(tmp_path):
    names.rename_local(tmp_path, '新机', 0)
    path = tmp_path/names.FILE
    victim = tmp_path/'hold.txt'
    os.link(path, victim)
    with pytest.raises(OSError):
        names.rename_local(tmp_path, '错误目标', 1)
    assert names.label(tmp_path, 'local') == ''
    path.unlink()
    assert victim.is_file()
    path.write_bytes(b'not the profile store')
    with pytest.raises((ValueError, OSError)):
        names.rename_local(tmp_path, '不能重置旧版号', 0)
    assert path.read_bytes() == b'not the profile store'
