"""Synthetic provisioning records only. No user keychain or device queries."""
from copy import deepcopy
import datetime as dt
import importlib.util
from pathlib import Path
import plistlib

import pytest


spec = importlib.util.spec_from_file_location("local_mobile", Path(__file__).with_name("build-mobile-local.py"))
mobile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mobile)

TEAM = "TEAMTEST01"
LEAF = b"synthetic leaf"
APP = "org.lanremote.handy.mobile"
NOW = dt.datetime(2030, 6, 10)
UUID = "11111111-2222-3333-4444-555555555555"


def fixture(pattern="*", **kwargs):
    return dict({"UUID": UUID, "TeamIdentifier": [TEAM], "Platform": ["iOS"],
                 "ProvisionedDevices": ["synthetic"], "DeveloperCertificates": [LEAF],
                 "ExpirationDate": NOW + dt.timedelta(days=1),
                 "Entitlements": {"application-identifier": TEAM + "." + pattern,
                                  "com.apple.developer.team-identifier": TEAM, "get-task-allow": True}},
                **kwargs)


@pytest.mark.parametrize("pattern", ["*", "org.*", "org.lanremote.*", APP])
def test_accepts_authorized_profiles_only(pattern):
    p = fixture(pattern)
    assert mobile.select([p], TEAM, LEAF, NOW) == p
    for team, leaf in [("OTHER00000", LEAF), (TEAM, b"different")]:
        with pytest.raises(ValueError):
            mobile.select([p], team, leaf, NOW)


def test_uses_most_specific_match_without_guessing_between_profiles():
    exact = fixture(APP, UUID="11111111-2222-3333-4444-555555555566")
    narrow = fixture("org.lanremote.*", UUID="11111111-2222-3333-4444-555555555577")
    assert mobile.select([narrow, fixture(), exact], TEAM, LEAF, NOW) == exact
    assert mobile.select([fixture(), narrow], TEAM, LEAF, NOW) == narrow
    second = fixture(APP, UUID="11111111-2222-3333-4444-555555555588")
    with pytest.raises(ValueError):
        mobile.select([second, exact], TEAM, LEAF, NOW)


def test_rejects_other_apps_expired_distribution_malformed_and_unregistered_profiles():
    for record in [fixture("org.not-handy.*"), fixture("org.lanremote.handy.mac"),
                   fixture("org.*.handy.mobile"), fixture("org.lan*"), fixture(UUID="../bad"),
                   fixture(Platform=["OSX"]), fixture(ExpirationDate=NOW), fixture(ProvisionedDevices=[]),
                   fixture(DeveloperCertificates=[]), fixture(ProvisionsAllDevices=True), {}, None]:
        with pytest.raises(ValueError):
            mobile.select([record], TEAM, LEAF, NOW)
    for key, value in [("get-task-allow", False), ("get-task-allow", 1),
                       ("com.apple.developer.team-identifier", "OTHER00000"),
                       ("application-identifier", "OTHER00000.*")]:
        record = fixture()
        record["Entitlements"][key] = value
        with pytest.raises(ValueError):
            mobile.select([record], TEAM, LEAF, NOW)


def test_only_builds_local_release_for_both_families_without_registration():
    args = mobile.build_args(TEAM, fixture(), "derived")
    assert args[args.index("-jobs") + 1] == "1"
    assert args[args.index("-parallel-testing-enabled") + 1] == "NO"
    assert args[args.index("-configuration") + 1] == "Release"
    assert args[args.index("-scheme") + 1] == "HandyMobile"
    assert "CODE_SIGN_STYLE=Manual" in args and "PROVISIONING_PROFILE_SPECIFIER=" + UUID in args
    assert not any("allowProvisioning" in arg for arg in args)
    assert any("-num-threads 1" in arg and "-j1" in arg for arg in args)
    assert not any("install" in arg for arg in args)


def test_managed_profile_uses_local_xcode_selection_and_no_enrollment():
    args = mobile.build_args(TEAM, fixture(IsXcodeManaged=True), "derived")
    assert "CODE_SIGN_STYLE=Automatic" in args and "DEVELOPMENT_TEAM=" + TEAM in args
    assert not any("PROVISIONING_PROFILE" in arg or "allowProvisioning" in arg for arg in args)


def test_mismatched_export_or_existing_destination_is_never_published(tmp_path):
    target = tmp_path / "HandyMobile.app"
    mobile.require_empty(target)
    target.mkdir()
    original = target / "test.file"
    original.write_bytes(b"keep")
    with pytest.raises(ValueError):
        mobile.require_empty(target)
    assert original.read_bytes() == b"keep"
    link = tmp_path / "linked.app"
    link.symlink_to(tmp_path / "missing", target_is_directory=True)
    with pytest.raises(ValueError):
        mobile.require_empty(link)
    info = {"CFBundleIdentifier": APP, "CFBundleExecutable": "HandyMobile", "CFBundleVersion": "38",
            "UIDeviceFamily": [1, 2], "MinimumOSVersion": "16.0", "CFBundleSupportedPlatforms": ["iPhoneOS"]}
    (target / "Info.plist").write_bytes(plistlib.dumps(info))
    mobile.check_info(target, "38")
    for key, value in [("CFBundleVersion", "37"), ("UIDeviceFamily", [1]),
                       ("CFBundleSupportedPlatforms", ["iPhoneSimulator"]), ("CFBundleIdentifier", "wrong")]:
        other = deepcopy(info)
        other[key] = value
        (target / "Info.plist").write_bytes(plistlib.dumps(other))
        with pytest.raises(ValueError):
            mobile.check_info(target, "38")


def test_export_checks_machine_readable_entitlements_and_exact_embedded_profile(tmp_path, monkeypatch):
    approved = fixture()
    embedded = deepcopy(approved)
    entitlements = {"application-identifier": TEAM + "." + APP, "com.apple.developer.team-identifier": TEAM}
    monkeypatch.setattr(mobile, "check_info", lambda *_: None)
    monkeypatch.setattr(mobile, "utc_now", lambda: NOW)
    monkeypatch.setattr(mobile, "signer", lambda _: (TEAM, LEAF))
    monkeypatch.setattr(mobile, "read_profile", lambda _: embedded)

    def codesign(args, **kwargs):
        assert "--entitlements" in args
        return plistlib.dumps(entitlements) if "--xml" in args else b"[Dict]\n"

    monkeypatch.setattr(mobile.subprocess, "check_output", codesign)
    mobile.verify_export(tmp_path, "38", (TEAM, LEAF), approved)
    entitlements["application-identifier"] = TEAM + ".*"
    with pytest.raises(ValueError):
        mobile.verify_export(tmp_path, "38", (TEAM, LEAF), approved)
    entitlements["application-identifier"] = TEAM + "." + APP
    embedded["UUID"] = "11111111-2222-3333-4444-555555555599"
    with pytest.raises(ValueError):
        mobile.verify_export(tmp_path, "38", (TEAM, LEAF), approved)
    with pytest.raises(ValueError):
        mobile.verify_export(tmp_path, "38", (TEAM, b"different certificate"), approved)
