"""Exercise the APK check without installing Android or opening a device."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
import pytest

from scripts import check_mobile_apk as icons


ROOT = Path(__file__).resolve().parents[1]
HIDE = "handy77_keyboard_hide"
KEY = "handy77_keyboard"
DESKTOP = "handy_ui_desktopcomputer"


def sources():
    return icons.vectors((ROOT / "patches/android.patch").read_text("utf8"))


def test_reader_keeps_the_whole_vector_family_and_rejects_partial_hunks():
    drawables = sources()
    assert len(drawables) == 134
    assert {"handy102_voice", "handy102_input", "handy102_virtual_keyboard", "handy_mic_off"} <= drawables.keys()
    assert {KEY, HIDE, "handy77_badge_v", "handy77_badge_show", DESKTOP} <= drawables.keys()
    assert drawables[HIDE] != drawables[KEY]
    with pytest.raises(ValueError):
        icons.vectors("")
    patch = (ROOT / "patches/android.patch").read_text("utf8")
    pos = patch.index("+++ b/app/src/main/res/drawable/" + HIDE + ".xml")
    with pytest.raises(ValueError, match=HIDE):
        icons.vectors(patch[:pos + 80])


def test_line_numbers_do_not_matter_but_path_order_shape_and_tint_do():
    lines = ("  E: vector (line=1)\n    E: path (line=3)\n"
             "      A: android:pathData=M1,2\n      A: android:strokeColor=#ffffffff\n"
             "    E: path (line=4)\n      A: android:pathData=L2,1\n")
    ref = icons.tree(lines)
    assert ref == icons.tree(lines.replace("line=1", "line=23"))
    assert ref != icons.tree(lines.replace("L2,1", "L1,2"))
    assert ref != icons.tree(lines.replace("#ffffffff", "#00000000"))
    first, top, bottom = lines.split("    E: path")
    assert ref != icons.tree(first + "    E: path" + bottom + "    E: path" + top)
    with pytest.raises(ValueError):
        icons.tree("")


def verify(tmp_path, *, variant="", broken=""):
    icons_by_name = {k: v for k, v in sources().items() if k in {HIDE, KEY, DESKTOP}}
    table = []
    target = tmp_path / "test.apk"
    with ZipFile(target, "w") as archive:
        for index, name in enumerate(icons_by_name):
            table.append(f"    resource 0x7f05000{index} drawable/{name}")
            config = "anydpi-v24" if name == DESKTOP else ""
            folder = "drawable" + ("-" + config if config else "")
            item = f"res/{folder}/{name}.xml"
            record = item.replace(HIDE, KEY) if variant == "swapped" else item
            table.append(f"      ({config}) (file) {record} type=XML")
            if name == HIDE:
                if variant == "night":
                    table.append(f"      (night) (file) {item} type=XML")
                elif variant == "duplicate":
                    table.append(table[-1])
                elif variant == "alias":
                    table[-1] = "      () @drawable/handy77_keyboard"
                elif variant == "unmapped":
                    del table[-2:]
            if variant == "missing" and name == HIDE:
                continue
            archive.writestr(item, b"placeholder")
            if name != DESKTOP:
                continue
            for density, edge in zip(("ldpi", "mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"),
                                     (18, 24, 36, 48, 72, 96)):
                path = f"res/drawable-{density}-v4/{DESKTOP}.png"
                table.append(f"      ({density}) (file) {path} type=PNG")
                if broken == "absent" and edge == 24:
                    continue
                image = Image.new("RGBA", (edge, 17 if broken == "size" else edge))
                if broken != "empty":
                    image.putpixel((1, 1), (255, 255, 255, 255))
                data = BytesIO()
                image.save(data, format="PNG")
                archive.writestr(path, b"broken" if broken == "corrupt" else data.getvalue())
    def read_shipped(path):
        name = Path(path).stem
        return KEY if variant == "old-icon" and name == HIDE else name

    with ZipFile(target) as package:
        return icons.compare(icons_by_name, package, "\n".join(table), lambda name: name, read_shipped)


def test_resources_resolve_to_matching_vectors_and_old_system_fallbacks(tmp_path):
    assert verify(tmp_path) == (3, 6)


@pytest.mark.parametrize("variant", ["swapped", "missing", "night", "old-icon", "duplicate", "alias", "unmapped"])
def test_reject_swapped_absent_override_or_old_keyboard(tmp_path, variant):
    with pytest.raises(ValueError, match=HIDE):
        verify(tmp_path, variant=variant)


@pytest.mark.parametrize("broken", ["absent", "empty", "size", "corrupt"])
def test_reject_bad_legacy_png(tmp_path, broken):
    with pytest.raises(ValueError, match=DESKTOP):
        verify(tmp_path, broken=broken)
