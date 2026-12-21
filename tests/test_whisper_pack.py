"""Synthetic JVM-only model pack tests. No microphone, device, network or real speech data."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import warnings
import xml.etree.ElementTree as ET
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT/'android/app/src/main/java/com/limelight/control'
VOICE = ROOT/'android/app/src/voice/java/com/limelight/control'
LOCK = json.loads((ROOT/'scripts/voice.lock.json').read_text(encoding='utf8'))
MODELS = ('base-encoder.int8.onnx', 'base-decoder.int8.onnx', 'base-tokens.txt')
NAMES = MODELS + ('sherpa-onnx-LICENSE.txt', 'Whisper-LICENSE.txt',
                  'ONNXRuntime-LICENSE.txt', 'ONNXRuntime-ThirdPartyNotices.txt')
JDK = Path('C:/Program Files/Java/jdk-21/bin')
DATA = {name: (name.encode() + b'\n') * (6000 if name in MODELS else 5) for name in NAMES}


# U+6C49 and a supplementary character span multiple token IDs. A literal
# private-use character must round-trip without being mistaken for an escape.
RAW = [b' hello', b'\xe6\xb1', b'\x89', b'\xf0', b'\x9f\x99', b'\x82', b'\0',
       '\ue033'.encode(), '中文'.encode(), b'\xe4']


def vocabulary(parts):
    lines = [base64.b64encode(p) + f' {i}\n'.encode() for i, p in enumerate(parts)]
    return b''.join(lines) + f'= {len(parts)}\n'.encode()


DATA['base-tokens.txt'] = vocabulary(RAW)
ENCODED = vocabulary([p if i in (0, 8) else ''.join(chr(0xe000 + b) for b in p).encode()
                      for i, p in enumerate(RAW)])


def tool(name):
    path = JDK/(name+'.exe')
    found = str(path) if path.is_file() else shutil.which(name)
    if not found:
        pytest.skip('requires JDK 17+')
    return found


def test_whisper_pack_matches_lock_and_file_only_runtime():
    source = (MAIN/'WhisperPack.java').read_text('utf8')
    for name in NAMES:
        spec = LOCK[name]
        assert f'"{name}", {spec["size"]}, "{spec["sha256"]}"' in source
    model = (VOICE/'WhisperModel.java').read_text('utf8')
    assert 'getAssets()' not in model and 'new OfflineRecognizer(null, config)' in model
    assert 'getNoBackupFilesDir()' in model and 'WhisperPack.withVerified' in model


@pytest.fixture(scope='module')
def pack_jvm(tmp_path_factory):
    path = tmp_path_factory.mktemp('pack-jvm')
    # Exercise the unmodified install code with only the fixed sizes and digests
    # substituted in a temporary copy. The original pins are tested above.
    code = (MAIN/'WhisperPack.java').read_text('utf8')
    for name, data in DATA.items():
        spec = LOCK[name]
        code = code.replace(f'"{name}", {spec["size"]}, "{spec["sha256"]}"',
                            f'"{name}", {len(data)}, "{hashlib.sha256(data).hexdigest()}"')
    code = code.replace('826802,', f'{len(ENCODED)},').replace(
        'c99f344caec505d16c7691993d5cfee88c69c9d488fd8bb15a6421f60857d4cb', hashlib.sha256(ENCODED).hexdigest())
    (path/'WhisperPack.java').write_text(code, encoding='utf8')
    (path/'Check.java').write_text('''
package com.limelight.control;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class Check implements WhisperPack.Progress {
    int last = -1;
    int interruptAt = 101;
    public boolean cancelled() {return last >= interruptAt;}
    public void update(int percent) {
        if(percent < last || percent < 0 || percent > 100) throw new AssertionError("progress");
        last = percent;
    }
    void load(File area, File source) throws IOException {
        last = -1;
        try(InputStream stream = new FileInputStream(source)) {
            WhisperPack.install(area, stream, this);
        }
    }
    static String check(File root) {
        return WhisperPack.withVerified(root, (encoder,decoder,tokens) -> {
            for (File file: new File[]{encoder,decoder,tokens}) {
                if (!file.isAbsolute() || !file.isFile()) throw new AssertionError("path");
            }
            String[] files=encoder.getParentFile().list();
            if(files==null||files.length!=4||!tokens.getName().equals("base-tokens-utf8.txt"))
                throw new AssertionError("private vocabulary");
            return encoder.getAbsolutePath();
        });
    }
    public static void main(String[] args)throws Exception {
        File area = new File(args[0]).getCanonicalFile();
        String mode=args[1];
        File good = new File(args[2]);
        Check ui=new Check();
        if (WhisperPack.installed(area)) throw new AssertionError("not empty");
        ui.load(area,good);
        if (ui.last!=100 || !WhisperPack.installed(area)) throw new AssertionError("not installed");
        File before=new File(check(area));
        if (mode.equals("busy")) {
            Check competing = new Check() {
                public void update(int percent) {
                    super.update(percent);
                    try {WhisperPack.remove(area); throw new AssertionError("parallel change");}
                    catch(WhisperPack.Busy expected) {}
                    catch(IOException problem) {throw new AssertionError(problem);}
                }
            };
            competing.load(area,good);
            check(area);
        } else if (mode.equals("recover")) {
            File folder=before.getParentFile();
            if (!folder.renameTo(new File(folder.getParentFile(),"previous")))throw new AssertionError("move");
            if (!WhisperPack.installed(area))throw new AssertionError("lost previous");
            check(area);
            ui.load(area,good);
            if (!new File(check(area)).equals(before))throw new AssertionError("reinstall");
        } else if (mode.equals("interrupted")) {
            Check interrupted = new Check() {
                public void update(int percent) {
                    super.update(percent);
                    if(percent>=45)Thread.currentThread().interrupt();
                }
            };
            try {interrupted.load(area,good);throw new AssertionError("interrupted import committed");}
            catch(InterruptedIOException expected) {}
            if(!Thread.interrupted())throw new AssertionError("interrupted flag");
            if (!new File(check(area)).equals(before))throw new AssertionError("previous pack lost");
        } else if (mode.equals("cache")) {
            File cache=new File(before.getParentFile(),"base-tokens-utf8.txt");
            byte[] expected=Files.readAllBytes(cache.toPath());
            try(RandomAccessFile file = new RandomAccessFile(cache,"rw")){ file.write(0); }
            check(area);
            if (!Arrays.equals(Files.readAllBytes(cache.toPath()),expected))throw new AssertionError("cache digest");
            if (!cache.delete())throw new AssertionError("cache removal");
            Files.write(new File(before.getParentFile(),"base-tokens-utf8.tmp").toPath(),new byte[]{1});
            check(area);
        } else if (mode.equals("corrupt")) {
            try(RandomAccessFile file=new RandomAccessFile(before,"rw")){
                file.seek(10); file.write(0);
            }
            try {check(area);throw new AssertionError("corruption accepted");}
            catch(WhisperPack.InvalidModel expected) {}
            ui.load(area,good);
            check(area);
        } else if (mode.equals("ok")) {
            ui.load(area,good);
            check(area);
        } else {
            if(mode.startsWith("stop"))ui.interruptAt=Integer.parseInt(mode.substring(4));
            try {ui.load(area,new File(args[3]));throw new AssertionError("accepted "+mode);}
            catch(IOException expected) {}
            if (!new File(check(area)).equals(before))throw new AssertionError("previous pack lost");
        }
        try(java.util.stream.Stream<Path> files=Files.walk(area.toPath())){
            if(files.filter(Files::isRegularFile).count()!=4)throw new AssertionError("leftover file");
        }
        WhisperPack.remove(area);
        if(WhisperPack.installed(area))throw new AssertionError("remove");
        try(java.util.stream.Stream<Path> files=Files.walk(area.toPath())){
            if(files.anyMatch(Files::isRegularFile))throw new AssertionError("remove left data");
        }
    }
}''', encoding='utf8')
    subprocess.run([tool('javac'), '--release', '8', '-encoding', 'UTF-8', '-d', path,
                    path/'WhisperPack.java', MAIN/'WhisperVocabulary.java', path/'Check.java'], check=True, timeout=30)
    return path


def archive(mode):
    chunks = list(DATA.items())
    if mode == 'notice':
        chunks[-1] = (chunks[-1][0], b'x'*len(chunks[-1][1]))
    elif mode == 'model':
        chunks[0] = (chunks[0][0], b'x'*len(chunks[0][1]))
    elif mode == 'path':
        chunks[0] = ('../outside', b'x')
    elif mode == 'duplicate':
        chunks[1] = chunks[0]
    elif mode == 'extra':
        chunks.append(('extra.txt', b'x'))
    elif mode == 'missing':
        chunks.pop()
    elif mode == 'expansion':
        chunks[0] = (chunks[0][0], b'x'*3000000)
    stream = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as out:
        warnings.simplefilter('ignore', UserWarning)
        for name, data in chunks:
            out.writestr(name, data)
    raw = stream.getvalue()
    if mode == 'truncated':
        raw = raw[:-2]
    if mode == 'oversize':
        raw += bytes(4*1024*1024)
    return raw


@pytest.mark.parametrize('mode', ['ok','busy','recover','interrupted','cache','corrupt','notice','model','path','duplicate','extra','missing',
                                  'expansion','truncated','oversize','stop0','stop45','stop90','stop99'])
def test_pack_preserves_previous_and_cleans_up(pack_jvm, tmp_path, mode):
    area = tmp_path/'sandbox'
    area.mkdir()
    good, other = tmp_path/'good.zip', tmp_path/'other.zip'
    good.write_bytes(archive('ok'))
    other.write_bytes(archive(mode))
    subprocess.run([tool('java'), '-cp', pack_jvm, 'com.limelight.control.Check', area, mode, good, other],
                   check=True, timeout=12)
    assert not (tmp_path/'outside').exists()


def test_decoder_loads_verified_private_files_and_releases_resources(tmp_path, pack_jvm):
    """Real production Java decode flow with a synthetic SDK and recognizer sink."""
    area, archive_file = tmp_path/'private', tmp_path/'pack.zip'
    area.mkdir()
    archive_file.write_bytes(archive('ok'))
    classes = {
        'android.content.Context': '''public class Context {
            private final java.io.File base;
            public Context(java.io.File base){this.base=base;}
            public java.io.File getNoBackupFilesDir(){return base;}
        }''',
        'OfflineWhisperModelConfig': '''public class OfflineWhisperModelConfig {
            String encoder, decoder;
            public void setEncoder(String s){encoder=s;}
            public void setDecoder(String s){decoder=s;}
            public void setLanguage(String s){}
            public void setTask(String s){}
            public void setTailPaddings(int i){}
        }''',
        'OfflineModelConfig': '''public class OfflineModelConfig {
            OfflineWhisperModelConfig whisper;
            String tokens;
            public void setWhisper(OfflineWhisperModelConfig w){whisper=w;}
            public void setTokens(String s){tokens=s;}
            public void setModelType(String s){}
            public void setProvider(String s){}
            public void setNumThreads(int i){}
            public void setDebug(boolean b){}
        }''',
        'OfflineRecognizerConfig': '''public class OfflineRecognizerConfig {
            OfflineModelConfig model;
            public void setModelConfig(OfflineModelConfig m){model=m;}
        }''',
        'OfflineStream': '''public class OfflineStream {
            public static int released;
            public void acceptWaveform(float[] data,int rate) {
                if(data.length!=4000||rate!=16000)throw new AssertionError("audio");
            }
            public void release(){released++;}
        }''',
        'OfflineRecognizer': '''import java.io.File;
            public class OfflineRecognizer {
                public static File expected;
                public static int loads,released;
                public static boolean fail;
                public OfflineRecognizer(Object assets,OfflineRecognizerConfig c) {
                    if(assets!=null)throw new AssertionError("asset mode");
                    check(c.model.whisper.encoder,"base-encoder.int8.onnx");
                    check(c.model.whisper.decoder,"base-decoder.int8.onnx");
                    check(c.model.tokens,"base-tokens-utf8.txt");
                    ++loads;
                }
                private static void check(String path,String name){
                    File file=new File(path);
                    if(!file.isFile() || !file.isAbsolute() || !file.equals(new File(expected,name)))
                        throw new AssertionError("wrong model path");
                }
                public OfflineStream createStream(){return new OfflineStream();}
                public void decode(OfflineStream s){if(fail)throw new IllegalStateException();}
                public OfflineRecognizer getResult(OfflineStream s){return this;}
                public String getText(){return " 文\ue0e6\ue0b1\ue089\ue0f0\ue09f\ue099\ue082A🙂\ue0ee\ue080\ue0b3 ";}
                public void release(){++released;}
            }''',
        'com.limelight.control.CheckModel': '''
            import com.k2fsa.sherpa.onnx.*;
            import android.content.Context;
            import java.io.*;
            public class CheckModel {
                public static void main(String[] args) throws Exception {
                    File base=new File(args[0]).getCanonicalFile();
                    Context app=new Context(base);
                    new Check().load(base,new File(args[1]));
                    OfflineRecognizer.expected = new File(base,"handy-whisper/current");
                    float[] fake=new float[4000];
                    if(!WhisperModel.decode(app,fake).equals("文汉🙂A🙂\ue033"))throw new AssertionError("text");
                    for(String broken:new String[]{"\ue000", "\ue0e6", "\ue0ff", "\ue0f0\ue09f"}) {
                        try {WhisperVocabulary.restore(broken);throw new AssertionError("broken token");}
                        catch(IllegalStateException expected){}
                    }
                    OfflineRecognizer.fail=true;
                    try {WhisperModel.decode(app,fake);throw new AssertionError("missing failure");}
                    catch(IllegalStateException expected){}
                    if(OfflineStream.released!=2 || OfflineRecognizer.released!=2)
                        throw new AssertionError("leak");
                    OfflineRecognizer.fail=false;
                    Thread.currentThread().interrupt();
                    try {WhisperModel.decode(app,fake);throw new AssertionError("cancel ignored");}
                    catch(WhisperPack.InvalidModel expected){}
                    Thread.interrupted();
                    try(RandomAccessFile out=new RandomAccessFile(
                            new File(OfflineRecognizer.expected,"base-tokens.txt"),"rw")){
                        out.write(0);
                    }
                    try {WhisperModel.decode(app,fake);throw new AssertionError("bad digest");}
                    catch(WhisperPack.InvalidModel expected){}
                    if(OfflineRecognizer.loads!=2)throw new AssertionError("unexpected initialization");
                }
            }''',
    }
    sources = []
    for full, body in classes.items():
        package, _, name = full.rpartition('.')
        package = package or 'com.k2fsa.sherpa.onnx'
        source = tmp_path/(name+'.java')
        source.write_text(f'package {package};\n{body}', encoding='utf8')
        sources.append(source)
    subprocess.run([tool('javac'), '-encoding', 'UTF-8', '--release', '8', '-cp', pack_jvm,
                    '-d', tmp_path, *sources, VOICE/'WhisperModel.java'], check=True, timeout=20)
    subprocess.run([tool('java'), '-cp', os.pathsep.join(map(str, [tmp_path,pack_jvm])),
                    'com.limelight.control.CheckModel', area, archive_file], check=True, timeout=12)


def test_compile_activity_and_real_file_recognizer_if_sdk_cached(tmp_path):
    sdk = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not sdk:
        pytest.skip('requires local Android SDK')
    api = Path(sdk)/'platforms/android-37.0/android.jar'
    name = 'sherpa-onnx-static-link-onnxruntime-1.13.2.aar'
    aar = ROOT/'.cache/voice'/name
    if not api.is_file() or not aar.is_file():
        pytest.skip('requires cached Android platform and speech runtime')
    assert hashlib.sha256(aar.read_bytes()).hexdigest() == LOCK[name]['sha256']
    jar = tmp_path/'classes.jar'
    with zipfile.ZipFile(aar) as z:
        jar.write_bytes(z.read('classes.jar'))
    helper = tmp_path/'UiHelper.java'
    helper.write_text('package com.limelight.utils; public class UiHelper {'
                      ' public static void applyControlInsets(android.view.View v) {} }', encoding='utf8')
    # Standalone javac has no aapt-generated R. Check the two real resource
    # names first and provide only their IDs, compiling the full theme code.
    styles = ET.parse(ROOT/'android/app/src/main/res/values/remote_ui.xml').findall('style')
    assert {'HandyGraphiteStream', 'HandyIvoryStream'} <= {style.get('name') for style in styles}
    resources = tmp_path/'R.java'
    vectors = sorted((MAIN.parents[3] / 'res/drawable').glob('handy*.xml'))
    assert vectors
    ids = ''.join(f'public static final int {v.stem}={i};' for i, v in enumerate(vectors, 1))
    brand = tmp_path/'HandyDevices.java'
    brand.write_text('package com.limelight.control; final class HandyDevices {'
                     ' static android.widget.ImageView mark(com.limelight.ui.HandyUi ui,int size){return null;} }',
                     encoding='utf8')
    resources.write_text('package com.limelight; public final class R {'
                         ' public static final class drawable {' + ids + '}'
                         ' public static final class style {'
                         ' public static final int HandyGraphiteStream=1, HandyIvoryStream=2; } }', encoding='utf8')
    subprocess.run([tool('javac'), '-encoding', 'UTF-8', '--release', '17', '-d', tmp_path, '-cp',
                    os.pathsep.join(map(str,[api,jar])), helper, resources, MAIN.parent/'ui/HandyUi.java',
                    brand, MAIN/'MobileIcons.java', MAIN/'ConnectionScreen.java', MAIN/'HandyMotion.java', MAIN/'ChineseUi.java',
                    MAIN/'WhisperPack.java', MAIN/'WhisperVocabulary.java', MAIN/'WhisperPackActivity.java', MAIN/'OfflineVoice.java',
                    VOICE/'WhisperModel.java'], check=True, timeout=40)
    bytecode = subprocess.check_output([tool('javap'), '-cp', jar, '-p', '-c',
                                        'com.k2fsa.sherpa.onnx.OfflineRecognizer'], timeout=20, text=True)
    assert bytecode.index('ifnull') < bytecode.index('newFromAsset') < bytecode.index('newFromFile')
