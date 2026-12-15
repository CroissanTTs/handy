"""The Windows preview and the Mac hand-off must agree on mobile deployment."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_preview_and_simulator_use_ios_15():
    swift = (ROOT / 'ipad' / 'Package.swift').read_text('utf8')
    check = (ROOT / 'scripts' / 'check-apple.sh').read_text('utf8')
    assert '.iOS(.v15)' in swift
    assert '-apple-ios15.0-simulator' in check
    assert '.macOS(.v13)' in swift


def test_receiver_hints_are_valid_for_ipad_and_other_controllers():
    for module in ('pc_input_status.py', 'pc_share_rule.py'):
        text = (ROOT / 'windows' / module).read_text('utf8')
        assert 'Mac 请用' not in text and '指定的 Mac' not in text


def test_apple_branch_handoff_also_lowers_device_and_developer_targets():
    patch = (ROOT / 'patches' / 'apple-ios15-build39.patch').read_text('utf-8')
    by_file = {}
    for section in patch.split('diff --git a/')[1:]:
        name, _, path = section.splitlines()[0].partition(' b/')
        assert name == path and name not in by_file
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
        by_file[name] = '\n'.join(s[1:] for s in section.splitlines() if s.startswith('+') and not s.startswith('+++'))
    project = by_file['AppleApp/Handy.xcodeproj/project.pbxproj']
    assert re.findall(r'IPHONEOS_DEPLOYMENT_TARGET = ([^;]+);', project) == ['15.0', '15.0']
    for generator in ('AppleApp/project.yml', 'scripts/touch-ui/project.yml'):
        assert 'iOS: "15.0"' in by_file[generator]
    assert '.iOS(.v15)' in by_file['ipad/Package.swift']
    assert '-apple-ios15.0-simulator' in by_file['scripts/check-apple.sh']
    assert '-apple-ios15.0-macabi' in by_file['scripts/check-mobile-layout.py']
    assert '--check-target' in by_file['scripts/build-mobile-local.py']
    assert 'AVCaptureMetadataOutput()' in by_file['AppleApp/Handy/DeviceSetup.swift']
    assert 'iOS 16' in by_file['AppleApp/Handy/DeviceSetup.swift']
    handoff = (ROOT / 'docs' / 'ipad-handoff.md').read_text('utf-8')
    assert 'apple-ios15-build39.patch' in handoff and 'HandyMobile' in handoff
    assert 'iPadOS 15.0' in handoff
