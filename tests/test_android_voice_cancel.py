"""Exercise the real capture loop with an inert driver. No Android device or audio hardware."""
from pathlib import Path
import shutil
import subprocess

import pytest


JDK = Path("C:/Program Files/Java/jdk-21/bin")
PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "android/app/src/main/java/com/limelight/control/OfflineVoice.java"


@pytest.fixture(scope="module")
def voice_classes(tmp_path_factory):
    java = str(JDK / "java.exe") if (JDK / "java.exe").exists() else shutil.which("java")
    javac = str(JDK / "javac.exe") if (JDK / "javac.exe").exists() else shutil.which("javac")
    if not java or not javac:
        pytest.skip("needs a JDK")
    classes = tmp_path_factory.mktemp("voice-jvm")
    stubs = {
        "android.Manifest": 'public class Manifest { public static class permission {'
                            'public static String RECORD_AUDIO="mock"; }}',
        "android.annotation.SuppressLint": 'public @interface SuppressLint { String value(); }',
        "android.content.Context": '''public class Context {
            public Context getApplicationContext() { return this; }
            public int checkCallingOrSelfPermission(String value) { return 0; }
            public java.io.File getNoBackupFilesDir() { return null; }
        }''',
        "android.content.pm.PackageManager": 'public class PackageManager {public static int PERMISSION_GRANTED=0;}',
        "android.media.AudioFormat": 'public class AudioFormat {public static int CHANNEL_IN_MONO=1,ENCODING_PCM_16BIT=16;}',
        "android.media.MediaRecorder": '''public class MediaRecorder {
            public static class AudioSource {public static int VOICE_RECOGNITION=0;}
        }''',
        "android.os.SystemClock": '''public class SystemClock {
            public static long elapsedRealtime() {return System.nanoTime()/1000000;}
        }''',
        "android.os.Looper": 'public class Looper {public static Looper getMainLooper() {return new Looper();}}',
        "android.os.Handler": '''public class Handler {
            public Handler(Looper loop) {}
            public void post(Runnable action) { action.run(); }
            public void removeCallbacksAndMessages(Object token) {}
        }''',
        "android.media.AudioRecord": '''
            import java.util.concurrent.*;
            import java.util.concurrent.atomic.AtomicInteger;
            public class AudioRecord {
                public static int STATE_INITIALIZED=1, RECORDSTATE_RECORDING=3;
                public static CountDownLatch blocked=new CountDownLatch(1), wake=new CountDownLatch(1),
                        released=new CountDownLatch(1);
                public static AtomicInteger stops=new AtomicInteger(), closes=new AtomicInteger();
                public static volatile boolean active;
                public static volatile Thread stopper, reader;
                public static volatile short[] recorded;
                public AudioRecord(int a,int b,int c,int d,int e) {}
                public static int getMinBufferSize(int a,int b,int c) {return 4096;}
                public int getState() {return STATE_INITIALIZED;}
                public int getRecordingState() {return active?RECORDSTATE_RECORDING:0;}
                public void startRecording() {active=true;}
                public int read(short[] pcm,int offset,int count) {
                    reader=Thread.currentThread();
                    recorded=pcm;
                    if (offset<3840) {
                        pcm[offset]=400;
                        return count;
                    }
                    blocked.countDown();
                    try {wake.await(35,TimeUnit.SECONDS);}
                    catch (InterruptedException ignored) {}
                    if (Boolean.getBoolean("driverThrows")) throw new IllegalStateException();
                    return -3;
                }
                public void stop() {
                    stopper=Thread.currentThread();
                    stops.incrementAndGet();
                    active=false;
                    wake.countDown();
                }
                public void release() {closes.incrementAndGet();released.countDown();}
            }''',
        "com.limelight.control.WhisperPack": '''class WhisperPack {
            static final class InvalidModel extends IllegalStateException {}
            static boolean present = true;
            static boolean installed(java.io.File root) {return present;}
        }''',
        "com.limelight.control.WhisperModel": '''import java.util.concurrent.*;
        class WhisperModel {
            static final boolean AVAILABLE=true;
            static volatile int calls;
            static volatile boolean interrupted;
            static volatile float[] decoded;
            static final CountDownLatch decoding=new CountDownLatch(1), complete=new CountDownLatch(1);
            static String decode(android.content.Context context,float[] data) {
                if (data.length!=3840 || android.media.AudioRecord.active) throw new AssertionError();
                decoded=data;
                calls++;
                decoding.countDown();
                try {
                    if (!complete.await(3,TimeUnit.SECONDS)) throw new AssertionError("decode never resumed");
                } catch (InterruptedException error) {
                    interrupted=true;
                    // A native call may ignore the interrupt and return a result later.
                    if (Boolean.getBoolean("inNative")) {
                        try {complete.await(3,TimeUnit.SECONDS);}
                        catch(InterruptedException ignored) {}
                    }
                }
                return "synthetic";
            }
        }''',
        "com.limelight.control.VoiceProbe": '''
            import android.media.AudioRecord;
            import java.util.concurrent.*;
            public class VoiceProbe implements OfflineVoice.Listener {
                final CountDownLatch callback=new CountDownLatch(1);
                volatile String result;
                public void onReady() {}
                public void onResult(String text) {result=text;callback.countDown();}
                public void onError(String error) {result=error;callback.countDown();}
                public static void main(String[] args)throws Exception {
                    VoiceProbe probe=new VoiceProbe();
                    if(args[0].equals("noPack")) {
                        WhisperPack.present=false;
                        android.content.Context app = new android.content.Context();
                        if (OfflineVoice.available(app)) throw new AssertionError("no model");
                        OfflineVoice.start(app,probe);
                        if (probe.result==null || !probe.result.contains("离线语音包") ||
                                AudioRecord.reader!=null || AudioRecord.active || WhisperModel.calls!=0)
                            throw new AssertionError("capture before import");
                        return;
                    }
                    boolean cancel=args[0].equals("cancel"), timeout=args[0].equals("timeout");
                    boolean late=args[0].equals("cancelDuringDecode") || args[0].equals("cancelDuringVerify");
                    if (!late) WhisperModel.complete.countDown();
                    long start=System.nanoTime();
                    OfflineVoice voice=OfflineVoice.start(new android.content.Context(),probe);
                    if (!AudioRecord.blocked.await(2,TimeUnit.SECONDS)) throw new AssertionError("mock did not start");
                    if (cancel) {voice.cancel();voice.cancel();}
                    else if (!timeout) {voice.stop();voice.stop();}
                    if (!AudioRecord.released.await(timeout?28:2,TimeUnit.SECONDS))
                        throw new AssertionError("capture still owns the microphone while read is blocked");
                    if (timeout && System.nanoTime()-start<TimeUnit.SECONDS.toNanos(24))
                        throw new AssertionError("recording ended before the limit");
                    if (AudioRecord.active || AudioRecord.stopper==Thread.currentThread() ||
                            AudioRecord.stops.get()!=1 || AudioRecord.closes.get()!=1)
                        throw new AssertionError("release must occur once, off the UI thread");
                    if (late) {
                        if (!WhisperModel.decoding.await(2,TimeUnit.SECONDS))
                            throw new AssertionError("decode did not begin");
                        voice.cancel();
                        if (!Boolean.getBoolean("inNative")) {
                            AudioRecord.reader.join(1000);
                            if (!WhisperModel.interrupted) throw new AssertionError("verification still running");
                        }
                        WhisperModel.complete.countDown();
                    }
                    AudioRecord.reader.join(2000);
                    if (AudioRecord.reader.isAlive()) throw new AssertionError("capture worker still running");
                    for (short v:AudioRecord.recorded) if (v!=0) throw new AssertionError("PCM not erased");
                    if (WhisperModel.decoded!=null)
                        for (float v:WhisperModel.decoded) if (v!=0) throw new AssertionError("samples not erased");
                    if (cancel||late) {
                        if (probe.callback.getCount()!=1 || WhisperModel.calls!=(late?1:0))
                            throw new AssertionError("cancelled speech was delivered or unexpectedly decoded");
                    } else if (probe.callback.getCount()!=0 || !"synthetic".equals(probe.result)
                            || WhisperModel.calls!=1) {
                        throw new AssertionError("stop must recognize buffered samples exactly once");
                    }
                }
            }''',
    }
    sources = []
    for name, body in stubs.items():
        package, _, short = name.rpartition(".")
        path = classes / (short + ".java")
        path.write_text(f"package {package};\n{body}", encoding="utf8")
        sources.append(path)
    subprocess.run([javac, "-encoding", "UTF-8", "--release", "17", "-d", classes,
                    *sources, SOURCE], check=True, timeout=30)
    return java, classes


@pytest.mark.parametrize("mode,throws", [
    ("noPack", False),
    ("cancel", False), ("cancel", True), ("cancelDuringDecode", False), ("cancelDuringVerify", False),
    ("stop", False), ("stop", True), ("timeout", False),
])
def test_stalled_voice_driver(voice_classes, mode, throws):
    java, classes = voice_classes
    subprocess.run([java, f"-DdriverThrows={str(throws).lower()}",
                    f"-DinNative={str(mode == 'cancelDuringDecode').lower()}", "-cp", classes,
                    "com.limelight.control.VoiceProbe", mode], check=True, timeout=38)
