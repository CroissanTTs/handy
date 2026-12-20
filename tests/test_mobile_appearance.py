"""Check the shippable patches without requiring the Apple or Android source trees."""
from pathlib import Path
import json
import os
import re
import subprocess

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / 'patches/apple-73-mobile-appearance.patch'
CATALOG = 'AppleApp/Mobile.xcassets/AppIcon.appiconset/'


def test_mobile_appearance_keeps_system_as_default_and_mac_unchanged():
    patch = CANDIDATE.read_text('utf-8')
    touched = re.findall(r'^diff --git a/(\S+) b/\S+$', patch, re.M)
    assert {p for p in touched if not p.startswith(CATALOG)} == {
        'AppleApp/Handy/HandyApp.swift', 'AppleApp/Handy/ComputerHome.swift', 'scripts/ExportAppleIcons.swift'}
    additions = '\n'.join(row[1:] for row in patch.splitlines() if row.startswith('+'))
    assert additions.count('@AppStorage(HandyMobileAppearance.key) private var appearance = HandyMobileAppearance.system') == 2
    assert additions.count('.preferredColorScheme(appearance.scheme)') == 2
    assert 'case .system: return nil' in additions
    assert 'case .light: return .light' in additions and 'case .dark: return .dark' in additions
    assert 'settings.appearance' in additions and '.id(appearance)' not in additions
    assert 'dark: slot.dark' in additions and 'canvas.clear(outer)' in additions
    # This hunk includes both full catalog versions. Check for unassigned sizes.
    hunk = patch.split('+++ b/' + CATALOG + 'Contents.json\n', 1)[1].split('\ndiff --git ', 1)[0]
    def side(prefix):
        return json.loads('\n'.join(row[1:] for row in hunk.splitlines() if row.startswith((' ', prefix))))
    formerly = {slot['filename'] for slot in side('-')['images']}
    normal, dark = side('+')['images']
    assert normal['filename'] in formerly and 'appearances' not in normal
    for slot in normal, dark:
        assert (slot['size'], slot['platform'], slot['idiom']) == ('1024x1024', 'ios', 'universal')
    assert dark['appearances'] == [{'appearance': 'luminosity', 'value': 'dark'}]
    assert dark['filename'] == 'Handy-ios-dark.png'
    removed = {p for p in re.findall(r'^diff --git a/(\S+) b/\S+\ndeleted file mode', patch, re.M)}
    assert removed == {CATALOG + name for name in formerly - {normal['filename']}}


def test_dark_slot_is_a_real_transparent_brand_mark(tmp_path):
    # Only materialise the newly added PNG in an empty directory. No external checkout or Git index.
    name = CATALOG + 'Handy-ios-dark.png'
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_CEILING_DIRECTORIES'] = str(tmp_path.parent)
    subprocess.run(['git', 'apply', '--no-index', '--include=' + name, str(CANDIDATE)],
                   cwd=tmp_path, env=env, check=True)
    with Image.open(tmp_path / name) as tile:
        assert tile.mode == 'RGBA' and tile.size == (1024, 1024)
        assert tile.getpixel((0, 0))[3] == 0
        assert tile.getpixel((302, 500)) == (255, 180, 95, 255)
        x, y, right, bottom = tile.getbbox()
        assert all(170 <= edge <= 190 for edge in (x, y, 1024 - right, 1024 - bottom))
