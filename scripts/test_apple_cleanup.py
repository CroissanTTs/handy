"""All cleanup fixtures live in pytest's temporary directory."""
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

import pytest

spec = importlib.util.spec_from_file_location("clean_apple", Path(__file__).with_name("clean-apple-local.py"))
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


def bundle(target, version, identity="org.lanremote.handy.mac"):
    p = target / "HandyMac.app/Contents"
    p.mkdir(parents=True)
    (p / "Info.plist").write_bytes(plistlib.dumps({"CFBundleVersion": str(version),
                                                  "CFBundleIdentifier": identity,
                                                  "CFBundleExecutable": "HandyMac"}))
    (p / "MacOS").mkdir()
    (p / "MacOS/HandyMac").write_bytes(b"Mac")
    (p / "MacOS/HandyMac").chmod(0o755)


def mobile(target, version):
    p = target / "HandyMobile.app"
    p.mkdir()
    (p / "Info.plist").write_bytes(plistlib.dumps({"CFBundleVersion": str(version),
                                                  "CFBundleIdentifier": "org.lanremote.handy.mobile",
                                                  "CFBundleExecutable": "HandyMobile"}))
    (p / "HandyMobile").write_bytes(b"iOS")
    (p / "HandyMobile").chmod(0o755)


def test_mac_build_uses_a_private_product_and_never_relinks_a_running_bundle(tmp_path):
    root = tmp_path.resolve() / "Handy workspace"
    tools = root / "tools"
    tools.mkdir(parents=True)
    (root / "AppleApp").mkdir()
    (root / "scripts").mkdir()
    script = root / "scripts/build-mac-local.sh"
    shutil.copy2(Path(__file__).with_name(script.name), script)
    (root / "AppleApp/project.yml").write_text("CURRENT_PROJECT_VERSION: 49\n")
    (root / "AppleApp/Handy.icns").write_bytes(b"icns-test")
    active = root / ".tmp/HandyMacLocal/Build/Products/Release"
    bundle(active, 48)
    current = active / "HandyMac.app/Contents/MacOS/HandyMac"
    before = current.stat().st_ino, current.read_bytes()

    # Record the actual derived-data argument. Do not invoke Xcode, open
    # a keychain or use a real identity in this directory-isolation test.
    def stub(name, body):
        path = tools / name
        path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    stub("security", """echo '1) 0000000000000000000000000000000000000000 "Apple Development: Fixture"'""")
    stub("codesign", "echo 'designated => anchor apple generic'")
    stub("plutil", """case "$2" in
    CFBundleVersion) echo 49 ;;
    CFBundleIdentifier) echo org.lanremote.handy.mac ;;
    CFBundleIconFile) if [[ ! -f missing-key ]]; then echo Handy.icns; fi ;;
esac""")
    stub("xcodebuild", """
while [[ $# -gt 0 && "$1" != -derivedDataPath ]]; do shift; done
echo "$2" >> locations
path="$2/Build/Products/Release/HandyMac.app/Contents/MacOS"
mkdir -p "$path" "$path/../Resources"
cp AppleApp/Handy.icns "$path/../Resources/Handy.icns"
if [[ -f wrong-art ]]; then echo stale > "$path/../Resources/Handy.icns"; fi
echo candidate > "$path/HandyMac"
""")
    stub("ditto", 'cp -R "$1" "$2"')
    env = dict(os.environ, PATH=str(tools)+os.pathsep+"/usr/bin:/bin")

    def build():
        return subprocess.run(["/bin/bash", str(script)], env=env, cwd=root, capture_output=True)

    out = root / "build/Apple-049"
    for marker in ("missing-key", "wrong-art"):
        (root / marker).touch()
        assert build().returncode != 0 and not out.exists()
        (root / marker).unlink()
    assert len(set((root / "locations").read_text().splitlines())) == 2
    (root / "locations").rename(root / "failed-locations")
    assert build().returncode == 0
    assert (current.stat().st_ino, current.read_bytes()) == before
    assert (out / "HandyMac.app/Contents/MacOS/HandyMac").read_text().strip() == "candidate"
    repeated = build()
    assert repeated.returncode != 0 and "未覆盖".encode() in repeated.stderr
    assert len((root / "locations").read_text().splitlines()) == 1
    out.rename(root / "first-export")
    assert build().returncode == 0
    paths = [root / line for line in (root / "locations").read_text().splitlines()]
    assert len(paths) == len(set(paths)) == 2
    for path in paths:
        assert path.parent == root / ".tmp"
        assert not (path / "Build/Products/Release/HandyMac.app").exists()
    out.rename(root / "second-export")
    (root / ".tmp").rename(root / "other")
    (root / ".tmp").symlink_to(root / "other")
    linked = build()
    assert linked.returncode != 0 and "构建目录异常".encode() in linked.stderr
    assert len((root / "locations").read_text().splitlines()) == 2


def test_retention_skips_running_unrecognized_and_extra_files(tmp_path):
    root = tmp_path.resolve()
    for version in range(1, 9):
        bundle(root / f"build/Apple-{version:03d}", version)
    (root / "build/Apple-002/notes.txt").touch()
    (root / "build/Apple-009").symlink_to(root / "build/Apple-001", target_is_directory=True)
    bundle(root / "build/Apple-005-Voice", 5)
    bundle(root / "build/Apple-006-Voice", 6)
    bundle(root / "build/Apple-099", 99, "test.other.project")
    running = str(root / "build/Apple-003/HandyMac.app/Contents/MacOS/HandyMac")
    paths = cleanup.plan(root, preserve={4}, processes=[running])
    assert {p.name for p in paths} == {"Apple-001", "Apple-005", "Apple-006"}
    assert not cleanup.plan(root, processes=["HandyMac"])


def test_staging_only_clears_recognized_caches(tmp_path):
    root = tmp_path.resolve()
    for name in ["Apple012-Products", "wrong", "notes", "AppleMobileShared"]:
        p = root / ".tmp" / name
        (p / "Build").mkdir(parents=True)
        (p / "SourcePackages").mkdir()
        workspace = root / ("other" if name == "wrong" else "AppleApp/Handy.xcodeproj")
        (p / "info.plist").write_bytes(plistlib.dumps({"WorkspacePath": str(workspace)}))
    (root / ".tmp/notes/favorite.swift").touch()
    (root / ".tmp/duplicate").symlink_to(root / ".tmp/Apple012-Products", target_is_directory=True)
    sandbox = root / ".tmp/interop-abcdef1.test/ipad"
    (sandbox / ".build/checkouts").mkdir(parents=True)
    (sandbox / ".build/workspace-state.json").touch()
    (sandbox / "keep.swift").touch()
    paths = cleanup.plan(root)
    assert set(paths) == {root / ".tmp/Apple012-Products", sandbox / ".build"}
    assert root / ".tmp/AppleMobileShared" in cleanup.plan(root, current=True)
    (sandbox / ".build/checkouts/work").mkdir()
    assert sandbox / ".build" not in cleanup.plan(root)


def test_old_phone_and_tablet_results_have_to_match_their_staging_project(tmp_path):
    root = tmp_path.resolve()
    folder = root / ".tmp/apple018-ui.example"
    for name in ["Build-iPad", "Build-iPhone"]:
        location = folder / name
        (location / "Build").mkdir(parents=True)
        (location / "SourcePackages").mkdir()
        project = folder if name == "Build-iPad" else root / "other"
        (location / "info.plist").write_bytes(plistlib.dumps({"WorkspacePath": str(project / "FileChecks.xcodeproj")}))
    (folder / "keep.swift").touch()
    assert cleanup.plan(root) == {folder / "Build-iPad": "xcode"}


def test_partial_release_cannot_displace_last_two_mobile_or_mac_exports(tmp_path):
    root = tmp_path.resolve()
    for version in range(1, 6):
        path = root / f"build/Apple-{version:03d}"
        bundle(path, version)
        if version < 4:
            mobile(path, version)
    (root / "build/Apple-005/HandyMac.app/Contents/MacOS/HandyMac").write_bytes(b"")
    assert cleanup.plan(root) == {root / "build/Apple-001": "release"}


def test_latest_only_preserves_current_mac_and_mobile_for_each_variant(tmp_path):
    root = tmp_path.resolve()
    for version in (45, 46, 47, 48):
        for suffix in ("", "-Voice"):
            path = root / f"build/Apple-{version:03d}{suffix}"
            bundle(path, version)
            if version < 47 or (version == 47 and not suffix):
                mobile(path, version)
    (root / "build/Apple-048-Voice/HandyMac.app/Contents/MacOS/HandyMac").write_bytes(b"")
    running = str(root / "build/Apple-045/HandyMac.app/Contents/MacOS/HandyMac")
    paths = cleanup.plan(root, processes=[running], latest_only=True)
    assert {p.name for p in paths} == {"Apple-045-Voice", "Apple-046"}
    mobile(root / "build/Apple-048", 48)
    paths = cleanup.plan(root, preserve=[46], latest_only=True)
    assert {p.name for p in paths} == {"Apple-045", "Apple-045-Voice", "Apple-047"}


def test_latest_only_does_not_follow_unknown_releases_or_evict_single_export(tmp_path):
    root = tmp_path.resolve()
    bundle(root / "build/Apple-001", 1)
    mobile(root / "build/Apple-001", 1)
    bundle(root / "build/Apple-002", 2, "another.application")
    (root / "build/Apple-003").symlink_to(root / "build/Apple-001", target_is_directory=True)
    assert not cleanup.plan(root, latest_only=True)


@pytest.mark.parametrize("suffix", ["-Preview", "-Voice-Preview"])
def test_preview_is_a_separate_mobile_only_installation(tmp_path, suffix):
    root = tmp_path.resolve()

    def preview(version):
        path = root / f"build/Apple-{version:03d}{suffix}"
        path.mkdir(parents=True)
        mobile(path, version)
        plist = path / "HandyMobile.app/Info.plist"
        info = plistlib.loads(plist.read_bytes())
        info.update(CFBundleIdentifier="org.lanremote.handy.mobile.preview",
                    UIDeviceFamily=[1, 2], CFBundleSupportedPlatforms=["iPhoneOS"])
        plist.write_bytes(plistlib.dumps(info))
        return path

    first, second, third = (preview(v) for v in (51, 52, 53))
    (preview(54) / "HandyMobile.app/HandyMobile").write_bytes(b"")
    (preview(55) / "extra.txt").write_text("keep")
    standard = root / "build/Apple-056"
    bundle(standard, 56)
    mobile(standard, 56)
    unrelated = root / f"build/Apple-057{suffix}"
    unrelated.mkdir()
    mobile(unrelated, 57)
    phone = preview(58) / "HandyMobile.app/Info.plist"
    phone.write_bytes(plistlib.dumps(dict(plistlib.loads(phone.read_bytes()), UIDeviceFamily=[1])))
    wrong_version = preview(59) / "HandyMobile.app/Info.plist"
    wrong_version.write_bytes(plistlib.dumps(dict(plistlib.loads(wrong_version.read_bytes()), CFBundleVersion="58")))
    assert cleanup.plan(root) == {first: "release"}
    assert cleanup.plan(root, latest_only=True) == {first: "release", second: "release"}
    assert not cleanup.plan(root, preserve=[52], processes=[str(first / "HandyMobile.app/HandyMobile")],
                            latest_only=True)
    # A newer usable preview may displace a preview, never a standard package.
    preview(60)
    assert cleanup.plan(root, latest_only=True) == {first: "release", second: "release", third: "release"}


def test_staging_requires_a_matching_copy_of_every_app_and_its_contents(tmp_path):
    root = tmp_path.resolve()
    exported = root / "build/Apple-006-Voice"
    staged = root / "build/HandyApple-Voice.sample/build/Apple-006"
    bundle(exported, 6)
    bundle(staged, 6)
    mobile(staged, 6)
    assert not cleanup.plan(root)
    mobile(exported, 6)
    assert cleanup.plan(root) == {staged: "duplicate"}
    executable = staged / "HandyMobile.app/HandyMobile"
    executable.write_bytes(b"iPS")
    assert not cleanup.plan(root)
    executable.write_bytes(b"iOS")
    (staged / "HandyMobile.app/user-data").touch()
    assert not cleanup.plan(root)


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac shell entry points")
@pytest.mark.parametrize("script,binary", [("check-mac-entry.sh", "handy-entry-check"),
                                            ("read-mac-comparison.sh", "handy-read-comparison")])
@pytest.mark.parametrize("compile_exit,run_exit", [(0, 0), (23, 0), (0, 17)])
def test_short_lived_mac_checks_only_remove_their_own_output(tmp_path, script, binary, compile_exit, run_exit):
    # Test the shell's cleanup paths without launching AppKit or reading a comparison.
    root = tmp_path / "test project"
    tools = root / "scripts"
    tools.mkdir(parents=True)
    source = Path(__file__).with_name(script)
    shutil.copyfile(source, tools / script)
    if script == "check-mac-entry.sh":
        helper = source.with_name("apple_build_objects.py")
        shutil.copyfile(helper, tools / helper.name)
        data = root / "fake-products/OfficeDisplayCore.build"
        data.mkdir(parents=True)
        obj = data / "current.swift.o"
        obj.touch()
        (data / "deleted.swift.o").touch()
        (data / "output-file-map.json").write_text(json.dumps({"current.swift": {"object": str(obj)}}))
    folder = root / ".tmp"
    folder.mkdir()
    original = folder / binary
    original.write_text("unrelated")
    swift = tools / "swift"
    swift.write_text("""#!/bin/sh
test "$1 $2 $3" = "build -j 1" || exit 3
echo fake-products
""")
    compiler = tools / "xcrun"
    compiler.write_text("""#!/bin/sh
test "$1 $2 $3" = "swiftc -j 1" || exit 4
if test "$ENTRY" = "check-mac-entry.sh"; then
    found=0
    for arg do
        case "$arg" in
            */current.swift.o) test -f "$arg" || exit 10; found=1 ;;
            */deleted.swift.o) exit 11 ;;
        esac
    done
    test "$found" = 1 || exit 12
fi
while test "$#" -gt 0 && test "$1" != "-o"; do shift; done
test "$#" = 2 || exit 5
printf '#!/bin/sh\\nexit %s\\n' "$RUN_EXIT" > "$2" || exit 6
chmod +x "$2" || exit 7
exit "$COMPILE_EXIT"
""")
    for tool in (swift, compiler):
        tool.chmod(0o700)
    environment = dict(os.environ, PATH=f"{tools}:/usr/bin:/bin", ENTRY=script,
                       COMPILE_EXIT=str(compile_exit), RUN_EXIT=str(run_exit))
    result = subprocess.run(["/bin/bash", tools / script], cwd=root, env=environment, timeout=10)
    assert result.returncode == (compile_exit or run_exit)
    assert original.read_text() == "unrelated"
    assert list(folder.iterdir()) == [original]
