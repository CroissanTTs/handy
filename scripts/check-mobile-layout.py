"""Measure the shared UIKit desktop without booting a simulator or opening a window."""
import argparse
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="run synthetic loopback pairing and recovery instead")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("Requires Xcode on a Mac")
    os.chdir(ROOT)
    os.nice(15)
    sdk = Path(subprocess.check_output(["xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip())
    support = sdk / "System/iOSSupport"
    compiler = ["xcrun", "swiftc", "-j", "1", "-sdk", sdk, "-target", platform.machine() + "-apple-ios15.0-macabi",
                "-parse-as-library", "-whole-module-optimization", "-Fsystem", support / "System/Library/Frameworks",
                "-I", support / "usr/include", "-L", support / "usr/lib"]
    core = sorted(Path("ipad/Sources/OfficeDisplayCore").glob("*.swift"))
    sources = sorted(Path("AppleApp/Handy").glob("*.swift"))
    harness = ["scripts/touch-ui/FileFixture.swift", "scripts/UIKitLayoutCheck.swift"]
    if args.link:
        harness += ["-D", "HANDY_LINK_CHECK", "scripts/mobile-lab/LabShared.swift",
                    "scripts/mobile-lab/HiddenLink.swift"]
    with tempfile.TemporaryDirectory(prefix="handy-layout-") as folder:
        out = Path(folder)
        app = out / "HandyLayoutCheck.app"
        binary = app / "Contents/MacOS/HandyLayoutCheck"
        binary.parent.mkdir(parents=True)
        info = dict(CFBundleName=binary.name, CFBundleExecutable=binary.name, CFBundleVersion="1",
                    CFBundleIdentifier="org.lanremote.handy.tests.layout", CFBundleShortVersionString="1",
                    CFBundlePackageType="APPL", LSUIElement=True, UIApplicationSupportsIndirectInputEvents=True,
                    UIDeviceFamily=[2], LSMinimumSystemVersion="13.0")
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run([*compiler, "-enable-testing", "-module-name", "OfficeDisplayCore",
                        "-emit-module", "-emit-module-path", out / "OfficeDisplayCore.swiftmodule",
                        "-emit-object", *core, "-o", out / "OfficeDisplayCore.o"], check=True)
        subprocess.run([*compiler, "-D", "HANDY_ENTRY_CHECK", "-I", out, out / "OfficeDisplayCore.o",
                        *sources, *harness, "-o", binary], check=True)
        subprocess.run(["codesign", "--force", "--timestamp=none", "--sign", "-", app], check=True)
        if args.link:
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            from hidden import run_suite
            run_suite(binary)
            return
        subprocess.run([binary], check=True, timeout=30)
        # Also exercise the iOS 15 control and file layouts on a newer Catalyst runtime.
        subprocess.run([binary, "--ios15-layout"], check=True, timeout=30)


if __name__ == "__main__":
    main()
