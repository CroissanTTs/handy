"""Exercise the launch gate only with our own signed, hidden menu apps."""
from pathlib import Path
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]


def run(root):
    bundle_id = "org.lanremote.handy.launchcheck." + str(uuid.uuid4()).lower()
    env = dict(os.environ, TMPDIR=str(root) + "/")
    keys = subprocess.check_output(
        ["/usr/bin/security", "find-identity", "-v", "-p", "codesigning"], text=True)
    identities = re.findall(r'^\s*\d+\)\s+([a-fA-F0-9]{40})\s+"Apple Development:', keys, re.M)
    if len(identities) != 1:
        raise RuntimeError("Requires one local Apple Development signing identity")
    binary = root / "launcher"
    subprocess.run(["/usr/bin/xcrun", "swiftc", "-j", "1", "-num-threads", "1",
                    "-parse-as-library", "-D", "HANDY_LAUNCH_CHECK",
                    "AppleApp/Handy/MacBuildSwitch.swift", "scripts/MacLaunchCheck.swift",
                    "-o", binary], check=True, cwd=ROOT)

    def bundle(name, version, *, valid=True):
        p = root / (name + ".app")
        exe = p / "Contents/MacOS/HandyMac"
        exe.parent.mkdir(parents=True)
        shutil.copy2(binary, exe)
        info = dict(CFBundleExecutable="HandyMac", CFBundleIdentifier=bundle_id,
                    CFBundleVersion=version, CFBundlePackageType="APPL",
                    CFBundleName="HandyLaunchCheck", LSUIElement=True, NSPrincipalClass="NSApplication")
        (p / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        key = identities[0] if valid else "-"
        result = subprocess.run(["/usr/bin/codesign", "--force", "--options", "runtime",
                                 "--timestamp=none", "--sign", key, p], capture_output=True)
        if result.returncode:
            raise RuntimeError("Failed to sign the isolated launch fixture")
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", p], check=True)
        return exe

    old, copy, new = bundle("a", "1"), bundle("b", "1"), bundle("c", "2")
    ad_hoc = bundle("other", "1", valid=False)
    children = []

    class App:
        def __init__(self, program, mode="allow", until="menu"):
            self.path = root / ("events-" + str(len(children)))
            with self.path.open("xb") as output:
                self.proc = subprocess.Popen([program, mode], stdin=subprocess.DEVNULL,
                                             stdout=output, stderr=output, cwd=root, env=env)
            children.append(self)
            if until:
                self.wait(until)
                if until == "stopped":
                    self.ended()

        def seen(self, marker):
            return marker in self.path.read_text(errors="replace").splitlines()

        def wait(self, marker):
            limit = time.monotonic() + (22 if marker == "stopped" else 7)
            while not self.seen(marker):
                if self.proc.poll() is not None or time.monotonic() > limit:
                    events = [s for s in self.path.read_text(errors="replace").splitlines()
                              if re.fullmatch("[a-z]+", s)]
                    raise AssertionError((marker, events, self.proc.poll()))
                time.sleep(0.04)

        def ended(self):
            assert self.proc.wait(timeout=4) == 0

        def finish(self):
            if self.proc.poll() is None:
                (root / f"done-{self.proc.pid}").touch()
                self.ended()

    try:
        first = App(old, "starting", "starting")
        second = App(new, until="stopped")
        assert not second.seen("confirm") and not second.seen("menu")
        (root / "release").touch()
        first.wait("menu")
        for program, mode, confirmed in ((copy, "allow", False), (new, "cancel", True),
                                        (new, "esc", True)):
            other = App(program, mode, "stopped")
            assert other.seen("confirm") == confirmed and not other.seen("unverified")
            assert not first.seen("quit") and first.proc.poll() is None
            if program == copy:
                assert other.seen("targeted"), [s for s in other.path.read_text(errors="replace").splitlines()
                                                 if re.fullmatch("[a-z]+", s)]
                first.wait("reopen")
        assert first.path.read_text(errors="replace").splitlines().count("reopen") == 1
        first.finish()
        print("Concurrent launch, same build, cancel and Esc passed", flush=True)

        other = App(ad_hoc)
        denied = App(new, until="stopped")
        assert denied.seen("unverified") and not denied.seen("confirm") and not other.seen("quit")
        other.finish()
        first = App(old, "delay")
        second = App(copy, "legacy")
        replacement = App(new)
        for app in (first, second):
            app.ended()
            assert app.seen("quit") and app.seen("exit")
        assert first.seen("released") and replacement.seen("confirm")
        kept = App(copy, "esc", "stopped")
        assert kept.seen("confirm") and not replacement.seen("quit")
        replacement.finish()
        print("Signature mismatch and two menu apps with deferred quit passed", flush=True)

        for mode in ("refuse", "timeout"):
            old_app = App(old, mode)
            attempt = App(new, until="stopped")
            assert attempt.seen("busy") and not attempt.seen("menu")
            assert old_app.seen("quit") and not old_app.seen("exit") and old_app.proc.poll() is None
            old_app.finish()
            print(mode + " preserved the original menu app and passed", flush=True)
    finally:
        (root / "release").touch(exist_ok=True)
        for child in children:
            child.finish()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    os.nice(15)
    os.umask(0o077)
    base = ROOT / ".tmp"
    base.mkdir(exist_ok=True)
    if base.is_symlink():
        raise RuntimeError("Unexpected scratch path")
    with tempfile.TemporaryDirectory(prefix="handy-launch-", dir=base) as folder:
        run(Path(folder))
