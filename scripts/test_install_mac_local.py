"""Exercise installs on disposable bundles. No system grants or running app changes."""
import importlib.util
from pathlib import Path
import plistlib
import sys

import pytest


spec = importlib.util.spec_from_file_location("install_mac", Path(__file__).with_name("install-mac-local.py"))
mac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mac)
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS ditto and renamex_np")


def bundle(app, version=2, *, identifier="org.lanremote.handy.mac", identity=b"test", body=b"data"):
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": identifier, "CFBundleVersion": str(version),
        "CFBundlePackageType": "APPL", "CFBundleExecutable": "HandyMac"}))
    (contents / "signer").write_bytes(identity)
    (app / mac.EXECUTABLE).write_bytes(body)
    return app


@pytest.fixture
def pair(tmp_path, monkeypatch):
    def signature(app):
        return (app / "Contents/signer").read_bytes(), (app / mac.EXECUTABLE).read_bytes()

    monkeypatch.setattr(mac, "signature", signature)
    monkeypatch.setattr(mac, "running", lambda app: False)
    return bundle(tmp_path / "export" / mac.NAME), tmp_path / "Applications" / mac.NAME


def test_preview_never_writes_and_first_install_is_repeatable(pair):
    source, target = pair
    mac.install(source, target, 2)
    assert not target.parent.exists()
    mac.install(source, target, 2, apply=True)
    assert mac.inspect(source) == mac.inspect(target)
    before = target.stat().st_ino
    mac.install(source, target, 2, apply=True)
    assert target.stat().st_ino == before


def test_upgrade_replaces_only_selected_app(pair):
    source, target = pair
    bundle(target, 1, body=b"old")
    neighbor = bundle(target.parent / "Other.app")
    mac.install(source, target, 2, apply=True)
    assert mac.inspect(source) == mac.inspect(target)
    assert set(target.parent.iterdir()) == {neighbor, target}


@pytest.mark.parametrize("args", [
    dict(identifier="other.app", version=1), dict(version=3), dict(version=2, body=b"other"),
    dict(version=1, identity=b"other"), dict(version="1.0")])
def test_downgrade_different_app_rebuild_or_identity_never_replaced(pair, args):
    source, target = pair
    bundle(target, **args)
    before = target.stat().st_ino
    with pytest.raises(ValueError):
        mac.install(source, target, 2, apply=True)
    assert target.stat().st_ino == before


def test_symlink_source_destination_and_parent_rejected(pair, tmp_path):
    source, target = pair
    target.parent.mkdir()
    target.symlink_to(source)
    with pytest.raises(ValueError):
        mac.install(source, target, 2, apply=True)
    other = tmp_path / "other" / mac.NAME
    with pytest.raises(ValueError):
        mac.install(target, other, 2, apply=True)
    other.parent.symlink_to(target.parent)
    with pytest.raises(ValueError):
        mac.install(source, other, 2, apply=True)
    assert target.is_symlink()


def test_export_version_and_executable_checked(pair):
    source, target = pair
    with pytest.raises(ValueError):
        mac.install(source, target, 3, apply=True)
    (source / mac.EXECUTABLE).unlink()
    with pytest.raises(ValueError):
        mac.install(source, target, 2, apply=True)
    assert not target.parent.exists()


def test_running_during_staging_rejected(pair, monkeypatch):
    source, target = pair
    bundle(target, 1)
    checks = iter([False, True])
    monkeypatch.setattr(mac, "running", lambda app: next(checks))
    with pytest.raises(ValueError):
        mac.install(source, target, 2, apply=True)
    assert mac.inspect(target)[0] == 1


@pytest.mark.parametrize("step", ["stage", "destination", "verify"])
def test_changes_during_install_do_not_destroy_previous_bundle(pair, monkeypatch, step):
    source, target = pair
    bundle(target, 1)
    original = mac.signature

    def signature(app):
        if app not in (source, target):
            if step == "stage":
                return b"test", b"modified"
            if step == "destination":
                (target / mac.EXECUTABLE).write_bytes(b"changed")
        if step == "verify" and app == target and mac.inspect_version(app) == 2:
            raise ValueError("synthetic post-install verification failed")
        return original(app)

    monkeypatch.setattr(mac, "signature", signature)
    with pytest.raises(ValueError):
        mac.install(source, target, 2, apply=True)
    assert mac.inspect_version(target) == 1
    assert (target / mac.EXECUTABLE).read_bytes() == (b"changed" if step == "destination" else b"data")
    assert list(target.parent.iterdir()) == [target]


def test_first_install_failed_verification_leaves_no_invalid_app(pair, monkeypatch):
    source, target = pair
    original = mac.signature

    def signature(app):
        if app == target:
            raise ValueError("invalid installed copy")
        return original(app)

    monkeypatch.setattr(mac, "signature", signature)
    with pytest.raises(ValueError, match="invalid installed copy"):
        mac.install(source, target, 2, apply=True)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []
    assert mac.inspect_version(source) == 2


def test_failed_rollback_preserves_recoverable_backup(pair, monkeypatch, capsys):
    source, target = pair
    bundle(target, 1, body=b"old")
    original = mac.signature
    rename = mac.rename

    def signature(app):
        if app == target and mac.inspect_version(app) == 2:
            raise ValueError("invalid installed copy")
        return original(app)

    def fail_restore(src, dst, swap):
        if src == target:
            raise OSError("rollback failed")
        rename(src, dst, swap)

    monkeypatch.setattr(mac, "signature", signature)
    monkeypatch.setattr(mac, "rename", fail_restore)
    with pytest.raises(OSError, match="rollback failed"):
        mac.install(source, target, 2, apply=True)
    saved, = target.parent.glob(".Handy-*/HandyMac.app")
    assert mac.inspect_version(saved) == 1
    assert (saved / mac.EXECUTABLE).read_bytes() == b"old"
    assert "保留旧版" in capsys.readouterr().err
