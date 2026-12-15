"""All cleanup fixtures live in pytest's temporary directory."""
import importlib.util
from pathlib import Path
import plistlib

spec = importlib.util.spec_from_file_location("clean_apple", Path(__file__).with_name("clean-apple-local.py"))
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


def bundle(target, version, identity="org.lanremote.handy.mac"):
    p = target / "HandyMac.app/Contents"
    p.mkdir(parents=True)
    (p / "Info.plist").write_bytes(plistlib.dumps({"CFBundleVersion": str(version),
                                                  "CFBundleIdentifier": identity}))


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
