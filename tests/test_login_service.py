"""SCM adapter tests use a fake lease, no Windows settings or real listeners."""
from types import SimpleNamespace
import threading

import pytest

from windows import login_service as mod
from windows.login_system import INSTALL, Installation


def test_only_machine_owned_guard_can_hold_the_boot_lease(monkeypatch, tmp_path):
    event=pytest.importorskip('win32event')
    sec=pytest.importorskip('win32security')
    cfg=harness(tmp_path)[0].config
    handle=SimpleNamespace(Close=lambda:None)
    seen=[]
    def opened(rights,inherit,name):
        seen.append((rights,inherit,name))
        return handle
    monkeypatch.setattr(event,'OpenEvent',opened)
    monkeypatch.setattr(event,'WaitForSingleObject',lambda *args:event.WAIT_OBJECT_0)
    def descriptor(h,kind,fields):
        assert h is handle and kind==sec.SE_KERNEL_OBJECT and fields==sec.OWNER_SECURITY_INFORMATION
        return SimpleNamespace(GetSecurityDescriptorOwner=lambda:sec.ConvertStringSidToSid(owner))
    monkeypatch.setattr(sec,'GetSecurityInfo',descriptor)
    from windows.login_system import guard_event
    for owner in ('S-1-5-11','S-1-5-32-544','S-1-5-19','S-1-5-18'):
        assert mod._event(cfg,'gate')==(owner=='S-1-5-18')
        assert guard_event(cfg,'ready')==(owner=='S-1-5-18')
    assert all(mask==0x120000 and not inherit and name.endswith(('.gate','.ready'))
               for mask,inherit,name in seen)
    assert not guard_event(cfg,'other')


def harness(tmp_path):
    state = SimpleNamespace(stopped=threading.Event(), permitted=True, owner=True,
                            config=Installation(tmp_path,'a'*64,'a'*32,'S-1-5-80-1-2-3-4-5',5900,INSTALL),
                            starts=0, stops=0, checks=0, clock=0)

    class Receiver:
        listening = True
        def __init__(self, data, pin, guard, opener):
            assert data == state.config.data and pin == state.config.pin
            state.gate = guard
            state.opener = opener

        def start(self):
            state.starts += 1
        def stop(self):
            state.stops += 1

    def wait(delay):
        state.clock += delay
        if state.clock >= .3:
            state.permitted = False
        assert state.clock < 4
        return state.stopped.is_set()

    def check(cfg):
        assert cfg == state.config
        state.checks += 1
        return state.owner

    def run():
        mod.run_sign_in(state.config, state.stopped, lambda: state.permitted, check=check, wait=wait,
                        receiver=Receiver, opener=lambda _: 'fake')
    return state, run


def test_start_only_for_empty_console_and_active_enrollment(tmp_path):
    s, run = harness(tmp_path)
    s.permitted = False
    run()
    assert not s.starts
    s.permitted, s.owner = True, False
    run()
    assert not s.starts
    s.owner = True
    s.stopped.set()
    run()
    assert not s.starts


def test_guard_loss_fences_channels_before_releasing_port(tmp_path):
    s, run = harness(tmp_path)
    run()
    assert s.starts == s.stops == 1
    assert not s.gate()
    with pytest.raises(PermissionError):
        s.opener()
    s.permitted = True
    assert not s.gate()  # No revival of the previous console on a bounce.


def test_provider_failure_must_close_socket_without_reading_frames(tmp_path):
    s, _ = harness(tmp_path)
    sock = SimpleNamespace(close=lambda: setattr(s, 'closed', True))

    def fail(*args):
        raise PermissionError()
    with pytest.raises(PermissionError):
        mod.open_console(s.config, port=lambda:5900, connect=lambda _:sock, key=fail)
    assert s.closed
    with pytest.raises(OSError):
        mod.open_console(s.config, port=lambda:5901, connect=lambda _:pytest.fail('wrong port'), key=fail)


def test_guard_stops_serving_on_explicit_stop_or_revocation(tmp_path):
    for name in ('owner','permitted','stop'):
        s, _ = harness(tmp_path)
        receiver = SimpleNamespace(listening=True)
        def cut():
            if name=='stop':
                s.stopped.set()
            else:
                setattr(s,name,False)
            assert not s.allowed()
        receiver.start = cut
        receiver.stop = lambda: setattr(s,'closed',True)
        def factory(data, pin, allowed, opener):
            s.allowed = allowed
            return receiver
        mod.run_sign_in(s.config,s.stopped,lambda:s.permitted,check=lambda _:s.owner,receiver=factory,
                        wait=lambda _:pytest.fail('expired guard slept'))
        assert s.closed
