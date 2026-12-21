"""Export native Android vector drawables from the shared A-055 artwork."""
import argparse
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

KIT = Path(__file__).resolve().parents[1] / "docs" / "collaboration" / "handy-77"
NS = "http://schemas.android.com/apk/res/android"
SVG = "{http://www.w3.org/2000/svg}"


def vector(width, height, paths):
    return (f'<vector xmlns:android="{NS}" android:width="{width}dp" android:height="{height}dp"\n'
            f'    android:viewportWidth="{width}" android:viewportHeight="{height}">\n'
            + "\n".join("    <path " + "\n        ".join(
                f'android:{k}="{value}"' for k, value in attrs.items()) + "/>" for attrs in paths)
            + "\n</vector>\n")


def bar_path(x, y, width, height, r):
    # One path per bar keeps opacity and corner geometry independent of font fallback.
    a, b = x + width, y + height
    return (f"M{x+r} {y}H{a-r}Q{a} {y} {a} {y+r}V{b-r}Q{a} {b} {a-r} {b}"
            f"H{x+r}Q{x} {b} {x} {b-r}V{y+r}Q{x} {y} {x+r} {y}Z")


def drawables():
    spec = json.loads((KIT / "session-ui.json").read_text(encoding="utf-8"))
    shapes = {}
    for symbol in ET.parse(KIT / "controls.svg").getroot():
        if symbol.tag != SVG+"symbol" or symbol.attrib["viewBox"] != "0 0 24 24":
            raise ValueError("Unexpected SVG symbol")
        path, = symbol
        name = symbol.attrib["id"]
        if not re.fullmatch("icon-[a-zA-Z]+", name) or path.tag != SVG+"path":
            raise ValueError("Expected a single stroked path")
        if not re.fullmatch(r"[MmAaHhVvZzQqLl0-9 .-]+", path.attrib["d"]):
            raise ValueError(name)
        key = re.sub("[A-Z]", lambda m: "_" + m[0].lower(), name[5:])
        if key in shapes:
            raise ValueError(key)
        shapes[key] = vector(24, 24, [{
            "fillColor": "#00000000", "strokeColor": "#FFFFFFFF",
            "strokeWidth": float(path.attrib["stroke-width"]),
            "strokeLineCap": "round", "strokeLineJoin": "round", "pathData": path.attrib["d"]
        }])
    signal = spec["signal"]
    heights = signal["barHeights"]
    width, gap, radius = (signal[k] for k in ("barWidth", "gap", "radius"))
    for n, color in enumerate(signal["activeByBars"]):
        layers = []
        for i, height in enumerate(heights):
            alpha = 1 if i < n else signal["inactiveOpacity" if n else "unknownOpacity"]
            layers.append({"fillColor": color if i < n else signal["other"], "fillAlpha": alpha,
                           "pathData": bar_path(0.25 + i * (width + gap), 17.5 - height, width, height, radius)})
        shapes[f"signal_{n}"] = vector(22, 18, layers)
    return {"handy77_" + k + ".xml": v for k, v in shapes.items()}


def export(destination):
    resources = drawables()
    if destination.exists() and (destination.is_symlink() or not destination.is_dir()):
        raise ValueError("Choose a new export directory")
    drawer = destination / "res" / "drawable"
    for parent in (destination / "res", drawer):
        if parent.is_symlink():
            raise ValueError("Unexpected symlink")
    drawer.mkdir(parents=True, exist_ok=True)
    for name, data in resources.items():
        entry = drawer / name
        if entry.is_symlink() or (entry.exists() and entry.read_text(encoding="utf-8") != data):
            raise ValueError(f"Refusing to overwrite a modified resource: {name}")
    for name, data in resources.items():
        entry = drawer / name
        if not entry.exists():
            with entry.open("x", encoding="utf-8", newline="\n") as f:
                f.write(data)
    print(f"{len(resources)} Android vectors, including five untinted signal states")
    return resources


def bundle(destination, resources):
    assets = {"res/drawable/" + name: text.encode("utf-8") for name, text in resources.items()}
    for source in (KIT / "session-ui.json", KIT / "controls.svg", KIT / "android/rc13-session.patch",
                   KIT / "android/SessionArt77.java", KIT / "android/README.md"):
        if source.is_symlink() or not source.is_file():
            raise ValueError(source.name)
        assets[source.name] = source.read_bytes()
    with BytesIO() as data:
        with ZipFile(data, "w") as z:
            for name in sorted(assets):
                part = ZipInfo(name)
                part.create_system = 3
                part.external_attr = 0o100644 << 16
                z.writestr(part, assets[name], compress_type=ZIP_DEFLATED)
        encoded = data.getvalue()
    archive = destination.with_name(destination.name + ".zip")
    if archive.is_symlink() or (archive.exists() and archive.read_bytes() != encoded):
        raise ValueError("Choose a fresh --output name for a changed bundle")
    if not archive.exists():
        with archive.open("xb") as f:
            f.write(encoded)
    with ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(assets) or any(z.read(k) != v for k, v in assets.items()):
            raise ValueError("Bundle mismatch")
    print(f"{archive.name}: verified {len(assets)} entries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=KIT.parents[2] / "build" / "Handy-77-Android")
    parser.add_argument("--bundle", action="store_true", help="Include Java, the reference patch and design files in a sibling ZIP")
    args = parser.parse_args()
    resources = export(args.output)
    if args.bundle:
        bundle(args.output, resources)
