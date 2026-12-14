"""TLS pacing before Handy authentication, using isolated loopback identities."""
import asyncio
from contextlib import contextmanager
from hashlib import sha256
import json
import socket
import ssl
import time

import pytest

from tests.pc_synthetic_host import SyntheticReceiver
from tests.test_office_server import service, until
from tests.test_pc_remote import wait_for
from windows import office_server as office


@pytest.fixture
def short(monkeypatch):
    # Preserve enough time between deadlines even under load.
    monkeypatch.setattr(office, 'IO_TIMEOUT', .4)
    monkeypatch.setattr(office, 'TLS_HANDSHAKE_TIMEOUT', 2.5)


def test_client_hello_does_not_extend_application_authentication():
    assert office.IO_TIMEOUT == 5
    assert office.TLS_HANDSHAKE_TIMEOUT == 10


@contextmanager
def start(receiver, version=ssl.TLSVersion.TLSv1_2, *, name=None, send=True):
    context = ssl.create_default_context(cafile=str(receiver.data/'credentials'/'cert.pem'))
    context.check_hostname = False
    context.minimum_version = context.maximum_version = version
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing, server_hostname=name)
    with pytest.raises(ssl.SSLWantReadError):
        tls.do_handshake()
    first = outgoing.read()
    with socket.create_connection((receiver.host, receiver.port), timeout=4) as raw:
        if send:
            raw.sendall(first)
        yield raw, tls, incoming, outgoing, first


def complete(stream):
    raw, tls, incoming, outgoing, _ = stream

    def flush():
        if outgoing.pending:
            raw.sendall(outgoing.read())

    def feed():
        flush()
        data = raw.recv(65536)
        assert data
        incoming.write(data)

    while True:
        try:
            tls.do_handshake()
            flush()
            break
        except ssl.SSLWantReadError:
            feed()
    packet = bytearray()
    while len(packet) < 4 or len(packet) < 4 + int.from_bytes(packet[:4], 'big'):
        try:
            data = tls.read(65536)
            assert data
            packet.extend(data)
        except ssl.SSLWantReadError:
            feed()
    assert packet[4:5] == b'J'
    message = json.loads(packet[5:])
    assert message['type'] == 'hello'
    assert message['host'] == sha256(tls.getpeercert(binary_form=True)).hexdigest()
    assert len(message['nonce']) == 43


def ended(raw):
    try:
        assert raw.recv(1) == b''
    except (ConnectionAbortedError, ConnectionResetError):
        pass


@pytest.mark.parametrize('version', [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
@pytest.mark.parametrize('name', [None, 'localhost'])
def test_slow_reply_after_client_hello_can_finish_without_pairing(service, short, version, name):
    receiver, _, _, captures, inputs, _, data = service
    with start(receiver, version, name=name) as stream:
        wait_for(lambda: receiver._tls_counts['tls_extended'] == 1)
        complete(stream)
    wait_for(lambda: not receiver._connections)
    assert receiver._tls_counts == {'client_hello': 1, 'tls_extended': 1}
    assert not receiver.pc_pairs.reviews() and not captures and not inputs
    assert 'localhost' not in (data/'office.log').read_text()


@pytest.mark.parametrize('partial', [False, True])
def test_one_slow_socket_cannot_extend_a_parallel_probe(service, short, partial):
    receiver, connect, _, captures, inputs, _, _ = service
    with start(receiver, send=False) as probe, start(receiver) as slow:
        if partial:
            probe[0].sendall(probe[-1][:9])
        ended(probe[0])
        wait_for(lambda: receiver._tls_counts['tls_extended'] == 1)
        assert receiver._tls_counts['client_hello'] == 1
        complete(slow)
    wait_for(lambda: not receiver._connections)
    with connect() as sock:
        assert until(sock, 'hello')['host']
    assert receiver._tls_counts == {'client_hello': 2, 'tls_extended': 1}
    assert not receiver.pc_pairs.reviews() and not captures and not inputs


def test_incomplete_handshake_has_a_final_deadline_and_frees_the_slot(service, short, monkeypatch):
    receiver, connect, _, captures, inputs, _, _ = service
    monkeypatch.setattr(office, 'TLS_HANDSHAKE_TIMEOUT', 1.2)
    with start(receiver) as stream:
        raw = stream[0]
        assert raw.recv(65536)
        wait_for(lambda: not receiver._connections, seconds=3)
        assert receiver._tls_counts['tls_extended'] == 1
    with connect() as sock:
        assert until(sock, 'hello')['host']
    assert not captures and not inputs


def test_shutdown_during_extended_handshake_does_not_wait_for_the_deadline(service, short):
    receiver, _, _, captures, inputs, _, _ = service
    with start(receiver):
        wait_for(lambda: receiver._tls_counts['tls_extended'] == 1)
        now = time.monotonic()
        receiver.stop()
        assert time.monotonic() - now < 1.8
    assert not receiver._connections and not captures and not inputs


def test_both_diagnostic_legs_have_separate_counts_and_no_identity_requests(service, short, tmp_path):
    bind = service[0].host
    folder = tmp_path/'diagnostic'
    folder.mkdir()
    receiver = SyntheticReceiver(folder, bind, bind, port=0)
    receiver.start()
    try:
        with socket.create_connection((bind, receiver.port), timeout=2):
            pass
        with start(receiver) as stream:
            wait_for(lambda: receiver.tally['tls_extended'] == 1)
            complete(stream)
        wait_for(lambda: not receiver._connections)
        assert receiver.tally['connections'] == 2
        assert receiver.tally['client_hello'] == receiver.tally['tls_extended'] == 1
        assert receiver.tally['hello'] == receiver.tally['hello_written'] == 1
        assert not any(receiver.tally[k] for k in ('requests', 'paired', 'ready', 'ack'))
        assert not receiver.done_at and not receiver.pc_pairs.reviews()
    finally:
        receiver.stop()


def test_tls_success_is_not_proof_the_hello_was_written(service, tmp_path):
    class Writer:
        def write(self, data):
            raise ConnectionResetError('synthetic close')

    bind = service[0].host
    folder = tmp_path/'diagnostic'
    folder.mkdir()
    receiver = SyntheticReceiver(folder, bind, bind, port=0)

    async def check():
        with pytest.raises(ConnectionResetError):
            await receiver._write(Writer(), asyncio.Lock(), b'J', {'type': 'hello'})

    asyncio.run(check())
    assert receiver.tally == {'hello': 1}
