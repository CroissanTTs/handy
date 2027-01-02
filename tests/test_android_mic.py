"""Real Android PC channel and synthetic TLS hosts, with no recording APIs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import socket
import struct
import subprocess

from PIL import Image
import pytest

from tests.test_android_pc import java, JDK, host
from tests.test_android_unattended import event
from tests.test_office_server import b64, receive, send
from windows import pc_pairing


@pytest.fixture(scope='module')
def microphone(java, tmp_path_factory):
    out = tmp_path_factory.mktemp('mic')
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-cp', java, '-d', out,
                    'tests/java/OfficeMicTest.java'], check=True, timeout=30)
    return [JDK/'java.exe', '-cp', str(out)+os.pathsep+java, 'com.limelight.control.OfficeMicTest']


def test_android_vectors(microphone, tmp_path):
    rows = []
    for name in ('mic-opus-v1', 'mic-opus-windows-v1'):
        doc = json.loads(Path('docs/protocol', name+'.json').read_bytes())
        for key, prefix in [('packets', ''), ('reject', 'bad')]:
            for item in doc[key]:
                for field in ('m_base64', 'r_base64'):
                    if field in item:
                        rows.append(f"{prefix}{field[0].upper()} {item[field]} {item.get('sequence', 0)}")
    (tmp_path/'vectors').write_text('\n'.join(rows), encoding='utf8')
    subprocess.run(microphone+[tmp_path], timeout=10, check=True)


@pytest.mark.parametrize('mode', ['mute', 'pause', 'forget', 'guest', 'old', 'legacy', 'hidden', 'view',
                                   'login', 'noInput', 'nonce', 'badReady', 'downgrade', 'receipt', 'disconnect'])
def test_android_bound_mic(microphone, tmp_path, mode):
    tls, fingerprint = host(tmp_path, 'host')
    split = mode != 'legacy'
    if split:
        tls.set_alpn_protocols(['handy-pc-v4'])
    with socket.socket() as server, ThreadPoolExecutor(1) as pool, ExitStack() as sockets:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(8)
        task = pool.submit(subprocess.run, microphone+[tmp_path, str(server.getsockname()[1]), mode],
                           timeout=24, check=True)

        def hello():
            raw, _ = server.accept()
            raw.settimeout(7)
            sock = sockets.enter_context(tls.wrap_socket(raw, server_side=True))
            nonce = b64(os.urandom(32))
            send(sock, dict(type='hello', host=fingerprint, nonce=nonce))
            return sock, nonce

        desktop, parent = hello()
        auth = event(desktop)
        identity = pc_pairing.verify(auth, fingerprint, parent)
        assert auth['codec'] == ('adaptive-v4' if split else 'adaptive-v3')
        assert event(desktop)['display']
        features = ['input'] + (['input-v1'] if mode != 'noInput' else [])
        if mode != 'old':
            features.append('mic-opus-v1')
        if mode == 'login':
            features.append('login-v1')
        send(desktop, dict(type='ready', width=320, height=200, tile=64, fps_limit=60, codec=auth['codec'],
                           platform='windows' if mode == 'login' else 'macos', capabilities=features))
        send(desktop, dict(type='state', width=320, height=200, display=True, adapted=False, reason='disabled'))
        control = desktop
        if split and mode not in ('view', 'noInput'):
            control, challenge = hello()
            proof = event(control)
            assert proof['codec'] == 'input-v1' and proof['session'] == parent
            assert pc_pairing.verify(proof, fingerprint, challenge) == identity
            send(control, dict(type='input_ready'))
        image = io.BytesIO()
        Image.new('RGB', (320, 200), 'teal').save(image, 'JPEG')
        body = image.getvalue()
        frame = b'V' + struct.pack('!BBIHHHHBI', 1, 3, 1, 320, 200, 57, 94, 1, len(body)) + body
        desktop.sendall(struct.pack('!I', len(frame)) + frame)
        assert event(desktop) == dict(type='ack', sequence=1)
        if mode not in ('view', 'guest', 'old', 'legacy', 'hidden', 'noInput', 'login'):
            if mode == 'downgrade':
                tls.set_alpn_protocols(['handy-pc-tiles-v1'])
            if mode == 'nonce':
                raw, _ = server.accept()
                raw.settimeout(7)
                mic = sockets.enter_context(tls.wrap_socket(raw, server_side=True))
                send(mic, dict(type='hello', host=fingerprint, nonce=parent))
            else:
                mic, challenge = hello()
            if mode not in ('nonce', 'downgrade'):
                assert mic.selected_alpn_protocol() == 'handy-pc-v4'
                proof = event(mic)
                assert proof['codec'] == pc_pairing.MICROPHONE and proof['session'] == parent
                assert pc_pairing.verify(proof, fingerprint, challenge) == identity
                if mode == 'badReady':
                    send(mic, dict(type='mic_ready', extra=True))
                else:
                    send(mic, dict(type='mic_ready'))
                    assert receive(mic) == (b'M', bytes(4) + b'\xf8\xff\xfe')
                    if mode == 'receipt':
                        mic.sendall(b'\0\0\0\5R\0\0\0\1')
                    if mode == 'disconnect':
                        mic.close()
            if mode != 'disconnect':
                assert not mic.recv(1)
        if mode not in ('view', 'noInput'):
            assert event(control) == dict(type='move', dx=3, dy=4)
        for lane in {desktop, control}:
            send(lane, {'type': 'ping'})
            assert receive(lane) == (b'J', {'type': 'pong'})
        sockets.close()
        task.result()


def test_android_encoder_contract(tmp_path):
    """Simulate delayed MediaCodec, format changes, offset and config. No Android hardware."""
    sources = {
        "TargetApi": "package android.annotation; public @interface TargetApi {int value();}",
        "AudioFormat": """package android.media; public class AudioFormat {
            public static final int ENCODING_PCM_16BIT=2;
        }""",
        "MediaFormat": """package android.media; public class MediaFormat {
            public static final String MIMETYPE_AUDIO_OPUS="audio/opus",KEY_BIT_RATE="rate",
                KEY_PCM_ENCODING="pcm", KEY_MAX_INPUT_SIZE="size";
            public static MediaFormat createAudioFormat(String type,int rate,int channels){
                if(!type.equals("audio/opus")||rate!=48000||channels!=1)throw new AssertionError();
                return new MediaFormat();
            }
            public void setInteger(String key,int x) {
                if((key.equals("size")&&x!=1920)||(key.equals("rate")&&x!=28000)||(key.equals("pcm")&&x!=2))
                    throw new AssertionError();
            }
        }""",
        "MediaCodec": """package android.media; import java.nio.*; public class MediaCodec {
            public static final int BUFFER_FLAG_CODEC_CONFIG=2,BUFFER_FLAG_END_OF_STREAM=4, CONFIGURE_FLAG_ENCODE=1,
                INFO_OUTPUT_FORMAT_CHANGED=-2,INFO_OUTPUT_BUFFERS_CHANGED=-3,INFO_TRY_AGAIN_LATER=-1;
            public static class BufferInfo { public int size,flags,offset; public long presentationTimeUs;}
            public static int mode,released,completed;
            private int sent,got,stage;
            private ByteBuffer input=ByteBuffer.allocateDirect(1920);
            public static MediaCodec createEncoderByType(String s){return new MediaCodec();}
            public void configure(MediaFormat f,Object a,Object b,int flags){if(flags!=1)throw new AssertionError();}
            public void start(){if(mode==5)throw new IllegalStateException();}
            public void stop(){}
            public void release(){released++;}
            public int dequeueInputBuffer(long timeout){return mode==6?-1:0;}
            public ByteBuffer getInputBuffer(int i){return input;}
            public void queueInputBuffer(int i,int offset,int size,long pts,int flags){
                if(offset!=0||size!=1920||pts!=20000L*sent||flags!=0||input.get(0)!=1||input.get(1)!=2)
                    throw new AssertionError();
                sent++;
            }
            public int dequeueOutputBuffer(BufferInfo info,long timeout){
                if(stage++==0)return INFO_OUTPUT_FORMAT_CHANGED;
                info.offset=3; info.size=3;
                if(stage==2){info.flags=BUFFER_FLAG_CODEC_CONFIG;return 0;}
                if(got+1>=sent||mode==4)return INFO_TRY_AGAIN_LATER;
                got++; info.flags=mode==7?BUFFER_FLAG_END_OF_STREAM:0;
                if(mode==1)info.size=513;
                if(mode==2)info.offset=6;
                return 1;
            }
            public ByteBuffer getOutputBuffer(int i){
                return ByteBuffer.wrap(new byte[]{0,0,0,(byte)(mode==3?0xfc:0xf8),-1,-2});
            }
            public void releaseOutputBuffer(int i,boolean render){completed++;}
        }""",
        "OpusCheck": """package com.limelight.control;
        import android.media.MediaCodec;
        import java.util.*;
        public class OpusCheck {
            public static void main(String[] args)throws Exception{
                for(int m=0;m<8;m++){
                    MediaCodec.mode=m; MediaCodec.completed=0;
                    List<byte[]> refs=new ArrayList<>();
                    short[] frame=new short[960];frame[0]=513;
                    boolean bad=false;
                    try(OfficeOpus codec=new OfficeOpus()){
                        for(int i=0;i<10;i++)codec.write(frame,100+i,(n,opus,t)->{
                            if(n!=refs.size()||t!=100+n||!Arrays.equals(opus,new byte[]{-8,-1,-2}))
                                throw new AssertionError();
                            refs.add(opus);
                        });
                    } catch(java.io.IOException|IllegalStateException expected) {bad=true;}
                    if((m==0)==bad||MediaCodec.released!=m+1)throw new AssertionError("mode "+m);
                    if(m==0&&(refs.size()!=9||MediaCodec.completed!=10))throw new AssertionError();
                    for(byte[] ref:refs)if(!Arrays.equals(ref,new byte[3]))throw new AssertionError();
                }
            }
        }""",
    }
    files = []
    for name, text in sources.items():
        path = tmp_path/(name+'.java')
        path.write_text(text, encoding='utf8')
        files.append(path)
    root = Path('android/app/src/main/java/com/limelight/control')
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '--release', '8', '-d', tmp_path,
                    root/'OfficeMicWire.java', root/'OfficeOpus.java', *files], check=True, timeout=30)
    subprocess.run([JDK/'java.exe', '-cp', tmp_path, 'com.limelight.control.OpusCheck'], check=True, timeout=8)


def test_android_mic_user_visible_lifetime():
    root = Path('android/app/src/main/java/com/limelight/control')
    page, controls, speech, tablet, compact, mic, capture = [
        (root/(f+'.java')).read_text(encoding='utf8')
        for f in ('OfficeActivity', 'ControlPanel', 'SpeechPanel', 'TabletSessionTools', 'OfficeCompactTools',
                  'OfficeMicrophone', 'OfficeAudioCapture')
    ]
    assert 'microphoneAction(' in tablet and 'microphoneAction(' in compact and 'microphoneAction(' in controls
    assert 'microphoneAction(' in page and 'host.microphoneAction()' in speech
    assert 'microphone.detach()' in page.split('void releaseSession()', 1)[1][:200]
    assert 'stop();' in mic.split('void detach()', 1)[1][:70]
    for call in ('void onPause()', 'if(!hasFocus)', 'void controlsReady('):
        assert 'microphone.stop()' in page.split(call, 1)[1][:380], call
    assert 'reserveRemoteMic()' in speech and 'SpeechPanel.reserveRemoteMic()' in mic
    assert 'SpeechPanel.freeRemoteMic()' in mic and 'hasWindowFocus()' in mic
    for label in ('开启麦克风', '重试麦克风', '静音', '取消', '请再次点'):
        assert label in mic
    result = mic.split('boolean permissionResult(', 1)[1].split('\n    }', 1)[0]
    assert 'openMicrophone(' not in result and '.start(' not in result
    assert 'isKeyguardLocked()' in capture and 'isInteractive()' in capture
    assert 'getRoutedDevice()' in capture and 'isClientSilenced()' in capture
    assert 'input.release()' in capture and 'AudioRecord.READ_NON_BLOCKING' in capture
    assert 'Arrays.fill(frame' in capture and 'getTimestamp(' in capture
    for forbidden in ('java.io.File', 'android.util.Log', 'AudioTrack', 'MediaPlayer', 'setMode('):
        assert forbidden not in capture
