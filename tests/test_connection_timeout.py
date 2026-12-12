import pytest

from windows.host_core import config_text
from windows.host_runtime import HostRuntime


def test_timeout_experiment_changes_only_timeout(tmp_path):
    baseline = config_text(tmp_path)
    experiment = config_text(tmp_path, connection_timeout_ms=60000)
    assert experiment == baseline.replace('ping_timeout = 10000\n', 'ping_timeout = 60000\n')


def test_runtime_prepares_selected_timeout_without_rewriting_pairing(tmp_path):
    data = tmp_path/'data'; data.mkdir()
    state=data/'paired-state.json'; state.write_text('{"keep":"device"}')
    runtime=HostRuntime(tmp_path/'sunshine.exe', data, connection_timeout_ms=60000)
    runtime.prepare()
    assert 'ping_timeout = 60000\n' in runtime.config.read_text()
    assert state.read_text()=='{"keep":"device"}'


@pytest.mark.parametrize('value', [True, 0, -1, 999, 120001, '60000'])
def test_invalid_timeout_never_creates_configuration(tmp_path, value):
    with pytest.raises(ValueError):
        config_text(tmp_path, connection_timeout_ms=value)
    assert not list(tmp_path.iterdir())
