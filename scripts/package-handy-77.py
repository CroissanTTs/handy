"""Build the single-file Handy 77 interaction reference without fetching assets."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "docs" / "collaboration" / "handy-77"
SOURCE = KIT.with_suffix(".html")
SLOT = '<script id="coversData" type="application/json">{}</script>'
# Approved synthetic samples. Do not pick up a device capture dropped in this directory.
COVERS = {
    "permission": "02c442b1f47a05a6ccd7cc61849a700be5f009b46ecb6f5c349d19912ce04d53",
    "preparing": "f49a830e12d8bd9e5520c15953a136dacee2587571c218d71f51795b4ba85067",
    "restoring": "d925a54fbbbf59a206fb3904ca2727a193c91049c9b03d70e9d0a128207375f5",
    "restricted": "0ebfff5e1f88d1045d9d3ff9687ecd0d0a01f5bfa59e23f557feccd2d4e5953e",
    "retry": "229714a73f40202fafe1856f023fdad71cfa19a0dda920c70551321afe522679",
    "wake": "6dc4cdabd5b103728a9cd6b7bb24c88a6d4695bcf8d0914414693f5aa235964d",
    "wakeOnly": "57caa06495f80d30fc7a388507c36bc946d57e7d0176b52ab303de9565368179",
}


def bundle():
    html = SOURCE.read_text(encoding="utf-8")
    if html.count(SLOT) != 1:
        raise ValueError("Missing or duplicate cover bundle")
    spec = html.split('<script id="spec" type="application/json">', 1)[1].split("</script>", 1)[0]
    if json.loads(spec) != json.loads((KIT / "session-ui.json").read_text(encoding="utf-8")):
        raise ValueError("Inline contract differs from session-ui.json")
    icons = (KIT / "controls.svg").read_text(encoding="utf-8").split("\n", 1)[1].split("</svg>", 1)[0]
    if not icons.strip() or icons not in html:
        raise ValueError("Inline symbols differ from controls.svg")
    assets = {}
    for name, digest in COVERS.items():
        image = KIT / ("cover-" + name + ".jpg")
        if image.is_symlink() or not image.is_file():
            raise ValueError(name)
        data = image.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unreviewed sample: {name}")
        assets[name] = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    return html.replace(SLOT, SLOT.replace("{}", json.dumps(assets, separators=(",", ":"))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    html = bundle()
    print("Checked seven synthetic covers, controls and session contract")
    if not args.check:
        output = ROOT / "build" / "Handy-77-Design.html"
        if output.is_symlink() or output.parent.is_symlink():
            parser.error("Expected a local build directory")
        output.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as temp:
            stage = Path(temp) / "design.html"
            stage.write_text(html, encoding="utf-8")
            stage.replace(output)
        print(f"{output.name} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
