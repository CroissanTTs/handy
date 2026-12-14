"""Check the prepared Android UI against the upstream resource set."""
import re
from pathlib import Path
from xml.etree import ElementTree


MAIN = Path(__file__).resolve().parents[1] / "android/app/src/main"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def strings(folder):
    result = {}
    for path in (MAIN / "res" / folder).glob("*.xml"):
        for node in ElementTree.parse(path).getroot().findall("string"):
            if node.get("translatable") != "false":
                result[node.get("name")] = "".join(node.itertext()).strip()
    assert result, f"Run scripts/prepare.py to prepare {folder}"
    return result


def test_chinese_strings_cover_default_resources_and_format_arguments():
    base, chinese = strings("values"), strings("values-zh-rCN")
    assert not base.keys() - chinese.keys()
    arguments = re.compile(r"%(?:\d+\$)?(?:\.\d+)?[sdf]")
    for name, value in base.items():
        assert chinese[name], name
        assert sorted(arguments.findall(value)) == sorted(arguments.findall(chinese[name])), name


def test_visible_labels_do_not_bypass_localization():
    for path in [MAIN / "AndroidManifest.xml", *MAIN.glob("res/layout*/*.xml"), *MAIN.glob("res/xml/*.xml")]:
        for node in ElementTree.parse(path).iter():
            for attr in ("label", "title", "text", "contentDescription", "hint", "summary", "dialogTitle", "dialogMessage"):
                value = node.get(ANDROID + attr, "")
                assert not re.match("[A-Za-z]", value), (path.name, attr, value)
