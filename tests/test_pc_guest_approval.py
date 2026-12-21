"""A signed guest hint can restrict pairing but cannot authorize a connection."""
from contextlib import contextmanager
import hashlib
import socket
import ssl
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from tests.test_ipad_windows_session import _Tablet, _present
from tests.test_office_server import receive, send, service
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from tests.test_temporary_share import session
from windows import device_names, pc_pairing as pairs


GUESTS = ('Handy Apple Guest', 'Handy Windows Guest', 'Handy Android Guest')
AWARE = (*GUESTS, 'Handy Apple', 'Handy Windows - Studio 3', 'Handy Android v2')
LEGACY = ('Handy Android', 'Handy Windows', 'Handy Windows - ', 'Handy Apple 2', 'Studio 3')


@contextmanager
def signed_request(server, key, name, *, signed_as=None, codec='pair'):
    assert server.host == '127.0.0.1'
    tls = ssl.create_default_context(cafile=str(server.data / 'credentials/cert.pem'))
    tls.check_hostname = False  # One generated test certificate, no DNS identity.
    if codec in ('adaptive-v4', 'input-v1'):
        tls.set_alpn_protocols(['handy-pc-v4'])
    elif codec == device_names.CODEC:
        tls.set_alpn_protocols([device_names.ALPN])
    with socket.create_connection((server.host, server.port), timeout=3) as raw, \
            tls.wrap_socket(raw, server_hostname='localhost') as channel:
        kind, hello = receive(channel)
        assert kind == b'J' and hello['type'] == 'hello'
        assert hello['host'] == hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest()
        fields = ['LRPC1', hello['host'], hello['nonce'], codec, signed_as or name]
        request = dict(type='pc_auth', codec=codec, key=pairs.public_id(key), name=name)
        if codec == 'input-v1':
            request['session'] = 'a' * 43
            fields.append(request['session'])
        send(channel, dict(request, signature=key.sign('\n'.join(fields).encode()).hex()))
        yield channel


def decide(server, name, allow):
    wait_for(server.pc_pairs.reviews)
    row, = server.pc_pairs.reviews()
    assert row['name'] == name
    assert server.pc_pairs.decide(row['id'], allow, access=pairs.Access())


@pytest.mark.parametrize('existing', [False, True])
def test_explicit_guest_never_enters_the_permanent_approval_list(service, existing):
    server = service[0]
    path = server.pc_pairs.path
    key = Ed25519PrivateKey.generate()
    before = None
    if existing:
        pairs.write_map(path, {pairs.public_id(key): dict(name='Desk')})
        before = path.read_bytes()
    for name in GUESTS:
        with signed_request(server, key, name) as channel:
            assert receive(channel) == (b'J', dict(type='denied', reason='temporary_required'))
        assert not server.pc_pairs.pending
        assert (path.read_bytes() if path.exists() else None) == before
    assert not service[3] and not service[4]


def test_guest_hint_only_interpreted_after_signature_check(service):
    server = service[0]
    key = Ed25519PrivateKey.generate()
    with signed_request(server, key, 'Handy Apple Guest', signed_as='Handy Apple') as channel:
        kind, result = receive(channel)
        assert kind == b'J' and result['type'] == 'error' and result['code'] == -2
    assert not server.pc_pairs.pending and not server.pc_pairs.devices()


@pytest.mark.parametrize('selected', [False, True])
def test_followup_guest_proof_cannot_use_a_persistent_identity(service, selected):
    full = pairs.Access(control=True, files=True, clipboard=True)
    if selected:
        server = session(service, full, selected=True, files='write')
        server.start()
    else:
        server = service[0]
        scoped(service, full)
    try:
        original = server.pc_pairs.path.read_bytes()
        key = pairs.identity(service[-1] / 'client', create=False)
        assert server.pc_pairs.require(bytes.fromhex(pairs.public_id(key))).view
        codecs = ['files-v1', 'files-v2', 'adaptive-v3', 'adaptive-v4', 'input-v1', 'clipboard-v1']
        if not selected:
            codecs.append(device_names.CODEC)  # all names rejected before auth in temporary sharing
        for index, codec in enumerate(codecs):
            with signed_request(server, key, GUESTS[index % len(GUESTS)], codec=codec) as channel:
                kind, result = receive(channel)
                assert kind == b'J' and result['type'] == 'error' and result['code'] == -4
        assert server.pc_pairs.path.read_bytes() == original
        assert not service[3] and not service[4]
    finally:
        if selected:
            server.stop()


def test_signed_selected_visit_cannot_accept_wrong_device_or_expand_to_other_channels(service):
    server = session(service, pairs.Access(control=True, files=True, clipboard=True), selected=True, files='write')
    server.start()
    try:
        name = pairs.ANDROID_SELECTED_VISIT
        selected = pairs.identity(service[-1] / 'client', create=False)
        other = Ed25519PrivateKey.generate()
        for key, label, codec in [(other, name, 'files-v2'), (selected, name, 'clipboard-v1'),
                                  (selected, name, 'files-v1'), (selected, name+' ', 'files-v2')]:
            with signed_request(server, key, label, codec=codec) as channel:
                kind, result = receive(channel)
                assert kind == b'J' and result['type'] == 'error'
        with signed_request(server, selected, name, signed_as='Handy Android Guest', codec='files-v2') as channel:
            kind, result = receive(channel)
            assert kind == b'J' and result['type'] == 'error'
        assert not server.pc_pairs.pending and not service[3] and not service[4]
    finally:
        server.stop()


def test_signed_guest_file_channel_is_accepted_only_for_the_invited_key(service):
    server = session(service, pairs.Access(files=True), selected=False)
    invited = Ed25519PrivateKey.generate()
    server.start()
    try:
        with signed_request(server, invited, 'Handy Windows Guest') as channel:
            decide(server, 'Handy Windows Guest', True)
            assert receive(channel) == (b'J', dict(type='paired', temporary=True))
        with signed_request(server, Ed25519PrivateKey.generate(), 'Handy Windows Guest', codec='files-v1') as other:
            kind, result = receive(other)
            assert kind == b'J' and result['type'] == 'error'
        with signed_request(server, invited, 'Handy Windows Guest', codec='files-v1') as files:
            kind, result = receive(files)
            assert kind == b'J' and result['type'] == 'files'
        assert not server.pc_pairs.path.exists()
    finally:
        server.stop()


def test_ordinary_pairing_keeps_legacy_result_even_for_new_clients(service):
    server = service[0]
    for name in ('Handy Apple', 'Handy Windows - Studio 3', 'Handy Android v2', 'Handy Android'):
        key = Ed25519PrivateKey.generate()
        with signed_request(server, key, name) as channel:
            decide(server, name, True)
            assert receive(channel) == (b'J', dict(type='paired'))
        assert server.pc_pairs.require(bytes.fromhex(pairs.public_id(key))) == pairs.Access()


@pytest.mark.parametrize('name', AWARE + LEGACY)
def test_only_known_temporary_clients_receive_the_extra_boolean(service, name):
    server = session(service, pairs.Access(), selected=False)
    key = Ed25519PrivateKey.generate()
    server.start()
    try:
        with signed_request(server, key, name) as channel:
            decide(server, name, False)
            assert receive(channel) == (b'J', dict(type='denied'))
        assert server.pc_pairs.selected is None
        with signed_request(server, key, name) as channel:
            decide(server, name, True)
            reply = dict(type='paired', temporary=True) if name in AWARE else dict(type='paired')
            assert receive(channel) == (b'J', reply)
        lease = server.pc_pairs.selected
        assert lease.access == pairs.Access()
        assert lease.public.hex() == pairs.public_id(key)
        assert not server.pc_pairs.path.exists()
    finally:
        server.stop()
    with pytest.raises(PermissionError):
        lease.check()
    assert not server.pc_pairs.path.exists()


def test_temporary_scope_never_reads_or_inherits_an_existing_full_grant(service):
    server = session(service, pairs.Access(), selected=False)
    visitor = _Tablet((server, *service[1:]))
    path = server.pc_pairs.path
    pairs.write_map(path, {visitor.public.hex(): dict(name='Desk', clipboard=True)})
    before = path.read_bytes()
    server.start()
    try:
        with patch.object(pairs, 'read_map', side_effect=AssertionError('temporary read of permanent rights')):
            with signed_request(server, visitor.signer, 'Handy Apple Guest') as channel:
                wait_for(server.pc_pairs.reviews)
                row, = server.pc_pairs.reviews()
                with pytest.raises(PermissionError):
                    server.pc_pairs.review_access(row['id'])
                assert server.pc_pairs.decide(row['id'], True)
                assert receive(channel) == (b'J', dict(type='paired', temporary=True))
                visitor.pin = hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest()
            lease = server.pc_pairs.selected
            assert lease.access == pairs.Access()
            with visitor.desktop(control=False) as (screen, side, decoder, _):
                assert side is None
                _present(screen, decoder, (0, 0, False))
            wait_for(lambda: server.ended.is_set())
            assert server.reason == 'disconnected'
    finally:
        server.stop()
    assert path.read_bytes() == before
    with pytest.raises(PermissionError):
        lease.check()
