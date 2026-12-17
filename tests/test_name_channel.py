"""Only the authenticated, successful session may initiate a name exchange."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import socket
import ssl

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from tests.test_office_server import service, receive, send, until, b64
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import approved, wait_for
from windows import device_directory as directory, device_names as names, pc_pairing
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


def companion(peer):
    item = Peer(peer.data, peer.address, peer.port)
    item.expected_public_id = peer.public_id
    return item


def test_no_connection_no_exchange_then_an_authorized_live_desktop(service):
    server, _, _, captures, inputs, _, data = service
    setup_display(server)
    peer = approved(service)
    pin = peer.fingerprint
    names.rename_local(data, '书房', 0)
    names.rename_local(peer.data, '小电脑', 0)
    with pytest.raises(PeerError):
        companion(peer).device_name(pin)
    assert not (captures or inputs or server.pc_pairs.reviews())
    assert names.label(data, 'pc:' + peer.public_id) == ''
    desktop = Desktop(peer)
    with ThreadPoolExecutor(1) as workers:
        work = workers.submit(desktop.run, configuration('office'))
        try:
            wait_for(lambda: work.done() or not desktop.frames.empty())
            if work.done():
                work.result()
            assert companion(peer).device_name(pin).name == '书房'
            assert names.label(data, 'pc:' + peer.public_id) == '小电脑'
            names.rename_peer(peer.data, 'host:' + pin, '主机 🖥')
            assert companion(peer).device_name(pin).name == '主机 🖥'
            assert names.local(data).name == '主机 🖥'
            assert len(captures) == len(inputs) == 1
            assert not inputs[0].events
        finally:
            peer.cancel()
    wait_for(lambda: not server._name_sessions)
    with pytest.raises(PeerError):
        companion(peer).device_name(pin)
    assert not server.pc_pairs.reviews()
    log = (data / 'office.log').read_text()
    assert all(value not in log for value in ('小电脑', '主机', pin, peer.public_id))


def test_file_operation_can_synchronize_once_without_capture_or_input(service):
    server, _, _, captures, inputs, _, data = service
    peer = approved(service)
    names.rename_local(data, '文件机', 0)
    peer.listing()
    assert companion(peer).device_name(peer.fingerprint).name == '文件机'
    with pytest.raises(PeerError):
        companion(peer).device_name(peer.fingerprint)
    assert not (captures or inputs or server.pc_pairs.reviews())


def test_local_identity_and_pin_must_match_before_opening_any_connection(service, monkeypatch):
    peer = approved(service)
    def unexpected(*args, **kwargs):
        pytest.fail('a missing identity should not open a network connection')
    monkeypatch.setattr(socket, 'create_connection', unexpected)
    with pytest.raises(PeerError):
        Peer(peer.data, peer.address, peer.port).device_name(peer.fingerprint)
    invalid = companion(peer)
    invalid.expected_public_id = '1'*64
    with pytest.raises(PeerError):
        invalid.device_name(peer.fingerprint)
    with pytest.raises(PeerError):
        companion(peer).device_name('1'*64)


def _tls(service, alpn=True):
    server, *_, data = service
    ctx = ssl.create_default_context(cafile=str(data/'credentials'/'cert.pem'))
    ctx.check_hostname = False
    if alpn:
        ctx.set_alpn_protocols([names.ALPN])
    sock = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.port), timeout=4),
                           server_hostname='localhost')
    assert sock.selected_alpn_protocol() == (names.ALPN if alpn else None)
    return sock


@pytest.mark.parametrize('alpn,codec', [(False, names.CODEC), (True, 'pair'), (True, 'files-v1')])
def test_name_channel_must_negotiate_the_same_explicit_protocol(service, alpn, codec):
    server, _, _, captures, inputs, _, data = service
    key = pc_pairing.identity(data/'isolated')
    with _tls(service, alpn) as sock:
        hello = until(sock, 'hello')
        send(sock, pc_pairing.proof(key, hello['host'], hello['nonce'], codec))
        reply = receive(sock)[1]
        assert reply['type'] == 'error'
    assert not (captures or inputs or server.pc_pairs.reviews())
    assert not (data/names.FILE).exists()


def test_mobile_der_proof_only_with_correct_signature_and_active_link(service):
    receiver, connect, auth, captures, inputs, _, data = service
    mobile = data/'synthetic-phone'
    key = serialization.load_der_private_key((data/'client.pk8').read_bytes(), None)
    raw = (data/'client.der').read_bytes()
    peer = 'mobile:' + hashlib.sha256(raw).hexdigest()
    pin = hashlib.sha256((data/'host.der').read_bytes()).hexdigest()
    pc_pairing.write_map(mobile/'pc-peers.json', {'127.0.0.1':pin})
    names.rename_local(mobile, '安卓端', 0)
    names.rename_local(data, '我的台式机', 0)
    with connect() as main:
        auth(main)
        until(main, 'ready')
        assert receive(main)[0] == b'F'
        for valid in (False, True):
            with _tls(service) as sock:
                nonce = until(sock, 'hello')['nonce']
                session = directory.Session(mobile, 'host:'+pin, '127.0.0.1', pin, nonce, server=False)
                challenge = 'LRO1\n' + pin + '\n' + nonce + ('\n'+names.CODEC if valid else '')
                proof = key.sign(challenge.encode(), padding.PKCS1v15(), hashes.SHA256())
                send(sock, dict(type='auth', cert=b64(raw), signature=b64(proof), codec=names.CODEC))
                if not valid:
                    assert receive(sock)[1]['type'] == 'error'
                    assert names.label(data, peer) == ''
                    continue
                send(sock, session.hello())
                session.accept(receive(sock)[1])
                send(sock, session.packet())
                session.receive(receive(sock)[1])
                send(sock, session.confirmation())
                assert receive(sock)[1] == {'type':'name_done'}
        send(main, {'type':'stop'})
    assert names.label(data, peer) == '安卓端'
    assert names.label(mobile, 'host:'+pin) == '我的台式机'
    assert len(captures) == len(inputs) == 1


def test_standalone_read_only_ceiling_even_with_existing_control_grant(service):
    from windows.pc_share import ViewReceiver
    prev, _, _, captures, inputs, _, data = service
    approved(service, clipboard=True)
    prev.stop()
    view = ViewReceiver(data, prev.host, prev.host, port=0,
                        capture_factory=prev.capture_factory, input_factory=prev.input_factory)
    setup_display(view)
    view.start()
    try:
        peer = Peer(data/'client', view.host, view.port)
        names.rename_local(data, '禁止改写', 0)
        names.rename_local(peer.data, '客厅', 0)
        desktop = Desktop(peer)
        with ThreadPoolExecutor(1) as workers:
            work = workers.submit(desktop.run, configuration('office'))
            try:
                wait_for(lambda: work.done() or not desktop.frames.empty())
                if work.done():
                    work.result()
                link = companion(peer)
                assert link.device_name(peer.fingerprint).name == '禁止改写'
                names.rename_peer(peer.data, 'host:'+peer.fingerprint, '不应通过')
                denied = companion(peer).device_name(peer.fingerprint)
                assert denied.status == 'denied' and not denied.writable
                assert denied.name == names.label(peer.data,'host:'+peer.fingerprint) == '禁止改写'
                assert names.local(data).name == '禁止改写'
                assert names.label(data, 'pc:'+peer.public_id) == '客厅'
                assert not inputs and not view.done
            finally:
                peer.cancel()
    finally:
        view.stop()
