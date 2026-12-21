"""Stage a verified local Mac export in one location. Never launch or quit an app."""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import plistlib
import re
import runpy
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
NAME = "HandyMac.app"
EXECUTABLE = Path("Contents/MacOS/HandyMac")
signer = runpy.run_path(str(ROOT / "scripts/build-mobile-local.py"))["signer"]


def output(*args):
    return subprocess.run(args, capture_output=True, check=True).stdout


def signature(app):
    team, leaf = signer(app)
    identities = output("/usr/bin/security", "find-identity", "-v", "-p", "codesigning")
    hashes = re.findall(rb'^\s*\d+\)\s+([A-Fa-f0-9]{40})\s+"Apple Development:', identities, re.M)
    if len(hashes) != 1 or hashes[0].lower() != hashlib.sha1(leaf).hexdigest().encode():
        raise ValueError("找不到与构建匹配的唯一本机开发签名。")
    detail = subprocess.run(["/usr/bin/codesign", "-dvvv", "-r-", app], check=True, capture_output=True)
    flags = detail.stdout + b"\n" + detail.stderr
    requirement = re.search(rb"^designated => (.+)$", flags, re.M)
    digest = re.search(rb"^CDHash=([0-9a-f]+)$", flags, re.M)
    if (not digest or not requirement or b"anchor apple generic" not in requirement[1]
            or b"cdhash" in requirement[1] or b'identifier "org.lanremote.handy.mac"' not in requirement[1]):
        raise ValueError("应用的签名要求不匹配。")
    return (team, leaf, requirement[1]), digest[1]


def inspect_version(app):
    if (app.name != NAME or app.resolve() != app.absolute() or not app.is_dir()
            or not (app / EXECUTABLE).is_file() or (app / EXECUTABLE).is_symlink()):
        raise ValueError("应用路径无效或包含符号链接。")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    version = info.get("CFBundleVersion")
    if (info.get("CFBundleIdentifier") != "org.lanremote.handy.mac"
            or info.get("CFBundleExecutable") != EXECUTABLE.name or info.get("CFBundlePackageType") != "APPL"
            or not isinstance(version, str) or not re.fullmatch(r"[1-9][0-9]*", version)):
        raise ValueError("应用标识、类型或构建号不符。")
    return int(version)


def inspect(app):
    return inspect_version(app), *signature(app)


def running(app):
    return os.fsencode(app / EXECUTABLE) in output("/bin/ps", "-axww", "-o", "comm=").splitlines()


def rename(source, target, swap):
    # Darwin renamex_np atomically exchanges two bundles or creates without overwriting.
    operation = ctypes.CDLL(None, use_errno=True).renamex_np
    operation.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    operation.restype = ctypes.c_int
    if operation(os.fsencode(source), os.fsencode(target), 0x02 if swap else 0x04) != 0:
        raise OSError(ctypes.get_errno(), "无法原子替换应用。")


def current(target):
    return inspect(target) if os.path.lexists(target) else None


def install(source, target, version, *, apply=False):
    if (target.name != NAME or target.parent.resolve() != target.parent.absolute()
            or target.parent.exists() and (not target.parent.is_dir() or target.parent.stat().st_uid != os.getuid())):
        raise ValueError("应用程序目录不属于当前用户或包含链接。")
    new = inspect(source)
    if new[0] != version:
        raise ValueError("导出版本与指定的构建号不一致。")
    old = current(target)
    if old == new:
        return "当前安装已匹配。"
    if old and (old[0] >= version or old[1] != new[1]):
        raise ValueError("禁止降级、同号替换或更换签名。")
    if running(target):
        raise ValueError("安装位置的 Handy 正在运行，请先正常退出。")
    if not apply:
        return "安装检查通过，未写入应用程序目录。"

    target.parent.mkdir(mode=0o700, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=".Handy-", dir=target.parent))
    staged = directory / NAME
    keep_backup = False
    try:
        output("/usr/bin/ditto", source, staged)
        if inspect(staged) != new or current(target) != old or running(target):
            raise ValueError("暂存期间应用或运行状态发生变化。")
        rename(staged, target, old is not None)
        keep_backup = old is not None
        try:
            if inspect(target) != new or current(staged) != old:
                raise ValueError("安装校验失败。")
        except BaseException:
            # Never remove the previous bundle if rollback itself fails.
            rename(target, staged, old is not None)
            keep_backup = False
            raise
        keep_backup = False
    finally:
        if not keep_backup:
            shutil.rmtree(directory)
        else:
            print("回退未完成，已在应用程序目录的隐藏 .Handy- 子目录保留旧版。", file=sys.stderr)
    return "安装及签名复核通过，未启动应用。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--build", required=True, type=int)
    args = parser.parse_args()
    if args.build < 1:
        parser.error("构建号必须为正数。")
    source = ROOT / "build" / f"Apple-{args.build:03d}" / NAME
    target = Path.home() / "Applications" / NAME
    try:
        print(install(source, target, args.build, apply=args.apply))
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.CalledProcessError) as error:
        print(str(error) if isinstance(error, ValueError) else "安装或签名检查未通过。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
