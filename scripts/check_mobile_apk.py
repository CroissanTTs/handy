"""Check the Handy control artwork in a built APK, offline and without installing it.

    python scripts/check_mobile_apk.py path/to/Handy.apk --sdk path/to/Android/Sdk

Use the APK and patches/android.patch from the same revision. The SDK must contain
the project's Android 37.0 platform and build-tools. This checks the packaged
resources, not the runtime state selection or the separate launcher artwork.
"""
import argparse
from collections import Counter
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
ICON = r"handy(?:77|102|_ui)_[a-z0-9_]+|handy_mic_off"
ANDROID = "{http://schemas.android.com/apk/res/android}"
DENSITIES = dict(ldpi=.75, mdpi=1, hdpi=1.5, xhdpi=2, xxhdpi=3, xxxhdpi=4)


def vectors(patch):
    result = {}
    for block in re.split(r"^diff --git ", patch, flags=re.M):
        found = re.match(rf"a/app/src/main/res/drawable/({ICON})\.xml ", block)
        if not found:
            continue
        name = found[1]
        hunk = re.search(r"^@@ -0,0 \+1,(\d+) @@\n", block, re.M)
        lines = block[hunk.end():].splitlines() if hunk else []
        if (not hunk or len(lines) != int(hunk[1]) or name in result or
                not all(line.startswith("+") for line in lines)):
            raise ValueError(f"{name} 需要完整且唯一的新增图标")
        xml = "\n".join(line[1:] for line in lines)
        if ET.fromstring(xml).tag != "vector":
            raise ValueError(f"{name} 缺少矢量图")
        result[name] = xml
    if not result:
        raise ValueError("补丁中找不到 Handy 操作图标")
    return result


def tree(dump):
    # AGP may rewrite source lines. Keep the ordered paths and all compiled values.
    lines = tuple(re.sub(r" \(line=\d+\)$", "", line.split(" (Raw:", 1)[0])
                  for line in dump.splitlines() if line.strip())
    if not any(line.strip() == "E: vector" for line in lines):
        raise ValueError("无法读取已编译的矢量图")
    return lines


def resources(dump):
    table = {}
    name = None
    for line in dump.splitlines():
        if line.lstrip().startswith("resource "):
            match = re.match(rf"\s*resource 0x\w+ drawable/({ICON})\b", line)
            name = match[1] if match else None
            if name is not None:
                if name in table:
                    raise ValueError(f"{name} 重复资源")
                table[name] = {}
        elif name and line.lstrip().startswith("("):
            entry = re.match(r"\s*\(([^)]*)\) \(file\) (\S+)", line)
            if not entry or entry[1] in table[name]:
                raise ValueError(f"{name} 无法核对资源指向")
            table[name][entry[1]] = entry[2]
    return table


def check_png(package, path, density, root):
    size = tuple(round(float(root.attrib[ANDROID + attr].removesuffix("dp")) * DENSITIES[density])
                 for attr in ("width", "height"))
    try:
        with Image.open(BytesIO(package.read(path))) as image:
            if image.format == "PNG" and image.size == size and image.convert("RGBA").getbbox():
                return
    except (OSError, BadZipFile, Image.DecompressionBombError) as exc:
        raise ValueError(f"{path} 备用图解码失败") from exc
    raise ValueError(f"{path} 备用图尺寸或内容异常")


def compare(sources, package, dump, reference, shipped):
    table = resources(dump)
    different = sources.keys() ^ table.keys()
    if different:
        raise ValueError("资源表与源码不一致 " + ", ".join(sorted(different)))
    entries = Counter(package.namelist())
    fallbacks = 0
    for name, xml in sources.items():
        root = ET.fromstring(xml)
        # AGP rasterizes fillType for API 21–23. These are actual selectable
        # variants, so checking just the XML in the ZIP misses old phones.
        compat = any(ANDROID + "fillType" in p.attrib for p in root.iter())
        config = "anydpi-v24" if compat else ""
        expected = {config} | (set(DENSITIES) if compat else set())
        if table[name].keys() != expected:
            raise ValueError(f"{name} 缺少或多出图标配置")
        for key, path in table[name].items():
            extension = "xml" if key == config else "png"
            if entries[path] != 1 or Path(path).name != f"{name}.{extension}":
                raise ValueError(f"{name} 资源缺失、重复或指向其他图标")
            if key == config:
                if reference(name) != shipped(path):
                    raise ValueError(f"{name} 已编译的矢量图不一致")
                continue
            check_png(package, path, key, root)
            fallbacks += 1
    return len(sources), fallbacks


def check(apk, sdk):
    binary = "aapt2.exe" if os.name == "nt" else "aapt2"
    tools = [path for path in (sdk / "build-tools").iterdir()
             if re.fullmatch(r"\d+\.\d+\.\d+", path.name) and (path / binary).is_file()]
    if not tools:
        raise ValueError("找不到 Android SDK build-tools")
    latest = max(tools, key=lambda path: tuple(map(int, path.name.split("."))))
    aapt = latest / binary
    platform = sdk / "platforms/android-37.0/android.jar"
    if not platform.is_file():
        raise ValueError("需要项目使用的 Android SDK Platform 37.0")

    def run(*args):
        return subprocess.check_output([aapt, *args], timeout=45, encoding="utf8")

    def inspect(file, path):
        return tree(run("dump", "xmltree", file, "--file", path))

    sources = vectors((ROOT / "patches/android.patch").read_text("utf8"))
    with ZipFile(apk) as package, TemporaryDirectory() as temporary:
        base = Path(temporary)
        drawable = base / "res/drawable"
        drawable.mkdir(parents=True)
        for name, xml in sources.items():
            (drawable / f"{name}.xml").write_text(xml, encoding="utf8")
        manifest = base / "AndroidManifest.xml"
        manifest.write_text('<manifest package="org.handy.review"><application/></manifest>', encoding="utf8")
        # Compile a resource-only reference using the same SDK that decodes
        # the package. Neither a Gradle checkout nor a connected device is needed.
        ref = base / "reference.apk"
        compiled = base / "icons.zip"
        run("compile", "--dir", drawable.parent, "-o", compiled)
        run("link", "--no-auto-version", "--no-version-vectors", "--no-resource-deduping",
            "--min-sdk-version", "24", "--manifest", manifest, "-I", platform, "-o", ref, compiled)
        return compare(sources, package, run("dump", "resources", apk),
                       lambda name: inspect(ref, f"res/drawable/{name}.xml"),
                       lambda path: inspect(apk, path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--sdk", type=Path, default=os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT"))
    args = parser.parse_args()
    if not args.sdk:
        parser.error("请提供 --sdk 或设置 ANDROID_HOME")
    try:
        count, png = check(args.apk.resolve(), args.sdk.resolve())
    except (OSError, ValueError, ET.ParseError, BadZipFile, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Handy APK · {count} 个矢量图与源码一致，{png} 份旧系统备用图通过检查")
