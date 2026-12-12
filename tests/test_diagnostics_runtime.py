from types import SimpleNamespace
import sys

from windows.host_runtime import HostRuntime


def test_diagnostics_start_is_scoped_and_idempotent(tmp_path, monkeypatch):
    events = []
    class Receiver:
        def __init__(self, data): events.append(('create', data))
        def start(self): events.append('start')
        def stop(self): events.append('stop')
    monkeypatch.setitem(sys.modules, 'windows.diagnostics', SimpleNamespace(DiagnosticReceiver=Receiver))
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path/'data')
    runtime._start_diagnostics()
    runtime._start_diagnostics()
    assert events == [('create', runtime.data), 'start']
    runtime.stop()
    runtime.stop()
    assert events.count('stop') == 1 and runtime.diagnostics is None


def test_diagnostics_failure_is_visible_without_stopping_stream(tmp_path, monkeypatch):
    events = []
    class Receiver:
        def __init__(self, data): pass
        def start(self): raise OSError('port occupied')
        def stop(self): events.append('diagnostics-stop')
    monkeypatch.setitem(sys.modules, 'windows.diagnostics', SimpleNamespace(DiagnosticReceiver=Receiver))
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path/'data')
    owned_process = SimpleNamespace(poll=lambda: None)
    runtime.process = owned_process
    runtime._start_diagnostics()
    assert runtime.process is owned_process
    assert runtime.diagnostics is None
    assert 'port occupied' in runtime.diagnostics_error
    assert events == ['diagnostics-stop']


def test_diagnostics_stop_failure_does_not_skip_owned_process_cleanup(tmp_path):
    events = []
    class Receiver:
        def stop(self): raise OSError('log shutdown failed')
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path/'data')
    runtime.diagnostics = Receiver()
    runtime.process = SimpleNamespace(poll=lambda: None, terminate=lambda: events.append('terminate'),
                                      wait=lambda timeout: events.append('wait'))
    runtime.stop()
    assert events == ['terminate', 'wait']
    assert runtime.process is None and runtime.diagnostics is None
