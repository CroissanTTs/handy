"""Test the explicit synthetic-only harness using isolated loopback connections."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import struct

import pytest

from tests.pc_synthetic_host import SyntheticReceiver, private_ip
from tests.test_pc_remote import approved, wait_for
from windows.office_server import ProtocolError
from windows.pc_desktop import Desktop, configuration


@pytest.mark.parametrize('ip', ['0.0.0.0', '::', '255.255.255.255', '203.0.113.99', '224.0.0.1'])
def test_no_wildcards_or_public_test_listener(ip):
    with pytest.raises(ValueError):
        private_ip(ip)


def test_synthetic_receiver_never_uses_existing_data_or_other_peers(tmp_path):
    (tmp_path/'occupied').touch()
    with pytest.raises(ValueError):
        SyntheticReceiver(tmp_path, '127.0.0.1', '127.0.0.1', 0)
    class Incoming:
        closed = False

        def getpeername(self):
            return ('127.0.0.2',1234)

        def close(self):
            self.closed = True

    folder = tmp_path/'fresh'
    folder.mkdir()
    server = SyntheticReceiver(folder, '127.0.0.1', '127.0.0.1', 0)
    other = Incoming()
    asyncio.run(server._connection(other))
    assert other.closed and not server.pc_pairs.reviews()
    assert server.tally == {'filtered': 1}

    class Gone(Incoming):
        def getpeername(self):
            raise ConnectionResetError('sensitive address')

    gone = Gone()
    asyncio.run(server._connection(gone))
    assert gone.closed and not server.pc_pairs.reviews()
    assert server.tally == {'filtered': 1, 'accept_errors': 1}
    server._log('listener_accept_retry class=OSError')
    server._log('listener_accept_resumed')
    assert server.tally == {'filtered': 1, 'accept_errors': 2}
    assert 'sensitive address' not in str(server.summary())


def test_synthetic_listener_rejects_other_services(tmp_path):
    server = SyntheticReceiver(tmp_path, '127.0.0.1', '127.0.0.1', 0)

    async def check(request):
        reader = asyncio.StreamReader()
        data = b'J'+json.dumps(request).encode()
        reader.feed_data(struct.pack('!I', len(data))+data)
        with pytest.raises(ProtocolError):
            await server._read(reader)

    for codec in ('clipboard-v1', 'files-v1', 'paste-v1', 'adaptive-v1'):
        asyncio.run(check(dict(type='pc_auth',codec=codec)))
    asyncio.run(check(dict(type='auth',codec='adaptive-v3')))
    asyncio.run(check(configuration(adapt=True)))
    asyncio.run(check(dict(configuration(),role='controller')))


def test_test_pattern_receives_only_fake_events_and_acknowledgments(tmp_path):
    server = SyntheticReceiver(tmp_path, '127.0.0.1', '127.0.0.1', 0)
    server.start()
    try:
        desk = Desktop(approved((server,tmp_path)),ack_on_paint=True)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run,configuration('office'))
            try:
                wait_for(lambda: job.done() or not desk.frames.empty(),seconds=7)
                assert not job.done()
                seq, image, _ = desk.frames.get(timeout=4)
                assert image.size == (1920,1080)
                assert desk.receiver.features == frozenset(['input','h264'])
                assert desk.presented(seq)
                for down in (True,False):
                    desk.send(dict(type='pointer_button',button=1,down=down,x=73,y=75))
                desk.send(dict(type='text',text='SYNTHETIC'))
                wait_for(lambda: server.pattern.counts['text']==1 and server.tally['ack']>=1)
                assert server.tally['connections'] == server.tally['hello'] == server.tally['requests'] == 2
                assert server.tally['paired'] == server.tally['ready'] == 1
                assert server.pattern.cursor_position() == (73,75)
                assert server.pattern.counts['button'] == 2
                assert 'SYNTHETIC' not in str(server.summary())
            finally:
                desk.peer.cancel()
    finally:
        server.stop()


def test_distinguish_tcp_probe_from_tls_and_pc_request(tmp_path):
    import socket
    import ssl

    server = SyntheticReceiver(tmp_path, '127.0.0.1', '127.0.0.1', 0)
    server.start()
    try:
        target = (server.host, server.port)
        with socket.create_connection(target, timeout=3):
            pass
        wait_for(lambda: server.last_stage == 'tls')
        assert server.tally['connections'] == 1
        assert not server.tally['hello'] and not server.tally['requests']
        assert not server.done_at and not server.pc_pairs.reviews()
        context = ssl.create_default_context(cafile=str(tmp_path/'credentials'/'cert.pem'))
        context.check_hostname = False
        with socket.create_connection(target, timeout=3) as raw:
            with context.wrap_socket(raw) as encrypted:
                assert encrypted.recv(5)[-1:] == b'J'
                assert server.tally['connections'] == 2
                assert server.tally['hello'] == 1 and not server.tally['requests']
        wait_for(lambda: server.last_stage == 'auth')
        assert not server.done_at and not server.pc_pairs.reviews()
    finally:
        server.stop()
