"""Exercise Android's real desktop queues against a synthetic TLS peer only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import io
import os
from pathlib import Path
import socket
import struct
import subprocess

from cryptography.hazmat.primitives import serialization
from PIL import Image
import pytest

from tests.test_android_pc import JDK, host, java
from tests.test_office_server import b64, identity, receive, send

SOURCE = Path('android/app/src/main/java/com/limelight')


@pytest.fixture(scope='module')
def unattended(java, tmp_path_factory):
    out = tmp_path_factory.mktemp('unattended')
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-cp', java, '-d', out,
                    'tests/java/OfficeUnattendedTest.java'], check=True, timeout=30)
    return str(out) + os.pathsep + java


def event(sock):
    for _ in range(5):
        kind, data = receive(sock)
        assert kind == b'J'
        if data != {'type': 'pong'}:
            return data
    pytest.fail('no event received')


LOGIN_MATRIX = [
    lane + 'Matrix' + platform + kind + ('Rejected' if platform == 'Mac' and kind != 'Desktop' else '')
    for lane in ('pc', 'split') for platform in ('Mac', 'Windows')
    for kind in ('Desktop', 'PureLogin', 'MixedLogin')
]


@pytest.mark.parametrize('mode', LOGIN_MATRIX + [
    'pcRestart', 'splitRestart', 'rsaRestart', 'controller', 'viewer', 'guest', 'unverified',
    'old', 'rsaOld', 'mac', 'hidden', 'forgotten', 'rsaForgotten', 'noInput', 'splitNoLane',
    'pcLogin', 'splitLogin', 'rsaLogin', 'mixedRejected', 'guestLoginRejected', 'macLoginRejected',
    'rsaLegacyRejected', 'rsaMixedRejected', 'rsaUnverified', 'rsaUnverifiedLoginRejected',
    'controllerLoginRejected', 'viewerLoginRejected', 'noInputLoginRejected', 'revokedLogin',
    'pcWriterRevoked', 'splitWriterRevoked', 'staleAck', 'rsaRevokedLogin',
])
def test_android_unattended(unattended, tmp_path, mode):
    tls, fingerprint = host(tmp_path, 'host')
    mobile = mode.startswith('rsa')
    split = mode.startswith('split') or mobile
    controller = mode.startswith('controller')
    inputs = mode not in ('viewer', 'noInput', 'splitNoLane')
    if mobile:
        key, client = identity()
        (tmp_path/'client.der').write_bytes(client.public_bytes(serialization.Encoding.DER))
        (tmp_path/'client.pk8').write_bytes(key.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        if mode not in ('rsaOld', 'rsaLegacyRejected'):
            tls.set_alpn_protocols(['handy-mobile-regions-pause-v1'])
    elif split:
        tls.set_alpn_protocols(['handy-pc-v4'])
    with socket.socket() as server, ThreadPoolExecutor(1) as pool, ExitStack() as connections:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(10)
        task = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', unattended,
                           'com.limelight.control.OfficeUnattendedTest', tmp_path,
                           str(server.getsockname()[1]), mode], check=True, timeout=22)

        def connect(codec):
            raw, _ = server.accept()
            raw.settimeout(8)
            sock = connections.enter_context(tls.wrap_socket(raw, server_side=True))
            send(sock, dict(type='hello', host=fingerprint, nonce=b64(os.urandom(32))))
            assert event(sock)['codec'] == codec
            return sock

        codec = 'adaptive-v4' if split else 'adaptive-v3'
        peer = connect(codec)
        assert event(peer)['display'] != controller
        features = [] if mode in ('old', 'rsaOld') else ['restart-v1']
        if mode.endswith('Login') or mode.endswith('LoginRejected'):
            features = ['login-v1']
        if mode in ('mixedRejected', 'rsaMixedRejected'):
            features.append('login-v1')
        packet = dict(type='ready', width=320, height=200, tile=64, fps_limit=60, codec=codec)
        if not mobile:
            packet['platform'] = 'macos' if mode.startswith('mac') else 'windows'
            features += ['files-v2', 'reconfigure', 'display-mode', 'viewport', 'clipboard-v1',
                         'clipboard-input-v1', 'clipboard-text-read-v1', 'clipboard-runs-v1']
            if not mode.startswith('noInput'):
                features.append('input')
            if split and inputs:
                features.append('input-v1')
        if 'Matrix' in mode:
            packet['platform'] = 'macos' if 'MatrixMac' in mode else 'windows'
            features = ['input', 'display-pause-v1'] + (['input-v1'] if split else [])
            if 'PureLogin' not in mode:
                features.extend(['clipboard-v1', 'files-v1', 'files-v2'])
            if 'Login' in mode:
                features.append('login-v1')
        if mode != 'rsaOld':
            packet['capabilities'] = features
        send(peer, packet)
        if mode.endswith('Rejected'):
            assert peer.recv(1) == b''
            task.result()
            return
        send(peer, dict(type='state', width=320, height=200, display=not controller,
                        adapted=False, reason='disabled'))
        channel = peer
        if split and inputs:
            channel = connect('input-v1')
            send(channel, dict(type='input_ready'))
        if not controller:
            jpeg = io.BytesIO()
            Image.new('RGB', (320, 200), 'teal').save(jpeg, 'JPEG')
            body = jpeg.getvalue()
            frame = b'V' + struct.pack('!BBIHHHHBI', 1, 3, 1, 320, 200, 57, 94, 1, len(body)) + body
            peer.sendall(struct.pack('!I', len(frame)) + frame)
            assert event(peer) == dict(type='ack', sequence=1)
            if mode == 'staleAck':
                assert event(peer) == dict(type='ack', sequence=1)
        if mode.endswith('Restart'):
            assert event(channel) == dict(type='restart', action='request')
        if mode.endswith('Login'):
            for code in (65, 0x11e, 0x800d):
                for down in (True, False):
                    assert event(channel) == dict(type='key', code=code, down=down)
            assert event(channel) == dict(type='move_abs', x=12, y=13)
        if inputs and mode not in ('revokedLogin', 'rsaRevokedLogin'):
            assert event(channel) == dict(type='move', dx=3, dy=4)
        # A marker behind both queues catches a duplicate or wrong-lane request.
        for sock in (peer,) if peer == channel else (peer, channel):
            send(sock, dict(type='ping'))
            assert receive(sock) == (b'J', dict(type='pong'))
        connections.close()
        task.result()


def test_android_unattended_session_ui():
    activity = (SOURCE/'control/OfficeActivity.java').read_text(encoding='utf8')
    assert '重启 Windows' in activity and '未保存' in activity and '30 秒' in activity
    assert activity.count('.requestRestart()') == 1
    assert 'WindowsLoginControls' in activity and 'FLAG_SECURE' in activity
    login = (SOURCE/'control/WindowsLoginControls.java').read_text(encoding='utf8')
    assert 'Windows 登录' in login and 'DesktopKeyboard' in login
    for name in ('EditText', 'ClipboardManager', 'SpeechPanel', 'LiveIme', 'sendUtf8Text', 'Log.'):
        assert name not in login
    workspace = (SOURCE/'control/HandyWorkspace.java').read_text(encoding='utf8')
    assert '直连 Handy 桌面' in workspace
    assert 'savedDesktop' in (SOURCE/'PcView.java').read_text(encoding='utf8')


def test_saved_desktop_offline_route(tmp_path):
    """No Sunshine heartbeat, saved certificate only. Never dial a replaced entry."""
    helper = (SOURCE/'utils/ServerHelper.java').read_text(encoding='utf8')
    methods = helper[helper.index('public static String savedDesktopAddress'):
                     helper.index('public static void startDisplayOnly')]
    launcher = helper[helper.index('private static void openOffice'):helper.index('public static void doStartVideo')]
    assert 'EXTRA_SERVER_CERT, computer.serverCert.getEncoded()' in launcher
    assert 'EXTRA_HOST, host' in launcher
    for name in ('saved', 'replacement'):
        host(tmp_path, name)
    fixture = tmp_path/'SavedRoute.java'
    fixture.write_text('''
package com.limelight.nvstream.http;
import java.nio.file.*;
import java.security.cert.*;
class NvHTTP {static final int DEFAULT_HTTP_PORT=47989;}
class PairingManager {enum PairState {NOT_PAIRED,PAIRED,PIN_WRONG,FAILED,ALREADY_IN_PROGRESS}}
public class SavedRoute {
    static class Activity {}
    static class Toast {
        static final int LENGTH_SHORT=0;
        static Toast makeText(Activity a,String text,int length) {return new Toast();}
        void show() {}
    }
    static String launched;
    static void openOffice(Activity a,ComputerDetails record,String host,boolean control,boolean view,boolean text) {
        if(control||view||text||record.serverCert==null||launched!=null)throw new AssertionError();
        launched=host;
    }
''' + methods + '''
    static X509Certificate pin(String file) throws Exception {
        try(var stream=Files.newInputStream(Path.of(file))) {
            return (X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(stream);
        }
    }
    static void tryRoute(ComputerDetails before,ComputerDetails now,String expected) {
        launched=null;
        startSavedDesktop(new Activity(),before,now);
        if(!java.util.Objects.equals(expected,launched))throw new AssertionError();
    }
    public static void main(String[] args) throws Exception {
        ComputerDetails saved=new ComputerDetails();
        saved.uuid="fixture";
        saved.serverCert=pin(args[0]);
        tryRoute(saved,saved,null);
        saved.manualAddress=new ComputerDetails.AddressTuple("192.0.2.1",47989);
        ComputerDetails current=new ComputerDetails(saved);
        tryRoute(saved,current,"192.0.2.1");
        current.state=ComputerDetails.State.OFFLINE;
        current.pairState=PairingManager.PairState.PAIRED;
        tryRoute(saved,current,"192.0.2.1");
        current.state=ComputerDetails.State.ONLINE;
        tryRoute(saved,current,null);
        current.state=ComputerDetails.State.OFFLINE;
        current.pairState=PairingManager.PairState.NOT_PAIRED;
        tryRoute(saved,current,null);
        current.pairState=PairingManager.PairState.PAIRED;
        current.activeAddress=new ComputerDetails.AddressTuple("192.0.2.2",47989);
        tryRoute(saved,current,null);
        current.activeAddress=null;
        current.uuid="other";
        tryRoute(saved,current,null);
        current.uuid=saved.uuid;
        current.serverCert=pin(args[1]);
        tryRoute(saved,current,null);
        current.serverCert=null;
        tryRoute(saved,current,null);
        tryRoute(current,saved,null);
        tryRoute(null,saved,null);
        tryRoute(saved,null,null);
    }
}''', encoding='utf8')
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-d', tmp_path,
                    SOURCE/'nvstream/http/ComputerDetails.java', fixture], check=True, timeout=30)
    subprocess.run([JDK/'java.exe', '-cp', tmp_path, 'com.limelight.nvstream.http.SavedRoute',
                    tmp_path/'saved.der', tmp_path/'replacement.der'], check=True, timeout=12)
