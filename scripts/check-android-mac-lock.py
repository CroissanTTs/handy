"""Run a pinned Android desktop transport against a disposable, loopback-only Mac receiver.

No emulator, phone, screen capture, system input, downloads or persistent identities.
The JDK supplies TLS and image decoding. FFmpeg checks optional AVC keyframes or a short synthetic desktop stream.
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
RC26_RC27 = (RC25_RC26[-1], ("da68f392eb52966526745f9a6032f4494b4f4573", "85cc13024ce81ea4b6014e13fa9e7d9c4c2ef28a17bbf2e8b2f1294030383b07"))
RC27_RC28 = (RC26_RC27[-1], ("7fd2efb1d72123797d1de16c8d09129d0eadb9ab", "82c289cee4d8f8d230c63d0c8161448d651f7c0cfbdd7761e63b39c9eeb0006f"))
RC28_RC29 = (RC27_RC28[-1], ("7f90ae076db2f7177b2016c8c3fa5b7dbf03ed15", "1067a59bea686adbf5a5d6b5bba884c241fe875c3f4592542a7fd8773b0cb017"))
RC29_RC30 = (RC28_RC29[-1], ("5ea5277e1c7d3981dcb88f75b6c04cdbbd6d62d0", "fc72b87c65a7ae38945b63fd4ca1c89692095891fabb66d4ad6b3bb951db2739"))
RC30_RC31 = (RC29_RC30[-1], ("0c58822ff230f7abf88cf43321f309b584fca410", "dad9da1779851826b86365d9c02eec014c44a87a4cf650734efa588156d306ba"))
RC31_RC32 = (RC30_RC31[-1], ("4bcc2f92815c23789bbe141d51756a4462b2470e", "55520d0258ba3288ecdc3c4b3184a7f9ba573f34de425c58bc0cf516eb5a1790"))
RC32_RC33 = (RC31_RC32[-1], ("6fe5b4951da8de90f3c6a5ec02a5d2ea85b83cca", "4163cd7d286ede680465500dae8baa9c86488c6b60b98ce457488a3cc08784fd"))
RC33_RC34 = (RC32_RC33[-1], ("f52dcc6736032d6ce46645b8059945211459983d", "c6e5c2b70dba6de9f8ba8465e373642737780aadce896f7fe063e28092dd3089"))
RC34_RC35 = (RC33_RC34[-1], ("b2a567828ae8d4a9b1401ffe72991a63e16eda7a", "a70c6b73ef0857c535f9fd96b39bf6d84f0c95be18b2b2126361b4432b68681d"))
RC35_RC36 = (RC34_RC35[-1], ("902266685c4d2f60a4e44bcf4ec3dc3dcb72a10b", "bd37b77c327b7dfabfefad6f0deccfcdfa436c1a6ddf105c3d0ee553df2c7ab4"))
RC36_RC37 = (RC35_RC36[-1], ("d973ce0932cdb8285e71389cba7d80ce987bda21", "6b448947c60c6f595772202509aaff890777dac539ca0c35c1d4f1b14df62257"))
RC37_RC38 = (RC36_RC37[-1], ("ea9f3bbaf8c92f03147323a41939384de64ab1ff", "a6ffa57e4d6eacff4e4ae33dc6a374803c5eea82e009f124c5ce289d253d1daf"))
# Only the ordinary Mac viewer is used. No sign-in service, restart
# capability, saved Android identity or paired machine is involved.
RC38_RC39 = (RC37_RC38[-1], ("8b882c861baacb807a3a0d91f9fdf4a2b4fae6fb", "95de39d5b2f774d3f62a13b198d01f62f7640ac7f4a9735d65f830da75084e03"))
# Android RC 40 changes the viewer and shortcut editor. Its transport
# classes must still be identical to the reviewed RC 39 implementation.
RC39_RC40 = (RC38_RC39[-1], ("103f8d186344376b3f4258682cb0a59c3c24bb1a", "2ec277e5ea910e55cc494ffc0dbfd7dc80a8793670bf7457ca81356ae967db42"))
RC40_RC42 = (RC39_RC40[-1], ("4cc7bac9532cf0238fe96694bac2ac0202f9ee5c", "c4579c22bb929be33e7866c627a2503705925e24cdd59febf7b6a8f3d67361a2"))
KEY_CASES_40_42 = "c0a95c3ee0c43c1f9398bbcf06571cb65dbd150b06d876a4caaf09b86c3e2cf1"
REVIEWED = {
    11: PATCHES, 13: RC12_RC13, 14: RC14, 16: RC15_RC16, 17: RC16_RC17,
    20: RC19_RC20, 21: RC21, 22: RC21_RC22, 23: RC22_RC23, 24: RC23_RC24,
    25: RC24_RC25, 26: RC25_RC26, 27: RC26_RC27, 28: RC27_RC28, 29: RC28_RC29,
    30: RC29_RC30, 31: RC30_RC31,
    32: RC31_RC32, 33: RC32_RC33, 34: RC33_RC34, 35: RC34_RC35, 36: RC35_RC36, 37: RC36_RC37, 38: RC37_RC38,
    39: RC38_RC39, 40: RC39_RC40, 42: RC40_RC42,
}
EXPECTED_CHANGES = {23: {"PcPairing"}, 27: {"OfficeConnection", "PcPairing"},
                    35: {"DesktopPresence", "OfficeChannel"},
                    36: {"ConfirmedPaste", "OfficeAuth", "OfficeConnection", "PcIdentity"},
                    37: {"ConfirmedPaste", "OfficeConnection"}, 38: {"OfficeConnection"}, 39: {"OfficeConnection"}}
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


def reviewed_sources(rc):
    revisions = REVIEWED[rc]
    names = list(SOURCES)
    if rc >= 14:
        names.append("RegionalKey")
    if rc >= 16:
        names.append("DesktopPresence")
    latest = sources(*revisions[-1], names=names)
    if len(revisions) == 2:
        prior = sources(*revisions[0], names=names)
        changed = {name for name in names if prior[name] != latest[name]}
        if changed != EXPECTED_CHANGES.get(rc, set()):
            raise ValueError(f"Unexpected difference in RC {rc} transports: {sorted(changed)}")
    return latest


def run(temporary, provider, idle, policy, rc, covers=False, video_rows=False, clipboard=False, shortcuts=False):
    latest = reviewed_sources(rc)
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
    viewers = [ROOT / "scripts/android-lock/LockViewer.java"]
    if shortcuts:
        # No activity, clipboard, remote session, or OS keyboard. Only the
        # reviewed Java key layouts, labels and in-memory event sink.
        commit, digest = REVIEWED[rc][-1]
        test = subprocess.check_output(["git", "--no-replace-objects", "cat-file", "blob",
                                        commit + ":tests/java/ShortcutKeysTest.java"], cwd=ROOT)
        if hashlib.sha256(test).hexdigest() != KEY_CASES_40_42:
            raise ValueError("Unexpected shortcut fixture")
        for name, source in sources(commit, digest, ["DesktopKeys", "ShortcutKeys", "PanelInput", "Macro"]).items():
            (temporary / (name + ".java")).write_text(source, encoding="utf-8")
        (temporary / "ShortcutKeysTest.java").write_bytes(test)
        viewers = []
    if clipboard:
        viewers.append(ROOT / "scripts/android-lock/ClipboardViewer.java")
    subprocess.run([jdk / "javac", *("-J" + option for option in limits), "-proc:none", "-encoding", "UTF-8",
                    "-cp", jar, "-d", temporary, *sorted(temporary.glob("*.java")), *viewers],
                   env=java_env, cwd=temporary, check=True, timeout=45)
    print(f"Verified RC {rc} sources for {len(latest)} transport classes", flush=True)
    if len(REVIEWED[rc]) == 2:
        changes = ", ".join(sorted(EXPECTED_CHANGES.get(rc, set()))) or "none"
        previous = 40 if rc == 42 else rc - 1
        print(f"Changes since RC {previous}: {changes}", flush=True)
    if shortcuts:
        subprocess.run([jdk / "java", *limits, "-Djava.awt.headless=true", "-cp", os.pathsep.join(map(str, (temporary, jar))),
                        "com.limelight.control.ShortcutKeysTest"], env=java_env, cwd=temporary, check=True, timeout=45)
        print("Android shortcut names, layouts and synthetic key events passed")
        return
    session = temporary / "session"
    session.mkdir(mode=0o700)
    env = {key: value for key, value in os.environ.items() if not key.startswith("HANDY_")}
    if clipboard:
        env.update(HANDY_SYNC_HOST=str(session), HANDY_TEST_MENU_PASTE="1")
    else:
        env["HANDY_ANDROID_LOCK_HOST"] = str(session)
    if video_rows:
        (session / "video-rows").write_text(policy, encoding="ascii")
    references = covers and rc >= 14
    if references:
        env["HANDY_ANDROID_REFERENCE_COVERS"] = "1"
    test = "MacPairingTests/" + ("testClipboardSyncPeer" if clipboard else "testAndroidViewerUsesFreshLockFrames")
    cmd = ["swift", "test", "-j", "1", "--no-parallel", "-Xswiftc", "-j1", "--package-path", "ipad", "--filter", test]
    if covers:
        cmd = ["bash", "scripts/check-mac-entry.sh", "--android-covers"]
    mode = "idle" if idle else "quick"
    if clipboard and rc >= 38:
        mode = "shortcuts"
    elif covers:
        mode = "covers14" if references else "covers"
    elif video_rows:
        mode = "rows"
    with subprocess.Popen(cmd, cwd=ROOT, env=env) as host:
        try:
            deadline = time.monotonic() + 180
            while not (session / "port").exists():
                if host.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Test receiver did not start")
                time.sleep(0.08)
            subprocess.run([jdk / "java", *limits, "-Djava.awt.headless=true", "-Duser.home=" + str(temporary),
                            "-cp", os.pathsep.join([str(temporary), str(jar)]),
                            "com.limelight.control." + viewers[-1].stem, session, mode, policy],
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
    for rc in reversed(REVIEWED):
        if rc != 11:
            build.add_argument(f"--rc{rc}", action="store_const", dest="rc", const=rc,
                               help=f"verify and run the reviewed RC {rc} transport")
    parser.set_defaults(rc=11)
    parser.add_argument("--idle", action="store_true", help="hold the synthetic lock beyond the Android media timeout")
    parser.add_argument("--policy", choices=("office", "auto", "video"), default="office")
    parser.add_argument("--covers", action="store_true", help="Mac protection transitions and two local returns")
    parser.add_argument("--shortcuts", action="store_true", help="run the offline RC 40/42 keyboard cases without a host")
    parser.add_argument("--clipboard", action="store_true",
                        help="verify Android paste revisions against a private Mac clipboard")
    parser.add_argument("--video-rows", action="store_true",
                        help="decode an odd-width Mac AVC sequence on a reviewed RC 34 or later transport")
    args = parser.parse_args()
    if args.shortcuts and (args.rc not in (40, 42) or args.policy != "office" or args.idle or args.covers or args.video_rows or args.clipboard):
        parser.error("--shortcuts needs --rc40 or --rc42 without a session test")
    if args.clipboard and (args.rc not in (37, 38, 39, 40, 42) or args.policy != "office" or args.idle or args.covers or args.video_rows):
        parser.error("--clipboard needs --rc37 through --rc40 or --rc42 and the isolated office test")
    if args.video_rows and (args.rc < 34 or args.policy == "office" or args.idle or args.covers):
        parser.error("--video-rows needs a reviewed RC 34 or later and --policy auto or video without --idle or --covers")
    if args.covers and (args.rc < 13 or args.policy != "office" or args.idle):
        parser.error("--covers needs a reviewed RC 13 or later and the office test without --idle")
    if sys.platform != "darwin":
        parser.error("Requires a Mac, Xcode and JDK 21")
    os.nice(15)
    with tempfile.TemporaryDirectory(prefix="handy-android-lock-") as temporary:
        run(Path(temporary), args.provider, args.idle, args.policy, args.rc, args.covers, args.video_rows,
            args.clipboard, args.shortcuts)


if __name__ == "__main__":
    main()
