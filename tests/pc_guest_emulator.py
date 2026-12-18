"""Exercise temporary access in our empty test AVD. No real desktop, clipboard, files or input."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives import serialization

from tests.office_emulator_benchmark import Lab, OFFICE
from tests.test_office_server import FakeCapture, FakeInput, identity
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import wait_for
from windows.pc_pairing import Access
from windows.pc_share import OneSessionReceiver


def check(lab, guest):
    if lab.execute('shell', 'getprop', 'ro.boot.qemu.avd_name') not in ('HandyPure013', 'HandyPerf014'):
        raise ValueError('Requires the disposable Handy instrumentation emulator.')
    with TemporaryDirectory(prefix='handy-visit-test-') as temp:
        root = Path(temp)
        credentials = root/'credentials'
        credentials.mkdir()
        key, cert = identity()
        pem = serialization.Encoding.PEM
        (credentials/'cert.pem').write_bytes(cert.public_bytes(pem))
        (credentials/'key.pem').write_bytes(key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        host = OneSessionReceiver(root, '127.0.0.1', '127.0.0.1', selected=None, scope=Access(control=guest),
                                  seconds=45, port=0, capture_factory=FakeCapture, input_factory=FakeInput)
        setup_display(host)
        auth = []
        original = host._read

        async def track(reader):
            event = await original(reader)
            if event.get('type') == 'pc_auth':
                auth.append((event['name'], event['codec']))
            return event
        host._read = track
        host.start()
        try:
            if host.host != '127.0.0.1' or not host.port:
                raise RuntimeError('Unexpected host')
            lab.execute('reverse', '--no-rebind', OFFICE, 'tcp:'+str(host.port))
            try:
                with ThreadPoolExecutor(1) as pool:
                    task = pool.submit(lab.instrument, 'guest' if guest else 'shortVisit')
                    wait_for(lambda: task.done() or host.pc_pairs.reviews(), seconds=24)
                    if task.done():
                        task.result()
                        raise AssertionError('Expected a fresh approval')
                    row, = host.pc_pairs.reviews()
                    expected = 'Handy Android Guest' if guest else 'Handy Android v2'
                    if row['address'] != '127.0.0.1' or row['name'] != expected or auth != [(expected, 'pair')]:
                        raise RuntimeError('Unrecognized test request')
                    if not host.pc_pairs.decide(row['id'], True):
                        raise RuntimeError('Approval failed in loopback fixture')
                    info = task.result(timeout=42)
            finally:
                lab.execute('reverse', '--remove', OFFICE)
            assert info.get('firstFrame') == info.get('temporaryCleared') == 'true'
            assert info.get('controlled') == str(guest).lower()
            assert auth[1:] == [('Handy Android Guest', c) for c in (
                ['adaptive-v4', 'input-v1'] if guest else ['adaptive-v4'])]
            wait_for(lambda: host.ended.is_set(), seconds=6)
            assert not host.pc_pairs.path.exists() and host.reason == 'disconnected'
        finally:
            host.stop()
        print('Explicit guest' if guest else 'Temporary view only',
              'OK. First frame, correct channel set, exit revokes, no remembered device.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial', required=True)
    parser.add_argument('--server-port', type=int, required=True)
    args = parser.parse_args()
    android = Lab(args.serial, args.server_port)
    for explicit in (True, False):
        check(android, explicit)
