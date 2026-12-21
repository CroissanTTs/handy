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
    assert any("补" in line and "原稿" in line for line in change)
    change = design.review(TABLE, TABLE.replace("键盘带下折角", "新图标"), [swift])
    assert "M01.1  图标" in change
    assert not any("补" in line and "原稿" in line for line in change)


def test_local_git_review_reports_missing_and_changed_candidate(tmp_path, monkeypatch, capsys):
    path = tmp_path / design.AUDIT
    path.parent.mkdir(parents=True)
    audit = deepcopy(AUDIT)
    audit["reference"].update(revision="a" * 40, path=design.TABLE)
    audit["android"] = "test"
    path.write_text(json.dumps(audit), "utf-8")
    monkeypatch.setattr(design, "ROOT", tmp_path)
    candidate = None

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
        return ""

    monkeypatch.setattr(design, "git", git)
    assert design.check(None) == 0
    with pytest.raises(ValueError, match="设计表"):
        design.check("local")
    candidate = TABLE
    assert design.check("local") == 0
    candidate = TABLE.replace("键盘带下折角", "折角")
    assert design.check("local") == 1
    assert "M01.1  图标" in capsys.readouterr().out
