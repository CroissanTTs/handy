"""Build HandyMobile for already registered devices. No account or device changes."""
import argparse
import datetime as dt
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
APP = "org.lanremote.handy.mobile"


def match(profile, team, leaf, now):
    """Accept only an unexpired iOS development profile for this Mac signing certificate."""
    if not isinstance(profile, dict):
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
    identifier = ent.get("application-identifier")
    if not isinstance(identifier, str) or not identifier.startswith(team + "."):
        return 0
    pattern = identifier[len(team) + 1:]
    if pattern == APP:
        return len(APP) + 1
    if (pattern == "*" or pattern.endswith(".*")) and APP.startswith(pattern[:-1]):
        return len(pattern)
    return 0


def select(profiles, team, leaf, now):
    matches = [(match(p, team, leaf, now), p) for p in profiles]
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


def check_info(app, version):
    info = plistlib.loads((app / "Info.plist").read_bytes())
    if (info.get("CFBundleIdentifier") != APP or info.get("CFBundleVersion") != version
            or info.get("UIDeviceFamily") != [1, 2] or info.get("CFBundleExecutable") != "HandyMobile"
            or info.get("CFBundleSupportedPlatforms") != ["iPhoneOS"] or info.get("MinimumOSVersion") != "16.0"):
        raise ValueError("应用标识、构建号、系统版本或设备族不符。")


def build_args(team, profile, derived):
    # Xcode rejects an Xcode-managed profile forced into Manual signing.
    # Do not enable account updates or device registration. Verify the
    # resulting embedded profile and leaf before exporting in either mode.
    if profile.get("IsXcodeManaged") is True:
        signing = ["CODE_SIGN_STYLE=Automatic"]
    else:
        signing = ["CODE_SIGN_STYLE=Manual", "PROVISIONING_PROFILE_SPECIFIER=" + profile["UUID"]]
    return ["/usr/bin/xcodebuild", "-quiet", "-project", "AppleApp/Handy.xcodeproj", "-scheme", "HandyMobile",
            "-configuration", "Release", "-sdk", "iphoneos", "-destination", "generic/platform=iOS",
            "-derivedDataPath", str(derived), "-jobs", "1", "-parallel-testing-enabled", "NO",
            "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "DEVELOPMENT_TEAM=" + team,
            "CODE_SIGN_IDENTITY=Apple Development", *signing,
            "SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO", "SWIFT_USE_PARALLEL_WMO_TARGETS=NO",
            "SWIFT_COMPILATION_MODE=wholemodule", "OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1", "build"]


def verify_export(app, version, identity, approved):
    check_info(app, version)
    if signer(app) != identity:
        raise ValueError("移动包开发签名与此版本 Mac 包不一致。")
    team, leaf = identity
    embedded = read_profile(app / "embedded.mobileprovision")
    if embedded != approved or not match(embedded, team, leaf, utc_now()):
        raise ValueError("内嵌描述文件与所选开发授权不一致或已过期。")
    raw = subprocess.check_output(["/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", app],
                                  stderr=subprocess.DEVNULL)
    ent = plistlib.loads(raw)
    if (ent.get("application-identifier") != team + "." + APP
            or ent.get("com.apple.developer.team-identifier") != team):
        raise ValueError("移动包签名中的应用标识或团队不匹配。")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify existing Mac signature and local profiles only")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise ValueError("请在已安装 Xcode 的 Mac 上运行。")
    os.chdir(ROOT)
    os.nice(15)
    config = (ROOT / "AppleApp/project.yml").read_text()
    version = re.search(r"^\s*CURRENT_PROJECT_VERSION:\s*([1-9][0-9]*)\s*$", config, re.MULTILINE)
    if not version:
        raise ValueError("无法读取构建号。")
    version = version[1]
    directory = ROOT / "build" / f"Apple-{int(version):03d}"
    mac = directory / "HandyMac.app"
    target = directory / "HandyMobile.app"
    if mac.resolve() != mac or not mac.is_dir():
        raise ValueError("请先用 scripts/build-mac-local.sh 构建同版本 Mac 应用。")
    meta = plistlib.loads((mac / "Contents/Info.plist").read_bytes())
    if meta.get("CFBundleVersion") != version or meta.get("CFBundleIdentifier") != "org.lanremote.handy.mac":
        raise ValueError("同目录的 HandyMac 版本或应用标识不符。")
    identity = signer(mac)
    profile = select(local_profiles(), *identity, utc_now())
    print("已匹配本机 iOS 开发描述文件，有效期至", profile["ExpirationDate"].strftime("%Y-%m-%d %H:%M UTC"))
    if args.check:
        return
    require_empty(target)
    voice = (ROOT / "ipad/Vendor/HandyWhisperRuntime.xcframework").is_dir()
    derived = ROOT / ".tmp" / ("MobileVoice" if voice else "AppleMobileShared")
    if derived.resolve() != derived:
        raise ValueError("构建缓存目录不能指向其他位置。")
    subprocess.run(build_args(identity[0], profile, derived), check=True)
    product = derived / "Build/Products/Release-iphoneos/HandyMobile.app"
    if product.resolve() != product or not product.is_dir():
        raise ValueError("未找到移动包。")
    with tempfile.TemporaryDirectory(dir=directory, prefix=".mobile-") as stage:
        bundle = Path(stage) / target.name
        subprocess.run(["/usr/bin/ditto", product, bundle], check=True)
        verify_export(bundle, version, identity, profile)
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
