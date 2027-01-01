"""Synthetic provisioning and device records only. No keychain or live queries."""
from copy import deepcopy
import datetime as dt
import importlib.util
import json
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


def test_preview_build_uses_only_the_existing_preview_identifier():
    preview = APP + ".preview"
    standard_profile, preview_profile = fixture(APP), fixture(preview)
    candidates = [standard_profile, preview_profile, fixture("*")]
    assert mobile.select(candidates, TEAM, LEAF, NOW) is standard_profile
    assert mobile.select(candidates, TEAM, LEAF, NOW, preview) is preview_profile
    with pytest.raises(ValueError):
        mobile.select([standard_profile], TEAM, LEAF, NOW, preview)
    args = mobile.build_args(TEAM, preview_profile, "derived", preview=True)
    assert "PRODUCT_BUNDLE_IDENTIFIER=" + preview in args
    assert not any("CFBundleDisplayName" in arg for arg in args)
    assert not any("allowProvisioning" in a or "install" in a or "DEPLOYMENT_TARGET" in a for a in args)
    assert args[args.index("-jobs") + 1] == "1"
    assert args[args.index("-parallel-testing-enabled") + 1] == "NO"
    assert not any("PRODUCT_BUNDLE_IDENTIFIER" in a for a in mobile.build_args(TEAM, standard_profile, "derived"))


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
    build = (root / "scripts/mobile-lab/build.py").read_text(encoding="utf-8")
    assert "-apple-ios15.0-macabi" in build.split("def catalyst(", 1)[1].split("\ndef ", 1)[0]
    for file in ["scripts/check-mobile-layout.py", "scripts/check-apple-windows.py"]:
        assert "with catalyst(link=" in (root / file).read_text(encoding="utf-8")
    smoke = (root / "scripts/check-apple.sh").read_text(encoding="utf-8")
    assert "-apple-ios15.0-simulator" in smoke and "-typecheck AppleApp/Handy/*.swift" in smoke


def test_address_scoped_route_control_is_available_on_ipad():
    source = (mobile.ROOT / "AppleApp/Handy/ComputerHome.swift").read_text("utf8")
    assert "destination(width: width, short: compact)" in source
    # The compact form hides unsupported paths. Tablet detail keeps the same
    # preference visible but disabled while explaining system routing.
    compact = source.split("private func destination(", 1)[1].split("\n    }", 1)[0]
    assert "routeOptions" in (line.strip() for line in compact.splitlines())
    wide = source.split("private func tabletHome(", 1)[1].split("\n    }", 1)[0]
    assert "TabletDestination(" in wide and "remote: remote, item: item" in wide
    tablet = (mobile.ROOT / "AppleApp/Handy/TabletHome.swift").read_text("utf8")
    detail = tablet.split("struct TabletDestination", 1)[1]
    assert "direct" in (line.strip() for line in detail.splitlines())
    direct = detail.split("private var direct:", 1)[1].split("\n    }", 1)[0]
    assert "isOn: $remote.preferDirect" in direct and ".disabled(!remote.supportsDirect)" in direct
    assert "connection.preferDirect" in direct and "tabletDirect" in direct
    options = source.split("private var routeOptions:", 1)[1].split("\n    }", 1)[0]
    before, route = options.split("if remote.supportsDirect {", 1)
    toggle = route.split('connection.preferDirect', 1)
    assert len(toggle) == 2 and '#if os(macOS)' not in before + toggle[0]
    assert 'isOn: $remote.preferDirect' in toggle[0]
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


@pytest.mark.parametrize("identifier", [APP, APP + ".preview"])
@pytest.mark.parametrize("version", ["103", "104"])
def test_new_exports_have_a_stable_home_screen_name(tmp_path, monkeypatch, identifier, version):
    info = dict(CFBundleIdentifier=identifier, CFBundleExecutable="HandyMobile", CFBundleVersion=version,
                UIDeviceFamily=[1, 2], MinimumOSVersion="15.0", CFBundleSupportedPlatforms=["iPhoneOS"])
    monkeypatch.setattr(mobile.subprocess, "check_output", lambda *a, **kw: "platform IOS\nminos 15.0\n")
    plist = tmp_path / "Info.plist"
    plist.write_bytes(plistlib.dumps(dict(info, CFBundleDisplayName="Handy")))
    mobile.check_info(tmp_path, version, identifier)
    for name in ("Handy " + version, "Handy 102", "HandyMobile", ""):
        plist.write_bytes(plistlib.dumps(dict(info, CFBundleDisplayName=name)))
        with pytest.raises(ValueError):
            mobile.check_info(tmp_path, version, identifier)


def test_ios15_universal_info_and_binary_must_agree(tmp_path, monkeypatch):
    app = tmp_path / "HandyMobile.app"
    app.mkdir()
    plist = app / "Info.plist"
    info = {"CFBundleIdentifier": APP, "CFBundleExecutable": "HandyMobile", "CFBundleVersion": "39",
            "CFBundleDisplayName": "Handy",
            "UIDeviceFamily": [1, 2], "MinimumOSVersion": "15.0", "CFBundleSupportedPlatforms": ["iPhoneOS"]}

    def check_binary(args, **kwargs):
        assert args[-1] == str(app / "HandyMobile")
        return "Load command 8\n     cmd LC_BUILD_VERSION\n  platform IOS\n     minos 15.0\n       sdk 26.2\n"
    monkeypatch.setattr(mobile.subprocess, "check_output", check_binary)
    plist.write_bytes(plistlib.dumps(info))
    mobile.check_info(app, "39")
    with pytest.raises(ValueError):
        mobile.check_info(app, "39", APP + ".preview")
    preview = dict(info, CFBundleIdentifier=APP + ".preview", CFBundleDisplayName="Handy 39")
    plist.write_bytes(plistlib.dumps(preview))
    mobile.check_info(app, "39", APP + ".preview")
    with pytest.raises(ValueError):
        mobile.check_info(app, "39")
    plist.write_bytes(plistlib.dumps(dict(preview, CFBundleDisplayName="Handy 38")))
    with pytest.raises(ValueError):
        mobile.check_info(app, "39", APP + ".preview")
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
    with pytest.raises(ValueError):
        mobile.verify_export(tmp_path, "38", (TEAM, LEAF), approved, APP + ".preview")
    entitlements["application-identifier"] = TEAM + "." + APP + ".preview"
    mobile.verify_export(tmp_path, "38", (TEAM, LEAF), approved, APP + ".preview")
    with pytest.raises(ValueError):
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


def test_device_coverage_counts_only_visible_hardware_and_never_prints_identifiers():
    phone = dict(modelCode="iPhone16,1", platform="com.apple.platform.iphoneos", simulator=False,
                 available=True, operatingSystemVersion="15.0 (example)", identifier="TEST-ONE", name="Private")
    pad = dict(phone, modelCode="iPad14,2", identifier="TEST-TWO")
    devices = [phone, dict(phone, available=False), dict(phone, simulator=True, identifier="Simulator"),
               dict(phone, modelCode="Watch7,1"), dict(phone, platform="com.apple.platform.macosx"),
               pad, dict(pad, available=False, identifier="offline"),
               dict(pad, identifier="old", operatingSystemVersion="14.8"), dict(pad, identifier="")]
    summary = mobile.device_coverage(devices, ["test-one", "old", "offline"])
    assert summary["iPhone"] == dict(ready=1, unavailable=0, old=0, missing=0, unknown=0)
    assert summary["iPad"] == dict(ready=0, unavailable=1, old=1, missing=1, unknown=1)
    assert all(sum(row.values()) == 0 for row in mobile.device_coverage([], ["test-one"]).values())
    for bad in [None, {}, [None], ["TEST-ONE"]]:
        with pytest.raises(ValueError):
            mobile.device_coverage(bad, ["test-one"])


def test_registered_offline_device_is_covered_but_not_ready():
    device = dict(modelCode="iPhone17,1", platform="com.apple.platform.iphoneos", simulator=False,
                  operatingSystemVersion="18.1", identifier="offline")
    for extra in [dict(available=False), dict(available=True, error={"description": "private"}),
                  dict(available=True, operatingSystemVersion=None)]:
        record = dict(device, **extra)
        result = mobile.device_coverage([record, record], ["offline"])
        assert result["iPhone"] == dict(ready=0, unavailable=1, old=0, missing=0, unknown=0)
        assert mobile.device_coverage([record], ["different"])["iPhone"]["missing"] == 1


def test_device_check_reads_only_verified_embedded_profile_and_local_listing(tmp_path, monkeypatch, capsys):
    bundle = tmp_path / "HandyMobile.app"
    bundle.mkdir()
    report = fixture(ProvisionedDevices=["only-here"])
    verified = []
    monkeypatch.setattr(mobile, "read_profile", lambda path: report)
    monkeypatch.setattr(mobile, "verify_export", lambda *args: verified.append(args))
    monkeypatch.setattr(mobile, "local_profiles", lambda: pytest.fail("do not substitute a local profile"))

    def listing(cmd, **kwargs):
        assert verified == [(bundle, "41", (TEAM, LEAF), report, APP)]
        assert cmd[:3] == ["xcrun", "xcdevice", "list"] and "install" not in cmd
        assert kwargs["timeout"] <= 20 and kwargs["stderr"] == mobile.subprocess.DEVNULL
        return json.dumps([dict(modelCode="iPad14,2", platform="com.apple.platform.iphoneos",
                                available=True, simulator=False, operatingSystemVersion="18.2",
                                name="Private", identifier="only-here")]).encode()

    monkeypatch.setattr(mobile.subprocess, "check_output", listing)
    mobile.check_devices(bundle, "41", (TEAM, LEAF))
    output = capsys.readouterr().out
    assert "iPad" in output and "已登记 1" in output
    assert not any(v in output for v in ("Private", "only-here", TEAM, "iPad14,2"))


def test_invalid_export_or_failed_discovery_never_reports_ready(tmp_path, monkeypatch, capsys):
    bundle = tmp_path / "HandyMobile.app"
    bundle.mkdir()
    monkeypatch.setattr(mobile, "read_profile", lambda path: fixture())
    monkeypatch.setattr(mobile, "verify_export", lambda *a: (_ for _ in ()).throw(ValueError("unverified")))
    monkeypatch.setattr(mobile.subprocess, "check_output", lambda *a, **k: pytest.fail("cannot query yet"))
    with pytest.raises(ValueError, match="unverified"):
        mobile.check_devices(bundle, "41", (TEAM, LEAF))
    monkeypatch.setattr(mobile, "verify_export", lambda *a: None)
    monkeypatch.setattr(mobile.subprocess, "check_output", lambda *a, **k: b'Private-invalid')
    with pytest.raises(ValueError, match="Xcode") as error:
        mobile.check_devices(bundle, "41", (TEAM, LEAF))
    assert "Private" not in str(error.value) and not capsys.readouterr().out


@pytest.mark.parametrize(("variant", "suffix"), [
    ("standard", ""), ("preview", "-Preview"),
])
@pytest.mark.parametrize(("project", "pinned"), [(41, []), (42, ["--build", "41"])])
def test_device_preflight_never_builds_or_registers(tmp_path, monkeypatch, variant, suffix, project, pinned):
    (tmp_path / "AppleApp").mkdir()
    (tmp_path / "AppleApp/project.yml").write_text(f"  CURRENT_PROJECT_VERSION: {project}\n")
    folder = tmp_path / "build" / ("Apple-041" + suffix)
    mac = folder.with_name(folder.name.removesuffix("-Preview")) / "HandyMac.app/Contents"
    mac.mkdir(parents=True)
    (mac / "Info.plist").write_bytes(plistlib.dumps(
        dict(CFBundleIdentifier="org.lanremote.handy.mac", CFBundleVersion="41")))
    seen = []
    monkeypatch.setattr(mobile, "ROOT", tmp_path)
    monkeypatch.setattr(mobile.sys, "argv", ["build-mobile-local.py", "--check-devices", variant, *pinned])
    monkeypatch.setattr(mobile.sys, "platform", "darwin")
    monkeypatch.setattr(mobile.os, "nice", lambda n: None, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mobile, "signer", lambda path: (TEAM, LEAF))
    monkeypatch.setattr(mobile, "check_devices", lambda *args: seen.append(args))
    monkeypatch.setattr(mobile, "local_profiles", lambda: pytest.fail("no account or signing change"))
    monkeypatch.setattr(mobile.subprocess, "run", lambda *a, **k: pytest.fail("no build or registration"))
    mobile.main()
    identifier = APP + ".preview" if variant.endswith("preview") else APP
    assert seen == [(folder / "HandyMobile.app", "41", (TEAM, LEAF), identifier)]
    assert not (tmp_path / ".tmp").exists()


@pytest.mark.parametrize(("version", "flags"), [
    ("41", []), ("41", ["--check"]), ("41", ["--preview"]), ("41", ["--voice-preview"]),
    ("41", ["--check-target"]), ("0", ["--check-devices", "preview"]),
])
def test_explicit_build_is_only_for_an_existing_device_export(monkeypatch, version, flags):
    monkeypatch.setattr(mobile.sys, "argv", ["build-mobile-local.py", "--build", version, *flags])
    monkeypatch.setattr(mobile.os, "chdir", lambda *args: pytest.fail("validate before accessing the project"))
    monkeypatch.setattr(mobile.os, "nice", lambda *args: None)
    with pytest.raises(SystemExit) as error:
        mobile.main()
    assert error.value.code == 2


@pytest.mark.parametrize("flags", [["--voice-preview"], ["--check-devices", "voice"],
                                   ["--check-devices", "voice-preview"]])
def test_retired_variants_are_rejected_before_building(monkeypatch, flags):
    monkeypatch.setattr(mobile.sys, "argv", ["build-mobile-local.py", *flags])
    monkeypatch.setattr(mobile.os, "chdir", lambda *args: pytest.fail("must fail before project access"))
    with pytest.raises(SystemExit) as error:
        mobile.main()
    assert error.value.code == 2


@pytest.mark.parametrize(("flags", "runtime", "assets", "exists", "message"), [
    ([], True, False, False, "标准工程"),
    ([], False, True, False, "标准工程"),
    (["--preview"], True, True, False, "标准工程"),
    (["--preview"], False, False, True, "新的预览包目录"),
    (["--preview"], False, False, False, "同版本 Mac"),
])
def test_signed_exports_use_standard_contents_with_either_install_id(
        tmp_path, monkeypatch, flags, runtime, assets, exists, message):
    (tmp_path / "AppleApp").mkdir()
    (tmp_path / "AppleApp/project.yml").write_text("  CURRENT_PROJECT_VERSION: 41\n")
    if runtime:
        (tmp_path / "ipad/Vendor/HandyWhisperRuntime.xcframework").mkdir(parents=True)
    if assets:
        (tmp_path / "ipad/Sources/OfficeDisplayCore/VoiceAssets").mkdir(parents=True)
    if exists:
        (tmp_path / "build/Apple-041-Preview").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mobile, "ROOT", tmp_path)
    monkeypatch.setattr(mobile.sys, "argv", ["build-mobile-local.py", *flags])
    monkeypatch.setattr(mobile.sys, "platform", "darwin")
    monkeypatch.setattr(mobile.os, "nice", lambda n: None, raising=False)
    monkeypatch.setattr(mobile, "check_voice_runtime", lambda path: None)
    monkeypatch.setattr(mobile, "local_profiles", lambda: pytest.fail("must fail before signing"))
    monkeypatch.setattr(mobile.subprocess, "run", lambda *a, **k: pytest.fail("must not build"))
    with pytest.raises(ValueError, match=message):
        mobile.main()


def test_signed_export_rejects_leftover_speech_assets(tmp_path):
    bundle = tmp_path / "HandyMobile.app"
    (bundle / "OfficeDisplayCore_OfficeDisplayCore.bundle/VoiceAssets").mkdir(parents=True)
    with pytest.raises(ValueError, match="标准包"):
        mobile.verify_export(bundle, "41", (TEAM, LEAF), fixture())


def test_unsigned_development_check_preserves_model_and_attribution_validation(tmp_path):
    source = tmp_path / "prepared"
    bundle = tmp_path / "HandyMobile.app"
    assets = bundle / "OfficeDisplayCore_OfficeDisplayCore.bundle/VoiceAssets"
    source.mkdir()
    assets.mkdir(parents=True)
    for name in ("base-encoder.int8.onnx", "base-decoder.int8.onnx", "base-tokens.txt",
                 "base-tokens-utf8.txt", "ONNXRuntime-LICENSE.txt", "ONNXRuntime-ThirdPartyNotices.txt",
                 "Whisper-LICENSE.txt", "sherpa-onnx-LICENSE.txt"):
        for folder in source, assets:
            (folder / name).write_bytes(b"synthetic")
    mobile.verify_prepared_assets(source, bundle)
    for name in ("base-encoder.int8.onnx", "base-tokens-utf8.txt", "Whisper-LICENSE.txt"):
        path = assets / name
        path.write_bytes(b"different")
        with pytest.raises(ValueError):
            mobile.verify_prepared_assets(source, bundle)
        path.unlink()
        with pytest.raises(ValueError):
            mobile.verify_prepared_assets(source, bundle)
        path.symlink_to(source / name)
        with pytest.raises(ValueError):
            mobile.verify_prepared_assets(source, bundle)
        path.unlink()
        path.write_bytes(b"synthetic")
