"""Offline, using only a fake input sink and the Java shortcut editor model."""
import json
import subprocess

from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool


def test_button_keyboard(tmp_path):
    compile_java(tmp_path, [CONTROL / (name + '.java') for name in ('Macro', 'PanelInput', 'ShortcutKeys', 'RegionalKey', 'DesktopKeys')]
                 + [ROOT / 'tests/java/ShortcutKeysTest.java'])
    manifest = json.loads((ROOT / 'docs/protocol/pc-physical-keys-v2.json').read_text(encoding='utf-8'))
    positions = [str(wire) for wire, _ in manifest['positions']]
    assert len(set(positions)) == 104
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.ShortcutKeysTest', *positions],
                   cwd=ROOT, check=True, timeout=20)
