"""Synthetic display/session tests: never instantiate the native display backend."""
import asyncio
import base64
import importlib.util
import json
import struct
import threading
from pathlib import Path

import pytest


def mode(width, height, frequency=60, tag=''):
    return dict(width=width, height=height, frequency=frequency,
                raw=base64.b64encode((tag or f'{width},{height},{frequency}').encode()).decode())


class FakeDisplay:
    def __init__(self, modes=None):
        self.original = mode(2560, 1440, tag='complete-original-snapshot')
        self.value = self.original.copy()
        self.available = modes or [mode(1920, 1080), mode(1280, 720), mode(1080, 1920)]
        self.events = []
        self.rejected = set()
        self.fail_apply = False
        self.block = None
        self.started = threading.Event()

    def primary(self): return r'\\.\DISPLAY1'
    def current(self, device): return self.value.copy()
    def modes(self, device): return iter(self.available)
    def test(self, device, value):
        self.events.append(('test', value.copy(), threading.get_ident()))
        return value['raw'] not in self.rejected
    def apply(self, device, value):
        self.events.append(('apply', value.copy(), threading.get_ident()))
        if self.block is not None:
            self.started.set()
            self.block.wait(3)
        if self.fail_apply and value != self.original:
            self.value = value.copy()  # Even a partially applied failure is rolled back.
            return False
        self.value = value.copy()
        return True
    def start_watchdog(self, path):
        assert path.is_file()
        self.events.append(('helper', path))
        return object()


def make(tmp_path, backend=None):
    assert importlib.util.find_spec('windows.office_display') is not None, 'Display lease is missing'
    from windows.office_display import OfficeDisplayLease
    backend = backend or FakeDisplay()
    return OfficeDisplayLease(tmp_path, backend=backend), backend


def test_current_desktop_uses_real_ultrawide_dimensions_without_a_mode_change(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        original = mode(2560, 1080, 144)
        backend.value = original.copy()
        try:
            for _ in range(2):
                assert await lease.configure(1920, 1080, enabled=False) == dict(
                    width=2560, height=1080, adapted=False, reason='disabled')
                assert not backend.events
            assert (await lease.configure(1920, 1080, enabled=True))['adapted']
            assert (await lease.configure(1920, 1080, enabled=False))['width'] == 2560
            assert backend.value == original
            before = list(backend.events)
        finally:
            await lease.close()
        assert backend.events == before and backend.value == original
    asyncio.run(check())


def test_phone_rotation_keeps_landscape_1080_and_restores_exact_snapshot(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        result = await lease.configure(2400, 1350)
        assert result == dict(width=1920, height=1080, adapted=True, reason='adapted')
        assert backend.events[0][0] == 'test'
        assert next(e for e in backend.events if e[0] == 'helper')[1].exists()
        assert all(e[-1] != threading.get_ident() for e in backend.events if e[0] in ('test','apply'))
        before=len([e for e in backend.events if e[0]=='apply'])
        result=await lease.configure(1080,1920)
        assert (result['width'],result['height'])==(1920,1080)
        assert len([e for e in backend.events if e[0]=='apply'])==before
        await lease.close()
        assert backend.value == backend.original
        assert not list(tmp_path.rglob('*.json'))
    asyncio.run(check())


def test_disabled_restores_then_enabled_adapts_again(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        assert await lease.configure(1920,1080,enabled=False) == dict(
            width=2560,height=1440,adapted=False,reason='disabled')
        assert backend.value == backend.original
        await lease.configure(1080,1920)
        await lease.close()
        assert backend.value == backend.original
    asyncio.run(check())


def test_rejected_1080_mode_does_not_change_display(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        backend.rejected = {m['raw'] for m in backend.available}
        assert (await lease.configure(1000,1000))['reason'] == 'no_matching_mode'
        assert (await lease.configure(1920,1080))['reason'] == 'no_matching_mode'
        assert not [e for e in backend.events if e[0] in ('apply','helper')]
        await lease.close()
    asyncio.run(check())


def test_area_budget_60hz_and_axis_limits(tmp_path):
    async def check():
        available = [mode(3840,2160),mode(1920,1080,144),mode(1920,1080,60),
                     mode(5120,2880),mode(1280,720)]
        lease, backend = make(tmp_path, FakeDisplay(available))
        result = await lease.configure(3840,2160)
        assert (result['width'],result['height']) == (1920,1080)
        assert backend.value['frequency'] == 60
        await lease.close()
    asyncio.run(check())


@pytest.mark.parametrize('width,height,enabled', [(True,10,True),(0,10,True),(4097,10,True),
                                                 (4096,4096,True),(10,10,1)])
def test_invalid_request_never_calls_backend(tmp_path,width,height,enabled):
    async def check():
        lease, backend = make(tmp_path)
        with pytest.raises(ValueError): await lease.configure(width,height,enabled)
        assert backend.events == []
        await lease.close()
    asyncio.run(check())


def test_user_mode_change_is_never_overwritten(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        backend.value = mode(1600,900,75)
        count = len([e for e in backend.events if e[0]=='apply'])
        assert (await lease.configure(1080,1920))['reason'] == 'user_changed'
        await lease.close()
        assert backend.value == mode(1600,900,75)
        assert len([e for e in backend.events if e[0]=='apply']) == count
    asyncio.run(check())


def test_partial_apply_failure_restores_before_returning(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        backend.fail_apply = True
        assert (await lease.configure(1920,1080))['reason'] == 'display_failed'
        assert backend.value == backend.original
        await lease.close()
    asyncio.run(check())


def test_cancel_during_slow_apply_eventually_restores_without_blocking_loop(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        backend.block = threading.Event()
        task = asyncio.create_task(lease.configure(1920,1080))
        for _ in range(100):
            if backend.started.is_set(): break
            await asyncio.sleep(.005)
        assert backend.started.is_set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        backend.block.set()
        await asyncio.wait_for(lease.close(),2)
        assert backend.value == backend.original
    asyncio.run(check())


def test_watchdog_process_exit_restores_only_owned_applied_mode(tmp_path):
    async def arrange():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        return lease,backend,next(e[1] for e in backend.events if e[0]=='helper')
    lease, backend, path = asyncio.run(arrange())
    from windows.office_display import run_watchdog
    calls = []
    def wait_owner(owner, marker): calls.append((owner,marker)); return True
    assert run_watchdog(path,backend=backend,wait_owner=wait_owner) == 0
    assert calls and backend.value == backend.original
    asyncio.run(lease.close())


def test_watchdog_does_not_restore_manual_user_change(tmp_path):
    async def arrange():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        return lease,backend,next(e[1] for e in backend.events if e[0]=='helper')
    lease, backend, path = asyncio.run(arrange())
    from windows.office_display import run_watchdog
    backend.value = mode(1600,900)
    assert run_watchdog(path,backend=backend,wait_owner=lambda owner,marker: True)==0
    assert backend.value == mode(1600,900)
    asyncio.run(lease.close())


def test_watchdog_rejects_malformed_or_foreign_snapshot_without_display_calls(tmp_path):
    from windows.office_display import run_watchdog
    backend = FakeDisplay()
    path = tmp_path/'arbitrary.json'
    path.write_text(json.dumps({'owner':-1,'original':{'code':'anything'}}))
    assert run_watchdog(path,backend=backend,wait_owner=lambda *args: True) != 0
    assert backend.events == []


def test_crash_after_mode_refresh_snapshot_before_apply_restores_previous_owned_mode(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        original_apply = backend.apply
        def crash_before_apply(device,value):
            if value['frequency']==75:
                from windows.office_display import run_watchdog
                path = next(e[1] for e in backend.events if e[0]=='helper')
                assert run_watchdog(path,backend=backend,wait_owner=lambda *args: True)==0
                assert backend.value == backend.original
                return False
            return original_apply(device,value)
        backend.apply = crash_before_apply
        backend.available=[mode(1920,1080,75)]
        await lease.configure(1080,1920)
        await lease.close()
        assert backend.value == backend.original
    asyncio.run(check())


def test_failed_mode_refresh_snapshot_write_still_restores_prior_mode(tmp_path,monkeypatch):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        from windows import office_display
        def fail_write(*args): raise OSError('private path must not reach logs')
        monkeypatch.setattr(office_display,'_atomic',fail_write)
        backend.available=[mode(1920,1080,75)]
        assert (await lease.configure(1080,1920))['reason']=='display_failed'
        assert backend.value == backend.original
        await lease.close()
    asyncio.run(check())


def test_restore_success_claim_is_verified_and_recovery_record_retained(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        path = next(e[1] for e in backend.events if e[0]=='helper')
        def lie(device,value): return True
        real_apply = backend.apply
        backend.apply = lie
        await lease.close()
        assert path.is_file()
        assert not path.with_suffix('.lease').exists()
        backend.apply = real_apply
        from windows.office_display import run_watchdog
        assert run_watchdog(path,backend=backend,wait_owner=lambda *args: True)==0
        assert backend.value == backend.original
    asyncio.run(check())


def test_helper_start_failure_keeps_original_display_and_cleans_snapshot(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        def fail_start(path): raise OSError('helper launch failed')
        backend.start_watchdog = fail_start
        assert (await lease.configure(1920,1080))['reason']=='display_failed'
        assert backend.value == backend.original
        assert not list(tmp_path.rglob('*.json'))
        await lease.close()
    asyncio.run(check())


def test_failed_restore_on_disable_reports_failure_and_preserves_recovery(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        apply = backend.apply
        backend.apply = lambda device,value: False
        assert (await lease.configure(1920,1080,False))['reason']=='display_failed'
        backend.apply = apply
        await lease.close()
        assert backend.value == backend.original
    asyncio.run(check())


def test_snapshot_foreign_user_and_file_owner_are_rejected(tmp_path,monkeypatch):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        path = next(e[1] for e in backend.events if e[0]=='helper')
        from windows import office_display
        monkeypatch.setattr(office_display,'_file_user_identity',lambda path:'foreign-user')
        assert office_display.run_watchdog(path,backend=backend,wait_owner=lambda *args: True)==1
        assert backend.value != backend.original
        await lease.close()
    asyncio.run(check())


@pytest.mark.parametrize('watchdog',[False,True])
def test_user_returning_to_previous_mode_after_refresh_is_preserved(tmp_path,watchdog):
    async def check():
        lease, backend = make(tmp_path)
        await lease.configure(1920,1080)
        previous = backend.value.copy()
        backend.available=[mode(1920,1080,75)]
        await lease.configure(1080,1920)
        path = next(e[1] for e in backend.events if e[0]=='helper')
        backend.value = previous
        if watchdog:
            from windows.office_display import run_watchdog
            assert run_watchdog(path,backend=backend,wait_owner=lambda *args: True)==0
        await lease.close()
        assert backend.value == previous
    asyncio.run(check())


def test_native_bridge_with_fake_functions_preserves_full_devmode_and_temporary_flags():
    """Build native buffers; no DLLs or real Enum/CDS calls are involved."""
    from windows.office_display import NativeDisplay
    calls = []
    class API:
        def EnumDisplayDevicesW(self,parent,index,pointer,flags):
            calls.append(('devices',index))
            if index: return 0
            pointer._obj.name = r'\\.\DISPLAY1'
            pointer._obj.flags = 1|4
            return 1
        def EnumDisplaySettingsExW(self,device,index,buffer,flags):
            calls.append(('enum',index,flags))
            assert struct.unpack_from('<HH',buffer,68)==(220,65535)
            if index not in (0,0xffffffff): return 0
            struct.pack_into('<HH',buffer,68,220,3)
            struct.pack_into('<II',buffer,172,1920,1080)
            struct.pack_into('<I',buffer,184,60)
            buffer[220:223] = b'xyz'
            return 1
        def ChangeDisplaySettingsExW(self,device,buffer,window,flags,extra):
            calls.append(('change',flags,bytes(buffer)))
            return 0
    backend = NativeDisplay.__new__(NativeDisplay)
    backend.user = API()
    device = backend.primary()
    current = backend.current(device)
    assert base64.b64decode(current['raw'])[-3:]==b'xyz'
    assert list(backend.modes(device))==[current]
    assert backend.test(device,current)
    assert backend.apply(device,current)
    assert [call[1] for call in calls if call[0]=='change']==[2,0]
    assert all(call[2]==4 for call in calls if call[0]=='enum')


def test_real_wait_logic_checks_pid_reuse_and_session_lease_removal_with_fake_clock(tmp_path,monkeypatch):
    from windows import office_display
    marker = tmp_path/'marker'
    marker.touch()
    owner = dict(pid=123,stamp='1',user='fake')
    monkeypatch.setattr(office_display,'_owner_stamp',lambda pid:'2')
    assert office_display._wait_owner(owner,marker)
    assert marker.exists()
    monkeypatch.setattr(office_display,'_owner_stamp',lambda pid:'1')
    monkeypatch.setattr(office_display.time,'sleep',lambda duration: marker.unlink())
    assert office_display._wait_owner(owner,marker)
    assert not marker.exists()


def test_advertisement_enumeration_is_bounded(tmp_path):
    async def check():
        lease, backend = make(tmp_path)
        yielded = []
        def endless(device):
            while True:
                yielded.append(1)
                yield mode(1000,500)
        backend.modes = endless
        assert (await lease.configure(1000,1000))['reason']=='no_matching_mode'
        assert len(yielded)<=2049
        await lease.close()
    asyncio.run(check())


def native_mode(width,height,orientation=0):
    raw=bytearray(224)
    struct.pack_into('<HH',raw,68,220,4)
    struct.pack_into('<I',raw,72,0x400000)
    struct.pack_into('<I',raw,84,orientation)
    struct.pack_into('<II',raw,172,width,height)
    struct.pack_into('<I',raw,184,60)
    raw[220:]=b'priv'
    return dict(width=width,height=height,frequency=60,raw=base64.b64encode(raw).decode())


@pytest.mark.parametrize('phone_size',[(900,1800),(1080,2400),(2400,1080),(4096,2160)])
def test_portrait_phone_always_requests_exact_landscape_1080_without_rotation(tmp_path,phone_size):
    async def check():
        backend=FakeDisplay()
        backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        lease,_=make(tmp_path,backend)
        result=await lease.configure(*phone_size)
        assert result==dict(width=1920,height=1080,adapted=True,reason='exact_mode')
        tested=next(e[1] for e in backend.events if e[0]=='test')
        raw=base64.b64decode(tested['raw'])
        assert raw[220:]==b'priv'
        assert struct.unpack_from('<I',raw,72)[0]&0x180080==0x180080
        assert struct.unpack_from('<I',raw,84)[0]==0
        assert backend.events[0][0]=='test'
        await lease.close()
        assert backend.value==backend.original
    asyncio.run(check())


def test_rejected_custom_uses_advertised_exact_1080_not_phone_ratio(tmp_path):
    async def check():
        backend=FakeDisplay([mode(1920,1080),mode(1280,720),mode(900,1600)])
        backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        original_test=backend.test
        backend.test=lambda device,value: original_test(device,value) and len(base64.b64decode(value['raw']))<220
        lease,_=make(tmp_path,backend)
        result=await lease.configure(900,2000)
        assert (result['width'],result['height'],result['reason'])==(1920,1080,'adapted')
        await lease.close();assert backend.value==backend.original
    asyncio.run(check())


def test_exact_rejected_without_better_mode_is_explicit_and_never_applies(tmp_path):
    async def check():
        backend=FakeDisplay([mode(1440,900)])
        backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        backend.test=lambda device,value: len(base64.b64decode(value['raw']))<220
        lease,_=make(tmp_path,backend)
        assert (await lease.configure(2000,900))['reason']=='exact_rejected'
        assert not [e for e in backend.events if e[0] in ('apply','helper')]
        await lease.close()
    asyncio.run(check())


def test_rejected_1080_does_not_substitute_portrait_or_lower_pixel_modes(tmp_path):
    async def check():
        backend=FakeDisplay([mode(1080,1920),mode(1280,720),mode(1600,900)])
        backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        backend.test=lambda device,value: len(base64.b64decode(value['raw']))<220
        lease,_=make(tmp_path,backend)
        result=await lease.configure(1000,1800)
        assert result['reason']=='exact_rejected'
        assert (result['width'],result['height'])==(1440,900)
        assert not [e for e in backend.events if e[0] in ('apply','helper')]
        await lease.close()
    asyncio.run(check())


def test_existing_rotated_mode_is_normalized_only_for_session_and_restored(tmp_path):
    async def check():
        backend=FakeDisplay()
        backend.original=native_mode(1080,1920,orientation=1);backend.value=backend.original.copy()
        lease,_=make(tmp_path,backend)
        result=await lease.configure(1080,2400)
        assert (result['width'],result['height'])==(1920,1080)
        assert struct.unpack_from('<I',base64.b64decode(backend.value['raw']),84)[0]==0
        await lease.close();assert backend.value==backend.original
    asyncio.run(check())


def test_advertised_rotated_1080_mode_is_never_selected(tmp_path):
    async def check():
        rotated=native_mode(1920,1080,orientation=1)
        backend=FakeDisplay([rotated,mode(1280,720)])
        backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        backend.test=lambda device,value:value==rotated
        lease,_=make(tmp_path,backend)
        assert (await lease.configure(1080,2400))['reason']=='exact_rejected'
        assert not [e for e in backend.events if e[0] in ('apply','helper')]
        await lease.close()
    asyncio.run(check())


def test_already_1080_skips_test_enumeration_apply_and_watchdog(tmp_path):
    async def check():
        backend=FakeDisplay();backend.original=native_mode(1920,1080);backend.value=backend.original.copy()
        def forbidden(*args):raise AssertionError('No redundant mode work at 1080p')
        backend.test=backend.modes=backend.apply=backend.start_watchdog=forbidden
        lease,_=make(tmp_path,backend)
        assert await lease.configure(1920,1080)==dict(width=1920,height=1080,adapted=False,reason='unchanged')
        await lease.close();assert backend.value==backend.original
    asyncio.run(check())


def test_accepted_exact_mode_does_not_enumerate_driver_modes(tmp_path):
    async def check():
        backend=FakeDisplay();backend.original=native_mode(1440,900);backend.value=backend.original.copy()
        def forbidden(*args):raise AssertionError('Accepted exact mode needs no enumeration')
        backend.modes=forbidden
        lease,_=make(tmp_path,backend)
        assert (await lease.configure(1920,1080))['reason']=='exact_mode'
        await lease.close();assert backend.value==backend.original
    asyncio.run(check())
