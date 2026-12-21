"""Run a pinned Android desktop transport against a disposable, loopback-only Mac receiver.

No emulator, phone, screen capture, system input, downloads or persistent identities.
The JDK supplies TLS and image decoding. FFmpeg checks optional AVC keyframes.
The adapters below provide the Android framework and Moonlight types on the JVM.
"""
import argparse
import hashlib
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
PATCHES = (
    ("99c65b4a2a214eabb31aeab21d8fceafb2528fb5", "25127c6c479906ec261c0b631cbbf7f6747179ff21e4ef86ba056c99b2715b94"),
    ("72e564c8fe366a40f849ca2e38c04cdc407a624a", "73f9a6bd1cf487bf1db3799796358a3d7d1dbd62acf83754353199a29e6d5bd5"),
)
RC12_RC13 = (
    ("810eade0e7d270222b5785a072e6bf4dfe5693c0", "3484896dec78e9fafc9e1a5ebc7b973aa4addd129489d30bda3918c604d95f67"),
    ("7de816733394062b063cd5b4f8f32631116f9c44", "b7cdc9400bdd5c961cfc257dac624d9fe5c1dad29ba7e15c7dc312c664d78f8d"),
)
RC14 = (("ef5f752d43bf745ff950a82cdfa7a6252e62c572", "1344c5832ba564b89e4246df0090897b95434bc65294cb86aa8e3606cc6cb3ca"),)
RC15_RC16 = (
    ("34dd488dac8c13e81358930c0f64802e5ff660f8", "4ec19ebd5c3473792eafb7dd6dc2aa33680350f99535072f2dd570e03d58ba77"),
    ("f1f61eec037daefb19b677ef24e36e950107991c", "2f66a8574b5f020c610b2099e9ca7819cccb3b0753131c21e7ef2305d947c2e8"),
)
RC16_RC17 = (RC15_RC16[-1], ("58759630387dbbf4e7481a8314850c8ac1781264", "064d1c89b6993cd6248aac1cf178354a3a93fc2b4b73f4c817794b63bf94ad0a"))
RC19_RC20 = (("aeda512dfa435b15f7faf6407eec43f4a67beeab", "071942a1bcf256a74419d0ecb778edf00362f046c1299083903ca31b0ee9637c"),
             ("474fceb5552dab220a55b21da5732c1fe049df09", "d0eb251c84810150e925e2f5b3a472953f85802ee0142752a4225b22d21c5540"))
RC21 = (("7c6b4068b441bd0a94939c9a1edeee53ce788141", "fef75e2de210362db303d3769f5027f699599224b0ac2f47736d14f1a091f35b"),)
RC21_RC22 = (*RC21, ("ac743af50371ebc77309192acd7fcf355cb800b8", "6e24222ef03796f5dd902cf50d5a1d3cf95cb78d4ad20c4ec71d3d7c50c10756"))
RC22_RC23 = (RC21_RC22[-1], ("bbf410b9b5c01ec82c615ef7622596fd33215c9d", "5c8ae77e767242fca15e02d9f112d9c25a1c2e07e62ab8e11617f0d0590eca8c"))
RC23_RC24 = (RC22_RC23[-1], ("3888dd812e5c22db40c4272609cf54ec04d50f5a", "883fcc6fc2ccb263eb35d687dee127d52ba7a6673bd0fc6a979525ea76c3838c"))
RC24_RC25 = (RC23_RC24[-1], ("af35258e30e2f9422601799b5c04bbd3b1113429", "e4b05c91ed8b1b6af24609145b366ec07e655277d7876d390277fa78556b57c9"))
RC25_RC26 = (RC24_RC25[-1], ("5aa03714e04ace635cbad59a791c07be6c03791e", "e6100bfdce86d222c48cb203c89bf4b626c66df99b025bce63a6c958eb2712cd"))
PROVIDER = "986b0fb92ec10e0c66b43e036ce0077e6150cfaecd1db9fb92b56672e157afe5"
SOURCES = """ChineseUi ConfirmedPaste DesktopRelease FileTransfer HostAddress MobileSyncLink
OfficeAuth OfficeChannel OfficeConnection OfficeFrame OfficeFrameOrder OfficeInputQueue
OfficePacketReader OfficeStatus OfficeVideoFrame PcIdentity PcPairing RemoteInput""".split()
STUBS = {
    "Context": """package android.content;
        public record Context(java.io.File dir) {
            public java.io.File getNoBackupFilesDir() { return dir; }
            public Context getApplicationContext() { return this; }
        }""",
    "AtomicFile": """package android.util;
        import java.io.*;
        public record AtomicFile(File path) {
            public FileInputStream openRead() throws IOException { return new FileInputStream(path); }
            public FileOutputStream startWrite() throws IOException { return new FileOutputStream(path); }
            public void finishWrite(FileOutputStream out) throws IOException { out.close(); }
            public void failWrite(FileOutputStream out) throws IOException { out.close(); }
        }""",
    "Build": """package android.os;
        public class Build { public static class VERSION { public static final int SDK_INT = 33; } }""",
    "KeyboardPacket": """package com.limelight.nvstream.input;
        public interface KeyboardPacket { byte KEY_DOWN = 3, KEY_UP = 4; }""",
    "LimelightCryptoProvider": """package com.limelight.nvstream.http;
        public interface LimelightCryptoProvider {
            java.security.cert.X509Certificate getClientCertificate();
            java.security.PrivateKey getClientPrivateKey();
        }""",
    "PlatformBinding": """package com.limelight.binding;
        public class PlatformBinding {
            public static com.limelight.nvstream.http.LimelightCryptoProvider getCryptoProvider(android.content.Context c) {
                throw new AssertionError("Unexpected Moonlight identity in a Handy session");
            }
        }""",
}


def sources(commit, digest, names=SOURCES):
    patch = subprocess.check_output(["git", "cat-file", "blob", commit + ":patches/android.patch"], cwd=ROOT)
    if hashlib.sha256(patch).hexdigest() != digest:
        raise ValueError("Unexpected Android patch")
    parts = patch.decode().split("diff --git ")
    files = {}
    for name in names:
        path = f"app/src/main/java/com/limelight/control/{name}.java"
        block, = (v for v in parts if v.startswith(f"a/{path} b/{path}\nnew file mode "))
        _, added = block.split("\n@@ ", 1)
        files[name] = "".join(line[1:] for line in added.splitlines(keepends=True) if line.startswith("+"))
    return files


def run(temporary, provider, idle, policy, patches, covers=False):
    if patches in (RC15_RC16, RC16_RC17, RC19_RC20, RC21_RC22, RC22_RC23, RC23_RC24, RC24_RC25, RC25_RC26):
        names = [*SOURCES, "RegionalKey", "DesktopPresence"]
        first, latest = (sources(*spec, names=names) for spec in patches)
        changed = {name for name in names if first[name] != latest[name]}
        if changed != ({"PcPairing"} if patches == RC22_RC23 else set()):
            raise ValueError("Unexpected difference between the pinned Android transports")
    elif patches == RC21:
        latest = sources(*RC21[0], names=[*SOURCES, "RegionalKey", "DesktopPresence"])
    elif patches == RC14:
        latest = sources(*RC14[0], names=[*SOURCES, "RegionalKey"])
    else:
        first, latest = (sources(*spec) for spec in patches)
        if first != latest:
            raise ValueError("The two Android transports now need separate tests")
    jar = temporary / "provider.jar"
    data = provider.read_bytes()
    if hashlib.sha256(data).hexdigest() != PROVIDER:
        raise ValueError("Expected bcprov-jdk18on 1.85.2 from the pinned Android lockfile")
    jar.write_bytes(data)
    for name, contents in {**STUBS, **latest}.items():
        (temporary / (name + ".java")).write_text(contents, encoding="utf-8")
    jdk = Path(subprocess.check_output(["/usr/libexec/java_home", "-v", "21"], text=True).strip()) / "bin"
    limits = ["-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1"]
    java_env = {"PATH": "/usr/bin:/bin", "HOME": str(temporary), "TMPDIR": str(temporary)}
    if policy != "office":
        decoder = shutil.which("ffmpeg")
        if not decoder:
            raise RuntimeError("Video negotiation needs a local ffmpeg for the headless sink")
        java_env["HANDY_TEST_FFMPEG"] = str(Path(decoder).resolve())
    subprocess.run([jdk / "javac", *("-J" + option for option in limits), "-proc:none", "-encoding", "UTF-8",
                    "-cp", jar, "-d", temporary, *sorted(temporary.glob("*.java")),
                    ROOT / "scripts/android-lock/LockViewer.java"], env=java_env, cwd=temporary, check=True, timeout=45)
    if patches in (RC15_RC16, RC16_RC17, RC19_RC20, RC21_RC22, RC23_RC24, RC24_RC25, RC25_RC26):
        pair = {RC15_RC16: "15/16", RC16_RC17: "16/17", RC19_RC20: "19/20", RC21_RC22: "21/22",
                RC23_RC24: "23/24", RC24_RC25: "24/25", RC25_RC26: "25/26"}[patches]
        print(f"Verified identical RC {pair} sources for {len(latest)} transport classes", flush=True)
    elif patches == RC22_RC23:
        print(f"Verified RC 23 sources for {len(latest)} transport classes. Only PcPairing differs from RC 22.", flush=True)
    elif patches == RC21:
        print(f"Verified RC 21 sources for {len(latest)} transport classes", flush=True)
    elif patches == RC14:
        print(f"Verified RC 14 sources for {len(latest)} transport classes", flush=True)
    else:
        versions = "12/13" if patches == RC12_RC13 else "10/11"
        print(f"Verified identical RC {versions} sources for the {len(SOURCES)} transport classes", flush=True)
    session = temporary / "session"
    session.mkdir(mode=0o700)
    env = dict(os.environ, HANDY_ANDROID_LOCK_HOST=str(session))
    references = covers and patches in (RC14, RC15_RC16, RC16_RC17, RC19_RC20, RC21, RC21_RC22, RC22_RC23, RC23_RC24, RC24_RC25, RC25_RC26)
    if references:
        env["HANDY_ANDROID_REFERENCE_COVERS"] = "1"
    else:
        env.pop("HANDY_ANDROID_REFERENCE_COVERS", None)
    test = "MacPairingTests/testAndroidViewerUsesFreshLockFrames"
    cmd = ["swift", "test", "-j", "1", "--no-parallel", "-Xswiftc", "-j1", "--package-path", "ipad", "--filter", test]
    if covers:
        cmd = ["bash", "scripts/check-mac-entry.sh", "--android-covers"]
    with subprocess.Popen(cmd, cwd=ROOT, env=env) as host:
        try:
            deadline = time.monotonic() + 180
            while not (session / "port").exists():
                if host.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Test receiver did not start")
                time.sleep(0.08)
            subprocess.run([jdk / "java", *limits, "-Djava.awt.headless=true", "-Duser.home=" + str(temporary),
                            "-cp", os.pathsep.join([str(temporary), str(jar)]),
                            "com.limelight.control.LockViewer", session,
                            "covers14" if references else "covers" if covers else "idle" if idle else "quick", policy],
                           cwd=temporary, env=java_env, check=True, timeout=65)
            if host.wait(timeout=15) != 0:
                raise RuntimeError("Mac receiver assertions failed")
        finally:
            if host.poll() is None:
                (session / "abort").touch()
                try:
                    host.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    host.terminate()
                    try:
                        host.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        host.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", type=Path, required=True, help="local bcprov-jdk18on-1.85.2.jar")
    build = parser.add_mutually_exclusive_group()
    build.add_argument("--rc26", action="store_true", help="compare RC 25 and 26 transports and run RC 26")
    build.add_argument("--rc25", action="store_true", help="compare RC 24 and 25 transports and run RC 25")
    build.add_argument("--rc24", action="store_true", help="compare RC 23 and 24 transports and run RC 24")
    build.add_argument("--rc23", action="store_true", help="compare RC 22/23 and run RC 23 with the reviewed renewal change")
    build.add_argument("--rc22", action="store_true", help="compare the pinned RC 21/22 transports and run RC 22")
    build.add_argument("--rc21", action="store_true", help="use pinned RC 21 with explicit invitation scopes")
    build.add_argument("--rc20", action="store_true", help="compare the pinned RC 19/20 transports and run RC 20")
    build.add_argument("--rc17", action="store_true", help="compare the pinned RC 16/17 transports and run RC 17")
    build.add_argument("--rc16", action="store_true", help="compare the pinned RC 15/16 transports and run RC 16")
    build.add_argument("--rc14", action="store_true", help="test the pinned RC 14 transport")
    build.add_argument("--rc13", action="store_true", help="test the reviewed RC 12 and RC 13 transport")
    parser.add_argument("--idle", action="store_true", help="hold the synthetic lock beyond the Android media timeout")
    parser.add_argument("--policy", choices=("office", "auto", "video"), default="office")
    parser.add_argument("--covers", action="store_true", help="Mac app lock covers and two local returns, with --rc13, --rc14, --rc16, --rc17, --rc20, --rc21, --rc22, --rc23, --rc24, --rc25 or --rc26")
    args = parser.parse_args()
    if args.covers and (not (args.rc13 or args.rc14 or args.rc16 or args.rc17 or args.rc20 or args.rc21 or args.rc22 or args.rc23 or args.rc24 or args.rc25 or args.rc26) or args.policy != "office" or args.idle):
        parser.error("--covers needs --rc13, --rc14, --rc16, --rc17, --rc20, --rc21, --rc22, --rc23, --rc24, --rc25 or --rc26 and the standard office test without --idle")
    if sys.platform != "darwin":
        parser.error("Requires a Mac, Xcode and JDK 21")
    os.nice(15)
    with tempfile.TemporaryDirectory(prefix="handy-android-lock-") as temporary:
        patches = (RC25_RC26 if args.rc26 else RC24_RC25 if args.rc25 else
                   RC23_RC24 if args.rc24 else RC22_RC23 if args.rc23 else
                   RC21_RC22 if args.rc22 else RC21 if args.rc21 else RC19_RC20 if args.rc20 else
                   RC16_RC17 if args.rc17 else RC15_RC16 if args.rc16 else
                   RC14 if args.rc14 else
                   RC12_RC13 if args.rc13 else PATCHES)
        run(Path(temporary), args.provider, args.idle, args.policy, patches, args.covers)


if __name__ == "__main__":
    main()
