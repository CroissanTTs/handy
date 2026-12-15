"""Build-time voice assets. The unified Android app imports optional weights separately."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((Path(__file__).parent/'voice.lock.json').read_text('utf8'))
CPU = 'sherpa-onnx-v1.13.2-'
AAR = 'sherpa-onnx-static-link-onnxruntime-1.13.2.aar'
WIN = CPU+'win-x64-shared-MT-Release-no-tts-lib.tar.bz2'
IOS = CPU+'ios-no-tts.tar.bz2'
MAC = CPU+'osx-universal2-static-no-tts-lib.tar.bz2'
MODELS = ('base-encoder.int8.onnx','base-decoder.int8.onnx','base-tokens.txt')
NOTICES = tuple(n for n in LOCK if n.endswith('.txt') and n not in MODELS)


def verified(file, spec):
    if not file.is_file() or file.is_symlink() or file.stat().st_size != spec['size']:
        return False
    digest = hashlib.sha256()
    with file.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest() == spec['sha256']


def asset(name, cache, offline):
    spec, dest = LOCK[name], cache / name
    if verified(dest, spec):
        return dest
    if offline:
        raise SystemExit('Missing or changed offline input: ' + name)
    print('Downloading pinned input',name,flush=True)
    cache.mkdir(parents=True,exist_ok=True)
    request=urllib.request.Request(spec['url'],headers={'User-Agent':'Handy-voice-build'})
    with tempfile.TemporaryDirectory(dir=cache) as scratch:
        temp=Path(scratch)/name
        with urllib.request.urlopen(request, timeout=120) as incoming, temp.open('xb') as out:
            if not incoming.geturl().startswith('https://'):
                raise ValueError('HTTPS required')
            remaining=spec['size']
            while True:
                block=incoming.read(min(1024*1024,remaining+1))
                if not block:
                    break
                remaining -= len(block)
                if remaining < 0:
                    raise ValueError('Oversized voice input')
                out.write(block)
        if not verified(temp,spec):
            raise ValueError('Unverified input '+name)
        os.replace(temp,dest)
    return dest


def archive(source, dest, choose):
    """Copy only named regular members from a verified archive. Ignore links."""
    found=set()
    with tarfile.open(source,'r|bz2') as data:
        for member in data:
            if not member.isfile():
                continue
            name=choose(member.name)
            if not name:
                continue
            path=dest/name
            if not path.resolve().is_relative_to(dest.resolve()) or name in found:
                raise ValueError('Unexpected archive layout')
            path.parent.mkdir(parents=True,exist_ok=True)
            with data.extractfile(member) as incoming, path.open('xb') as out:
                shutil.copyfileobj(incoming, out)
            found.add(name)
    return found


def populate(base, records):
    base.mkdir(parents=True, exist_ok=True)
    for name, source in records.items():
        target=base/name
        if not target.resolve().is_relative_to(base.resolve()) or target.is_symlink():
            raise ValueError('Destination must be local to the build')
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
            temporary=Path(out.name)
            with source.open('rb') as data:
                shutil.copyfileobj(data,out)
        os.replace(temporary,target)


def apple_inputs(ios, mac, dest):
    # Use the actual regular members, not the symlinks in the iOS distribution.
    def ios_file(path):
        path=path.removeprefix('./build-ios-no-tts/')
        if path == 'sherpa-onnx.xcframework/Headers/sherpa-onnx/c-api/c-api.h':
            return 'headers/c-api.h'
        for platform in ['ios-arm64','ios-arm64_x86_64-simulator']:
            if path == f'sherpa-onnx.xcframework/{platform}/sherpa-onnx.a':
                return platform+'/libasr.a'
            if (path.startswith('ios-onnxruntime/') and
                path.endswith(f'/onnxruntime.xcframework/{platform}/onnxruntime.a')):
                return platform+'/libonnxruntime.a'
    if len(archive(ios,dest,ios_file)) != 5:
        raise ValueError('Unexpected iOS CPU runtime')
    def mac_file(path):
        if path.endswith('.a'):
            return 'macos-arm64_x86_64/'+Path(path).name
    names = archive(mac,dest,mac_file)
    if len(names) != 12 or 'macos-arm64_x86_64/libonnxruntime.a' not in names:
        raise ValueError('Unexpected Mac CPU runtime')
    (dest/'headers/module.modulemap').write_text(
        'module HandyWhisperRuntime { header "c-api.h" export * }\n',encoding='utf8')


def apple(ios,mac,models,root):
    if sys.platform != 'darwin':
        raise SystemExit('Build the optional Apple XCFramework on a Mac with Xcode.')
    if not (root/'ipad/Package.swift').is_file():
        raise ValueError('Run after preparing a new Apple source tree')
    target=root/'ipad/Vendor/HandyWhisperRuntime.xcframework'
    if target.exists() or target.is_symlink():
        raise ValueError('Use a fresh Apple build directory')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        dest=Path(folder)
        apple_inputs(ios,mac,dest)
        args=['xcodebuild','-create-xcframework']
        for platform in ['ios-arm64','ios-arm64_x86_64-simulator','macos-arm64_x86_64']:
            parts=sorted((dest/platform).glob('*.a'))
            library=dest/platform/'libHandyWhisperRuntime.a'
            subprocess.run(['xcrun','libtool','-static','-o',library,*parts],check=True)
            args.extend(['-library',library,'-headers',dest/'headers'])
        subprocess.run([*args,'-output',target],check=True)
    populate(root/'ipad/Sources/OfficeDisplayCore/VoiceAssets',models)


def android_pack(records, destination):
    """Export only the seven verified inputs. Fixed names, no build paths."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    expected = (*MODELS, *NOTICES)
    if set(records) != set(expected) or not all(verified(records[name], LOCK[name]) for name in expected):
        raise ValueError('Invalid Whisper pack inputs')
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        out = Path(temp) / 'whisper.zip'
        with zipfile.ZipFile(out, 'x') as archive:
            for name in expected:
                entry = zipfile.ZipInfo(name)
                entry.compress_type = zipfile.ZIP_DEFLATED
                with records[name].open('rb') as source, archive.open(entry, 'w') as stream:
                    shutil.copyfileobj(source, stream, 1024 * 1024)
        with zipfile.ZipFile(out) as archive:
            if archive.testzip() or archive.namelist() != list(expected):
                raise ValueError('Whisper pack check failed')
            for name in expected:
                with archive.open(name) as stream:
                    digest = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                if digest.hexdigest() != LOCK[name]['sha256']:
                    raise ValueError('Whisper pack changed during packaging')
        if destination.exists():
            raise FileExistsError('Existing pack retained')
        out.rename(destination)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--platform', choices=('android','android-pack','windows','apple'),required=True)
    parser.add_argument('--cache', type=Path, default=ROOT/'.cache/voice')
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--apple-root',type=Path,default=ROOT)
    args=parser.parse_args()
    def fetch(name):
        return asset(name,args.cache,args.offline)
    if args.platform=='android':
        folder=ROOT/'android/app/build/handy-runtime'
        populate(folder,{'sherpa-onnx.aar':fetch(AAR)})
        populate(folder/'assets/voice',{name:fetch(name) for name in NOTICES})
        print('Verified Android runtime and notices (no model weights)')
        return
    records={n:fetch(n) for n in (*MODELS,*NOTICES)}
    if args.platform=='android-pack':
        destination = ROOT/'dist/Handy-Whisper-base-int8.zip'
        android_pack(records, destination)
        print(destination)
    elif args.platform=='windows':
        required={'onnxruntime.dll','sherpa-onnx-c-api.dll'}
        with tempfile.TemporaryDirectory(dir=args.cache) as tmp:
            def choose(path):
                name=Path(path).name
                return name if name in required else None
            if archive(fetch(WIN),Path(tmp),choose) != required:
                raise ValueError('Missing CPU DLL')
            records.update((n,Path(tmp)/n) for n in required)
            populate(ROOT/'voice',records)
    else:
        apple(fetch(IOS),fetch(MAC),records,args.apple_root.resolve())
    print('Verified offline voice inputs for',args.platform)


if __name__=='__main__':
    main()
