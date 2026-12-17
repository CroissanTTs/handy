"""Android pairing and office sessions with generated TLS identities on loopback."""
import hashlib
import os
import io
import struct
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import socket
import ssl
import subprocess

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
    production = ['OfficeChannel', 'OfficeConnection', 'OfficeInputQueue', 'OfficeFrame', 'OfficeFrameOrder',
                  'OfficeVideoFrame', 'OfficeStatus', 'RemoteInput', 'FileTransfer', 'MobileSyncLink']
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-cp', BC, '-d', classes,
                    source/'OfficeAuth.java', source/'OfficePacketReader.java', source/'HostAddress.java', source/'PcIdentity.java',
                    *(source/(name+'.java') for name in production), system, platform,
                    source.parent/'nvstream/input/KeyboardPacket.java', source.parent/'nvstream/http/LimelightCryptoProvider.java',
                    source/'PcPairing.java', context, atomic, 'tests/java/PcIdentityTest.java',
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


def verify_desktop(server, tls, fingerprint, public, controller, split=False, rejected_tls=None, hints=False):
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
        assert kind==b'J' and signed['codec']==codec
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


@pytest.mark.parametrize('mode', ['approved','desktop','denied','cancel','mismatch','badNonce'])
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
                assert kind==b'J' and auth['codec']=='pair'
                public = pc_pairing.verify(auth, fingerprint, nonce)
                if mode != 'cancel':
                    send(peer, dict(type='paired' if mode in ('approved','desktop') else 'denied'))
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
        if mode in ('approved','desktop'):
            raw, _ = server.accept()
            raw.settimeout(8)
            with raw, pytest.raises((ssl.SSLError, ConnectionError, EOFError)):
                with changed.wrap_socket(raw, server_side=True) as replacement:
                    receive(replacement)
        lines = task.result().stdout.splitlines()
        if mode not in ('mismatch','badNonce'):
            assert lines[0] == pc_pairing.check_code(auth)
        if mode in ('approved','desktop'):
            assert len(lines)==3
            for line, codec in zip(lines[1:], ['adaptive-v3','files-v2']):
                proof = json.loads(line)
                assert proof['codec']==codec
                assert pc_pairing.verify(proof, fingerprint, data_nonce)==public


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
