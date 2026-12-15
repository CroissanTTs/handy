"""Apple build 39 wire contract + a separate Android mouse on one Windows host.

No Apple runtime, physical devices, system input or real desktop. The loopback
service generates a pinned test certificate and a synthetic Android identity.
The PC authorization store starts empty. Model the Swift messages directly
rather than using the Windows PC client to construct the client-side proofs.
"""
import base64
from contextlib import contextmanager, ExitStack
import hashlib
import socket
import ssl
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.test_office_server import FakeCapture, FakeInput, receive, send, service
from tests.test_office_session_v3 import configured, join, setup
from tests.test_pc_remote import wait_for
from windows.pc_desktop import Decoder
from windows.pc_pairing import Access


def _json(sock, expected):
    kind, value = receive(sock)
    assert kind == b'J' and value['type'] == expected
    return value


class _Tablet:
    """PCTransport, PCProof and PCSession, using only their common protocol."""

    def __init__(self, service):
        self.host, *_, self.root = service
        self.signer = Ed25519PrivateKey.generate()
        self.public = self.signer.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.pin = None

    @contextmanager
    def channel(self, codec, *, session=None):
        tls = ssl.create_default_context(cafile=str(self.root / 'credentials/cert.pem'))
        tls.check_hostname = False
        if codec != 'pair':
            tls.set_alpn_protocols(['handy-pc-v4'])
        with socket.create_connection(('127.0.0.1', self.host.port), timeout=4) as raw, \
                tls.wrap_socket(raw, server_hostname='localhost') as sock:
            assert sock.selected_alpn_protocol() == (None if codec == 'pair' else 'handy-pc-v4')
            fingerprint = hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()
            if codec != 'pair':
                assert fingerprint == self.pin
            hello = _json(sock, 'hello')
            assert hello['host'] == fingerprint
            nonce = hello['nonce']
            assert len(nonce) == 43 and len(base64.urlsafe_b64decode(nonce + '=')) == 32
            proof = dict(type='pc_auth', key=self.public.hex(), name='Handy Apple', codec=codec)
            fields = ['LRPC1', fingerprint, nonce, codec, proof['name']]
            if codec == 'input-v1':
                assert session and nonce != session
                fields.append(session)
                proof['session'] = session
            signature = self.signer.sign('\n'.join(fields).encode())
            send(sock, dict(proof, signature=signature.hex()))
            yield sock, nonce, fingerprint, signature

    def pair(self, grant):
        assert not self.host.pc_pairs.devices()
        with self.channel('pair') as (sock, _, fingerprint, signature):
            wait_for(self.host.pc_pairs.reviews)
            review, = self.host.pc_pairs.reviews()
            assert review['name'] == 'Handy Apple' and review['address'] == '127.0.0.1'
            digits = hashlib.sha256(signature).digest()[:6].hex().upper()
            assert review['check'] == ' '.join(digits[i:i + 4] for i in (0, 4, 8))
            assert self.host.pc_pairs.decide(review['id'], grant is not None, access=grant)
            _json(sock, 'paired' if grant else 'denied')
            if grant:
                assert self.host.pc_pairs.require(self.public) == grant
                self.pin = fingerprint

    @contextmanager
    def desktop(self, *, control=False):
        with ExitStack() as links:
            screen, nonce, *_ = links.enter_context(self.channel('adaptive-v4'))
            send(screen, dict(type='config', role='display', display=True, input=control,
                              strategy='office', width=1920, height=1080, rate_kbps=4096,
                              video=False, adapt=False))
            ready = _json(screen, 'ready')
            assert (ready['codec'], ready['platform'], ready['tile']) == ('adaptive-v4', 'windows', 64)
            caps = set(ready['capabilities'])
            assert not caps.intersection({'files-v1', 'files-v2', 'clipboard-v1', 'clipboard-runs-v1'})
            side = None
            if control:
                # Apple binds the authenticated second lane immediately after
                # ready, before consuming state or the first display frame.
                assert {'input', 'input-v1'} <= caps
                side, *_ = links.enter_context(self.channel('input-v1', session=nonce))
                assert _json(side, 'input_ready') == {'type': 'input_ready'}
            else:
                assert not caps.intersection({'input', 'input-v1', 'display-mode', 'viewport'})
            state = _json(screen, 'state')
            assert state['display'] and not state['adapted']
            assert (state['width'], state['height']) == (80, 80)
            yield screen, side, Decoder(), nonce


def _present(screen, decoder, position):
    end = time.monotonic() + 4
    while time.monotonic() < end:
        kind, payload = receive(screen)
        if kind == b'J':
            assert payload['type'] in ('status', 'ping', 'keepalive')
            if payload['type'] == 'ping':
                send(screen, dict(type='pong'))
            continue
        assert kind in (b'F', b'V')
        assert len(payload) <= 1_048_576  # Apple PCDecoder payload limit
        complete = decoder.decode(kind, payload)
        if complete is None:
            continue
        number, image, cursor = complete
        assert image.size == (80, 80)
        # Verify that a valid capture arrived even when the encoder used JPEG.
        color = image.getpixel((30, 30))
        assert max(abs(c - expected) for c, expected in zip(color, (17, 34, 68))) <= 4
        send(screen, dict(type='ack', sequence=number))
        if cursor == position:
            return
    raise AssertionError('Synthetic tablet never saw the target cursor')


def test_fresh_tablet_view_and_independent_android_remote_disconnects(service):
    host, connect, auth, *_ = service
    displays, _ = setup(host)
    point = (9, 17, True)

    class Capture(FakeCapture):
        async def read(self):
            image, _ = await super().read()
            return image, point

    class Mouse(FakeInput):
        def apply(self, value):
            nonlocal point
            if value['type'] == 'move_abs':
                point = (value['x'], value['y'], True)
            super().apply(value)

    mouse = Mouse()
    host.capture_factory = Capture
    host.input_factory = lambda: mouse
    tablet = _Tablet(service)
    tablet.pair(None)
    assert tablet.pin is None and not host.pc_pairs.devices()
    tablet.pair(Access())
    assert not displays and not mouse.events

    with ExitStack() as phone_links:
        with tablet.desktop() as (screen, _, decoder, nonce):
            _present(screen, decoder, point)
            # Android MouseActivity signs its own ordinary v3 controller
            # session, not an input-v1 attachment to the iPad.
            phone = phone_links.enter_context(connect())
            status = join(phone, auth, configured(width=1920, height=1080))
            assert (status['role'], status['width'], status['height']) == ('controller', 80, 80)
            assert status['peers'] == 2
            for x, y in ((40, 40), (0, 0), (79, 79)):
                send(phone, dict(type='pointer_wheel', x=x, y=y, vertical=0, horizontal=0))
                _present(screen, decoder, (x, y, True))
            send(phone, dict(type='button', button=1, down=True))
            wait_for(lambda: mouse.events[-1] == dict(type='button', button=1, down=True))
            # A viewer cannot borrow the independent controller's permission.
            with tablet.channel('input-v1', session=nonce) as (denied, *_):
                assert _json(denied, 'error')['code'] == -2
        wait_for(lambda: not host._viewer and displays[0].closed)
        assert mouse.events[-1] == dict(type='button', button=1, down=True)
        send(phone, dict(type='button', button=1, down=False))
        send(phone, dict(type='pointer_wheel', x=23, y=36, vertical=0, horizontal=0))
        wait_for(lambda: point == (23, 36, True))

        with tablet.desktop() as (screen, _, decoder, new_nonce):
            assert new_nonce != nonce and not host.pc_pairs.reviews()
            _present(screen, decoder, (23, 36, True))
            send(phone, dict(type='button', button=3, down=True))
            wait_for(lambda: mouse.events[-1] == dict(type='button', button=3, down=True))
            phone_links.close()
            wait_for(lambda: mouse.events[-1] == dict(type='button', button=3, down=False))
            # The picture is still live after controller cleanup.
            point = (20, 10, True)
            _present(screen, decoder, point)
    assert len(displays) == 2
    assert all(d.calls and all(not enabled for _, _, enabled in d.calls) for d in displays)
    assert [(e['button'], e['down']) for e in mouse.events if e['type'] == 'button'] == [
        (1, True), (1, False), (3, True), (3, False)]


def test_fresh_tablet_control_binds_input_before_first_picture_and_releases_on_lost_side(service):
    host, _, _, _, inputs, *_ = service
    setup(host)
    tablet = _Tablet(service)
    tablet.pair(Access(control=True))
    with tablet.desktop(control=True) as (screen, side, decoder, _):
        _present(screen, decoder, (0, 0, False))
        send(side, dict(type='text', text='合成输入 ABC'))
        for down in (True, False):
            send(side, dict(type='pointer_button', x=22, y=35, button=1, down=down))
        key_down = dict(type='key', code=65, down=True)
        send(side, key_down)
        wait_for(lambda: inputs and inputs[0].events and inputs[0].events[-1] == key_down)
        side.close()
        wait_for(lambda: not host._collaborators and not host._split_sessions)
        events = inputs[0].events
        assert events[0] == dict(type='text', text='合成输入 ABC')
        assert [(e['button'], e['down']) for e in events if e['type'] == 'button'] == [
            (1, True), (1, False)]
        assert events[-1] == dict(type='key', code=65, down=False)
