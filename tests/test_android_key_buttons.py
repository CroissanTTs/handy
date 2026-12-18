"""Offline, using only a fake input sink and the Java shortcut editor model."""
import subprocess

from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool


def test_button_keyboard(tmp_path):
    compile_java(tmp_path, [CONTROL / (name + '.java') for name in ('Macro', 'PanelInput', 'ShortcutKeys')]
                 + [ROOT / 'tests/java/ShortcutKeysTest.java'])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.ShortcutKeysTest'],
                   cwd=ROOT, check=True, timeout=20)
