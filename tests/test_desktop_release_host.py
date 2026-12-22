"""A-034. Disposable pinned TLS sockets, generated pairings, fake screen and input only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, ExitStack
import ctypes as c
import re
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.test_display_pause_host import ack, expect, pause, pc_display
from tests.test_office_server import service, receive, send, FakeInput
from tests.test_office_session_v3 import setup, configured
from tests.test_office_split import open_screen
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import running
from tests.test_pc_split_host import connect
from tests.test_temporary_share import session as temporary
from windows import desktop_release, office_server, pc_client, pc_pairing
from windows.pc_desktop import Desktop, configuration


RELEASE = 'desktop-release-v1'
STALE = dict(type='error', code=-4)
RELEASED = dict(type='desktop_released')
DISCONNECT = dict(type='disconnect')


def test_single_purpose_six_field_proof():
    host, nonce, token = '1'*64, 'n'*43, 'a'*43
    key = Ed25519PrivateKey.generate()
    proof = pc_pairing.proof(key, host, nonce, RELEASE, session=token, name='Handy Apple')
    assert set(proof) == {'type', 'key', 'name', 'codec', 'signature', 'session'}
    assert pc_pairing.verify(proof, host, nonce).hex() == pc_pairing.public_id(key)
    body = '\n'.join(('LRPC1', host, nonce, RELEASE, 'Handy Apple', token)).encode('ascii')
    key.public_key().verify(bytes.fromhex(proof['signature']), body)
    for change in (dict(codec='input-v1'), dict(session='b'*43)):
        with pytest.raises(InvalidSignature):
            pc_pairing.verify(dict(proof, **change), host, nonce)
    for session in (None, '', 'a'*42, 'a'*44, 'a'*42+'=', 0):
        with pytest.raises(ValueError):
            pc_pairing.proof(key, host, nonce, RELEASE, session=session)
    with pytest.raises(ValueError):
        pc_pairing.verify(dict(proof, disconnect=True), host, nonce)


def paired(service, label, **scope):
    host = service[0]
    peer = SimpleNamespace(data=service[-1]/label)
    peer.key = pc_pairing.public_id(pc_pairing.identity(peer.data))
    scope.setdefault('control', True)
    with pc_pairing.LOCK:
        records = pc_pairing.read_map(host.pc_pairs.path)
        host.pc_pairs._store(records, peer.key, label, pc_pairing.Access(**scope))
    return peer


@pytest.fixture
def peers(service, monkeypatch):
    host = service[0]
    setup(host)
    monkeypatch.setattr(host, '_desktop_available', lambda: True)
    return paired(service, 'desktop', files=True, clipboard=True), paired(service, 'other')


@contextmanager
def desktop(service, peer, *, split=True, control=True):
    with ExitStack() as stack:
        screen, nonce = pc_display(service, peer, split=split, control=control)
        stack.enter_context(closing(screen))
        first, _ = expect(screen, 'frame', active=True)
        side = screen
        if split and control:
            side = stack.enter_context(closing(connect(service, peer, session=nonce)[0]))
            assert receive(side) == (b'J', dict(type='input_ready'))
        ack(screen, first)
        wait_for(lambda: service[0]._release_desktop.view.first_ack)
        yield screen, side, nonce


def busy(service, peer, *, control=True, split=True):
    with closing(connect(service, peer, negotiate=split,
                         request_codec='adaptive-v4' if split else 'adaptive-v3')[0]) as sock:
        send(sock, configured(role='display', display=True, **(dict(input=control) if split else {})))
        kind, result = receive(sock)
        assert kind == b'J' and result['type'] == 'error'
        return result


def offer(service, peer, *, paused=False, split=True):
    result = busy(service, peer, split=split)
    token = result.pop('release')
    assert result == dict(type='error', code=-3, reason='desktop_paused' if paused else 'desktop_active')
    assert re.fullmatch('[A-Za-z0-9_-]{43}', token)
    return token


def release(service, peer, token, *, negotiate=False):
    with closing(connect(service, peer, negotiate=negotiate, request_codec=RELEASE, session=token)[0]) as sock:
        kind, result = receive(sock)
        assert kind == b'J'
        return result


@pytest.mark.parametrize('split', [True, False])
@pytest.mark.parametrize('paused', [True, False])
def test_only_explicit_release_closes_desktop_then_receiver_accepts_the_next(service, peers, split, paused):
    host, _, _, captures, inputs, *_ = service
    owner, next_peer = peers
    held = dict(type='key', code=65, down=True)
    with desktop(service, owner, split=split) as (screen, side, nonce):
        send(side, held)
        wait_for(lambda: inputs[0].events == [held])
        if paused:
            pause(screen, True)
        claim = host._viewer
        token = offer(service, next_peer, paused=paused, split=split)
        assert token != nonce and host._viewer is claim and captures[0].closed == paused
        assert release(service, next_peer, token) == RELEASED
        assert expect(screen, 'disconnect', active=True) == DISCONNECT
        if split:
            assert expect(side, 'disconnect', active=True) == DISCONNECT
        assert inputs[0].events == [held, dict(held, down=False)]
        assert host._viewer is None and captures[0].closed
        assert release(service, next_peer, token) == STALE
    with desktop(service, next_peer) as (screen, _, _):
        assert host.listening and not host.pc_pairs.reviews()
        assert len(host.pc_pairs.devices()) == 2
        send(screen, dict(type='stop'))
    assert token not in (host.data/'office.log').read_text(encoding='utf-8')
    assert token not in host.pc_pairs.path.read_text(encoding='utf-8')


def still_usable(service, side):
    event = dict(type='text', text='synthetic')
    send(side, event)
    wait_for(lambda: service[4][0].events[-1:] == [event])


@pytest.mark.parametrize('kind', ['different', 'nonce', 'stale', 'input', 'guest', 'extra', 'wrong-key'])
def test_only_the_bound_paired_key_and_latest_offer_work(service, peers, kind):
    owner, requester = peers
    third = paired(service, 'third')
    with desktop(service, owner) as (_, side, nonce):
        token = offer(service, requester)
        if kind == 'different':
            assert release(service, third, token) == STALE
        elif kind == 'nonce':
            assert release(service, requester, nonce) == STALE
        elif kind == 'stale':
            old = token
            token = offer(service, requester)
            assert token != old and release(service, requester, old) == STALE
        elif kind == 'input':
            assert release(service, requester, token, negotiate=True) == STALE
        else:
            with service[1]() as wire:
                hello = receive(wire)[1]
                proof = pc_pairing.proof(pc_pairing.identity(requester.data), hello['host'], hello['nonce'],
                                         RELEASE, session=token,
                                         name='Handy Apple Guest' if kind == 'guest' else 'Handy Apple')
                if kind == 'wrong-key':
                    proof['key'] = third.key
                if kind == 'extra':
                    proof['reason'] = 'desktop_active'
                send(wire, proof)
                error = receive(wire)[1]
                assert error['type'] == 'error' and error['code'] == (-4 if kind == 'guest' else -2)
        still_usable(service, side)
        assert release(service, requester, token) == RELEASED


@pytest.mark.parametrize('change', ['removed', 'readded', 'read-only', 'older', 'protected', 'expired'])
def test_stale_does_not_touch_input_or_owner(service, peers, monkeypatch, change):
    host, _, _, _, inputs, *_ = service
    owner, requester = peers
    held = dict(type='key', code=67, down=True)
    with desktop(service, owner) as (_, side, _):
        send(side, held)
        wait_for(lambda: inputs[0].events == [held])
        if change == 'expired':
            monkeypatch.setattr(desktop_release, 'OFFER_SECONDS', .04)
        token = offer(service, requester)
        claim = host._viewer
        if change in ('removed', 'readded'):
            host.pc_pairs.remove(requester.key)
            if change == 'readded':
                assert paired(service, 'other').key == requester.key
        elif change in ('read-only', 'older'):
            # Use a different instance as the real permission editor does.
            editor = pc_pairing.PcPairs(host.data)
            editor.update_access(requester.key, pc_pairing.Access())
            if change == 'older':
                editor.update_access(requester.key, pc_pairing.Access(control=True))
        elif change == 'protected':
            host._desktop_available = lambda: False
            assert 'release' not in busy(service, requester)
        else:
            wait_for(lambda: not host._release_desktop._offers)
        assert release(service, requester, token) == STALE
        assert host._viewer is claim and inputs[0].events == [held]
        send(side, dict(held, down=False))
        wait_for(lambda: inputs[0].events[-1] == dict(held, down=False))
        still_usable(service, side)
        host._desktop_available = lambda: True
        assert release(service, requester, token) == STALE


@pytest.mark.parametrize('case', ['self', 'read-only-request', 'read-only-pair', 'read-only-display',
                                  'read-only-owner', 'no-display', 'unpaired', 'no-ack'])
def test_no_release_outside_a_controlled_desktop(service, peers, case):
    host = service[0]
    owner, requester = peers
    if case == 'read-only-owner':
        host.pc_pairs.update_access(owner.key, pc_pairing.Access())
    elif case == 'read-only-pair':
        host.pc_pairs.update_access(requester.key, pc_pairing.Access())
    elif case == 'no-display':
        host.pc_pairs.update_access(requester.key, pc_pairing.Access(view=False, control=True))
    elif case == 'unpaired':
        host.pc_pairs.remove(requester.key)
    with ExitStack() as stack:
        if case == 'no-ack':
            screen, _ = pc_display(service, owner, split=False)
            stack.enter_context(closing(screen))
        else:
            stack.enter_context(desktop(service, owner, control=case not in ('read-only-display', 'read-only-owner')))
        reply = busy(service, owner if case == 'self' else requester, control=case != 'read-only-request')
        assert 'release' not in reply
        assert not host.pc_pairs.reviews()
        assert host._viewer and not host._release_desktop._offers
        if case in ('unpaired', 'no-display'):
            assert reply['code'] == -2 and 'reason' not in reply
        else:
            assert reply == dict(type='error', code=-3,
                                 reason='desktop_transition' if case == 'no-ack' else 'desktop_active')


@pytest.mark.parametrize('other', ['files-v2', 'clipboard-v1', 'controller', 'review', 'pair'])
def test_no_collateral_disconnect_or_borrowing_the_slot(service, peers, other):
    host = service[0]
    owner, requester = peers
    third = paired(service, 'third', files=True)
    with desktop(service, owner) as (_, side, _):
        token = offer(service, requester)
        with ExitStack() as stack:
            if other == 'review':
                host.begin_file_review()
                stack.callback(host.file_grants.reviewing.clear)
                reason = 'approval_pending'
            else:
                independent = stack.enter_context(closing(connect(
                    service, owner if other == 'clipboard-v1' else third, negotiate=False,
                    request_codec='adaptive-v3' if other == 'controller' else other)[0]))
                if other == 'pair':
                    wait_for(host.pc_pairs.reviews)
                    reason = 'approval_pending'
                elif other == 'controller':
                    send(independent, configured(role='controller', display=False))
                    assert receive(independent)[1]['type'] == 'ready'
                    reason = 'controller_active'
                else:
                    assert receive(independent)[1]['type'] == ('files' if other == 'files-v2' else 'clipboard')
                    reason = 'transfer_active'
            assert busy(service, requester) == dict(type='error', code=-3, reason=reason)
            assert release(service, requester, token) == STALE
            if other == 'pair':
                review, = host.pc_pairs.reviews()
                assert host.pc_pairs.decide(review['id'], False)
                assert receive(independent) == (b'J', dict(type='denied'))
            elif other == 'controller':
                assert expect(independent, 'state', active=True)['display'] is False
                send(independent, dict(type='stop'))
            elif other == 'clipboard-v1':
                send(independent, dict(type='finish'))
                assert receive(independent) == (b'J', dict(type='done'))
        wait_for(lambda: len(host._collaborators) == 1 and not host._release_transfers)
        still_usable(service, side)
        assert release(service, requester, token) == STALE
        assert release(service, requester, offer(service, requester)) == RELEASED


@pytest.mark.parametrize('changed_owner', [False, True])
def test_offer_does_not_target_a_new_desktop_even_for_same_pair(service, peers, changed_owner):
    owner, requester = peers
    with desktop(service, owner) as (screen, _, _):
        token = offer(service, requester)
        send(screen, dict(type='stop'))
    wait_for(lambda: service[0]._viewer is None)
    replacement = paired(service, 'replacement') if changed_owner else owner
    with desktop(service, replacement) as (_, side, _):
        assert release(service, requester, token) == STALE
        still_usable(service, side)


def test_two_valid_claimants_one_winner_and_ack_after_keyup(service, peers):
    owner, first = peers
    second = paired(service, 'second')
    held = dict(type='key', code=65, down=True)
    up = dict(held, down=False)
    waiting, finish = threading.Event(), threading.Event()
    sink = FakeInput()
    original = sink.apply

    def apply(event):
        if event == up:
            waiting.set()
            assert finish.wait(3)
        original(event)

    sink.apply = apply
    host = service[0]
    host.input_factory = lambda: sink
    with desktop(service, owner) as (screen, side, _), ThreadPoolExecutor(1) as pool:
        send(side, held)
        wait_for(lambda: sink.events == [held])
        one, two = offer(service, first), offer(service, second)
        assert one != two
        reply = pool.submit(release, service, first, one)
        try:
            assert waiting.wait(2)
            assert release(service, second, two) == STALE
            assert release(service, first, one) == STALE
            assert not reply.done() and host._viewer is not None
            assert expect(screen, 'disconnect', active=True) == DISCONNECT
            assert expect(side, 'disconnect', active=True) == DISCONNECT
        finally:
            finish.set()
        assert reply.result(timeout=3) == RELEASED
        assert sink.events == [held, up] and host._viewer is None


def test_temporary_receiver_does_not_offer_or_accept_release(service):
    host = temporary(service, pc_pairing.Access(control=True))
    host.start()
    case = (host, *service[1:])
    guest = SimpleNamespace(data=host.data/'client')
    try:
        screen, _ = pc_display(case, guest, split=False)
        with closing(screen):
            assert busy(case, guest, split=False) == dict(type='error', code=-3, reason='temporary_access')
            assert release(case, guest, 'a'*43)['type'] == 'error'
            assert not host.ended.is_set() and host._viewer and host._release_desktop is None
    finally:
        host.stop()


def test_legacy_mobile_viewer_gets_no_pc_release(service, peers):
    _, requester = peers
    with closing(open_screen(service, control=False)[0]) as screen:
        wait_for(lambda: service[0]._release_desktop.view.first_ack)
        reply = busy(service, requester)
        assert reply == dict(type='error', code=-3, reason='desktop_active')
        assert release(service, requester, 'a'*43) == STALE
        assert service[0]._viewer
        send(screen, dict(type='stop'))


def signed_desktop(service, peer, name):
    wire = service[1]()
    hello = receive(wire)[1]
    proof = pc_pairing.proof(pc_pairing.identity(peer.data), hello['host'], hello['nonce'], 'adaptive-v3', name=name)
    send(wire, proof)
    send(wire, configured(role='display', display=True))
    return wire


def test_older_android_parsers_get_the_exact_legacy_fields(service, peers):
    owner, requester = peers
    with desktop(service, owner):
        with closing(signed_desktop(service, requester, 'Handy Android')) as android:
            assert receive(android) == (b'J', dict(type='error', code=-3, reason='desktop_active'))
        with service[1]() as mobile:
            service[2](mobile, dict(codec='adaptive-v3'))
            send(mobile, configured(role='display', display=True))
            error = receive(mobile)[1]
            assert set(error) == {'type', 'code', 'message'} and error['code'] == -3
        with closing(signed_desktop(service, requester, 'Handy Android v2')) as android:
            reply = receive(android)[1]
            assert reply['reason'] == 'desktop_active' and reply['release']
    wait_for(lambda: not service[0]._viewer)
    with closing(signed_desktop(service, owner, 'Handy Android')) as android:
        expect(android, 'ready')
        first, _ = expect(android, 'frame', active=True)
        ack(android, first)
        wait_for(lambda: service[0]._release_desktop.view.first_ack)
        assert busy(service, requester) == dict(type='error', code=-3, reason='desktop_active')
        still_usable(service, android)


def test_pending_pongs_cannot_hide_the_disconnect_or_inject_late_input(service, peers, monkeypatch):
    # Simulate a delayed reader on both lanes while an earlier ping is outstanding.
    host = service[0]
    owner, requester = peers
    lanes = set()
    original = host._write

    async def track(writer, lock, kind, msg, *args, **kwargs):
        await original(writer, lock, kind, msg, *args, **kwargs)
        if kind == b'J' and msg['type'] == 'ping':
            lanes.add(writer)

    monkeypatch.setattr(host, '_write', track)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .1)
    with desktop(service, owner) as (screen, side, _):
        wait_for(lambda: len(lanes) == 2)
        assert release(service, requester, offer(service, requester)) == RELEASED
        assert host._viewer is None
        send(side, dict(type='key', code=66, down=True))
        assert expect(side, 'disconnect', active=True) == DISCONNECT
        assert expect(screen, 'disconnect', active=True) == DISCONNECT
        assert not service[4][0].events


def test_clipboard_closes_with_authority_before_the_terminal_notification(service, peers, monkeypatch):
    host = service[0]
    owner, requester = peers
    retiring, resume = threading.Event(), threading.Event()
    original = host._terminal

    async def delayed(writer, lock, message, tasks=()):
        if tasks:
            retiring.set()
            while not resume.is_set():
                await asyncio.sleep(.005)
        return await original(writer, lock, message, tasks)

    monkeypatch.setattr(host, '_terminal', delayed)
    with desktop(service, owner) as (screen, _, _), ThreadPoolExecutor(1) as pool:
        command = pool.submit(release, service, requester, offer(service, requester))
        try:
            assert retiring.wait(2) and not command.done()
            with closing(connect(service, owner, negotiate=False, request_codec='clipboard-v1')[0]) as clip:
                kind, error = receive(clip)
                assert kind == b'J' and error['type'] == 'error' and error['code'] == -8
        finally:
            resume.set()
        assert command.result(timeout=3) == RELEASED
        assert expect(screen, 'disconnect', active=True) == DISCONNECT


def test_failed_key_release_cannot_issue_a_success_receipt(service, peers):
    host = service[0]
    owner, requester = peers
    sink = FakeInput()
    original = sink.apply

    def apply(event):
        if event.get('down') is False:
            raise OSError('synthetic')
        original(event)

    sink.apply = apply
    host.input_factory = lambda: sink
    with desktop(service, owner) as (_, side, _):
        send(side, dict(type='key', code=65, down=True))
        wait_for(lambda: sink.events)
        token = offer(service, requester)
        with pytest.raises((EOFError, OSError)):
            release(service, requester, token)
        assert not host._viewer and host.listening
        assert release(service, requester, token) == STALE


def saved_clients(service, peers):
    host = service[0]
    for client in peers:
        pc_pairing.write_map(client.data/'pc-peers.json', {host.host: host._host_hash})

    def fresh(client):
        return pc_client.Peer(client.data, host.host, host.port)
    return fresh


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('paused', [False, True])
def test_desktop_to_desktop_handoff_ends_both_old_lanes_without_a_retry(service, peers, paused, split):
    """Exercise both production client and host code, including the detached proof."""
    host, _, _, _, inputs, *_ = service
    owner, requester = peers
    fresh = saved_clients(service, peers)
    config = configuration()
    old = Desktop(fresh(owner), ack_on_paint=True, split=split)
    with running(old, config) as initial:
        wait_for(lambda: host._release_desktop.view.first_ack)
        assert old.split_input == split
        key = dict(type='key', code=65, down=True)
        old.send(key)
        wait_for(lambda: inputs and inputs[0].events == [key])
        if paused:
            old.set_foreground(False)
            wait_for(lambda: old.paused)
        attempt = fresh(requester)
        with pytest.raises(pc_client.SessionBusy) as busy_error:
            Desktop(attempt, split=split).run(config)
        notice = busy_error.value.desktop_offer(attempt, config)
        assert notice and not initial.done() and not pc_client.transient(busy_error.value)
        assert busy_error.value.desktop_offer(attempt, config) is None
        fresh(requester).release_desktop(notice)
        with pytest.raises(pc_client.DesktopEnded) as stopped:
            initial.result(timeout=3)
        assert not pc_client.transient(stopped.value)
        assert old.peer.cancelled.is_set()
        assert not split or old.peer.input_peer.cancelled.is_set()
        assert inputs[0].events == [key, dict(key, down=False)]
        assert not host._collaborators and not host._split_sessions
    replacement = Desktop(fresh(requester), ack_on_paint=True, split=split)
    with running(replacement, config) as accepted:
        assert not accepted.done() and host.listening and not host.pc_pairs.reviews()
        assert host.pc_viewer[0].hex() == requester.key
        assert len(host._collaborators) == 1
        with pytest.raises(pc_client.PeerError):
            fresh(requester).release_desktop(notice)
        assert not accepted.done() and host.pc_viewer[0].hex() == requester.key


def test_split_disconnect_reaches_the_input_lane_despite_stalled_video(service, peers, monkeypatch):
    host = service[0]
    owner, requester = peers
    fresh = saved_clients(service, peers)
    initial, resume = threading.Event(), threading.Event()
    drain = host._media_drain

    async def stalled(writer, deadline, typ, total, queued, started):
        await drain(writer, deadline, typ, total, queued, started)
        if total == queued:
            initial.set()
            while not resume.is_set():
                await asyncio.sleep(.005)

    monkeypatch.setattr(host, '_media_drain', stalled)
    old = Desktop(fresh(owner), ack_on_paint=True)
    with running(old) as task, ThreadPoolExecutor(1) as pool:
        try:
            assert initial.wait(2)
            wait_for(lambda: host._release_desktop.view.first_ack)
            attempt = fresh(requester)
            with pytest.raises(pc_client.SessionBusy) as busy_error:
                Desktop(attempt).run(configuration())
            notice = busy_error.value.desktop_offer(attempt, configuration())
            assert notice and not task.done()
            command = pool.submit(fresh(requester).release_desktop, notice)
            with pytest.raises(pc_client.DesktopEnded) as stopped:
                task.result(timeout=3)
            assert not pc_client.transient(stopped.value)
            command.result(timeout=4)
            assert not host._viewer and host.listening
        finally:
            resume.set()


def test_late_input_cleanup_never_posts_to_a_stopped_listener(service, peers, monkeypatch):
    """A late worker must not even attempt to wake a closing IOCP handle."""
    host = service[0]
    owner, _ = peers
    entered, finish = threading.Event(), threading.Event()

    def delay_release():
        entered.set()
        assert finish.wait(5)
        original()

    with desktop(service, owner, split=False):
        worker, loop = host._release_desktop.view.worker, host._loop
        original = worker.target.release_all
        monkeypatch.setattr(worker.target, 'release_all', delay_release)
        try:
            host.stop()
            assert entered.wait(1) and loop.is_closed()
            assert host._viewer is not None
            post = Mock()
            monkeypatch.setattr(loop, 'call_soon_threadsafe', post)
        finally:
            finish.set()
            worker.thread.join(2)
        assert worker.finished.is_set() and not worker.thread.is_alive()
        assert host._viewer is None and not host._collaborators
        post.assert_not_called()


@pytest.mark.parametrize('stage', ['restore', 'gather'])
def test_host_stop_during_old_channel_cleanup_leaves_no_claim_or_open_tls(service, peers, monkeypatch, stage):
    host = service[0]
    owner, _ = peers
    blocked, transports = threading.Event(), []
    accept = host._accept_tls

    async def observe(*args):
        transport, protocol = await accept(*args)
        transports.append(transport)
        return transport, protocol

    async def waiting():
        blocked.set()
        await asyncio.Event().wait()

    async def watcher(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            await waiting()

    monkeypatch.setattr(host, '_accept_tls', observe)
    if stage == 'gather':
        monkeypatch.setattr(host, '_revocation', watcher)
    with desktop(service, owner, split=False) as (screen, _, _):
        if stage == 'restore':
            monkeypatch.setattr(host._release_desktop.view.display, 'close', waiting)
        send(screen, dict(type='stop'))
        assert blocked.wait(2)
        host.stop()
        assert len(transports) == 1 and transports[0].is_closing()
        wait_for(lambda: not host._collaborators and host._viewer is None)
        assert not host._connections


@pytest.mark.parametrize('state,flags,name,allowed', [
    (0, 1, 'Default', True), (0, 0, 'Default', False), (0, -1, 'Default', False),
    (4, 1, 'Default', False), (0, 1, 'Winlogon', False), (0, 1, 'ScreenSaver', False),
    (0, 1, None, False)
])
def test_protection_guard_fails_closed_without_changing_the_desktop(state, flags, name, allowed):
    # No Windows APIs are invoked. Build just the documented WTSINFOEXW prefix.
    user, wts = Mock(), Mock()
    header = (c.c_int32 * 5)(1, 0, 3, state, flags)

    def query(server, session, info, result, size):
        assert server is None and session == 0xffffffff and info == 25
        result._obj.value, size._obj.value = c.addressof(header), c.sizeof(header)
        return True

    def desktop(handle, info, result, size, _):
        assert handle == 11 and info == 2 and size == c.sizeof(result)
        result.value = name
        return True

    wts.WTSQuerySessionInformationW.side_effect = query
    user.OpenInputDesktop.return_value = 11 if name else None
    user.GetUserObjectInformationW.side_effect = desktop
    assert desktop_release._interactive_session(user, wts) is allowed
    wts.WTSFreeMemory.assert_called_once()
    if state == 0 and flags == 1 and name:
        user.CloseDesktop.assert_called_once_with(11)
    user.SwitchDesktop.assert_not_called()


def test_desktop_observer_reuses_library_handles_but_never_the_unlocked_state(monkeypatch):
    loader = Mock(return_value=object())
    probe = Mock(side_effect=[True, False, True])
    monkeypatch.setattr(desktop_release, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(desktop_release, 'c', SimpleNamespace(WinDLL=loader))
    monkeypatch.setattr(desktop_release, '_interactive_session', probe)
    assert [desktop_release.desktop_available() for _ in range(3)] == [True, False, True]
    assert loader.call_count == 2 and probe.call_count == 3
