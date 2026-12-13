"""Keep active viewers responsive while delivering a large lossless image."""
import asyncio
import random
import threading
import time

import pytest
from PIL import Image

from tests.test_office_delta import Decoder
from tests.test_office_server import FakeCapture, service, send, receive, until
from tests.test_office_session_v3 import setup, configured
from tests.test_pc_remote import approved
from windows import office_server as server
from windows.office_adaptive import PNG_HEADER, VIDEO_HEADER


@pytest.mark.parametrize('pc', [True, False])
def test_pings_between_lossless_packets_keep_a_slow_viewer_connected(service, monkeypatch, pc):
    monkeypatch.setattr(server, 'HEARTBEAT_INTERVAL', .06)
    monkeypatch.setattr(server, 'PEER_TIMEOUT', 1.25)
    image = Image.frombytes('RGB', (320, 320), random.Random(7).randbytes(320 * 320 * 3))

    closed = threading.Event()

    class Texture(FakeCapture):
        async def read(self):
            return image, (3, 4, True)

        def close(self):
            super().close()
            closed.set()

    receiver, connect, auth, _, inputs, *_ = service
    setup(receiver)
    receiver.capture_factory = Texture
    if pc:
        peer = approved(service)
        sock = peer.connect('adaptive-v3').sock
    else:
        sock = connect()
    with sock:
        if not pc:
            auth(sock, {'codec': 'adaptive-v3'})
        send(sock, configured(role='display', display=True, rate_kbps=1024))
        until(sock, 'ready')
        chunks, interleaved = [], 0
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            kind, body = receive(sock)
            if kind == b'J':
                assert body['type'] in ('state', 'status', 'ping')
                if body['type'] == 'ping':
                    send(sock, {'type': 'pong'})
                    if chunks:
                        interleaved += 1
            elif kind == b'V':
                send(sock, dict(type='ack', sequence=VIDEO_HEADER.unpack_from(body)[2]))
            else:
                assert kind == b'F'
                chunks.append(body)
                if body[1] & 2:
                    send(sock, dict(type='ack', sequence=PNG_HEADER.unpack_from(body)[2]))
                    break
        assert len(chunks) > 2 and interleaved > 0
        assert Decoder().apply(chunks).tobytes() == image.tobytes()
        assert not closed.is_set() and not inputs[0].events
        send(sock, {'type': 'stop'})
        assert closed.wait(2)


def test_blocked_media_only_queues_one_ping_and_cancellation_removes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'HEARTBEAT_INTERVAL', .01)
    receiver = server.OfficeReceiver(tmp_path, host='127.0.0.1', port=0)

    async def run():
        lock, ready = asyncio.Lock(), asyncio.Event()
        ready.set()
        entered, cancelled = [], []

        async def wait_for_boundary(writer, writer_lock, typ, body):
            assert typ == b'J' and body == {'type': 'ping'}
            entered.append(1)
            try:
                async with writer_lock:
                    pytest.fail('canceled ping escaped')
            finally:
                cancelled.append(1)

        monkeypatch.setattr(receiver, '_write', wait_for_boundary)
        async with lock:
            task = asyncio.create_task(receiver._heartbeat(None, lock, ready, [0]))
            try:
                await asyncio.sleep(.11)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        assert entered == cancelled == [1]

    asyncio.run(run())
