"""V2 session roles/config use fake capture, display and input exclusively."""
import time
import struct
import pytest
from tests.test_office_server import service, send, receive, until


class FakeDisplay:
    def __init__(self): self.calls=[]; self.closed=False
    async def configure(self,width,height,enabled=True):
        self.calls.append((width,height,enabled))
        return {'width':80,'height':80,'adapted':bool(enabled),'reason':'adapted' if enabled else 'disabled'}
    async def close(self): self.closed=True


def config(**extra):
    return dict({'type':'config','width':80,'height':80,'display':False,'adapt':True,'video':False},**extra)


def setup_display(receiver):
    displays=[]
    def factory(data):
        result=FakeDisplay(); displays.append(result); return result
    receiver.display_factory=factory
    return displays


def test_v2_input_only_no_capture_then_display_and_back_restores_without_reconnect(service):
    receiver,connect,auth,captures,inputs,_,_=service
    displays=setup_display(receiver)
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v2'}); send(sock,config())
        assert until(sock,'ready')['codec']=='adaptive-v2'
        assert not until(sock,'state')['display']
        assert captures==[]
        send(sock,{'type':'move_abs','x':10,'y':20})
        send(sock,{'type':'button','button':1,'down':True})
        deadline=time.monotonic()+1
        while len(inputs[0].events)<2 and time.monotonic()<deadline: time.sleep(.01)
        assert inputs[0].events[:2]==[{'type':'move_abs','x':10,'y':20},{'type':'button','button':1,'down':True}]
        send(sock,config(display=True))
        assert until(sock,'state')['display']
        kind,payload=receive(sock)
        assert kind in (b'F',b'V')
        send(sock,{'type':'ack','sequence':struct.unpack_from('!I',payload,2)[0]})
        # Complete the stable PNG refinement first: the encoder must otherwise
        # have no reason to resend this unchanged image on a later role switch.
        while True:
            kind,payload=receive(sock)
            if kind==b'F':
                send(sock,{'type':'ack','sequence':struct.unpack_from('!I',payload,2)[0]})
                break
            if kind==b'J' and payload['type']=='ping': send(sock,{'type':'pong'})
        send(sock,config(display=False))
        assert not until(sock,'state')['display']
        assert captures and captures[0].closed
        assert displays[0].calls[-1]==(80,80,False)
        send(sock,config(display=True))
        assert until(sock,'state')['display']
        kind,payload=receive(sock)
        assert kind in (b'F',b'V'), 'Returning from input-only must refresh even unchanged pixels'
        send(sock,{'type':'stop'})
        assert inputs[0].released.wait(1)
    deadline=time.monotonic()+1
    while not displays[0].closed and time.monotonic()<deadline: time.sleep(.01)
    assert displays[0].closed


@pytest.mark.parametrize('bad',[
    {'type':'config','width':True,'height':80,'display':False,'adapt':True,'video':False},
    {'type':'config','width':4097,'height':80,'display':False,'adapt':True,'video':False},
    {'type':'config','width':80,'height':80,'display':False,'adapt':True,'video':False,'extra':1},
])
def test_bad_v2_config_never_opens_display_capture_or_input(service,bad):
    receiver,connect,auth,captures,inputs,_,_=service
    displays=setup_display(receiver)
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v2'}); send(sock,bad)
        assert until(sock,'error')['code']<0
    assert not displays and not captures and not inputs


def test_v1_cannot_invoke_absolute_input_without_v2_negotiation(service):
    _,connect,auth,_,inputs,_,_=service
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v1'}); until(sock,'ready'); receive(sock)
        send(sock,{'type':'move_abs','x':10,'y':20})
        assert until(sock,'error')['code']<0
        assert inputs[0].events==[]


def test_v2_input_only_revoke_still_closes_and_releases(service):
    receiver,connect,auth,captures,inputs,paired,_=service
    displays=setup_display(receiver)
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v2'}); send(sock,config())
        until(sock,'ready'); until(sock,'state')
        paired(False)
        assert until(sock,'error')['code']==-4
        assert inputs[0].released.wait(1)
    assert not captures
    deadline=time.monotonic()+1
    while not displays[0].closed and time.monotonic()<deadline: time.sleep(.01)
    assert displays[0].closed


def test_large_original_desktop_can_negotiate_before_supported_smaller_mode(service):
    receiver,connect,auth,_,inputs,_,_=service
    class LargeOriginal(FakeDisplay):
        async def configure(self,width,height,enabled=True):
            if not enabled: return {'width':7680,'height':4320,'adapted':False,'reason':'disabled'}
            return {'width':80,'height':80,'adapted':True,'reason':'adapted'}
    receiver.display_factory=lambda data:LargeOriginal()
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v2'});send(sock,config(display=True))
        initial=until(sock,'ready')
        assert initial['width']<=4096 and initial['height']<=4096
        assert initial['width']*initial['height']<=8847360
        actual=until(sock,'state')
        assert (actual['width'],actual['height'])==(80,80)
        receive(sock);send(sock,{'type':'stop'})
        assert inputs[0].released.wait(1)
