import sys
from types import SimpleNamespace

from windows.host_runtime import HostRuntime


def test_office_service_owned_start_stop_and_no_capture_during_setup(tmp_path, monkeypatch):
    events=[]
    class Receiver:
        def __init__(self,data): events.append(('create',data))
        def start(self): events.append('start')
        def stop(self): events.append('stop')
    monkeypatch.setitem(sys.modules,'windows.office_server',SimpleNamespace(OfficeReceiver=Receiver))
    runtime=HostRuntime(tmp_path/'sunshine.exe',tmp_path)
    runtime._start_office(); runtime._start_office()
    assert events==[('create',runtime.data),'start']
    runtime.stop(); runtime.stop()
    assert events.count('stop')==1 and runtime.office is None


def test_failed_office_listener_does_not_stop_video_receiver(tmp_path, monkeypatch):
    events=[]
    class Receiver:
        def __init__(self,data): pass
        def start(self): raise OSError('occupied')
        def stop(self): events.append('partial-cleanup')
    monkeypatch.setitem(sys.modules,'windows.office_server',SimpleNamespace(OfficeReceiver=Receiver))
    runtime=HostRuntime(tmp_path/'sunshine.exe',tmp_path)
    process=runtime.process=SimpleNamespace(poll=lambda:None)
    runtime._start_office()
    assert runtime.process is process and runtime.office is None
    assert 'occupied' in runtime.office_error and events==['partial-cleanup']


def test_office_cleanup_failure_does_not_skip_other_owned_resources(tmp_path):
    events=[]
    class Receiver:
        def stop(self): raise OSError('test shutdown failure')
    runtime=HostRuntime(tmp_path/'sunshine.exe',tmp_path)
    runtime.office=Receiver()
    runtime.diagnostics=SimpleNamespace(stop=lambda:events.append('diagnostics'))
    runtime.process=SimpleNamespace(poll=lambda:None,terminate=lambda:events.append('terminate'),
                                    wait=lambda timeout:events.append('wait'))
    runtime.stop()
    assert events==['diagnostics','terminate','wait']
    assert runtime.office is runtime.diagnostics is runtime.process is None
