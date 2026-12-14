"""Only local TLS, generated identities and fake display/input devices."""
import asyncio
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows import office_server, pc_client
from windows.pc_client import Channel, FILE_ERRORS, Peer, PeerError, StreamLost, transient
from windows.pc_desktop import Desktop, configuration


def test_real_receiver_heartbeat_timeout_can_resume_without_replaying_input(service, monkeypatch):
    receiver, _, _, _, inputs, *_ = service
    setup_display(receiver)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .06)
    monkeypatch.setattr(office_server, 'PEER_TIMEOUT', .8)
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True)
    send = desk.send
    dropped = []

    def miss_heartbeat(event):
        if event['type'] == 'pong':
            dropped.append(event)
        else:
            send(event)

    monkeypatch.setattr(desk, 'send', miss_heartbeat)
    held = dict(type='key', code=65, down=True)
    config = configuration('office', rate=512)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, config)
        try:
            assert desk.presented(desk.frames.get(timeout=4)[0])
            desk.send(held)
            wait_for(lambda: inputs and held in inputs[0].events)
            with pytest.raises(StreamLost, match='心跳') as error:
                task.result(timeout=4)
            assert dropped and transient(error.value)
        finally:
            peer.cancel()

        wait_for(lambda: receiver._viewer is None)
        retry = Peer(peer.data, peer.address, peer.port, resume_pin=peer.fingerprint)
        resumed = Desktop(retry, ack_on_paint=True)
        task = pool.submit(resumed.run, config)
        try:
            assert resumed.presented(resumed.frames.get(timeout=4)[0])
            assert retry.fingerprint == peer.fingerprint and not task.done()
            assert not receiver.pc_pairs.reviews()
            assert inputs[0].events == [held, dict(held, down=False)]
        finally:
            retry.cancel()


@pytest.mark.parametrize('message,ready,retryable', [
    (dict(type='error', code=-7), True, True),
    (dict(type='error', code=-7), False, False),
    (dict(type='error', code=-7, message='checksum'), True, False),
    (dict(type='error', code=-7, message='unknown'), True, False),
    (dict(type='error', code=-7, message=None), True, False),
    (dict(type='error', code=-4), True, False),
    (dict(type='stop'), True, False),
    (dict(type='disconnect'), True, False),
    (dict(type='invalid'), True, False),
])
def test_explicit_end_reason_wins_over_subsequent_eof(service, monkeypatch, message, ready, retryable):
    receiver = service[0]
    setup_display(receiver)
    peer = approved(service)

    async def reply(writer, lock, encoder, closing, started, view):
        if ready:
            await receiver._write(writer, lock, b'J', dict(type='ready', codec='adaptive-v3',
                                  platform='macos', width=128, height=64, tile=64, fps_limit=24))
            await receiver._write(writer, lock, b'J', dict(type='state', display=True, width=128, height=64))
            await receiver._write(writer, lock, b'J', dict(type='keepalive'))
        await receiver._write(writer, lock, b'J', message)
        await asyncio.sleep(.04)

    monkeypatch.setattr(receiver, '_frames_v2', reply)
    attempt = Peer(peer.data, peer.address, peer.port, resume_pin=peer.fingerprint)
    with pytest.raises(PeerError) as error:
        Desktop(attempt, split=False).run(configuration())  # Scripted Mac v3.
    assert transient(error.value) is retryable
    if message['type'] in ('stop', 'disconnect'):
        assert '对方已结束' in str(error.value)
    assert not receiver.pc_pairs.reviews()


def test_transfer_and_handshake_errors_never_opt_in_to_desktop_retries():
    for reason in [None, 'Office peer heartbeat timed out', 'unknown', *FILE_ERRORS]:
        value = dict(type='error', code=-7)
        if reason is not None:
            value['message'] = reason
        with pytest.raises(PeerError) as error:
            Channel.decode(Channel.encode(value)[4:])
        assert not transient(error.value)
        if reason in FILE_ERRORS:
            assert str(error.value) == FILE_ERRORS[reason]


@pytest.mark.parametrize('backpressure', [False, True])
@pytest.mark.parametrize('terminal,reason', [
    (dict(type='stop'), '对方已结束'),
    (dict(type='disconnect'), '对方已结束'),
    (dict(type='error', code=-4), '撤销'),
    (dict(type='invalid'), '控制消息'),
])
def test_received_terminal_packet_preempts_late_input_and_write_errors(monkeypatch, terminal, reason, backpressure):
    """One TLS read produced a complete ending just as the UI queued input."""
    commands, cancelled = queue.Queue(), threading.Event()
    writes = []

    class IncomingEnd:
        arrived = False

        def setblocking(self, value):
            assert not value

        def pending(self):
            return True

        def recv(self, count):
            self.arrived = True
            commands.put(dict(type='key', code=65, down=True))
            return Channel.encode(terminal)

        def send(self, packet):
            writes.append(packet)
            raise ConnectionResetError('peer closed after sending the reason')

    monkeypatch.setattr(pc_client.select, 'select', lambda r, w, e, timeout: (r, w, []))
    sock = IncomingEnd()

    def take_commands():
        return [commands.get_nowait()] if not commands.empty() else []

    stream = Channel(sock).duplex(take_commands, cancelled, desktop_stream=True,
                                  can_read=lambda: not (backpressure and sock.arrived))
    with pytest.raises(PeerError, match=reason) as error:
        next(stream)
    assert not writes and not transient(error.value)
