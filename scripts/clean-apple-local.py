"""Prune only recognized, reproducible Handy Apple outputs. Dry run unless --apply."""
import argparse
from collections import Counter
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
SHARED = {"HandyMacLocal", "AppleMobileShared", "AppleTouchShared", "MobileVoice"}
XCODE = {"Build", "CompilationCache.noindex", "Index.noindex", "Logs", "ModuleCache.noindex",
         "SDKStatCaches.noindex", "SourcePackages", "TestResults", "info.plist"}
SWIFT = {"artifacts", "checkouts", "repositories", "workspace-state.json", ".lock", "build.db",
         "debug", "release", "debug.yaml", "release.yaml", "plugin-tools.yaml", "handy-simulator",
         "arm64-apple-macosx", "x86_64-apple-macosx"}


def directory(path):
    return path.is_dir() and not path.is_symlink() and path.resolve() == path


def folders(path):
    return sorted(p for p in path.iterdir() if directory(p)) if directory(path) else []


def plist(path):
    if path.is_file() and path.resolve() == path and path.stat().st_size < 1_048_576:
        try:
            data = plistlib.loads(path.read_bytes())
            if isinstance(data, dict):
                return data
        except (OSError, plistlib.InvalidFileException, ValueError):
            pass
    return {}


def release(path, version, *, preview=False):
    names = {p.name for p in path.iterdir()}
    if preview:
        if names != {"HandyMobile.app"}:
            return False
    elif "HandyMac.app" not in names or not names <= {"HandyMac.app", "HandyMobile.app"}:
        return False
    for name in names:
        mac = name == "HandyMac.app"
        info = plist(path / name / ("Contents/Info.plist" if mac else "Info.plist"))
        target = "mobile.preview" if preview else ("mac" if mac else "mobile")
        if info.get("CFBundleIdentifier") != "org.lanremote.handy." + target:
            return False
        if preview and (info.get("UIDeviceFamily") != [1, 2] or info.get("CFBundleSupportedPlatforms") != ["iPhoneOS"]):
            return False
        if info.get("CFBundleVersion") != str(version) or info.get("CFBundleExecutable") != Path(name).stem:
            return False
        binary = path / name / ("Contents/MacOS/HandyMac" if mac else "HandyMobile")
        if (not binary.is_file() or binary.resolve() != binary
                or not os.access(binary, os.X_OK) or not binary.stat().st_size):
            return False
    return True


def identical_tree(a, b):
    """Never classify another build with the same version as a byte-identical export."""
    if a.is_symlink() or b.is_symlink():
        return False
    if a.is_dir() and b.is_dir():
        names = {p.name for p in a.iterdir()}
        return names == {p.name for p in b.iterdir()} and all(identical_tree(a / n, b / n) for n in sorted(names))
    if not a.is_file() or not b.is_file() or a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as x, b.open("rb") as y:
        while True:
            chunk = x.read(262144)
            if chunk != y.read(262144):
                return False
            if not chunk:
                return True


def no_checkouts(path):
    for child in ("checkouts", "repositories"):
        p = path / child
        if p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir()))):
            return False
    return True


def swift_build(path):
    return (directory(path) and (path / "workspace-state.json").is_file()
            and {f.name for f in path.iterdir()} <= SWIFT and no_checkouts(path))


def derived(path, project, nested=False):
    if not directory(path):
        return False
    workspace = plist(path / "info.plist").get("WorkspacePath")
    names = (("FileChecks.xcodeproj", "BudgetChecks.xcodeproj") if nested else
             ("AppleApp/Handy.xcodeproj", "scripts/touch-ui/TouchChecks.xcodeproj", "ipad"))
    return (workspace in {str(project / x) for x in names}
            and {f.name for f in path.iterdir()} <= XCODE and directory(path / "Build")
            and directory(path / "SourcePackages") and no_checkouts(path / "SourcePackages"))


def in_use(path, processes):
    prefix = str(path) + "/"
    for line in processes:
        if prefix in line:
            return True
        if line.endswith(("HandyMac", "HandyMobile")) and not Path(line.strip()).is_absolute():
            return True
    return False


def plan(root, preserve=(), processes=(), current=False, latest_only=False):
    paths = {}
    builds = folders(root / "build")
    # Track Mac and mobile independently. A new Mac alone must not evict the
    # only mobile package, even when the owner wants just the latest exports.
    generations = 1 if latest_only else 2
    for suffix in ("", "-Voice", "-Preview", "-Voice-Preview"):
        variants = {}
        for path in builds:
            match = re.fullmatch(r"Apple-(\d{3,})" + suffix, path.name)
            if match and release(path, int(match[1]), preview=suffix.endswith("-Preview")):
                variants[int(match[1])] = path
        recent = sorted(variants, reverse=True)
        mobile = [v for v in recent if (variants[v] / "HandyMobile.app").is_dir()]
        keep = set(preserve).union(recent[:generations], mobile[:generations])
        for version in recent:
            if version not in keep:
                paths[variants[version]] = "release"
    for path in builds:
        early = re.fullmatch(r"W-00([2-7])", path.name)
        if early:
            version = int(early[1]) if int(early[1]) >= 5 else 1
            if version not in preserve and release(path, version):
                paths[path] = "release"
    for project in [root] + [p for p in builds if re.fullmatch(r"Handy(?:Mac-\d{3}|Apple-Voice)\.\w+", p.name)]:
        staging = project != root
        voice = staging and project.name.startswith("HandyApple-Voice.")
        for d in folders(project / ".tmp"):
            if (current or d.name not in SHARED or (staging and not voice)) and derived(d, project):
                paths[d] = "xcode"
            if re.fullmatch(r"(apple\d+-ui|budget-check\d+)\.\w+", d.name):
                for device in ("Build-iPad", "Build-iPhone"):
                    if derived(d / device, d, nested=True):
                        paths[d / device] = "xcode"
            if re.fullmatch(r"Apple\d{3}-(ASan|Auto)", d.name) and swift_build(d):
                paths[d] = "swift"
            if re.fullmatch(r"(interop-(release-)?[a-f0-9]{7,}|baseline-\d+|apple\d+-(ui|repaint)|"
                            r"Apple\d+-(Compare|Pointer)|budget-check\d+)\.\w+", d.name):
                for target in [d, d / "baseline"]:
                    cache = target / "ipad/.build"
                    if swift_build(cache):
                        paths[cache] = "swift"
            if re.fullmatch(r"study-window\.\w+", d.name):
                for trial in folders(d):
                    cache = trial / "ipad/.build"
                    if trial.name.isdecimal() and swift_build(cache):
                        paths[cache] = "swift"
        cache = project / "ipad/.build"
        if (current or (staging and not voice)) and swift_build(cache):
            paths[cache] = "swift"
        if staging:
            for d in folders(project / "build"):
                m = re.fullmatch(r"Apple-(\d{3,})", d.name)
                if m and release(d, int(m[1])):
                    # Staging may contain the only copy of an unfinished build.
                    copy = root / "build" / (d.name + ("-Voice" if voice else ""))
                    if (directory(copy) and release(copy, int(m[1])) and not in_use(d, processes)
                            and all(identical_tree(app, copy / app.name) for app in d.iterdir())):
                        paths[d] = "duplicate"
    return {p: kind for p, kind in paths.items() if not in_use(p, processes)}


def processes():
    return subprocess.check_output(["ps", "-axo", "comm="], text=True).splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete the listed generated outputs")
    parser.add_argument("--include-current-caches", action="store_true", help="also remove shared build caches")
    parser.add_argument("--latest-only", action="store_true",
                        help="retain one generation per platform and variant instead of two")
    parser.add_argument("--keep-build", action="append", default=[], type=int)
    parser.add_argument("--sizes", action="store_true", help="measure allocated file sizes before cleanup")
    args = parser.parse_args()
    os.chdir(ROOT)
    os.nice(15)
    protected = ["build", ".tmp", "ipad/.build"]
    if (not (ROOT / "AppleApp/project.yml").is_file()
            or subprocess.check_output(["git", "ls-files", "--", *protected])
            or not shutil.rmtree.avoids_symlink_attacks):
        raise SystemExit("Cannot confirm local build roots")
    paths = plan(ROOT, args.keep_build, processes(), args.include_current_caches, args.latest_only)
    print(dict(Counter(paths.values())))
    if args.sizes and paths:
        result = subprocess.check_output(["du", "-sk", *[str(p.relative_to(ROOT)) for p in paths]], text=True)
        counts = Counter()
        for row in result.splitlines():
            size, name = row.split("\t", 1)
            counts[paths[ROOT / name]] += int(size)
        print("Allocated KiB before deduplication", dict(counts), "total", sum(counts.values()))
    if not args.apply:
        for p in paths:
            print(p.relative_to(ROOT))
        return
    removed = Counter()
    available = shutil.disk_usage(ROOT).free
    # Recheck known markers, process locations and directory identity immediately
    # before removal. Never remove symlink targets, parent staging trees or sources.
    identities = {p: (p.stat().st_dev, p.stat().st_ino) for p in paths}
    for index, (p, kind) in enumerate(sorted(paths.items(), key=lambda pair: pair[1])):
        if index % 5 == 0:
            active = processes()
            if any(Path(s.strip()).name in {"swift-build", "swift-test", "swift-frontend", "xcodebuild",
                                              "xctest", "swiftc", "xcodegen"} for s in active):
                print("Build in progress, leaving remaining outputs intact")
                break
            remaining = plan(ROOT, args.keep_build, active, args.include_current_caches, args.latest_only)
        if p not in remaining or not directory(p):
            continue
        if (p.stat().st_dev, p.stat().st_ino) != identities[p]:
            continue
        # A user may have launched a product from a cache after the plan.
        if in_use(p, processes()):
            continue
        shutil.rmtree(p)
        removed[kind] += 1
        time.sleep(0.04)
    print("Removed", dict(removed), "free-space change (bytes)", shutil.disk_usage(ROOT).free - available)


if __name__ == "__main__":
    main()
