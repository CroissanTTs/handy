"""Build HandyMobile for already registered devices. No account or device changes."""
import argparse
import datetime as dt
import filecmp
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
APP = "org.lanremote.handy.mobile"
PREVIEW = APP + ".preview"


def match(profile, team, leaf, now, identifier=APP):
    """Accept only an unexpired iOS development profile for this Mac signing certificate."""
    if identifier not in (APP, PREVIEW) or not isinstance(profile, dict):
        return 0
    ent = profile.get("Entitlements")
    expires = profile.get("ExpirationDate")
    devices = profile.get("ProvisionedDevices")
    if (not isinstance(ent, dict) or ent.get("get-task-allow") is not True
            or ent.get("com.apple.developer.team-identifier") != team
            or profile.get("TeamIdentifier") != [team] or profile.get("ProvisionsAllDevices")
            or not isinstance(expires, dt.datetime) or expires <= now
            or not isinstance(devices, list) or not devices
            or not isinstance(profile.get("DeveloperCertificates"), list) or leaf not in profile["DeveloperCertificates"]
            or not isinstance(profile.get("Platform"), list) or "iOS" not in profile["Platform"]
            or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", str(profile.get("UUID")))):
        return 0
    item = ent.get("application-identifier")
    if not isinstance(item, str) or not item.startswith(team + "."):
        return 0
    pattern = item[len(team) + 1:]
    if pattern == identifier:
        return len(identifier) + 1
    if (pattern == "*" or pattern.endswith(".*")) and identifier.startswith(pattern[:-1]):
        return len(pattern)
    return 0


def select(profiles, team, leaf, now, identifier=APP):
    matches = [(match(p, team, leaf, now, identifier), p) for p in profiles]
    best = max((score for score, _ in matches), default=0)
    if not best:
        raise ValueError("没有与本机 HandyMac 开发签名匹配的可用 iOS 描述文件，请在 Xcode 中选择开发团队。")
    chosen = [p for score, p in matches if score == best]
    if any(p != chosen[0] for p in chosen[1:]):
        raise ValueError("有多份同等匹配的描述文件，请在 Xcode 中选择。")
    return chosen[0]


def read_profile(path):
    result = subprocess.run(["/usr/bin/security", "cms", "-D", "-i", path], capture_output=True, timeout=10)
    if result.returncode:
        return None
    try:
        return plistlib.loads(result.stdout)
    except (plistlib.InvalidFileException, ValueError):
        return None


def local_profiles():
    library = Path.home() / "Library"
    for location in ["Developer/Xcode/UserData/Provisioning Profiles", "MobileDevice/Provisioning Profiles"]:
        for path in (library / location).glob("*.mobileprovision"):
            if path.is_file() and not path.is_symlink() and path.stat().st_size < 4 * 1024 * 1024:
                yield read_profile(path)


def signer(path):
    path = path.resolve(strict=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", path], check=True, capture_output=True)
    with tempfile.TemporaryDirectory(prefix="handy-signer-") as directory:
        # codesign writes only the public chain. It never exports the private key.
        result = subprocess.run(["/usr/bin/codesign", "-dvv", "--extract-certificates", path],
                                cwd=directory, check=True, capture_output=True)
        team = re.search(rb"^TeamIdentifier=([A-Z0-9]{10})$", result.stderr, re.MULTILINE)
        if not team or b"Authority=Apple Development:" not in result.stderr:
            raise ValueError("需要有效的 Apple Development 开发签名。")
        return team[1].decode("ascii"), (Path(directory) / "codesign0").read_bytes()


def require_empty(target):
    if target.exists() or target.is_symlink():
        raise ValueError("此版本已有移动包，未覆盖。")


def check_info(app, version, identifier=APP):
    info = plistlib.loads((app / "Info.plist").read_bytes())
    if (identifier not in (APP, PREVIEW) or info.get("CFBundleIdentifier") != identifier
            or info.get("CFBundleVersion") != version
            or (identifier == PREVIEW and info.get("CFBundleDisplayName") != f"Handy {version}")
            or info.get("UIDeviceFamily") != [1, 2] or info.get("CFBundleExecutable") != "HandyMobile"
            or info.get("CFBundleSupportedPlatforms") != ["iPhoneOS"] or info.get("MinimumOSVersion") != "15.0"):
        raise ValueError("应用标识、构建号、系统版本或设备族不符。")
    # Xcode writes both records. A newer minimum in the executable would still
    # prevent launch on an original 15.0 device even with a correct plist.
    commands = subprocess.check_output(
        ["xcrun", "vtool", "-show-build", str(app / "HandyMobile")], text=True)
    versions = re.findall(r"^\s*minos\s+(\S+)\s*$", commands, re.MULTILINE)
    platforms = re.findall(r"^\s*platform\s+(\S+)\s*$", commands, re.MULTILINE)
    if (not versions or any(v not in {"15.0", "15.0.0"} for v in versions)
            or len(platforms) != len(versions) or any(v.upper() not in {"IOS", "2"} for v in platforms)):
        raise ValueError("可执行文件最低系统版本与 iOS 15.0 不符。")


def check_voice_objects(lines):
    """Reject newer deployment targets in the optional static, device-only archive."""
    count = 0
    command = ""
    for line in lines:
        fields = line.split()
        if len(fields) < 2:
            continue
        name, value = fields[:2]
        if name == "cmd":
            command = value
        elif command == "LC_BUILD_VERSION" and name == "platform" and value.upper() not in {"2", "IOS"}:
            raise ValueError("离线语音库不是 iOS 真机版本。")
        elif ((command == "LC_BUILD_VERSION" and name == "minos")
              or (command == "LC_VERSION_MIN_IPHONEOS" and name == "version")):
            if not re.fullmatch(r"\d+(?:\.\d+){0,2}", value) or tuple(map(int, value.split("."))) > (15, 0, 0):
                raise ValueError("离线语音库要求较高的系统版本，请先用标准版验证 iOS 15.0。")
            count += 1
            command = ""
    if not count:
        raise ValueError("无法核对离线语音库的最低系统版本。")


def verify_voice_preview(source, bundle):
    exported = bundle / "OfficeDisplayCore_OfficeDisplayCore.bundle/VoiceAssets"
    required = {"base-encoder.int8.onnx", "base-decoder.int8.onnx", "base-tokens.txt", "base-tokens-utf8.txt",
                "ONNXRuntime-LICENSE.txt", "ONNXRuntime-ThirdPartyNotices.txt",
                "Whisper-LICENSE.txt", "sherpa-onnx-LICENSE.txt"}
    for name in required:
        a, b = source / name, exported / name
        if (not a.is_file() or not b.is_file() or a.resolve() != a or b.resolve() != b
                or a.stat().st_size == 0 or not filecmp.cmp(a, b, shallow=False)):
            raise ValueError("语音预览包的离线模型、词表或许可文件缺失或不匹配。")


def check_voice_runtime(runtime):
    # Inspect only the optional device library, leaving the Mac and simulator versions independent.
    library = runtime / "ios-arm64/libHandyWhisperRuntime.a"
    with subprocess.Popen(["xcrun", "otool", "-arch", "arm64", "-l", str(library)],
                          stdout=subprocess.PIPE, text=True, errors="replace") as tool:
        check_voice_objects(tool.stdout)
        if tool.wait():
            raise ValueError("无法核对离线语音库的真机版本。")


def check_target(version):
    """Compile the checked-in arm64 target, including any prepared speech runtime."""
    with tempfile.TemporaryDirectory(prefix="handy-ios15-") as directory:
        # Do not pass IPHONEOS_DEPLOYMENT_TARGET here. That would mask project drift.
        subprocess.run(["/usr/bin/xcodebuild", "-quiet", "-project", "AppleApp/Handy.xcodeproj",
                        "-scheme", "HandyMobile", "-configuration", "Release", "-sdk", "iphoneos",
                        "-destination", "generic/platform=iOS", "-derivedDataPath", directory,
                        "-jobs", "1", "-parallel-testing-enabled", "NO",
                        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=NO",
                        "SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO", "SWIFT_USE_PARALLEL_WMO_TARGETS=NO",
                        "SWIFT_COMPILATION_MODE=wholemodule",
                        "OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1", "build"], check=True)
        check_info(Path(directory) / "Build/Products/Release-iphoneos/HandyMobile.app", version)


def build_args(team, profile, derived, *, preview_version=None):
    # Xcode rejects an Xcode-managed profile forced into Manual signing.
    # Do not enable account updates or device registration. Verify the
    # resulting embedded profile and leaf before exporting in either mode.
    if profile.get("IsXcodeManaged") is True:
        signing = ["CODE_SIGN_STYLE=Automatic"]
    else:
        signing = ["CODE_SIGN_STYLE=Manual", "PROVISIONING_PROFILE_SPECIFIER=" + profile["UUID"]]
    if preview_version is not None:
        if not re.fullmatch(r"[1-9][0-9]*", preview_version):
            raise ValueError("无法读取构建号。")
        signing += ["PRODUCT_BUNDLE_IDENTIFIER=" + PREVIEW,
                    "INFOPLIST_KEY_CFBundleDisplayName=Handy " + preview_version]
    return ["/usr/bin/xcodebuild", "-quiet", "-project", "AppleApp/Handy.xcodeproj", "-scheme", "HandyMobile",
            "-configuration", "Release", "-sdk", "iphoneos", "-destination", "generic/platform=iOS",
            "-derivedDataPath", str(derived), "-jobs", "1", "-parallel-testing-enabled", "NO",
            "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "DEVELOPMENT_TEAM=" + team,
            "CODE_SIGN_IDENTITY=Apple Development", *signing,
            "SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO", "SWIFT_USE_PARALLEL_WMO_TARGETS=NO",
            "SWIFT_COMPILATION_MODE=wholemodule", "OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1", "build"]


def verify_export(app, version, identity, approved, identifier=APP):
    check_info(app, version, identifier)
    if signer(app) != identity:
        raise ValueError("移动包开发签名与此版本 Mac 包不一致。")
    team, leaf = identity
    embedded = read_profile(app / "embedded.mobileprovision")
    if embedded != approved or not match(embedded, team, leaf, utc_now(), identifier):
        raise ValueError("内嵌描述文件与所选开发授权不一致或已过期。")
    raw = subprocess.check_output(["/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", app],
                                  stderr=subprocess.DEVNULL)
    ent = plistlib.loads(raw)
    if (ent.get("application-identifier") != team + "." + identifier
            or ent.get("com.apple.developer.team-identifier") != team):
        raise ValueError("移动包签名中的应用标识或团队不匹配。")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def device_coverage(devices, enrolled):
    """Registration survives disconnection. Availability requires a live Xcode record."""
    if not isinstance(devices, list) or not all(isinstance(d, dict) for d in devices):
        raise ValueError("无法识别 Xcode 设备列表。")
    allowed = {v.casefold() for v in enrolled if isinstance(v, str) and v}
    records = {"iPhone": {}, "iPad": {}}
    for index, device in enumerate(devices):
        if device.get("simulator") is not False or device.get("platform") != "com.apple.platform.iphoneos":
            continue
        model = re.fullmatch(r"(iPhone|iPad)[0-9]+,[0-9]+", str(device.get("modelCode")))
        if not model:
            continue
        family = records[model[1]]
        value = device.get("identifier")
        key = value.casefold() if isinstance(value, str) and value else None
        version = re.match(r"^([0-9]{1,3})(?:\.|\s|$)", str(device.get("operatingSystemVersion")))
        if not key:
            state = "unknown"
        elif key not in allowed:
            state = "missing"
        elif version and int(version[1]) < 15:
            state = "old"
        elif version and device.get("available") is True and not device.get("error"):
            state = "ready"
        else:
            state = "unavailable"
        # USB and wireless listings can describe the same hardware.
        identity = key or index
        if identity not in family or family[identity] == "unavailable":
            family[identity] = state
    states = ("ready", "unavailable", "old", "missing", "unknown")
    return {name: {s: list(found.values()).count(s) for s in states} for name, found in records.items()}


def check_devices(app, version, identity, identifier=APP):
    """Read the signed export and Xcode inventory. Never register, pair or install."""
    if app.resolve() != app or not app.is_dir():
        raise ValueError("缺少此版本的移动开发包。")
    embedded = read_profile(app / "embedded.mobileprovision")
    verify_export(app, version, identity, embedded, identifier)
    raw = subprocess.check_output(["xcrun", "xcdevice", "list", "--timeout", "4"],
                                  stderr=subprocess.DEVNULL, timeout=18)
    try:
        records = json.loads(raw)
    except ValueError:
        raise ValueError("无法读取 Xcode 设备列表。") from None
    summary = device_coverage(records, embedded["ProvisionedDevices"])
    for model, stats in summary.items():
        covered = stats['ready'] + stats['unavailable'] + stats['old']
        print(f"{model}　已登记 {covered}（可用 {stats['ready']}，暂不可用 {stats['unavailable']}，"
              f"系统低于 15 版 {stats['old']}），未在此包登记 {stats['missing']}，待核实 {stats['unknown']}。")
    print("仅核对当前开发包和 Xcode 可见的设备。未列出或待核实的设备请连接并解锁后复查。本次未执行配对、登记或安装。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check", action="store_true", help="verify existing Mac signature and local profiles only")
    checks.add_argument("--check-target", action="store_true",
                        help="build and check the unsigned iOS 15.0 device target without a Mac app or profiles")
    checks.add_argument("--preview", action="store_true",
                        help="export for an existing Handy preview installation without changing its app identifier")
    checks.add_argument("--voice-preview", action="store_true",
                        help="export the prepared offline voice build for an existing Handy preview installation")
    checks.add_argument("--check-devices", choices=("standard", "voice", "preview", "voice-preview"),
                        help="compare a signed export to visible Xcode devices, reporting counts only")
    parser.add_argument("--build", type=int, help="with --check-devices, inspect an existing export by build number")
    args = parser.parse_args()
    if args.build is not None and (not args.check_devices or args.build < 1):
        parser.error("--build requires --check-devices and a positive build number")
    if sys.platform != "darwin":
        raise ValueError("请在已安装 Xcode 的 Mac 上运行。")
    os.chdir(ROOT)
    os.nice(15)
    config = (ROOT / "AppleApp/project.yml").read_text()
    version = re.search(r"^\s*CURRENT_PROJECT_VERSION:\s*([1-9][0-9]*)\s*$", config, re.MULTILINE)
    if not version:
        raise ValueError("无法读取构建号。")
    # Mac-only releases can advance the project while the latest mobile
    # export stays on its original signed build. Never override a build job.
    version = str(args.build) if args.build is not None else version[1]
    runtime = ROOT / "ipad/Vendor/HandyWhisperRuntime.xcframework"
    assets = ROOT / "ipad/Sources/OfficeDisplayCore/VoiceAssets"
    if args.voice_preview and not (runtime.is_dir() and assets.is_dir()):
        raise ValueError("请先准备离线语音运行库和模型。")
    if not args.check and not args.check_devices and runtime.is_dir():
        check_voice_runtime(runtime)
    if args.check_target:
        check_target(version)
        print("HandyMobile 未签名设备构建通过，已核对 iOS 15.0 和两个设备族。")
        return
    # A prepared source tree has the same standard Mac export path. After
    # validation the voice pair is stored separately beside the light build.
    suffix = "-Voice" if args.check_devices in ("voice", "voice-preview") else ""
    directory = ROOT / "build" / f"Apple-{int(version):03d}{suffix}"
    mac = directory / "HandyMac.app"
    preview = args.preview or args.voice_preview or args.check_devices in ("preview", "voice-preview")
    identifier = PREVIEW if preview else APP
    if preview:
        directory = directory.with_name(directory.name + ("-Voice-Preview" if args.voice_preview else "-Preview"))
        if directory.resolve() != directory or directory.is_symlink():
            raise ValueError("预览包导出目录不能指向其他位置。")
        if args.preview and runtime.is_dir():
            raise ValueError("请使用标准工程，或指定 --voice-preview 构建语音预览版。")
        if not args.check_devices and directory.exists():
            raise ValueError("请使用新的预览包目录。")
    target = directory / "HandyMobile.app"
    if mac.resolve() != mac or not mac.is_dir():
        raise ValueError("请先用 scripts/build-mac-local.sh 构建同版本 Mac 应用。")
    meta = plistlib.loads((mac / "Contents/Info.plist").read_bytes())
    if meta.get("CFBundleVersion") != version or meta.get("CFBundleIdentifier") != "org.lanremote.handy.mac":
        raise ValueError("同目录的 HandyMac 版本或应用标识不符。")
    identity = signer(mac)
    if args.check_devices:
        check_devices(target, version, identity, identifier)
        return
    profile = select(local_profiles(), *identity, utc_now(), identifier)
    print("已匹配本机 iOS 开发描述文件，有效期至", profile["ExpirationDate"].strftime("%Y-%m-%d %H:%M UTC"))
    if args.check:
        return
    require_empty(target)
    voice = runtime.is_dir()
    derived = ROOT / ".tmp" / ("MobileVoice" if voice else "AppleMobileShared")
    if derived.resolve() != derived:
        raise ValueError("构建缓存目录不能指向其他位置。")
    subprocess.run(build_args(identity[0], profile, derived, preview_version=version if preview else None), check=True)
    product = derived / "Build/Products/Release-iphoneos/HandyMobile.app"
    if product.resolve() != product or not product.is_dir():
        raise ValueError("未找到移动包。")
    with tempfile.TemporaryDirectory(dir=directory.parent if preview else directory, prefix=".mobile-") as stage:
        bundle = Path(stage) / target.name
        subprocess.run(["/usr/bin/ditto", product, bundle], check=True)
        verify_export(bundle, version, identity, profile, identifier)
        if args.voice_preview:
            verify_voice_preview(assets, bundle)
        if preview:
            directory.mkdir()
        require_empty(target)
        bundle.rename(target)
    print(target.relative_to(ROOT), "已验证开发签名及 iPhone、iPad 设备族。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"工具 {Path(exc.cmd[0]).name} 退出，状态码 {exc.returncode}。")
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc) if isinstance(exc, ValueError) else "构建或签名检查未完成，请检查本机配置。")
