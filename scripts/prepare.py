"""Fetch pinned upstream inputs without resetting user files. Python stdlib only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windows.host_core import safe_extract, verify_digest


def git(repo, *args, env=None, check=True):
    result = subprocess.run(['git', '-C', str(repo), *args], env=env,
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or 'Git command failed')
    return result


def generated(name):
    name = name.replace('\\', '/')
    return (name == 'local.properties' or name == 'app/libs/bcprov-jdk18on-1.85.2.jar'
            or name.startswith(('app/src/main/jniLibs/', '.gradle/', 'app/build/', 'build/')))


def apply_patch(repo, commit, patch):
    """Compare worktree against an isolated expected index before any mutation."""
    repo, patch = Path(repo), Path(patch).resolve()
    if git(repo, 'rev-parse', 'HEAD').stdout.strip() != commit:
        raise RuntimeError('Unexpected Android revision; use a separate clean checkout. No reset was performed.')
    if not patch.is_file():
        raise RuntimeError(f'Missing source patch: {patch}')
    with tempfile.TemporaryDirectory(prefix='lanremote-index-') as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / 'index'))
        git(repo, 'read-tree', 'HEAD', env=env)
        git(repo, 'apply', '--cached', '--whitespace=nowarn', str(patch), env=env)
        expected_names = set(git(repo, 'diff', '--cached', '--name-only', 'HEAD', env=env).stdout.splitlines())
        untracked = git(repo, 'ls-files', '--others', '--exclude-standard').stdout.splitlines()
        extra = [name for name in untracked if name not in expected_names and not generated(name)]
        if extra:
            raise RuntimeError('Unexpected untracked Android source: ' + ', '.join(extra[:10]))
        # An already applied patch must match in full, including new source files.
        exact = git(repo, 'diff', '--quiet', '--ignore-submodules=none', env=env, check=False).returncode == 0
        if exact:
            return
        clean = git(repo, 'diff', '--quiet', 'HEAD', '--ignore-submodules=none', check=False).returncode == 0
        source_untracked = [name for name in untracked if not generated(name)]
        if not clean or source_untracked:
            raise RuntimeError('Unexpected Android source changes; preserve your work in another checkout. No reset was performed.')
        git(repo, 'apply', '--check', str(patch))
        git(repo, 'apply', '--whitespace=nowarn', str(patch))
        if git(repo, 'diff', '--quiet', '--ignore-submodules=none', env=env, check=False).returncode:
            raise RuntimeError('Applied patch did not match expected tree')


def download(entry, target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        verify_digest(target, entry['sha256'])
        return target
    # Named temporary file avoids replacing any user or cached file on failed download.
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.download', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            request = urllib.request.Request(entry['url'], headers={'User-Agent': 'LANRemote-prepare/0.1'})
            with urllib.request.urlopen(request, timeout=90) as response:
                shutil.copyfileobj(response, stream)
            stream.close()
            verify_digest(temporary, entry['sha256'])
            if target.exists():
                verify_digest(target, entry['sha256'])
            else:
                temporary.rename(target)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)
    return target


def prepare(root=ROOT, downloads_only=False, android_source_only=False):
    if downloads_only and android_source_only:
        raise ValueError('Choose one preparation mode')
    root = Path(root).resolve()
    lock = json.loads((root / 'dependencies.lock.json').read_text(encoding='utf-8'))
    cache = root / '.cache'
    if not android_source_only:
        inputs = {name: download(entry, cache / entry['file']) for name, entry in lock['downloads'].items()}
    if downloads_only:
        return
    source = lock['androidSource']
    repo = root / 'android'
    if not repo.exists():
        # Only download the selected release. Still require its exact pinned commit.
        subprocess.run(['git', 'clone', '--no-checkout', '--depth', '1',
                        '--branch', source['tag'], source['url'], str(repo)], check=True)
        git(repo, 'checkout', '--detach', source['commit'])
    elif not (repo / '.git').exists():
        raise RuntimeError('android/ exists but is not the expected Git checkout; no files changed')
    apply_patch(repo, source['commit'], root / source['patch'])
    # Gitlinks in the locked commit pin all recursive native sources.
    git(repo, 'submodule', 'update', '--init', '--recursive', '--depth', '1')
    if android_source_only:
        print('Android sources ready in android/. No APK, JAR or Windows package downloaded.')
        return
    with zipfile.ZipFile(inputs['moonlight']) as apk:
        for abi in ('arm64-v8a', 'armeabi-v7a', 'x86', 'x86_64'):
            libs = [name for name in apk.namelist() if name.startswith(f'lib/{abi}/') and name.endswith('.so')]
            if not libs or f'lib/{abi}/libmoonlight-core.so' not in libs:
                raise RuntimeError(f'Official APK missing native libraries: {abi}')
            destination = repo / 'app/src/main/jniLibs' / abi
            destination.mkdir(parents=True, exist_ok=True)
            for name in libs:
                (destination / Path(name).name).write_bytes(apk.read(name))
    libraries = repo / 'app/libs'
    libraries.mkdir(parents=True, exist_ok=True)
    shutil.copy2(inputs['bcprov'], libraries / inputs['bcprov'].name)
    sunshine = cache / 'sunshine'
    # Never unpack over a previously run Sunshine tree (it may contain private state).
    if not sunshine.exists():
        safe_extract(inputs['sunshine'], sunshine)
    if not (sunshine / 'Sunshine/sunshine.exe').is_file():
        raise RuntimeError('Sunshine extraction is incomplete; preserve it and choose a clean .cache/sunshine directory')
    print('Prepared locked Android sources, official JNI libraries, local bcprov and Sunshine.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--downloads-only', action='store_true')
    mode.add_argument('--android-source-only', action='store_true',
                      help='Restore the pinned Android source and submodules only (e.g. on macOS).')
    args = parser.parse_args()
    try:
        prepare(downloads_only=args.downloads_only, android_source_only=args.android_source_only)
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Prepare failed: {error}')
