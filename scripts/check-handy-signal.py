"""Compare Apple and Android signal grading offline. No socket, simulator or device."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs/collaboration/handy-77/session-ui.json"
SWIFT = ROOT / "ipad/Sources/OfficeDisplayCore/PCTransportTiming.swift"
ANDROID = "7d6cdae2ef3c12c44957196794f677bf345ecdb0"
DIGEST = "b7cdc9400bdd5c961cfc257dac624d9fe5c1dad29ba7e15c7dc312c664d78f8d"
VM = ["-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx192m"]
TEST_SWIFT = """
import Foundation
while let line = readLine() {
    let values = line.split(separator: " ").map { Double($0)! }
    var timing = PCTransportTiming()
    timing.record(seconds: values[0] / 1_000_000, input: false, at: 10)
    timing.record(seconds: 0.001, input: true, at: 11)
    print(timing.signalBars(at: 10 + values[1] / 1000))
}
"""
TEST_JAVA = """
package com.limelight.control;
import java.io.*;
public class Check {
    public static void main(String[] args) throws IOException {
        BufferedReader r = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = r.readLine()) != null;) {
            String[] fields = line.split(" ");
            DesktopTiming timer = new DesktopTiming();
            timer.report(Integer.parseInt(fields[0]), 10000);
            System.out.println(timer.bars(10000 + Long.parseLong(fields[1])));
        }
    }
}
"""


def source():
    blob = subprocess.check_output(["git", "cat-file", "blob", ANDROID + ":patches/android.patch"], cwd=ROOT)
    if hashlib.sha256(blob).hexdigest() != DIGEST:
        raise ValueError("Unexpected Android patch")
    path = "app/src/main/java/com/limelight/control/DesktopTiming.java"
    block, = (part for part in blob.decode().split("diff --git ")
              if part.startswith(f"a/{path} b/{path}\nnew file mode "))
    lines = block.split("\n@@ ", 1)[1].splitlines()[1:]
    if not lines or not all(line.startswith("+") for line in lines):
        raise ValueError("Expected one DesktopTiming source")
    return "\n".join(line[1:] for line in lines) + "\n"


def check(work, jar):
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    cases = spec["signal"]["tests"]
    if spec["baseline"]["android"] != ANDROID or not cases:
        raise ValueError("Missing cases or unexpected baseline")
    # Input is provided as data on stdin. Null means the platform's invalid sample.
    payload = "".join(f"{-1 if c['rttMicros'] is None else c['rttMicros']} {c['ageMs']}\n" for c in cases)
    failures = []

    def verify(name, command):
        raw = subprocess.check_output(command, cwd=work, text=True, input=payload)
        results = list(map(int, raw.splitlines()))
        if len(results) != len(cases):
            raise ValueError("Unexpected output for " + name)
        for i, (case, got) in enumerate(zip(cases, results)):
            if got != case["bars"]:
                failures.append(f"{name} vector {i + 1}: expected {case['bars']}, got {got}")
        print(f"{name}: {len(cases)} signal cases")

    main = work / "main.swift"
    main.write_text(TEST_SWIFT, encoding="utf-8")
    subprocess.run(["xcrun", "swiftc", "-j", "1", SWIFT, main, "-o", work / "check"], cwd=work, check=True)
    verify("Apple", [work / "check"])
    if jar:
        (work / "DesktopTiming.java").write_text(source(), encoding="utf-8")
        (work / "Check.java").write_text(TEST_JAVA, encoding="utf-8")
        subprocess.run(["javac", *["-J" + flag for flag in VM], "-encoding", "UTF-8", "-proc:none",
                        "-classpath", jar, "-d", ".", "DesktopTiming.java", "Check.java"], cwd=work, check=True)
        verify("Android RC13", ["java", *VM, "-cp", ".", "com.limelight.control.Check"])
    if failures:
        raise SystemExit("\n".join(failures))
    print("PASS signal vectors")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--android-jar", type=Path, help="Also compare RC13 using a local Android SDK android.jar")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="handy-signal-") as output:
        check(Path(output), args.android_jar.resolve() if args.android_jar else None)
