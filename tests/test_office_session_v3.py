"""Generated TLS identities and injected desktop fakes; no OS operations."""
import asyncio
import struct
import threading
import time

import pytest

from tests.test_office_server import service, send, receive, until, FakeCapture, FakeInput
from tests.test_office_session_v2 import FakeDisplay


def config(**kwargs):
    return dict(type='config',width=80,height=80,display=False,adapt=False,video=False,
                strategy='office',rate_kbps=1024,role='controller',**kwargs)


def configured(**kwargs):
    value = config(); value.update(kwargs); return value


def setup(receiver):
    displays, readonly = [], []
    def factory(data):
        item = FakeDisplay(); displays.append(item); return item
    def read_factory(data):
        item = FakeDisplay(); readonly.append(item); return item
    receiver.display_factory = factory
    receiver.readonly_display_factory = read_factory
    return displays, readonly


STATUS_FIELDS = {'type','status_codec','strategy','rate_kbps','width','height','fps','media_bytes',
                 'encode_ms','send_ms','reason','display_reason','role','peers','remote_cursor'}


def test_media_timing_separates_budget_wait_from_actual_drain(monkeypatch,tmp_path):
    import types
    import windows.office_server as module
    clock=[0.0]
    monkeypatch.setattr(module,'time',types.SimpleNamespace(
        monotonic=lambda:int(64*clock[0])/64, perf_counter=lambda:clock[0]))
    async def sleep(delay):clock[0]+=delay
    monkeypatch.setattr(module.asyncio,'sleep',sleep)
    class Budget:
        waiting=True
        def delay_for(self,size):
            self.waiting=not self.waiting
            return 0 if not self.waiting else 1.0
    class Writer:
        def write(self,block):pass
    receiver=module.OfficeReceiver(tmp_path)
    async def drain(*args):clock[0]+=.002
    monkeypatch.setattr(receiver,'_media_drain',drain)
    timing={'budget_wait':0.0,'drain':0.0}
    asyncio.run(receiver._write(Writer(),asyncio.Lock(),b'F',bytes(50000),budget=Budget(),timing=timing))
    assert timing['budget_wait']>=2
    assert 0<timing['drain']<.02


@pytest.mark.parametrize('early_ack', [False, True])
def test_startup_diagnostics_record_completed_mode_and_first_render_ack(service, monkeypatch, early_ack):
    receiver,connect,auth,captures,inputs,_,path=service
    displays,_=setup(receiver)
    if early_ack:
        # The receiver registers the sequence when the last bytes are queued.
        # Its control task can see the ACK before the media drain task resumes.
        drain, log = receiver._media_drain, receiver._log
        acknowledged = threading.Event()
        def record(message):
            log(message)
            if 'first_render_ack_ms=' in message:
                acknowledged.set()
        async def finish_after_ack(writer, deadline, typ, total, queued, started):
            await drain(writer, deadline, typ, total, queued, started)
            if total == queued and not acknowledged.is_set():
                until_ack = time.monotonic() + 1
                while not acknowledged.is_set() and time.monotonic() < until_ack:
                    await asyncio.sleep(.005)
                await asyncio.sleep(.03)
        monkeypatch.setattr(receiver, '_log', record)
        monkeypatch.setattr(receiver, '_media_drain', finish_after_ack)
    class CheckedCapture(FakeCapture):
        async def read(self):
            assert displays[0].calls[-1][2], 'Capture starts only after display configuration completes'
            return await super().read()
    receiver.capture_factory=CheckedCapture
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v3'});send(sock,configured(role='display',display=True,adapt=True,video=False))
        until(sock,'ready');until(sock,'state')
        while True:
            kind,payload=receive(sock)
            if kind in (b'F',b'V'):break
        send(sock,{'type':'ack','sequence':struct.unpack_from('!I',payload,2)[0]})
        fields = ('startup_display elapsed_ms=', 'startup_first_frame capture_ms=',
                  'budget_wait_ms=', 'sampling_fps=', 'first_render_ack_ms=')
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            text=(path/'office.log').read_text()
            if all(field in text for field in fields):break
            time.sleep(.01)
        assert 'startup_display elapsed_ms=' in text
        assert 'startup_first_frame capture_ms=' in text
        assert 'budget_wait_ms=' in text and 'sampling_fps=' in text
        assert 'first_render_ack_ms=' in text
        if early_ack:
            assert text.index('first_render_ack_ms=') < text.index('startup_first_frame capture_ms=')


def join(sock, auth, value=None):
    auth(sock, {'codec':'adaptive-v3'}); send(sock, value or config())
    assert until(sock,'ready')['codec'] == 'adaptive-v3'
    until(sock,'state')
    status = until(sock,'status')
    assert set(status) == STATUS_FIELDS
    return status


def test_controller_worker_completes_smooth_motion_between_network_packets(service):
    receiver, connect, auth, captures, _, _, _ = service
    setup(receiver)
    reached = threading.Event()

    class CursorTarget:
        point = (0, 0)

        def __init__(self):
            self.positions = []

        def cursor_position(self):
            return self.point

        def apply(self, event):
            if event['type'] == 'move_abs':
                self.point = event['x'], event['y']
                self.positions.append(self.point)
                if self.point == (70, 35):
                    reached.set()

        def release_all(self):
            pass

    target = CursorTarget()
    receiver.input_factory = lambda: target
    with connect() as sock:
        join(sock, auth)
        send(sock, dict(type='move_abs', x=70, y=35))
        assert reached.wait(1)
        assert len(target.positions)>1 and target.positions[0] != (70, 35)
        assert target.positions[-1] == (70, 35) and not captures


def test_controller_click_uses_host_cursor_instead_of_previous_phone_target(service):
    receiver, connect, auth, captures, _, _, _ = service
    setup(receiver)
    reached, done = threading.Event(), threading.Event()

    class CursorTarget(FakeInput):
        point = (0, 0)
        clicks = []

        def cursor_position(self):
            return self.point

        def apply(self, event):
            super().apply(event)
            if event['type'] == 'move_abs':
                self.point = event['x'], event['y']
                if self.point == (65, 35):
                    reached.set()
            elif event['type'] == 'button':
                self.clicks.append((event['button'], event['down'], self.point))
                if len(self.clicks) == 8:
                    done.set()

    target = CursorTarget()
    receiver.input_factory = lambda: target
    with connect() as sock:
        join(sock, auth)
        send(sock, dict(type='move_abs', x=65, y=35))
        assert reached.wait(2)
        target.point = (47, 28)
        expected = []
        for button in (1, 3, 1, 1):
            for down in (True, False):
                send(sock, dict(type='button', button=button, down=down))
                expected.append((button, down, (47, 28)))
        assert done.wait(2) and target.clicks == expected and not captures


def test_controllers_share_lazy_target_without_capture_encoder_or_display_lease(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    displays, readonly = setup(receiver)
    with connect() as a, connect() as b:
        assert not inputs
        assert join(a,auth)['status_codec'] == 'control'
        assert join(b,auth)['peers'] == 2
        assert len(inputs) == 1 and not displays and not captures
        send(a,{'type':'key','code':17,'down':True})
        send(b,{'type':'key','code':17,'down':True})
        time.sleep(.1)
        send(b,{'type':'stop'}); time.sleep(.15)
        assert inputs[0].events == [{'type':'key','code':17,'down':True}]
        send(a,{'type':'key','code':17,'down':False}); time.sleep(.1)
        assert inputs[0].events[-1] == {'type':'key','code':17,'down':False}
        assert not inputs[0].released.is_set()


def test_second_viewer_and_legacy_mixing_rejected_without_displacing_peers(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    displays, readonly = setup(receiver)
    with connect() as viewer, connect() as controller:
        join(viewer, auth, configured(role='display'))
        join(controller,auth)
        with connect() as denied:
            auth(denied,{'codec':'adaptive-v3'}); send(denied,configured(role='display'))
            assert until(denied,'error')['code'] == -3
        with connect() as legacy:
            auth(legacy,{'codec':'adaptive-v2'})
            send(legacy,{'type':'config','width':80,'height':80,'display':False,'adapt':False,'video':False})
            assert until(legacy,'error')['code'] == -3
        send(controller,{'type':'stop'}); time.sleep(.15)
        assert not displays[0].closed and not inputs[0].released.is_set()
        send(viewer, {'type':'pointer_button','x':10,'y':20,'button':1,'down':True})
        time.sleep(.1)
        assert inputs[0].events[-2:] == [{'type':'move_abs','x':10,'y':20},{'type':'button','button':1,'down':True}]


@pytest.mark.parametrize('changes',[
    {'role':'display'}, {'display':True}, {'adapt':True}, {'rate_kbps':True}, {'strategy':'bad'},
])
def test_controller_role_is_immutable_and_bad_configs_release_own_keys(service,changes):
    receiver, connect, auth, captures, inputs, _, _ = service
    setup(receiver)
    with connect() as sock:
        join(sock,auth)
        send(sock,{'type':'key','code':65,'down':True}); time.sleep(.05)
        send(sock,configured(**changes))
        assert until(sock,'error')['code'] < 0
        deadline=time.monotonic()+1
        while len(inputs[0].events)<2 and time.monotonic()<deadline: time.sleep(.01)
        assert inputs[0].events[-1] == {'type':'key','code':65,'down':False}
    assert not captures


def test_invalid_initial_v3_config_never_creates_any_desktop_target(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    displays, readonly = setup(receiver)
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v3'}); send(sock,configured(rate_kbps=999))
        assert until(sock,'error')['code'] < 0
    assert not captures and not inputs and not displays and not readonly


def test_v3_status_tracks_actual_media_payload_and_codec(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    setup(receiver)
    with connect() as sock:
        auth(sock,{'codec':'adaptive-v3'}); send(sock,configured(role='display',display=True,video=True))
        assert until(sock,'ready')['codec']=='adaptive-v3'
        until(sock,'state')
        kind, body = receive(sock)
        assert kind == b'V'
        status = until(sock,'status')
        assert status['status_codec']=='jpeg' and status['reason']=='first_frame'
        assert status['media_bytes']==len(body) and status['media_bytes']>0
        send(sock,{'type':'ack','sequence':struct.unpack_from('!I',body,2)[0]})
        kind, body = receive(sock)
        while kind == b'J': kind, body = receive(sock)
        assert kind == b'F'
        status = until(sock,'status')
        assert status['status_codec']=='png' and status['media_bytes']>len(body)
        send(sock,{'type':'stop'})


def test_v3_cursor_driver_and_busy_reason_follow_shared_pointer(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    setup(receiver)
    with connect() as viewer, connect() as controller:
        join(viewer,auth,configured(role='display'))
        join(controller,auth)
        send(controller,{'type':'pointer_wheel','x':5,'y':6,'vertical':120,'horizontal':0})
        # A peer-count status may already be queued before the pointer event.
        while not until(viewer,'status')['remote_cursor']:
            pass
        send(viewer,{'type':'pointer_button','x':10,'y':20,'button':1,'down':True})
        assert not until(viewer,'status')['remote_cursor']
        send(controller,{'type':'pointer_button','x':30,'y':40,'button':1,'down':True})
        while True:
            status=until(controller,'status')
            if status['reason']=='pointer_busy': break
        assert inputs[0].events[-2:] == [{'type':'move_abs','x':10,'y':20},{'type':'button','button':1,'down':True}]


def test_viewer_receives_controller_calibration_targets_without_display_mode_change(service):
    from windows.office_delta import HEADER

    receiver, connect, auth, _, _, _, _ = service
    displays, _ = setup(receiver)
    point = (12, 14)
    pressed, released = threading.Event(), threading.Event()

    class CursorCapture(FakeCapture):
        async def read(self):
            image, _ = await super().read()
            return image, (*point, True)

    class CursorInput(FakeInput):
        def apply(self, value):
            nonlocal point
            super().apply(value)
            if value['type'] == 'move_abs':
                point = value['x'], value['y']
            if value['type'] == 'button' and value['button'] == 1:
                (pressed if value['down'] else released).set()

    def wait_for_cursor(sock, target):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            kind, packet = receive(sock)
            if kind in (b'F', b'V'):
                send(sock, {'type':'ack', 'sequence':struct.unpack_from('!I', packet, 2)[0]})
            if kind == b'F':
                _, _, _, width, height, x, y, visible, _, _ = HEADER.unpack_from(packet)
                if (x, y) == target:
                    assert (width, height, visible) == (80, 80, 1)
                    return
            if kind == b'J' and packet['type'] == 'ping':
                send(sock, {'type':'pong'})
        pytest.fail(f'Viewer did not receive controller target {target}')

    receiver.capture_factory = CursorCapture
    receiver.input_factory = CursorInput
    with connect() as viewer:
        join(viewer,auth,configured(role='display',display=True,adapt=False))
        with connect() as controller:
            join(controller,auth)
            for x, y in ((40, 40), (0, 0), (79, 79)):
                send(controller, {'type':'pointer_wheel','x':x,'y':y,'vertical':0,'horizontal':0})
                wait_for_cursor(viewer, (x, y))
            send(controller, {'type':'pointer_button','x':30,'y':25,'button':1,'down':True})
            assert pressed.wait(1)
        assert released.wait(2), 'Controller disconnect must release the held button'
        wait_for_cursor(viewer, (30, 25))
        assert displays[0].calls and all(call == (80,80,False) for call in displays[0].calls)


def test_media_budget_is_shared_across_packets_and_does_not_charge_json(monkeypatch):
    import windows.office_server as module
    from windows.office_budget import MediaBudget
    now=[0.0]
    budget=MediaBudget(256,clock=lambda:now[0])
    waits=[]
    original=asyncio.sleep
    async def sleep(delay):
        waits.append(delay); now[0]+=delay; await original(0)
    monkeypatch.setattr(module.asyncio,'sleep',sleep)
    class Writer:
        def __init__(self): self.blocks=[]
        def write(self,block): self.blocks.append(bytes(block))
        async def drain(self): pass
    async def run():
        receiver=module.OfficeReceiver('.')
        writer=Writer(); lock=asyncio.Lock()
        await receiver._write(writer,lock,b'F',bytes(65536),budget=budget)
        assert not waits
        await receiver._write(writer,lock,b'J',{'type':'ping'},budget=budget)
        assert not waits
        await receiver._write(writer,lock,b'H',bytes(32000),budget=budget)
        assert sum(waits)==pytest.approx(1.0)
        assert max(map(len,writer.blocks))<=16384
    asyncio.run(run())


def test_media_budget_wait_cannot_extend_packet_deadline(monkeypatch,tmp_path):
    import windows.office_server as module
    monkeypatch.setattr(module,'FRAME_WRITE_TIMEOUT',.02)
    class Budget:
        def delay_for(self,size): return .1
    class Writer:
        def __init__(self): self.writes=[]
        def write(self,block): self.writes.append(block)
        async def drain(self): pass
    async def run():
        writer=Writer()
        with pytest.raises(module._StageFailure):
            await module.OfficeReceiver(tmp_path)._write(writer,asyncio.Lock(),b'V',bytes(100),budget=Budget())
        assert not writer.writes
    asyncio.run(run())


def test_controller_refreshes_readonly_geometry_after_viewer_disconnect(service):
    receiver, connect, auth, _, inputs, _, _ = service
    displays, readonly=setup(receiver)
    class Restored(FakeDisplay):
        async def configure(self,width,height,enabled=False):
            assert not enabled
            return dict(width=120,height=90,adapted=False,reason='disabled')
    receiver.readonly_display_factory=lambda data:Restored()
    with connect() as viewer, connect() as controller:
        join(viewer,auth,configured(role='display'))
        assert join(controller,auth)['width']==80
        send(viewer,{'type':'stop'})
        state=until(controller,'state')
        assert (state['width'],state['height'])==(120,90)
        assert displays[0].closed and not inputs[0].released.is_set()


def test_three_controllers_reserve_fourth_slot_for_display(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    setup(receiver)
    with connect() as one, connect() as two, connect() as three:
        join(one,auth); join(two,auth); assert join(three,auth)['peers']==3
        with connect() as fourth:
            auth(fourth,{'codec':'adaptive-v3'});send(fourth,config())
            assert until(fourth,'error')['code']==-3
        deadline=time.monotonic()+1
        while len(receiver._connections)>3 and time.monotonic()<deadline: time.sleep(.01)
        with connect() as viewer:
            assert join(viewer,auth,configured(role='display'))['peers']==4
        assert len(inputs)==1 and not captures


def test_encoder_worker_serializes_policy_and_encode_and_copies_diagnostics(monkeypatch):
    import windows.office_server as module
    entered, resume = threading.Event(), threading.Event()
    operations=[]
    diagnostic={'codec':'png','reason':'office'}
    class Encoder:
        def __init__(self,policy): pass
        def encode(self,*args):
            operations.append(('encode',threading.get_ident()))
            entered.set(); assert resume.wait(1)
            return []
        def configure_strategy(self,*args): operations.append(('strategy',threading.get_ident()))
        def configure_video(self,enabled,decode_failed=False):
            assert not enabled and decode_failed
            operations.append(('video_error',threading.get_ident()))
            diagnostic['reason']='video_decode_failed'
        def diagnostics(self): return diagnostic
    monkeypatch.setattr(module,'AdaptiveEncoder',Encoder)
    async def run():
        worker=module._EncoderWorker(adaptive=True)
        try:
            encoding=asyncio.create_task(worker.encode(None,None))
            while not entered.is_set(): await asyncio.sleep(.001)
            policy=asyncio.create_task(worker.configure_strategy('office',1024))
            failure=asyncio.create_task(worker.configure_video(False,decode_failed=True))
            await asyncio.sleep(.01); resume.set()
            await asyncio.gather(encoding,policy,failure)
            assert worker.last_snapshot == diagnostic
            diagnostic['reason']='sparse_motion'
            assert worker.last_snapshot['reason']=='video_decode_failed'
        finally:
            resume.set(); worker.close()
    asyncio.run(run())
    assert [name for name,_ in operations]==['encode','strategy','video_error']
    assert len({ident for _,ident in operations})==1 and operations[0][1]!=threading.get_ident()


def test_capture_resize_updates_viewer_status_and_controller_geometry_without_display_apply(service):
    from PIL import Image
    receiver, connect, auth, captures, inputs, _, _ = service
    displays, readonly=setup(receiver)
    resized=threading.Event()
    class ResizeCapture(FakeCapture):
        async def read(self):
            self.reads+=1
            size=(120,90) if resized.is_set() else (80,80)
            return Image.new('RGB',size,'#112244'),(0,0,False)
    def capture():
        item=ResizeCapture();captures.append(item);return item
    receiver.capture_factory=capture
    with connect() as viewer, connect() as controller:
        join(viewer,auth,configured(role='display',display=True,adapt=True))
        assert join(controller,auth)['width']==80
        calls=list(displays[0].calls)
        resized.set()
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            kind,body=receive(viewer)
            if kind in (b'F',b'V',b'H'):
                send(viewer,{'type':'ack','sequence':struct.unpack_from('!I',body,2)[0]})
            elif body['type']=='ping': send(viewer,{'type':'pong'})
            elif body['type']=='state':
                assert (body['width'],body['height'],body['reason'],body['adapted'])==(120,90,'user_changed',False)
                break
        else:
            pytest.fail('Capture resize was not announced in state')
        state=until(controller,'state')
        assert (state['width'],state['height'])==(120,90)
        status=until(viewer,'status')
        assert (status['width'],status['height'],status['display_reason'])==(120,90,'user_changed')
        assert displays[0].calls==calls and not displays[0].closed


@pytest.mark.parametrize("codec", ["adaptive-v3", "adaptive-v4"])
@pytest.mark.parametrize("pause", [True, False], ids=["pause-resume", "two-rate-edits"])
def test_coalesced_display_transitions_confirm_the_last_mode_once(service, monkeypatch, codec, pause):
    """A slow final write must not swallow the state needed to unlock the next frame."""
    from tests.test_pc_remote import wait_for

    receiver, connect, auth, captures, _, _, _ = service
    displays, readonly = setup(receiver)
    blocked, release = threading.Event(), threading.Event()
    changes = []
    original = receiver._media_drain

    async def hold_first_frame(writer, deadline, typ, total, queued, started):
        await original(writer, deadline, typ, total, queued, started)
        if total == queued and not blocked.is_set():
            blocked.set()
            while not release.is_set():
                await asyncio.sleep(.005)

    monkeypatch.setattr(receiver, "_media_drain", hold_first_frame)
    monkeypatch.setattr(receiver, "_log_config", lambda value: changes.append(value.copy()))
    config = configured(role="display", display=True)
    with connect() as screen:
        try:
            auth(screen, {"codec": codec})
            send(screen, dict(config, input=False) if codec.endswith("4") else config)
            assert until(screen, "ready")["codec"] == codec
            initial = until(screen, "state")
            kind, frame = receive(screen)
            assert kind in (b'F', b'V') and frame[1] & 2
            assert blocked.wait(2)
            display = (displays or readonly)[0]
            calls = display.calls.copy()
            count = len(changes)
            send(screen, dict(type="ack", sequence=struct.unpack_from("!I", frame, 2)[0]))
            send(screen, dict(config, display=not pause, rate_kbps=256))
            send(screen, dict(config, rate_kbps=2048))
            wait_for(lambda: len(changes) == count + 2)
        finally:
            release.set()
        states, images = [], []
        reports = 0
        end = time.monotonic() + 3
        while time.monotonic() < end:
            kind, packet = receive(screen)
            if kind == b'J':
                if packet['type'] == 'state':
                    states.append(packet)
                elif packet['type'] == 'status' and packet['rate_kbps'] == 2048:
                    # A status about the old frame may race the reconfiguration.
                    reports += 1
                    if images or reports > 1:
                        break
                elif packet['type'] == 'ping':
                    send(screen, {'type':'pong'})
            elif packet[1] & 2:
                images.append(packet)
                send(screen, dict(type="ack", sequence=struct.unpack_from("!I",packet,2)[0]))
        assert reports > 0
        assert states == ([initial] if pause else [])
        assert bool(images) == pause
        if pause:
            assert images[0][1] & 1
        assert display.calls == calls
