"""Opt-in tablet resolution negotiation. Only fake displays and TLS loopback."""
import asyncio
import base64
import struct

import pytest

from tests.test_office_display import FakeDisplay, make, mode, native_mode
from tests.test_office_server import service, send, until
from tests.test_office_session_v3 import configured
from windows.office_server import ProtocolError, _view_config


def tablet(**kwargs):
    value = configured(role='display', display=True, adapt=True, width=2360, height=1640,
                       display_target='viewport')
    return dict(value, **kwargs)


@pytest.mark.parametrize('width,height', [(2048,1536), (2360,1640), (2732,2048), (1640,2360)])
def test_requested_pixels_are_used_without_rotation_and_restored(tmp_path, width, height):
    async def run():
        backend = FakeDisplay()
        backend.original = native_mode(2560,1440)
        backend.value = backend.original.copy()
        lease,_ = make(tmp_path,backend)
        try:
            result = await lease.configure(width,height,match_viewport=True)
            assert result == dict(width=width,height=height,adapted=True,reason='exact_mode')
            assert struct.unpack_from('<I',base64.b64decode(backend.value['raw']),84)[0] == 0
            await lease.configure(width,height,match_viewport=True)
            assert [op[0] for op in backend.events] == ['test','helper','apply']
        finally:
            await lease.close()
        assert backend.value == backend.original
    asyncio.run(run())


def test_tablet_fallback_matches_aspect_and_refuses_rotated_or_stretched_modes(tmp_path):
    async def run():
        backend = FakeDisplay([native_mode(2048,1536,orientation=1),mode(1920,1080),
                               mode(1280,960),mode(1600,1200),mode(2048,1536)])
        backend.rejected.add(backend.available[-1]['raw'])
        lease,_ = make(tmp_path,backend)
        try:
            result = await lease.configure(2048,1536,match_viewport=True)
            assert result == dict(width=1600,height=1200,adapted=True,reason='nearest_mode')
            assert [op[1]['width'] for op in backend.events if op[0]=='test'] == [2048,1600]
            result = await lease.configure(1640,2360,match_viewport=True)
            assert result == dict(width=2560,height=1440,adapted=False,reason='no_matching_mode')
            assert backend.value == backend.original
        finally:
            await lease.close()
    asyncio.run(run())


@pytest.mark.parametrize('width,height,expected', [
    (2048,1536,(1280,960)), (2732,2048,(1280,960)), (2360,1640,(1280,960)),
    (2266,1488,(1680,1050)), (1640,2360,(2560,1080))
])
def test_tablet_fallback_on_ultrawide_host(tmp_path,width,height,expected):
    async def run():
        backend = FakeDisplay([mode(1920,1080),mode(1680,1050),mode(1440,900),
                               mode(1024,768),mode(1280,960),mode(800,600)])
        backend.original = mode(2560,1080,75)
        backend.value = backend.original.copy()
        lease,_ = make(tmp_path,backend)
        try:
            actual = await lease.configure(width,height,match_viewport=True)
            assert (actual['width'],actual['height']) == expected
        finally:
            await lease.close()
        assert backend.value==backend.original
    asyncio.run(run())


def test_near_ratio_must_improve_the_existing_desktop(tmp_path):
    async def run():
        backend = FakeDisplay([mode(1280,960)])
        backend.original = mode(1440,1000)
        backend.value = backend.original.copy()
        lease,_ = make(tmp_path,backend)
        try:
            actual = await lease.configure(2360,1640,match_viewport=True)
            assert actual['reason']=='no_matching_mode' and not backend.events
        finally:
            await lease.close()
    asyncio.run(run())


def test_tablet_advertised_exact_and_manual_override(tmp_path):
    async def run():
        backend = FakeDisplay([mode(1600,1200),mode(2048,1536)])
        lease,_ = make(tmp_path,backend)
        try:
            result = await lease.configure(2048,1536,match_viewport=True)
            assert result['reason']=='exact_mode'
            backend.value = mode(1440,900)
            assert (await lease.configure(2048,1536,match_viewport=True))['reason']=='user_changed'
        finally:
            await lease.close()
        assert backend.value==mode(1440,900)
    asyncio.run(run())


@pytest.mark.parametrize('invalid', [
    dict(role='controller',display=False,adapt=False),dict(adapt=False),dict(display=False),
    dict(display_target=True),dict(display_target='other'),dict(width=1),dict(width=4000,height=3000)
])
def test_only_explicit_valid_display_sessions_can_request_pixel_matching(invalid):
    with pytest.raises(ProtocolError):
        _view_config(tablet(**invalid),version3=True)
    with pytest.raises(ProtocolError):
        _view_config(tablet(),version3=False)


def test_v3_session_uses_real_negotiated_dimensions_in_state(service):
    receiver,connect,auth,*_ = service
    calls = []
    class Display:
        async def configure(self,width,height,enabled=True,*,match_viewport=False):
            calls.append((width,height,enabled,match_viewport))
            return dict(width=1600 if enabled else 1920,height=1200 if enabled else 1080,
                        reason='nearest_mode' if enabled else 'disabled',adapted=enabled)
        async def close(self): pass
    receiver.display_factory = lambda data: Display()
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v3'})
        send(sock,tablet(width=2048,height=1536))
        assert until(sock,'ready')['width']==1920
        state=until(sock,'state')
        assert (state['width'],state['height'],state['reason'])==(1600,1200,'nearest_mode')
        assert calls[:2]==[(2048,1536,False,False),(2048,1536,True,True)]
