"""Bound PC microphone. The only devices in this suite are in-memory doubles."""
from contextlib import closing, contextmanager
import struct
import threading

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.test_office_server import service, receive, until
from tests.test_office_session_v3 import setup
from tests.test_pc_permissions import scoped, change
from tests.test_pc_split_host import connect, display
from tests.test_pc_split_client import running
from tests.test_pc_sync_host import check_input
from tests.test_pc_mic_wire import APPLE, vector
from windows import pc_client, pc_pairing as pair
from windows.pc_desktop import Desktop, ReceiverFeatures

MIC = 'mic-opus-v1'
CONTROL = pair.Access(control=True)
SILENCE = vector(APPLE)[0][0]


class Endpoint:
    def __init__(self):
        self.available = True
        self.frames = []
        self.closed = threading.Event()

    @contextmanager
    def stream(self):
        assert self.available
        try:
            yield self.frames.append
        finally:
            self.closed.set()


def prepared(service):
    host = service[0]
    setup(host)
    host._desktop_available = lambda: True
    host._mic_endpoint = Endpoint()
    return host


@contextmanager
def active(service):
    host = prepared(service)
    peer = scoped(service, CONTROL)
    screen, session, caps = display(service, peer)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as inputs:
        until(inputs, 'input_ready')
        assert MIC in caps
        yield host, peer, session, inputs


def open_mic(service, peer, session, **options):
    return closing(connect(service, peer, session=session, request_codec=MIC, **options)[0])


def rejected(sock):
    try:
        kind, obj = receive(sock)
    except (EOFError, ConnectionError):
        return
    assert kind == b'J' and obj['type'] == 'error'


def test_canonical_proof():
    key = Ed25519PrivateKey.generate()
    h, n, s = '0'*64, 'A'*43, 'B'*43
    proof = pair.proof(key, h, n, MIC, name='Handy Windows', session=s)
    assert pair.verify(proof, h, n).hex() == pair.public_id(key)
    key.public_key().verify(bytes.fromhex(proof['signature']),
                            '\n'.join(('LRPC1', h, n, MIC, 'Handy Windows', s)).encode())
    for name, session in [('Handy Windows Guest', s), ('Handy Apple Guest', s),
                          ('Handy Android Guest', s), ('Handy Windows', n), ('Handy', None)]:
        with pytest.raises(ValueError):
            pair.proof(key, h, n, MIC, name=name, session=session)


@pytest.mark.parametrize('platform,codec,features,control,expected', [
    ('macos', 'adaptive-v4', ['input', 'input-v1'], True, True),
    ('windows', 'adaptive-v4', ['input', 'input-v1'], True, True),
    ('macos', 'adaptive-v4', ['input', 'input-v1'], False, False),
    ('windows', 'adaptive-v4', ['input', 'input-v1', 'login-v1'], True, False),
    ('macos', 'adaptive-v4', ['input'], True, False),
    ('macos', 'adaptive-v4', ['input-v1'], True, False),
    ('macos', 'adaptive-v3', ['input', 'input-v1'], True, False),
    ('', 'adaptive-v3', ['input', 'input-v1'], True, False),
])
def test_only_full_desktops(platform, codec, features, control, expected):
    r = ReceiverFeatures(dict(platform=platform, codec=codec, capabilities=[MIC] + features),
                         request_control=control)
    assert r.supports(MIC) is expected


def test_side_ineligible_before_network(tmp_path):
    p = pc_client.Peer(tmp_path, '127.0.0.1')
    with pytest.raises(pc_client.PeerError):
        p.connect(MIC, session='x'*43)
    assert not p.phase
    p.expected_pin, p.expected_public_id = '0'*64, '1'*64
    with pytest.raises(pc_client.PeerError):
        p.connect(MIC)
    p.temporary = True
    with pytest.raises(pc_client.PeerError):
        p.connect(MIC, session='x'*43)
    assert not p.phase


@pytest.mark.parametrize('case', ['none', 'disabled', 'view', 'unbound', 'control-off'])
def test_no_device_no_access(service, case):
    host = prepared(service)
    if case == 'none':
        host._mic_endpoint = None
    if case == 'disabled':
        host._mic_endpoint.available = False
    peer = scoped(service, pair.Access() if case == 'view' else CONTROL)
    screen, session, caps = display(service, peer, control=case != 'control-off')
    with closing(screen):
        assert (MIC in caps) == (case == 'unbound')
        with open_mic(service, peer, session) as idle:
            rejected(idle)


def test_happy_protocol_stale_and_bad_channel_do_not_close_input(service):
    with active(service) as (host, peer, session, inputs):
        with open_mic(service, peer, 'a'*43) as other:
            rejected(other)
        with open_mic(service, peer, session, negotiate=False) as other:
            rejected(other)
        with open_mic(service, peer, session) as mic:
            assert receive(mic) == (b'J', dict(type='mic_ready'))
            with open_mic(service, peer, session) as other:
                rejected(other)
            mic.sendall(SILENCE)
            assert receive(mic) == (b'R', bytes(4))
            assert list(map(len, host._mic_endpoint.frames)) == [1920]
            mic.sendall(SILENCE)
            rejected(mic)
        assert host._mic_endpoint.closed.wait(1)
        check_input(service, inputs)


@pytest.mark.parametrize('case', ['device', 'locked', 'revoke', 'oversize', 'reverse', 'timeout'])
def test_audio_stops_immediately(service, case):
    with active(service) as (host, peer, session, inputs):
        device = host._mic_endpoint
        with open_mic(service, peer, session) as mic:
            assert receive(mic) == (b'J', dict(type='mic_ready'))
            if case == 'locked':
                host._desktop_available = lambda: False
            if case == 'device':
                device.available = False
            if case == 'revoke':
                change(service, pair.Access())
            if case == 'timeout':
                mic.settimeout(4)  # Wait beyond the host's three-second first-frame limit.
            if case != 'timeout':
                try:
                    mic.sendall({'oversize': struct.pack('!Ic', 518, b'M'),
                                 'reverse': b'\0\0\0\5R'}.get(case, SILENCE))
                except ConnectionError:
                    pass
            rejected(mic)
        assert device.closed.wait(1) and not device.frames
        if case not in ('locked', 'revoke'):
            check_input(service, inputs)


def test_client_pinned_channel_and_foreground_retirement(service):
    host = prepared(service)
    peer = scoped(service, CONTROL)
    desk = Desktop(peer, ack_on_paint=True)
    assert desk.mic_session(desk.input_generation) is None
    with running(desk) as owner:
        gen = desk.input_generation
        session = desk.mic_session(gen)
        assert session and session in host._split_sessions
        side = peer.microphone_peer()
        with side.connect(MIC, session=session) as channel:
            assert channel.sock.selected_alpn_protocol() == 'handy-pc-v4'
            assert channel.sock is not peer.sock and channel.sock is not peer.input_peer.sock
            channel.sock.sendall(SILENCE)
            assert channel.exact(9) == b'\0\0\0\5R' + bytes(4)
            side.cancel()
        assert host._mic_endpoint.closed.wait(1)
        assert not owner.done() and not peer.cancelled.is_set()
        desk.set_foreground(False)
        assert desk.mic_session(gen) is None
        assert desk.mic_session(desk.input_generation) is None
