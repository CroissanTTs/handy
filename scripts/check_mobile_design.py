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


SOURCE = re.compile(
    r"\(https://github\.com/CroissanTTs/handy/blob/[0-9a-f]{40}/"
    r"((?:AppleApp/|ipad/Sources/)(?:[\w-]+/)*[\w-]+\.swift)(?:#L\d+(?:-L\d+)?)?\)"
)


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


def references(*tables):
    """Use both versions so moving or dropping a source link cannot hide the old file."""
    sources = {}
    for text in tables:
        for key, cells in matrix(text)[1].items():
            for path in SOURCE.findall(cells[-1]):
                sources.setdefault(path, set()).add(key)
    return {path: [f"{page}.{row}" for page, row in sorted(keys)] for path, keys in sources.items()}


def review(before, after, paths, *, sources=None):
    if sources is None:
        sources = references(before, after)
    result = changes(before, after)
    if before != after and not result:
        result.append("逐项内容相同，另核对公共说明和原稿索引")
    for path in paths:
        note = "  关联 " + "、".join(sources[path]) if path in sources else ""
        result.append(f"复核  {path}{note}")
    return result


def artwork(before, after, paths, html_pair=None):
    """Map the original sheet index, images and interaction metadata back to mobile pages."""
    def links(table):
        index = {}
        for line in table.splitlines():
            page = re.match(r"^\| \[(M\d\d)\s", line)
            if page:
                index[page[1]] = re.findall(r"\(handy-design-v2\.html#([\w-]+)\)", line)
        return index

    def sheets(html):
        found = re.search(r'<script\b[^>]*\bid="sheets"[^>]*>(.*?)</script>', html, re.S)
        try:
            if found:
                data = json.loads(found[1])
                if isinstance(data, dict):
                    return data
        except json.JSONDecodeError:
            pass
        raise ValueError("无法读取交互稿的原稿说明，请向 Mac 端确认原稿索引和热区")

    old, new = links(before), links(after)
    pages = sorted(old.keys() | new.keys())
    result = [f"{p}  原稿索引" for p in pages if old.get(p) != new.get(p)]
    images = {Path(path).stem for path in paths if path.startswith(DOCS + "handy-design-v2/")
              and path.endswith(".png")}
    added, removed, edited = set(), set(), set()
    if html_pair is not None:
        a, b = map(sheets, html_pair)
        added, removed = b.keys() - a.keys(), a.keys() - b.keys()
        edited = {key for key in a.keys() & b.keys() if a[key] != b[key]}
    for keys, label in ((added, "新增原稿"), (removed, "移除原稿"),
                        (images - added - removed, "原稿图片"), (edited, "原稿说明或热区")):
        for key in sorted(keys):
            used = [p for p in pages if key in old.get(p, ()) or key in new.get(p, ())]
            if used:
                result.append(f"{'、'.join(used)}  {label} {key}")
    return result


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
    core = "ipad/Sources/OfficeDisplayCore/"
    drawing = ("DesktopViewport.swift", "OfficeDisplaySurface.swift", "PCMobile*.swift", "PCMotionPointer.swift",
               "PCHardware*.swift", "PCKey*.swift", "PCTouchGesture.swift", "PCFullScreenPad.swift",
               "PCDeviceKind.swift", "PCDownloadSelection.swift", "ActionRecipe.swift", "PCDesktopNotice.swift")
    sources = references(before, after)
    # Watch explicit Swift evidence even when the author hasn't changed the table.
    # Keep the broader drawing/asset checks for indirect or newly added UI.
    extra = sorted(path for path in sources if not path.startswith("AppleApp/Handy/"))
    paths = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", base, target, "--",
                *(core + name for name in drawing), *extra,
                "AppleApp/Handy/", "AppleApp/Mobile.xcassets/", "AppleApp/DeviceArt/", "AppleApp/Brand/",
                DOCS + "handy-design-v2.md", DOCS + "handy-design-v2.html", DOCS + "handy-mobile-parity.md",
                DOCS + "handy-design-v2/", DOCS + "handy-77/").splitlines()
    original = DOCS + "handy-design-v2.html"
    html_pair = None
    if original in paths:
        try:
            html_pair = tuple(git("cat-file", "blob", f"{rev}:{original}") for rev in (base, target))
        except ValueError as exc:
            raise ValueError("本地缺少对应的交互原稿，请向 Mac 端核对") from exc
    report = review(before, after, paths, sources=sources)
    report.extend(artwork(before, after, paths, html_pair))
    print(f"候选 {target[:7]} · 待复核 {len(report)}")
    if paths and before == after:
        print("设计表未变，请检查界面影响。若更改了交互，请向 Mac 端索取补充设计表和原稿")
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
