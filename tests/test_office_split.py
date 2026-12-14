"""Split streams, with disposable local TLS keys, synthetic pixels and mocked input."""
from contextlib import closing
import struct
import threading
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
import pytest

from tests.test_office_server import service, b64, receive, send, until
from tests.test_office_session_v3 import setup, configured
from tests.test_pc_remote import wait_for


def authenticate(sock, root, codec, session=None, *, bind=True):
    hello = until(sock, 'hello')
    nonce = hello['nonce']
    key = serialization.load_der_private_key((root/'client.pk8').read_bytes(), password=None)
    plain = 'LRO1\n' + hello['host'] + '\n' + nonce
    fields = dict(type='auth', codec=codec, cert=b64((root/'client.der').read_bytes()))
    if session is not None:
        fields['session'] = session
        if bind:
            plain += '\ninput-v1\n' + session
    fields['signature'] = b64(key.sign(plain.encode('ascii'), padding.PKCS1v15(), hashes.SHA256()))
    send(sock, fields)
    return nonce


def open_screen(service, *, control=True, read_frame=True):
    host, connect, _, _, _, _, root = service
    setup(host)
    screen = connect()
    try:
        nonce = authenticate(screen, root, 'adaptive-v4')
        send(screen, configured(role='display', display=True, input=control))
        kind, reply = receive(screen)
        assert kind == b'J' and reply == dict(type='ready', codec='adaptive-v4', tile=64, fps_limit=60,
                                               width=80, height=80)
        if read_frame:
            until(screen, 'state')
            kind, frame = receive(screen)
            assert kind in (b'V', b'F') and frame[1] & 2
            send(screen, dict(type='ack', sequence=struct.unpack_from('!I', frame, 2)[0]))
        return screen, nonce
    except Exception:
        screen.close()
        raise


def input_socket(service, nonce, *, error=None, bind=True):
    _, connect, _, _, _, _, root = service
    side = connect()
    try:
        authenticate(side, root, 'input-v1', nonce, bind=bind)
        kind, value = receive(side)
        if error is None:
            assert (kind, value) == (b'J', {'type': 'input_ready'})
        else:
            assert kind == b'J' and value['type'] == 'error' and value['code'] == error
        return side
    except Exception:
        side.close()
        raise


def test_separate_tls_input_continues_during_media_stall_and_releases_on_loss(service, monkeypatch):
    import asyncio
    host, _, _, captures, inputs, *_ = service
    paused, resume = threading.Event(), threading.Event()
    original = host._media_drain

    async def block(writer, deadline, typ, total, queued, started):
        await original(writer, deadline, typ, total, queued, started)
        if total == queued:
            paused.set()
            while not resume.is_set():
                await asyncio.sleep(.005)

    monkeypatch.setattr(host, '_media_drain', block)
    screen, nonce = open_screen(service)
    with closing(screen):
        worker = host._split_sessions[nonce].worker
        assert paused.wait(1)
        with input_socket(service, nonce) as side:
            send(side, {'type':'key', 'code':0x11e, 'down':True})
            send(side, {'type':'text', 'text':'local fake'})
            wait_for(lambda: inputs and len(inputs[0].events) == 2)
            assert not resume.is_set() and len(captures) == 1
            assert len(host._collaborators) == 1
            assert nonce in host._mobile_sessions
            until(side, 'ping')
            send(side, {'type':'pong'})
        assert worker.finished.wait(2)
        wait_for(lambda: not host._collaborators and not host._mobile_sessions and not host._split_sessions)
    assert inputs[0].events[-1] == dict(type='key', code=0x11e, down=False)
    assert nonce.encode() not in (host.data/'office.log').read_bytes()


def test_view_only_has_no_input_or_paste_and_allows_distinct_controller(service):
    host, connect, auth, _, inputs, *_ = service
    screen, nonce = open_screen(service, control=False)
    with closing(screen):
        assert not inputs and not host._mobile_sessions and not host._split_sessions
        input_socket(service, nonce, error=-4).close()
        with connect() as separate:
            auth(separate, {'codec':'adaptive-v3'})
            send(separate, configured())
            until(separate, 'ready')
            until(separate, 'state')
            send(separate, dict(type='button', button=1, down=True))
            wait_for(lambda: inputs and len(inputs[0].events) == 1)
            send(screen, dict(type='button', button=3, down=True))
            assert until(screen, 'error')['code'] == -2
            assert len(inputs[0].events) == 1
            assert not inputs[0].released.is_set()


def test_side_signs_live_parent_and_cannot_be_attached_twice(service):
    host, _, _, _, inputs, *_ = service
    screen, nonce = open_screen(service)
    with closing(screen):
        worker = host._split_sessions[nonce].worker
        input_socket(service, nonce, bind=False, error=-2).close()
        input_socket(service, 'x'*43, error=-4).close()
        with input_socket(service, nonce) as side:
            input_socket(service, nonce, error=-4).close()
            send(side, dict(type='button', button=3, down=True))
            wait_for(lambda: inputs[0].events)
            screen.close()
            assert worker.finished.wait(2)
            wait_for(lambda: not host._split_sessions)
            assert inputs[0].events[-1] == dict(type='button', button=3, down=False)
    input_socket(service, nonce, error=-4).close()


@pytest.mark.parametrize('where,invalid', [
    ('screen', dict(type='text', text='never forwarded')),
    ('screen', configured(role='display', display=True, input=False)),
    ('input', dict(type='video_error')),
    ('input', dict(type='ack', sequence=1)),
    ('input', configured(role='display', display=True, input=True)),
])
def test_reject_control_on_screen_and_media_on_input(service, where, invalid):
    host, _, _, _, inputs, *_ = service
    screen, nonce = open_screen(service)
    with closing(screen), input_socket(service, nonce) as side:
        worker = host._split_sessions[nonce].worker
        sock = screen if where == 'screen' else side
        send(sock, invalid)
        assert until(sock, 'error')['code'] < 0
        wait_for(lambda: not host._collaborators and not host._split_sessions)
        assert worker.finished.is_set() and not inputs[0].events


def test_split_sessions_are_revoked_and_unbound_on_timeout(service, monkeypatch):
    import windows.office_server as server
    monkeypatch.setattr(server, 'SPLIT_JOIN_TIMEOUT', .3)
    host, _, _, _, inputs, *_ = service
    screen, nonce = open_screen(service)
    with closing(screen):
        worker = host._split_sessions[nonce].worker
        assert until(screen, 'error')['code'] == -5
        assert worker.finished.wait(2)
        wait_for(lambda: not host._split_sessions)
    input_socket(service, nonce, error=-4).close()

def test_resize_drops_stale_input_until_ack_then_matching_side_fence(service,monkeypatch):
    from uuid import UUID
    from PIL import Image
    from tests.test_office_server import FakeCapture
    change = threading.Event()
    original = FakeCapture.read

    async def resized(capture):
        if change.is_set():
            return Image.new('RGB',(96,80),'blue'), (0,0,False)
        return await original(capture)

    monkeypatch.setattr(FakeCapture, 'read', resized)
    host, _, _, _, inputs, *_ = service
    screen, nonce = open_screen(service)
    with closing(screen), input_socket(service,nonce) as side:
        pressed = dict(type='button',button=1,down=True)
        send(side, pressed)
        wait_for(lambda: inputs and inputs[0].events == [pressed])
        change.set()
        state = until(screen,'state')
        assert state['width'] == 96
        wait_for(lambda: len(inputs[0].events)>=2,seconds=1)
        assert inputs[0].events[-1] == dict(pressed,down=False)
        send(side, dict(type='text', text='stale'))
        while True:
            kind, data = receive(screen)
            if kind in (b'V',b'F',b'H') and data[1]&2:
                break
        send(screen,dict(type='ack',sequence=struct.unpack_from('!I',data,2)[0]))
        for _ in range(4):
            ping=until(side,'ping')
            if 'fence' in ping:
                break
        fence=ping['fence']
        assert len(fence)==36 and str(UUID(fence))==fence
        send(side,dict(type='pong'))
        send(side,dict(type='pong',fence='00000000-0000-0000-0000-000000000000'))
        send(side,dict(type='text',text='too early'))
        send(side,dict(type='pong',fence=fence))
        send(side,dict(type='text',text='fresh'))
        wait_for(lambda:any(e.get('text')=='fresh' for e in inputs[0].events))
        assert [e.get('text') for e in inputs[0].events[2:]] == ['fresh']

def test_resize_has_bounded_deadline_and_one_fence_for_latest_frame(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from windows import office_server
    monkeypatch.setattr(office_server,'RESIZE_CONFIRM_TIMEOUT',.05)
    async def exercise():
        seen = []
        written = asyncio.Queue()
        worker = SimpleNamespace(invalidate_input=lambda:None)
        split=office_server._SplitSession(None,None,None,worker)
        async def capture(value):
            seen.append(value['fence'])
            written.put_nowait(len(seen))
        task=asyncio.create_task(split.resize_confirmations(capture))
        split.retire_geometry()
        split.picture(0xffffffff)
        split.presented(0)
        assert await asyncio.wait_for(written.get(),.5)==1
        assert split.blocked and len(seen)==1
        split.retire_geometry()
        split.confirm(seen[0])
        assert split.blocked
        split.picture(2)
        split.presented(1)
        assert split.fence is None
        split.presented(2)
        assert await asyncio.wait_for(written.get(),.5)==2
        assert split.blocked and len(seen)==2
        split.confirm(seen[1])
        assert not split.blocked
        await asyncio.sleep(.07)
        assert not task.done()
        split.retire_geometry(displaying=False)
        with pytest.raises(office_server._SessionError):
            await asyncio.wait_for(task,.5)
    asyncio.run(exercise())

@pytest.mark.parametrize('control',[True,False])
def test_mobile_round_trip_probe_uses_negotiated_lane_and_ignores_unsolicited_pongs(service,monkeypatch,control):
    import contextlib
    from windows import office_server
    host,connect,_,_,_,_,root=service
    setup(host)
    monkeypatch.setattr(office_server,'HEARTBEAT_INTERVAL',.08)
    with contextlib.ExitStack() as stack:
        screen=stack.enter_context(connect())
        nonce=authenticate(screen,root,'adaptive-v4')
        send(screen,configured(role='display',display=True,input=control,timing='ping-v1'))
        until(screen,'state')
        kind,body=receive(screen)
        assert kind in (b'F',b'V')
        send(screen,dict(type='ack',sequence=struct.unpack_from('!I',body,2)[0]))
        lane=stack.enter_context(input_socket(service,nonce)) if control else screen
        first=until(lane,'ping')
        assert first==dict(type='ping',probe=1,rtt_ms=-1)
        send(lane,dict(type='pong'))
        second=until(lane,'ping')
        assert second==dict(type='ping',probe=2,rtt_ms=-1)
        send(lane,dict(type='pong',probe=first['probe']))
        time.sleep(.022)
        send(lane,dict(type='pong',probe=second['probe']))
        third=until(lane,'ping')
        assert third['probe']==3 and 15<=third['rtt_ms']<=1000
        if control:
            assert until(screen,'ping')==dict(type='ping')

def test_authorized_input_eof_does_not_report_pairing_rejection(service, monkeypatch):
    host = service[0]
    log = []
    monkeypatch.setattr(host, "_log", log.append)
    screen, nonce = open_screen(service)
    with closing(screen):
        with input_socket(service, nonce) as side:
            send(side, dict(type="text", text="isolated"))
            wait_for(lambda: service[4] and service[4][0].events)
        wait_for(lambda: "session_closed" in log)
        assert any(line == "split_input_closed" for line in log)
        assert not any(line.startswith("session_rejected") for line in log)
        assert not host._split_sessions


@pytest.mark.parametrize("prefix", [b"\x00", struct.pack("!I", 4), struct.pack("!I", 6)+b"J"])
def test_partial_side_packet_is_an_error_even_after_authentication(service, monkeypatch, prefix):
    host = service[0]
    log = []
    monkeypatch.setattr(host, "_log", log.append)
    screen, nonce = open_screen(service)
    with closing(screen):
        with input_socket(service, nonce) as side:
            side.sendall(prefix)
        wait_for(lambda: "session_closed" in log)
        assert not any(line == "split_input_closed" for line in log)
        assert any("stage=split_input" in line for line in log)
        assert not host._split_sessions


def test_only_two_recent_distinct_valid_probes_cap_video_queue(monkeypatch):
    import types
    from windows import office_server
    now = [1.0]
    monkeypatch.setattr(office_server, "time", types.SimpleNamespace(perf_counter=lambda: now[0]))
    timing = office_server._RoundTrip()
    for i, delay in enumerate([.008, .006, .290]):
        message, sent = timing.next()
        sent()
        now[0] += delay
        timing.received(message["probe"])
        timing.received(message["probe"])
        assert timing.route_ms() == (None if not i else 6)
        now[0] += .9
    now[0] += 6
    assert timing.route_ms() is None


def test_old_input_is_ignored_while_the_display_backend_is_still_switching(service, monkeypatch):
    """A monitor can commit a change before its asynchronous configure call returns."""
    import asyncio
    from tests.test_office_session_v2 import FakeDisplay

    host, _, _, _, inputs, *_ = service
    started, resume, received = threading.Event(), threading.Event(), threading.Event()
    configure, read = FakeDisplay.configure, host._read

    async def slow_mode(self, width, height, enabled=True):
        result = await configure(self, width, height, enabled)
        if enabled:
            started.set()
            while not resume.is_set():
                await asyncio.sleep(.005)
        return result

    async def observe(reader):
        message = await read(reader)
        if message.get("text") == "old coordinates":
            received.set()
        return message

    monkeypatch.setattr(FakeDisplay, "configure", slow_mode)
    monkeypatch.setattr(host, "_read", observe)
    screen, nonce = open_screen(service)
    with closing(screen), input_socket(service, nonce) as side:
        split = host._split_sessions[nonce]
        try:
            send(side, dict(type="text", text="before"))
            wait_for(lambda: inputs and inputs[0].events)
            send(screen, configured(role="display", display=True, adapt=True, width=96))
            assert started.wait(2)
            send(side, dict(type="text", text="old coordinates"))
            assert received.wait(2)
            assert split.blocked and split.fence is None and split.replacement is None
        finally:
            resume.set()
        assert until(screen, "state")["adapted"]
        while True:
            kind, value = receive(screen)
            if kind in (b"F", b"V", b"H") and value[1] & 2:
                send(screen, dict(type="ack", sequence=struct.unpack_from("!I",value,2)[0]))
                break
        for _ in range(4):
            ping = until(side, "ping")
            if "fence" in ping:
                break
        send(side, dict(type="pong", fence=ping["fence"]))
        send(side, dict(type="text", text="after"))
        wait_for(lambda: any(e.get("text") == "after" for e in inputs[0].events))
        assert [e["text"] for e in inputs[0].events if "text" in e] == ["before", "after"]


@pytest.mark.parametrize("split_input", [False, True], ids=["v3","v4"])
def test_video_recovery_releases_only_the_active_owners_keys_and_drag_before_redraw(
        service, monkeypatch, split_input):
    from contextlib import ExitStack
    import asyncio
    from tests.test_office_server import FakeCapture

    host, connect, _, _, inputs, _, root = service
    seen, replacement, resume = threading.Event(), threading.Event(), threading.Event()
    read, write = FakeCapture.read, host._write

    async def delay_repaint(capture):
        if seen.is_set():
            replacement.set()
            while not resume.is_set():
                await asyncio.sleep(.005)
        return await read(capture)

    async def mark_recovery(writer, lock, typ, value, *args, **kwargs):
        if typ == b"J" and value.get("type") == "state" and inputs and inputs[0].events:
            seen.set()
        await write(writer, lock, typ, value, *args, **kwargs)

    monkeypatch.setattr(host, "_write", mark_recovery)
    monkeypatch.setattr(FakeCapture, "read", delay_repaint)
    setup(host)
    with ExitStack() as stack:
        screen = stack.enter_context(connect())
        nonce = authenticate(screen, root, "adaptive-v4" if split_input else "adaptive-v3")
        config = configured(role="display", display=True, video=True)
        send(screen, dict(config, input=True) if split_input else config)
        until(screen, "ready")
        until(screen, "state")
        _, frame = receive(screen)
        send(screen, dict(type="ack",sequence=struct.unpack_from("!I",frame,2)[0]))
        side = stack.enter_context(input_socket(service, nonce)) if split_input else screen
        key = dict(type="key", code=17, down=True)
        button = dict(type="button", button=1, down=True)
        send(side, key)
        send(side, button)
        wait_for(lambda: inputs and len(inputs[0].events)==2)
        down = list(inputs[0].events)
        try:
            send(screen, dict(type="video_error"))
            assert until(screen, "state")["display"]
            assert replacement.wait(2)
            wait_for(lambda: len(inputs[0].events)==4,seconds=1)
            assert inputs[0].events[2:]==[dict(e,down=False) for e in reversed(down)]
            if split_input:
                assert host._split_sessions[nonce].blocked
        finally:
            resume.set()


def test_mobile_paste_never_crosses_a_retired_view_or_unconfirmed_side(service):
    from tests.test_mobile_paste import channel, upload
    host, _, _, _, inputs, *_ = service
    pasted = []
    screen, nonce = open_screen(service)
    with closing(screen), input_socket(service, nonce) as side:
        wait_for(lambda: inputs and nonce in host._mobile_sessions)
        def paste(content, cancelled):
            assert not cancelled()
            pasted.append(content)
            return 'plain'
        inputs[0].paste = paste
        with channel(service, nonce) as pending:
            assert receive(pending)[1] == {'type':'paste'}
            send(screen, configured(role="display", display=True, width=96, adapt=True))
            assert until(screen, "state")["adapted"]
            with channel(service,nonce) as blocked:
                assert receive(blocked)[1].get('code') == -4
            while True:
                kind, value = receive(screen)
                if kind in (b"F", b"V", b"H") and value[1] & 2:
                    send(screen, dict(type="ack", sequence=struct.unpack_from("!I",value,2)[0]))
                    break
            for _ in range(4):
                ping = until(side,"ping")
                if "fence" in ping:
                    break
            send(side, dict(type="pong", fence=ping["fence"]))
            wait_for(lambda: not host._split_sessions[nonce].blocked)
            assert upload(pending, b'obsolete').get('code') == -4
        assert not pasted
        with channel(service,nonce) as current:
            assert receive(current)[1] == {'type':'paste'}
            assert upload(current, b'current')['result'] == 'plain'
        assert len(pasted)==1 and pasted[0].unicode.decode('utf-16-le') == 'current\0'


def test_measure_the_path_before_an_initial_lossless_repair(monkeypatch):
    import asyncio
    import time
    from types import SimpleNamespace
    from windows import office_server

    async def exercise(measure):
        delays, probes = [], []
        ready = asyncio.Event()
        ready.set()
        real_sleep = asyncio.sleep

        async def sleep(delay):
            delays.append(delay)
            await real_sleep(0)
            if len(delays) > 2:
                raise StopAsyncIteration

        async def write(writer, lock, typ, value, *, queued=None):
            probes.append(value.get('probe'))
            if queued:
                queued()

        receiver = SimpleNamespace(_write=write)
        with monkeypatch.context() as m:
            m.setattr(office_server, "asyncio", SimpleNamespace(
                sleep=sleep, create_task=asyncio.create_task, gather=asyncio.gather))
            with pytest.raises(StopAsyncIteration):
                await office_server.OfficeReceiver._heartbeat(
                    receiver, None, None, ready, [time.monotonic()], measure)
        return delays, probes

    normal, timed = asyncio.run(exercise(None)), asyncio.run(exercise(office_server._RoundTrip()))
    assert normal == ([office_server.HEARTBEAT_INTERVAL]*3, [None, None])
    assert timed[1] == [1, 2]
    assert 0 < sum(timed[0][:2]) <= .32
    assert timed[0][2] == office_server.HEARTBEAT_INTERVAL


def test_two_slow_setup_exchanges_bound_startup_but_do_not_publish_a_ping(monkeypatch):
    import types
    from windows import office_server
    clock = [1.]
    monkeypatch.setattr(office_server, "time", types.SimpleNamespace(perf_counter=lambda:clock[0]))
    for tls,proof in [(.01,.58),(.55,.01),(.55,.21),(1.7,.56),(.21,.20),(9.,7.)]:
        assert office_server._RoundTrip(tls,proof).pacing_ms() is None
    timing = office_server._RoundTrip(2.28,1.51)
    assert timing.route_ms() is None and 1400 <= timing.pacing_ms() <= 1510
    assert timing.next()[0]["rtt_ms"]==-1
    for i in range(2):
        message, sent=timing.next()
        sent()
        clock[0]+=.007
        timing.received(message["probe"])
        assert timing.pacing_ms()==(None if i==0 else 7)
    assert timing.route_ms()==7
    another = office_server._RoundTrip(.75,.52)
    clock[0]+=11
    assert timing.pacing_ms() is None and another.pacing_ms() is None


def test_first_confirming_pong_does_not_leave_a_gap_before_the_second(monkeypatch):
    import types
    from windows import office_server
    now=[0.]
    monkeypatch.setattr(office_server, "time", types.SimpleNamespace(perf_counter=lambda: now[0]))
    for observed in (1.41,1.57,1.72):
        timer=office_server._RoundTrip(2.29,1.61)
        estimate=timer.pacing_ms()
        one,send=timer.next()
        send()
        now[0]+=observed
        timer.received(one["probe"])
        assert timer.route_ms() is None
        assert timer.pacing_ms()==min(estimate,round(observed*1000))
        assert timer.next()[0]['rtt_ms']==round(observed*1000)
        two,send=timer.next()
        send()
        now[0]+=1.49
        timer.received(two["probe"])
        assert timer.route_ms()==timer.pacing_ms()==min(1490,round(observed*1000))
        now[0]+=5.1
        assert timer.pacing_ms() is None
    timer=office_server._RoundTrip(2.29,1.61)
    one,send=timer.next()
    send()
    now[0]+=1.5
    timer.received(one["probe"])
    now[0]+=5.2
    assert timer.pacing_ms() is None
