import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('prepare', Path(__file__).parents[1] / 'scripts/prepare.py')
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


@pytest.fixture
def source(tmp_path):
    repo = tmp_path / 'android'
    repo.mkdir()
    git(repo, 'init', '-q')
    git(repo, 'config', 'user.email', 'test@example.invalid')
    git(repo, 'config', 'user.name', 'Test')
    (repo / 'a.txt').write_text('base\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'base')
    commit = git(repo, 'rev-parse', 'HEAD')
    (repo / 'a.txt').write_text('patched\n', encoding='utf-8')
    patch = tmp_path / 'change.patch'
    patch.write_bytes(subprocess.check_output(['git', '-C', str(repo), 'diff', '--binary', 'HEAD']))
    (repo / 'a.txt').write_text('base\n', encoding='utf-8')
    return repo, commit, patch


def test_patch_applies_and_is_idempotent(source):
    repo, commit, patch = source
    prepare.apply_patch(repo, commit, patch)
    prepare.apply_patch(repo, commit, patch)
    assert (repo / 'a.txt').read_text() == 'patched\n'


def test_source_only_restores_patched_tree_without_binary_inputs(source, monkeypatch):
    repo, commit, patch = source
    git(repo, 'tag', 'v1', commit)
    upstream = repo.rename(repo.parent / 'upstream')
    (upstream / 'a.txt').write_text('newer upstream\n', encoding='utf-8')
    git(upstream, 'commit', '-qam', 'later version')
    lock = {'androidSource': {'url': upstream.as_uri(), 'tag': 'v1',
                              'commit': commit, 'patch': patch.name},
            'downloads': {'test': {'file': 'must-not-download'}}}
    (repo.parent / 'dependencies.lock.json').write_text(json.dumps(lock), encoding='utf-8')
    monkeypatch.setattr(prepare, 'download', lambda *a: pytest.fail('binary download'))
    for _ in range(2):
        prepare.prepare(root=repo.parent, android_source_only=True)
    assert git(repo, 'rev-parse', 'HEAD') == commit
    assert git(repo, 'rev-parse', '--is-shallow-repository') == 'true'
    assert (repo / 'a.txt').read_text(encoding='utf-8') == 'patched\n'
    assert not (repo.parent / '.cache').exists()
    with pytest.raises(ValueError):
        prepare.prepare(root=repo.parent, android_source_only=True, downloads_only=True)


def test_refuses_extra_changes_without_overwriting(source):
    repo, commit, patch = source
    prepare.apply_patch(repo, commit, patch)
    (repo / 'a.txt').write_text('my work\n', encoding='utf-8')
    with pytest.raises(RuntimeError, match='unexpected|Unexpected'):
        prepare.apply_patch(repo, commit, patch)
    assert (repo / 'a.txt').read_text() == 'my work\n'


def test_refuses_untracked_source_but_allows_generated_files(source):
    repo, commit, patch = source
    prepare.apply_patch(repo, commit, patch)
    generated = repo / 'app/libs/bcprov-jdk18on-1.85.2.jar'
    generated.parent.mkdir(parents=True)
    generated.write_bytes(b'generated')
    prepare.apply_patch(repo, commit, patch)
    extra = repo / 'my-source.java'
    extra.write_text('keep this', encoding='utf-8')
    with pytest.raises(RuntimeError, match='unexpected|Unexpected'):
        prepare.apply_patch(repo, commit, patch)
    assert extra.read_text() == 'keep this'


def test_bad_cached_download_is_rejected(tmp_path):
    target = tmp_path / 'cache.bin'
    target.write_bytes(b'wrong')
    with pytest.raises(ValueError, match='SHA256'):
        prepare.download({'url': 'https://invalid.example/file', 'sha256': hashlib.sha256(b'right').hexdigest()}, target)
    assert target.read_bytes() == b'wrong'


def test_new_source_in_patch_is_checked_on_repeat(source):
    repo, commit, patch = source
    (repo / 'a.txt').write_text('patched\n', encoding='utf-8')
    added = repo / 'new.java'
    added.write_text('class New {}\n', encoding='utf-8')
    git(repo, 'add', '-N', 'new.java')
    patch.write_bytes(subprocess.check_output(['git', '-C', str(repo), 'diff', '--binary', 'HEAD']))
    git(repo, 'reset', '--', 'new.java')
    added.unlink()
    (repo / 'a.txt').write_text('base\n', encoding='utf-8')
    prepare.apply_patch(repo, commit, patch)
    prepare.apply_patch(repo, commit, patch)
    assert added.read_text() == 'class New {}\n'
    added.write_text('my unsaved work\n', encoding='utf-8')
    with pytest.raises(RuntimeError, match='unexpected|Unexpected'):
        prepare.apply_patch(repo, commit, patch)
    assert added.read_text() == 'my unsaved work\n'
