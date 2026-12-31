"""Build a test-only local host and iOS simulator app, one compiler job at a time."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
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


def memory(folder):
    # Link the same Release module and synthetic video generator as the TLS
    # timing fixture. No app, capture grants or local signing identity needed.
    subprocess.run(['xcrun', 'swift', 'build', '--package-path', ROOT/'ipad', '-c', 'release',
                    '-j', '1', '-Xswiftc', '-j1', '-Xswiftc', '-enable-testing',
                    '-Xswiftc', '-num-threads', '-Xswiftc', '1', '-Xswiftc', '-DHANDY_VIDEO_TIMING',
                    '--target', 'OfficeDisplayCore'], check=True)
    products = ROOT/'ipad/.build/release'
    objects = subprocess.check_output([sys.executable, '-IB', LAB.parent/'apple_build_objects.py', products],
                                      text=True).splitlines()
    platform_root = subprocess.check_output(['xcrun', '--sdk', 'macosx', '--show-sdk-platform-path'],
                                            text=True).strip()
    developer = Path(platform_root)/'Developer'
    libraries = developer/'usr/lib'
    frameworks = developer/'Library/Frameworks'
    flags = ['-I', products/'Modules', '-I', libraries, '-L', libraries, '-F', frameworks]
    for directory in (libraries, frameworks, developer/'Library/PrivateFrameworks'):
        flags.extend(['-Xlinker', '-rpath', '-Xlinker', directory])
    subprocess.run([*compiler('macosx', 'macos14.0'), '-DHANDY_VIDEO_TIMING', *flags, *objects,
                    ROOT/'ipad/Tests/OfficeDisplayCoreTests/MacTestPicture.swift', LAB/'MemoryStudy.swift',
                    '-o', folder/'memory'], check=True)


def with_tile_switch(body):
    narrow = 'if !earlyEdit, !recentVideo, regions.count >= 12,'
    if body.count(narrow) != 1:
        raise ValueError('MacFrameEncoder narrow scroll policy changed')
    return body.replace(narrow, 'if !LabVideo.ordinaryTiles, ' + narrow[3:])


def with_offset_switch(body):
    hint = 'let hint = committedScroll.flatMap'
    if body.count(hint) != 1:
        raise ValueError('MacFrameEncoder previous displacement changed')
    return body.replace(hint, 'let hint = (LabVideo.freshOffset ? nil : committedScroll).flatMap')


def with_column_switch(body):
    # Only for the opt-in Swift / Rust encoder comparison. Verify the current
    # short-circuit algorithm is still present before inserting one branch.
    start = '        private func changedColumns(from base: Bitmap, rows: Range<Int>? = nil) -> Range<Int> {'
    end = '            return min(left, right)..<right'
    if 'LabColumns' in body or body.count(start) != 1 or body.count(end) != 1:
        raise ValueError('MacFrameEncoder column scan changed')
    method = body.split(start, 1)[1].split('\n        }\n', 1)[0]
    if end not in method or '} else if right == 0 {' not in method:
        raise ValueError('MacFrameEncoder single-pass scan changed')
    return body.replace(start, start + """
            if LabColumns.chooseRust() {
                precondition(width == base.width && height == base.height)
                return withExtendedLifetime((self, base)) {
                    LabColumns.scan(pixels, base.pixels, width, height, rowBytes, base.rowBytes, rows)
                }
            }""")


def surface_rust(folder):
    if not shutil.which('rustc'):
        raise ValueError('surface-rust requires a local rustc')
    columns = LAB.parent/'column-study'
    original = CORE/'MacFrameEncoder.swift'
    with tempfile.TemporaryDirectory(prefix='columns-', dir=folder) as tmp:
        work = Path(tmp)
        alternate = work/original.name
        alternate.write_text(with_column_switch(original.read_text()))
        sources = sorted(CORE.glob('*.swift'))
        sources[sources.index(original)] = alternate
        header = work/'Study.h'
        header.write_text('#include "ControllerUsage.h"\n#include "Columns.h"\n')
        lib = work/'libcolumns.a'
        subprocess.run(['rustc', '--edition=2021', '--crate-type=staticlib',
                        '-C', 'opt-level=3', '-C', 'codegen-units=1',
                        '-C', 'overflow-checks=yes', '-C', 'panic=abort',
                        columns/'columns.rs', '-o', lib], check=True)
        subprocess.run([*compiler('macosx', 'macos14.0'), '-D', 'COLUMN_STUDY',
                        '-I', LAB, '-I', columns, '-import-objc-header', header,
                        *sources, LAB/'Pictures.swift', LAB/'CaptureSeries.swift',
                        LAB/'SurfaceStudy.swift', LAB/'RustColumns.swift', lib,
                        '-o', work/'surface-rust'], check=True)
        (work/'surface-rust').replace(folder/'surface-rust')


def with_scan_switch(body):
    # Build the old scan alongside the new one. Reading a task-local switch
    # for every row distorts the cost of the old path in particular.
    start = '        func residuals(from base: Bitmap, after scroll: Scroll) -> [Region]? {'
    end = '        func tile(_ p: Region, dictionary: Bool) throws -> Tile {'
    rows = 'let rows = scroll.exposedRows ?? (0..<height)'
    patch = 'let source = inside && moved.contains(y) ? y + scroll.offset : y'
    if 'fullHeightResiduals' in body or any(body.count(t) != 1 for t in [start, end, rows, patch]):
        raise ValueError('MacFrameEncoder residual scan changed')
    original = body[body.index(start):body.index(end)]
    if rows not in original or patch not in original:
        raise ValueError('MacFrameEncoder residual scan moved')
    old = original.replace('func residuals(', 'func fullHeightResiduals(')
    old = old.replace(rows, 'let rows = 0..<height').replace(
        patch, 'if scroll.exposedRows != nil && inside && moved.contains(y) { continue }\n                    ' + patch)
    gate = 'if LabVideo.fullHeight { return fullHeightResiduals(from: base, after: scroll) }'
    return body.replace(original, original.replace(start, start + '\n            ' + gate) + old)


def with_pool_switch(body):
    # Untagged synthetic input must use the old copy into the encoder for A.
    point = 'let surface = videoEncoder?.makeFullSurface(),'
    if 'LabVideo.forceCopy' in body or body.count(point) != 1:
        raise ValueError('MacFrameEncoder pool comparison point changed')
    return body.replace(point, '!LabVideo.forceCopy, ' + point)


def with_capture_switch(body):
    # Only the temporary study copy can suppress a valid direct submission.
    predicate = 'if fullVideo, acceptsCapturedVideo, videoEncoder?.hardware == true,'
    source = 'let capture = Bitmap(borrowing: picture.raster)'
    if ('LabVideo.requirePool' in body or body.count(predicate) != 1 or body.count(source) != 1
            or body.split(predicate)[1].lstrip().split(' {', 1)[0] != source):
        raise ValueError('MacFrameEncoder full video source changed')
    return body.replace(source, '!LabVideo.requirePool, ' + source)


def with_write_switch(body):
    # The two historic arms compare canvas writes. Neither can measure
    # those writes if the new read-only capture has already handled a frame.
    marker = 'private(set) var nativeProbeBudget = 0'
    native = 'let reference = Bitmap(reading: picture.raster, comparing: previous, changes: &nativeChanges)'
    arm = 'if videoEncoder == nil, picture.raster.surfaceRowBytes != nil { nativeProbeBudget = 2 }'
    hit = 'case .unchanged:\n                    guard let probe else { throw PCDecoder.Failure.image }'
    if 'skippedWrites' in body or any(body.count(token) != 1 for token in (marker, arm, hit, native)):
        raise ValueError('MacFrameEncoder capture comparison changed')
    return (body.replace(marker, marker + '\n    private(set) var skippedWrites = 0')
            .replace(native, '!LabVideo.compareCanvasWrites, ' + native)
            .replace(arm, 'if !LabVideo.forceWrite, ' + arm[3:])
            .replace(hit, hit + '\n                    skippedWrites += 1'))


def with_repeat_switch(body):
    # Leave committed pictures, cursor state, prediction and scratch reuse alone.
    assignment = 'previousImage = picture.image'
    token = assignment + '\n            scratch = bitmap.reusable'
    if body.count(token) != 1:
        raise ValueError('MacFrameEncoder identical surface check changed')
    return body.replace(token, 'if !LabVideo.rescan { ' + assignment + ' }\n            scratch = bitmap.reusable')


def with_canvas_switch(body, owner):
    branch = 'if !freshImport, !changed, sx == dx, let next = scrolled('
    if body.count(branch) != 1:
        raise ValueError('PCDecoder scroll comparison point changed')
    return body.replace(branch, 'if !' + owner + '.inPlace, ' + branch[3:])


def instrument_canvas(sources, folder, owner):
    decoder = CORE/'PCDesktop.swift'
    alternate = folder/(owner + 'Decoder.swift')
    alternate.write_text(with_canvas_switch(decoder.read_text(), owner))
    sources[sources.index(decoder)] = alternate


def mac(path, *, trial60=False, regions=False):
    if trial60 and regions:
        raise ValueError('Change only one variable at a time')
    # Instrument a temporary copy. Keep the app sources and transport untouched.
    source = CORE/'MacReceiver.swift'
    text = source.read_text()
    for needle, measurement in [
        ('let report = metrics.record(encoded, began: started, captured: captured, now: now)',
         'if encoded != nil { PacketProbe.sample(number, started, captured, now) } '
         'else { PacketProbe.unchanged.append([Double(number), labClock()-(now-started)]) }'),
        ('if self.frames.written(number) { self.nextFrame() }',
         'PacketProbe.wrote(encoded.wire, sequence: number, pooled: encoded.usedVideoSurface)'),
        ('if case .awaiting(let sequence) = resize, r.sequence == sequence {',
         'PacketProbe.acknowledged(r.sequence, after: now-sent, refreshUS: hint)')
    ]:
        if text.count(needle) != 1:
            raise ValueError('MacReceiver instrumentation point changed')
        text = text.replace(needle, measurement+'\n                '+needle)
    if trial60:
        # Replace only the initial connection's factory in the lab copy.
        # A resize or video_error must follow the ordinary recovery path.
        factory = ('encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy, '
                   'dictionary: dictionary, regions: regions, cadence: cadence)')
        if text.count(factory) != 2:
            raise ValueError('MacReceiver video connection setup changed')
        text = text.replace(factory, factory[:-1] + ', submitVideo: LabVideo.submit)', 1)
    # Wake delay includes the handoff back to the receiver's main actor.
    sleep = 'try await self.pace(current, nanoseconds: nanos)'
    if text.count(sleep) != 1:
        raise ValueError('MacReceiver timer changed')
    text = text.replace(sleep, sleep + '\n                            PacketProbe.sleeps.append('
                        '[labClock(), wait*1000, (ProcessInfo.processInfo.systemUptime-now-wait)*1000])')
    copy = path/source.name
    copy.write_text(text)
    sources = sorted(p for p in CORE.glob('*.swift') if p != source)
    if trial60:
        # Switch only the full-frame pool path in this test executable. The
        # baseline uses the same settings, networking, capture and compressor.
        encoder = CORE/'MacFrameEncoder.swift'
        body = encoder.read_text()
        point = 'let surface = videoEncoder?.makeFullSurface(),'
        if body.count(point) != 1:
            raise ValueError('MacFrameEncoder surface allocation changed')
        alternate = path/encoder.name
        body = with_offset_switch(with_tile_switch(body))
        alternate.write_text(body.replace(point, '!LabVideo.copyVideo, ' + point))
        sources.append(LAB/'CaptureSeries.swift')
        sources[sources.index(encoder)] = alternate
    # Build the shipping smooth preset separately. Keep the 30 Hz reference intact.
    binary = 'host60' if trial60 else ('host-regions' if regions else 'host')
    flags = ['-D', 'HANDY_REGION_LAB'] if regions else (['-D', 'HANDY_SMOOTH_LAB'] if trial60 else [])
    subprocess.run([*compiler('macosx', 'macos14.0'), *flags, *sources, copy, LAB/'Pictures.swift',
                    '-import-objc-header', LAB/'ControllerUsage.h',
                    LAB/'LabShared.swift', LAB/'HostProbe.swift', '-o', path/binary], check=True)


def sink(path, *, regions=False):
    source = CORE/'PCSession.swift'
    text = source.read_text()
    needle = 'metrics.decodeMS = Int((now - began) * 1000)'
    completed = 'metrics.decodeMS = Int((deferredDecode + timing.conversion) * 1000)'
    policy = 'deferVideo: deadline > began'
    if any(text.count(token) != 1 for token in (needle, completed, policy)):
        raise ValueError('PCSession instrumentation point changed')
    copy = path/source.name
    text = text.replace(policy, policy + ' && !WindowSink.eager')
    text = text.replace(completed, completed + '\n                WindowSink.converted(frame.sequence, timing: timing)')
    copy.write_text(text.replace(needle, needle +
                    '\n        WindowSink.record(sequence, milliseconds: (now-began)*1000, '
                    'video: kind == .h264 ? mediaStream.videoTiming : nil, pending: mediaStream.deferredVideoDecode, '
                    'scrollBytes: mediaStream.retainedScrollBytes)'))
    sources = sorted(p for p in CORE.glob('*.swift') if p != source)
    flags = ['-D', 'HANDY_REGION_LAB'] if regions else []
    instrument_canvas(sources, path, 'WindowSink')
    binary = 'clock-sink-regions' if regions else 'clock-sink'
    subprocess.run([*compiler('macosx', 'macos14.0'), *flags, *sources, copy,
                    '-import-objc-header', LAB/'ControllerUsage.h',
                    LAB/'LabShared.swift', LAB/'WindowSink.swift', LAB/'ClockSink.swift',
                    '-o', path/binary], check=True)


@contextmanager
def catalyst(*, link, video=False):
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
    harness = ["scripts/touch-ui/FileFixture.swift", "scripts/touch-ui/MotionFixture.swift",
               "scripts/UIKitLayoutCheck.swift"]
    if link:
        harness += ["-D", "HANDY_LINK_CHECK", "scripts/mobile-lab/LabShared.swift",
                    "scripts/mobile-lab/HiddenLink.swift"]
    with tempfile.TemporaryDirectory(prefix="handy-layout-") as folder:
        out = Path(folder)
        if video:
            compiler += ["-O", "-D", "HANDY_HIDDEN_VIDEO"]
            core = mobile_sources(out)
        app = out / "HandyLayoutCheck.app"
        binary = app / "Contents/MacOS/HandyLayoutCheck"
        binary.parent.mkdir(parents=True)
        info = dict(CFBundleName=binary.name, CFBundleExecutable=binary.name, CFBundleVersion="1",
                    CFBundleIdentifier="org.lanremote.handy.tests.layout", CFBundleShortVersionString="1",
                    CFBundlePackageType="APPL", LSUIElement=True, UIApplicationSupportsIndirectInputEvents=True,
                    UIDeviceFamily=[2], LSMinimumSystemVersion="13.0")
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        for directory in ("Brand", "DeviceArt"):
            shutil.copytree(UI.parent/directory, app/"Contents/Resources"/directory)
        subprocess.run([*compiler, "-enable-testing", "-module-name", "OfficeDisplayCore",
                        "-emit-module", "-emit-module-path", out / "OfficeDisplayCore.swiftmodule",
                        "-emit-object", *core, "-o", out / "OfficeDisplayCore.o"], check=True)
        subprocess.run([*compiler, "-D", "HANDY_ENTRY_CHECK", "-I", out, out / "OfficeDisplayCore.o",
                        *sources, *harness, "-o", binary], check=True)
        subprocess.run(["codesign", "--force", "--timestamp=none", "--sign", "-", app], check=True)
        yield binary


def with_color_study(body):
    """Inject the local output choices only into a private lab copy."""
    nv12 = 'kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange'
    initializer = 'init(unit: AVCAccessUnit, width: Int, height: Int) throws {'
    substitutions = [
        (initializer, 'private let output: StudyOutput\n\n    ' +
         initializer.replace('height: Int)', 'height: Int, output: StudyOutput = StudyOutput(.reference))') +
         '\n        self.output = output'),
        ('kCVPixelBufferPixelFormatTypeKey: ' + nv12, 'kCVPixelBufferPixelFormatTypeKey: output.format'),
        ('CVPixelBufferGetPixelFormatType(pixels) == ' + nv12,
         'CVPixelBufferGetPixelFormatType(pixels) == output.format'),
        ('CVPixelBufferGetPlaneCount(pixels) == 2', 'CVPixelBufferGetPlaneCount(pixels) == output.planes'),
        ('try rgb(surface.pixels)', 'try output.image(surface.pixels, fallback: rgb)'),
        ('[3, 2, 1, 0], 255, vImage_Flags(kvImageNoFlags)', '[3, 2, 1, 0], 255, self.output.flags'),
    ]
    for old, new in substitutions:
        if body.count(old) != 1:
            raise ValueError('PCVideoDecoder color study boundary changed: ' + old)
        body = body.replace(old, new)
    return body


def color(path):
    decoder = CORE/'PCVideo.swift'
    alternate = path/'ColorDecoder.swift'
    alternate.write_text(with_color_study(decoder.read_text()))
    sources = sorted(CORE.glob('*.swift'))
    sources[sources.index(decoder)] = alternate
    subprocess.run([*compiler('macosx', 'macos14.0'), *sources,
                    '-import-objc-header', LAB/'ControllerUsage.h', LAB/'Pictures.swift',
                    LAB/'ColorStudy.swift', '-o', path/'color'], check=True)


def viewer(path):
    # Extract the two real Mac view types. Keep the frame setter fileprivate by
    # compiling the benchmark in the same source file as the copy.
    remote = (UI/'Remote.swift').read_text()
    app = (UI/'HandyApp.swift').read_text()

    def section(text, first, last):
        if text.count(first) != 1 or text.count(last) != 1:
            raise ValueError('Viewer study boundary changed: ' + first)
        start = text.index(first)
        return text[start:text.index(last, start)]

    frames = section(remote, '@MainActor\nfinal class RemoteDisplayFrames:',
                     '@MainActor\nfinal class Remote:')
    canvas = section(app, 'struct DesktopBitmap: NSViewRepresentable', '#endif\n\nstruct LiveDesktop:')
    desktop = section(app, 'struct LiveDesktop: View', '/// Keep the previous viewport')
    read = 'if let frame = frames.frame {'
    if desktop.count(read) != 1:
        raise ValueError('LiveDesktop measurement point changed')
    desktop = desktop.replace(read, 'let _ = (bodyCount += 1)\n        ' + read)
    source = path/'ViewerMeasurement.swift'
    source.write_text((LAB/'ViewerProbe.swift').read_text() + '\n' + frames + canvas + desktop)
    subprocess.run([*compiler('macosx', 'macos14.0'), *sorted(CORE.glob('*.swift')),
                    '-import-objc-header', LAB/'ControllerUsage.h', source, '-o', path/'viewer'], check=True)


def mobile_sources(path):
    source = CORE/'PCSession.swift'
    text = source.read_text()
    needle = 'metrics.decodeMS = Int((now - began) * 1000)'
    receive = 'switch try mediaStream.consume(kind, data, geometry: geometry, deferVideo: deadline > began) {'
    if text.count(needle) != 1 or text.count(receive) != 1:
        raise ValueError('PCSession instrumentation point changed')
    text = text.replace(receive, 'DecodeProbe.shared.fragment(data)\n        ' + receive)
    copy = path/source.name
    copy.write_text(text.replace(needle, needle +
                    '\n        DecodeProbe.shared.decoded(sequence, duration: now - began)'))
    sources = sorted(p for p in CORE.glob('*.swift') if p != source)
    return [*sources, copy, LAB/'DecodeProbe.swift']


def mobile(path, core=True):
    command = compiler('iphonesimulator', 'ios16.0-simulator')
    obj = path/'OfficeDisplayCore.o'
    if core:
        # A threaded WMO backend emits a separate object per input even with
        # one worker. Leave the WMO backend serial for the single linked .o.
        serial = command.copy()
        index = serial.index('-num-threads')
        del serial[index:index+2]
        sources = mobile_sources(path)
        subprocess.run([*serial, '-module-name', 'OfficeDisplayCore', '-emit-module',
                        '-emit-module-path', path/'OfficeDisplayCore.swiftmodule', '-emit-object',
                        *sources, '-o', obj], check=True)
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
                                         'sink', 'region-host', 'region-sink', 'quality', 'surface', 'surface-rust',
                                         'viewer', 'color', 'hidden-pad', 'memory'])
    parser.add_argument('path', type=Path, nargs='?')
    args = parser.parse_args()
    if args.part == 'new':
        (ROOT/'.tmp').mkdir(exist_ok=True)
        print(Path(tempfile.mkdtemp(prefix='mobile-lab-', dir=ROOT/'.tmp')).relative_to(ROOT))
    else:
        folder = check_output_dir(args.path)
        if args.part == 'memory':
            memory(folder)
        elif args.part in ('mac', 'trial60', 'region-host'):
            mac(folder, trial60=args.part == 'trial60', regions=args.part == 'region-host')
        elif args.part in ('sink', 'region-sink'):
            sink(folder, regions=args.part == 'region-sink')
        elif args.part == 'hidden-pad':
            with catalyst(link=True, video=True) as binary:
                shutil.copytree(binary.parents[2], folder/'HandyLayoutCheck.app')
        elif args.part == 'color':
            color(folder)
        elif args.part == 'viewer':
            viewer(folder)
        elif args.part == 'surface-rust':
            surface_rust(folder)
        elif args.part == 'surface':
            encoder = CORE/'MacFrameEncoder.swift'
            alternate = folder/'SurfaceEncoder.swift'
            body = with_offset_switch(with_tile_switch(encoder.read_text()))
            body = with_write_switch(with_scan_switch(with_repeat_switch(body)))
            alternate.write_text(with_pool_switch(with_capture_switch(body)))
            sources = sorted(CORE.glob('*.swift'))
            sources[sources.index(encoder)] = alternate
            instrument_canvas(sources, folder, 'LabVideo')
            subprocess.run([*compiler('macosx', 'macos14.0'), *sources,
                            '-import-objc-header', LAB/'ControllerUsage.h', LAB/'Pictures.swift',
                            LAB/'CaptureSeries.swift', LAB/'SurfaceStudy.swift', '-o', folder/'surface'], check=True)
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
