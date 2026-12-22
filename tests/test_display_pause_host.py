"""A-028 on disposable TLS loopbacks. No real pixels, input, files or devices."""
import asyncio
from contextlib import closing, contextmanager, ExitStack
import io
import random
import select
import struct
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from tests.test_device_profiles import _tls
from tests.test_office_server import FakeCapture, FakeInput, receive, send, service, until
from tests.test_office_session_v3 import configured, setup
from tests.test_office_split import authenticate, input_socket
from tests.test_pc_permissions import change, scoped
from tests.test_pc_remote import wait_for
from tests.test_pc_split_host import connect
from tests.test_temporary_share import client as guest, session as temporary
from windows import device_profiles, office_adaptive, office_server, pc_pairing
from windows.office_adaptive import VIDEO_HEADER


CAPABILITY = 'display-pause-v1'
MOBILE = [
    ('handy-mobile-60-pause-v1', device_profiles.MOBILE_60, 4),
    ('handy-mobile-regions-pause-v1', device_profiles.MOBILE_REGIONS, 4),
    ('handy-mobile-edit-pause-v1', device_profiles.MOBILE_EDIT, 3),
    ('handy-spatial-pause-v1', device_profiles.SPATIAL, 3),
]


def display_config(**options):
    return configured(role='display', display=True, **options)


def pong(sock, ping):
    assert ping['type'] == 'ping'
    send(sock, dict(type='pong', **{key: ping[key] for key in ('probe', 'fence') if key in ping}))


def expect(sock, wanted, *, active=False, flight=None):
    """Discard pre-pause media without acknowledging it. Forbid media while paused."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        kind, value = receive(sock)
        if kind != b'J':
            assert active, f'Unexpected {kind!r} ({len(value)} bytes) before {wanted}'
            if flight is not None:
                flight[0] += int(bool(value[1] & 2))
                flight[1] += 5 + len(value)
            if wanted == 'frame':
                assert kind == b'V' and value[:2] == bytes((1, 3))
                sequence, = struct.unpack_from('!I', value, 2)
                return sequence, Image.open(io.BytesIO(value[VIDEO_HEADER.size:])).convert('RGB')
            continue
        if value['type'] == wanted:
            return value
        if value['type'] == 'ping':
            if wanted == 'fence' and 'fence' in value:
                return value
            pong(sock, value)
        else:
            assert active and value['type'] in ('status', 'state', 'keepalive'), value
    pytest.fail(f'Timed out waiting for {wanted}')


def pause(screen, paused, *, duplicate=False, flight=None):
    send(screen, dict(type='display_pause', paused=paused))
    confirmation = expect(screen, 'display_paused', active=paused and not duplicate, flight=flight)
    assert confirmation == dict(type='display_paused', paused=paused)
    assert confirmation['paused'] is paused


def ack(sock, sequence):
    send(sock, dict(type='ack', sequence=sequence))


def fence(side):
    return expect(side, 'fence')


def pc_display(service, peer, *, split=False, control=True):
    screen, nonce = connect(service, peer, negotiate=split, tiles=split,
                            request_codec='adaptive-v4' if split else 'adaptive-v3')
    try:
        options = dict(input=control, tile_codec='dict-v1') if split else {}
        send(screen, display_config(**options))
        ready = until(screen, 'ready')
        assert ready['capabilities'].count(CAPABILITY) == 1
        assert ('input' in ready['capabilities']) == control
        assert until(screen, 'state')['display'] is True
        return screen, nonce
    except BaseException:
        screen.close()
        raise


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('control', [False, True])
def test_only_desktop_gets_optional_pause_even_without_control(service, split, control):
    setup(service[0])
    peer = scoped(service, pc_pairing.Access(control=control))
    with closing(pc_display(service, peer, split=split, control=control)[0]) as screen:
        kind, frame = receive(screen)
        assert kind == b'V' and frame[1] == 3
        # An older client does not need to send any new messages.
        send(screen, dict(type='ack', sequence=struct.unpack_from('!I', frame, 2)[0]))
        send(screen, dict(type='stop'))
    if not control:
        assert not service[4]


@pytest.fixture
def synthetic_mobile(service, monkeypatch):
    setup(service[0])
    monkeypatch.setattr(device_profiles, 'warm_up', lambda: None)
    monkeypatch.setattr(device_profiles, 'local_kind', lambda: 'tower')
    return service


@pytest.mark.parametrize('alpn,fallback,version', MOBILE)
def test_mobile_pause_requires_explicit_alpn_and_keeps_hints(synthetic_mobile, alpn, fallback, version):
    host, *_, root = synthetic_mobile
    with _tls(host, alpn, fallback) as screen:
        authenticate(screen, root, f'adaptive-v{version}')
        options = dict(input=False, tile_codec='dict-v1', timing='ping-v1') if version == 4 else {}
        send(screen, display_config(device_kind='android', **options))
        ready = until(screen, 'ready')
        assert ready['device_kind'] == 'tower' and 'platform' not in ready
        assert ready['capabilities'] == [CAPABILITY]
        assert until(screen, 'state')['display']
        old, _ = expect(screen, 'frame', active=True)
        pause(screen, True)
        pause(screen, False)
        resumed, _ = expect(screen, 'frame', active=True)
        assert resumed == old + 1
        ack(screen, resumed)


@pytest.mark.parametrize('role', ['controller', 'display'])
def test_pc_no_display_has_no_pause(service, role):
    setup(service[0])
    peer = scoped(service, pc_pairing.Access(control=True))
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as screen:
        send(screen, configured(role=role))
        assert CAPABILITY not in until(screen, 'ready')['capabilities']
        assert not until(screen, 'state')['display']
        send(screen, dict(type='display_pause', paused=True))
        assert until(screen, 'error')['code'] < 0
    assert not service[3]


@pytest.mark.parametrize('alpn,fallback,version', MOBILE)
def test_old_mobile_ready_keeps_strict_schema(synthetic_mobile, alpn, fallback, version):
    host, *_, root = synthetic_mobile
    with _tls(host, fallback) as screen:
        authenticate(screen, root, f'adaptive-v{version}')
        send(screen, display_config(**(dict(input=False) if version == 4 else {})))
        assert 'capabilities' not in until(screen, 'ready')
        assert until(screen, 'state')['display']
        send(screen, dict(type='display_pause', paused=True))
        assert until(screen, 'error')['code'] < 0


@pytest.mark.parametrize('split', [False, True])
def test_release_finishes_before_confirmation_and_stale_input_never_replays(service, monkeypatch, split):
    host, _, _, captures, *_ = service
    displays, _ = setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    sink = FakeInput()
    down = dict(type='key', code=65, down=True)
    up = dict(down, down=False)
    entered, complete = threading.Event(), threading.Event()
    original = sink.apply

    def apply(event):
        if event == up:
            entered.set()
            assert complete.wait(3)
        original(event)

    sink.apply = apply
    host.input_factory = lambda: sink
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .12)
    with ExitStack() as stack:
        screen, nonce = pc_display(service, peer, split=split)
        stack.enter_context(closing(screen))
        first, _ = expect(screen, 'frame', active=True)
        side = screen
        if split:
            side = stack.enter_context(closing(connect(service, peer, session=nonce)[0]))
            assert receive(side) == (b'J', dict(type='input_ready'))
        # Leave the first render outstanding. A-028 cancels that debt.
        send(side, down)
        wait_for(lambda: sink.events == [down])
        send(screen, dict(type='display_pause', paused=True))
        try:
            assert entered.wait(1)
            pong(screen, expect(screen, 'ping', active=True))
            assert sink.events == [down]
        finally:
            complete.set()
        assert expect(screen, 'display_paused', active=True) == dict(type='display_paused', paused=True)
        assert sink.events == [down, up] and len(set(sink.threads)) == 1
        assert captures[0].closed and not displays[0].closed
        calls = list(displays[0].calls)
        send(side, dict(type='text', text='paused'))
        ack(screen, first)
        pause(screen, True, duplicate=True)
        assert len(captures) == 1

        class NewCapture(FakeCapture):
            async def read(self):
                return Image.new('RGB', (80, 80), 'red'), (4, 7, True)

        host.capture_factory = NewCapture
        pause(screen, False)
        resumed, current = expect(screen, 'frame', active=True)
        assert resumed == first + 1 and current.getpixel((10, 10))[0] > 240
        assert displays[0].calls == calls
        ack(screen, first)
        send(side, dict(type='text', text='old ACK'))
        ack(screen, resumed)
        if split:
            ping = fence(side)
            send(side, dict(type='text', text='before fence'))
            pong(side, ping)
        fresh = dict(type='text', text='fresh')
        send(side, fresh)
        wait_for(lambda: fresh in sink.events)
        assert sink.events == [down, up, fresh]
        assert not host.pc_pairs.reviews()


@pytest.mark.parametrize('bad', [
    {'type': 'display_pause', 'paused': 1}, {'type': 'display_pause', 'paused': 0},
    {'type': 'display_pause', 'paused': 'true'}, {'type': 'display_pause', 'paused': None},
    {'type': 'display_pause'}, {'type': 'display_pause', 'paused': True, 'nonce': 1},
    {'type': 'display_paused', 'paused': True},
])
def test_reject_invalid_or_unsolicited_commands(service, bad):
    setup(service[0])
    peer = scoped(service, pc_pairing.Access())
    with closing(pc_display(service, peer, control=False)[0]) as screen:
        expect(screen, 'frame', active=True)
        send(screen, bad)
        assert expect(screen, 'error', active=True)['code'] < 0
    assert not service[4]


def test_reject_display_pause_on_input_lane(synthetic_mobile):
    host, *_, root = synthetic_mobile
    with _tls(host, MOBILE[1][0]) as screen:
        session = authenticate(screen, root, 'adaptive-v4')
        send(screen, display_config(input=True))
        assert until(screen, 'ready')['capabilities'] == [CAPABILITY]
        expect(screen, 'frame', active=True)
        with input_socket(synthetic_mobile, session) as side:
            send(side, dict(type='display_pause', paused=True))
            assert expect(side, 'error')['code'] < 0
        wait_for(lambda: not host._split_sessions)


def test_ready_alone_is_too_early_to_pause(service, monkeypatch):
    host = service[0]
    setup(host)
    peer = scoped(service, pc_pairing.Access())
    real_write = host._write

    async def wait_before_state(writer, lock, kind, value, **options):
        await real_write(writer, lock, kind, value, **options)
        if kind == b'J' and value['type'] == 'ready':
            await asyncio.Event().wait()

    monkeypatch.setattr(host, '_write', wait_before_state)
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as screen:
        send(screen, display_config())
        assert CAPABILITY in until(screen, 'ready')['capabilities']
        send(screen, dict(type='display_pause', paused=True))
        assert expect(screen, 'error')['code'] < 0
        assert not service[3]


@pytest.mark.parametrize('overlap', [False, True])
def test_pause_during_first_capture_has_no_old_frame_or_second_pending_request(service, overlap):
    host, _, _, _, sinks, *_ = service
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    entered, finish = threading.Event(), threading.Event()

    class Delayed(FakeCapture):
        async def read(self):
            entered.set()
            while not finish.is_set():
                await asyncio.sleep(.005)
            return await super().read()

    initial = Delayed()
    host.capture_factory = lambda: initial
    screen, session = pc_display(service, peer, split=True)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as side:
        assert receive(side) == (b'J', dict(type='input_ready'))
        assert entered.wait(1)
        send(screen, dict(type='display_pause', paused=True))
        wait_for(lambda: host._split_sessions[session].blocked)
        if overlap:
            send(screen, dict(type='display_pause', paused=False))
            assert expect(screen, 'error')['code'] < 0
            return
        finish.set()
        assert expect(screen, 'display_paused') == dict(type='display_paused', paused=True)
        assert initial.closed and not sinks[0].events
        host.capture_factory = FakeCapture
        send(side, dict(type='text', text='paused'))
        pause(screen, False)
        seq, _ = expect(screen, 'frame', active=True)
        assert seq == 1
        ack(screen, seq)
        pong(side, fence(side))
        fresh = dict(type='text', text='after display')
        send(side, fresh)
        wait_for(lambda: fresh in sinks[0].events)
        assert sinks[0].events == [fresh]


def test_owner_release_failure_cannot_be_confirmed_as_a_pause(service):
    host = service[0]
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))

    class FailedRelease(FakeInput):
        def apply(self, event):
            if not event.get('down'):
                raise OSError('synthetic release failure')
            super().apply(event)

    sink = FailedRelease()
    host.input_factory = lambda: sink
    with closing(pc_display(service, peer)[0]) as screen:
        expect(screen, 'frame', active=True)
        send(screen, dict(type='key', code=65, down=True))
        wait_for(lambda: sink.events)
        send(screen, dict(type='display_pause', paused=True))
        assert expect(screen, 'error', active=True)['code'] == -6
        wait_for(lambda: not host._collaborators)


def test_temporary_read_only_deadline_still_ends_the_paused_socket(service):
    server = temporary(service, pc_pairing.Access(), duration=2)
    server.start()
    try:
        deadline = server.deadline
        local = (server, *service[1:])
        with closing(pc_display(local, guest(server), control=False)[0]) as screen:
            expect(screen, 'frame', active=True)
            pause(screen, True)
            assert server.deadline == deadline and not service[4]
            assert server.ended.wait(4)
            assert server.reason == 'expired' and not server.listening
            assert server.counts['ready'] == 1 and server.pc_pairs.selected.cancelled.is_set()
            assert len(service[3]) == 1 and service[3][0].closed
    finally:
        server.stop()


@pytest.mark.parametrize('pc', [False, True])
def test_revocation_beats_resume_even_between_periodic_checks(synthetic_mobile, pc):
    host, _, _, captures, _, paired, root = synthetic_mobile
    if pc:
        peer = scoped(synthetic_mobile, pc_pairing.Access(control=True))
        screen, _ = pc_display(synthetic_mobile, peer)
    else:
        screen = _tls(host, MOBILE[2][0])
        authenticate(screen, root, 'adaptive-v3')
        send(screen, display_config())
        assert until(screen, 'ready')['capabilities'] == [CAPABILITY]
    with closing(screen):
        expect(screen, 'frame', active=True)
        pause(screen, True)
        if pc:
            change(synthetic_mobile, pc_pairing.Access())
        else:
            paired(False)
        send(screen, dict(type='display_pause', paused=False))
        assert expect(screen, 'error')['code'] == -4
        wait_for(lambda: not host._collaborators)
        assert len(captures) == 1 and captures[0].closed


def test_second_pause_retires_first_fence_before_rapid_return(service):
    host, _, _, _, inputs, *_ = service
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    screen, nonce = pc_display(service, peer, split=True)
    with closing(screen), closing(connect(service, peer, session=nonce)[0]) as side:
        assert receive(side) == (b'J', dict(type='input_ready'))
        first, _ = expect(screen, 'frame', active=True)
        pause(screen, True)
        pause(screen, False)
        second, _ = expect(screen, 'frame', active=True)
        assert second == first + 1
        ack(screen, second)
        old = fence(side)
        pause(screen, True)
        pause(screen, False)
        third, _ = expect(screen, 'frame', active=True)
        ack(screen, second)
        pong(side, old)
        send(side, dict(type='text', text='stale'))
        ack(screen, third)
        current = fence(side)
        assert current != old
        pong(side, old)
        send(side, dict(type='text', text='stale fence'))
        pong(side, current)
        fresh = dict(type='text', text='new')
        send(side, fresh)
        wait_for(lambda: fresh in inputs[0].events)
        assert inputs[0].events == [fresh]


def test_mobile_paste_cannot_cross_pause_or_resume_before_ack(synthetic_mobile):
    from tests.test_mobile_paste import channel, upload

    host, *_, root = synthetic_mobile
    with _tls(host, MOBILE[2][0]) as screen:
        session = authenticate(screen, root, 'adaptive-v3')
        send(screen, display_config())
        assert until(screen, 'ready')['capabilities'] == [CAPABILITY]
        expect(screen, 'frame', active=True)
        with channel(synthetic_mobile, session) as old:
            assert receive(old)[1]['type'] == 'paste'
            pause(screen, True)
            with channel(synthetic_mobile, session) as inactive:
                assert receive(inactive)[1]['code'] == -4
            pause(screen, False)
            resumed, _ = expect(screen, 'frame', active=True)
            with channel(synthetic_mobile, session) as early:
                assert receive(early)[1]['code'] == -4
            ack(screen, resumed)
            assert upload(old, b'old')['code'] == -4
        assert not synthetic_mobile[4][0].events


@pytest.mark.parametrize('partial', [False, True], ids=['encoded-only', 'first-tile-packet'])
def test_resume_after_interrupted_dictionary_batch_counts_only_wire_sequences(service, monkeypatch, partial):
    """At uint32 wrap, an unpublished batch has no number. A partial batch has one."""
    host = service[0]
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    pixels = Image.frombytes('RGB', (192, 192), random.Random(93).randbytes(192 * 192 * 3))
    entered, release = threading.Event(), threading.Event()

    class Texture(FakeCapture):
        async def read(self):
            return pixels, (2, 5, True)

    class Wrap(office_adaptive.AdaptiveEncoder):
        def __init__(self, **options):
            super().__init__(**options)
            self.sequence = 0xfffffffe

    host.capture_factory = Texture
    monkeypatch.setattr(office_server, 'AdaptiveEncoder', Wrap)
    real_encode, real_write = office_server._EncoderWorker.encode, host._write

    async def suspend():
        entered.set()
        assert await asyncio.to_thread(release.wait, 3)

    async def encode(worker, image, cursor):
        frames = await real_encode(worker, image, cursor)
        if not partial and len(frames) > 1 and not entered.is_set():
            await suspend()
        return frames

    async def write(writer, lock, kind, value, **options):
        await real_write(writer, lock, kind, value, **options)
        if partial and kind == b'F' and not value[1] & 2 and not entered.is_set():
            await suspend()

    monkeypatch.setattr(office_server._EncoderWorker, 'encode', encode)
    monkeypatch.setattr(host, '_write', write)
    screen, session = pc_display(service, peer, split=True)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as side:
        assert receive(side) == (b'J', dict(type='input_ready'))
        first, _ = expect(screen, 'frame', active=True)
        assert first == 0xffffffff
        ack(screen, first)
        try:
            assert entered.wait(2)
            assert expect(screen, 'status')['type'] == 'status'
            if partial:
                kind, tile = receive(screen)
                assert kind == b'F' and tile[1] == 1 and struct.unpack_from('!I', tile, 2)[0] == 0
            send(screen, dict(type='display_pause', paused=True))
            wait_for(lambda: host._split_sessions[session].blocked, seconds=1)
        finally:
            release.set()
        assert expect(screen, 'display_paused') == dict(type='display_paused', paused=True)
        pause(screen, False)
        fresh, picture = expect(screen, 'frame', active=True)
        assert fresh == (1 if partial else 0) and picture.size == pixels.size
        ack(screen, first)
        ack(screen, fresh)
        pong(side, fence(side))


@pytest.mark.parametrize('phase', ['bind', 'resume'])
def test_input_shutdown_wins_over_a_simultaneous_confirmation(phase):
    """Cancel in the exact loop tick when bind or a resumed picture is confirmed."""
    async def exercise():
        split = office_server._SplitSession(None, None, None, None)

        class FinalReply(asyncio.Event):
            async def wait(self):
                await super().wait()
                if self.armed:
                    self.armed = False
                    # The channel closes in the turn that provides the last
                    # reply. Python 3.10 wait_for can lose this cancellation.
                    owner.cancel()
                return True

        signal = FinalReply()
        signal.armed = phase == 'bind'
        if phase == 'bind':
            split.bound = signal
            split.announced.set()
            signal.set()
            owner = asyncio.create_task(split.lifecycle())
        else:
            async def reply(msg):
                split.confirm(msg['fence'])
                signal.armed = True

            split.fence_due = signal
            split._request_fence()
            owner = asyncio.create_task(split.resize_confirmations(reply))
        try:
            done, _ = await asyncio.wait({owner}, timeout=.5)
            assert owner in done, 'shutdown was swallowed by a final input reply'
            assert owner.cancelled()
        finally:
            owner.cancel()
            await asyncio.gather(owner, return_exceptions=True)
    asyncio.run(exercise())


def test_receiver_cleans_up_if_loop_cannot_begin_shutdown_before_deadline(service, monkeypatch):
    """A delayed event loop must still run cleanup after stop returns."""
    host, connect, auth, captures, inputs, _, _ = service
    monkeypatch.setattr(office_server, 'LISTENER_JOIN_TIMEOUT', .08)
    entered, resume, closed = threading.Event(), threading.Event(), threading.Event()
    loop, listener, thread, port = host._loop, host._listener, host._thread, host.port
    shutdown = host._shutdown

    async def cleanup():
        await shutdown()
        closed.set()

    def hold():
        entered.set()
        resume.wait(8)

    monkeypatch.setattr(host, '_shutdown', cleanup)
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        receive(sock)
        press = dict(type='button', button=1, down=True)
        send(sock, press)
        wait_for(lambda: inputs[0].events == [press])
        loop.call_soon_threadsafe(hold)
        try:
            assert entered.wait(2)
            started = time.monotonic()
            host.stop()
            assert time.monotonic() - started < 1
            assert not host.listening and listener.fileno() < 0
            assert inputs[0].released.wait(1)
            assert len(set(inputs[0].threads)) == 1
            with pytest.raises(RuntimeError, match='still stopping'):
                host.start()
            with pytest.raises(RuntimeError, match='already prepared'):
                host.reserve_endpoint()
        finally:
            resume.set()
            thread.join(3)
        try:
            assert not thread.is_alive()
            assert closed.is_set(), 'the previous event loop never finished cleanup'
            assert listener.fileno() < 0 and loop.is_closed()
            assert captures[0].closed and inputs[0].released.wait(1)
        finally:
            listener.close()
    host.start()
    assert host.port == port and host.listening
    with connect() as fresh:
        assert until(fresh, 'hello')['nonce']


def test_start_timeout_closes_listener_before_late_loop_is_created(service, monkeypatch):
    host = service[0]
    host.stop()
    first = host.port
    resume = threading.Event()
    make_loop = asyncio.new_event_loop

    def delayed_loop():
        resume.wait(5)
        return make_loop()

    try:
        with monkeypatch.context() as late:
            late.setattr(asyncio, 'new_event_loop', delayed_loop)
            late.setattr(office_server, 'LISTENER_START_TIMEOUT', .08)
            late.setattr(office_server, 'LISTENER_JOIN_TIMEOUT', .08)
            with pytest.raises(RuntimeError, match='startup timed out'):
                host.start()
            thread = host._thread
            assert not host.listening and host._listener.fileno() < 0
    finally:
        resume.set()
    thread.join(3)
    assert not thread.is_alive() and host._loop.is_closed()
    host.start()
    assert host.listening and host.port == first


def test_shutdown_deadline_preserves_already_started_cleanup(service, monkeypatch):
    host = service[0]
    monkeypatch.setattr(office_server, 'LISTENER_JOIN_TIMEOUT', .08)
    started, finish, cleaned = threading.Event(), threading.Event(), threading.Event()
    loop, thread, first_port = host._loop, host._thread, host.port
    original = host._shutdown

    async def slow_cleanup():
        started.set()
        limit = time.monotonic() + 5
        while not finish.is_set() and time.monotonic() < limit:
            await asyncio.sleep(.005)
        await original()
        cleaned.set()

    monkeypatch.setattr(host, '_shutdown', slow_cleanup)
    try:
        host.stop()
        assert started.wait(1)
        host.stop()
        assert not host.listening and not cleaned.is_set()
    finally:
        finish.set()
        thread.join(3)
    assert cleaned.is_set() and loop.is_closed() and not thread.is_alive()
    host.reserve_endpoint()
    assert host.port == first_port and not host.listening
    host.stop()
    assert host._thread is host._loop is host._listener is None


def test_encoder_reset_drops_motion_sample_and_tile_references():
    encoder = office_adaptive.AdaptiveEncoder(policy=office_adaptive.AdaptivePolicy(pc_cadence=True))
    encoder.pc_tiles = encoder.dict_tiles = encoder.pc_cadence = True
    encoder.configure_strategy('auto', 4096)
    encoder.configure_video(True)
    size = (640, 360)
    assert encoder.encode(Image.new('RGB', size), now=1)[0][0] == b'V'
    encoder.policy.sent(1, 120000, now=1, preview=True)
    changed = Image.frombytes('RGB', size, random.Random(7).randbytes(640 * 360 * 3))
    encoder.encode(changed, now=1.5)
    assert encoder._prime_sample is not None
    encoder.request_reset()
    assert encoder._prime_sample is None and encoder._cost_tiles.previous is None
    assert encoder.previous is encoder.tiles.previous is encoder.cursor is encoder.video_encoder is None
    assert not encoder.tiles.cache and encoder.sequence == 1


def test_pause_releases_only_its_own_keys_and_drag(service):
    host, mobile, authenticate_mobile, _, sinks, *_ = service
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    with closing(pc_display(service, peer)[0]) as screen, mobile() as controller:
        expect(screen, 'frame', active=True)
        authenticate_mobile(controller, dict(codec='adaptive-v3'))
        send(controller, configured())
        assert not until(controller, 'state')['display']
        held = dict(type='key', code=17, down=True)
        send(controller, held)
        wait_for(lambda: sinks[0].events == [held])
        mouse = dict(type='button', button=1, down=True)
        send(screen, held)
        send(screen, mouse)
        wait_for(lambda: sinks[0].events == [held, mouse])
        pause(screen, True)
        assert sinks[0].events == [held, mouse, dict(mouse, down=False)]
        send(controller, dict(held, down=False))
        wait_for(lambda: sinks[0].events[-1] == dict(held, down=False))
        assert len(sinks) == 1 and len(sinks[0].events) == 4


def test_only_an_ack_for_the_latest_resumed_canvas_can_open_input(service):
    host, _, _, _, sinks, *_ = service
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    with closing(pc_display(service, peer)[0]) as screen:
        expect(screen, 'frame', active=True)
        pause(screen, True)
        pause(screen, False)
        resumed, _ = expect(screen, 'frame', active=True)
        send(screen, display_config(width=100))
        assert expect(screen, 'state', active=True)['display']
        changed, _ = expect(screen, 'frame', active=True)
        ack(screen, resumed)
        send(screen, dict(type='text', text='outdated canvas'))
        ack(screen, changed)
        fresh = dict(type='text', text='current canvas')
        send(screen, fresh)
        wait_for(lambda: fresh in sinks[0].events)
        assert sinks[0].events == [fresh]


def test_cursor_only_update_cannot_substitute_for_a_resumed_picture_ack(service, monkeypatch):
    host = service[0]
    setup(host)
    peer = scoped(service, pc_pairing.Access())
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .2)
    monkeypatch.setattr(office_server, 'PAUSED_HEARTBEAT_INTERVAL', .2)

    class MovingCursor(FakeCapture):
        async def read(self):
            image, _ = await super().read()
            return image, (self.reads % 80, 5, True)

    with closing(pc_display(service, peer, control=False)[0]) as screen:
        old, _ = expect(screen, 'frame', active=True)
        pause(screen, True)
        capture = MovingCursor()
        host.capture_factory = lambda: capture
        pause(screen, False)
        fresh, _ = expect(screen, 'frame', active=True)
        ack(screen, old)
        expect(screen, 'status')
        pong(screen, expect(screen, 'ping'))
        assert capture.reads == 1
        ack(screen, fresh)
        wait_for(lambda: capture.reads > 1)


def test_video_error_for_a_resumed_stream_replaces_the_pending_baseline(service):
    host, _, _, _, sinks, *_ = service
    setup(host)
    peer = scoped(service, pc_pairing.Access(control=True))
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as screen:
        send(screen, display_config(video=True, strategy='auto'))
        assert CAPABILITY in until(screen, 'ready')['capabilities']
        expect(screen, 'frame', active=True)
        pause(screen, True)
        send(screen, dict(type='video_error'))  # old, still paused
        pause(screen, False)
        previous, _ = expect(screen, 'frame', active=True)
        send(screen, dict(type='video_error'))
        screen.settimeout(.7)
        assert expect(screen, 'state', active=True)['display']
        kind, png = receive(screen)
        assert kind == b'F' and png[1] == 3
        ack(screen, previous)
        send(screen, dict(type='text', text='failed preview'))
        ack(screen, struct.unpack_from('!I', png, 2)[0])
        fresh = dict(type='text', text='fallback')
        send(screen, fresh)
        wait_for(lambda: fresh in sinks[0].events)
        assert sinks[0].events == [fresh]


@pytest.mark.parametrize('silent_main', [True, False])
def test_silent_lane_times_out_even_when_paused_inputs_arrive(service, monkeypatch, silent_main):
    host, _, _, _, sinks, *_ = service
    setup(host)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .06)
    monkeypatch.setattr(office_server, 'PAUSED_HEARTBEAT_INTERVAL', .06)
    monkeypatch.setattr(office_server, 'PAUSED_PEER_TIMEOUT', .35)
    peer = scoped(service, pc_pairing.Access(control=True))
    screen, nonce = pc_display(service, peer, split=True)
    with closing(screen), closing(connect(service, peer, session=nonce)[0]) as side:
        assert receive(side) == (b'J', dict(type='input_ready'))
        frame, _ = expect(screen, 'frame', active=True)
        pause(screen, True)
        live = side if silent_main else screen
        deadline = time.monotonic() + 1.5
        while host._collaborators and time.monotonic() < deadline:
            if not select.select([live], [], [], .1)[0]:
                continue
            try:
                kind, ping = receive(live)
                assert kind == b'J'
                if ping['type'] == 'error':
                    break
                pong(live, ping)
                if silent_main:
                    ack(screen, frame)
                else:
                    send(side, dict(type='text', text='not a heartbeat'))
            except (EOFError, ConnectionError):
                break
        wait_for(lambda: not host._collaborators and not host._split_sessions, seconds=.5)
        assert not sinks[0].events


def test_two_tls_hosts_keep_one_approval_each_through_long_pause(tmp_path, monkeypatch):
    """A (split) → B (one lane) → A. Real TLS, fake drivers and one signing identity."""
    monkeypatch.setattr(pc_pairing, 'windows_name', lambda: 'Synthetic viewer')
    monkeypatch.setattr(office_adaptive, 'ACK_TIMEOUT', 2)
    peer = SimpleNamespace(data=tmp_path / 'viewer')
    with ExitStack() as stack:
        def endpoint(name):
            path = tmp_path / name
            path.mkdir()
            fixture = stack.enter_context(contextmanager(service.__wrapped__)(path))
            host = fixture[0]
            setup(host)
            with closing(connect(fixture, peer, negotiate=False, request_codec='pair')[0]) as pair:
                wait_for(host.pc_pairs.reviews)
                request, = host.pc_pairs.reviews()
                assert host.pc_pairs.decide(request['id'], True, access=pc_pairing.Access(control=True))
                assert receive(pair)[1]['type'] == 'paired'
            return fixture

        left, right = endpoint('A'), endpoint('B')
        a, nonce = pc_display(left, peer, split=True)
        stack.enter_context(closing(a))
        first, _ = expect(a, 'frame', active=True)
        controls = stack.enter_context(closing(connect(left, peer, session=nonce)[0]))
        assert receive(controls) == (b'J', dict(type='input_ready'))
        held = dict(type='button', button=1, down=True)
        send(controls, held)
        wait_for(lambda: left[4][0].events == [held])
        flight = [0, 0]
        pause(a, True, flight=flight)
        assert left[4][0].events == [held, dict(held, down=False)]
        view = left[0]._split_sessions[nonce].view
        assert not view.feedback.outstanding_bytes and view.capture is None
        reads, sent = left[3][0].reads, view.media_bytes
        started = time.monotonic()
        b = stack.enter_context(closing(pc_display(right, peer)[0]))
        shown, _ = expect(b, 'frame', active=True)
        ack(b, shown)
        marker = dict(type='text', text='only B')
        send(b, marker)
        wait_for(lambda: right[4][0].events == [marker])
        beats = {a: 0, controls: 0, b: 0}
        media_frames = media_bytes = 0
        while time.monotonic() - started < 15.25:
            readable, _, _ = select.select(list(beats), [], [], .25)
            for sock in readable:
                kind, value = receive(sock)
                if kind == b'J' and value['type'] == 'ping':
                    beats[sock] += 1
                    pong(sock, value)
                elif sock is b and kind != b'J':
                    if value[1] & 2:
                        ack(sock, struct.unpack_from('!I', value, 2)[0])
                elif kind == b'J':
                    assert sock is b and value['type'] in ('status', 'keepalive')
                else:
                    media_frames += int(bool(value[1] & 2))
                    media_bytes += len(value) + 5
        paused_for = time.monotonic() - started
        assert len(left[3]) == 1 and left[3][0].reads == reads and view.media_bytes == sent
        assert media_frames == media_bytes == 0
        pause(b, True)
        pause(a, False)
        resumed, _ = expect(a, 'frame', active=True)
        assert resumed == first + 1
        ack(a, resumed)
        pong(controls, fence(controls))
        back = dict(type='text', text='only A')
        send(controls, back)
        wait_for(lambda: back in left[4][0].events)
        assert left[4][0].events == [held, dict(held, down=False), back]
        assert right[4][0].events == [marker]
        for host, handshakes in [(left[0], 3), (right[0], 2)]:
            assert len(host.pc_pairs.devices()) == 1 and not host.pc_pairs.reviews()
            assert (host.data / 'office.log').read_text().count('session_authorized') == 1
            if office_server.ssl.HAS_SNI:
                assert host._tls_counts['client_hello'] == handshakes
        print(f'pause={paused_for:.2f}s in_flight={flight[0]}/{flight[1]}B '
              f'paused_media={media_frames}/{media_bytes}B pings={tuple(beats.values())} '
              f'first={first} resumed=V1/{resumed} approvals=1,1 displays=1,1')
        assert beats[b] >= 10 and all(4 <= beats[lane] <= 6 for lane in (a, controls))
