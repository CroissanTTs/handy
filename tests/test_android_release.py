"""Android desktop release against generated Apple-shaped replies and the isolated Windows receiver."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import secrets
import socket
import ssl
import subprocess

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
        assert [codec for _, codec in proof] == ['adaptive-v4', 'desktop-release-v1', 'adaptive-v4', 'input-v1',
                                                 'adaptive-v4', 'desktop-release-v1']
        assert len(set(reader for reader, _ in proof)) == 6
        assert not receiver.pc_pairs.reviews() and receiver.listening
        assert len(receiver.pc_pairs.devices()) == 2
