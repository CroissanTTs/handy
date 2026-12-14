"""Independent PC input on TLS. Only loopback, transient keys and fake data."""
from contextlib import closing
import hashlib
import socket
import ssl
import struct

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import setup, configured
from tests.test_pc_permissions import scoped, change
from tests.test_pc_remote import wait_for
from windows import pc_pairing as pair


def test_signed_ed25519_side_has_only_one_purpose():
    key = Ed25519PrivateKey.generate()
    host, nonce, session = '0'*64, 'a'*43, 'b'*43
    proof = pair.proof(key, host, nonce, 'input-v1', session=session)
    assert pair.verify(proof, host, nonce).hex() == pair.public_id(key)
    signature_input = '\n'.join(('LRPC1', host, nonce, 'input-v1', proof['name'], session)).encode()
    key.public_key().verify(bytes.fromhex(proof['signature']), signature_input)
    with pytest.raises(InvalidSignature):
        pair.verify(dict(proof, session='c'*43), host, nonce)
    remapped = dict(proof)
    remapped.pop('session')
    with pytest.raises(ValueError):
        pair.verify(remapped, host, nonce)
    with pytest.raises(ValueError):
        pair.verify(dict(proof, codec='pair'), host, nonce)
    for invalid in ('a', 'b'*44, '', None, 123):
        with pytest.raises(ValueError):
            pair.proof(key, host, nonce, 'input-v1', session=invalid)
    with pytest.raises(ValueError):
        pair.proof(key, host, nonce, 'adaptive-v3', session=session)


def connect(service, client, *, session=None, negotiate=True, key=None, tiles=False, request_codec=None):
    host, *_, data = service
    tls = ssl.create_default_context(cafile=str(data/'credentials/cert.pem'))
    tls.check_hostname = False
    if negotiate:
        tls.set_alpn_protocols((['handy-pc-tiles-v1'] if tiles else []) + ['handy-pc-v4'])
    sock = tls.wrap_socket(socket.create_connection(('127.0.0.1',host.port),timeout=3),server_hostname='localhost')
    try:
        if negotiate:
            assert sock.selected_alpn_protocol() == ('handy-pc-tiles-v1' if tiles else 'handy-pc-v4')
        hello = until(sock, 'hello')
        assert hashlib.sha256(sock.getpeercert(True)).hexdigest() == hello['host']
        codec = request_codec or ('input-v1' if session else 'adaptive-v4')
        send(sock, pair.proof(key or pair.identity(client.data), hello['host'], hello['nonce'], codec, session=session))
        return sock, hello['nonce']
    except BaseException:
        sock.close()
        raise


def display(service, peer, *, control=True):
    sock, nonce = connect(service, peer)
    try:
        send(sock,configured(role='display',display=True,input=control))
        caps = until(sock,'ready')
        assert caps['codec'] == 'adaptive-v4' and caps['platform'] == 'windows'
        until(sock,'state')
        kind, raw = receive(sock)
        assert kind in (b'F',b'V')
        send(sock,dict(type='ack',sequence=struct.unpack_from('!I',raw,2)[0]))
        return sock, nonce, set(caps['capabilities'])
    except BaseException:
        sock.close()
        raise


def test_no_alpn_cannot_use_v4(service):
    peer = scoped(service, pair.Access(control=True))
    with closing(connect(service, peer, negotiate=False)[0]) as bad:
        assert until(bad,'error')['code'] < 0
    assert not service[3] and not service[4]


@pytest.mark.parametrize('grant,request_input', [(False,True),(True,False),(False,False)])
def test_view_has_no_grant_or_implicit_side(service, grant, request_input):
    host = service[0]
    setup(host)
    peer = scoped(service,pair.Access(control=grant))
    screen, session, features = display(service, peer, control=request_input)
    with closing(screen):
        assert not features.intersection({'input','input-v1','display-mode','viewport'})
        assert not host._split_sessions and not service[4]
        with closing(connect(service,peer,session=session)[0]) as denied:
            assert until(denied,'error')['code'] < 0
        send(screen,dict(type='key',code=65,down=True))
        assert until(screen,'error')['code'] == -2
        assert not service[4]


def test_only_bound_keys_on_separate_stream_and_revocation_releases(service):
    host, _, _, _, events, *_ = service
    setup(host)
    peer = scoped(service, pair.Access(control=True))
    screen, session, features = display(service, peer)
    with closing(screen):
        assert {'input','input-v1'} <= features
        for kwargs in (dict(session=session,negotiate=False),
                       dict(session='z'*43),
                       dict(session=session,key=Ed25519PrivateKey.generate())):
            with closing(connect(service,peer,**kwargs)[0]) as rejected:
                assert until(rejected,'error')['code'] < 0
        with closing(connect(service,peer,session=session)[0]) as side:
            assert receive(side) == (b'J',{'type':'input_ready'})
            assert not host._mobile_sessions
            with closing(connect(service,peer,session=session)[0]) as duplicate:
                assert until(duplicate,'error')['code'] == -4
            send(side,dict(type='key',code=65,down=True))
            wait_for(lambda: events and events[0].events)
            change(service, pair.Access(control=False))
            wait_for(lambda: not host._collaborators and not host._split_sessions)
            assert events[0].events == [dict(type='key',code=65,down=flag) for flag in (True,False)]
    assert session.encode() not in (host.data/'office.log').read_bytes()


def test_readonly_request_does_not_activate_an_old_clipboard_grant(service):
    from windows.pc_client import PeerError
    setup(service[0])
    peer = scoped(service,pair.Access(control=True,files=True,clipboard=True))
    screen, _, features = display(service,peer,control=False)
    with closing(screen):
        assert 'clipboard-v1' not in features
        with pytest.raises(PeerError):
            peer.connect('clipboard-v1')
        assert not service[4]


@pytest.mark.parametrize("offer,tile", [(True, None), (True, "dict-v2"), (True, False), (False, "dict-v1")])
def test_pc_tiles_are_bound_to_negotiation_and_initial_settings(service, offer, tile):
    setup(service[0])
    peer = scoped(service, pair.Access(control=True))
    with closing(connect(service, peer, tiles=offer)[0]) as bad:
        options = {"tile_codec": tile} if tile is not None else {}
        send(bad, configured(role='display', display=True, input=True, **options))
        assert until(bad, 'error')['code'] < 0
    assert not service[3] and not service[4]


@pytest.mark.parametrize("bad_codec", ["pair","input-v1","adaptive-v3","files-v1","files-v2","clipboard-v1"])
def test_tile_offer_is_for_display_only(service, bad_codec):
    setup(service[0])
    peer = scoped(service, pair.Access(control=True))
    with closing(connect(service, peer, tiles=True, request_codec=bad_codec,
                         session="a"*43 if bad_codec=="input-v1" else None)[0]) as bad:
        assert until(bad, "error")["code"] < 0
    assert not service[3] and not service[4]


def test_tile_profile_rejects_extension_in_follow_up_sends(service):
    setup(service[0])
    peer = scoped(service, pair.Access(control=True))
    with closing(connect(service, peer, tiles=True)[0]) as display_socket:
        config = configured(role="display", display=True, input=False, tile_codec="dict-v1")
        send(display_socket, config)
        ready = until(display_socket, "ready")
        assert ready["codec"] == "adaptive-v4" and "input" not in ready["capabilities"]
        until(display_socket, "state")
        assert receive(display_socket)[0] in (b"V", b"F")
        send(display_socket, config)
        assert until(display_socket, "error")["code"] < 0
    assert not service[4]
