"""Regression checks that also run from the source archive without Gradle or an Apple checkout."""
from collections import Counter
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
PATCH = (ROOT / "patches" / "android.patch").read_text("utf-8")
PAGES = (5, 5, 8, 6, 4, 5, 5, 8, 4, 4, 4, 9, 4, 5, 5, 8, 7, 8, 9, 6, 4, 5, 4, 8, 5, 5)


def test_each_apple_control_has_a_review_and_a_stable_address():
    audit = json.loads((ROOT / "docs/collaboration/android-v2-controls.json").read_text("utf-8"))
    assert audit["reference"]["sha256"] == "09f3bdc7834b77b86265697c00d4d3406ce68d47fccd524fb55edb5a0658d0ba"
    pages = [(f"M{i:02}", count) for i, count in enumerate(PAGES, start=1)]
    assert [(p["page"], p["items"]) for p in audit["pages"]] == pages
    rows = audit["controls"]
    assert [(r["page"], r["row"]) for r in rows] == [
        (page, row) for page, count in pages for row in range(1, count + 1)
    ]
    assert all(r["control"].strip() and r["evidence"].strip() for r in rows)
    assert Counter(r["state"] for r in rows) == Counter(audit["summary"])
    assert set(audit["summary"]) == set(audit["states"])
    assert not audit["summary"]["pending"]
    assert next(r for r in rows if (r["page"], r["row"]) == ("M16", 6))["control"] == "收起键盘、弹出键盘"


def test_every_action_points_to_real_vector_artwork():
    icons = re.findall(r'^\+\s+case "([^"]+)": return R\.drawable\.(handy(?:77|_ui)_\w+);$', PATCH, re.M)
    assert len(icons) == len(dict(icons)) == 91
    assert dict(icons)["keyboard.chevron.compact.down"] == "handy77_keyboard_hide"
    resources = {}
    for part in PATCH.split("\ndiff --git "):
        name = re.match(r"a/app/src/main/res/drawable/(handy(?:77|_ui)_\w+)\.xml ", part)
        if name:
            resources[name[1]] = "\n".join(
                line[1:] for line in part.splitlines() if line.startswith("+") and not line.startswith("+++")
            )
    for symbol, resource in icons:
        vector = ET.fromstring(resources[resource])
        assert vector.tag == "vector", symbol
        assert any(p.get("{http://schemas.android.com/apk/res/android}pathData") for p in vector.iter("path")), symbol


def test_v2_keyboard_srgb_including_dark_monochrome():
    # Table order follows Apple 82. Zero represents a normal key in the last two columns.
    reference = """
c5c6c8 e5e5e6 343539 000000 000000
e8c9cc f4dfe1 593c45 000000 000000
dedb96 eeecc2 494721 000000 000000
505771 626b8b ffffff 000000 000000
bacbdc 26262a f5f5f7 000000 000000
c8c9cc 26262a f5f5f7 000000 000000
ded2bf 26262a f5f5f7 000000 000000
404954 26262a f5f5f7 000000 000000
202126 26262a f5f5f7 000000 000000
d0d4da fcfcfd 282d36 e4e7eb 000000
202327 36393e f8f8f9 494e55 000000
beb8af f5f0e4 403b35 d5ccbe a24435
8798aa e9eff5 25374f b7c9df 355b87
768d84 e9efeb 203e36 b8d1c7 31634c
9692a6 f0eef7 453b58 d1c9e4 665188
202124 363638 f6f5f3 4e4e53 af4718
"""
    expected = {tuple(int(field, 16) for field in line.split()) for line in reference.splitlines() if line.strip()}
    assert len(expected) == 16
    assert "this(plate,0x26262a,0xf5f5f7)" in PATCH
    assert "this(plate,cap,ink,cap,0)" in PATCH
    actual = set()
    for value in re.findall(r"\bnew Colors\((0x[0-9a-f, x]+)\)", PATCH):
        parts = tuple(int(field, 0) for field in value.split(","))
        if len(parts) == 1:
            parts += (0x26262A, 0xF5F5F7)
        if len(parts) == 3:
            parts += (0, 0)
        actual.add(parts)
    assert expected == actual
