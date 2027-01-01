"""Compare the two actual mobile key layouts without an emulator or a connection.

Run with a local, reviewed Apple checkout containing the portrait keyboard.
Uses the JDK and Swift compiler on PATH. All generated files stay in a
temporary directory. Nothing connects to a desktop or sends input.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (280, 300, 320, 325, 333, 360, 375, 390, 393, 402, 414, 428, 430, 440, 463, 512, 540,
          568, 584, 600, 632, 667, 687, 688, 728, 753, 754, 768, 808, 809, 810, 820, 834,
          860, 912, 995, 996, 1024, 1080, 1180, 1194, 1366)
NAMES = ('Macro', 'PanelInput', 'ShortcutKeys', 'RegionalKey', 'DesktopKeys')

JAVA = """package com.limelight.control;
import java.util.List;

final class DeckMatrix {
    public static void main(String[] args) {
        for(int v=0;v<8;v++) {
            boolean mac=v>=3;
            int windows=v==0?72:v==2?104:86;
            DesktopKeys.Region region=DesktopKeys.Region.values()[mac?v-3:0];
            for(String argument:args) {
                int width=Integer.parseInt(argument);
                boolean paged=DesktopKeys.needsPages(mac,windows,width,44,3);
                for(DesktopKeys.Page p:DesktopKeys.Page.values()) {
                    List<DesktopKeys.Slot> slots=paged
                            ? DesktopKeys.fitted(mac,region,p,width,44,3)
                            : new DesktopKeys.Layout(mac,p==DesktopKeys.Page.NUMBERS,width,44,72,3,windows,region).keys;
                    for(DesktopKeys.Slot k:slots)
                        System.out.println(v+" "+width+" "+p.ordinal()+" "+k.position+" "+(paged?1:0)
                                +" "+k.left+" "+k.top+" "+k.right+" "+k.bottom);
                }
            }
        }
    }
}
"""

SWIFT = """import Foundation

typealias K = ComputerKeyboardLayout
let variants = WindowsKeyboardSize.allCases.map { (false, $0, MacKeyboardRegion.mainland) }
    + MacKeyboardRegion.allCases.map { (true, WindowsKeyboardSize.tkl86, $0) }
for (v, (mac, win, reg)) in variants.enumerated() {
    for argument in CommandLine.arguments.dropFirst() {
        let width = CGFloat(Int(argument)!)
        for (p, page) in K.Page.allCases.enumerated() {
            let layout = K.presented(mac: mac, extended: page == .numbers, available: width,
                                     windows: win, region: reg, page: page)
            for key in layout.keys {
                let code: Int
                if let regional = PCKeys.regionalCode(key.id) {
                    code = regional
                } else {
                    var keyboard = PCKeyboard()
                    let down = keyboard.change(key.id, down: true)
                    guard down.count == 1, case let .key(k, true) = down[0], keyboard.release() == [.key(k, false)]
                    else { print("Unsupported key", key.id); exit(1) }
                    code = k
                }
                let f = key.frame
                print(v, Int(width), p, code, layout.paged ? 1 : 0,
                      Double(f.minX), Double(f.minY), Double(f.maxX), Double(f.maxY))
            }
        }
    }
}
"""


def android(directory):
    """Read just the five complete Java additions in the reviewed Moonlight diff."""
    lines = (ROOT / "patches/android.patch").read_text("utf8").splitlines()
    files = []
    for name in NAMES:
        filename = name + ".java"
        start = lines.index("+++ b/app/src/main/java/com/limelight/control/" + filename) + 1
        hunk = re.fullmatch(r"@@ -0,0 \+1,(\d+) @@", lines[start])
        if not hunk:
            raise ValueError("Expected complete addition of " + filename)
        count = int(hunk[1])
        body = lines[start + 1:start + 1 + count]
        if len(body) != count or not all(line.startswith("+") for line in body):
            raise ValueError("Incomplete " + filename)
        (directory / filename).write_text("".join(line[1:] + "\n" for line in body), "utf8")
        files.append(filename)
    (directory / "DeckMatrix.java").write_text(JAVA, "utf8")
    subprocess.run(["javac", "-proc:none", "-encoding", "UTF-8", "-d", ".", *files, "DeckMatrix.java"],
                   cwd=directory, check=True)
    return ["java", "-cp", ".", "com.limelight.control.DeckMatrix"]


def apple(directory, checkout):
    core = checkout / "ipad/Sources/OfficeDisplayCore"
    # Just the enum cases, omitting the transport and its framework dependencies.
    session = (core / "PCSession.swift").read_text("utf8")
    start = session.index("public enum PCInput: Equatable {")
    end = session.index("    func packet(", start)
    (directory / "PCInput.swift").write_text(session[start:end] + "}\n", "utf8")
    (directory / "main.swift").write_text(SWIFT, "utf8")
    subprocess.run(["swiftc", "-D", "HANDY_LAYOUT_TEST", core / "PCKeys.swift", core / "PCKeyboard.swift",
                    "PCInput.swift", checkout / "AppleApp/Handy/ComputerKeyboardLayout.swift",
                    "main.swift", "-o", "layout"], cwd=directory, check=True)
    return [directory / "layout"]


def read_keys(program, directory):
    result = {}
    inventory = {}
    output = subprocess.check_output([*program, *map(str, WIDTHS)], cwd=directory, text=True)
    for line in output.splitlines():
        fields = line.split()
        key = tuple(map(int, fields[:5]))
        if len(fields) != 9 or key in result:
            raise ValueError("Invalid or duplicate key " + line)
        result[key] = tuple(map(float, fields[5:]))
        inventory.setdefault(key[:2], set()).add(key[3])
    spec = json.loads((ROOT / "docs/protocol/pc-physical-keys-v2.json").read_text("utf8"))
    standard = {wire for wire, mac in spec["positions"]}
    for variant in range(8):
        extra = {6: {0x17d, 0x173, 0x17b, 0x179}, 7: {0x156}}.get(variant, set())
        for width in WIDTHS:
            if inventory.get((variant, width)) != standard | extra:
                raise ValueError(f"Missing or unexpected key for variant {variant} at {width}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apple_root", type=Path, help="local Apple source with the proposed layout applied")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="handy-key-layout-") as tmp:
        directory = Path(tmp)
        java = read_keys(android(directory), directory)
        swift = read_keys(apple(directory, args.apple_root.resolve()), directory)
    differences = java.keys() ^ swift.keys()
    if differences:
        raise ValueError(f"Different targets (variant, width, page, wire code, paged) {sorted(differences)[:4]}")
    for key, rect in java.items():
        # Android rounds each edge to the nearest pixel at test density 1.
        if not all(abs(a - b) <= 0.5001 for a, b in zip(rect, swift[key])):
            raise ValueError(f"Different hit area at {key} Android {rect} Apple {swift[key]}")
    print(f"{len(java)} key rectangles match across {len(WIDTHS)} widths and 8 layouts")


if __name__ == "__main__":
    main()
