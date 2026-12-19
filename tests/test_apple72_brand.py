"""Launcher icon parity. The tray and the in-product wordmark stay theme-specific."""
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

from windows import visuals as v

ROOT = Path(__file__).resolve().parents[1] / 'docs/handy-design/assets/brand'
RES = ROOT / 'android/res'
ATTR = '{http://schemas.android.com/apk/res/android}'


def test_windows_uses_the_white_launcher_tile_for_all_sizes():
    with Image.open(ROOT / 'windows/Handy.ico') as icon:
        assert {(32,32), (64,64), (128,128), (256,256)} <= icon.ico.sizes()
        for size in icon.ico.sizes():
            bitmap = icon.ico.getimage(size).convert('RGBA')
            assert bitmap.getpixel((size[0]//2, size[1]//6)) == (255,255,255,255)
            assert bitmap.getpixel((0,0))[3] == 0
    tile = v.symbol('brand', v.ACCENT, 64)
    assert min(tile.getpixel((32,10))) > 245
    assert tile.getpixel((19,34))[:3] == (255,180,95)


def test_android_uses_the_same_mark_before_and_after_adaptive_icons():
    colors = ET.parse(RES / 'values/handy_colors.xml').getroot()
    assert colors.find("color[@name='handy_icon_background']").text.lower() == '#ffffff'
    legacy = ET.parse(RES / 'mipmap-anydpi-v21/ic_handy.xml').getroot()
    latest = ET.parse(RES / 'drawable/handy_foreground.xml').getroot()
    assert legacy.find('path').attrib[ATTR+'fillColor'] == '@color/handy_icon_background'
    def paths(xml):
        return [(p.attrib[ATTR+'fillColor'], p.attrib[ATTR+'pathData']) for p in xml.findall('group/path')]
    assert paths(latest) == paths(legacy) and len(paths(latest)) == 2
