"""Check the A-055 reference against the reviewed RC13 add-file sources. No APK or device."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "docs/collaboration/handy-77/android"
BASE = "7d6cdae2ef3c12c44957196794f677bf345ecdb0"
DIGEST = "b7cdc9400bdd5c961cfc257dac624d9fe5c1dad29ba7e15c7dc312c664d78f8d"
PACKAGE = Path("app/src/main/java/com/limelight")
JAVA = """InputDock TabletSessionTools DesktopTiming ChineseUi DesktopKeyboard DesktopKeyCap
DesktopKeys ExternalKeys LiveIme LiveImeView Macro PanelInput ShortcutKeys BatchEditor
RemoteInput ComboEditor ComboLibrary ControlPanel DesktopViewport ShortcutList
SpeechUi ShortcutKeyboard MobileClipboardContent""".split()

# Compile-only declarations at the edges of the UI. No class is loaded on a device.
EDGES = """package com.limelight.control;
import android.app.Activity;
import android.widget.Button;
class OfficeActivity extends Activity {
    boolean tablet(){ throw new AssertionError(); }
    int sampleDesktopRtt(){ throw new AssertionError(); }
    static class Session {
        static class ToolState {
            boolean initialized,toolsCollapsed;
            int toolEdge;
            float toolFraction,railY;
        }
    }
}
class OfficeToolbar {
    static class ToolMark extends android.graphics.drawable.ColorDrawable {
        ToolMark(String title,int size,int color) {}
    }
}
class ConnectionScreen {
    static boolean compactTools(android.content.Context a){throw new AssertionError();}
    static void styleAction(Button b,boolean active,boolean slim){throw new AssertionError();}
    static int barDp(android.content.Context c){throw new AssertionError();}
    static int shortcutDp(android.content.Context c){throw new AssertionError();}
    static void styleTool(Button b,boolean on){throw new AssertionError();}
    static android.graphics.drawable.GradientDrawable shape(int a,int b,int c,int d){throw new AssertionError();}
}
class ClipboardReturn {}
class ClipboardSharing {
    Button button;
    interface Focus {boolean allowed();}
    interface Indicator {void sharing(boolean active);}
    ClipboardSharing(Activity a,OfficeConnection c,Focus focus,Indicator indicator){}
    void returning(ClipboardReturn c,long now){}
    void resize(int width){}
    void focused(){}
    void blur(boolean value){}
    ClipboardReturn leave(){throw new AssertionError();}
    boolean pauseForOutput(){throw new AssertionError();}
    void outputFinished(){}
    void refresh(){}
    void close(){}
}
class OfficeAuth {
    static byte[] utf8(String v,int max) throws java.io.IOException {throw new AssertionError();}
}
class OfficeConnection {
    boolean canPasteLocal(){throw new AssertionError();}
    boolean canOutput(){throw new AssertionError();}
    String clipboardPeer(){throw new AssertionError();}
    void cancelLocalPaste(){}
    interface PasteResult { void finished(String message); }
    interface OutputResult { void finished(boolean success,String message); }
    void pastePhone(String t,String h,PasteResult out){}
    void batchOutput(String t,String h,OutputResult out){}
}
class LocalPaste {
    static void paste(Activity a,OfficeConnection c,java.util.function.BooleanSupplier focused){}
}
class SpeechPanel {
    interface Host {
        boolean active();
        void requestMicrophone();
        void confirm(String text);
        void dismiss();
    }
    static class Session {void clear(){}}
    SpeechPanel(Activity a,String t,String initial,String label,Host h,Session s){}
    void cancel(){}
    void close(){}
    android.view.View view(){throw new AssertionError();}
}
class OfficeSessions {
    static int count(){throw new AssertionError();}
}
"""


PROJECTION = """package com.limelight.control;
import com.limelight.R;
import java.io.BufferedReader;
import java.io.InputStreamReader;
public class Projection {
    public static void main(String[] args) throws Exception {
        int[] expected = { R.drawable.handy77_signal_0, R.drawable.handy77_signal_1,
                           R.drawable.handy77_signal_2, R.drawable.handy77_signal_3,
                           R.drawable.handy77_signal_4 };
        String[] dirs = {"LEFT", "UP", "RIGHT", "DOWN"};
        int[] keys = {R.drawable.handy77_left, R.drawable.handy77_up,
                      R.drawable.handy77_right, R.drawable.handy77_down};
        for (int i=0; i<dirs.length; ++i) {
            if (SessionArt77.direction(PanelInput.key(dirs[i])) != keys[i]
                || SessionArt77.direction(DesktopKeys.position(dirs[i])) != keys[i])
                throw new AssertionError("Wrong arrow for "+dirs[i]);
        }
        if (SessionArt77.direction(PanelInput.key("TAB")) != 0
            || SessionArt77.direction(DesktopKeys.position("A")) != 0)
            throw new AssertionError("Unexpected direction on text key");
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in));
        String row;
        while ((row = reader.readLine()) != null) {
            String[] fields = row.split(" ");
            DesktopTiming clock = new DesktopTiming();
            clock.report(Integer.parseInt(fields[0]), 10000);
            int drawn = SessionArt77.signal(clock.bars(10000 + Long.parseLong(fields[1])));
            int want = expected[Integer.parseInt(fields[2])];
            if (drawn != want || drawn == 0) throw new AssertionError(row);
        }
    }
}
"""


def verify_signals(work):
    signal = json.loads((KIT.parent / "session-ui.json").read_text(encoding="utf-8"))["signal"]
    ns = "{http://schemas.android.com/apk/res/android}"
    paths = None
    for level, tint in enumerate(signal["activeByBars"]):
        v = ET.parse(work / "kit/res/drawable" / f"handy77_signal_{level}.xml").getroot()
        layers = v.findall("path")
        if len(layers) != 4:
            raise ValueError("Expected four signal bars")
        outlines = [p.attrib[ns+"pathData"] for p in layers]
        if paths is not None and outlines != paths:
            raise ValueError("Signal geometry changed with grade")
        paths = outlines
        for i, bar in enumerate(layers):
            color = tint if i < level else signal["other"]
            alpha = 1 if i < level else signal["inactiveOpacity" if level else "unknownOpacity"]
            if bar.attrib[ns+"fillColor"] != color or float(bar.attrib[ns+"fillAlpha"]) != alpha:
                raise ValueError(f"Unexpected tint for level {level} bar {i}")
    return "".join(f"{-1 if c['rttMicros'] is None else c['rttMicros']} {c['ageMs']} {c['bars']}\n"
                   for c in signal["tests"])


def sources(work):
    patch = subprocess.check_output(["git", "cat-file", "blob", BASE + ":patches/android.patch"], cwd=ROOT)
    if hashlib.sha256(patch).hexdigest() != DIGEST:
        raise ValueError("Unexpected Android patch")
    parts = patch.decode().split("diff --git ")
    files = [PACKAGE / ("control/" + name + ".java") for name in JAVA] + [PACKAGE / "ui/HandyUi.java"]
    for file in files:
        f = file.as_posix()
        entry, = (p for p in parts if p.startswith(f"a/{f} b/{f}\nnew file mode "))
        lines = entry.split("\n@@ ", 1)[1].splitlines()[1:]
        if not lines or not all(line.startswith("+") for line in lines):
            raise ValueError(f)
        target = work / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(line[1:] + "\n" for line in lines), encoding="utf-8")
    (work / "KeyboardPacket.java").write_text(
        "package com.limelight.nvstream.input; public class KeyboardPacket {public static final byte "
        "KEY_DOWN=3,KEY_UP=4;}", encoding="utf-8")
    target = work / PACKAGE / "control"
    shutil.copyfile(KIT / "SessionArt77.java", target / "SessionArt77.java")
    (target / "Edges.java").write_text(EDGES, encoding="utf-8")
    apply = ["git", "apply", "--no-index", "--whitespace=error"]
    candidate = KIT / "rc13-session.patch"
    subprocess.run([*apply, "--check", candidate], cwd=work, check=True)
    subprocess.run([*apply, candidate], cwd=work, check=True)
    dock = (target / "InputDock.java").read_text(encoding="utf-8")
    chrome = (target / "TabletSessionTools.java").read_text(encoding="utf-8")
    if any(c in dock for c in "⌄⌃←→↑↓") or "handy77_badge_v" not in dock:
        raise ValueError("Unconverted input icon")
    keyboard = (target / "DesktopKeyboard.java").read_text(encoding="utf-8")
    if ("boolean savedOnly=tabletRail&&!actionPage" not in dock or "this::toggleActionPage" not in dock
            or "显示粘贴、批量输入和更多按键" not in keyboard):
        raise ValueError("Missing saved shortcuts or secondary page")
    if "SessionArt77.signal(grade)" not in chrome or "meter.setText" in chrome:
        raise ValueError("Missing signal binding")
    if "host.reserve" in dock.split("minimize=new ", 1)[1].split("restore=new ", 1)[0]:
        raise ValueError("Changing the viewport while folding")
    library = (target / "ComboLibrary.java").read_text(encoding="utf-8")
    panel = (target / "ControlPanel.java").read_text(encoding="utf-8")
    if 'getString("layout_v1","[]")' not in library or 'boolean builtIn="保存"' in panel:
        raise ValueError("The empty or explicitly saved shortcuts would be misidentified")
    print("Applied the reference to eight RC13 source files")


def check(work, tool, jar):
    sources(work)
    subprocess.run([sys.executable, "-IB", ROOT / "scripts/export-handy-77-android.py",
                    "--output", "kit", "--bundle"], cwd=work, check=True)
    manifest = work / "AndroidManifest.xml"
    manifest.write_text('<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
                        'package="com.limelight"><uses-sdk android:minSdkVersion="21"/></manifest>', encoding="utf-8")
    vectors = list((work / "kit/res/drawable").glob("*.xml"))
    if len(vectors) != 18:
        raise ValueError("Expected the 13 control symbols and five signal grades")
    for v in vectors:
        ET.parse(v)
    subprocess.run([tool, "compile", "--dir", "kit/res", "-o", "icons.zip"], cwd=work, check=True)
    subprocess.run([tool, "link", "--manifest", manifest, "-I", jar, "--java", "gen",
                    "-o", "resources.ap_", "icons.zip"], cwd=work, check=True)
    print("AAPT2 compiled and linked 18 vectors")
    payload = verify_signals(work)
    if not payload:
        raise ValueError("Missing test vectors")
    (work / "Projection.java").write_text(PROJECTION, encoding="utf-8")
    flags = ["-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "-J-Xmx256m", "-encoding", "UTF-8",
             "-proc:none", "-classpath", jar, "-d", "classes"]
    (work / "classes").mkdir()
    subprocess.run(["javac", *flags, *sorted(work.rglob("*.java"))], cwd=work, check=True)
    subprocess.run(["java", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx128m",
                    "-cp", os.pathsep.join(("classes", str(jar))), "com.limelight.control.Projection"],
                   cwd=work, input=payload, text=True, check=True)
    print(f"PASS {len(payload.splitlines())} JVM signal projections, all 20 column fills and 8 direction bindings")
    print("PASS RC13 reference source compile, including the real HandyUi, keyboard and IME code, with host stubs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--tools", default="36.0.0")
    parser.add_argument("--platform", default="android-36")
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    aapt = sdk / "build-tools" / args.tools / ("aapt2.exe" if sys.platform == "win32" else "aapt2")
    android = sdk / "platforms" / args.platform / "android.jar"
    if not (aapt.is_file() and android.is_file()):
        parser.error("Select an installed SDK platform and build-tools version")
    with tempfile.TemporaryDirectory(prefix="handy-android-77-") as temp:
        check(Path(temp), aapt, android)
