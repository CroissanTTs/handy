"""Verify real Android views against an isolated, fully synthetic loopback session."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from tests.office_emulator_benchmark import Lab, Loopback, OFFICE
from tests.test_office_server import identity
from tests.test_mobile_paste import fragment


class InputFixture(Loopback):
    fixture_codecs = Loopback.fixture_codecs + ('mobile-output-v1','mobile-sync-v1')

    def __init__(self, root):
        super().__init__(root, 'static', fixed_pointer=True)
        self.batch = []
        self.attempts = 0
        self.keys.output = self.output
        self.mobile_clipboard = object()  # No OS backend in this fixture.
        self.declined = 0

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        note = value.get('type') if isinstance(value, dict) else None
        if note == 'sync_ready':
            raise RuntimeError('Guest clipboard access is never authorized.')
        if note == 'output_result' and self.attempts in (3, 4):
            await asyncio.sleep(1.1)
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if note == 'sync_wait' and self.attempts == 5:
            ticket = self.clipboard_grants.current()
            asyncio.get_running_loop().call_later(1.6, self.decline, ticket)

    def decline(self, ticket):
        if self.clipboard_grants.decide(ticket, allow=False):
            self.declined += 1

    def output(self, content, authorize, cancelled):
        authorize()
        if cancelled():
            raise RuntimeError('Output was interrupted.')
        self.attempts += 1
        if self.attempts in (3, 4, 5):
            plain = content.unicode.decode('utf-16-le')
            if plain != ('手动输出\0' if self.attempts == 5 else '延时确认\0'):
                raise RuntimeError("Unexpected payload from draft")
            if self.attempts == 4:
                self.batch.append(plain)
                return 'copied'
            return 'busy'
        if self.attempts == 1:
            return 'busy'
        if not content.html or '<b>测试</b>' not in fragment(content.html):
            return 'failed'
        self.batch.append(content.unicode.decode('utf-16-le'))
        return 'copied'  # In-memory receipt only. No access to the Windows clipboard.


def check(host, info):
    if info.get('complete') != 'true' or not host.packets:
        raise RuntimeError('No input fixture receipt.')
    if host.attempts != 5 or host.batch != ['测试草稿追加\0','延时确认\0']:
        raise RuntimeError('Missing or duplicated batch.')
    if host.declined != 1:
        raise RuntimeError('Missing or duplicated clipboard permission request.')
    events = host.keys.events
    if ''.join(e['text'] for e in events if e['type'] == 'text') != '汉字A🙂新':
        raise RuntimeError('Uncommitted, missing or duplicated text.')
    buttons = [(e['button'],e['down']) for e in events if e['type'] == 'button']
    if buttons != [(button, down) for button in (1,3,1,1) for down in (True,False)]:
        raise RuntimeError('Incorrect button transitions. '+repr(buttons[:12]))
    if not any(e['type'] == 'wheel' and e['vertical'] for e in events):
        raise RuntimeError('No vertical scroll.')
    if not any(e['type'] in ('move_abs','move') for e in events):
        raise RuntimeError('No movement.')
    keys = [(e['code'] & 255, e['down']) for e in events if e['type'] == 'key']
    if keys != [(key, down) for letter in (67,86) for key,down in (
            (162,True),(letter,True),(letter,False),(162,False))]:
        raise RuntimeError('Copy and paste must use the same remote keyboard. '+repr(keys[:10]))
    if any(e['type'] not in ('button','text','wheel','move','move_abs','key') for e in events):
        raise RuntimeError('Unexpected key in fixture.')
    return dict(ime_gap_px=int(info['imeGap']), function_row_px=int(info['keyTop']),
                editor_height_px=int(info['draftHeight']), buttons=len(buttons),
                committed=5, zoom_percent=int(info['zoomPercent']), key_events=len(keys), batches=len(host.batch), declined=host.declined)


def run(lab):
    if lab.execute('shell','getprop','ro.boot.qemu.avd_name') != 'HandyPure013':
        raise ValueError('Requires a disposable HandyPure013 emulator.')
    with tempfile.TemporaryDirectory(prefix='handy-input-avd-') as folder:
        root = Path(folder)
        key, cert = identity()
        credentials = root / 'credentials'
        credentials.mkdir()
        encoding = serialization.Encoding
        (credentials/'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (credentials/'key.pem').write_bytes(key.private_bytes(encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                              serialization.NoEncryption()))
        der = base64.b64decode(lab.instrument('identity')['testPublic'], validate=True)
        client = x509.load_der_x509_certificate(der)
        if not isinstance(client.public_key(), rsa.RSAPublicKey):
            raise ValueError('Invalid AVD identity.')
        device = dict(name='AVD fixture', enabled=True, cert=client.public_bytes(encoding.PEM).decode('ascii'))
        (root/'paired-state.json').write_text(json.dumps({'root':{'named_devices':[device]}}), encoding='utf8')
        host = InputFixture(root)
        try:
            host.start()
            if host.host != '127.0.0.1' or host.port <= 0:
                raise RuntimeError('Loopback unavailable.')
            lab.execute('reverse','--no-rebind',OFFICE,'tcp:'+str(host.port))
            try:
                info = lab.instrument('input', mode=4, hostTestPublic=base64.b64encode(
                    cert.public_bytes(encoding.DER)).decode('ascii'))
            except RuntimeError as exc:
                raise RuntimeError(f'{exc}  Phases: {host.events[:8]}') from None
            finally:
                lab.execute('reverse','--remove',OFFICE)
        finally:
            host.stop()
        return check(host, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial', required=True)
    parser.add_argument('--port','--server-port', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(run(Lab(args.serial,args.port))))
