import json
import subprocess
import threading
from pathlib import Path

import pytest

from windows.host_runtime import HostRuntime


def test_prepare_creates_only_our_desktop_and_private_config(tmp_path):
    runtime = HostRuntime(tmp_path / 'Sunshine/sunshine.exe', tmp_path / 'our-data')
    runtime.prepare()
    apps = json.loads((tmp_path / 'our-data/apps.json').read_text(encoding='utf-8'))
    assert [app['name'] for app in apps['apps']] == ['Desktop']
    assert 'cmd' not in apps['apps'][0]
    assert 'lan_encryption_mode = 2' in runtime.config.read_text(encoding='utf-8')
    assert not (tmp_path / 'Sunshine/config').exists()


def test_prepare_preserves_existing_pairing_state(tmp_path):
    data = tmp_path / 'our-data'
    data.mkdir()
    state = data / 'state.json'
    state.write_text('{"paired":"keep-me"}', encoding='utf-8')
    runtime = HostRuntime(tmp_path / 'sunshine.exe', data)
    runtime.prepare()
    assert json.loads(state.read_text(encoding='utf-8')) == {'paired': 'keep-me'}


def test_stop_without_child_does_not_touch_any_process(tmp_path):
    runtime = HostRuntime(tmp_path / 'sunshine.exe', tmp_path / 'data')
    runtime.stop()
    assert runtime.process is None


def test_start_missing_binary_fails_without_side_effects(tmp_path):
    runtime = HostRuntime(tmp_path / 'missing.exe', tmp_path / 'data')
    with pytest.raises(FileNotFoundError):
        runtime.start()
    assert not (tmp_path / 'data').exists()


def test_start_queued_before_stop_cannot_start_after_stop_completed(tmp_path):
    executable = tmp_path / 'sunshine.exe'
    executable.write_bytes(b'test executable marker')
    runtime = HostRuntime(executable, tmp_path / 'data')
    token = runtime.reserve_start()
    runtime.stop()
    with pytest.raises(RuntimeError, match='启动已取消'):
        runtime.start(token)
    assert runtime.process is None and not runtime.data.exists()


def test_stop_waits_for_canceled_startup_worker_before_allowing_restart(tmp_path, monkeypatch):
    executable = tmp_path / 'sunshine.exe'
    executable.write_bytes(b'test executable marker')
    runtime = HostRuntime(executable, tmp_path / 'data')
    entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
    errors = []

    class Probe:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, value): pass
        def connect_ex(self, address): return 1

    def credentials(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return subprocess.CompletedProcess([], 0)

    def start():
        try: runtime.start()
        except RuntimeError as error: errors.append(str(error))

    monkeypatch.setattr('windows.host_runtime.socket.socket', Probe)
    monkeypatch.setattr('windows.host_runtime.subprocess.run', credentials)
    monkeypatch.setattr('windows.host_runtime.subprocess.Popen', lambda *a, **k: pytest.fail('Canceled startup spawned a host'))
    starter = threading.Thread(target=start)
    stopper = threading.Thread(target=lambda: (runtime.stop(), stopped.set()))
    starter.start()
    assert entered.wait(1)
    stopper.start()
    try:
        assert not stopped.wait(0.05), 'Stop must join the canceled lifecycle before reporting completion'
    finally:
        release.set()
        starter.join(2)
        stopper.join(2)
    assert stopped.is_set() and errors == ['启动已取消']
    assert runtime.process is None and runtime.client is None
