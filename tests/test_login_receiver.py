"""The login receiver is exercised with disposable identities, TLS and fake pixels."""
from concurrent.futures import ThreadPoolExecutor
import ssl
import socket
import threading
from types import SimpleNamespace

from PIL import Image
import pytest

from tests.test_office_server import service, send, until
from tests.test_pc_remote import approved, wait_for
from windows import pc_pairing
from windows.login_receiver import LoginReceiver, login_address
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


class ImageSource:
    def __init__(self):
        self.closed = threading.Event()
        self.size = (80, 80)
        self.events = []

    def frame(self):
        assert not self.closed.is_set()
        return Image.new('RGB', self.size, '#115533'), (1, 2, True)

    def apply(self, message):
        self.events.append(message)

    def close(self):
        self.closed.set()


@pytest.fixture
def login(service):
    normal, connect, auth, _, _, paired, data = service
    peer = approved(service, clipboard=True)
    pin = normal._host_hash
    normal.stop()
    providers = []
    allowed = threading.Event()
    allowed.set()

    def open_console():
        console = ImageSource()
        providers.append(console)
        return console

    receiver = LoginReceiver(data, pin, allowed.is_set, open_console, host='127.0.0.1', port=normal.port)
    receiver.start()
    try:
        yield SimpleNamespace(host=receiver, peer=peer, connect=connect, auth=auth, paired=paired, data=data,
                              consoles=providers, allowed=allowed)
    finally:
        receiver.stop()


@pytest.mark.parametrize('address', ['100.64.33.5', '100.127.255.254', '192.168.2.4', '10.1.2.3',
        '172.31.0.2', '::ffff:192.168.0.5', 'fd7a:115c:a1e0::1'])
def test_private_transport(address):
    assert login_address(address)


@pytest.mark.parametrize('address', ['192.0.2.1', '100.63.255.255', '8.8.8.8', 'fe80::1',
        '::1', '127.0.0.1', '0.0.0.0', 'ff00::', '', None])
def test_unintended_routes_are_not_login_peers(address):
    assert not login_address(address)


@pytest.mark.parametrize('split', [False, True])
def test_confirmed_pc_uses_existing_identity_until_windows_login(login, split):
    desk = Desktop(login.peer, split=split, ack_on_paint=True)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.receiver.supports('input') and desk.receiver.supports('login-v1')
            assert desk.receiver.supports('input-v1') == split
            for feature in ('restart-v1', 'display-mode', 'clipboard-v1', 'clipboard-sync-v1', 'files-v2', 'files-v1'):
                assert not desk.receiver.supports(feature)
            for down in (True, False):
                desk.send(dict(type='key', code=0x139, down=down))
            wait_for(lambda: len(login.consoles[0].events) >= 2)
            assert [e['down'] for e in login.consoles[0].events] == [True, False]
            login.allowed.clear()
            wait_for(lambda: login.consoles[0].closed.is_set())
            wait_for(task.done)
        finally:
            desk.cancel()
            task.exception(timeout=5)


@pytest.mark.parametrize('access', [
    pc_pairing.Access(), pc_pairing.Access(view=False, control=True), pc_pairing.Access(view=False, files=True)])
def test_cannot_upgrade_missing_permission(login, access):
    devices = login.host.pc_pairs.devices()
    login.host.pc_pairs.update_access(next(iter(devices)), access)
    with pytest.raises((OSError, PeerError, EOFError)):
        with login.peer.connect('adaptive-v3') as channel:
            channel.send(configuration())
            channel.receive('ready')
    assert not login.consoles


def test_never_starts_pair_or_file_service(login):
    with pytest.raises((OSError, PeerError, EOFError)):
        Peer(login.data/'new', '127.0.0.1', login.host.port).prepare(lambda _: None)
    assert not login.host.pc_pairs.reviews()
    with pytest.raises((OSError, PeerError, EOFError)):
        login.peer.roots()
    assert not login.consoles


def _mobile(login):
    ctx = ssl.create_default_context(cafile=str(login.data/'credentials/cert.pem'))
    ctx.check_hostname = False
    ctx.set_alpn_protocols(['handy-mobile-edit-pause-v1'])
    sock = ctx.wrap_socket(socket.create_connection(('127.0.0.1', login.host.port), timeout=3), server_hostname='localhost')
    login.auth(sock, {'codec': 'adaptive-v3'})
    send(sock, configuration())
    return sock


@pytest.mark.parametrize('codec', ['files-v1', 'pair', 'clipboard-v1', 'adaptive-v2', 'adaptive-v3'])
def test_no_legacy_mobile_data_or_unnegotiated_login(login, codec):
    with login.connect() as sock:
        login.auth(sock, {'codec': codec})
        assert until(sock, 'error')['code'] < 0
    assert not login.consoles


@pytest.mark.parametrize('event', [
    dict(type='text', text='SYNTHETIC'), dict(type='restart', action='request'),
    dict(type='clipboard_write', text='SYNTHETIC', id='11111111-1111-1111-1111-111111111111')])
def test_no_bulk_text_no_clipboard_no_power(login, event):
    with _mobile(login) as sock:
        reply = until(sock, 'ready')
        assert 'login-v1' in reply['capabilities'] and 'platform' not in reply
        assert 'restart-v1' not in reply['capabilities']
        until(sock, 'state')
        send(sock, event)
        wait_for(lambda: login.consoles[0].closed.is_set())
    assert not login.consoles[0].events


def test_live_mobile_revocation_stops_console(login):
    with _mobile(login) as sock:
        assert 'login-v1' in until(sock, 'ready')['capabilities']
        until(sock, 'state')
        login.paired(False)
        send(sock, dict(type='key', code=0x139, down=True))
        wait_for(lambda: login.consoles[0].closed.is_set())
        assert not login.consoles[0].events


def test_login_certificate_rotation_does_not_change_pin(service):
    normal, *_, data = service
    normal.stop()
    host = LoginReceiver(data, 'a'*64, lambda: True, ImageSource, host='127.0.0.1', port=0)
    try:
        with pytest.raises((PermissionError, OSError, RuntimeError, ValueError)):
            host.start()
        assert not host.listening
    finally:
        host.stop()
