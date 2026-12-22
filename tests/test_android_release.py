"""Android desktop release against generated Apple-shaped replies and the isolated Windows receiver."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import secrets
import socket
import ssl
import subprocess
import time

import pytest

from tests.test_android_pc import JDK, host, java
from tests.test_desktop_release_host import desktop, offer, paired, release
from tests.test_display_pause_host import expect, pause
from tests.test_office_server import service, receive, send
from tests.test_office_session_v3 import setup
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_pairing


def run(java, directory, port, mode):
    result = subprocess.run([JDK / 'java.exe', '-cp', java, 'com.limelight.control.PcDesktopReleaseTest',
                             directory, str(port), mode], check=True, stdout=subprocess.PIPE, timeout=22)
    assert result.stdout == b''


def test_android_desktop_status_and_owner_are_read_only(java, tmp_path):
    host(tmp_path, 'host')
    run(java, tmp_path, 0, 'presence')


def test_mobile_release_bound_to_explicit_request_and_exact_result(java, tmp_path):
    host(tmp_path, 'host')
    run(java, tmp_path, 0, 'matrix')


@contextmanager
def link(server, tls, fingerprint, codec, *, session=None, alpn=None):
    raw, _ = server.accept()
    raw.settimeout(8)
    with tls.wrap_socket(raw, server_side=True) as peer:
        assert peer.selected_alpn_protocol() == alpn
        nonce = secrets.token_urlsafe(32)
        send(peer, dict(type='hello', host=fingerprint, nonce=nonce))
        tag, proof = receive(peer)
        name = 'Handy Android v2' if codec.startswith('adaptive-v') else 'Handy Android'
        assert tag == b'J' and proof['codec'] == codec and proof['name'] == name
        assert proof.get('session') == session
        public = pc_pairing.verify(proof, fingerprint, nonce)
        yield peer, public, nonce


@pytest.mark.parametrize('mode', ['active', 'paused', 'changed', 'stale', 'lost', 'forgotten',
                                  'disconnect-main', 'disconnect-input'])
def test_android_apple_69_conflict_over_pinned_tls(java, tmp_path, mode):
    tls, fingerprint = host(tmp_path, 'host')
    tls.set_alpn_protocols(['handy-pc-v4'])
    token = secrets.token_urlsafe(32)
    split = mode not in ('active', 'disconnect-main')
    if not split:
        tls.set_alpn_protocols([])
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen(3)
        server.settimeout(9)
        task = pool.submit(run, java, tmp_path, server.getsockname()[1], mode)
        codec = 'adaptive-v4' if split else 'adaptive-v3'
        with link(server, tls, fingerprint, codec, alpn='handy-pc-v4' if split else None) as (peer, public, nonce):
            tag, config = receive(peer)
            assert tag == b'J' and config['role'] == 'display' and config['display']
            if mode.startswith('disconnect'):
                send(peer, dict(type='ready', width=320, height=200, fps_limit=24, tile=64, codec=codec,
                                platform='macos', capabilities=['input'] + (['input-v1'] if split else [])))
                send(peer, dict(type='state', width=320, height=200, display=True, adapted=False, reason='disabled'))
                if split:
                    with link(server, tls, fingerprint, 'input-v1', session=nonce, alpn='handy-pc-v4') as channel:
                        side, signed, _ = channel
                        assert signed == public
                        send(side, dict(type='input_ready'))
                        send(side, dict(type='disconnect'))
                        task.result()
                else:
                    send(peer, dict(type='disconnect'))
                    task.result()
            else:
                reason = 'desktop_paused' if mode == 'paused' else 'desktop_active'
                send(peer, dict(type='error', code=-3, reason=reason, release=token))
        if mode == 'changed':
            wrong, _ = host(tmp_path, 'other')
            raw, _ = server.accept()
            raw.settimeout(8)
            try:
                with wrong.wrap_socket(raw, server_side=True) as rejected:
                    assert not rejected.recv(1)
            except (ssl.SSLError, ConnectionError):
                pass
        elif mode != 'forgotten' and not mode.startswith('disconnect'):
            with link(server, tls, fingerprint, 'desktop-release-v1', session=token) as (peer, signed, fresh):
                assert signed == public and fresh not in (nonce, token)
                if mode != 'lost':
                    send(peer, dict(type='error', code=-4) if mode == 'stale' else dict(type='desktop_released'))
        task.result()
        server.settimeout(.08)
        with pytest.raises(socket.timeout):
            server.accept()
        assert token.encode() not in (tmp_path / 'handy-pc-v1').read_bytes()


@pytest.mark.parametrize('paused', [False, True])
def test_android_explicit_release_and_single_admission_to_windows(java, service, monkeypatch, paused):
    receiver, *_, directory = service
    setup(receiver)
    monkeypatch.setattr(receiver, '_desktop_available', lambda: True)
    owner = paired(service, 'owner')
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(run, java, directory, receiver.port, 'pair')
        wait_for(lambda: task.done() or receiver.pc_pairs.reviews(), seconds=8)
        if task.done():
            task.result()
        row, = receiver.pc_pairs.reviews()
        assert receiver.pc_pairs.decide(row['id'], True, access=pc_pairing.Access(control=True))
        task.result()
    with desktop(service, owner) as (screen, side, _):
        if paused:
            pause(screen, True)
        requests = record_requests(receiver, monkeypatch)
        # Keep servicing both original lanes during JVM startup, including any heartbeat.
        with ThreadPoolExecutor(3) as pool:
            notices = [pool.submit(expect, channel, 'disconnect', active=True) for channel in (screen, side)]
            android = pool.submit(run, java, directory, receiver.port, 'windows-paused' if paused else 'windows')
            for notice in notices:
                assert notice.result() == dict(type='disconnect')
            # Reverse the two roles. The former claimant must now end without automatic re-entry.
            wanted = 'desktop_paused' if paused else 'desktop_active'
            def admitted():
                current = receiver._release_desktop
                return android.done() or (current is not None and current.reason == wanted
                                          and current.view.split.bound.is_set())
            wait_for(admitted)
            if android.done():
                android.result()
            ticket = offer(service, owner, paused=paused)
            assert release(service, owner, ticket) == dict(type='desktop_released')
            android.result()
        proof = [(reader, p['codec']) for reader, p in requests if p['type'] == 'pc_auth']
        assert [codec for _, codec in proof] == ['desktop-status-v1', 'adaptive-v4', 'desktop-owner-v1',
                                                 'desktop-release-v1', 'adaptive-v4', 'input-v1',
                                                 'adaptive-v4', 'desktop-release-v1']
        assert len(set(reader for reader, _ in proof)) == 8
        assert not receiver.pc_pairs.reviews() and receiver.listening
        assert len(receiver.pc_pairs.devices()) == 2


@pytest.mark.parametrize('mode', ['status-IDLE', 'status-UNKNOWN', 'status-UNSUPPORTED', 'status-IDENTITY',
                                  'owner-cancel', 'owner-stale', 'owner-old'])
def test_android_pinned_status_or_lookup_never_starts_or_releases_a_desktop(java, tmp_path, mode):
    tls, fp = host(tmp_path, 'host')
    alpn = 'handy-desktop-status-v1'
    tls.set_alpn_protocols([alpn, 'handy-pc-v4'])
    token = secrets.token_urlsafe(32)
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen(3)
        server.settimeout(6)
        task = pool.submit(run, java, tmp_path, server.getsockname()[1], mode)
        if mode.startswith('owner-'):
            with link(server, tls, fp, 'adaptive-v4', alpn='handy-pc-v4') as (viewer, public, nonce):
                assert receive(viewer)[1]['role'] == 'display'
                send(viewer, dict(type='error', code=-3, reason='desktop_active', release=token))
        if mode in ('status-UNKNOWN', 'status-UNSUPPORTED', 'owner-old', 'status-IDENTITY'):
            if mode == 'status-IDENTITY':
                tls, _ = host(tmp_path, 'other')
            else:
                tls.set_alpn_protocols(['handy-pc-v4'])
            raw, _ = server.accept()
            raw.settimeout(4)
            if mode == 'status-IDENTITY':
                with pytest.raises((ssl.SSLError, ConnectionError)):
                    tls.wrap_socket(raw, server_side=True)
            else:
                with tls.wrap_socket(raw, server_side=True) as old:
                    assert old.selected_alpn_protocol() is None
                    if mode.startswith('status-'):
                        # RC 23 sends a pinned hello but does not select the status channel.
                        nonce = 'invalid' if mode == 'status-UNKNOWN' else secrets.token_urlsafe(32)
                        send(old, dict(type='hello', host=fp, nonce=nonce))
                    assert old.recv(1) == b''
        elif mode == 'status-IDLE':
            with link(server, tls, fp, 'desktop-status-v1', alpn=alpn) as (peer, _, _):
                send(peer, dict(type='desktop_status', state='idle'))
                assert peer.recv(1) == b''
        else:
            with link(server, tls, fp, 'desktop-owner-v1', session=token, alpn=alpn) as (peer, signed, fresh):
                assert public == signed and fresh not in (token, nonce)
                send(peer, dict(type='error', code=-4) if mode == 'owner-stale' else
                     dict(type='desktop_owner', controller_name='书房平板'))
                assert peer.recv(1) == b''
        task.result()
        server.settimeout(.08)
        with pytest.raises(socket.timeout):
            server.accept()
        assert token.encode() not in (tmp_path / 'handy-pc-v1').read_bytes()


@pytest.mark.parametrize('closed_first,missing', [('screen', True), ('input', True),
                                                  ('screen', False), ('input', False)])
def test_android_terminal_reason_survives_lane_order(java, tmp_path, closed_first, missing):
    tls, fp = host(tmp_path, 'host')
    tls.set_alpn_protocols(['handy-pc-v4'])
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen(3)
        server.settimeout(7)
        task = pool.submit(run, java, tmp_path, server.getsockname()[1], 'disconnect-replaced')
        with link(server, tls, fp, 'adaptive-v4', alpn='handy-pc-v4') as (screen, public, nonce):
            assert receive(screen)[1]['role'] == 'display'
            send(screen, dict(type='ready', width=320, height=200, fps_limit=24, tile=64,
                              codec='adaptive-v4', platform='macos',
                              capabilities=['input', 'input-v1', 'desktop-end-v1']))
            assert receive(screen) == (b'J', {'type': 'desktop_end_support'})
            send(screen, dict(type='state', width=320, height=200, display=True, adapted=False, reason='disabled'))
            with link(server, tls, fp, 'input-v1', session=nonce, alpn='handy-pc-v4') as (side, signed, _):
                assert signed == public
                send(side, dict(type='input_ready'))
                send(side, dict(type='ping'))
                assert receive(side) == (b'J', {'type': 'pong'})
                first, second = (screen, side) if closed_first == 'screen' else (side, screen)
                if missing:
                    first.shutdown(socket.SHUT_RDWR)
                else:
                    send(first, dict(type='disconnect'))
                time.sleep(.035)
                send(second, dict(type='disconnect', reason='desktop_replaced'))
                task.result()
