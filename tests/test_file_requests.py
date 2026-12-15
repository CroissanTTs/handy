"""Real TLS, disposable certificates, synthetic devices and scratch files only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from tests.test_office_server import b64, receive, send, service, until
from tests.test_pc_permissions import scoped, change
from tests.test_pc_remote import wait_for
from windows import file_grants, file_requests, file_transfer, pc_client, pc_pairing


@pytest.fixture
def session(service, monkeypatch):
    receiver, *_, data = service
    receiver.file_requests = file_requests.Inbox()
    volume = data/'disposable volume'
    volume.mkdir()
    (volume/'项目').mkdir()
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    return receiver, volume


def phone(service):
    _, connect, *_, data = service
    sock = connect()
    hello = until(sock, 'hello')
    key = serialization.load_der_private_key((data/'client.pk8').read_bytes(), None)
    proof = ('LRO1\n' + hello['host'] + '\n' + hello['nonce'] + '\nfiles-v2').encode('ascii')
    send(sock, dict(type='auth', cert=b64((data/'client.der').read_bytes()), codec='files-v2',
                    signature=b64(key.sign(proof, padding.PKCS1v15(), hashes.SHA256()))))
    assert receive(sock)[1]['type'] == 'files'
    return sock


def respond(receiver, *, decision='read', requested=True, seconds=900):
    request = receiver.file_requests.current()
    assert request and request.writable is requested
    assert not receiver.file_requests.decide(request, 'write' if not requested else 'invalid', seconds)
    assert not receiver.file_requests.decide(request, decision, 0)
    assert receiver.file_requests.decide(request, decision, seconds)
    assert not receiver.file_requests.decide(request, decision, seconds)
    return request


@pytest.mark.parametrize('ask,decision,result,write', [
    (True, 'deny', 'denied', False), (False, 'read', 'granted', False),
    (True, 'read', 'granted', False), (True, 'write', 'granted', True)])
def test_android_full_host_consent_and_one_operation(service, session, ask, decision, result, write):
    receiver, volume = session
    mobile, = file_grants.paired_devices(receiver)
    old = receiver.file_grants.bind(mobile.cert, 'files-v2')
    with phone(service) as sock:
        send(sock, dict(type='request_access', writable=ask))
        assert receive(sock)[1] == dict(type='waiting')
        assert not receiver.file_grants.entries()
        old.check()
        assert receiver.file_requests.blocked.is_set()
        r = respond(receiver, decision=decision, requested=ask)
        assert receive(sock)[1] == dict(type='access', result=result, writable=write)
        assert not receiver.file_requests.decide(r, 'write', 3600)
    wait_for(lambda: not receiver.file_requests.blocked.is_set())
    with phone(service) as sock:
        send(sock, dict(type='roots'))
        assert receive(sock)[1]['id'] == 'transfer'
        if decision != 'deny':
            assert receive(sock)[1] == dict(type='root', id='V', name='V:\\', writable=write)
            with pytest.raises(PermissionError):
                old.check()
            assert receiver.file_grants.entries()[0][2] <= 900
        else:
            old.check()
        assert receive(sock)[1]['type'] == 'end'
    assert not service[3] and not service[4]
    assert not (volume/'项目'/'new').exists()
    assert 'synthetic phone' not in (service[-1]/'office.log').read_text('utf-8')


@pytest.mark.parametrize('revoke', [False, True])
def test_slow_approval_receipt_tracks_the_approved_generation(service, session, monkeypatch, revoke):
    receiver, _ = session
    original = receiver._write

    async def delay(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and isinstance(value, dict) and value.get('type') == 'access':
            if revoke:
                receiver.file_grants.revoke()
            await asyncio.sleep(1.1)  # exercise a full revocation tick after approving
        await original(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(receiver, '_write', delay)
    with phone(service) as sock:
        sock.settimeout(4)
        send(sock, dict(type='request_access', writable=True))
        assert receive(sock)[1]['type'] == 'waiting'
        respond(receiver, decision='write')
        receipt = receive(sock)[1]
        if revoke:
            assert receipt.get('code') == -4
        else:
            assert receipt == dict(type='access', result='granted', writable=True)


@pytest.mark.parametrize('body', [
    dict(type='request_access'), dict(type='request_access', writable=1),
    dict(type='request_access', writable='write'), dict(type='request_access', writable=False, seconds=3600),
    dict(type='request_access', writable=False, scope='device'),
    dict(type='request_access', writable=False, root='V')])
def test_no_remote_authorization_or_duration_fields(service, session, body):
    receiver, _ = session
    with phone(service) as sock:
        send(sock, body)
        assert receive(sock)[1] == dict(type='error', code=-7, message='invalid_request')
    assert not receiver.file_requests.current() and not receiver.file_grants.summary()


def test_no_ui_host_keeps_legacy_behavior(service):
    with phone(service) as sock:
        send(sock, dict(type='request_access', writable=True))
        assert receive(sock)[1] == dict(type='error', code=-7, message='invalid_request')


def test_cancel_removes_prompt_and_rejects_late_approval(service, session):
    receiver, _ = session
    with phone(service) as first:
        send(first, dict(type='request_access', writable=True))
        assert receive(first)[1]['type'] == 'waiting'
        request = receiver.file_requests.current()
        with phone(service) as second:
            send(second, dict(type='request_access', writable=False))
            assert receive(second)[1] == dict(type='access', result='busy', writable=False)
    wait_for(lambda: not receiver.file_requests.current())
    assert not receiver.file_requests.decide(request, 'write', 900)
    assert not receiver.file_grants.entries()


def test_revoke_all_or_replacement_invalidates_even_an_empty_original_grant(service, session):
    receiver, _ = session
    with phone(service) as sock:
        send(sock, dict(type='request_access', writable=True))
        assert receive(sock)[1]['type'] == 'waiting'
        receiver.file_grants.revoke()
        row = receiver.file_requests.current()
        if row:
            receiver.file_requests.decide(row, 'write', 900)
        reply = receive(sock)[1]
        assert reply.get('result') == 'denied' or reply.get('code') == -4
    assert not receiver.file_grants.entries()


@pytest.mark.parametrize('event', ['extra', 'expiry', 'unpair'])
def test_request_ends_without_a_grant(service, session, event):
    receiver, _ = session
    now = [100.]
    receiver.file_requests = file_requests.Inbox(clock=lambda: now[0])
    with phone(service) as sock:
        send(sock, dict(type='request_access', writable=True))
        assert receive(sock)[1]['type'] == 'waiting'
        row = receiver.file_requests.current()
        if event == 'extra':
            send(sock, dict(type='roots'))
            wait_for(lambda: not receiver.file_requests.current())
        elif event == 'expiry':
            now[0] += 61
            assert not receiver.file_requests.decide(row, 'write', 3600)
            assert receive(sock)[1] == dict(type='access', result='expired', writable=False)
        else:
            service[-2](False)
            receiver.file_requests.decide(row, 'write', 900)
            assert receive(sock)[1].get('code') == -4
    wait_for(lambda: not receiver.file_requests.blocked.is_set())
    assert not receiver.file_grants.entries()


@pytest.mark.parametrize('allow_files', [True, False])
def test_access_uses_original_peer_lease(service, session, allow_files):
    receiver, _ = session
    peer = scoped(service, pc_pairing.Access(files=allow_files))
    if not allow_files:
        with pytest.raises(pc_client.PeerError):
            peer.connect('files-v2')
        assert not receiver.file_requests.current()
        return
    with peer.connect('files-v2') as channel:
        channel.send(dict(type='request_access', writable=True))
        channel.receive('waiting')
        change(service, pc_pairing.Access())
        row = receiver.file_requests.current()
        if row:
            receiver.file_requests.decide(row, 'write', 900)
        with pytest.raises(pc_client.PeerError):
            channel.receive('access')
    assert not receiver.file_grants.entries()
