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


def test_existing_destination_is_never_published(tmp_path):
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


def test_ios_15_deployment_agrees_across_app_core_and_fixtures():
    root = mobile.ROOT
    for file in ["AppleApp/project.yml", "scripts/touch-ui/project.yml"]:
        assert 'iOS: "15.0"' in (root / file).read_text(encoding="utf-8")
    project = (root / "AppleApp/Handy.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    values = [line.split("=")[-1].strip() for line in project.splitlines() if "IPHONEOS_DEPLOYMENT_TARGET =" in line]
    assert values == ["15.0;", "15.0;"]
    assert ".iOS(.v15)" in (root / "ipad/Package.swift").read_text(encoding="utf-8")
    assert "-apple-ios15.0-macabi" in (root / "scripts/check-mobile-layout.py").read_text(encoding="utf-8")
    smoke = (root / "scripts/check-apple.sh").read_text(encoding="utf-8")
    assert "-apple-ios15.0-simulator" in smoke and "-typecheck AppleApp/Handy/*.swift" in smoke


def test_address_scoped_route_control_is_available_on_ipad():
    source = (mobile.ROOT / "AppleApp/Handy/HandyApp.swift").read_text("utf8")
    before = source.index("destination\n", source.index('Section("被控电脑")'))
    route = source.index('connection.preferDirect', before)
    assert '#if os(macOS)' not in source[before:route]
    assert 'if remote.supportsDirect' in source[before:route]
    remote = (mobile.ROOT / "AppleApp/Handy/Remote.swift").read_text("utf8")
    assert '@Published var preferDirect = false' in remote
    assert 'preferDirect && supportsDirect ? .preferDirect : .system' in remote


def test_camera_metadata_scanner_for_hardware_without_visionkit():
    setup = (mobile.ROOT / "AppleApp/Handy/DeviceSetup.swift").read_text("utf8")
    assert "if #available(iOS 16, *), DataScannerViewController.isSupported {" in setup
    assert "!DataScannerViewController.isSupported" not in setup
    assert "CameraInvitationScanner { value in finishScan(value, id: id) }" in setup
    assert "AVCaptureDevice.requestAccess(for: .video)" in setup


def test_mobile_validation_can_run_without_signing_or_devices(monkeypatch):
    builds = []
    monkeypatch.setattr(mobile.subprocess, "run", lambda args, check: builds.append(args))
    monkeypatch.setattr(mobile, "signer", lambda *_: pytest.fail("no certificate access"))
    results = []
    monkeypatch.setattr(mobile, "check_info", lambda app, version: results.append((app, version)))
    mobile.check_target("39")
    assert len(builds) == 1
    args = builds[0]
    assert args[args.index("-scheme") + 1] == "HandyMobile"
    assert "generic/platform=iOS" in args and "CODE_SIGNING_ALLOWED=NO" in args
    assert args[args.index("-jobs") + 1] == "1"
    assert "OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1" in args
    assert "SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO" in args
    assert not any("allowProvisioning" in a or "install" in a or "DEPLOYMENT_TARGET" in a for a in args)
    assert results[0][0].name == "HandyMobile.app" and results[0][1] == "39"


def test_ios15_universal_info_and_binary_must_agree(tmp_path, monkeypatch):
    app = tmp_path / "HandyMobile.app"
    app.mkdir()
    plist = app / "Info.plist"
    info = {"CFBundleIdentifier": APP, "CFBundleExecutable": "HandyMobile", "CFBundleVersion": "39",
            "UIDeviceFamily": [1, 2], "MinimumOSVersion": "15.0", "CFBundleSupportedPlatforms": ["iPhoneOS"]}

    def check_binary(args, **kwargs):
        assert args[-1] == str(app / "HandyMobile")
        return "Load command 8\n     cmd LC_BUILD_VERSION\n  platform IOS\n     minos 15.0\n       sdk 26.2\n"
    monkeypatch.setattr(mobile.subprocess, "check_output", check_binary)
    plist.write_bytes(plistlib.dumps(info))
    mobile.check_info(app, "39")
    for key, value in [("CFBundleVersion", "38"), ("UIDeviceFamily", [1]), ("MinimumOSVersion", "16.0"),
                       ("MinimumOSVersion", "15.1"), ("CFBundleSupportedPlatforms", ["iPhoneSimulator"]),
                       ("CFBundleIdentifier", "wrong")]:
        plist.write_bytes(plistlib.dumps(dict(info, **{key: value})))
        with pytest.raises(ValueError):
            mobile.check_info(app, "39")
    plist.write_bytes(plistlib.dumps(info))
    for version in ("", "platform IOSSIMULATOR\nminos 15.0", "platform IOS\nminos 16.0",
                    "platform IOS\nminos 15.1", "platform IOS\nminos 15.0\nplatform IOS\nminos 16.0"):
        monkeypatch.setattr(mobile.subprocess, "check_output", lambda *a, **kw: version)
        with pytest.raises(ValueError):
            mobile.check_info(app, "39")


def test_device_speech_archive_must_not_raise_the_os_floor():
    old = "cmd LC_VERSION_MIN_IPHONEOS\ncmdsize 16\nversion 12.2\nsdk 16.2\n"
    active = "cmd LC_BUILD_VERSION\ncmdsize 32\nplatform 2\nminos 15.0\nsdk 26.2\n"
    mobile.check_voice_objects((old + active).splitlines())
    for newer in ["", old.replace("12.2", "15.0.1"), active.replace("15.0", "15.4"),
                  active.replace("platform 2", "platform 7"), old + active.replace("15.0", "16.0")]:
        with pytest.raises(ValueError):
            mobile.check_voice_objects(newer.splitlines())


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
