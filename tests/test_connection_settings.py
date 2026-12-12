import json

import pytest

from windows.host_core import load_connection_address, save_connection_address


def test_explicit_virtual_address_survives_restart_and_interface_order(tmp_path):
    save_connection_address(tmp_path, '100.88.1.2')
    assert load_connection_address(tmp_path, ['10.1.2.3', '100.88.1.2']) == '100.88.1.2'


def test_saved_address_survives_temporarily_missing_virtual_interface(tmp_path):
    save_connection_address(tmp_path, '100.88.1.2')
    assert load_connection_address(tmp_path, ['10.1.2.3']) == '100.88.1.2'


@pytest.mark.parametrize('contents', ['broken JSON', '[]', '{"host":null}', '{"host":"host/path"}'])
def test_damaged_or_invalid_preferences_fall_back_safely(tmp_path, contents):
    (tmp_path / 'connection.json').write_text(contents, encoding='utf-8')
    assert load_connection_address(tmp_path, ['10.1.2.3']) == '10.1.2.3'


def test_invalid_new_address_does_not_replace_existing_preference(tmp_path):
    save_connection_address(tmp_path, '100.88.1.2')
    with pytest.raises(ValueError):
        save_connection_address(tmp_path, 'host\nupnp=enabled')
    assert json.loads((tmp_path / 'connection.json').read_text()) == {'host': '100.88.1.2'}


def test_failed_atomic_replace_preserves_previous_address_and_cleans_temp(tmp_path, monkeypatch):
    import windows.host_core as core
    save_connection_address(tmp_path, '100.88.1.2')

    def fail_replace(*args):
        raise PermissionError('simulated locked settings')

    monkeypatch.setattr(core.os, 'replace', fail_replace)
    with pytest.raises(PermissionError):
        save_connection_address(tmp_path, '100.88.1.3')
    assert json.loads((tmp_path / 'connection.json').read_text()) == {'host': '100.88.1.2'}
    assert list(tmp_path.glob('connection-*.tmp')) == []
