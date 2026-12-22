"""Cross-check the Windows-side review without Xcode or GitHub."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from scripts import check_mobile_design as design


TABLE = """# 移动端逐控件表
## 操作表

### M01

**键盘** · [返回索引](#index)

| 顺序与可见文案 | 图标语义 | 布局与热区 | 选中、可用与隐藏 | 动作、收起与恢复 | 证据 |
| --- | --- | --- | --- | --- | --- |
| 收起键盘 | 键盘带下折角 | 44 × 44 | 键盘可见 | 保留功能栏 | [原稿](#1) |
"""
AUDIT = {
    "reference": {"sha256": sha256(TABLE.replace("\n", "\r\n").encode()).hexdigest()},
    "pages": [{"page": "M01", "title": "键盘", "items": 1}],
    "controls": [{"page": "M01", "row": 1, "control": "收起键盘", "state": "aligned", "evidence": "InputDock"}],
    "summary": {"aligned": 1, "platform": 0, "pending": 0},
}


def test_design_review_binds_the_original_and_android_decisions():
    design.verify(TABLE, AUDIT)
    design.verify(TABLE.replace("\n", "\r\n"), AUDIT)
    for wrong in ("page", "row", "control", "state", "evidence"):
        changed = deepcopy(AUDIT)
        changed["controls"][0][wrong] = ""
        with pytest.raises(ValueError):
            design.verify(TABLE, changed)
    with pytest.raises(ValueError):
        design.verify(TABLE.replace("键盘带下折角", "符号"), AUDIT)


@pytest.mark.parametrize(("original", "field"), [
    ("收起键盘", "文案"), ("键盘带下折角", "图标"), ("44 × 44", "布局"),
    ("键盘可见", "显示条件"), ("保留功能栏", "操作"), ("#1", "依据"),
])
def test_single_field_change_is_not_missed(original, field):
    assert design.changes(TABLE, TABLE.replace(original, "已改")) == ["M01.1  " + field]


def test_new_removed_and_missing_design_rows_are_distinct():
    extra = TABLE + "| 放大 | 放大镜 | 44 | 有画面 | 本机放大 | [图](#2) |\n"
    assert design.changes(TABLE, extra) == ["M01.2  新增"]
    assert design.changes(extra, TABLE) == ["M01.2  移除"]
    assert not design.changes(TABLE, TABLE)
    for invalid in ("", TABLE.replace("44 × 44 |", "44 × 44"), TABLE + TABLE, TABLE.replace("### M01", "### M02")):
        with pytest.raises(ValueError):
            design.changes(TABLE, invalid)


def test_changed_implementation_does_not_silently_pass_with_the_old_design():
    assert not design.review(TABLE, TABLE, [])
    swift = "AppleApp/Handy/DesktopKeyboard.swift"
    change = design.review(TABLE, TABLE, [swift])
    assert any(swift in line for line in change)
    assert len(change) == 1
    change = design.review(TABLE, TABLE.replace("键盘带下折角", "新图标"), [swift])
    assert "M01.1  图标" in change
    assert len(change) == 2


def test_local_git_review_reports_missing_and_changed_candidate(tmp_path, monkeypatch, capsys):
    path = tmp_path / design.AUDIT
    path.parent.mkdir(parents=True)
    audit = deepcopy(AUDIT)
    audit["reference"].update(revision="a" * 40, path=design.TABLE)
    audit["android"] = "test"
    path.write_text(json.dumps(audit), "utf-8")
    monkeypatch.setattr(design, "ROOT", tmp_path)
    candidate = None
    touched = ""

    def git(*args):
        if args[:2] == ("cat-file", "blob"):
            if args[2] == "a" * 40 + ":" + design.TABLE:
                return TABLE
            assert args[2] == "b" * 40 + ":" + design.TABLE
            if candidate is None:
                raise ValueError("no table")
            return candidate
        if args[0] == "rev-parse":
            assert args[-2:] == ("--end-of-options", "local^{commit}")
            return "b" * 40
        assert args[0] == "diff" and "--no-ext-diff" in args and "--no-textconv" in args
        assert "AppleApp/Mobile.xcassets/" in args
        assert "--no-renames" in args
        assert "ipad/Sources/OfficeDisplayCore/OfficeDisplaySurface.swift" in args
        assert "ipad/Sources/OfficeDisplayCore/DesktopViewport.swift" in args
        assert "ipad/Sources/OfficeDisplayCore/PCMobile*.swift" in args
        for name in ("PCFullScreenPad", "PCDeviceKind", "PCDownloadSelection", "ActionRecipe", "PCDesktopNotice"):
            assert f"ipad/Sources/OfficeDisplayCore/{name}.swift" in args
        return touched

    monkeypatch.setattr(design, "git", git)
    assert design.check(None) == 0
    with pytest.raises(ValueError, match="设计表"):
        design.check("local")
    candidate = TABLE
    assert design.check("local") == 0
    touched = "AppleApp/Handy/MacSharing.swift\ndocs/collaboration/handy-design-v2.md\n"
    assert design.check("local") == 1
    report = capsys.readouterr().out
    assert "待复核 2" in report and "待复核 3" not in report
    assert "索取补充设计表和原稿" in report
    assert all("复核  " + path in report for path in touched.splitlines())
    touched = ""
    candidate = TABLE.replace("键盘带下折角", "折角")
    assert design.check("local") == 1
    report = capsys.readouterr().out
    assert "M01.1  图标" in report and "待复核 1" in report
    assert "索取补充设计表和原稿" not in report


def test_shared_keyboard_graphics_and_layout_are_reviewed_even_with_unchanged_rows():
    index = ("| [M16 输入](#m16) | [标题](handy-design-v2.html#keyboard) |\n"
             "| [M17 键盘](#m17) | [标题](handy-design-v2.html#keyboard) |\n")
    table = index + TABLE
    other = index.replace("#keyboard)", "#compact)", 1) + TABLE
    path = design.DOCS + "handy-design-v2/keyboard.png"
    assert design.artwork(table, table, []) == []
    assert design.artwork(table, table, [path]) == ["M16、M17  原稿图片 keyboard"]
    assert design.artwork(table, other, []) == ["M16  原稿索引"]
    assert design.artwork(table, table, [path.replace("keyboard", "mac")]) == []


def test_keyboard_notes_and_hotspots_are_reviewed_without_counting_a_new_control():
    index = "| [M17 键盘](#m17) | [粘贴](handy-design-v2.html#mini) |\n"
    original = '<script type="application/json" id="sheets">{"mini":{"tip":"粘贴","tap":[1,2]}}</script>'
    table = index + TABLE
    assert design.artwork(table, table, [], (original, original)) == []
    for old, new in (("粘贴", "剪贴板"), ("[1,2]", "[2,1]")):
        changed = original.replace(old, new)
        assert design.artwork(table, table, [], (original, changed)) == ["M17  原稿说明或热区 mini"]
    missing = '<script id="sheets">{}</script>'
    path = design.DOCS + "handy-design-v2/mini.png"
    assert design.artwork(table, table, [path], (missing, original)) == ["M17  新增原稿 mini"]
    assert design.artwork(table, table, [path], (original, missing)) == ["M17  移除原稿 mini"]
    with pytest.raises(ValueError, match="原稿"):
        design.artwork(table, table, [], (original, "<script></script>"))


def source_link(path):
    return "https://github.com/CroissanTTs/handy/blob/" + "c" * 40 + "/" + path + "#L2-L7"


def test_map_repeated_evidence_and_renamed_swift_sources_to_controls():
    path = "ipad/Sources/OfficeDisplayCore/PCSession.swift"
    moved = "ipad/Sources/OfficeDisplayCore/New/PCSettings.swift"
    before = TABLE.replace("#1", source_link(path))
    before += "| 画质 | 设置 | 44 | 已连接 | 切换 | [甲](%s) · [乙](%s) |\n" % (source_link(path), source_link(path))
    after = before.replace(source_link(path), source_link(moved), 1)
    assert design.references(before, after) == {path: ["M01.1", "M01.2"], moved: ["M01.1"]}
    result = design.review(before, after, [path, moved, "AppleApp/Handy/Other.swift"])
    assert result == ["M01.1  依据", f"复核  {path}  关联 M01.1、M01.2",
                      f"复核  {moved}  关联 M01.1", "复核  AppleApp/Handy/Other.swift"]


@pytest.mark.parametrize("url", [
    source_link("../README.swift"),
    source_link("ipad/Sources/OfficeDisplayCore/../Other.swift"),
    source_link("ipad/Sources/OfficeDisplayCore/PC*.swift"),
    source_link(":(exclude)AppleApp/Handy/Other.swift"),
    source_link("AppleApp/Handy/Example.swift").replace("CroissanTTs/handy", "other/handy"),
    source_link("AppleApp/Handy/Example.swift").replace("c" * 40, "HEAD"),
])
def test_only_fixed_local_apple_sources_are_collected(url):
    assert design.references(TABLE.replace("#1", url)) == {}


@pytest.mark.parametrize("filename", [
    "PCSession.swift", "PCPicturePreferences.swift", "PCClipboard.swift", "NewInput.swift",
])
def test_unedited_table_still_detects_a_referenced_implementation(tmp_path, monkeypatch, capsys, filename):
    swift = "ipad/Sources/OfficeDisplayCore/" + filename
    table = TABLE.replace("#1", source_link(swift))
    reference = dict(AUDIT["reference"], revision="a" * 40, path=design.TABLE,
                     sha256=sha256(table.replace("\n", "\r\n").encode()).hexdigest())
    path = tmp_path / design.AUDIT
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(dict(AUDIT, reference=reference, android="test")), "utf-8")
    monkeypatch.setattr(design, "ROOT", tmp_path)

    def git(*args):
        if args[0] == "cat-file":
            return table
        if args[0] == "rev-parse":
            return "b" * 40
        assert args[0] == "diff"
        return swift if swift in args[args.index("--")+1:] else ""

    monkeypatch.setattr(design, "git", git)
    assert design.check("local") == 1
    report = capsys.readouterr().out
    assert "待复核 1" in report and f"复核  {swift}  关联 M01.1" in report
    assert "索取补充设计表和原稿" in report
