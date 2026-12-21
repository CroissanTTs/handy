"""One disposable HandyPure013 or HandyPerf014 AVD, isolated provider and synthetic loopback file service."""
import argparse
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
from windows import file_grants, file_transfer


class FilesFixture(Loopback):
    fixture_codecs = ('files-v2',)

    def __init__(self, data, client, *, preauthorized=False):
        super().__init__(data, 'static')
        self.client = client
        self.decisions, self.files, self.offsets = [], [], []
        self.scopes, self.operations, self.initial_roots = [], [], []
        self.download_sizes, self.channels = [], []
        self.last_root = self.last_folder = None
        self.check_transfer_selection = False
        self.file_grants = file_grants.RememberedGrants(data)
        self.preauthorized = preauthorized
        if preauthorized:
            self.grant_locally(False)

    async def _read(self, reader):
        message = await super()._read(reader)
        kind = message['type']
        if kind not in ('auth', 'roots', 'list', 'upload', 'download', 'finish'):
            raise ValueError('Only the synthetic mobile file channel may be tested.')
        if kind not in ('auth', 'finish'):
            if not self.channels or self.channels[-1] is not None:
                raise ValueError('A file operation must have its own authenticated connection.')
            self.channels[-1] = kind
            self.operations.append(kind)
        if kind in ('upload', 'download', 'list'):
            path, root = message.get('path'), message.get('root')
            if root == 'transfer':
                if kind != 'list' or path != [] or message.get('offset') != 0:
                    raise ValueError('Only the root of the synthetic transfer folder may be listed.')
            elif root != 'V' or path not in ([], ['收件箱']):
                raise ValueError('Unexpected volume or folder.')
            if kind == 'list':
                self.last_root, self.last_folder = root, path
                if root == 'V':
                    self.offsets.append(message['offset'])
            else:
                self.files.append((kind, path, message.get('name')))
        return message

    def grant_locally(self, writable):
        # Only this fixture can change the one synthetic phone's permission.
        # The peer supplies neither the device identity nor the scope here.
        device, = file_grants.paired_devices(self)
        assert file_grants.identity(device.cert) == file_grants.identity(self.client)
        file_grants.authorize_device(self, device, writable=writable, seconds=None)
        # Replace the in-memory book so the next TLS channel has to restore
        # the decision from the scratch host's saved policy.
        self.file_grants.disconnect()
        self.file_grants = file_grants.RememberedGrants(self.data)
        self.decisions.append('write' if writable else 'read')

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ != b'J' or not isinstance(value, dict):
            return
        # Change grants after the terminal reply has drained. The phone must
        # explicitly refresh to discover the new scope on a fresh connection.
        kind = value.get('type')
        if kind == 'files':
            self.channels.append(None)
            self.scopes.append((value['scope'], value['writable']))
        elif kind == 'root' and not self.decisions:
            self.initial_roots.append(value['id'])
        elif kind == 'end' and not self.decisions:
            if self.initial_roots != ['transfer'] or self.operations not in (['roots'], ['roots', 'list']):
                raise RuntimeError('The initial session must expose only the transfer directory.')
            if self.operations[-1] == 'list':
                if self.last_root != 'transfer':
                    raise RuntimeError('The only accessible folder must open automatically.')
                self.grant_locally(False)
        elif kind == 'end' and self.preauthorized:
            if (self.decisions == ['read', 'write'] and self.operations[-1] == 'list'
                    and self.last_folder == ['收件箱']):
                self.file_grants.revoke(self.client)
                self.decisions.append('revoke')
            elif (self.decisions[-1] == 'revoke' and self.operations[-1] == 'list'
                    and self.last_root == 'transfer'):
                self.grant_locally(True)
            elif len(self.files) == 4 and self.operations[-1] == 'list' and self.decisions[-1] == 'write':
                if self.last_root == 'transfer':
                    self.check_transfer_selection = True
                elif self.check_transfer_selection and self.last_root == 'V' and self.last_folder == []:
                    self.file_grants.revoke(self.client)
                    self.decisions.append('download-revoke')
        elif kind == 'finish':
            self.download_sizes.append(value['size'])
            if len(self.download_sizes) == 2:
                if self.decisions != ['read'] or self.download_sizes != [len('第一份下载\n'.encode()), 65539]:
                    raise RuntimeError('Unexpected read-only download receipts.')
                self.grant_locally(True)


def populate(volume):
    target = volume / '收件箱'
    target.mkdir(parents=True)
    (target / '本机 1.txt').write_bytes(b'ORIGINAL')
    (volume / '00-原件.txt').write_bytes('第一份下载\n'.encode())
    for number in range(62):
        (volume / f'10-{number:02}.txt').touch()
    (volume / '99-照片.bin').write_bytes(b'D' * 65539)


def verify_permissions(host, info):
    if host.packets or host.keys.events or host.commands['request_access']:
        raise RuntimeError('Unexpected channel activity.')
    decisions = ['read', 'write'] + (['revoke', 'write', 'download-revoke'] if host.preauthorized else [])
    if host.decisions != decisions or info.get('hostRefreshes') != ('4' if host.preauthorized else '2'):
        raise RuntimeError('Missing a local grant or Android refresh.')
    if (len(host.scopes) != len(host.channels) or len(host.scopes) != host.commands['auth']
            or [op for op in host.channels if op] != host.operations):
        raise RuntimeError('Each file operation must have a fresh authenticated channel.')
    # A mismatched download handshake must close before sending any operation.
    if host.preauthorized and (info.get('checkedRevokedDownload') != 'true'
            or host.channels[-3:] != [None, 'roots', 'list']
            or host.scopes[-3:] != [('transfer', True)] * 3):
        raise RuntimeError('Download did not discard the previous grant before requesting a file.')
    if host.channels.count(None) != int(host.preauthorized):
        raise RuntimeError('Unexpected connection without an operation.')
    phases = []
    for scope, operation in zip(host.scopes, host.channels):
        if operation is None:
            continue
        if not phases or phases[-1] != scope:
            if operation != 'roots':
                raise RuntimeError('Changed permissions must be discovered from locations.')
            phases.append(scope)
        if operation == 'download' and scope != ('device', False):
            raise RuntimeError('Downloads must finish with read-only access.')
        if operation == 'upload' and scope != ('device', True):
            raise RuntimeError('Upload before the local write grant.')
    expected = [] if host.preauthorized else [('transfer', True)]
    expected += [('device', False), ('device', True)]
    if host.preauthorized:
        expected += [('transfer', True), ('device', True), ('transfer', True)]
    if phases != expected:
        raise RuntimeError(f'Incorrect host permission sequence: {phases}')


def verify(host, volume, info, *, render=False):
    if info.get('complete') != 'true' or info.get('downloads') != '2' or info.get('uploads') != '2':
        raise RuntimeError('Missing Android file receipts.')
    verify_permissions(host, info)
    # The first picker is cancelled. The Activity must revalidate the root and relist
    # page zero before showing cross-page selection. No download may have started.
    if info.get('cancelledSingle') != 'true' or host.offsets[:4] != [0, 0, 64, 0] or host.files != [
        ('download', [], '00-原件.txt'), ('download', [], '99-照片.bin'),
        ('upload', ['收件箱'], '本机 1.txt'), ('upload', ['收件箱'], '本机 2.bin'),
    ]:
        raise RuntimeError('Unexpected files, duplicate transfers, or wrong remote destination.')
    saved = {entry.name: entry.read_bytes() for entry in (volume / '收件箱').iterdir()}
    if saved != {'本机 1.txt': b'ORIGINAL', '本机 1 (1).txt': '来自手机 A\n'.encode(),
                 '本机 2.bin': b'B' * 65537}:
        raise RuntimeError('Upload receipt, collision handling or payload mismatch.')
    metrics = {key: int(info.get(key, '-1'))
               for key in ('touches', 'swipes', 'scrollDp', 'minTouchDp', 'minListDp', 'fileRenders', 'widthDp', 'heightDp')}
    if (min(metrics['widthDp'], metrics['heightDp']) < 1 or
            metrics['touches'] < (22 if host.preauthorized else 18) or metrics['swipes'] < 2 or metrics['scrollDp'] <= 0 or
            min(metrics['minTouchDp'], metrics['minListDp']) < 32 or metrics['fileRenders'] != (5 if render else 0)):
        raise RuntimeError(f'Incomplete file layout checks: {metrics}')
    return dict(grants=host.decisions, auto_open=host.preauthorized, refreshes=int(info['hostRefreshes']),
                pages=host.offsets[:4], cancelled_single=True, downloads=2, uploads=2,
                distinct_pickers=2, preserved_originals=2, remote_folder='V:/收件箱',
                clipped=info.get('clipped'), **metrics)


def run(lab, *, render=False, preauthorized=False):
    if lab.execute('shell', 'getprop', 'ro.boot.qemu.avd_name') not in ('HandyPure013', 'HandyPerf014'):
        raise ValueError('Requires a disposable HandyPure013 or HandyPerf014 emulator.')
    with tempfile.TemporaryDirectory(prefix='handy-file-avd-') as folder:
        data, volume = Path(folder) / 'receiver', Path(folder) / 'volume'
        populate(volume)
        credentials = data / 'credentials'
        credentials.mkdir(parents=True)
        transfer = data / 'Transfers'
        transfer.mkdir()
        (transfer / '授权检查.txt').write_bytes(b'synthetic-only')
        key, cert = identity()
        encoding = serialization.Encoding
        (credentials / 'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (credentials / 'key.pem').write_bytes(key.private_bytes(
            encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        client = x509.load_der_x509_certificate(base64.b64decode(lab.instrument('identity')['testPublic'], validate=True))
        if not isinstance(client.public_key(), rsa.RSAPublicKey):
            raise ValueError('Invalid AVD identity.')
        device = dict(name='Handy AVD files', enabled=True, uuid='ac9ba6f2-c7f6-4c71-8e5d-b94579d3c728',
                      cert=client.public_bytes(encoding.PEM).decode('ascii'))
        (data / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device]}}), encoding='utf8')
        with patch.object(file_transfer, '_device_roots', return_value={'V': (volume, True)}):
            host = FilesFixture(data, client, preauthorized=preauthorized)
            try:
                host.start()
                if host.host != '127.0.0.1' or host.port <= 0:
                    raise RuntimeError('Loopback unavailable.')
                lab.execute('reverse', '--no-rebind', OFFICE, 'tcp:' + str(host.port))
                try:
                    info = lab.instrument('files', preauthorized=str(preauthorized).lower(),
                                          render='true' if render else 'false', hostTestPublic=base64.b64encode(
                        cert.public_bytes(encoding.DER)).decode('ascii'))
                except RuntimeError as error:
                    raise RuntimeError(f'{error} Phases: {host.events[:6]} '
                                       f'Grants: {host.decisions}, commands: {dict(host.commands)}') from None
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
    parser.add_argument('--preauthorized', action='store_true',
                        help='Require saved access on first open, then revoke the chosen folder before upload.')
    args = parser.parse_args()
    print(json.dumps(run(Lab(args.serial, args.port), render=args.render, preauthorized=args.preauthorized)))
