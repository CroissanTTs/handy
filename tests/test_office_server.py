"""Generated loopback identities, synthetic pixels and fake input only."""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import random
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time

import pytest
from PIL import Image
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID


def identity():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'synthetic office')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    return key, cert


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def send(sock, value):
    raw = b'J' + json.dumps(value).encode()
    sock.sendall(struct.pack('!I', len(raw)) + raw)


def receive(sock):
    def exact(n):
        out = b''
        while len(out) < n:
            data = sock.recv(n - len(out))
            if not data:
                raise EOFError()
            out += data
        return out
    n, = struct.unpack('!I', exact(4))
    raw = exact(n)
    return (raw[:1], json.loads(raw[1:])) if raw[:1] == b'J' else (raw[:1], raw[1:])


def until(sock, kind):
    while True:
        typ, value = receive(sock)
        if typ == b'J' and value['type'] == kind:
            return value


class FakeCapture:
    def __init__(self):
        self.reads = 0
        self.closed = False

    async def read(self):
        self.reads += 1
        await asyncio.sleep(0)
        return Image.new('RGB', (80, 80), '#112244'), (0, 0, False)

    def close(self):
        self.closed = True


class FakeInput:
    def __init__(self):
        self.events = []
        self.threads = []
        self.released = threading.Event()

    def apply(self, value):
        self.events.append(value)
        self.threads.append(threading.get_ident())

    def release_all(self):
        self.threads.append(threading.get_ident())
        self.released.set()


@pytest.fixture
def service(tmp_path):
    assert importlib.util.find_spec('windows.office_server') is not None, 'Office TLS receiver is missing'
    from windows.office_server import OfficeReceiver
    credentials = tmp_path / 'credentials'
    credentials.mkdir()
    host_key, host_cert = identity()
    (credentials / 'cert.pem').write_bytes(host_cert.public_bytes(serialization.Encoding.PEM))
    (credentials / 'key.pem').write_bytes(host_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    key, cert = identity()
    (tmp_path / 'host.der').write_bytes(host_cert.public_bytes(serialization.Encoding.DER))
    (tmp_path / 'client.der').write_bytes(cert.public_bytes(serialization.Encoding.DER))
    (tmp_path / 'client.pk8').write_bytes(key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    device = {'name': 'synthetic phone', 'cert': cert.public_bytes(serialization.Encoding.PEM).decode(), 'enabled': True}
    def paired(enabled=True):
        (tmp_path / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [dict(device, enabled=enabled)]}}))
    paired()
    captures, inputs = [], []
    def capture():
        captures.append(FakeCapture())
        return captures[-1]
    def input_factory():
        inputs.append(FakeInput())
        return inputs[-1]
    receiver = OfficeReceiver(tmp_path, host='127.0.0.1', port=0, capture_factory=capture, input_factory=input_factory)
    receiver.start()
    def connect():
        context = ssl.create_default_context(cafile=str(credentials / 'cert.pem'))
        context.check_hostname = False
        return context.wrap_socket(socket.create_connection(('127.0.0.1', receiver.port), timeout=3), server_hostname='localhost')
    def auth(sock, extra=None):
        hello = until(sock, 'hello')
        assert hello['host'] == host_cert.fingerprint(hashes.SHA256()).hex()
        signature = key.sign(('LRO1\n' + hello['host'] + '\n' + hello['nonce']).encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
        value = {'type': 'auth', 'cert': b64(cert.public_bytes(serialization.Encoding.DER)), 'signature': b64(signature)}
        value.update(extra or {})
        send(sock, value)
        return value
    yield receiver, connect, auth, captures, inputs, paired, tmp_path
    receiver.stop()


def test_lazy_capture_authenticated_frames_input_and_disconnect_release(service):
    receiver, connect, auth, captures, inputs, _, path = service
    assert captures == inputs == []
    sock = connect()
    auth(sock)
    ready = until(sock, 'ready')
    assert ready == {'type': 'ready', 'width': 80, 'height': 80, 'fps_limit': 60, 'tile': 64, 'codec': 'png-tiles'}
    assert receive(sock)[0] == b'F'
    send(sock, {'type': 'key', 'code': 65, 'down': True})
    send(sock, {'type': 'text', 'text': 'secret input'})
    deadline = time.monotonic() + 2
    while len(inputs[0].events) < 2 and time.monotonic() < deadline:
        time.sleep(.01)
    assert len(inputs[0].events) == 2
    send(sock, {'type': 'stop'})
    assert inputs[0].released.wait(2)
    assert len(inputs[0].events) == 2
    assert len(set(inputs[0].threads)) == 1
    assert inputs[0].threads[0] != receiver._thread.ident
    sock.close()
    assert captures[0].closed
    assert 'secret input' not in (path / 'office.log').read_text()


def test_auth_extra_fields_and_replayed_challenge_never_capture(service):
    _, connect, auth, captures, _, _, _ = service
    with connect() as sock:
        replay = auth(sock, {'unexpected': 1})
        assert until(sock, 'error')['code'] < 0
    assert captures == []
    replay.pop('unexpected')
    with connect() as sock:
        until(sock, 'hello')
        send(sock, replay)
        assert until(sock, 'error')['code'] < 0
    assert captures == []


def test_active_session_is_not_displaced_and_revocation_closes_capture(service):
    _, connect, auth, captures, inputs, paired, _ = service
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        with connect() as second:
            auth(second)
            assert until(second, 'error')['code'] < 0
        assert len(captures) == 1 and not captures[0].closed
        paired(False)
        assert inputs[0].released.wait(2.5)
        assert captures[0].closed


@pytest.mark.parametrize('value', [
    {'type': 'key', 'code': True, 'down': True}, {'type': 'move', 'dx': 32768, 'dy': 0},
    {'type': 'wheel', 'vertical': 0, 'horizontal': 0, 'extra': 1}, {'type': 'button', 'button': 9, 'down': True},
    {'type': 'text', 'text': '\u0000'}, {'type': 'unknown'}, {'type': 'auth'},
])
def test_invalid_input_disconnects_and_releases(service, value):
    _, connect, auth, _, inputs, _, _ = service
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        send(sock, value)
        assert until(sock, 'error')['code'] < 0
        assert inputs[0].released.wait(2)
        assert inputs[0].events == []


def test_stop_cancels_stalled_tls_and_limits_prehandshake_tasks(service):
    receiver, _, _, captures, _, _, _ = service
    sockets = [socket.create_connection(('127.0.0.1', receiver.port), timeout=2) for _ in range(8)]
    time.sleep(.15)
    assert len(receiver._connections) <= 4
    start = time.monotonic()
    receiver.stop()
    assert time.monotonic() - start < 2
    assert not captures
    for sock in sockets:
        sock.close()


def test_transient_accept_failure_retries_with_backoff_and_resets_after_success(tmp_path, monkeypatch):
    from windows import office_server

    async def check():
        receiver = office_server.OfficeReceiver(tmp_path)
        delays, accepted, log = [], [], []
        receiver._log = log.append
        error = OSError('sensitive address')
        error.winerror = 64
        sequence = iter([error] * 10 + ['first', ConnectionResetError(), 'second'])

        async def accept(_):
            value = next(sequence, None)
            if value is None:
                raise asyncio.CancelledError
            if isinstance(value, Exception):
                raise value
            return value

        async def record(raw):
            accepted.append(raw)

        async def delay(seconds):
            if seconds:
                delays.append(seconds)

        receiver._connection = record
        receiver._accept_socket = accept
        with monkeypatch.context() as m:
            m.setattr(office_server.asyncio, 'sleep', delay)
            with pytest.raises(asyncio.CancelledError):
                await receiver._accept()
        await asyncio.gather(*receiver._connections)
        assert accepted == ['first', 'second']
        assert len(delays) == 11 and 0 < delays[0] < delays[1] <= delays[9] <= 1
        assert delays[9] == delays[8] and delays[-1] == delays[0]
        assert len([line for line in log if line.startswith('listener_accept_retry')]) == 2
        assert 'sensitive address' not in str(log)

    asyncio.run(check())


def test_cancel_during_accept_backoff_stops_without_extra_retries(tmp_path):
    from windows.office_server import OfficeReceiver

    async def check():
        receiver = OfficeReceiver(tmp_path)
        attempts = []
        started = asyncio.Event()

        async def fail(_):
            attempts.append(1)
            started.set()
            raise ConnectionAbortedError()

        receiver._accept_socket = fail
        task = asyncio.create_task(receiver._accept())
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert attempts == [1] and not receiver._connections

    asyncio.run(check())


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows AcceptEx')
def test_reset_in_windows_accept_queue_does_not_strand_next_tls_client(service):
    receiver, connect, _, captures, inputs, _, _ = service
    entered, release = threading.Event(), threading.Event()

    def pause():
        entered.set()
        release.wait(3)

    # Keep one accept pending while two more loopback sockets queue and close.
    # Windows may surface a queued reset from sock_accept itself (WinError 64).
    receiver._loop.call_soon_threadsafe(pause)
    try:
        assert entered.wait(2)
        for _ in range(3):
            with socket.create_connection(('127.0.0.1', receiver.port), timeout=1) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('HH', 1, 0))
    finally:
        release.set()
    with connect() as sock:
        assert until(sock, 'hello')['nonce']
    assert not receiver._accept_task.done()
    assert captures == inputs == []


def test_capture_private_worker_is_lazy_serialized_and_close_nonblocking(monkeypatch):
    assert importlib.util.find_spec('windows.office_capture') is not None, 'Office capture is missing'
    import windows.office_capture as module
    calls = []
    def grab(source):
        calls.append(threading.get_ident())
        return Image.new('RGB', (2, 2)), (0, 0, False)
    monkeypatch.setattr(module, '_grab', grab)
    capture = module.OfficeCapture()
    assert not calls
    async def run():
        await capture.read()
        await capture.read()
    asyncio.run(run())
    assert len(calls) == 2 and len(set(calls)) == 1
    capture.close()
    assert capture._thread.daemon

def test_framing_limits_and_duplicate_json_fail_closed(service):
    _, connect, _, captures, _, _, _ = service
    for raw in (struct.pack('!I', 0), struct.pack('!I', 32770), struct.pack('!I', 2) + b'F0',
                struct.pack('!I', 30) + b'J{"type":"auth","type":"auth"}'):
        with connect() as sock:
            until(sock, 'hello')
            sock.sendall(raw)
            assert until(sock, 'error')['code'] < 0
    assert not captures


@pytest.mark.parametrize('host,port,eligible', [
    ('127.0.0.1', 0, True), ('::1', 0, True), ('127.0.0.1', 47993, False),
    (None, 0, False), ('0.0.0.0', 0, False), ('192.0.2.1', 0, False)])
def test_posix_reuse_is_limited_to_ephemeral_local_tests(tmp_path, monkeypatch, host, port, eligible):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import windows.office_server as module

    # Exercise the POSIX option decision without binding any of these addresses.
    receiver = module.OfficeReceiver(tmp_path, host=host, port=port)
    listener = Mock()
    monkeypatch.setattr(module, 'os', SimpleNamespace(name='posix'))
    receiver._set_bind_options(listener)
    if eligible:
        listener.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.reset_mock()
        receiver.port = 54321  # The OS resolved port zero on the first start.
        receiver._set_bind_options(listener)
        listener.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    else:
        listener.setsockopt.assert_not_called()


def test_active_loopback_listener_rejects_a_second_owner(service):
    receiver = service[0]
    if sys.platform == 'win32':
        assert receiver._listener.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE)
        assert not receiver._listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
    else:
        assert receiver._listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
        with pytest.raises(OSError):
            other.bind(('127.0.0.1', receiver.port))


def test_restart_and_disconnect_cancel_capture_read(service):
    receiver, connect, auth, captures, inputs, _, _ = service
    initial_port = receiver.port
    receiver.stop()
    receiver.stop()
    receiver.start()
    assert initial_port == receiver.port
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        receive(sock)
        receiver.stop()
        assert captures[0].closed
        assert inputs[0].released.wait(1)
    receiver.start()
    assert initial_port == receiver.port
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        send(sock, {'type': 'stop'})


def test_capture_close_does_not_wait_for_blocked_os_call(monkeypatch):
    import windows.office_capture as module
    entered, leave = threading.Event(), threading.Event()
    def grab(source):
        entered.set()
        leave.wait(3)
        return Image.new('RGB', (2, 2)), (0, 0, False)
    monkeypatch.setattr(module, '_grab', grab)
    capture = module.OfficeCapture()
    async def run():
        task = asyncio.create_task(capture.read())
        while not entered.is_set():
            await asyncio.sleep(.001)
        start = time.monotonic()
        capture.close()
        assert time.monotonic() - start < .1
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(run())
    finally:
        leave.set()

def test_authentication_absolute_deadline_and_invalid_signature(service, monkeypatch):
    import windows.office_server as module
    _, connect, auth, captures, _, _, _ = service
    monkeypatch.setattr(module, 'IO_TIMEOUT', .2)
    with connect() as sock:
        until(sock, 'hello')
        assert until(sock, 'error')['code'] == -5
    with connect() as sock:
        value = auth(sock, {'signature': b64(b'bad signature')})
        assert until(sock, 'error')['code'] == -2
    assert not captures


def test_rate_limit_releases_without_logging_input(service):
    _, connect, auth, _, inputs, _, _ = service
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        packet = b'J{"type":"move","dx":0,"dy":0}'
        sock.sendall((struct.pack('!I', len(packet)) + packet) * 501)
        assert until(sock, 'error')['code'] < 0
        assert inputs[0].released.wait(2)


def test_input_queue_discards_pending_work_and_releases_on_same_worker():
    from windows.office_server import _InputWorker
    entered, unblock, released = threading.Event(), threading.Event(), threading.Event()
    calls = []
    class BlockingInput:
        def apply(self, event):
            calls.append(('apply', threading.get_ident()))
            entered.set()
            unblock.wait(2)
        def request_stop(self):
            unblock.set()
        def release_all(self):
            calls.append(('release', threading.get_ident()))
            released.set()
    worker = _InputWorker(BlockingInput)
    worker.apply({'type': 'move', 'dx': 1, 'dy': 0})
    assert entered.wait(1)
    for _ in range(128):
        worker.apply({'type': 'move', 'dx': 1, 'dy': 0})
    with pytest.raises(Exception, match='Input queue full'):
        worker.apply({'type': 'move', 'dx': 1, 'dy': 0})
    worker.close()
    assert released.wait(1)
    assert [item[0] for item in calls] == ['apply', 'release']
    assert len({item[1] for item in calls}) == 1


def test_office_log_is_bounded_and_has_only_selected_events(service, monkeypatch):
    import windows.office_server as module
    receiver, _, _, _, _, _, path = service
    monkeypatch.setattr(module, 'MAX_LOG', 100)
    # Replace existing startup record so both current and retained logs use test cap.
    (path / 'office.log').write_text('')
    for _ in range(100):
        receiver._log('session_closed')
    assert (path / 'office.log').stat().st_size <= 100
    assert (path / 'office.log.1').stat().st_size <= 100
    assert len(list(path.glob('office.log*'))) == 2

@pytest.fixture
def java_classes(tmp_path):
    project = Path(__file__).resolve().parents[1]
    classes = tmp_path / 'java-office'
    classes.mkdir()
    java = Path('C:/Program Files/Java/jdk-21/bin')
    source = project / 'android/app/src/main/java/com/limelight/control'
    subprocess.run([str(java / 'javac.exe'), '-encoding', 'UTF-8', '-d', str(classes),
                    str(source / 'OfficeFrame.java'), str(source / 'OfficeAuth.java'), str(source / 'OfficeVideoFrame.java'),
                    str(project / 'tests/java/OfficeFrameTest.java'), str(project / 'tests/java/OfficeAuthTest.java'),
                    str(project / 'tests/java/OfficeVideoFrameTest.java')],
                   check=True, capture_output=True, timeout=30)
    def run(name, *args):
        result = subprocess.run([str(java / 'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(classes), name,
                                 *(str(arg) for arg in args)], check=True, capture_output=True, timeout=10)
        return result.stdout.decode('utf-8')
    return run


def test_java_signature_authenticates_actual_python_tls_session(service, java_classes):
    _, connect, _, _, inputs, _, path = service
    with connect() as sock:
        hello = until(sock, 'hello')
        nonce = path / 'nonce.txt'
        nonce.write_text(hello['nonce'], encoding='ascii')
        auth = java_classes('OfficeAuthTest', path / 'host.der', path / 'client.der', path / 'client.pk8', nonce)
        send(sock, json.loads(auth))
        assert until(sock, 'ready')['width'] == 80
        receive(sock)
        send(sock, {'type': 'stop'})
        assert inputs[0].released.wait(2)


def test_python_png_cache_scroll_and_multichunk_frames_parse_in_java(java_classes, tmp_path):
    from windows.office_delta import TileEncoder
    e = TileEncoder()
    image = Image.frombytes('RGB', (1024, 768), random.Random(20).randbytes(1024 * 768 * 3))
    chunks = e.encode(image, (100, 200, True))
    assert len(chunks) > 1
    moved = Image.new('RGB', image.size, 'white')
    moved.paste(image.crop((0, 40, 1024, 768)), (0, 0))
    chunks.extend(e.encode(moved, (100, 200, True)))
    chunks.extend(e.encode(image, (100, 200, True)))
    copies = references = 0
    for index, chunk in enumerate(chunks):
        path = tmp_path / ('frame-' + str(index) + '.bin')
        path.write_bytes(chunk)
        value = json.loads(java_classes('OfficeFrameTest', path))
        assert value['width'] == 1024 and value['height'] == 768
        assert value['cursorX'] == 100 and value['cursorY'] == 200 and value['cursorVisible']
        copies += len(value['copies'])
        references += sum(patch[-1] == 0 for patch in value['patches'])
    assert copies > 0 and references > 0

def test_slow_initial_encoder_does_not_delay_revocation_or_stop(service, monkeypatch):
    import windows.office_server as module
    receiver, connect, auth, captures, inputs, paired, _ = service
    entered, unblock = threading.Event(), threading.Event()
    real = module.TileEncoder
    class SlowEncoder:
        def __init__(self):
            self.real = real()
        def encode(self, image, cursor):
            entered.set()
            unblock.wait(4)
            return self.real.encode(image, cursor)
    monkeypatch.setattr(module, 'TileEncoder', SlowEncoder)
    try:
        with connect() as sock:
            auth(sock)
            assert entered.wait(1)
            paired(False)
            assert inputs[0].released.wait(2.5), 'initial encoder blocked authorization revocation'
            assert captures[0].closed
        paired(True)
        entered.clear()
        with connect() as sock:
            auth(sock)
            assert entered.wait(1)
            start = time.monotonic()
            receiver.stop()
            assert time.monotonic() - start < 1
            assert inputs[-1].released.wait(1)
    finally:
        unblock.set()


def test_initial_capture_is_supervised_for_revocation(service):
    receiver, connect, auth, _, inputs, paired, _ = service
    entered = threading.Event()
    class SlowCapture(FakeCapture):
        async def read(self):
            entered.set()
            await asyncio.sleep(10)
            return await super().read()
    receiver.capture_factory = SlowCapture
    with connect() as sock:
        auth(sock)
        assert entered.wait(1)
        paired(False)
        assert inputs[0].released.wait(2.5), 'initial capture skipped authorization revocation'

def test_busy_claim_is_held_until_owned_input_has_finished_releasing(service):
    receiver, connect, auth, _, inputs, _, _ = service
    release_entered, release_allowed = threading.Event(), threading.Event()
    class SlowRelease(FakeInput):
        def release_all(self):
            release_entered.set()
            release_allowed.wait(3)
            super().release_all()
    target = SlowRelease()
    receiver.input_factory = lambda: target
    try:
        with connect() as first:
            auth(first)
            until(first, 'ready')
            receive(first)
            send(first, {'type': 'stop'})
            assert release_entered.wait(1)
            with connect() as second:
                auth(second)
                assert until(second, 'error')['code'] == -3
            release_allowed.set()
            assert target.released.wait(1)
    finally:
        release_allowed.set()


def test_first_legal_input_can_arrive_before_initial_drain_callback_returns(service, monkeypatch):
    receiver, connect, auth, _, inputs, _, _ = service
    real_write = receiver._write
    sent = threading.Event()
    async def delayed_return(writer, lock, typ, value, **kwargs):
        await real_write(writer, lock, typ, value, **kwargs)
        if typ == b'F':
            sent.set()
            await asyncio.sleep(1)
    monkeypatch.setattr(receiver, '_write', delayed_return)
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        assert receive(sock)[0] == b'F'
        assert sent.wait(.5)
        send(sock, {'type':'move','dx':1,'dy':2})
        deadline = time.monotonic()+.5
        while not inputs[0].events and time.monotonic()<deadline:
            time.sleep(.01)
        assert inputs[0].events == [{'type':'move','dx':1,'dy':2}], 'legal first input raced initial readiness'

def test_initial_frame_backpressure_does_not_delay_revocation_cleanup(service, monkeypatch):
    receiver, connect, auth, captures, inputs, paired, _ = service
    original = receiver._write
    entered = threading.Event()
    async def stalled(writer, lock, typ, value, **kwargs):
        if typ == b'F':
            async with lock:
                entered.set()
                await asyncio.sleep(10)
        else:
            await original(writer, lock, typ, value)
    monkeypatch.setattr(receiver, '_write', stalled)
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        assert entered.wait(1)
        paired(False)
        assert inputs[0].released.wait(2)
        assert captures[0].closed


def test_silent_peer_timeout_releases_owned_input_even_when_static_writes_succeed(service, monkeypatch):
    import windows.office_server as module
    monkeypatch.setattr(module, 'HEARTBEAT_INTERVAL', .05, raising=False)
    monkeypatch.setattr(module, 'PEER_TIMEOUT', .2, raising=False)
    _, connect, auth, captures, inputs, _, _ = service
    with connect() as sock:
        auth(sock); until(sock, 'ready'); receive(sock)
        send(sock, {'type':'key','code':17,'down':True})
        deadline=time.monotonic()+.5
        while not inputs[0].events and time.monotonic()<deadline: time.sleep(.01)
        assert inputs[0].events
        assert inputs[0].released.wait(1), 'silent peer retained held input despite no heartbeat response'
        assert captures[0].closed


def test_pong_keeps_idle_session_alive_without_becoming_os_input(service, monkeypatch):
    import windows.office_server as module
    monkeypatch.setattr(module, 'HEARTBEAT_INTERVAL', .05, raising=False)
    monkeypatch.setattr(module, 'PEER_TIMEOUT', .2, raising=False)
    _, connect, auth, captures, inputs, _, _ = service
    with connect() as sock:
        auth(sock); until(sock, 'ready'); receive(sock)
        for _ in range(6):
            until(sock,'ping')
            send(sock,{'type':'pong'})
        assert not captures[0].closed and not inputs[0].released.is_set()
        assert inputs[0].events==[]
        send(sock, {'type':'stop'})
        assert inputs[0].released.wait(1)


def test_adaptive_negotiation_first_video_and_render_ack_never_dispatches_input(service):
    _, connect, auth, _, inputs, _, _ = service
    with connect() as sock:
        auth(sock, {'codec': 'adaptive-v1'})
        assert until(sock, 'ready')['codec'] == 'adaptive-v1'
        kind, body = receive(sock)
        assert kind == b'V'
        sequence = struct.unpack_from('!I', body, 2)[0]
        send(sock, {'type': 'ack', 'sequence': sequence})
        kind, reset = receive(sock)
        assert kind == b'F' and reset[1] & 1
        send(sock, {'type': 'ack', 'sequence': struct.unpack_from('!I', reset, 2)[0]})
        send(sock, {'type': 'stop'})
        assert inputs[0].released.wait(1)
        assert inputs[0].events == []


@pytest.mark.parametrize('codec', ['png-tiles', 'adaptive-v5', 'input-v1', None, {}, 1, ['adaptive-v1']])
def test_auth_rejects_every_codec_except_exact_adaptive_scalar(service, codec):
    _, connect, auth, captures, _, _, _ = service
    with connect() as sock:
        auth(sock, {'codec': codec})
        assert until(sock, 'error')['code'] < 0
    assert captures == []


@pytest.mark.parametrize('ack', [
    {'type': 'ack', 'sequence': True}, {'type': 'ack', 'sequence': -1},
    {'type': 'ack', 'sequence': 4294967296}, {'type': 'ack', 'sequence': 1.0},
    {'type': 'ack', 'sequence': 1, 'extra': 0}, {'type': 'ack'},
    {'type': 'ack', 'sequence': 777},
])
def test_invalid_render_ack_disconnects_and_releases_without_os_input(service, ack):
    _, connect, auth, _, inputs, _, _ = service
    with connect() as sock:
        auth(sock, {'codec': 'adaptive-v1'})
        until(sock, 'ready')
        assert receive(sock)[0] == b'V'
        send(sock, ack)
        assert until(sock, 'error')['code'] < 0
        assert inputs[0].released.wait(1) and inputs[0].events == []


def test_render_ack_shares_500_message_rate_limit(service):
    _, connect, auth, _, inputs, _, _ = service
    with connect() as sock:
        auth(sock, {'codec': 'adaptive-v1'})
        until(sock, 'ready')
        _, body = receive(sock)
        seq = struct.unpack_from('!I', body, 2)[0]
        packet = b'J' + json.dumps({'type': 'ack', 'sequence': seq}).encode()
        sock.sendall((struct.pack('!I', len(packet)) + packet) * 501)
        assert until(sock, 'error')['code'] < 0
        assert inputs[0].released.wait(1) and not inputs[0].events


def test_missing_render_ack_times_out_even_with_heartbeat_and_releases(service, monkeypatch):
    import windows.office_adaptive as module
    import windows.office_server as server
    monkeypatch.setattr(module, 'ACK_TIMEOUT', .15)
    monkeypatch.setattr(server, 'HEARTBEAT_INTERVAL', .02)
    _, connect, auth, captures, inputs, _, path = service
    with connect() as sock:
        auth(sock, {'codec': 'adaptive-v1'})
        until(sock, 'ready')
        assert receive(sock)[0] == b'V'
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            kind, value = receive(sock)
            if kind == b'J' and value['type'] == 'ping':
                send(sock, {'type': 'pong'})
            elif kind == b'J' and value['type'] == 'error':
                assert value['code'] == -5
                break
        else:
            pytest.fail('render ACK did not time out')
        assert inputs[0].released.wait(1) and captures[0].closed
        assert 'stage=ack code=-5 class=TimeoutError' in (path / 'office.log').read_text()


def test_capture_failure_logs_fixed_stage_code_class_without_exception_text(service):
    receiver, connect, auth, _, inputs, _, path = service
    class FailedCapture(FakeCapture):
        async def read(self):
            raise RuntimeError('secret desktop data / certificate')
    receiver.capture_factory = FailedCapture
    with connect() as sock:
        auth(sock, {'codec': 'adaptive-v1'})
        assert until(sock, 'error')['code'] == -1
        assert inputs[0].released.wait(1)
    log = (path / 'office.log').read_text()
    assert 'stage=capture code=-1 class=RuntimeError' in log
    assert 'secret desktop data' not in log and 'certificate' not in log


def test_adaptive_worker_uses_feedback_policy_on_its_single_encoder_thread(monkeypatch):
    import windows.office_server as module
    observed = []
    real = module.AdaptiveEncoder
    class ObservedEncoder(real):
        def encode(self, image, cursor):
            observed.append((threading.get_ident(), self.policy, self.policy.settings()))
            return super().encode(image, cursor)
    monkeypatch.setattr(module, 'AdaptiveEncoder', ObservedEncoder)
    worker = module._EncoderWorker(adaptive=True, max_fps=60)
    async def run():
        try:
            await worker.encode(Image.new('RGB', (80, 80), 'red'), (0, 0, False))
            worker.policy.drained(100000, .5)
            await worker.encode(Image.new('RGB', (80, 80), 'blue'), (0, 0, False))
        finally:
            worker.close()
    asyncio.run(run())
    assert len(observed) == 2 and len({entry[0] for entry in observed}) == 1
    assert observed[0][0] != threading.get_ident()
    assert all(entry[1] is worker.policy for entry in observed)
    assert observed[1][2][1] < observed[0][2][1]


def test_frame_writer_allows_progress_beyond_one_drain_timeout_and_queues_ready_last(monkeypatch):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .05)
    class ProgressWriter:
        def __init__(self):
            self.blocks = []
        def write(self, data):
            self.blocks.append(bytes(data))
        async def drain(self):
            await asyncio.sleep(.02)
    writer = ProgressWriter()
    receiver = module.OfficeReceiver('.')
    body = bytes(65536)
    seen = []
    async def run():
        start = time.monotonic()
        await receiver._write(writer, asyncio.Lock(), b'V', body,
                              queued=lambda: seen.append(sum(map(len, writer.blocks))))
        assert time.monotonic() - start > .05
    asyncio.run(run())
    assert max(map(len, writer.blocks)) <= 16384
    assert b''.join(writer.blocks) == struct.pack('!I', len(body) + 1) + b'V' + body
    assert seen == [len(body) + 5]


def test_frame_writer_has_finite_total_budget_even_with_continuous_progress(monkeypatch, tmp_path):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .05)
    monkeypatch.setattr(module, 'FRAME_WRITE_TIMEOUT', .065, raising=False)
    class SlowWriter:
        def write(self, data):
            pass
        async def drain(self):
            await asyncio.sleep(.02)
    async def run():
        with pytest.raises(module._StageFailure) as caught:
            await module.OfficeReceiver(tmp_path)._write(SlowWriter(), asyncio.Lock(), b'F', bytes(131072))
        assert caught.value.stage == 'frame_send'
        assert isinstance(caught.value.error, asyncio.TimeoutError)
    asyncio.run(run())


def test_continuity_defaults_keep_auth_strict_and_media_waits_finite():
    import windows.office_server as module
    from windows.office_adaptive import ACK_TIMEOUT
    assert module.IO_TIMEOUT == 5
    assert module.FRAME_WRITE_TIMEOUT == 120
    assert module.MEDIA_STALL_TIMEOUT == 20
    assert module.MEDIA_POLL_INTERVAL == .25
    assert ACK_TIMEOUT == 120


def test_one_pending_drain_survives_old_deadline_with_observed_buffer_progress(monkeypatch):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .03)
    monkeypatch.setattr(module, 'MEDIA_STALL_TIMEOUT', .08, raising=False)
    monkeypatch.setattr(module, 'MEDIA_POLL_INTERVAL', .01, raising=False)
    class ProgressTransport:
        def get_write_buffer_size(self):
            return max(0, 16000 - int((time.monotonic() - writer.started) / .02) * 2000)
    class ProgressWriter:
        def __init__(self):
            self.transport = ProgressTransport()
            self.calls = 0
        def write(self, data):
            self.started = time.monotonic()
        async def drain(self):
            self.calls += 1
            await asyncio.sleep(.14)
    writer = ProgressWriter()
    async def run():
        await module.OfficeReceiver('.')._write(writer, asyncio.Lock(), b'V', bytes(100))
    asyncio.run(run())
    assert writer.calls == 1, 'polling must not restart drain or queue another waiter'


@pytest.mark.parametrize('has_transport', [False, True])
def test_media_drain_without_progress_times_out_and_cancels_pending_task(monkeypatch, tmp_path, has_transport):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .01)
    monkeypatch.setattr(module, 'MEDIA_STALL_TIMEOUT', .06, raising=False)
    monkeypatch.setattr(module, 'MEDIA_POLL_INTERVAL', .01, raising=False)
    class FixedTransport:
        def get_write_buffer_size(self):
            return 1234
    class StalledWriter:
        def __init__(self):
            self.cancelled = False
            if has_transport:
                self.transport = FixedTransport()
        def write(self, data):
            pass
        async def drain(self):
            try:
                await asyncio.Future()
            finally:
                self.cancelled = True
    writer = StalledWriter()
    async def run():
        start = time.monotonic()
        with pytest.raises(module._StageFailure) as caught:
            await module.OfficeReceiver(tmp_path)._write(writer, asyncio.Lock(), b'F', b'synthetic-secret')
        assert .05 <= time.monotonic() - start < .5
        assert isinstance(caught.value.error, asyncio.TimeoutError)
        assert writer.cancelled
    asyncio.run(run())
    log = (tmp_path / 'office.log').read_text()
    buffer = 1234 if has_transport else -1
    assert f'media_write_failed kind=F total_bytes=21 queued_bytes=21 buffer_bytes={buffer} elapsed_ms=' in log
    assert 'synthetic-secret' not in log


def test_media_drain_total_deadline_wins_even_with_continuous_buffer_progress(monkeypatch, tmp_path):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .01)
    monkeypatch.setattr(module, 'FRAME_WRITE_TIMEOUT', .09)
    monkeypatch.setattr(module, 'MEDIA_STALL_TIMEOUT', .05, raising=False)
    monkeypatch.setattr(module, 'MEDIA_POLL_INTERVAL', .01, raising=False)
    class ProgressWriter:
        def __init__(self):
            self.transport = self
            self.buffer = 1000
            self.cancelled = False
        def get_write_buffer_size(self):
            self.buffer -= 1
            return self.buffer
        def write(self, data):
            pass
        async def drain(self):
            try:
                await asyncio.Future()
            finally:
                self.cancelled = True
    writer = ProgressWriter()
    async def run():
        start = time.monotonic()
        with pytest.raises(module._StageFailure):
            await module.OfficeReceiver(tmp_path)._write(writer, asyncio.Lock(), b'V', bytes(100))
        assert .08 <= time.monotonic() - start < .5
        assert writer.cancelled
    asyncio.run(run())


def test_cancelling_media_write_cancels_its_single_drain_and_releases_lock(monkeypatch, tmp_path):
    import windows.office_server as module
    entered = asyncio.Event()
    class StalledWriter:
        def __init__(self):
            self.cancelled = False
        def write(self, data):
            pass
        async def drain(self):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                self.cancelled = True
    writer = StalledWriter()
    async def run():
        lock = asyncio.Lock()
        task = asyncio.create_task(module.OfficeReceiver(tmp_path)._write(writer, lock, b'F', bytes(100)))
        await entered.wait()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert writer.cancelled and not lock.locked()
    asyncio.run(run())


@pytest.mark.parametrize('send_pong', [False, True])
def test_media_held_lock_does_not_block_peer_lease_checks_or_independent_pong(service, monkeypatch, send_pong):
    import windows.office_server as module
    monkeypatch.setattr(module, 'HEARTBEAT_INTERVAL', .02)
    monkeypatch.setattr(module, 'PEER_TIMEOUT', .15)
    receiver, connect, auth, _, inputs, _, _ = service
    entered = threading.Event()
    original = receiver._write
    frame_count = 0
    class MovingCapture(FakeCapture):
        async def read(self):
            image, _ = await super().read()
            return image, (self.reads % 80, 0, True)
    receiver.capture_factory = MovingCapture
    async def blocked_media(writer, lock, typ, value, **kwargs):
        nonlocal frame_count
        if typ == b'F':
            frame_count += 1
            if frame_count >= 2:
                async with lock:
                    entered.set()
                    await asyncio.Future()
        await original(writer, lock, typ, value, **kwargs)
    monkeypatch.setattr(receiver, '_write', blocked_media)
    with connect() as sock:
        auth(sock)
        until(sock, 'ready')
        assert receive(sock)[0] == b'F'
        send(sock, {'type': 'key', 'code': 17, 'down': True})
        assert entered.wait(1)
        if send_pong:
            for _ in range(12):
                send(sock, {'type': 'pong'})
                time.sleep(.03)
            assert not inputs[0].released.is_set(), 'independent pong must preserve the lease during media backpressure'
            assert inputs[0].events == [{'type': 'key', 'code': 17, 'down': True}]
            send(sock, {'type': 'stop'})
        assert inputs[0].released.wait(.6), 'media lock blocked peer timeout and held-key release'


def test_json_write_keeps_strict_auth_drain_timeout(monkeypatch):
    import windows.office_server as module
    monkeypatch.setattr(module, 'IO_TIMEOUT', .03)
    class Writer:
        def write(self, data):
            pass
        async def drain(self):
            await asyncio.Future()
    async def run():
        with pytest.raises(asyncio.TimeoutError):
            await module.OfficeReceiver('.')._write(Writer(), asyncio.Lock(), b'J', {'type': 'hello'})
    asyncio.run(run())


def test_slow_media_logs_only_numeric_progress_at_most_once_per_ten_seconds(monkeypatch):
    import types
    import windows.office_server as module
    clock = [0.0]
    monkeypatch.setattr(module, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], perf_counter=lambda: clock[0]))
    completed = asyncio.Event()
    class Writer:
        def __init__(self):
            self.transport = self
        def get_write_buffer_size(self):
            return 100000 - int(clock[0] * 100)
        def write(self, data):
            pass
        async def drain(self):
            await completed.wait()
    async def wait(tasks, timeout):
        assert 0 < timeout <= .25
        clock[0] += timeout
        if clock[0] >= 35:
            completed.set()
        await asyncio.sleep(0)
        done = {task for task in tasks if task.done()}
        return done, set(tasks) - done
    monkeypatch.setattr(module.asyncio, 'wait', wait)
    receiver = module.OfficeReceiver('.')
    events = []
    monkeypatch.setattr(receiver, '_log', events.append)
    asyncio.run(receiver._write(Writer(), asyncio.Lock(), b'V', b'synthetic-secret'))
    assert len(events) == 3
    elapsed = []
    for event in events:
        assert event.startswith('media_write_slow kind=V total_bytes=21 queued_bytes=21 buffer_bytes=')
        assert 'synthetic-secret' not in event
        elapsed.append(int(event.split('elapsed_ms=')[1]))
    assert all(later - earlier >= 10000 for earlier, later in zip(elapsed, elapsed[1:]))
