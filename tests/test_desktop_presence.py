"""A-057. Generated identities, loopback TLS, fake displays and synthetic names only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import asyncio
import secrets
import socket
import threading
import time
from unittest.mock import Mock

import pytest
from cryptography.exceptions import InvalidSignature

from tests.test_android_pc import host as synthetic_tls
from tests.test_desktop_release_host import (desktop, offer, paired, peers, release, saved_clients,
                                             RELEASED, STALE)
from tests.test_device_profiles import _tls
from tests.test_display_pause_host import expect, pause
from tests.test_office_server import receive, send, service, until
from tests.test_office_session_v3 import configured
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests, running
from tests.test_pc_split_host import connect
from windows import desktop_release, device_names, pc_client as pc, pc_pairing as pair
from windows.pc_desktop import Desktop, configuration


ALPN = 'handy-desktop-status-v1'
STATUS = 'desktop-status-v1'
OWNER = 'desktop-owner-v1'
SUPPORT = {'type': 'desktop_end_support'}
REPLACED = {'type': 'disconnect', 'reason': 'desktop_replaced'}


@pytest.fixture(autouse=True)
def synthetic_device(monkeypatch):
    monkeypatch.setattr(pair, 'windows_name', lambda: 'Synthetic')
    monkeypatch.setattr(desktop_release, 'desktop_available', lambda: True)


def query(service, peer, *, codec=STATUS, session=None, name='Handy Apple', alpn=ALPN, edit=None):
    host = service[0]
    with closing(_tls(host, alpn) if alpn else service[1]()) as wire:
        kind, hello = receive(wire)
        assert kind == b'J' and set(hello) == {'type', 'host', 'nonce'}
        assert hello['type'] == 'hello' and hello['host'] == host._host_hash
        proof = pair.proof(pair.identity(peer.data, create=False), hello['host'], hello['nonce'],
                           codec, session=session, name=name)
        send(wire, dict(proof, **(edit or {})))
        kind, result = receive(wire)
        assert kind == b'J'
        return result


def test_queries_sign_distinct_strict_lrpc1_messages():
    key = pair.Ed25519PrivateKey.generate()
    pin, nonce, token = 'b' * 64, 'n' * 43, 't' * 43
    for codec, session in ((STATUS, None), (OWNER, token)):
        proof = pair.proof(key, pin, nonce, codec, session=session, name='Handy Apple')
        body = ['LRPC1', pin, nonce, codec, 'Handy Apple']
        fields = {'type', 'key', 'signature', 'codec', 'name'}
        if session:
            fields.add('session')
            body.append(session)
        assert set(proof) == fields
        key.public_key().verify(bytes.fromhex(proof['signature']), '\n'.join(body).encode())
        assert pair.verify(proof, pin, nonce).hex() == pair.public_id(key)
        with pytest.raises(InvalidSignature):
            pair.verify(proof, pin, 'm' * 43)
        with pytest.raises(ValueError):
            pair.verify(dict(proof, extra=''), pin, nonce)
        if session:
            with pytest.raises(InvalidSignature):
                pair.verify(dict(proof, codec=pair.DESKTOP_RELEASE), pin, nonce)
            with pytest.raises(InvalidSignature):
                pair.verify(dict(proof, session='v' * 43), pin, nonce)
        with pytest.raises(ValueError):
            pair.proof(key, pin, nonce, codec, session=None if session else token)


def test_only_view_grants_can_observe_idle_and_checks_do_not_enter_admission(service, peers, monkeypatch):
    receiver, _, _, captures, inputs, *_ = service
    saved, other = peers
    limited = paired(service, 'files', view=False, control=False, files=True)
    viewer = paired(service, 'viewer', control=False)
    unknown = paired(service, 'forgotten')
    receiver.pc_pairs.remove(unknown.key)
    fresh = saved_clients(service, [*peers, limited, viewer, unknown])
    requests = record_requests(receiver, monkeypatch)
    previous = receiver.pc_pairs.path.read_bytes()
    monkeypatch.setattr(receiver.pc_pairs, 'lease', Mock(side_effect=AssertionError))
    monkeypatch.setattr(receiver.pc_pairs, 'request', Mock(side_effect=AssertionError))
    assert query(service, other) == {'type': 'desktop_status', 'state': 'idle'}
    assert query(service, saved, name='Handy Windows Guest') == dict(type='error', code=-2)
    for peer, expected in ((saved, 'idle'), (viewer, 'idle'), (limited, 'restricted'), (unknown, 'unpaired')):
        assert fresh(peer).desktop_status(receiver._host_hash) == expected
    assert all(message['codec'] == STATUS and 'session' not in message for _, message in requests)
    assert all(message['name'] == 'Handy Windows' for _, message in requests[2:])
    receiver.pc_pairs.request.assert_not_called()
    receiver.pc_pairs.lease.assert_not_called()
    assert not receiver.pc_pairs.reviews() and previous == receiver.pc_pairs.path.read_bytes()
    assert captures == inputs == [] and not receiver._collaborators
    assert receiver._viewer is receiver._release_desktop is None


def test_negotiation_is_exclusive_in_both_directions(service, peers):
    receiver, _, _, captures, inputs, *_ = service
    peer = peers[0]
    for codec, session in ((STATUS, None), (OWNER, 't' * 43)):
        for alpn in (None, pair.PC_SPLIT_ALPN, device_names.ALPN):
            assert query(service, peer, codec=codec, session=session, alpn=alpn)['code'] == -2
    for codec in ('pair', 'files-v2', 'adaptive-v3', 'adaptive-v4', 'input-v1', pair.DESKTOP_RELEASE):
        session = 't' * 43 if codec in ('input-v1', pair.DESKTOP_RELEASE) else None
        assert query(service, peer, codec=codec, session=session)['code'] == -2
    for edit in ({'session': 't' * 43}, {'signature': '0' * 128}, {'type': 'auth'}):
        assert query(service, peer, edit=edit)['code'] == -2
    assert not receiver.pc_pairs.reviews() and captures == inputs == []


def test_protected_transfer_controller_review_and_visit_have_no_side_effects(service, peers):
    host, peer = service[0], peers[0]
    def check(state):
        assert query(service, peer) == {'type': 'desktop_status', 'state': state}

    host._desktop_available = lambda: False
    check('host_locked')
    host._desktop_available = lambda: True
    with closing(connect(service, peer, negotiate=False, request_codec='files-v2')[0]) as wire:
        assert receive(wire)[1]['type'] == 'files'
        check('transfer_active')
        assert host._release_transfers == 1
    wait_for(lambda: not host._release_transfers)
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as wire:
        send(wire, configured())
        ready = until(wire, 'ready')
        assert 'desktop-end-v1' not in ready['capabilities']
        check('controller_active')
        send(wire, dict(type='stop'))
    wait_for(lambda: not host._collaborators)
    with closing(connect(service, peer, negotiate=False, request_codec='pair')[0]) as wire:
        wait_for(host.pc_pairs.reviews)
        review, = host.pc_pairs.reviews()
        check('approval_pending')
        assert host.pc_pairs.reviews() == [review]
        assert host.pc_pairs.decide(review['id'], False)
        assert receive(wire) == (b'J', {'type': 'denied'})
    visit = pair.TemporaryDesktop(host.pc_pairs, b'v' * 32, pair.Access())
    host.pc_pairs._visit = visit
    deadline = visit.cancelled.deadline
    try:
        check('temporary_access')
        assert visit.cancelled.deadline == deadline and not visit.claimed
        visit.cancelled.deadline = 0
        check('idle')
        assert host.pc_pairs._visit is visit
    finally:
        host.pc_pairs.end_visit(visit)


@pytest.mark.parametrize('paused', [False, True])
def test_name_is_for_only_this_desktop_and_never_refreshes_or_consumes_an_offer(service, peers, paused):
    host = service[0]
    owner, other = peers
    third = paired(service, 'third')
    fresh = saved_clients(service, peers)
    with desktop(service, owner) as (screen, side, _):
        if paused:
            pause(screen, True)
        original = host._release_desktop
        assert query(service, other) == dict(type='desktop_status', state='desktop_paused' if paused else 'desktop_active')
        assert fresh(other).desktop_status(host._host_hash) == 'controlled'
        assert not original._offers and not original.requested.is_set()
        token = offer(service, other, paused=paused)
        ticket = original._offers[bytes.fromhex(other.key)]
        expiry = ticket.expiry.when()
        for peer, value in ((owner, token), (other, 'x' * 43), (third, token)):
            assert query(service, peer, codec=OWNER, session=value) == STALE
        for _ in range(2):
            assert query(service, other, codec=OWNER, session=token) == dict(
                type='desktop_owner', controller_name='desktop')
        assert host._release_desktop is original and not original.requested.is_set()
        assert list(original._offers.values()) == [ticket]
        assert not ticket.expiry.cancelled() and ticket.expiry.when() == expiry
        assert release(service, other, token) == RELEASED
        assert expect(screen, 'disconnect', active=True) == {'type': 'disconnect'}
        assert expect(side, 'disconnect', active=True) == {'type': 'disconnect'}
        assert query(service, other, codec=OWNER, session=token) == STALE


@pytest.mark.parametrize('value', [
    None, '', 'Handy Apple', 'Handy Android v2', 'Handy Windows - ', 'Handy Windows Guest',
    'Handy Apple Guest', 'Handy Android Guest', 'account@example.invalid', '127.0.0.1', 'fd00::1',
    'machine.local', 'private/path', 'desk\\account', '1234567', 'Ａ＠Ｂ', '80。80', 'x\nname',
    '设备」正在控制「电脑', 'x\u202eIPad', 'f' * 64, 'x' * 43,
])
def test_private_or_unsafe_labels_are_not_displayed(value):
    assert pair.desktop_owner_name(value) == ''
    assert pair.desktop_owner_name('Handy Windows - Study') == 'Study'
    assert pair.desktop_owner_name('  书房平板  ') == '书房平板'


@pytest.mark.parametrize('change', ['expired', 'renewed', 'owner', 'claimant', 'locked', 'replaced'])
def test_owner_rechecks_after_lookup_and_never_returns_a_stale_name(service, peers, monkeypatch, change):
    host = service[0]
    owner, claimant = peers
    entered, resume = threading.Event(), threading.Event()

    def lookup(data, identity):
        assert identity == 'pc:' + owner.key
        entered.set()
        assert resume.wait(4)
        return '书房平板'

    monkeypatch.setattr(device_names, 'label', lookup)
    if change == 'expired':
        monkeypatch.setattr(desktop_release, 'OFFER_SECONDS', .4)
    with desktop(service, owner) as (screen, _, _), ThreadPoolExecutor(1) as pool:
        token = offer(service, claimant)
        result = pool.submit(query, service, claimant, codec=OWNER, session=token)
        try:
            assert entered.wait(2)
            if change == 'expired':
                wait_for(lambda: not host._release_desktop._offers)
            elif change == 'renewed':
                assert token != offer(service, claimant)
            elif change == 'locked':
                host._desktop_available = lambda: False
            elif change == 'replaced':
                send(screen, {'type': 'stop'})
                wait_for(lambda: not host._viewer)
                with desktop(service, owner):
                    resume.set()
                    assert result.result(timeout=3) == STALE
            else:
                key = owner.key if change == 'owner' else claimant.key
                host.pc_pairs.update_access(key, pair.Access())
                host.pc_pairs.update_access(key, pair.Access(control=True))
        finally:
            resume.set()
        assert result.result(timeout=3) == STALE
        assert release(service, claimant, token) == STALE


@pytest.mark.parametrize('split', [False, True])
def test_only_confirmed_primary_gets_the_optional_reason_on_all_lanes(service, peers, split):
    receiver = service[0]
    owner, other = peers
    with desktop(service, owner, split=split) as (screen, side, _):
        view = receiver._release_desktop.view
        assert view.pc_ready['capabilities'].count('desktop-end-v1') == 1
        assert view.desktop_end_confirmed is False
        send(screen, SUPPORT)
        wait_for(lambda: view.desktop_end_confirmed)
        assert release(service, other, offer(service, other)) == RELEASED
        assert expect(screen, 'disconnect', active=True) == REPLACED
        if split:
            assert expect(side, 'disconnect', active=True) == REPLACED
        assert not service[4][0].events


@pytest.mark.parametrize('case', ['duplicate', 'side', 'extra'])
def test_confirmation_is_exact_one_time_and_never_an_input(service, peers, case):
    receiver = service[0]
    with desktop(service, peers[0]) as (screen, side, _):
        view = receiver._release_desktop.view
        if case == 'duplicate':
            send(screen, SUPPORT)
            wait_for(lambda: view.desktop_end_confirmed)
        send(side if case == 'side' else screen, dict(SUPPORT, extra=1) if case == 'extra' else SUPPORT)
        wait_for(lambda: receiver._viewer is None)
        assert view.desktop_end_confirmed is (case == 'duplicate')
        assert not service[4][0].events


@pytest.mark.parametrize('first', ['input', 'media'])
@pytest.mark.parametrize('early', ['eof', 'generic'])
def test_replacement_outranks_early_eof_or_generic_end_on_other_lane(
        service, peers, monkeypatch, first, early):
    receiver = service[0]
    owner, claimant = peers
    fresh = saved_clients(service, peers)
    requests = record_requests(receiver, monkeypatch)
    terminal = receiver._terminal
    side_input = receiver._side_input
    lanes, endings = set(), []

    async def track(reader, writer, *args, **kwargs):
        lanes.add(writer)
        return await side_input(reader, writer, *args, **kwargs)

    async def ordered(writer, lock, message, retiring=()):
        if message.get('type') == 'disconnect':
            assert message == REPLACED
            lane = 'input' if writer in lanes else 'media'
            if lane != first:
                await asyncio.sleep(.04)
            endings.append(lane)
            if lane == first:
                if early == 'eof':
                    writer.close()
                    return
                message = {'type': 'disconnect'}
        return await terminal(writer, lock, message, retiring)

    monkeypatch.setattr(receiver, '_side_input', track)
    monkeypatch.setattr(receiver, '_terminal', ordered)
    monkeypatch.setattr(device_names, 'label', lambda *_: ' 书房平板 ')
    initial = Desktop(fresh(owner), ack_on_paint=True)
    with running(initial) as task:
        wait_for(lambda: receiver._release_desktop.view.first_ack)
        assert receiver._release_desktop.view.desktop_end_confirmed
        auth = next(reader for reader, value in requests if value.get('codec') == 'adaptive-v4')
        assert [reader for reader, value in requests if value == SUPPORT] == [auth]
        attempt = fresh(claimant)
        config = configuration()
        with pytest.raises(pc.SessionBusy) as caught:
            Desktop(attempt).run(config)
        notice = caught.value.desktop_offer(attempt, config)
        assert notice.reason == caught.value.reason == 'desktop_active'
        assert fresh(claimant).desktop_owner(notice) == '书房平板'
        assert fresh(claimant).desktop_owner(notice) == '书房平板'
        assert not task.done()
        fresh(claimant).release_desktop(notice)
        with pytest.raises(pc.DesktopReplaced) as ended:
            task.result(timeout=3)
        assert not pc.transient(ended.value)
        assert endings == [first, 'media' if first == 'input' else 'input']
        with pytest.raises(pc.PeerError):
            fresh(claimant).release_desktop(notice)
        with pytest.raises(pc.PeerError):
            fresh(claimant).desktop_owner(notice)
        assert [value['codec'] for _, value in requests if value['type'] == 'pc_auth'] == [
            'adaptive-v4', 'input-v1', 'adaptive-v4', OWNER, OWNER, pair.DESKTOP_RELEASE]


@pytest.mark.parametrize('message', [
    {'type': 'disconnect'}, {'type': 'stop', 'reason': 'desktop_replaced'},
    {'type': 'disconnect', 'reason': 'unknown'}, dict(REPLACED, name='private'),
])
def test_no_inferred_takeover_or_retry(message):
    with pytest.raises(pc.DesktopEnded) as ended:
        pc.Channel.decode(pc.Channel.encode(message)[4:], desktop_stream=True)
    assert type(ended.value) is pc.DesktopEnded and not pc.transient(ended.value)
    assert 'private' not in str(ended.value)


def client_offer(peer, token=None):
    sender = pc.Peer(peer.data, peer.address, peer.port)
    sender.phase = 'auth'
    sender.public_id = pair.public_id(pair.identity(peer.data, create=False))
    sender.fingerprint = pair.read_map(peer.book)[peer.address]
    value = dict(type='error', code=-3, reason='desktop_active', release=token or secrets.token_urlsafe(32))
    with pytest.raises(pc.SessionBusy) as caught:
        pc.Channel.decode(pc.Channel.encode(value)[4:], desktop_offer=True, nonce=secrets.token_urlsafe(32))
    return caught.value.desktop_offer(sender, configuration())


@contextmanager
def responder(tmp_path, reply, *, legacy=False):
    tls, pin = synthetic_tls(tmp_path, 'loopback')
    tls.num_tickets = 0  # Allow immediate client rejection before post-handshake writes.
    # Offer other routes first. Even if dual-channel and name exchange are supported,
    # a presence-only client must never negotiate those routes.
    tls.set_alpn_protocols([pair.PC_SPLIT_ALPN, device_names.ALPN] + ([] if legacy else [ALPN]))
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(4)
        peer = pc.Peer(tmp_path, *server.getsockname())
        pair.write_map(peer.book, {peer.address: pin})
        key = pair.identity(tmp_path)

        def serve():
            raw, _ = server.accept()
            with raw, tls.wrap_socket(raw, server_side=True) as wire:
                wire.settimeout(3)
                assert wire.selected_alpn_protocol() == (None if legacy else ALPN)
                reply(wire, pin, key)

        future = pool.submit(serve)
        try:
            yield peer, pin
        finally:
            future.result(timeout=5)


@pytest.mark.parametrize('owner', [False, True])
@pytest.mark.parametrize('case', ['legacy', 'bad-pin', 'bad-host', 'extra-hello', 'bad-nonce', 'cancel', 'rotated'])
def test_no_auth_to_legacy_changed_or_cancelled_peer(tmp_path, case, owner, monkeypatch):
    sent = Mock(side_effect=AssertionError)
    monkeypatch.setattr(pc.Channel, 'send', sent)
    def answer(wire, pin, key):
        hello = dict(type='hello', host=pin, nonce=secrets.token_urlsafe(32))
        if case == 'bad-host':
            hello['host'] = 'c' * 64
        if case == 'extra-hello':
            hello['extra'] = True
        if case == 'bad-nonce':
            hello['nonce'] = 'bad'
        if case == 'rotated':
            (tmp_path / 'credentials' / 'pc-client.key').write_bytes(secrets.token_bytes(32))
        try:
            send(wire, hello)
            assert not wire.recv(1)
        except OSError as error:
            assert not isinstance(error, TimeoutError)

    with responder(tmp_path, answer, legacy=case == 'legacy') as (peer, pin):
        if case == 'bad-pin':
            pin = 'f' * 64
            pair.write_map(peer.book, {peer.address: pin})
        if case == 'cancel':
            peer.on_stage = lambda stage: peer.cancel() if stage == 'auth' else None
        if owner:
            notice = client_offer(peer)
            if case == 'legacy':
                assert peer.desktop_owner(notice) == '另一台设备'
                assert notice.peek(peer)
            else:
                with pytest.raises(pc.PeerError):
                    peer.desktop_owner(notice)
                assert notice._token is None
        else:
            expected = 'identity_changed' if case in ('bad-pin', 'rotated') else 'unknown'
            assert peer.desktop_status(pin) == expected
        sent.assert_not_called()


@pytest.mark.parametrize('case', ['unpaired', 'bad-pin', 'no-key', 'new-key', 'guest', 'expired',
                                  'empty', 'cancel', 'changed-target', 'resume'])
def test_no_dial_or_key_creation_for_invalid_bindings(tmp_path, monkeypatch, case):
    dial = Mock(side_effect=AssertionError)
    monkeypatch.setattr(socket, 'create_connection', dial)
    pin = 'd' * 64
    peer = pc.Peer(tmp_path, '127.0.0.1')
    if case != 'unpaired':
        pair.write_map(peer.book, {peer.address: pin})
    if case in ('unpaired', 'no-key'):
        assert peer.desktop_status(pin) == ('unpaired' if case == 'unpaired' else 'identity_changed')
        assert not (tmp_path / 'credentials').exists()
    else:
        pair.identity(tmp_path)
        notice = client_offer(peer)
        if case == 'bad-pin':
            pair.write_map(peer.book, {peer.address: 'e' * 64})
        elif case == 'new-key':
            (tmp_path / 'credentials' / 'pc-client.key').write_bytes(secrets.token_bytes(32))
        elif case == 'guest':
            peer.temporary = True
        elif case == 'expired':
            notice.expires = 0
        elif case == 'empty':
            notice.discard()
        elif case == 'cancel':
            peer.cancel()
        elif case == 'changed-target':
            peer.port += 1
        elif case == 'resume':
            peer.resume_pin = pin
        with pytest.raises(pc.PeerError):
            peer.desktop_owner(notice)
    for codec in (STATUS, OWNER):
        with pytest.raises(pc.PeerError):
            pc.Peer(tmp_path, '127.0.0.1').connect(codec)
    dial.assert_not_called()


@pytest.mark.parametrize('reply, expected', [
    (dict(type='desktop_status', state='idle'), 'idle'),
    (dict(type='desktop_status', state='desktop_transition'), 'busy'),
    (dict(type='desktop_status', state='host_locked'), 'locked'),
    (dict(type='desktop_status', state='idle', release='private'), 'unknown'),
    (dict(type='desktop_status', state='unknown'), 'unknown'),
    (dict(type='desktop_status', state=[]), 'unknown'),
    (dict(type='error', code=-4), 'restricted'),
    (dict(type='error', code=-1), 'unknown'),
    (dict(type='desktop_owner', controller_name='private'), 'unknown'),
])
def test_client_reads_only_exact_authorized_states(tmp_path, reply, expected):
    def answer(wire, pin, key):
        nonce = secrets.token_urlsafe(32)
        send(wire, dict(type='hello', host=pin, nonce=nonce))
        kind, signed = receive(wire)
        assert kind == b'J' and signed['codec'] == STATUS and 'session' not in signed
        assert pair.verify(signed, pin, nonce).hex() == pair.public_id(key)
        send(wire, reply)

    with responder(tmp_path, answer) as (peer, pin):
        assert peer.desktop_status(pin) == expected


@pytest.mark.parametrize('reply, expected', [
    (dict(type='desktop_owner', controller_name='Handy Windows - Study'), 'Study'),
    (dict(type='desktop_owner', controller_name=''), '另一台设备'),
    (dict(type='desktop_owner', controller_name='private@example.invalid'), '另一台设备'),
    (dict(type='desktop_owner', controller_name='Study', address='private'), None),
    (dict(type='desktop_owner', controller_name=None), None),
    (dict(type='error', code=-4), None),
])
def test_owner_only_accepts_safe_labels_and_invalidates_local_offer_on_failure(tmp_path, reply, expected):
    token = secrets.token_urlsafe(32)

    def answer(wire, pin, key):
        nonce = secrets.token_urlsafe(32)
        send(wire, dict(type='hello', host=pin, nonce=nonce))
        kind, signed = receive(wire)
        assert kind == b'J' and signed['codec'] == OWNER and signed['session'] == token
        assert pair.verify(signed, pin, nonce).hex() == pair.public_id(key)
        send(wire, reply)

    with responder(tmp_path, answer) as (peer, pin):
        notice = client_offer(peer, token)
        if expected is None:
            with pytest.raises(pc.PeerError) as error:
                peer.desktop_owner(notice)
            assert 'private' not in str(error.value) and token not in str(error.value)
            assert notice._token is None
        else:
            assert peer.desktop_owner(notice) == expected
            assert notice.peek(peer) == token


def test_partial_replies_cannot_renew_the_total_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, 'DESKTOP_QUERY_TIMEOUT', .5)
    def answer(wire, pin, key):
        send(wire, dict(type='hello', host=pin, nonce=secrets.token_urlsafe(32)))
        assert receive(wire)[1]['codec'] == STATUS
        packet = pc.Channel.encode(dict(type='desktop_status', state='idle'))
        try:
            for offset in range(0, len(packet), 5):
                wire.sendall(packet[offset:offset + 5])
                time.sleep(.1)
        except OSError:
            pass

    with responder(tmp_path, answer) as (peer, pin):
        started = time.monotonic()
        assert peer.desktop_status(pin) == 'offline'
        assert time.monotonic() - started < .9


@pytest.mark.parametrize('case', ['cancel', 'timeout', 'changed'])
def test_retired_hostname_lookups_never_dial_even_if_resolution_finishes_later(tmp_path, monkeypatch, case):
    entered, finish, resolved = threading.Event(), threading.Event(), threading.Event()
    peer = pc.Peer(tmp_path, 'paired.invalid')
    pin = 'c' * 64
    pair.identity(tmp_path)
    pair.write_map(peer.book, {peer.address: pin})

    def resolver(host, port, *, type):
        entered.set()
        assert finish.wait(2)
        resolved.set()
        return [(socket.AF_INET, type, 0, '', ('127.0.0.1', port))]

    dial = Mock(side_effect=AssertionError)
    monkeypatch.setattr(socket, 'getaddrinfo', resolver)
    monkeypatch.setattr(socket, 'create_connection', dial)
    monkeypatch.setattr(pc, 'DESKTOP_QUERY_TIMEOUT', .25 if case == 'timeout' else 3)
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(peer.desktop_status, pin)
        try:
            assert entered.wait(1)
            if case == 'cancel':
                peer.cancel()
            if case == 'changed':
                pair.write_map(peer.book, {})
                finish.set()
            expected = {'cancel': 'unknown', 'timeout': 'offline', 'changed': 'identity_changed'}
            assert result.result(timeout=1) == expected[case]
        finally:
            finish.set()
    assert resolved.wait(1)
    dial.assert_not_called()


def test_pre_first_ack_is_a_transition_and_cannot_issue_a_release(service, peers):
    owner, requester = peers
    with closing(connect(service, owner, negotiate=False, request_codec='adaptive-v3')[0]) as screen:
        send(screen, configured(role='display', display=True))
        assert until(screen, 'ready')['type'] == 'ready'
        assert query(service, requester) == {'type': 'desktop_status', 'state': 'desktop_transition'}
        assert not service[0]._release_desktop._offers
        send(screen, {'type': 'stop'})


def test_changed_local_identity_after_signed_status_cannot_publish_idle(tmp_path):
    def answer(wire, pin, key):
        send(wire, dict(type='hello', host=pin, nonce=secrets.token_urlsafe(32)))
        assert receive(wire)[1]['codec'] == STATUS
        (tmp_path / 'credentials' / 'pc-client.key').write_bytes(secrets.token_bytes(32))
        send(wire, dict(type='desktop_status', state='idle'))

    with responder(tmp_path, answer) as (peer, pin):
        assert peer.desktop_status(pin) == 'identity_changed'


def test_owner_does_not_disclose_local_alias_or_unsafe_saved_label(service, peers):
    host = service[0]
    owner, claimant = peers
    identity = 'pc:' + owner.key
    with pair.LOCK:
        records = pair.read_map(host.pc_pairs.path)
        records[owner.key]['name'] = 'account@example.invalid'
        pair.write_map(host.pc_pairs.path, records)
    with device_names._store(host.data, write=True) as db:
        db.execute('INSERT INTO links(identity, node) VALUES (?, ?)', (identity, 'b' * 64))
        db.execute('INSERT INTO aliases VALUES (?, ?)', ('b' * 64, '本机私有备注'))
    with desktop(service, owner):
        token = offer(service, claimant)
        assert query(service, claimant, codec=OWNER, session=token) == dict(type='desktop_owner', controller_name='')
        with device_names._store(host.data, write=True) as db:
            db.execute('INSERT INTO names VALUES (?, ?, ?)', (identity, '书房平板', 1))
        assert query(service, claimant, codec=OWNER, session=token) == dict(
            type='desktop_owner', controller_name='书房平板')


def test_protected_query_cannot_revoke_extend_or_consume_an_offer(service, peers):
    host = service[0]
    owner, claimant = peers
    with desktop(service, owner):
        token = offer(service, claimant)
        active = host._release_desktop
        ticket, = active._offers.values()
        deadline = ticket.expiry.when()
        host._desktop_available = lambda: False
        assert query(service, claimant) == dict(type='desktop_status', state='host_locked')
        assert query(service, claimant, codec=OWNER, session=token) == STALE
        assert list(active._offers.values()) == [ticket]
        assert not ticket.expiry.cancelled() and deadline == ticket.expiry.when()
        assert release(service, claimant, token) == STALE
        assert not active.requested.is_set()
        assert not active._offers
