"""Build a test-only local host and iOS simulator app, one compiler job at a time."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import tempfile

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
CORE = ROOT / 'ipad/Sources/OfficeDisplayCore'
UI = ROOT / 'AppleApp/Handy'
BUNDLE = 'org.lanremote.handy.lab.mobile'
APP = 'HandyMobileLab'


def check_output_dir(path):
    path = Path(path).absolute()
    if (not path.is_dir() or path.is_symlink() or path != path.resolve()
            or path.parent != ROOT/'.tmp' or not path.name.startswith('mobile-lab-')
            or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077):
        raise ValueError('Use a new, private .tmp/mobile-lab- directory')
    return path


def compiler(sdk, target):
    base = subprocess.check_output(['xcrun', '--sdk', sdk, '--show-sdk-path'], text=True).strip()
    return ['xcrun', '--sdk', sdk, 'swiftc', '-sdk', base, '-target', platform.machine()+'-apple-'+target,
            '-j', '1', '-num-threads', '1', '-O', '-whole-module-optimization', '-parse-as-library']


def mac(path, *, trial60=False, regions=False):
    if trial60 and regions:
        raise ValueError('Change only one variable at a time')
    # Instrument a temporary copy. Keep the app sources and transport untouched.
    source = CORE/'MacReceiver.swift'
    text = source.read_text()
    for needle, measurement in [
        ('let report = metrics.record(encoded, began: started, captured: captured, now: now)',
         'if encoded != nil { PacketProbe.times.append([labClock(), 1000*(captured-started), 1000*(now-captured)]) }'),
        ('if self.frames.written(number) { self.nextFrame() }',
         'PacketProbe.wrote(encoded.wire, sequence: number)'),
        ('if case .awaiting(let sequence) = resize, r.sequence == sequence {',
         'PacketProbe.acks.append([labClock(), (now-sent)*1000])')
    ]:
        if text.count(needle) != 1:
            raise ValueError('MacReceiver instrumentation point changed')
        text = text.replace(needle, measurement+'\n                '+needle)
    # Wake delay includes the handoff back to the receiver's main actor.
    sleep = 'try await Task.sleep(for: .nanoseconds(nanos), tolerance: .microseconds(500))'
    if text.count(sleep) != 1:
        raise ValueError('MacReceiver timer changed')
    text = text.replace(sleep, sleep + '\n                            PacketProbe.sleeps.append('
                        '[labClock(), wait*1000, (ProcessInfo.processInfo.systemUptime-now-wait)*1000])')
    copy = path/source.name
    copy.write_text(text)
    sources = sorted(p for p in CORE.glob('*.swift') if p != source)
    # Never replace the reference binary or edit the checkout for this trial.
    if trial60:
        window = CORE/'MacFrameWindow.swift'
        original = window.read_text()
        limit = 'static let fpsLimit = 30'
        if original.count(limit) != 1:
            raise ValueError('Recheck the product frame limit before running the 60 Hz trial')
        changed = path/window.name
        changed.write_text(original.replace(limit, 'static let fpsLimit = 60'))
        sources[sources.index(window)] = changed
    binary = 'host60' if trial60 else ('host-regions' if regions else 'host')
    flags = ['-D', 'HANDY_REGION_LAB'] if regions else []
    subprocess.run([*compiler('macosx', 'macos14.0'), *flags, *sources, copy, LAB/'Pictures.swift',
                    LAB/'LabShared.swift', LAB/'HostProbe.swift', '-o', path/binary], check=True)


def sink(path, *, regions=False):
    source = CORE/'PCSession.swift'
    text = source.read_text()
    needle = 'metrics.decodeMS = Int((now - began) * 1000)'
    if text.count(needle) != 1:
        raise ValueError('PCSession instrumentation point changed')
    copy = path/source.name
    copy.write_text(text.replace(needle, needle +
                    '\n        WindowSink.decoded.append([Double(frame.sequence), (now-began)*1000])'))
    sources = sorted(p for p in CORE.glob('*.swift') if p != source)
    flags = ['-D', 'HANDY_REGION_LAB'] if regions else []
    binary = 'clock-sink-regions' if regions else 'clock-sink'
    subprocess.run([*compiler('macosx', 'macos14.0'), *flags, *sources, copy,
                    LAB/'LabShared.swift', LAB/'WindowSink.swift', LAB/'ClockSink.swift',
                    '-o', path/binary], check=True)


@contextmanager
def catalyst(*, link):
    """Build an isolated UIKit harness once for the selected serial checks."""
    if Path.cwd().resolve() != ROOT:
        raise ValueError('Run the layout harness from the repository root')
    sdk = Path(subprocess.check_output(["xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip())
    support = sdk / "System/iOSSupport"
    compiler = ["xcrun", "swiftc", "-j", "1", "-sdk", sdk, "-target", platform.machine() + "-apple-ios15.0-macabi",
                "-parse-as-library", "-whole-module-optimization", "-Fsystem", support / "System/Library/Frameworks",
                "-I", support / "usr/include", "-L", support / "usr/lib"]
    core = sorted(Path("ipad/Sources/OfficeDisplayCore").glob("*.swift"))
    sources = sorted(Path("AppleApp/Handy").glob("*.swift"))
    harness = ["scripts/touch-ui/FileFixture.swift", "scripts/UIKitLayoutCheck.swift"]
    if link:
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
        yield binary


def mobile(path, core=True):
    command = compiler('iphonesimulator', 'ios16.0-simulator')
    obj = path/'OfficeDisplayCore.o'
    if core:
        # A threaded WMO backend emits a separate object per input even with
        # one worker. Leave the WMO backend serial for the single linked .o.
        serial = command.copy()
        index = serial.index('-num-threads')
        del serial[index:index+2]
        source = CORE/'PCSession.swift'
        text = source.read_text()
        needle = 'metrics.decodeMS = Int((now - began) * 1000)'
        if text.count(needle) != 1:
            raise ValueError('PCSession instrumentation point changed')
        copy = path/source.name
        copy.write_text(text.replace(needle, needle +
                        '\n        DecodeProbe.shared.decoded(frame.sequence, duration: now - began)'))
        sources = sorted(p for p in CORE.glob('*.swift') if p != source)
        subprocess.run([*serial, '-module-name', 'OfficeDisplayCore', '-emit-module',
                        '-emit-module-path', path/'OfficeDisplayCore.swiftmodule', '-emit-object',
                        *sources, copy, LAB/'DecodeProbe.swift', '-o', obj], check=True)
    app = path/(APP+'.app')
    app.mkdir(exist_ok=True)
    name = 'UISupportedInterfaceOrientations'
    orientations = ['UIInterfaceOrientationLandscapeRight', 'UIInterfaceOrientationLandscapeLeft',
                    'UIInterfaceOrientationPortrait', 'UIInterfaceOrientationPortraitUpsideDown']
    info = dict(CFBundleExecutable=APP, CFBundleName=APP, CFBundleIdentifier=BUNDLE, CFBundlePackageType='APPL',
                CFBundleVersion='1', CFBundleShortVersionString='1.0', MinimumOSVersion='16.0',
                # Make orientation deterministic in this single-scene test host.
                LSRequiresIPhoneOS=True, UIDeviceFamily=[1, 2], UILaunchScreen={}, UIRequiresFullScreen=True,
                UIApplicationSupportsIndirectInputEvents=True, UIApplicationSceneManifest={},
                CFBundleSupportedPlatforms=['iPhoneSimulator'])
    info[name] = info[name+'~ipad'] = orientations
    (app/'Info.plist').write_bytes(plistlib.dumps(info))
    subprocess.run([*command, '-D', 'HANDY_ENTRY_CHECK', '-I', path, obj, *sorted(UI.glob('*.swift')),
                    LAB/'LabShared.swift', LAB/'MobileProbe.swift', '-o', app/APP], check=True)
    subprocess.run(['codesign', '--force', '--timestamp=none', '--sign', '-', app], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('part', choices=['new', 'mac', 'trial60', 'mobile', 'ui', 'assets', 'portable',
                                         'sink', 'region-host', 'region-sink', 'quality'])
    parser.add_argument('path', type=Path, nargs='?')
    args = parser.parse_args()
    if args.part == 'new':
        (ROOT/'.tmp').mkdir(exist_ok=True)
        print(Path(tempfile.mkdtemp(prefix='mobile-lab-', dir=ROOT/'.tmp')).relative_to(ROOT))
    else:
        folder = check_output_dir(args.path)
        if args.part in ('mac', 'trial60', 'region-host'):
            mac(folder, trial60=args.part == 'trial60', regions=args.part == 'region-host')
        elif args.part in ('sink', 'region-sink'):
            sink(folder, regions=args.part == 'region-sink')
        elif args.part == 'quality':
            subprocess.run([*compiler('macosx', 'macos14.0'), *sorted(CORE.glob('*.swift')),
                            LAB/'Pictures.swift', LAB/'WindowQuality.swift', '-o', folder/'quality'], check=True)
        elif args.part in ('assets', 'portable'):
            if args.part == 'portable':
                from field_source import native_assets as prepare
            else:
                from scenes import prepare
            art = prepare(folder)
            print('Font', art['font'], 'frame strips', art['icons'], art['rows'])
        else:
            mobile(folder, core=args.part=='mobile')
