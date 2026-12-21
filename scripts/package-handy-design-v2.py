"""Make a portable, network-free copy of the reviewed Handy design reference."""

import argparse
import base64
import binascii
import json
import re
import struct
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "collaboration" / "handy-design-v2.html"
IMAGES = SOURCE.with_suffix("")
SLOT = '<script type="application/json" id="bundle">{}</script>'


def checked_image(path):
    """Reject metadata, unexpected PNG chunks, trailing bytes and corrupt images."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Not a reference image: {path.name}")
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(path.name)
    offset = 8
    chunks = []
    while offset + 12 <= len(raw):
        size, tag = struct.unpack_from(">I4s", raw, offset)
        end = offset + 12 + size
        if tag not in (b"IHDR", b"sRGB", b"IDAT", b"IEND") or end > len(raw):
            raise ValueError(f"Unexpected chunk in {path.name}")
        if binascii.crc32(raw[offset + 4:end - 4]) != struct.unpack_from(">I", raw, end - 4)[0]:
            raise ValueError(f"Bad CRC in {path.name}")
        chunks.append(tag)
        offset = end
        if tag == b"IEND":
            break
    if (offset != len(raw) or chunks[:1] != [b"IHDR"] or chunks[-1:] != [b"IEND"]
            or b"IDAT" not in chunks or chunks.count(b"IHDR") != 1):
        raise ValueError(f"Invalid PNG sequence: {path.name}")
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def bundle():
    text = SOURCE.read_text(encoding="utf-8")
    if text.count(SLOT) != 1:
        raise ValueError("Expected a single empty image bundle")
    start = '<script type="application/json" id="sheets">'
    sheets = json.loads(text.split(start, 1)[1].split("</script>", 1)[0])
    if not sheets or any(not re.fullmatch(r"[a-z][a-z0-9]*", name) for name in sheets):
        raise ValueError("Invalid screen names")
    if {p.stem for p in IMAGES.glob("*.png")} != set(sheets):
        raise ValueError("Screen names and PNG files differ")
    images = {}
    for name, sheet in sheets.items():
        if not sheet["links"] or not set(sheet["links"]).issubset(sheets):
            raise ValueError(f"Broken route in {name}")
        images[name] = checked_image(IMAGES / (name + ".png"))
    for item in ("pro", "tower", "imac", "laptop"):
        images["art-" + item] = checked_image(ROOT / "AppleApp" / "DeviceArt" / (item + ".png"))
    packed = SLOT.replace("{}", json.dumps(images, separators=(",", ":")))
    return text.replace(SLOT, packed), len(sheets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "Handy-Design-V2.html")
    parser.add_argument("--check", action="store_true", help="Validate sources without creating an output")
    args = parser.parse_args()
    html, count = bundle()
    print(f"{count} synthetic PNG files, metadata and linked views checked")
    if args.check:
        return
    target = args.output
    if target.is_symlink() or target.suffix.lower() != ".html" or target.resolve() == SOURCE.resolve():
        parser.error("Choose a separate HTML output")
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "reference.html"
        stage.write_text(html, encoding="utf-8")
        stage.replace(target)
    print(f"{target.name} ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
