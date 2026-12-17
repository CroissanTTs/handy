"""Make a standalone, no-permission synthetic video test APK. Never touches ADB."""
import argparse
from pathlib import Path
import os
import secrets
import struct
import subprocess
import tempfile
import zipfile

import av
from PIL import Image, ImageDraw

from windows.office_adaptive import VIDEO_HEADER, SCALED_VIDEO_HEADER
from windows.office_video import H264Encoder

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = """<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="org.handy.syntheticvideo">
    <uses-sdk android:minSdkVersion="29" android:targetSdkVersion="36"/>
    <application android:theme="@android:style/Theme.Material.NoActionBar.Fullscreen"
                 android:allowBackup="false" android:hardwareAccelerated="true">
        <activity android:name="com.limelight.control.SyntheticVideoActivity"
                  android:screenOrientation="landscape" android:exported="true"/>
    </application>
</manifest>
"""


def samples(file, compact, count):
    width, height = 1920, 1080
    sw, sh = (1280, 720) if compact else (width, height)
    encoder = H264Encoder(sw, sh, bitrate=2000000 if compact else 4000000, rolling_refresh=True)
    decoder = av.CodecContext.create('h264','r')
    try:
        with file.open('xb') as out:
            out.write(struct.pack('!I', count))
            for i in range(count):
                rgb = (225,48,28) if (i//4)%2 == 0 else (36,54,222)
                image = Image.new('RGB',(sw,sh),rgb)
                draw = ImageDraw.Draw(image)
                for x in range(-24,sw,64):
                    draw.line((x+i%20,0,x+23+i%20,sh//10),fill=(236,230,218),width=4)
                    draw.line((x-i%20,sh,x+31-i%20,sh*9//10),fill=(48,48,22),width=2)
                payload = encoder.encode(image)
                # Validate what the *encoded* stream actually contains. A
                # clipped VBV spike can otherwise look like a decoder freeze.
                decoded, = decoder.decode(av.Packet(payload))
                r, _, b = decoded.to_image().getpixel((sw//2, sh//2))
                if (r-b) * (1 if (i//4)%2 == 0 else -1) < 100:
                    raise ValueError(f'Encoded source missed reference color at frame {i}')
                fields = (3 if i==0 else 2, i+1,width,height,0,0,0)
                if compact:
                    packet = SCALED_VIDEO_HEADER.pack(2,*fields,sw,sh,len(payload))+payload
                else:
                    packet = VIDEO_HEADER.pack(1,*fields,len(payload))+payload
                out.write(struct.pack('!I',len(packet)))
                out.write(packet)
    finally:
        encoder.close()


def build(out, sdk, java, version, count):
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    build_tools = sdk/'build-tools'/version
    android = sdk/'platforms/android-37.0/android.jar'
    assert (build_tools/'lib/d8.jar').is_file() and android.is_file()
    src = ROOT/'android/app/src/main/java/com/limelight/control'
    names = ['OfficeVideoFrame','OfficeVideoSurface','OfficeVideoLifecycle',
             'LearnedVideoShader','SpatialVideoLayer']
    candidates = [src/(name+'.java') for name in names] + [ROOT/'tests/android/SyntheticVideoActivity.java']
    def command(*args, env=None):
        subprocess.run([str(s) for s in args],env=env,check=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='video-') as folder:
        tmp = Path(folder)
        manifest = tmp/'AndroidManifest.xml'
        manifest.write_text(MANIFEST,encoding='utf8')
        assets = tmp/'assets'
        assets.mkdir()
        for compact in [False,True]:
            samples(assets/('compact.dat' if compact else 'native.dat'),compact,count)
        classes = tmp/'classes'
        classes.mkdir()
        command(java/'bin/javac','-encoding','UTF-8','--release',17,'-cp',android,'-d',classes,*candidates)
        command(java/'bin/java','-cp',build_tools/'lib/d8.jar','com.android.tools.r8.D8','--release',
                '--min-api',29,'--lib',android,'--output',tmp,*classes.rglob('*.class'))
        raw, aligned = tmp/'probe.apk',tmp/'aligned.apk'
        command(build_tools/'aapt2','link','-I',android,'--manifest',manifest,'-A',assets,'-o',raw)
        with zipfile.ZipFile(raw,'a',zipfile.ZIP_DEFLATED) as apk:
            apk.write(tmp/'classes.dex','classes.dex')
        command(build_tools/'zipalign',4,raw,aligned)
        # A fresh disposable signing key. Do not read the user's app or debug keys.
        env = dict(os.environ,HANDY_PROBE_PASSWORD=secrets.token_hex(22))
        key = tmp/'synthetic.p12'
        command(java/'bin/keytool','-genkeypair','-alias','probe','-keystore',key,
                '-storepass:env','HANDY_PROBE_PASSWORD','-dname','CN=Local synthetic display test',
                '-keyalg','RSA','-keysize',2048,'-validity',2,env=env)
        command(java/'bin/java','-jar',build_tools/'lib/apksigner.jar','sign','--ks',key,
                '--ks-pass','env:HANDY_PROBE_PASSWORD','--out',out,aligned,env=env)
        command(java/'bin/java','-jar',build_tools/'lib/apksigner.jar','verify',out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--tools',default='36.1.0')
    parser.add_argument('--count',default=24,type=int,choices=range(9,151))
    args = parser.parse_args()
    build(args.output.resolve(),Path(os.environ['ANDROID_HOME']),Path(os.environ['JAVA_HOME']),args.tools,args.count)
