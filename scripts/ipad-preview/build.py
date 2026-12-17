"""Build the offline iPad session prototype from local Git objects and optional test views."""

import argparse
import base64
import json
from pathlib import Path
import re
import struct
import subprocess


SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
DESIGN = "50259b0c21196b5fe7254b344d74e54652e29d0b"
DEFAULT = "Handy-iPad-Prototype.html"
SIZES = {"portrait": (820, 1180), "landscape": (1180, 820)}
SCENES = ("immersive", "floating", "session")


def design(name):
    """Read only the fixed Windows design snapshot, without executing the design page."""
    try:
        return subprocess.check_output(
            ["git", "cat-file", "blob", f"{DESIGN}:docs/handy-design/{name}"],
            cwd=ROOT, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"Missing design snapshot {DESIGN[:8]}. Fetch codex/windows first.") from exc


def data_url(content, kind):
    return "data:image/" + kind + ";base64," + base64.b64encode(content).decode("ascii")


def references(directory):
    """Only the six offscreen session images from check-mobile-layout.py are used."""
    if directory is None:
        return {}
    directory = directory.absolute()
    if directory != directory.resolve() or ROOT / ".tmp" not in directory.parents or not directory.is_dir():
        raise ValueError("Choose a generated session sample folder inside the project .tmp directory.")
    images = {}
    for orientation, (width, height) in SIZES.items():
        for scene in SCENES:
            path = directory / f"{scene}-{width}x{height}.png"
            if path.resolve() != path or not path.is_file() or path.stat().st_size > 4_194_304:
                raise ValueError(f"Invalid session fixture {path.name}")
            data = path.read_bytes()
            if (not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                    or data[16:24] != struct.pack(">II", width, height)):
                raise ValueError(f"Invalid sample dimensions for {path.name}")
            images[f"{orientation}_{scene}"] = data_url(data, "png")
    return images


def art(document):
    # Include the symbols used by the toolbar, not the design page's runtime.
    design_html = design("index.html").decode()
    icons = {key: markup for markup, key in re.findall(
        r'(<symbol id="ic-([a-zA-Z0-9-]+)"[^>]*>.*?</symbol>)', design_html
    )}
    selected = sorted(key for key in icons if f"'{key}'" in document or f'"{key}"' in document)
    missing = set(re.findall(r'data-i="([^"]+)"', document)) - set(selected)
    if missing or not selected:
        raise ValueError("Missing design icons: " + ", ".join(sorted(missing)))
    symbols = "".join(icons[name] for name in selected)
    logo = design("assets/handy-small.svg").decode().replace("#A94320", "#ffb65f").replace('"32"', '"25"')
    if re.search(r"<script|href=|\son[a-z]+=|<style|<foreignObject", symbols + logo, re.I):
        raise ValueError("Expected plain vector symbols")
    notice = design("NOTICE.txt").decode().replace("--", "—")
    sprite = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
    sprite += symbols + "</defs></svg>\n<!-- " + notice + " -->"
    document = document.replace("@@MARK@@", logo).replace("@@SPRITE@@", sprite)
    for name in ("tide", "clay", "ridge"):
        document = document.replace("@@" + name.upper() + "@@", data_url(design(f"assets/{name}.webp"), "webp"))
    return document


def render(directory=None):
    page = (SOURCE / "index.html.in").read_text(encoding="utf-8")
    for token, file in (("STYLE", "controls.css"), ("CONTROLS", "controls.js"), ("COMPARE_LOGIC", "compare.js")):
        page = page.replace("@@" + token + "@@", (SOURCE / file).read_text(encoding="utf-8"))
    page = art(page)
    page = page.replace("@@PHOTOS@@", json.dumps(references(directory), separators=(",", ":")))
    if "@@" in page or "connect-src 'none'" not in page or "<script src=" in page:
        raise ValueError("Incomplete or externally linked prototype")
    return page.encode("utf-8")


def export(name, data):
    if not re.fullmatch(r"Handy-iPad-[A-Za-z0-9_-]+\.html", name):
        raise ValueError("Use a filename like Handy-iPad-Prototype.html")
    folder = ROOT / "build"
    if folder.resolve() != folder or folder.is_symlink():
        raise ValueError("Expected a local build directory")
    folder.mkdir(exist_ok=True)
    target = folder / name
    if target.is_symlink():
        raise ValueError("Cannot write an alias")
    try:
        with target.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if not target.is_file() or target.stat().st_size != len(data) or target.read_bytes() != data:
            raise ValueError("Choose another --name to keep your existing preview.") from None
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default=DEFAULT, help="filename under build, existing files are kept")
    parser.add_argument("--samples", type=Path, help="offscreen iPad session fixtures under .tmp")
    args = parser.parse_args()
    try:
        target = export(args.name, render(args.samples))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(target.relative_to(ROOT), "with layout annotations" if args.samples else "without native images")


if __name__ == "__main__":
    main()
