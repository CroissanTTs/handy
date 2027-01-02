"""Offline JVM checks. No Gradle, ADB, microphone, sockets or real credentials."""
import os
from pathlib import Path
import shutil
import subprocess
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "android/app/src/main/java/com/limelight/control"
JAVA = ROOT / "tests/java"


def tool(name):
    binary = Path(os.environ.get("JAVA_HOME", "C:/Program Files/Java/jdk-21")) / "bin" / (name + ".exe")
    if binary.is_file():
        return str(binary)
    executable = shutil.which(name)
    if executable is None:
        pytest.skip("Requires JDK 17 or newer")
    return executable


def compile_java(out, sources, jars=()):
    cp = os.pathsep.join(map(str, [out, *jars]))
    subprocess.run([tool("javac"), "-encoding", "UTF-8", "--release", "17", "-proc:none",
                    "-classpath", cp, "-d", out, *sources], check=True, timeout=60)
    return cp


def run_java(cp, main, *args):
    subprocess.run([tool("java"), "-ea", "-cp", cp, "com.limelight.control." + main, *args],
                   check=True, timeout=15)


def test_speech_core(tmp_path):
    cp = compile_java(tmp_path, [SRC / (name + ".java") for name in
                                ("PanelInput", "Macro", "SpeechSession", "SpeechService")]
                      + [JAVA / "SpeechCoreTest.java"])
    run_java(cp, "SpeechCoreTest")


def android_sdk():
    sdk = Path(os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT") or ".")
    if not (sdk / "platforms").is_dir():
        pytest.skip("Install local Android SDK to run the Android adapter checks")
    return sdk


def libraries(out):
    cache = Path(os.getenv("GRADLE_USER_HOME") or Path.home() / ".gradle") / "caches/modules-2/files-2.1"

    def library(pattern):
        files = sorted(cache.glob(pattern))
        if not files:
            pytest.skip(f"Offline dependency unavailable: {pattern}")
        return files[-1]

    android = library("com.squareup.okhttp3/okhttp-android/5.5.0/*/*.aar")
    okhttp = out / "okhttp.jar"
    with zipfile.ZipFile(android) as archive:
        okhttp.write_bytes(archive.read("classes.jar"))
    return [okhttp, library("com.squareup.okio/okio-jvm/*/*/okio-jvm-*.jar"),
            library("org.jetbrains.kotlin/kotlin-stdlib/*/*/kotlin-stdlib-[0-9]*.jar")]


def stub(tmp_path, package, name, body):
    path = tmp_path / (name + ".java")
    path.write_text("package " + package + ";\n" + body, encoding="utf8")
    return path


@pytest.fixture(scope="module")
def service_classes(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("mock-speech-services")
    # Read the locally installed SDK's real JSON implementation. The platform's
    # android.jar only provides throw-on-use stubs. No emulator, URL calls or downloads.
    readers = sorted((android_sdk() / "sources").glob("android-*/android/util/JsonReader.java"))
    if not readers:
        pytest.skip("Android SDK Sources required for JsonReader runtime test")
    android = readers[-1].parent
    sources = [android / (name + ".java") for name in
               ("JsonReader", "JsonScope", "JsonToken", "MalformedJsonException")]
    sources += [stub(tmp_path, "android.ravenwood.annotation", "RavenwoodKeepWholeClass",
                     "public @interface RavenwoodKeepWholeClass {}"),
                stub(tmp_path, "android.util", "Log",
                     "public class Log {public static boolean isLoggable(String name,int level){return false;}}"),
                stub(tmp_path, "android.os", "Build",
                     "public class Build {public static class VERSION {public static int SDK_INT=30;}}"),
                stub(tmp_path, "android.os", "StrictMode",
                     "public class StrictMode {public static void noteSlowCall(String msg){}}"),
                stub(tmp_path, "android.net.http", "X509TrustManagerExtensions",
                     "public class X509TrustManagerExtensions {"
                     "public X509TrustManagerExtensions(javax.net.ssl.X509TrustManager t){"
                     "throw new IllegalArgumentException(\"not Android\");}}"),
                stub(tmp_path, "com.android.internal.util", "StringPool",
                     "public class StringPool {public String get(char[] c,int p,int n){return new String(c,p,n);}}")]
    sources += [SRC / (name + ".java") for name in
                ("Macro", "PanelInput", "OfficeAuth", "SpeechService", "SpeechSession", "SpeechCapture",
                 "SpeechStream", "SpeechHttp", "SpeechRealtime")]
    sdk_jar = sorted((android_sdk() / "platforms").glob("android-*/android.jar"))[-1]
    return compile_java(tmp_path, sources + [JAVA / "SpeechCloudTest.java", JAVA / "SpeechRealtimeTest.java"],
                        libraries(tmp_path) + [sdk_jar])


def test_speech_http_offline(service_classes):
    run_java(service_classes, "SpeechCloudTest")


def test_speech_realtime_offline(service_classes):
    run_java(service_classes, "SpeechRealtimeTest")


def test_speech_vault_offline(tmp_path):
    # The fake only implements the AtomicFile calls we exercise. Device key
    # generation and AndroidKeyStore are not invoked in this JVM.
    fake = stub(tmp_path, "android.util", "AtomicFile", """
        import java.io.*;
        import java.nio.file.*;
        public class AtomicFile {
            public static boolean fail;
            final File file, staging;
            public AtomicFile(File file) {this.file=file; staging=new File(file+".new");}
            public FileInputStream openRead() throws IOException {return new FileInputStream(file);}
            public FileOutputStream startWrite() throws IOException {return new FileOutputStream(staging);}
            public void finishWrite(FileOutputStream out) {
                try {
                    out.close();
                    if(!fail)Files.move(staging.toPath(),file.toPath(),StandardCopyOption.REPLACE_EXISTING);
                } catch(IOException error){throw new AssertionError(error);}
            }
            public void failWrite(FileOutputStream out) {
                try{out.close();}catch(IOException ignored){}
                staging.delete();
            }
            public void delete(){file.delete();staging.delete();}
        }""")
    sdk = android_sdk() / "platforms/android-37.0/android.jar"
    if not sdk.is_file():
        pytest.skip("requires local Android SDK 37")
    cp = compile_java(tmp_path, [fake, SRC/"SpeechVault.java", SRC/"SpeechService.java",
                                JAVA/"SpeechVaultTest.java"], [sdk])
    run_java(cp, "SpeechVaultTest", tmp_path)


def test_speech_android_compile(tmp_path):
    sdk = android_sdk() / "platforms/android-37.0/android.jar"
    if not sdk.exists():
        pytest.skip("Requires Android SDK 37")
    model = stub(tmp_path, "com.limelight.control", "WhisperModel", """
        import android.content.Context;
        public final class WhisperModel {
            static final boolean AVAILABLE = false;
            static String decode(Context c,float[] audio) {throw new AssertionError();}
        }""")
    sources = [SRC / (name + ".java") for name in
               ("Macro", "PanelInput", "OfficeAuth", "WhisperPack", "WhisperVocabulary", "OfflineVoice",
                "BatchEditor", "MobileClipboardContent")]
    compile_java(tmp_path, sources + [model, SRC.parent / "ui/HandyUi.java", *SRC.glob("Speech*.java")],
                 libraries(tmp_path) + [sdk])


def mock_sources(out, mocks):
    return [stub(out, *name.rsplit(".", 1), content) for name, content in mocks.items()]


# Only the inert JVM controls need color tokens. The SDK test compiles HandyUi itself.
MOCK_THEME = """public final class HandyUi {
    public final int base=1, ink=2, accent=3, tint=4, red=5;
}"""


def test_speech_remember_opt_in(tmp_path):
    mocks = {
        "com.limelight.ui.HandyUi": MOCK_THEME,
        "android.content.Context": """public class Context {
            public static final int MODE_PRIVATE=0;
            public SharedPreferences prefs=new SharedPreferences();
            public SharedPreferences getSharedPreferences(String name,int mode){return prefs;}
            public Context getApplicationContext(){return this;}
        }""",
        "android.os.Build": "public class Build {public static class VERSION {public static int SDK_INT=35;}}",
        "android.os.Looper": "public class Looper { public static Looper getMainLooper(){return new Looper();} }",
        "android.os.Handler": """
            import java.util.concurrent.*;
            public class Handler {
                static BlockingQueue<Runnable> jobs = new LinkedBlockingQueue<>();
                public Handler(Looper ignored){}
                public boolean post(Runnable callback){return jobs.offer(callback);}
                public static void pump() throws Exception {jobs.poll(2, TimeUnit.SECONDS).run();}
            }""",
        "android.content.SharedPreferences": """
            import java.util.*;
            public class SharedPreferences {
                public final Map<String,Object> data = new java.util.concurrent.ConcurrentHashMap<>();
                public boolean getBoolean(String key,boolean fallback) {return (Boolean)data.getOrDefault(key,fallback);}
                public synchronized Map<String,?> getAll(){return new HashMap<>(data);}
                public Editor edit(){return new Editor();}
                public class Editor {
                    boolean reset;
                    final Map<String,Object> updates = new HashMap<>();
                    public Editor clear(){reset=true;return this;}
                    public Editor putBoolean(String key,boolean v){updates.put(key,v);return this;}
                    public Editor putString(String key,String v){updates.put(key,v);return this;}
                    public void apply(){synchronized(SharedPreferences.this){if(reset)data.clear();data.putAll(updates);}}
                    public boolean commit(){apply();return true;}
                }
            }""",
        "android.text.Editable": "public interface Editable {void clear();}",
        "android.text.TextWatcher": """public interface TextWatcher {
            void beforeTextChanged(CharSequence s,int start,int count,int after);
            void onTextChanged(CharSequence s,int start,int before,int count);
            void afterTextChanged(Editable s);
        }""",
        "android.view.View": """public class View {
            public static final int VISIBLE=0,GONE=8;
            public boolean enabled=true;
            public int visibility;
            public Runnable click;
            public void setVisibility(int v){visibility=v;}
            public void setEnabled(boolean value){enabled=value;}
            public static int generateViewId(){return 1;}
            public void setId(int ignored){}
            public void setOnClickListener(java.util.function.Consumer<View> consumer){click=()->consumer.accept(this);}
        }""",
        "android.widget.LinearLayout": """public class LinearLayout extends android.view.View {
            public void addView(android.view.View view){}
        }""",
        "android.widget.RadioGroup": """public class RadioGroup extends LinearLayout {
            public RadioGroup(android.content.Context c){}
        }""",
        "android.widget.TextView": """public class TextView extends android.view.View {
            public String value="";
            public void setText(String text){value=text;}
            public void setTextColor(int color){}
        }""",
        "android.widget.EditText": """public class EditText extends TextView {
            public String hint;
            android.text.TextWatcher watcher;
            public void setHint(String value){hint=value;}
            public void setText(String text){super.setText(text); if(watcher!=null)watcher.afterTextChanged(getText());}
            public void addTextChangedListener(android.text.TextWatcher w){watcher=w;}
            public android.text.Editable getText(){return new android.text.Editable(){
                public void clear(){setText("");}
                public String toString(){return value;}
            };}
        }""",
        "android.widget.CheckBox": """public class CheckBox extends TextView {
            java.util.function.BiConsumer<CheckBox,Boolean> changed;
            boolean selected;
            public CheckBox(android.content.Context c){}
            public boolean isChecked(){return selected;}
            public void setChecked(boolean b){selected=b; if(changed!=null)changed.accept(this,b);}
            public void setOnCheckedChangeListener(java.util.function.BiConsumer<CheckBox,Boolean> c){changed=c;}
        }""",
        "android.widget.RadioButton": """public class RadioButton extends CheckBox {
            public RadioButton(android.content.Context c){super(c);}
        }""",
    }
    sources = [SRC / (name + ".java") for name in ("SpeechRemember", "SpeechSettings", "SpeechService")]
    cp = compile_java(tmp_path, mock_sources(tmp_path, mocks) + sources +
                      [JAVA / "SpeechRememberTest.java", JAVA / "SpeechSettingsTest.java"])
    run_java(cp, "SpeechRememberTest")
    run_java(cp, "SpeechSettingsTest")


def test_speech_capture_stop_and_cancel(tmp_path):
    mocks = {
        "android.Manifest": """public class Manifest {
            public static class permission { public static String RECORD_AUDIO = "mock"; } }""",
        "android.annotation.SuppressLint": "public @interface SuppressLint { String value(); }",
        "android.content.Context": """public class Context {
            public static int permission;
            public Context getApplicationContext(){return this;}
            public int checkCallingOrSelfPermission(String name){return permission;}
        }""",
        "android.content.pm.PackageManager": "public class PackageManager {public static int PERMISSION_GRANTED=0;}",
        "android.media.AudioFormat": "public class AudioFormat {public static int CHANNEL_IN_MONO=1, ENCODING_PCM_16BIT=2;}",
        "android.media.MediaRecorder": """public class MediaRecorder {
            public static class AudioSource {public static int VOICE_RECOGNITION=1;} }""",
        "android.media.AudioRecord": """
            import java.util.concurrent.*;
            public class AudioRecord {
                public static int STATE_INITIALIZED=1, RECORDSTATE_RECORDING=3;
                public static CountDownLatch blocked=new CountDownLatch(1), released=new CountDownLatch(1),
                    wake=new CountDownLatch(1);
                public static volatile boolean active;
                public static volatile short[] pcm;
                public static volatile Thread reader;
                public static volatile int stops, releases, created, rate, liveSamples;
                public AudioRecord(int source,int rate,int channel,int format,int len) {
                    if((rate!=16000&&rate!=24000)||channel!=1||format!=2)throw new AssertionError();
                    AudioRecord.rate=rate;
                    created++;
                }
                public static int getMinBufferSize(int a,int b,int c){return 4096;}
                public int getState(){return STATE_INITIALIZED;}
                public int getRecordingState(){return active?RECORDSTATE_RECORDING:0;}
                public void startRecording(){active=true;}
                public int read(short[] target,int offset,int count){
                    reader=Thread.currentThread(); pcm=target;
                    if(rate==24000) {
                        if(target.length!=2400) throw new AssertionError("live microphone buffer too large");
                        if(liveSamples<5300) {
                            int got=Math.min(Math.min(5300-liveSamples, 551),count);
                            for(int n=0;n<got;n++)target[offset+n]=(short)(liveSamples+n);
                            liveSamples+=got;
                            return got;
                        }
                    } else if(offset<3840) { target[offset]=1024; return count; }
                    blocked.countDown();
                    try { wake.await(5,TimeUnit.SECONDS); }
                    catch(InterruptedException ignored) {}
                    return -3;
                }
                public void stop(){stops++; active=false; wake.countDown();}
                public void release(){releases++; released.countDown();}
            }""",
    }
    sources = [SRC / (name + ".java") for name in ("Macro", "PanelInput", "SpeechSession", "SpeechCapture")]
    cp = compile_java(tmp_path, mock_sources(tmp_path, mocks) + sources + [JAVA / "SpeechCaptureTest.java"])
    for mode in ("stop", "cancel", "denied", "live", "live-cancel"):
        run_java(cp, "SpeechCaptureTest", mode)


def test_speech_panel_focus_and_streaming(tmp_path):
    # The real panel, speech listener and state machine run against inert controls.
    mocks = {
        "com.limelight.ui.HandyUi": MOCK_THEME,
        "android.Manifest": """public class Manifest {
            public static class permission {public static String RECORD_AUDIO = "mock";} }""",
        "android.content.pm.PackageManager": "public class PackageManager {public static int PERMISSION_GRANTED=0;}",
        "android.content.Context": "public class Context {}",
        "android.app.Activity": """public class Activity extends android.content.Context {
            public int permission;
            public int checkCallingOrSelfPermission(String name){return permission;}
            public boolean isFinishing(){return false;} public boolean isDestroyed(){return false;}
        }""",
        "android.content.Intent": """public class Intent {
            public java.util.Map<String,Object> extras=new java.util.HashMap<>();
            public Intent(String action){}
            public Intent putExtra(String key,Object data){extras.put(key,data); return this;}
        }""",
        "android.os.Looper": "public class Looper { public static Looper getMainLooper(){return new Looper();} }",
        "android.os.Build": "public class Build {public static class VERSION {public static int SDK_INT=35;}}",
        "android.os.SystemClock": "public class SystemClock {public static long elapsedRealtime(){return 500;}}",
        "android.os.Bundle": """public class Bundle {
            public String text;
            public Bundle(String value){text=value;}
            public java.util.ArrayList<String> getStringArrayList(String key){
                return new java.util.ArrayList<>(java.util.List.of(text));
            }
        }""",
        "android.os.Handler": """public class Handler {
            public static Runnable timer;
            public Handler(Looper ignored){}
            public boolean post(Runnable action){action.run(); return true;}
            public boolean postDelayed(Runnable action,long delay){timer=action;return true;}
            public void removeCallbacks(Runnable action){if(timer==action)timer=null;}
        }""",
        "android.speech.RecognitionListener": """public interface RecognitionListener {
            void onReadyForSpeech(android.os.Bundle params); void onBeginningOfSpeech();
            void onRmsChanged(float dB); void onBufferReceived(byte[] pcm); void onEndOfSpeech();
            void onPartialResults(android.os.Bundle results); void onResults(android.os.Bundle results);
            void onEvent(int event,android.os.Bundle params); void onError(int code);
        }""",
        "android.speech.RecognizerIntent": """public class RecognizerIntent {
            public static String ACTION_RECOGNIZE_SPEECH="recognize", EXTRA_LANGUAGE_MODEL="model",
                LANGUAGE_MODEL_FREE_FORM="free", EXTRA_PARTIAL_RESULTS="partial",
                EXTRA_MAX_RESULTS="max",EXTRA_PREFER_OFFLINE="offline";
        }""",
        "android.speech.SpeechRecognizer": """
            import android.content.*;
            public class SpeechRecognizer {
                public static final int ERROR_INSUFFICIENT_PERMISSIONS=1, ERROR_NO_MATCH=2,ERROR_SPEECH_TIMEOUT=3,
                    ERROR_RECOGNIZER_BUSY=4,ERROR_LANGUAGE_NOT_SUPPORTED=5,ERROR_LANGUAGE_UNAVAILABLE=6;
                public static String RESULTS_RECOGNITION="result";
                public static boolean local;
                public static int online;
                public static SpeechRecognizer last;
                public Intent requested;
                public RecognitionListener callback;
                public boolean destroyed,stopped;
                public static boolean isOnDeviceRecognitionAvailable(Context ignored){return local;}
                public static boolean isRecognitionAvailable(Context ignored){return true;}
                public static SpeechRecognizer createOnDeviceSpeechRecognizer(Context c){
                    if(!local) throw new AssertionError(); return last=new SpeechRecognizer();
                }
                public static SpeechRecognizer createSpeechRecognizer(Context c){online++;return last=new SpeechRecognizer();}
                public void setRecognitionListener(RecognitionListener listener){callback=listener;}
                public void startListening(Intent data){requested=data;callback.onReadyForSpeech(null);}
                public void stopListening(){stopped=true;}
                public void cancel(){}
                public void destroy(){destroyed=true;}
            }""",
        "android.view.View": """public class View {
            public static final int VISIBLE=0,GONE=8, IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS=8,
                 IMPORTANT_FOR_CONTENT_CAPTURE_NO_EXCLUDE_DESCENDANTS=8;
            public boolean focused=true,enabled=true;
            public android.widget.LinearLayout.LayoutParams layoutParams;
            public int visibility;
            public void setSaveEnabled(boolean value){} public void setImportantForAutofill(int v){}
            public void setImportantForContentCapture(int v){if(android.os.Build.VERSION.SDK_INT<30)throw new AssertionError();}
            public void setBackgroundColor(int v){}
            public void setPadding(int a,int b,int c,int d){} public void setVisibility(int v){visibility=v;}
            public void setEnabled(boolean v){enabled=v;} public void setAlpha(float v){}
            public boolean isAttachedToWindow(){return true;} public boolean hasWindowFocus(){return focused;}
            public void onWindowFocusChanged(boolean value){focused=value;}
            protected void onDetachedFromWindow(){}
        }""",
        "android.widget.LinearLayout": """public class LinearLayout extends android.view.View {
            public static class LayoutParams {
                public final int width, height;
                public LayoutParams(int width, int height){this.width=width;this.height=height;}
            }
            public void addView(android.view.View view, LayoutParams params){view.layoutParams=params;}
            public void addView(android.view.View view){} public void removeView(android.view.View view){}
        }""",
        "android.widget.ScrollView": """public class ScrollView extends LinearLayout {
            public ScrollView(android.app.Activity owner){} public void scrollTo(int x,int y){}
        }""",
        "android.widget.TextView": """public class TextView extends android.view.View {
            public String value="";
            public void setTextSize(int size){} public void setTextColor(int color){}
            public void setText(String text){value=text;}
        }""",
        "android.widget.Button": """public class Button extends TextView {
            public Runnable onClick;
        }""",
        "android.widget.EditText": """public class EditText extends TextView {
            public class Buffer {
                public void clear(){value="";} public String toString(){return value;}
            }
            public Buffer getText(){return new Buffer();}
            public void setSelection(int n){} public int length(){return value.length();}
            public void setError(String error){}
        }""",
    }
    sources = [SRC / (name + ".java") for name in ("Macro", "PanelInput", "SpeechSession", "SpeechService",
                                                     "SpeechPanel", "SpeechSystem")]
    cp = compile_java(tmp_path, mock_sources(tmp_path, mocks) + sources + [JAVA / "SpeechPanelTest.java"])
    run_java(cp, "SpeechPanelTest")
