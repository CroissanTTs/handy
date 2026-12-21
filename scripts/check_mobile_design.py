"""Read the Apple control table from local Git objects. No checkout or Apple build required."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = "docs/collaboration/"
TABLE = DOCS + "handy-design-v2-controls.md"
AUDIT = DOCS + "android-v2-controls.json"
FIELDS = ("文案", "图标", "布局", "显示条件", "操作", "依据")
HEADER = "| 顺序与可见文案 | 图标语义 | 布局与热区 | 选中、可用与隐藏 | 动作、收起与恢复 | 证据 |"


def matrix(text):
    pages, rows = [], {}
    sections = re.split(r"^### (M\d\d)\s*$", text, flags=re.M)
    if len(sections) < 3:
        raise ValueError("缺少移动端逐控件表，请向 Mac 端索取设计表和原稿")
    for page, body in zip(sections[1::2], sections[2::2]):
        title = re.search(r"^\*\*(.+?)\*\*", body, re.M)
        if page != f"M{len(pages)+1:02}" or not title:
            raise ValueError(f"{page} 页面编号或标题需要复核")
        lines = [line.strip() for line in body.splitlines() if line.lstrip().startswith("|")]
        if len(lines) < 3 or lines[0] != HEADER or lines[1] != "| --- | --- | --- | --- | --- | --- |":
            raise ValueError(f"{page} 列定义有变或控件缺失")
        for n, line in enumerate(lines[2:], 1):
            cells = tuple(cell.strip() for cell in line[1:-1].split(" | "))
            if not line.endswith("|") or len(cells) != len(FIELDS) or not all(cells):
                raise ValueError(f"{page}.{n} 需要完整的六列控件信息")
            rows[page, n] = cells
        pages.append(dict(page=page, title=title[1], items=len(lines)-2))
    return pages, rows


def verify(text, audit):
    # The export records the digest of the Windows checkout with CRLF line endings.
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n").encode()
    if sha256(normalized).hexdigest() != audit["reference"]["sha256"]:
        raise ValueError("Apple 设计表与 Android 引用的版本不符")
    pages, rows = matrix(text)
    controls = audit["controls"]
    labels = [(p, i, parts[0]) for (p, i), parts in rows.items()]
    if pages != audit["pages"] or labels != [(r["page"], r["row"], r["control"]) for r in controls]:
        raise ValueError("页面顺序、控件名称或行号与 Android 核对表不符")
    totals = Counter(r["state"] for r in controls)
    if (not all(r["evidence"].strip() for r in controls) or totals != Counter(audit["summary"])
            or set(totals) - {"aligned", "platform"}):
        raise ValueError("控件仍待处理，或依据和汇总不完整")


def changes(before, after):
    old_pages, old = matrix(before)
    new_pages, new = matrix(after)
    result = []
    for a, b in zip(old_pages, new_pages):
        if a["title"] != b["title"]:
            result.append(a["page"] + "  页面标题")
    for key in sorted(old.keys() | new.keys()):
        if key not in old:
            diff = "新增"
        elif key not in new:
            diff = "移除"
        else:
            diff = "、".join(f for f, x, y in zip(FIELDS, old[key], new[key]) if x != y)
        if diff:
            result.append(f"{key[0]}.{key[1]}  {diff}")
    return result


def review(before, after, paths):
    result = changes(before, after)
    if before != after and not result:
        result.append("逐项内容相同，另核对公共说明和原稿索引")
    if paths and before == after:
        result.append("设计表未变，请检查界面影响。若更改了交互，请向 Mac 端索取补充设计表和原稿")
    return result + [f"复核  {path}" for path in paths]


def git(*args):
    p = subprocess.run(["git", "--no-replace-objects", "-c", "core.quotepath=false", *args],
                       env=dict(os.environ, GIT_NO_LAZY_FETCH="1"), cwd=ROOT, capture_output=True)
    if p.returncode:
        raise ValueError("本地缺少对应的 Git 提交、分支或文件，请核对 Apple 分支是否已同步")
    return p.stdout.decode("utf-8")


def check(candidate):
    audit = json.loads((ROOT / AUDIT).read_text("utf-8"))
    base = audit["reference"]["revision"]
    if not re.fullmatch(r"[0-9a-f]{40}", base) or audit["reference"]["path"] != TABLE:
        raise ValueError("无效的设计表引用")
    before = git("cat-file", "blob", f"{base}:{TABLE}")
    verify(before, audit)
    print(f"Android {audit['android']} · Apple {base[:7]} · {len(audit['pages'])} 组 {len(audit['controls'])} 项")
    if candidate is None:
        return 0
    target = git("rev-parse", "--verify", "--end-of-options", candidate + "^{commit}").strip()
    try:
        after = git("cat-file", "blob", f"{target}:{TABLE}")
    except ValueError as exc:
        raise ValueError("未找到候选版本的移动设计表，请向 Mac 端索取原稿") from exc
    # A changed implementation is a review hint. It is not proof the UI has changed.
    paths = git("diff", "--no-ext-diff", "--no-textconv", "--name-only", base, target, "--",
                "AppleApp/Handy/", "AppleApp/Mobile.xcassets/", "AppleApp/DeviceArt/", "AppleApp/Brand/",
                DOCS + "handy-design-v2.md", DOCS + "handy-design-v2.html", DOCS + "handy-mobile-parity.md",
                DOCS + "handy-design-v2/", DOCS + "handy-77/").splitlines()
    report = review(before, after, paths)
    print(f"候选 {target[:7]} · 待复核 {len(report)}")
    for line in report:
        print(line)
    return int(bool(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apple", metavar="REF", help="compare a local Apple commit or branch with the reviewed table")
    args = parser.parse_args()
    try:
        sys.exit(check(args.apple))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")
