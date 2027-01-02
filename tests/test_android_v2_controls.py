"""Regression checks that also run from the source archive without Gradle or an Apple checkout."""
from collections import Counter
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
PATCH = (ROOT / "patches" / "android.patch").read_text("utf-8")
PAGES = (5, 5, 8, 6, 4, 5, 5, 8, 4, 4, 5, 9, 4, 5, 5, 8, 7, 8, 11, 6, 4, 5, 7, 8, 5, 20, 9)


def test_each_apple_control_has_a_review_and_a_stable_address():
    audit = json.loads((ROOT / "docs/collaboration/android-v2-controls.json").read_text("utf-8"))
    assert audit["reference"]["sha256"] == "e914835b21c35668a124e0113a964c21d5ace783d4e9c18cf15ab7197566fe76"
    assert audit["reference"]["build"] == 105
    assert audit["reference"]["revision"] == "b304b83e1116f1545973fdf77c243552da8a40ea"
    assert audit["reference"]["mobileSource"] == "1613e917aa9843216c27552f31c1df0add2be10a"
    assert f'versionName "{audit["android"]}"' in PATCH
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
    by_id = {(row["page"], row["row"]): row for row in rows}
    assert by_id["M20", 6]["control"] == "外接键、转发中"
    assert by_id["M22", 2]["control"] == "复制、剪切、粘贴快捷键和系统粘贴"
    assert "确认后只发送目标粘贴键" in by_id["M22", 2]["evidence"]
    assert "再次复制同文" in by_id["M22", 2]["evidence"]
    assert "刚连 Windows" in by_id["M22", 2]["evidence"]
    assert "PasteShortcut.desktopCopy(macPeer,code,modifiers)" in PATCH
    assert "connection.offerKeyboardInput(key,direction)" in PATCH
    assert "localPaste.needsWindowsWrite(revision)" in PATCH
    assert "PasteShortcut.keycap(macPeer,stroke)" in PATCH
    assert "layout.mappedControlPaste(left,right)" in PATCH
    assert 'features.contains("clipboard-input-v1")' in PATCH
    assert by_id["M02", 2]["state"] == "aligned"
    assert by_id["M02", 3]["control"] == "刷新已知设备状态"
    assert 'FILTERS={"全部设备","已配对","已固定"}' in PATCH
    assert "刷新设备状态并搜索局域网" not in PATCH
    assert 'case "searchNearby": startLocalSearch(true)' in PATCH
    assert 'UNSUPPORTED("不支持查询")' in PATCH
    assert "系统听写或键盘输入" in PATCH
    assert by_id["M06", 3]["control"] == "本次核对安全码、机主已指定这台设备"
    assert by_id["M06", 3]["state"] == "aligned"
    assert by_id["M07", 4]["state"] == "aligned"
    for key in [("M09", 2), ("M11", 3), ("M12", 4), ("M14", 1)]:
        assert by_id[key]["state"] == "aligned"
    assert "临时授权" in by_id["M24", 1]["evidence"]
    assert "超时" in by_id["M24", 1]["evidence"]
    assert by_id["M24", 6]["state"] == "aligned"
    assert by_id["M25", 2]["state"] == "aligned"
    assert by_id["M26", 8]["control"] == "定位光标"
    assert by_id["M26", 12]["control"] == "本机平移与捏合"
    assert all(by_id["M26", row]["state"] == "aligned" for row in range(6, 13))
    assert by_id["M11", 5]["control"] == "受限空间、仅显示"
    assert by_id["M26", 20]["control"] == "旧平板竖屏操作区"
    assert "自动命名" in by_id["M19", 6]["evidence"]
    assert "拖动排序" in by_id["M19", 3]["evidence"]
    assert "440 dp" in by_id["M19", 1]["evidence"]
    assert "完整键位" in by_id["M19", 3]["evidence"]
    assert "226 dp" in by_id["M19", 4]["evidence"]
    assert "全部添加" in by_id["M19", 10]["control"]
    assert "图标" in by_id["M19", 11]["control"]
    assert "重新" in by_id["M23", 5]["evidence"] or "再次" in by_id["M23", 5]["evidence"]
    assert "44 dp" in by_id["M26", 4]["evidence"]
    assert "40 个 UTF-16" in by_id["M19", 6]["evidence"]
    assert "保存顺序" in by_id["M16", 2]["evidence"]
    assert "Mac 只保留视口" in by_id["M27", 8]["evidence"]
    assert all(delay in by_id["M27", 8]["evidence"] for delay in ("3 秒", "15 秒"))
    assert "名称 · 序号" in by_id["M01", 2]["evidence"]
    assert "120 秒" in by_id["M02", 3]["evidence"]
    assert "双向滚动位置" in by_id["M16", 4]["evidence"]
    assert "从读屏隐藏" in by_id["M17", 7]["evidence"]
    assert "OfficeStill.dropPixels" in PATCH and "presence.covered(windowCovered)" in PATCH
    assert "focusTimer" not in PATCH and "pauseInBackground(session)" in PATCH
    assert "首帧前" in by_id["M27", 9]["evidence"]
    assert by_id["M27", 9]["control"] == "恢复失败、返回"
    for page, first, last, exceptions in [("M26", 13, 20, {17, 19}), ("M27", 1, 9, {4})]:
        for row in range(first, last + 1):
            assert by_id[page, row]["state"] == ("platform" if row in exceptions else "aligned")
    assert by_id["M16", 4]["control"] == "打开电脑键盘、收起电脑键盘"
    assert by_id["M17", 5]["control"] == "取消、单独发送"
    assert by_id["M17", 6]["control"] == "粘贴本机文字、剪贴板"
    assert by_id["M18", 1]["state"] == "aligned"
    assert by_id["M18", 2]["state"] == "platform"
    for token in ("retireHeaderActions()", "refreshQuickPaste()", "quickPasteVisible()",
                  "final class OfficeCompactTools", "sendCompactDraft(", "OfficeSessions.Ended"):
        assert token in PATCH
    assert next(r for r in rows if (r["page"], r["row"]) == ("M16", 6))["control"] == "收起键盘、弹出键盘"


def test_mobile_review_links_still_point_into_their_android_class_and_test():
    """Verify every citation using only tracked files, including after line shifts."""
    directory = ROOT / "docs/collaboration"
    audit = json.loads((directory / "android-v2-controls.json").read_text("utf-8"))
    tag = audit["android"].rsplit("rc.", 1)[1]
    assert tag.isdigit()
    page = (directory / f"windows-apple-android-rc{tag}.md").read_text("utf-8")
    rows = [line for line in page.splitlines() if re.match(r"^\| M\d\d\.\d+ ", line)]
    assert len(rows) == len(audit["controls"])
    patch = PATCH.splitlines()
    files = {s.rsplit("/", 1)[-1]: i for i, s in enumerate(patch)
             if s.startswith("+++ b/app/src/main/java/com/limelight/control/")}
    tests = {}
    for row, control in zip(rows, audit["controls"]):
        key = f'{control["page"]}.{control["row"]}'
        label = control["control"].replace("|", r"\|")
        assert row.startswith(f"| {key} {label} | "), key
        source, test = re.findall(r"\[([^\]]+)\]\(\.\./\.\./([^)]+)\)", row)
        cls, first, last = re.fullmatch(r"(\w+\.java) (\d+)–(\d+)", source[0]).groups()
        start, stop = map(int, re.fullmatch(r"patches/android\.patch#L(\d+)-L(\d+)", source[1]).groups())
        base = files[cls] + 2
        assert (start, stop) == (base + int(first), base + int(last)), key
        assert 0 < start <= stop <= len(patch) and all(s.startswith("+") for s in patch[start-1:stop]), key
        name, line = re.fullmatch(r"(\w+Test) (\d+)", test[0]).groups()
        assert test[1] == f"tests/android/tablet/{name}.java#L{line}", key
        if name not in tests:
            tests[name] = (ROOT / f"tests/android/tablet/{name}.java").read_text("utf-8").splitlines()
        body, index = tests[name], int(line) - 1
        assert 0 <= index < len(body) and "void " in body[index], key
        assert any("@Test" in s for s in body[max(0, index-4):index+1]), key


def test_every_action_points_to_real_vector_artwork():
    icons = re.findall(r'^\+\s+case "([^"]+)": return R\.drawable\.(handy(?:77|_ui)_\w+);$', PATCH, re.M)
    assert len(icons) == len(dict(icons)) == 100
    for name in ("return", "hand.draw", "desktopcomputer", "chart.bar", "chart.bar.fill", "gyroscope", "pause.circle", "scope",
                 "minus.magnifyingglass", "plus.magnifyingglass", "magnifyingglass.circle.fill"):
        assert dict(icons)[name] == "handy_ui_" + name.replace(".", "_")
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

    # The collapse icon is a complete keyboard and a separate down-chevron.
    # Both states used to pass an existence check even with only a single line.
    attribute = "{http://schemas.android.com/apk/res/android}"
    for name in ("handy77_keyboard", "handy77_keyboard_hide"):
        art = ET.fromstring(resources[name])
        assert art.attrib[attribute + "viewportWidth"] == art.attrib[attribute + "viewportHeight"] == "24"
        paths = [p.attrib[attribute + "pathData"] for p in art.iter("path")]
        assert any(path.count("M") >= 15 for path in paths), name
        if name.endswith("_hide"):
            points = list(map(float, re.findall(r"\d+(?:\.\d+)?", paths[-1])))
            assert len(points) == 6
            x1, y1, x2, y2, x3, y3 = points
            assert 0 < x1 < x2 < x3 < 24 and 16 < y1 == y3 < y2 < 24


def test_mobile_artwork_matches_the_apple_svg_including_the_hollow_v():
    svg = ET.parse(ROOT / "docs/collaboration/handy-design-v2-icons.svg")
    symbols = {node.attrib["id"]: node for node in svg.findall(".//{*}symbol")}
    assert len(symbols) == 20
    android = "{http://schemas.android.com/apk/res/android}"
    for name, symbol in symbols.items():
        key = re.sub("[A-Z]", lambda m: "_" + m[0].lower(), name)
        marker = f"+++ b/app/src/main/res/drawable/handy102_{key}.xml\n"
        assert PATCH.count(marker) == 1, name
        part = PATCH.split(marker, 1)[1].split("\ndiff --git ", 1)[0]
        icon = ET.fromstring("\n".join(line[1:] for line in part.splitlines() if line.startswith("+")))
        assert icon.attrib[android + "viewportWidth"] == icon.attrib[android + "viewportHeight"] == "24"
        actual = [path.attrib[android + "pathData"] for path in icon.iter("path")]
        expected = [path.attrib["d"] for path in symbol.iterfind(".//{*}path")]
        assert actual == expected and len(actual) >= 1, name
        if name == "virtualKeyboard":
            cut = list(icon.iter("path"))[-1]
            assert cut.attrib[android + "fillType"] == "evenOdd"
            assert actual[-1].count("M") == 2


def test_v2_keyboard_srgb_including_dark_monochrome():
    # Table order follows Apple 84. Zero represents a normal key in the last two columns.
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
