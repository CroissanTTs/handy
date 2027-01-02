"""Android pairing and office sessions with generated TLS identities on loopback."""
import hashlib
import os
import io
import struct
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import socket
import ssl
import subprocess
import time

from cryptography.hazmat.primitives import serialization, hashes
import pytest
from PIL import Image

from tests.test_office_server import b64, identity, receive, send, service
from windows import pc_pairing


JDK = Path('C:/Program Files/Java/jdk-21/bin')
BC = Path('android/app/libs/bcprov-jdk18on-1.85.2.jar')


@pytest.fixture(scope='module')
def java(tmp_path_factory):
    classes = tmp_path_factory.mktemp('pc-jvm')
    source = Path('android/app/src/main/java/com/limelight/control')
    context = classes / 'Context.java'
    context.write_text('''package android.content;
        public class Context {
            private final java.io.File dir;
            public Context(java.io.File dir) { this.dir=dir; }
            public java.io.File getNoBackupFilesDir() { return dir; }
            public Context getApplicationContext() { return this; }
        }''', encoding='utf8')
    atomic = classes / 'AtomicFile.java'
    atomic.write_text('''package android.util;
        import java.io.*;
        public class AtomicFile {
            private final File path;
            public AtomicFile(File file) { path=file; }
            public FileInputStream openRead() throws IOException { return new FileInputStream(path); }
            public FileOutputStream startWrite() throws IOException { return new FileOutputStream(path); }
            public void finishWrite(FileOutputStream out) throws IOException { out.close(); }
            public void failWrite(FileOutputStream out) throws IOException { out.close(); }
        }''', encoding='utf8')
    system = classes / 'Build.java'
    system.write_text('''package android.os;
        public class Build { public static class VERSION {public static final int SDK_INT=Integer.getInteger("test.sdk",33);} }
        ''', encoding='utf8')
    platform = classes / 'PlatformBinding.java'
    platform.write_text('''package com.limelight.binding;
        public class PlatformBinding {
            public static com.limelight.nvstream.http.LimelightCryptoProvider identity;
            public static com.limelight.nvstream.http.LimelightCryptoProvider getCryptoProvider(android.content.Context context) {
                if(identity==null)throw new AssertionError("Sunshine identity must not run during PC pairing");
                return identity;
            }
        }''', encoding='utf8')
    production = ['OfficeChannel', 'OfficeConnection', 'ChineseUi', 'OfficeInputQueue', 'OfficeFrame', 'OfficeFrameOrder',
                  'OfficeVideoFrame', 'OfficeStatus', 'RemoteInput', 'FileTransfer', 'MobileSyncLink',
                  'DesktopRelease', 'DesktopPresence', 'ConfirmedPaste', 'RegionalKey', 'OfficeMicWire']
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-cp', BC, '-d', classes,
                    source/'OfficeAuth.java', source/'OfficePacketReader.java', source/'HostAddress.java', source/'PcIdentity.java',
                    *(source/(name+'.java') for name in production), system, platform,
                    source.parent/'nvstream/input/KeyboardPacket.java', source.parent/'nvstream/http/LimelightCryptoProvider.java',
                    source/'PcPairing.java', context, atomic, 'tests/java/PcIdentityTest.java',
                    'tests/java/PcDesktopReleaseTest.java', 'tests/java/PcConfirmedPasteTest.java',
                    'tests/java/OfficeMobileHintsTest.java'],
                   check=True, timeout=30)
    return str(classes) + os.pathsep + str(BC)


def host(directory, name):
    key, cert = identity()
    (directory / (name+'.der')).write_bytes(cert.public_bytes(serialization.Encoding.DER))
    chain = directory / (name+'.pem')
    chain.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(chain)
    return tls, cert.fingerprint(hashes.SHA256()).hex()


def verify_desktop(server, tls, fingerprint, public, controller, split=False, rejected_tls=None, hints=False,
                   expected_name='Handy Android v2'):
    raw, _ = server.accept()
    raw.settimeout(8)
    with tls.wrap_socket(raw, server_side=True) as peer, ExitStack() as connections:
        expected = 'handy-pc-v4' if split else None
        if hints:
            expected = 'handy-hints-v1' if controller else 'handy-pc-hints-v1'
        assert peer.selected_alpn_protocol() == expected
        codec = 'adaptive-v4' if split else 'adaptive-v3'
        nonce = b64(os.urandom(32))
        send(peer, dict(type='hello', host=fingerprint, nonce=nonce))
        kind, signed = receive(peer)
        assert kind==b'J' and signed['codec']==codec and signed['name']==expected_name
        assert pc_pairing.verify(signed, fingerprint, nonce)==public
        assert receive(peer)==(b'J', dict(type='config', width=1920, height=1080, display=not controller,
                                        adapt=False, video=False, strategy='office', rate_kbps=1024,
                                        role='controller' if controller else 'display',
                                        **({'device_kind': 'fold'} if hints else {}),
                                        **({'input': True} if split else {})))
        send(peer, dict(type='ready', width=320, height=200, fps_limit=24, tile=64, codec=codec,
                        **({'device_kind': 'air'} if hints else {}),
                        platform='macos', capabilities=['input','files-v2'] + (['input-v1'] if split else [])))
        send(peer, dict(type='state', width=320, height=200, display=not controller, adapted=False, reason='disabled'))

        def expect(source=peer, **event):
            for _ in range(4):
                tag, value = receive(source)
                if value != {'type':'pong'}:
                    assert (tag, value)==(b'J', event)
                    return
            pytest.fail('no input after four pongs')

        controls = peer
        if split:
            raw, _ = server.accept()
            raw.settimeout(8)
            if rejected_tls:
                # Same certificate without ALPN, or the right ALPN on a different certificate.
                # Neither path may get a proof, even after the main connection was authorized.
                try:
                    with rejected_tls.wrap_socket(raw, server_side=True) as untrusted:
                        assert untrusted.recv(1) == b''
                except (ssl.SSLError, ConnectionError):
                    pass
                assert peer.recv(1) == b''
                return
            controls = connections.enter_context(tls.wrap_socket(raw, server_side=True))
            assert controls.selected_alpn_protocol() == 'handy-pc-v4'
            fresh = b64(os.urandom(32))
            send(controls, dict(type='hello', host=fingerprint, nonce=fresh))
            tag, proof = receive(controls)
            assert tag==b'J' and proof['codec']=='input-v1' and proof['session']==nonce
            assert proof['name']==('Handy Android' if expected_name=='Handy Android v2' else expected_name)
            assert pc_pairing.verify(proof, fingerprint, fresh)==public
            send(controls, dict(type='input_ready'))
            stamp = '331551AF-3127-4C11-831A-A30C983602AE'
            send(controls, dict(type='ping', fence=stamp))
            expect(controls, type='pong', fence=stamp)
        if controller:
            expect(type='move', dx=5, dy=-8)
        else:
            jpeg = io.BytesIO()
            Image.new('RGB', (320,200), 'orange').save(jpeg, 'JPEG', progressive=True)
            body = jpeg.getvalue()
            first = b'V' + struct.pack('!BBIHHHHBI', 1,3,1,320,200,57,94,1,len(body)) + body
            peer.sendall(struct.pack('!I',len(first)) + first)
            expect(type='ack', sequence=1)
            tile = io.BytesIO()
            Image.new('RGB', (7,11), 'blue').save(tile, 'PNG')
            body = tile.getvalue()
            following = (b'F' + struct.pack('!BBIHHHHBHH', 1,2,2,320,200,71,49,1,1,1)
                         + struct.pack('!6H',0,5,0,0,320,195) + struct.pack('!4HII',31,51,7,11,1,len(body)) + body)
            peer.sendall(struct.pack('!I',len(following)) + following)
            expect(type='ack', sequence=2)
            expect(controls, type='move_abs', x=299, y=104)
            for down in [True,False]:
                expect(controls, type='pointer_button', x=299, y=104, button=1, down=down)
            for down in [True,False]:
                expect(controls, type='key', code=91, down=down)
            expect(controls, type='text', text='模拟文本')
        send(peer, dict(type='error', code=-6))
        if split:
            assert controls.recv(1) == b''


@pytest.mark.parametrize('mode', ['approved','pairedFalse','desktop','denied','cancel','mismatch','badNonce',
                                   'lateCancel','changedWhileWaiting'])
def test_pair_android_pc(java, tmp_path, mode):
    tls, fingerprint = host(tmp_path, 'host')
    changed, other = host(tmp_path, 'other')
    nonce, data_nonce = b64(os.urandom(32)), b64(os.urandom(32))
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(8)
        task = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', java,
                          'com.limelight.control.PcIdentityTest', tmp_path, str(server.getsockname()[1]),
                          mode, data_nonce], stdout=subprocess.PIPE, text=True, check=True, timeout=15)
        raw, _ = server.accept()
        raw.settimeout(8)
        with tls.wrap_socket(raw, server_side=True) as peer:
            send(peer, dict(type='hello', host=other if mode=='mismatch' else fingerprint,
                            nonce=nonce+'A' if mode=='badNonce' else nonce))
            if mode in ('mismatch', 'badNonce'):
                assert not peer.recv(1)
            else:
                kind, auth = receive(peer)
                assert kind==b'J' and auth['codec']=='pair' and auth['name']=='Handy Android v2'
                public = pc_pairing.verify(auth, fingerprint, nonce)
                if mode == 'pairedFalse':
                    send(peer, dict(type='paired', temporary=False))
                elif mode != 'cancel':
                    allowed = mode in ('approved','desktop','lateCancel','changedWhileWaiting')
                    send(peer, dict(type='paired' if allowed else 'denied'))
        if mode == 'desktop':
            verify_desktop(server,tls,fingerprint,public,False)
            tls.set_alpn_protocols(['handy-pc-v4'])
            verify_desktop(server,tls,fingerprint,public,False,split=True)
            verify_desktop(server,tls,fingerprint,public,True)
            legacy = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            legacy.load_cert_chain(tmp_path/'host.pem')
            changed.set_alpn_protocols(['handy-pc-v4'])
            for refusal in [legacy, changed]:
                verify_desktop(server,tls,fingerprint,public,False,split=True,rejected_tls=refusal)
            tls.set_alpn_protocols(['handy-pc-hints-v1', 'handy-hints-v1', 'handy-pc-v4'])
            verify_desktop(server, tls, fingerprint, public, False, split=True, hints=True)
            verify_desktop(server, tls, fingerprint, public, True, hints=True)
        if mode in ('approved','pairedFalse','desktop'):
            raw, _ = server.accept()
            raw.settimeout(8)
            with raw, pytest.raises((ssl.SSLError, ConnectionError, EOFError)):
                with changed.wrap_socket(raw, server_side=True) as replacement:
                    receive(replacement)
        lines = task.result().stdout.splitlines()
        if mode not in ('mismatch','badNonce'):
            assert lines[0] == pc_pairing.check_code(auth)
        if mode in ('approved','pairedFalse','desktop'):
            assert len(lines)==3
            for line, codec in zip(lines[1:], ['adaptive-v3','files-v2']):
                proof = json.loads(line)
                assert proof['codec']==codec
                assert pc_pairing.verify(proof, fingerprint, data_nonce)==public


@pytest.mark.parametrize('mode', [
    'guestLegacy', 'guestTrue', 'guestFalse', 'guestKnown', 'guestRevoked', 'guestChanged',
    'guestCancel', 'guestDenied', 'hostKnown', 'hostSplit', 'hostVisitCancelled', 'malformedString', 'malformedInt',
    'malformedNull', 'malformedUnexpected', 'malformedExtra', 'malformedDuplicate',
])
def test_temporary_android_pc(java, tmp_path, mode):
    tls, fingerprint = host(tmp_path, 'host')
    changed, _ = host(tmp_path, 'other')
    nonce, data_nonce = b64(os.urandom(32)), b64(os.urandom(32))
    guest = mode.startswith('guest')
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(8)
        task = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', java,
                          'com.limelight.control.PcIdentityTest', tmp_path, str(server.getsockname()[1]),
                          mode, data_nonce], stdout=subprocess.PIPE, text=True, check=True, timeout=18)
        raw, _ = server.accept()
        raw.settimeout(8)
        if mode == 'guestChanged':
            with raw, pytest.raises((ssl.SSLError, ConnectionError, EOFError)):
                with changed.wrap_socket(raw, server_side=True) as replacement:
                    receive(replacement)
            assert not task.result().stdout
            return
        with tls.wrap_socket(raw, server_side=True) as peer:
            send(peer, dict(type='hello', host=fingerprint, nonce=nonce))
            tag, pair = receive(peer)
            assert tag == b'J' and pair['codec'] == 'pair'
            assert pair['name'] == ('Handy Android Guest' if guest else 'Handy Android v2')
            public = pc_pairing.verify(pair, fingerprint, nonce)
            responses = {
                'guestLegacy': dict(type='paired'),
                'guestFalse': dict(type='paired', temporary=False),
                'guestDenied': dict(type='denied', reason='temporary_required'),
                'malformedString': dict(type='paired', temporary='true'),
                'malformedInt': dict(type='paired', temporary=1),
                'malformedNull': dict(type='paired', temporary=None),
                'malformedUnexpected': dict(type='paired', unknown=True),
                'malformedExtra': dict(type='paired', temporary=True, unknown=True),
            }
            if mode == 'malformedDuplicate':
                body = b'J{"type":"paired","temporary":true,"temporary":false}'
                peer.sendall(struct.pack('!I', len(body)) + body)
            elif mode != 'guestCancel':
                send(peer, responses.get(mode, dict(type='paired', temporary=True)))
        if mode in ('guestLegacy', 'hostSplit'):
            if mode == 'hostSplit':
                tls.set_alpn_protocols(['handy-pc-v4'])
            verify_desktop(server, tls, fingerprint, public, False, split=mode == 'hostSplit',
                           expected_name='Handy Android Guest')
        lines = task.result().stdout.splitlines()
        assert lines[0] == pc_pairing.check_code(pair)
        if mode in ('guestTrue', 'guestFalse', 'guestKnown', 'hostKnown'):
            assert len(lines) == 3
            for line, codec, challenge in zip(lines[1:], ('adaptive-v4', 'input-v1'), (data_nonce, 'A'*43)):
                proof = json.loads(line)
                assert proof['codec'] == codec
                assert proof['name'] == 'Handy Android Guest'
                assert proof.get('session') == (data_nonce if codec == 'input-v1' else None)
                assert pc_pairing.verify(proof, fingerprint, challenge) == public
        else:
            assert len(lines) == 1


@pytest.mark.parametrize('control', [True, False])
def test_android_to_temporary_windows(java, service, monkeypatch, control):
    from tests.test_pc_remote import wait_for
    from tests.test_pc_split_client import record_requests
    from tests.test_temporary_share import session

    receiver = session(service, pc_pairing.Access(control=control), selected=False)
    directory = service[-1]
    host(directory, 'other')
    assert receiver.host == '127.0.0.1'
    requests = record_requests(receiver, monkeypatch)
    receiver.start()
    try:
        with ThreadPoolExecutor(1) as pool:
            mode = 'guestControlWin' if control else 'hostViewWin'
            task = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', java,
                               'com.limelight.control.PcIdentityTest', directory, str(receiver.port),
                               mode, b64(os.urandom(32))], stdout=subprocess.PIPE, text=True, check=True, timeout=14)
            wait_for(lambda: task.done() or receiver.pc_pairs.reviews(), seconds=7)
            if task.done():
                task.result()
            row, = receiver.pc_pairs.reviews()
            assert row['name'] == ('Handy Android Guest' if control else 'Handy Android v2')
            assert receiver.pc_pairs.decide(row['id'], True)
            assert task.result().stdout.splitlines() == [row['check']]
        proofs = [p for _, p in requests if p.get('type') == 'pc_auth']
        expected = ['pair', 'adaptive-v4'] + (['input-v1'] if control else [])
        assert [p['codec'] for p in proofs] == expected
        assert all(p['name'] == 'Handy Android Guest' and p['key'] == proofs[0]['key'] for p in proofs[1:])
        assert all('device_kind' not in packet for _, packet in requests)
        assert not receiver.pc_pairs.path.exists() and not (directory/'handy-pc-v1').exists()
        assert service[3]  # A synthetic frame was captured and acknowledged.
    finally:
        receiver.stop()


def _visit_android(java, server, mode, *, name=None, access=None, allow=True):
    from tests.test_pc_remote import wait_for
    assert server.host == '127.0.0.1'
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', java,
                           'com.limelight.control.PcIdentityTest', server.data, str(server.port),
                           mode, b64(os.urandom(32))], stdout=subprocess.PIPE, text=True,
                           check=True, timeout=18)
        expected = []
        if name is not None:
            wait_for(lambda: task.done() or server.pc_pairs.reviews(), seconds=8)
            if task.done():
                task.result()
            row, = server.pc_pairs.reviews()
            assert row['name'] == name
            assert server.pc_pairs.decide(row['id'], allow, access=access or pc_pairing.Access())
            expected.append(row['check'])
        assert task.result().stdout.splitlines() == expected
    assert not server.pc_pairs.reviews()


@pytest.mark.parametrize('mode', ['renewControl', 'renewFiles', 'renewDenied'])
def test_saved_android_renewal_preserves_device_and_opens_only_approved_destination(java, service, monkeypatch, mode):
    from tests.test_office_session_v2 import setup_display
    from tests.test_pc_split_client import record_requests
    server, _, _, displays, inputs, _, data = service
    host(data, 'other')
    setup_display(server)
    _visit_android(java, server, 'saveSelection', name='Handy Android v2')
    selected, = server.pc_pairs.devices()
    requests = record_requests(server, monkeypatch)
    grant = pc_pairing.Access(view=False, files=True) if mode == 'renewFiles' else pc_pairing.Access(control=True)
    _visit_android(java, server, mode, name='Handy Android v2', access=grant, allow=mode != 'renewDenied')
    proofs = [p for _, p in requests if p.get('type') == 'pc_auth']
    after = {'renewDenied': [], 'renewFiles': ['files-v2'], 'renewControl': ['adaptive-v4', 'input-v1']}
    assert [p['codec'] for p in proofs] == ['pair', *after[mode]]
    assert all(p['key'] == selected for p in proofs)
    assert list(server.pc_pairs.devices()) == [selected]
    assert server.pc_pairs.require(bytes.fromhex(selected)) == (pc_pairing.Access() if mode == 'renewDenied' else grant)
    if mode != 'renewControl':
        assert not displays and not inputs


@pytest.mark.parametrize('mode', ['guestViewWin', 'guestFilesWin', 'selectedView', 'selectedControl', 'selectedFiles'])
def test_invitation_purpose_is_narrower_than_host_grant(java, service, monkeypatch, mode):
    from tests.test_office_session_v2 import setup_display
    from tests.test_pc_split_client import record_requests
    from windows.pc_share import OneSessionReceiver
    previous, _, _, displays, inputs, _, data = service
    host(data, 'other')
    saved = mode.startswith('selected')
    files = 'Files' in mode
    selected = None
    if saved:
        _visit_android(java, previous, 'saveSelection', name='Handy Android v2')
        selected, = previous.pc_pairs.devices()
        before = previous.pc_pairs.path.read_bytes()
    previous.stop()
    scope = pc_pairing.Access(view=not files, control=not files, files=True)
    receiver = OneSessionReceiver(data, previous.host, previous.host, selected=selected,
                                  scope=scope, file_scope='transfer', port=0,
                                  capture_factory=previous.capture_factory, input_factory=previous.input_factory)
    setup_display(receiver)
    requests = record_requests(receiver, monkeypatch)
    receiver.start()
    try:
        _visit_android(java, receiver, mode, name=None if saved else 'Handy Android Guest')
        proofs = [p for _, p in requests if p.get('type') == 'pc_auth']
        channels = ['files-v2'] * 4 if files else ['adaptive-v4']
        if mode == 'selectedControl':
            channels.append('input-v1')
        assert [p['codec'] for p in proofs] == ([] if saved else ['pair']) + channels
        assert all(p['name'] == (pc_pairing.ANDROID_SELECTED_VISIT if saved else 'Handy Android Guest')
                   and p['key'] == (selected or proofs[0]['key']) for p in proofs)
        assert all('device_kind' not in message for _, message in requests)
        assert bool(displays) == (not files)
        if files:
            assert (data/'Transfers'/'sample.bin').stat().st_size == 73319
            assert not inputs
        elif mode != 'selectedControl':
            assert not inputs
        if saved:
            assert before == receiver.pc_pairs.path.read_bytes()
        else:
            assert not receiver.pc_pairs.path.exists() and not (data/'handy-pc-v1').exists()
    finally:
        receiver.stop()


def test_selected_android_visit_never_falls_back_to_full_saved_rights(java, service):
    receiver, _, _, displays, inputs, _, data = service
    host(data, 'other')
    _visit_android(java, receiver, 'saveSelection', name='Handy Android v2')
    saved, = receiver.pc_pairs.devices()
    receiver.pc_pairs.update_access(saved, pc_pairing.Access(control=True, files=True, clipboard=True))
    original = receiver.pc_pairs.path.read_bytes()
    _visit_android(java, receiver, 'selectedDenied')
    assert receiver.pc_pairs.path.read_bytes() == original
    assert not (data/'Transfers').exists() and not displays and not inputs


def test_android_temporary_lifecycle(java, tmp_path):
    host(tmp_path, 'host')
    host(tmp_path, 'other')
    subprocess.run([JDK/'java.exe', '-cp', java, 'com.limelight.control.PcIdentityTest',
                    tmp_path, '0', 'temporaryLifecycle', b64(os.urandom(32))], check=True, timeout=8)


@pytest.mark.parametrize('mode', ['desktop', 'viewer', 'controller', 'legacy', 'denied', 'revoked'])
def test_android_mobile_device_hint(java, service, monkeypatch, mode):
    from tests.test_office_session_v3 import setup
    from tests.test_pc_split_client import record_requests
    from windows import device_profiles

    receiver, _, _, captures, inputs, paired, directory = service
    setup(receiver)
    monkeypatch.setattr(device_profiles, '_local', 'tower')
    requests = record_requests(receiver, monkeypatch)
    if mode == 'denied':
        paired(False)
    elif mode == 'revoked':
        read = receiver._read

        async def revoke_before_config(reader):
            message = await read(reader)
            if message['type'] == 'config':
                paired(False)
            return message

        monkeypatch.setattr(receiver, '_read', revoke_before_config)
    sdk = 28 if mode == 'legacy' else 33
    subprocess.run([JDK/'java.exe', f'-Dtest.sdk={sdk}', '-cp', java, 'com.limelight.control.OfficeMobileHintsTest',
                    directory, str(receiver.port), mode], check=True, timeout=15)
    assert device_profiles._idle.wait(5)
    if mode in ('denied', 'revoked'):
        assert not (directory / 'device-hints.json').exists()
        assert not captures and not inputs
        return
    hints = [(v['type'], v['device_kind']) for _, v in requests if 'device_kind' in v]
    auth = [v['codec'] for _, v in requests if v['type'] == 'auth']
    if mode == 'legacy':
        assert not hints and not (directory / 'device-hints.json').exists()
        assert auth == ['adaptive-v4', 'input-v1'] and captures
        return
    identity_key = 'mobile:' + hashlib.sha256((directory / 'client.der').read_bytes()).hexdigest()
    assert device_profiles.kind_for(directory, identity_key) == 'droidpad'
    assert hints == [('config', 'droidpad')]
    if mode == 'controller':
        assert auth == ['adaptive-v3'] and not captures
    else:
        assert auth == (['adaptive-v4', 'input-v1'] if mode == 'desktop' else ['adaptive-v4'])
        assert captures


def test_mobile_pause_two_tls_desktops(java, tmp_path, monkeypatch):
    """One synthetic Android identity, two independent Windows receivers, real TLS on both lanes."""
    import asyncio
    from threading import Event
    from tests.test_office_server import FakeCapture
    from tests.test_office_session_v3 import setup
    from tests.test_pc_remote import wait_for
    from windows import device_profiles

    monkeypatch.setattr(device_profiles, '_local', 'tower')
    stalled = Event()

    def instrument(receiver, hold_second=False):
        incoming, outgoing = [], []
        read, write = receiver._read, receiver._write
        requested = asyncio.Event()

        async def observe(reader, *args, **kwargs):
            event = await read(reader, *args, **kwargs)
            incoming.append((time.perf_counter(), reader, dict(event)))
            if event['type'] == 'display_pause':
                requested.set()
            return event

        async def record(writer, lock, kind, value, queued=None, **kwargs):
            # Hold one encoded update until the independent reader sees the
            # pause. This packet must precede the receipt and get no ACK.
            if hold_second and kind != b'J' and not stalled.is_set() and any(
                    'size' in item and item['sequence'] != struct.unpack_from('!I', value, 2)[0]
                    for _, _, item in outgoing):
                stalled.set()
                await asyncio.wait_for(requested.wait(), 6)

            def sent():
                event = dict(value) if kind == b'J' else dict(
                    type=kind.decode(), size=len(value) + 5, reset=bool(value[1] & 1),
                    sequence=struct.unpack_from('!I', value, 2)[0])
                outgoing.append((time.perf_counter(), writer, event))
                if queued is not None:
                    queued()

            return await write(writer, lock, kind, value, queued=sent, **kwargs)

        monkeypatch.setattr(receiver, '_read', observe)
        monkeypatch.setattr(receiver, '_write', record)
        return incoming, outgoing

    def pressed(host, code, down):
        return host[4] and dict(type='key', code=code, down=down) in host[4][0].events

    with ExitStack() as stack:
        def endpoint(name):
            directory = tmp_path / name
            directory.mkdir()
            fixture = stack.enter_context(contextmanager(service.__wrapped__)(directory))
            setup(fixture[0])
            return fixture

        a, b = endpoint('a'), endpoint('b')
        (b[-1] / 'paired-state.json').write_bytes((a[-1] / 'paired-state.json').read_bytes())
        assert (a[-1] / 'host.der').read_bytes() != (b[-1] / 'host.der').read_bytes()

        class ChangingCapture(FakeCapture):
            async def read(self):
                image, cursor = await super().read()
                if self.reads > 1 or len(a[3]) > 1:
                    image = Image.new('RGB', image.size, '#dd9944')
                return image, cursor

        def capture():
            a[3].append(ChangingCapture())
            return a[3][-1]

        a[0].capture_factory = capture
        a_in, a_out = instrument(a[0], hold_second=True)
        b_in, b_out = instrument(b[0])
        cmd = [JDK/'java.exe', '-cp', java, 'com.limelight.control.OfficeMobileHintsTest',
               a[-1], str(a[0].port), 'switch', b[-1], str(b[0].port)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as client:
            def advance(observed, seconds=10):
                wait_for(lambda: client.poll() is not None or observed(), seconds=seconds)
                assert client.poll() is None
                client.stdin.write(b'+')
                client.stdin.flush()

            try:
                advance(lambda: pressed(a, 65, True) and stalled.is_set())
                advance(lambda: pressed(b, 66, True) and pressed(a, 65, False) and
                        any(event.get('paused') is True and time.perf_counter() - when > 15.2
                            for when, _, event in a_out), seconds=25)
                assert len(a[3]) == 1 and a[3][0].closed
                advance(lambda: pressed(b, 66, False) and not b[0]._split_sessions and
                        any('fence' in event for _, _, event in a_in))
                advance(lambda: pressed(a, 67, False))
                assert client.wait(timeout=5) == 0
            finally:
                if client.poll() is None:
                    client.kill()
        for requests, replies, targets in [(a_in, a_out, [True, False]), (b_in, b_out, [True])]:
            auth = [(lane, v['codec']) for _, lane, v in requests if v['type'] == 'auth']
            assert [codec for _, codec in auth] == ['adaptive-v4', 'input-v1']
            assert [v['paused'] for _, lane, v in requests if lane is auth[0][0] and
                    v['type'] == 'display_pause'] == targets
            assert [v['paused'] for _, _, v in replies if v['type'] == 'display_paused'] == targets
            ready, = [v for _, _, v in replies if v['type'] == 'ready']
            assert 'display-pause-v1' in ready['capabilities']
            assert not [v for _, lane, v in requests if lane is auth[1][0] and v['type'] == 'display_pause']
            assert not [v for _, _, v in requests if v['type'] == 'text']
        start, end = [t for t, _, v in a_out if v['type'] == 'display_paused']
        assert end - start > 15
        media = [(t, v) for t, _, v in a_out if 'size' in v]
        during = [v for t, v in media if start < t < end]
        assert not during and sum(v['size'] for v in during) == 0
        assert not [v for t, _, v in a_in if start < t < end and v['type'] in ('key', 'ack')]
        pings = [lane for t, lane, v in a_out if start < t < end and v['type'] == 'ping']
        pongs = [lane for t, lane, v in a_in if start < t < end and v['type'] == 'pong']
        assert len(set(pings)) == len(set(pongs)) == 2
        last = [v for t, v in media if t < start][-1]
        first = next(v for t, v in media if t > end)
        assert first['reset'] and first['sequence'] == (last['sequence'] + 1) % 2**32
        assert any(v.get('sequence') == first['sequence'] for t, _, v in a_in if t > end and v['type'] == 'ack')
        assert len(a[3]) == 2 and len(b[3]) == 1
        requested = next(t for t, _, v in a_in if v['type'] == 'display_pause')
        flight = [v for t, v in media if requested < t < start]
        assert flight and not any(v['type'] == 'ack' and v['sequence'] in {f['sequence'] for f in flight}
                                  for _, _, v in a_in)
        print(f'A-B-A TLS | pause {end-start:.2f}s | in flight {len(flight)} packets '
              f'{sum(v["size"] for v in flight)} bytes | paused 0 packets 0 bytes | '
              f'{len(pings)} pings {len(pongs)} pongs | resume {first["type"]} seq={first["sequence"]}')
