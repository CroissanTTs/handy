"""Build a transient copy of the Handy debug app and its emulator instrument.

This tool has no ADB calls or network support. It doesn't access any signing
identity. Only the two isolated test APKs share the ephemeral test certificate.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEBUG = ROOT / 'android/app/build/outputs/apk/nonRoot/debug/app-nonRoot-debug.apk'
MANIFEST = """<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.handy.fixture">
<uses-sdk android:minSdkVersion="29" android:targetSdkVersion="36"/>
<queries><package android:name="net.lanremote.control.debug"/></queries>
<application android:allowBackup="false">
    <provider android:name="org.handy.fixture.HandyFileProvider"
        android:authorities="org.handy.fixture.files" android:exported="true"
        android:grantUriPermissions="true" android:permission="android.permission.MANAGE_DOCUMENTS"/>
    <activity android:name="org.handy.fixture.HandyFileProvider$Grant"
        android:exported="true" android:excludeFromRecents="true" android:theme="@android:style/Theme.NoDisplay"/>
</application>
<instrumentation android:name="org.handy.fixture.HandyAppProbe" android:targetPackage="net.lanremote.control.debug"/>
</manifest>"""


def call(*args, env=None):
    subprocess.run([str(a) for a in args], check=True, env=env)


def pcm(source, target):
    with wave.open(str(source), 'rb') as wav:
        length = wav.getnframes()
        if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, 16000, 2) or not 0 < length <= 25*16000:
            raise ValueError('Use a short, 16 kHz mono PCM16 fixture.')
        data = wav.readframes(length)
        if len(data) != 2*length:
            raise ValueError('Incomplete fixture.')
        target.write_bytes(data)


def digest(path):
    h = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(256*1024), b''):
            h.update(block)
    return h.hexdigest()


def build(source, out, sdk, java, tools, samples, pack=None):
    jar = sdk/'platforms/android-37.0/android.jar'
    bt = sdk/'build-tools'/tools
    sign = bt/'lib/apksigner.jar'
    badging = subprocess.check_output([bt/'aapt2', 'dump', 'badging', source])
    if b"package: name='net.lanremote.control.debug'" not in badging or b'application-debuggable' not in badging:
        raise ValueError('Only Handy nonRootDebug can be tested.')
    orig = digest(source)
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=out) as laboratory:
        tmp = Path(laboratory)
        assets, classes, key = tmp/'assets', tmp/'classes', tmp/'probe.p12'
        assets.mkdir()
        classes.mkdir()
        for wav, name in zip(samples, ('en', 'zh')):
            pcm(wav, assets/(name+'.pcm'))
        if pack:
            if len(samples) != 2 or not pack.is_file() or pack.stat().st_size > 170 * 1024 * 1024:
                raise ValueError("Provide the reviewed model pack and both synthetic samples.")
            shutil.copyfile(pack, assets/'handy-model.zip')
        manifest = tmp/'AndroidManifest.xml'
        manifest.write_text(MANIFEST, encoding='utf8')
        call(java/'bin/javac', '--release', 17, '-encoding', 'UTF-8', '-cp', jar,
             '-d', classes, ROOT/'tests/android/HandyAppProbe.java', ROOT/'tests/android/HandyInputProbe.java',
             ROOT/'tests/android/HandyMouseLayoutProbe.java', ROOT/'tests/android/HandyHomeLayoutProbe.java',
             ROOT/'tests/android/HandyWorkspaceProbe.java', ROOT/'tests/android/HandyFileProbe.java',
             ROOT/'tests/android/HandyFileProvider.java')
        call(java/'bin/java', '-cp', bt/'lib/d8.jar', 'com.android.tools.r8.D8', '--release', '--min-api', 29,
             '--lib', jar, '--output', tmp, *classes.rglob('*.class'))
        apk = tmp/'unsigned.apk'
        call(bt/'aapt2', 'link', '-I', jar, '--manifest', manifest, '-A', assets, '-o', apk)
        with zipfile.ZipFile(apk, 'a', zipfile.ZIP_DEFLATED) as app:
            app.write(tmp/'classes.dex', 'classes.dex')
        call(bt/'zipalign', 4, apk, tmp/'aligned.apk')
        env = dict(os.environ, HANDY_PROBE_PASSWORD=secrets.token_hex(22))
        call(java/'bin/keytool', '-genkeypair', '-alias', 'local', '-keystore', key,
             '-storepass:env', 'HANDY_PROBE_PASSWORD', '-dname', 'CN=Handy synthetic test',
             '-keyalg', 'RSA', '-keysize', 2048, '-validity', 2, env=env)
        for name, part in [('test', tmp/'aligned.apk'), ('app', source)]:
            call(java/'bin/java', '-jar', sign, 'sign', '--ks', key, '--ks-pass',
                 'env:HANDY_PROBE_PASSWORD', '--out', out/(name+'.apk'), part, env=env)
            call(java/'bin/java', '-jar', sign, 'verify', out/(name+'.apk'))
    if digest(source) != orig:
        raise ValueError('Debug app changed during the build.')
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(out/'app.apk') as lab:
        names = lambda z: {f for f in z.namelist() if not f.startswith('META-INF/')}
        if names(original) != names(lab) or any(original.read(f) != lab.read(f) for f in names(original)):
            raise ValueError('Application contents changed.')
    (out/'original.sha256').write_text(orig+'\n', encoding='ascii')
    print('Verified the original debug APK and the two test artifacts.', orig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='new directory for app.apk and test.apk')
    parser.add_argument('--apk', type=Path, default=DEBUG)
    parser.add_argument('--tools', default='36.1.0')
    parser.add_argument('--samples', nargs=2, type=Path, metavar=('EN_WAV', 'ZH_WAV'), default=())
    parser.add_argument('--whisper-pack', type=Path)
    args = parser.parse_args()
    build(args.apk.resolve(), args.directory.resolve(), Path(os.environ['ANDROID_HOME']),
          Path(os.environ['JAVA_HOME']), args.tools, args.samples, args.whisper_pack)
