"""Build the unified Windows client. Run only the two explicit synthetic probes."""
import argparse
from hashlib import sha256
from importlib import metadata
import json
from pathlib import Path
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from windows import EXECUTABLE, PRODUCT_NAME, voice_engine
from windows.host_core import safe_extract, verify_digest
from scripts import prepare_console as console

BUILD = '0.15.0-rc.45'
ANDROID_BUILD = '0.15.0-rc.45'
CONSOLE_DIST = console.FILES
MODELS = ('base-encoder.int8.onnx', 'base-decoder.int8.onnx', 'base-tokens.txt')
LIBRARIES = ('onnxruntime.dll', 'sherpa-onnx-c-api.dll')
NOTICES = ('sherpa-onnx-LICENSE.txt', 'Whisper-LICENSE.txt',
           'ONNXRuntime-LICENSE.txt', 'ONNXRuntime-ThirdPartyNotices.txt')
VOICE_FILES = (*MODELS, *LIBRARIES, *NOTICES)
EXCLUDE = ('numpy', 'matplotlib', 'scipy', 'torch', 'pandas', 'IPython', 'pytest')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
PRIVATE = {
    '.cache', '.git', '.gradle', '.pytest_cache', '__pycache__', 'config', 'voice',
    'credentials', 'display-leases', 'state.json', 'handy-actions.json', 'handy-keymap.json', 'connection.json',
    'paired-state.json', 'pc-authorized.json', 'pc-peers.json', 'mobile-clipboard.json', 'file-access.json',
    'network-manual', 'receiver-manual', 'pc-picture.json', 'unattended.enabled', 'local-provider.dat',
    'targets.json', 'stream-policy.json', 'credentials.json', 'local.properties',
    'handy-ui.json', 'device-hints.json', 'device-names.sqlite3',
    'device-names.sqlite3-journal', 'device-names.sqlite3-wal', 'device-names.sqlite3-shm',
}
OMIT = ('.pyc', '.pyo', '.pem', '.key', '.pfx', '.p12', '.jks', '.keystore',
        '.log', '.jsonl', '.wav', '.pcm', '.onnx', '.sqlite', '.sqlite3')


def product_name(version, windows_only):
    if not re.fullmatch(r'\d+\.\d+(\.\d+)?(-rc\.\d+)?', version):
        raise ValueError('Invalid release version')
    prefix = 'Handy-Windows-' if windows_only else 'Handy-Windows-Android-'
    return prefix + version


def digest(path):
    checksum = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def regular(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('Unexpected link or non-regular release input: ' + str(path))
    return path


def checked_file(root, name):
    parts = Path(name).parts
    if not parts or '..' in parts or Path(name).anchor or ':' in name:
        raise ValueError('Invalid release input path: ' + name)
    folder = root
    for part in parts[:-1]:
        folder = regular(folder / part, directory=True)
    return regular(folder / parts[-1])


def copy(path, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, destination)


def verify_voice(folder, lock):
    regular(folder, directory=True)
    if set(voice_engine.ASSETS) != set(MODELS + LIBRARIES):
        raise ValueError('Review the updated Windows voice runtime list')
    # The two extracted DLL hashes are pinned in the engine. voice.lock.json
    # pins their upstream archive, the three model files and the four notices.
    voice_engine.verify(folder)
    for name in MODELS + NOTICES:
        spec = lock.get(name, {})
        path = regular(folder/name)
        if path.stat().st_size != spec.get('size'):
            raise ValueError('Missing or changed voice input: ' + name)
        actual = voice_engine.ASSETS[name] if name in MODELS else digest(path)
        if actual != spec.get('sha256'):
            raise ValueError('Voice lock mismatch: ' + name)


def copy_voice(root, stage):
    lock = json.loads(checked_file(root, 'scripts/voice.lock.json').read_text('utf8'))
    verify_voice(root/'voice', lock)
    dest = stage/'voice'
    dest.mkdir(parents=True)
    for name in VOICE_FILES:
        copy(regular(root/'voice'/name), dest/name)
    verify_voice(dest, lock)


def omitted(name):
    lower = name.casefold()
    return (lower in PRIVATE or lower.endswith(OMIT) or lower in LIBRARIES + MODELS
            or lower.startswith(('paired-state.backup-', 'client-diagnostics.jsonl.', 'handy-ui-', 'device-hints-')))


def device_art(root):
    """Expand only the reviewed catalog. Never walk an editable artwork folder."""
    design = 'docs/handy-design'
    models = json.loads(checked_file(root, design+'/devices.json').read_text('utf8'))['models']
    for kind, model in models.items():
        for i, finish in enumerate(model['finishes']):
            stem = kind + ('--' + finish if i else '')
            if not re.fullmatch('[a-z0-9-]+',stem):
                raise ValueError('Invalid device asset name')
            for size in ('small','png'):
                yield f'{design}/assets/devices/{size}/{stem}.png'


def source_paths(root, version):
    manifest = checked_file(root, 'scripts/package-sources.txt')
    paths = {line for line in manifest.read_text('utf8').splitlines() if line and not line.startswith('#')}
    if 'docs/handy-design/devices.json' in paths:
        paths.update(device_art(root))
    for note in ('release', 'rtsp-timeout-comparison'):
        name = f'docs/{note}-{version}.md'
        if (root/name).is_file():
            paths.add(name)
    for name in sorted(paths):
        if any(omitted(part) for part in Path(name).parts) or name.startswith('android/'):
            raise ValueError('Unexpected source input: ' + name)
        checked_file(root, name)
        yield name


def copy_markdown(note, stage, mirror=None):
    """Rebase links in convenience copies only. Keep the source tree byte-exact."""
    source = stage/'source'
    parent = note.parent.relative_to(source).as_posix()

    def link(match):
        name, _, fragment = match[1].partition('#')
        if not name or name.startswith('/') or ':' in name or '\\' in name:
            return match[0]
        path = posixpath.normpath(posixpath.join(parent, name))
        if '..' in Path(path).parts or not (source/path).is_file():
            return match[0]
        if mirror and (stage/path).is_file():
            return match[0]
        target = posixpath.relpath('source/' + path, parent if mirror else '.')
        return '](' + target + ('#' + fragment if fragment else '') + ')'

    text = note.read_text('utf8')
    destination = stage/(mirror or 'README.md')
    destination.write_text(re.sub(r'\]\(([^()\s]+)\)', link, text), encoding='utf8', newline='\n')


def copy_sources(root, stage, version, windows_only):
    source = stage/'source'
    doc_copies = []
    for name in source_paths(root, version):
        copy(root/name, source/name)
        if name.startswith('third_party/') or (name.startswith('docs/') and not name.startswith('docs/handy-design/')):
            copy(source/name, stage/name)
            if name.startswith('docs/') and name.endswith('.md'):
                doc_copies.append(name)
    # Wait until even the targets appearing last in the manifest exist.
    for name in doc_copies:
        copy_markdown(source/name, stage, name)
    copy(source/'LICENSE', stage/'LICENSE')
    copy(source/'docs/desktop-input-check.html', stage/'Handy-桌面交互验收.html')
    readme = source/'README.md'
    if windows_only:
        for label in ('rtsp-timeout-comparison', 'release'):
            note = source/f'docs/{label}-{version}.md'
            if note.is_file():
                readme = note
        for filename in ('rtsp-60s-test.cmd', 'rtsp-10s-baseline.cmd'):
            copy(source/'windows'/filename, stage/filename)
    copy_markdown(readme, stage)
    copy(source/'dependencies.lock.json', stage/'dependencies.lock.json')
    for filename in ('start.cmd', 'firewall.ps1'):
        copy(source/'windows'/filename, stage/filename)
    (stage/'VERSION.txt').write_text(f'Handy Windows v{version}\n',
                                     encoding='utf8', newline='\r\n')


def copy_licenses(stage):
    packages = ['pillow', 'PyInstaller', 'cryptography', 'cffi', 'pycparser',
                'typing-extensions', 'av', 'packaging', 'setuptools',
                'pyinstaller-hooks-contrib', 'altgraph', 'pywin32-ctypes', 'pefile']
    packages += ['qrcode', 'colorama', 'pystray', 'six', 'pywin32', 'pycryptodome']
    for package in packages:
        dist = metadata.distribution(package)
        if package == 'pywin32':
            # Its wheel metadata can list the source path com/License.txt
            # while the installed distribution uses win32com/License.txt.
            for folder in ('win32', 'win32com'):
                license_path = Path(dist.locate_file(folder+'/license.txt'))
                copy(regular(license_path), stage/'third_party'/'python'/package/folder/'license.txt')
        for file in dist.files or ():
            if '.dist-info/' in file.as_posix() and any(
                    term in file.name.upper() for term in ('LICENSE', 'COPYING', 'NOTICE')):
                path = Path(dist.locate_file(file))
                if path.is_file() and not omitted(file.name):
                    copy(regular(path), stage/'third_party'/'python'/package/file.name)


def copy_tree(source, destination, *, sunshine=False):
    regular(source, directory=True)
    for path in source.iterdir():
        if omitted(path.name) or (sunshine and re.search(
                r'(^|[-_])(state|credentials)([-_.]|$)', path.name, re.I)):
            continue
        # Only the verified upstream distribution may provide these templates.
        if not sunshine and path.name.casefold() in ('apps.json', 'sunshine.conf'):
            continue
        target = destination/path.name
        if path.is_dir():
            copy_tree(path, target, sunshine=sunshine)
        else:
            copy(regular(path), target)


def copy_runtime(source, stage):
    # A reused PyInstaller output may be a previous installation. Take only
    # the executable and its PyInstaller 6 runtime, never adjacent user state.
    regular(source, directory=True)
    copy(regular(source/EXECUTABLE), stage/EXECUTABLE)
    copy_tree(source/'_internal', stage/'_internal')


def copy_sunshine(root, stage, scratch):
    lock = json.loads(checked_file(root, 'dependencies.lock.json').read_text('utf8'))
    entry = lock['downloads']['sunshine']
    archive = checked_file(root, '.cache/' + entry['file'])
    verify_digest(archive, entry['sha256'])
    safe_extract(archive, scratch)
    copy_tree(scratch/'Sunshine', stage/'Sunshine', sunshine=True)
    regular(stage/'Sunshine/sunshine.exe')


def self_checks(executable, scratch, voice):
    report = scratch/'synthetic-codec.json'
    opts = dict(cwd=executable.parent, creationflags=NO_WINDOW, check=True, timeout=90)
    subprocess.run([executable, '--synthetic-codec-check', report], **opts)
    receipt = json.loads(regular(report).read_text('utf8'))
    if (receipt.get('synthetic_frames') != 8 or receipt.get('size') != [1920, 1080]
            or receipt.get('encoded_bytes', 0) <= 0 or receipt.get('mobile_refresh_frames') != 49
            or receipt.get('temporary_share') != BUILD):
        raise RuntimeError('Invalid synthetic codec receipt')
    if voice:
        subprocess.run([executable, '--synthetic-voice-check'], **opts)
    sign_in = executable.parent/'_internal/SignIn'
    for path in (sign_in/'HandySession.exe', sign_in/'HandySignIn/HandySignIn.exe'):
        subprocess.run([regular(path), '--synthetic-check'], **opts)


def network_compiler():
    # Use the installed .NET Framework. Never resolve the compiler from PATH.
    import ctypes
    folder = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.windll.kernel32.GetSystemWindowsDirectoryW(folder, len(folder)) < len(folder):
        raise OSError('Windows system directory unavailable')
    return regular(Path(folder.value)/'Microsoft.NET/Framework64/v4.0.30319/csc.exe')


def sign_in_manifest(folder):
    files = []
    for path in sorted(folder.rglob('*')):
        rel = path.relative_to(folder)
        directory = path.is_dir()
        regular(path, directory)
        if (rel.parts[0] != '_internal' and rel.as_posix() != 'HandySignIn.exe'
                or any(omitted(part) for part in rel.parts)
                or any(c in rel.as_posix() for c in ':\n\r')):
            raise ValueError('Unexpected sign-in payload')
        if not directory:
            files.append(f'{digest(path)}  {rel.as_posix()}\n')
    regular(folder/'HandySignIn.exe')
    return ''.join(files)


def console_file(root, name):
    if name not in CONSOLE_DIST:
        raise ValueError('Unknown console input')
    path = checked_file(root, console.CACHE+'/'+name)
    if path.stat().st_size>4*1024*1024 or digest(path)!=CONSOLE_DIST[name]:
        raise ValueError('Unexpected console input '+name)
    return path


def copy_console_source(root, stage):
    # Only the unmodified MSI goes in the helper. Its matching GPL source travels with every ZIP.
    destination = stage/'third_party'/'TightVNC'
    source = destination/console.SRC
    copy(console_file(root, console.SRC), source)
    if digest(source)!=CONSOLE_DIST[console.SRC]:
        raise ValueError('Console source changed during packaging')
    with zipfile.ZipFile(source) as archive:
        (destination/'COPYING.txt').write_bytes(archive.read('tightvnc-2.8.91-gpl/wix-installer/LICENSE.txt'))
    (destination/'README.txt').write_text(
        'TightVNC Server 2.8.91 x64 · GPL version 2 · GlavSoft LLC\n'
        'HandySession.exe includes the original, unmodified Windows Installer package.\n'
        'The complete corresponding upstream source and license are in this directory.\n'
        'This separately installed service communicates over loopback only.\n'+
        ''.join(sha+'  '+console.BASE+name+'\n' for name,sha in CONSOLE_DIST.items()),encoding='utf8')


def session_helper(root, scratch, folder, *, bundle=False):
    compiler = network_compiler()
    manifest = scratch/'signin.txt'
    output = scratch/'HandySession.exe'
    if manifest.exists() or output.exists():
        raise FileExistsError('Use a new sign-in build directory')
    manifest.write_text(sign_in_manifest(folder), encoding='utf8', newline='\n')
    resources = []
    if bundle:
        resources = ['/define:BUNDLED_CONSOLE','/resource:'+str(console_file(root, console.MSI))+',Console.msi']
    libraries = ['/reference:' + str(compiler.parent/name) for name in
                 ('System.dll','System.Core.dll','System.ServiceProcess.dll','System.Security.dll',
                  'System.Windows.Forms.dll','System.Drawing.dll')]
    subprocess.run([compiler,'/nologo','/noconfig','/codepage:65001','/optimize+','/target:winexe',
                    '/platform:x64','/out:'+str(output),'/resource:'+str(manifest)+',Payload',*libraries,
                    *resources,checked_file(root,'windows/HandySession.cs'),
                    checked_file(root,'windows/HandyConsole.cs')], check=True, cwd=scratch, creationflags=NO_WINDOW)
    return regular(output)


def sign_in_helper(root, scratch):
    folder = scratch/'HandySignIn'
    extra = [arg for name in (*EXCLUDE,'tkinter','av','pystray') for arg in ('--exclude-module',name)]
    subprocess.run([sys.executable,'-m','PyInstaller','--onedir','--windowed','--name','HandySignIn',
                    '--paths',str(root),'--log-level','WARN','--distpath',str(scratch),
                    '--specpath',str(scratch),'--workpath',str(scratch/'broker-work'),
                    '--hidden-import','win32timezone',*extra,'windows/login_service.py'],
                   cwd=root, check=True, creationflags=NO_WINDOW)
    setup = session_helper(root, scratch, folder, bundle=True)
    for path in (folder/'HandySignIn.exe', setup):
        subprocess.run([path,'--synthetic-check'], check=True, cwd=scratch, timeout=50, creationflags=NO_WINDOW)
    subprocess.run([setup,'--check-console-plan'], check=True, cwd=scratch, timeout=18, creationflags=NO_WINDOW)
    (scratch/'handy_signin_stamp.py').write_text('SHA256 = '+repr(digest(setup))+'\n',encoding='ascii')
    return ['--hidden-import','handy_signin_stamp',
            '--add-data',str(setup)+';SignIn','--add-data',str(folder)+';SignIn/HandySignIn']


def network_helper(root, scratch):
    compiler = network_compiler()
    output = scratch/'HandyNetwork.exe'
    if output.exists() or (scratch/'handy_network_stamp.py').exists():
        raise FileExistsError('Use a fresh scratch directory')
    libraries = ['/reference:' + str(compiler.parent/name) for name in
                 ('System.dll', 'System.Core.dll', 'Microsoft.CSharp.dll')]
    subprocess.run([compiler, '/nologo', '/noconfig', '/codepage:65001', '/optimize+', '/target:winexe',
                    '/platform:x64', '/out:' + str(output), *libraries,
                    checked_file(root, 'windows/HandyNetwork.cs')],
                   check=True, cwd=scratch, creationflags=NO_WINDOW)
    # Embedded in the frozen program, never read from an editable sidecar.
    stamp = 'SHA256 = ' + repr(digest(regular(output))) + '\n'
    (scratch/'handy_network_stamp.py').write_text(stamp, encoding='ascii')
    return ['--paths', str(scratch), '--hidden-import', 'handy_network_stamp',
            '--add-data', str(output) + ';HandyNetwork']


def version_resource(scratch):
    """Explorer and Task Manager read the executable's own VERSIONINFO."""
    base, _, rc = BUILD.partition('-rc.')
    numbers = tuple(map(int, base.split('.'))) + (int(rc or '0'),)
    fields = {
        'FileDescription': PRODUCT_NAME,
        'ProductName': PRODUCT_NAME,
        'OriginalFilename': EXECUTABLE,
        'InternalName': PRODUCT_NAME,
        'FileVersion': BUILD,
        'ProductVersion': BUILD,
    }
    strings = ',\n'.join(f'            StringStruct({key!r}, {value!r})' for key, value in fields.items())
    path = scratch/'handy-version.txt'
    path.write_text(f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers},
                      mask=0x3f, flags={2 if rc else 0}, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable('040904B0', [
{strings}
        ])]),
        VarFileInfo([VarStruct('Translation', [0x0409, 1200])])
    ]
)
""", encoding='utf8')
    return path


def freeze(root, scratch, destination):
    if (destination/PRODUCT_NAME).exists():
        raise FileExistsError('Use an empty Windows build path or explicitly reuse it with -SkipBuildWindows.')
    exclude = [arg for name in EXCLUDE for arg in ('--exclude-module', name)]
    extra = [*network_helper(root, scratch), *sign_in_helper(root, scratch), '--hidden-import', 'pystray._win32',
             '--add-data', str(root/'scripts/handy-share-temporary.ps1') + ';.']
    interface = scratch/'interface'
    interface.mkdir(parents=True)
    for name in source_paths(root, BUILD):
        if (name.startswith('windows/art/') or name.startswith('docs/handy-design/')) and (
                name.endswith(('.png','.ico','.json')) or name.endswith('/NOTICE.txt')):
            copy(root/name, interface/name)
    icon = checked_file(interface, 'docs/handy-design/assets/brand/windows/Handy.ico')
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--onedir', '--windowed', '--name', PRODUCT_NAME,
                    '--paths', str(root), '--log-level', 'WARN', '--distpath', str(destination),
                    '--specpath', str(scratch), '--workpath', str(scratch/'work'), *exclude,
                    '--collect-all', 'av', '--icon', str(icon), '--version-file', str(version_resource(scratch)),
                    *extra, '--add-data', str(interface)+';.', 'windows/host.py'],
                   cwd=root, check=True, creationflags=NO_WINDOW)


def write_archive(stage, voice):
    # Stage under .cache and publish only after verifying the complete ZIP.
    paths = []
    for path in sorted(stage.rglob('*')):
        relative = path.relative_to(stage)
        directory = path.is_dir()
        regular(path, directory=directory)
        if relative.parts[0] == 'voice':
            if not voice or (relative != Path('voice') and relative.as_posix() not in {
                    'voice/' + name for name in VOICE_FILES}):
                raise ValueError('Unexpected voice file in release')
        elif any(omitted(part) for part in relative.parts):
            raise ValueError('Private or generated file in release: ' + relative.as_posix())
        if not directory:
            paths.append(path)
    if voice and {file.name for file in (stage/'voice').iterdir()} != set(VOICE_FILES):
        raise ValueError('Incomplete Windows voice bundle')
    manifest = stage/'SHA256SUMS.txt'
    manifest.write_text(''.join(f'{digest(f)}  {f.relative_to(stage).as_posix()}\n' for f in paths),
                        encoding='utf8', newline='\n')
    archive = stage.parent/(stage.name + '.zip')
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for path in [*paths, manifest]:
            z.write(path, path.relative_to(stage.parent).as_posix())
    with zipfile.ZipFile(archive) as z:
        if z.testzip() or len(z.namelist()) != len(paths) + 1:
            raise RuntimeError('ZIP verification failed')
    return archive


def android_filename(version):
    # The Android UI update ships independently from the Windows binaries.
    android = ANDROID_BUILD if version == BUILD else version
    return f'Handy-Android-{android}.apk'


def copy_apk(root, stage, version, voice):
    apk = checked_file(root, 'android/app/build/outputs/apk/nonRoot/debug/app-nonRoot-debug.apk')
    with zipfile.ZipFile(apk) as z:
        contents = {name for name in z.namelist() if name.startswith('assets/voice/')}
        expected = {'assets/voice/' + name for name in NOTICES}
        if (contents != expected or any(f.endswith('.onnx') for f in z.namelist()) or
                not any(f.startswith('lib/') and f.endswith('/libsherpa-onnx-jni.so') for f in z.namelist())):
            raise ValueError('Rebuild the unified Android APK without model weights.')
    standalone = stage.parent/android_filename(version)
    copy(apk, standalone)
    copy(standalone, stage/'Android'/standalone.name)
    return standalone


def package(*, version=BUILD, windows_only=True, voice=False,
            windows_build_path=None, skip_build_windows=False):
    if sys.platform != 'win32' or sys.maxsize <= 2**32:
        raise RuntimeError('Requires 64-bit Windows Python')
    name = product_name(version, windows_only)
    dist = ROOT/'dist'
    names = [name, name + '.zip']
    if not windows_only:
        names.append(android_filename(version))
    for filename in names:
        if (dist/filename).exists():
            raise FileExistsError('Existing delivery retained: ' + filename)

    cache = ROOT/'.cache'
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='handy-', dir=cache) as folder:
        scratch = Path(folder)
        stage = scratch/name
        stage.mkdir()
        if voice:
            copy_voice(ROOT, stage)
        console_file(ROOT, console.MSI)
        copy_console_source(ROOT, stage)
        copy_sources(ROOT, stage, version, windows_only)
        copy_licenses(stage)
        copy_sunshine(ROOT, stage, scratch/'extract')
        if not windows_only:
            copy_apk(ROOT, stage, version, voice)

        if windows_build_path:
            build = (ROOT/windows_build_path).resolve()
        else:
            build = cache/'packaged' if skip_build_windows else scratch/'bin'
        if not skip_build_windows:
            freeze(ROOT, scratch, build)
        copy_runtime(build/PRODUCT_NAME, stage)
        self_checks(stage/EXECUTABLE, scratch, voice)
        write_archive(stage, voice)
        dist.mkdir(exist_ok=True)
        for filename in names:
            output = dist/filename
            (scratch/filename).rename(output)
            if output.is_file():
                print(digest(output), output.name, flush=True)
        print('Packaged', dist/name, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--voice', action='store_true', help='Include the verified local Windows voice runtime')
    parser.add_argument('--version', default=BUILD)
    parser.add_argument('--windows-only', action='store_true')
    parser.add_argument('--skip-build-windows', action='store_true')
    parser.add_argument('--windows-build-path', type=Path)
    package(**vars(parser.parse_args()))


if __name__ == '__main__':
    main()
