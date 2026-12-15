"""One disposable HandyPure013 AVD, isolated provider and synthetic loopback file service."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from tests.office_emulator_benchmark import Lab, Loopback, OFFICE
from tests.test_office_server import identity
from windows import file_requests, file_transfer


class FilesFixture(Loopback):
    fixture_codecs = ('files-v2',)

    def __init__(self, data):
        super().__init__(data, 'static')
        self.file_requests = file_requests.Inbox()
        self.decisions, self.receipts, self.files, self.offsets = [], [], [], []
        self.pending = None

    async def _read(self, reader):
        message = await super()._read(reader)
        kind = message['type']
        if kind not in ('auth', 'request_access', 'roots', 'list', 'upload', 'download', 'finish'):
            raise ValueError('Only the synthetic mobile file channel may be tested.')
        if kind in ('upload', 'download', 'list'):
            path = message.get('path')
            if message.get('root') != 'V' or path not in ([], ['收件箱']):
                raise ValueError('Unexpected volume or folder.')
            if kind == 'list':
                self.offsets.append(message['offset'])
            else:
                self.files.append((kind, path, message.get('name')))
        return message

    def approve(self, item):
        index = len(self.decisions)
        if index >= 2 or item is None or item.writable != bool(index):
            self.file_requests.cancel()
            return
        choice = ('read', 'write')[index]
        if self.file_requests.decide(item, choice, 900):
            self.decisions.append(choice)

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ != b'J' or not isinstance(value, dict):
            return
        if value.get('type') == 'waiting':
            # Only this isolated test listener has an automatic reviewer. Its one paired
            # identity belongs to the disposable emulator and its volume is patched below.
            item = self.file_requests.current()
            if item is not self.pending:
                self.pending = item
                asyncio.get_running_loop().call_later(.45, self.approve, item)
        if value.get('type') == 'access':
            self.receipts.append((value.get('result'), value.get('writable')))


def populate(volume):
    target = volume / '收件箱'
    target.mkdir(parents=True)
    (target / '本机 1.txt').write_bytes(b'ORIGINAL')
    (volume / '00-原件.txt').write_bytes('第一份下载\n'.encode())
    for number in range(62):
        (volume / f'10-{number:02}.txt').touch()
    (volume / '99-照片.bin').write_bytes(b'D' * 65539)


def verify(host, volume, info, *, render=False):
    if info.get('complete') != 'true' or info.get('downloads') != '2' or info.get('uploads') != '2':
        raise RuntimeError('Missing Android file receipts.')
    if host.packets or host.keys.events or host.commands['request_access'] != 2:
        raise RuntimeError('Unexpected channel activity.')
    if host.decisions != ['read', 'write'] or host.receipts != [('granted', False), ('granted', True)]:
        raise RuntimeError('Missing or incorrect signed-in permission review.')
    if host.offsets[:3] != [0, 64, 0] or host.files != [
        ('download', [], '00-原件.txt'), ('download', [], '99-照片.bin'),
        ('upload', ['收件箱'], '本机 1.txt'), ('upload', ['收件箱'], '本机 2.bin'),
    ]:
        raise RuntimeError('Unexpected files, duplicate transfers, or wrong remote destination.')
    saved = {entry.name: entry.read_bytes() for entry in (volume / '收件箱').iterdir()}
    if saved != {'本机 1.txt': b'ORIGINAL', '本机 1 (1).txt': '来自手机 A\n'.encode(),
                 '本机 2.bin': b'B' * 65537}:
        raise RuntimeError('Upload receipt, collision handling or payload mismatch.')
    metrics = {key: int(info.get(key, '-1'))
               for key in ('touches', 'swipes', 'scrollDp', 'minTouchDp', 'minListDp', 'fileRenders')}
    if (metrics['touches'] < 18 or metrics['swipes'] < 2 or metrics['scrollDp'] <= 0 or
            min(metrics['minTouchDp'], metrics['minListDp']) < 32 or metrics['fileRenders'] != (5 if render else 0)):
        raise RuntimeError(f'Incomplete file layout checks: {metrics}')
    return dict(grants=host.decisions, pages=host.offsets[:3], downloads=2, uploads=2,
                distinct_pickers=2, preserved_originals=2, remote_folder='V:/收件箱',
                clipped=info.get('clipped'), **metrics)


def run(lab, *, render=False):
    if lab.execute('shell', 'getprop', 'ro.boot.qemu.avd_name') != 'HandyPure013':
        raise ValueError('Requires a disposable HandyPure013 emulator.')
    with tempfile.TemporaryDirectory(prefix='handy-file-avd-') as folder:
        data, volume = Path(folder) / 'receiver', Path(folder) / 'volume'
        populate(volume)
        credentials = data / 'credentials'
        credentials.mkdir(parents=True)
        key, cert = identity()
        encoding = serialization.Encoding
        (credentials / 'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (credentials / 'key.pem').write_bytes(key.private_bytes(
            encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        client = x509.load_der_x509_certificate(base64.b64decode(lab.instrument('identity')['testPublic'], validate=True))
        if not isinstance(client.public_key(), rsa.RSAPublicKey):
            raise ValueError('Invalid AVD identity.')
        device = dict(name='Handy AVD files', enabled=True, cert=client.public_bytes(encoding.PEM).decode('ascii'))
        (data / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device]}}), encoding='utf8')
        with patch.object(file_transfer, '_device_roots', return_value={'V': (volume, True)}):
            host = FilesFixture(data)
            try:
                host.start()
                if host.host != '127.0.0.1' or host.port <= 0:
                    raise RuntimeError('Loopback unavailable.')
                lab.execute('reverse', '--no-rebind', OFFICE, 'tcp:' + str(host.port))
                try:
                    info = lab.instrument('files', render='true' if render else 'false', hostTestPublic=base64.b64encode(
                        cert.public_bytes(encoding.DER)).decode('ascii'))
                except RuntimeError as error:
                    raise RuntimeError(f'{error} Phases: {host.events[:6]} '
                                       f'Reviews: {host.decisions}, commands: {dict(host.commands)}') from None
                finally:
                    lab.execute('reverse', '--remove', OFFICE)
            finally:
                host.stop()
        return verify(host, volume, info, render=render)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--port', '--server-port', type=int, required=True)
    parser.add_argument('--render', action='store_true',
                        help='Draw the five synthetic file views to private files/synthetic-files-*.png on the AVD.')
    args = parser.parse_args()
    print(json.dumps(run(Lab(args.serial, args.port), render=args.render)))
