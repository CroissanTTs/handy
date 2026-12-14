"""Create the PC-only release and run the idle (no listener) frozen self-test."""
from hashlib import sha256
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = '0.11.0-rc.4'
NAME = 'HandyPC-' + BUILD
HELPER = 'handy-share-temporary.ps1'
EXCLUDE = ('numpy', 'matplotlib', 'scipy', 'torch', 'pandas', 'IPython', 'pytest')


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def sources(target):
    fixed = ['LICENSE','requirements-build.txt','scripts/package-handy-pc.py',
             'scripts/'+HELPER,'docs/handy-pc.md','docs/pc-mouse-check.md',
             'docs/desktop-input-check.html','third_party/PyAV-FFmpeg-NOTICES.md',
             'third_party/PyAV-LICENSE.txt']
    files = [ROOT / name for name in fixed]
    for subdir in ('windows', 'tests'):
        files.extend((ROOT/subdir).glob('*.py'))
    for file in files:
        if not file.is_file() or file.is_symlink() or not file.resolve().is_relative_to(ROOT):
            raise ValueError('Missing or invalid source file')
        destination = target / 'source' / file.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, destination)
    shutil.copy2(ROOT/'docs/handy-pc.md', target/'README.md')
    shutil.copy2(ROOT/'docs/pc-mouse-check.md', target/'pc-mouse-check.md')
    shutil.copy2(ROOT/'docs/desktop-input-check.html', target/'Handy-桌面交互验收.html')
    shutil.copy2(ROOT/'LICENSE', target/'LICENSE')
    for package in ('pillow', 'PyInstaller', 'cryptography', 'cffi', 'pycparser',
                    'typing-extensions', 'av', 'packaging', 'setuptools',
                    'pyinstaller-hooks-contrib', 'altgraph', 'pywin32-ctypes', 'pefile'):
        dist = metadata.distribution(package)
        for file in dist.files or ():
            if '.dist-info/' in file.as_posix() and any(
                    term in file.name.upper() for term in ('LICENSE', 'COPYING', 'NOTICE')):
                path = Path(dist.locate_file(file))
                if path.is_file():
                    dest = target/'third_party'/'python'/package/file.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, dest)


def package():
    if sys.platform != 'win32':
        raise RuntimeError('Windows required')
    output = ROOT/'dist'/NAME
    archive = output.parent/(NAME+'.zip')
    if output.exists() or archive.exists():
        raise FileExistsError('Existing delivery retained. Use a clean build directory.')
    output.parent.mkdir(parents=True, exist_ok=True)
    (ROOT/'.cache').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pc-', dir=ROOT/'.cache') as scratch:
        work = Path(scratch)
        package = work/NAME
        excludes = [arg for module in EXCLUDE for arg in ('--exclude-module',module)]
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--onedir', '--windowed', '--name', 'HandyPC',
                        '--paths', str(ROOT), '--log-level', 'WARN', '--distpath', str(work/'bin'),
                        '--specpath', str(work), '--workpath', str(work/'work'), *excludes,
                        '--collect-all', 'av', '--add-data', str(ROOT/'scripts'/HELPER)+';.',
                        'windows/pc_share.py'], cwd=ROOT, check=True)
        shutil.copytree(work/'bin'/'HandyPC', package,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        subprocess.run([package/'HandyPC.exe','--self-test'], cwd=package, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=45)
        sources(package)
        paths = sorted(p for p in package.rglob('*') if p.is_file())
        forbidden = {'targets.json', 'pc-authorized.json', 'pc-peers.json', 'paired-state.json'}
        if any(p.name.lower() in forbidden or p.suffix.lower() in {'.key','.pem','.pfx','.log'} for p in paths):
            raise ValueError('Unexpected private content in staging tree')
        manifest = package/'SHA256SUMS.txt'
        manifest.write_text(''.join(f'{sha(f)}  {f.relative_to(package).as_posix()}\n' for f in paths),
                            encoding='utf-8', newline='\n')
        staged_zip = work/archive.name
        with zipfile.ZipFile(staged_zip, 'x', zipfile.ZIP_DEFLATED) as dest:
            for file in [*paths, manifest]:
                dest.write(file, file.relative_to(work).as_posix())
        with zipfile.ZipFile(staged_zip) as src:
            if src.testzip() or len(src.namelist()) != len(paths)+1:
                raise RuntimeError('Archive verification failed')
        package.rename(output)
        staged_zip.rename(archive)
        print(sha(archive), archive.name, flush=True)


if __name__ == '__main__':
    package()
