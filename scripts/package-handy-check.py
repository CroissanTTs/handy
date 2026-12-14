"""Build a local Windows test-only distribution. Never starts a listener."""
from hashlib import sha256
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
NAME = 'HandyCheck-Windows-v0.10.14-r4'
HELPER = 'handy-check-temporary.ps1'
MODULES = ('pc_check_window', 'pc_check_firewall', 'pc_synthetic_host')
EXCLUDE = ('numpy', 'matplotlib', 'scipy', 'torch', 'pandas', 'IPython', 'pytest',
           'windows.office_capture', 'windows.office_display', 'windows.office_dxgi',
           'windows.pc_clipboard', 'windows.host')


def copy_sources(target):
    files = ['LICENSE', 'requirements-build.txt', 'scripts/package-handy-check.py',
             'scripts/' + HELPER, 'scripts/read-handy-check.ps1', 'docs/handy-check.md']
    files += ['tests/' + mod + '.py' for mod in MODULES]
    files += ['windows/' + path.name for path in (ROOT/'windows').glob('*.py')]
    for name in ('PyAV-FFmpeg-NOTICES.md', 'PyAV-LICENSE.txt'):
        files.append('third_party/' + name)
    for name in files:
        dst = target/'source'/name
        dst.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(ROOT/name, dst)
    shutil.copy2(ROOT/'LICENSE', target/'LICENSE')
    shutil.copy2(ROOT/'docs'/'handy-check.md', target/'README.md')
    for package in ('pillow', 'PyInstaller', 'cryptography', 'cffi', 'pycparser',
                    'typing-extensions', 'av', 'packaging', 'setuptools'):
        dist = metadata.distribution(package)
        for file in dist.files or ():
            if '.dist-info/' not in file.as_posix():
                continue
            if any(term in file.name.upper() for term in ('LICENSE', 'COPYING', 'NOTICE')):
                src = Path(dist.locate_file(file))
                if src.is_file():
                    dest = target/'third_party'/'python'/package/file.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)


def package():
    if sys.platform != 'win32':
        raise RuntimeError('Windows required')
    output = ROOT/'dist'/NAME
    archive = output.with_name(NAME + '.zip')
    if output.exists() or archive.exists():
        raise FileExistsError('Use a clean build directory. Existing deliveries are left intact.')
    output.parent.mkdir(exist_ok=True)
    (ROOT/'.cache').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pattern-', dir=ROOT/'.cache') as scratch:
        scratch = Path(scratch)
        compiled = scratch/'bin'/'HandyCheck'
        exclusions = [arg for name in EXCLUDE for arg in ('--exclude-module', name)]
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--onedir', '--windowed', '--name', 'HandyCheck',
                        '--paths', str(ROOT), '--distpath', str(scratch/'bin'), '--specpath', str(scratch),
                        '--workpath', str(scratch/'work'), *exclusions, '--collect-all', 'av',
                        '--add-data', str(ROOT/'scripts'/HELPER) + ';.', 'tests/pc_check_window.py'],
                       cwd=ROOT, check=True)
        stage = scratch/NAME
        shutil.copytree(compiled, stage, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        subprocess.run([stage/'HandyCheck.exe', '--self-test'], cwd=stage,
                       creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=45)
        copy_sources(stage)
        paths = sorted(f for f in stage.rglob('*') if f.is_file())
        forbidden = {'targets.json', 'pc-authorized.json', 'pc-peers.json', 'paired-state.json'}
        if any(f.name.lower() in forbidden or f.suffix.lower() in {'.key', '.pem', '.pfx', '.log'} for f in paths):
            raise RuntimeError('Unexpected private file in package')
        manifest = stage/'SHA256SUMS.txt'
        manifest.write_text(''.join(f'{sha256(f.read_bytes()).hexdigest()}  {f.relative_to(stage).as_posix()}\n'
                                    for f in paths), encoding='utf-8')
        temp_zip = scratch/archive.name
        with zipfile.ZipFile(temp_zip, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=4) as z:
            for item in paths + [manifest]:
                z.write(item, item.relative_to(scratch).as_posix())
        with zipfile.ZipFile(temp_zip) as z:
            if z.testzip() is not None:
                raise RuntimeError('Archive integrity check failed')
        stage.rename(output)
        temp_zip.rename(archive)
        print(archive.name, sha256(archive.read_bytes()).hexdigest())


if __name__ == '__main__':
    package()
