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
from windows import device_names, pc_pairing as pairs, pc_share


GUESTS = ('Handy Apple Guest', 'Handy Windows Guest', 'Handy Android Guest')
SELECTED = ('Handy Apple/Selected-v1', 'Handy Android/Selected-v1')
AWARE = (*GUESTS, 'Handy Apple', 'Handy Windows - Studio 3', 'Handy Android v2')
LEGACY = ('Handy Android', 'Handy Windows', 'Handy Windows - ', 'Handy Apple 2', 'Studio 3')


@contextmanager
def signed_request(server, key, name, *, signed_as=None, codec='pair', session_id=None, with_nonce=False):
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
            request['session'] = session_id or 'a' * 43
            fields.append(request['session'])
        send(channel, dict(request, signature=key.sign('\n'.join(fields).encode()).hex()))
        yield (channel, hello['nonce']) if with_nonce else channel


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


@pytest.mark.parametrize('name', SELECTED)
def test_signed_selected_visit_cannot_accept_wrong_device_or_expand_to_other_channels(service, name):
    server = session(service, pairs.Access(control=True, files=True, clipboard=True), selected=True, files='write')
    server.start()
    try:
        selected = pairs.identity(service[-1] / 'client', create=False)
        other = Ed25519PrivateKey.generate()
        for key, label, codec in [(other, name, 'files-v2'), (selected, name, 'clipboard-v1'),
                                  (selected, name, 'files-v1'), (selected, name+' ', 'files-v2'),
                                  (selected, name.lower(), 'files-v2'), (selected, name + '0', 'files-v2')]:
            with signed_request(server, key, label, codec=codec) as channel:
                kind, result = receive(channel)
                assert kind == b'J' and result['type'] == 'error'
        with signed_request(server, selected, name, signed_as='Handy Android Guest', codec='files-v2') as channel:
            kind, result = receive(channel)
            assert kind == b'J' and result['type'] == 'error'
        assert not server.pc_pairs.pending and not service[3] and not service[4]
    finally:
        server.stop()


@pytest.mark.parametrize('name', SELECTED)
def test_selected_name_is_exact_and_has_only_four_channels(name):
    host, nonce, session_id = 'a' * 64, 'X' * 43, 'Y' * 43
    for codec in pairs.CHANNELS:
        attached = codec in ('input-v1', pairs.DESKTOP_RELEASE, pairs.DESKTOP_OWNER)
        options = dict(session=session_id if attached else None)
        with pytest.raises(ValueError):
            pairs.challenge(host, nonce, codec, name, **options)
        if codec in ('adaptive-v3', 'adaptive-v4', 'input-v1', 'files-v2'):
            proof = pairs.challenge(host, nonce, codec, name, allow_selected=True, **options)
            assert proof.splitlines()[4] == name.encode('ascii')
        else:
            with pytest.raises(ValueError):
                pairs.challenge(host, nonce, codec, name, allow_selected=True, **options)
    for variant in (name.lower(), name + ' ', name + '0', name[:-1] + '2', name + '\n'):
        with pytest.raises(ValueError):
            pairs.challenge(host, nonce, 'files-v2', variant, allow_selected=True)


@pytest.mark.parametrize('name', SELECTED)
def test_selected_file_page_cannot_inherit_a_permanent_file_grant(service, name):
    # Both listeners have exactly the same certificate, pairing map and peer.
    regular, *_, data = service
    scoped(service, pairs.Access(files=True))
    key = pairs.identity(data / 'client', create=False)
    original = regular.pc_pairs.path.read_bytes()
    address = regular.host
    for selected in (pairs.public_id(key), None):
        visit = pc_share.OneSessionReceiver(
            data, address, address, port=0, selected=selected, scope=pairs.Access(view=False, files=True),
            file_scope='read', capture_factory=regular.capture_factory, input_factory=regular.input_factory)
        visit.start()
        try:
            with signed_request(visit, key, name, codec='files-v2') as channel:
                kind, reply = receive(channel)
                assert kind == b'J' and reply['type'] == ('files' if selected else 'error')
            if selected:
                ticket = visit.file_grants.bind(visit.pc_pairs.selected.public, 'files-v2')
                assert not ticket.writable
                visit.finish('expired')
                with pytest.raises(PermissionError):
                    ticket.check()
            assert not visit.pc_pairs.pending
        finally:
            visit.stop()
    with signed_request(regular, key, name, codec='files-v2') as old:
        assert receive(old)[1]['type'] == 'error'
    with signed_request(regular, key, name.split('/')[0], codec='files-v2') as fresh:
        assert receive(fresh)[1]['type'] == 'files'
    assert regular.pc_pairs.path.read_bytes() == original
    assert not service[3] and not service[4]


@pytest.mark.parametrize('name', SELECTED)
@pytest.mark.parametrize('codec,control', [('adaptive-v3', False), ('adaptive-v4', False), ('adaptive-v4', True)])
def test_selected_capabilities_and_attached_input(service, name, codec, control):
    scope = pairs.Access(control=True, files=True, clipboard=True) if control else pairs.Access()
    server = session(service, scope, selected=True, files='write' if control else 'off')
    key = pairs.identity(service[-1] / 'client', create=False)
    server.start()
    try:
        with signed_request(server, key, name, codec=codec, with_nonce=True) as (screen, nonce):
            config = dict(type='config', role='display', display=True, strategy='office', width=1920,
                          height=1080, rate_kbps=4096, video=False, adapt=False)
            if codec == 'adaptive-v4':
                config['input'] = control
            send(screen, config)
            kind, ready = receive(screen)
            assert kind == b'J' and ready['type'] == 'ready'
            caps = set(ready['capabilities'])
            assert not ({'files-v1', 'clipboard-v1', 'clipboard-text-read-v1', 'clipboard-runs-v1'} & caps)
            assert ('files-v2' in caps) == control
            assert ('input' in caps) == control
            assert server.pc_viewer[3] is False
            if control:
                assert 'input-v1' in caps
                for label in (name.split('/')[0], next(other for other in SELECTED if other != name)):
                    with signed_request(server, key, label, codec='input-v1', session_id=nonce) as wrong:
                        assert receive(wrong)[1]['type'] == 'error'
                with signed_request(server, key, name, codec='input-v1', session_id=nonce) as side:
                    assert receive(side) == (b'J', {'type': 'input_ready'})
                    assert receive(screen)[1]['type'] == 'state'
                    with signed_request(server, key, name.split('/')[0], codec='clipboard-v1') as clipboard:
                        assert receive(clipboard)[1]['type'] == 'error'
            else:
                assert receive(screen)[1]['type'] == 'state'
                assert not service[4]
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
