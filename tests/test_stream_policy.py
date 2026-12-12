import pytest

from windows.host_core import config_text
from windows.host_runtime import HostRuntime


def test_desktop_mode_only_changes_idle_duplicate_floor(tmp_path):
    office = config_text(tmp_path, stream_mode='desktop')
    realtime = config_text(tmp_path, stream_mode='realtime')
    assert office == realtime.replace('minimum_fps_target = 0\n', 'minimum_fps_target = 1\n')
    assert 'minimum_fps_target = 1\n' in office
    assert all(name not in office for name in ('max_bitrate', 'nv_rc', 'min_fps_factor'))


@pytest.mark.parametrize('mode', ['desktop', 'realtime'])
def test_mode_prepares_without_rewriting_authorization(tmp_path, mode):
    data = tmp_path/'data'; data.mkdir()
    state = data/'paired-state.json'; state.write_text('{"keep":"device"}')
    runtime = HostRuntime(tmp_path/'sunshine.exe', data, stream_mode=mode)
    runtime.prepare()
    assert 'minimum_fps_target = ' + ('1' if mode=='desktop' else '0') in runtime.config.read_text()
    assert state.read_text() == '{"keep":"device"}'


def test_policy_persists_and_runtime_can_override_without_changing_saved_choice(tmp_path):
    from windows.stream_policy import load_stream_mode, save_stream_mode
    assert load_stream_mode(tmp_path) == 'desktop'
    save_stream_mode(tmp_path, 'realtime')
    assert load_stream_mode(tmp_path) == 'realtime'
    assert HostRuntime(tmp_path/'sunshine.exe', tmp_path).stream_mode == 'realtime'
    assert HostRuntime(tmp_path/'sunshine.exe', tmp_path, stream_mode='desktop').stream_mode == 'desktop'
    assert load_stream_mode(tmp_path) == 'realtime'


def test_failed_save_preserves_previous_policy(tmp_path, monkeypatch):
    from windows.stream_policy import load_stream_mode, save_stream_mode
    save_stream_mode(tmp_path, 'realtime')
    def fail(*args): raise PermissionError('locked')
    monkeypatch.setattr('windows.stream_policy.os.replace', fail)
    with pytest.raises(PermissionError): save_stream_mode(tmp_path, 'desktop')
    assert load_stream_mode(tmp_path) == 'realtime'
    assert not list(tmp_path.glob('stream-policy-*.tmp'))


@pytest.mark.parametrize('mode', [None, True, 'unknown', '1\nnv_rc=cqp'])
def test_invalid_mode_never_writes_config(tmp_path, mode):
    with pytest.raises(ValueError): config_text(tmp_path, stream_mode=mode)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('contents', ['bad json', '[]', '{"mode":null}', '{"mode":"other"}'])
def test_corrupt_policy_falls_back_without_mutation(tmp_path, contents):
    from windows.stream_policy import load_stream_mode
    path = tmp_path/'stream-policy.json'; path.write_text(contents)
    assert load_stream_mode(tmp_path) == 'desktop'
    assert path.read_text() == contents


def test_ui_mode_change_never_reconfigures_or_restarts_live_receiver(tmp_path):
    from types import SimpleNamespace
    from windows.host import Companion
    from windows.stream_policy import load_stream_mode
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path, stream_mode='realtime')
    runtime.config.write_text('running configuration')
    process = runtime.process = SimpleNamespace(poll=lambda: None)
    messages = []
    ui = Companion.__new__(Companion)
    ui.closed = ui.closing = ui.working = False
    ui.runtime = runtime
    ui.saved_stream_mode = 'realtime'
    ui.desktop_mode = SimpleNamespace(get=lambda: True)
    ui.status = SimpleNamespace(set=messages.append)
    ui.background = lambda *a, **k: pytest.fail('Mode selection must never schedule a receiver restart')
    ui.change_stream_mode()
    ui.start()
    assert load_stream_mode(tmp_path) == 'desktop'
    assert runtime.stream_mode == 'realtime' and runtime.process is process
    assert runtime.config.read_text() == 'running configuration'
    assert '手动停止' in messages[-1]
