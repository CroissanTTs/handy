"""Tiny synthetic installation trees. No real exe, microphone, signing key or dist."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import zipfile

import pytest

from scripts import package_windows as release
from windows import voice_engine


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def voice(tmp_path, monkeypatch):
    names = set(voice_engine.ASSETS) | {
        'sherpa-onnx-LICENSE.txt', 'Whisper-LICENSE.txt',
        'ONNXRuntime-LICENSE.txt', 'ONNXRuntime-ThirdPartyNotices.txt',
    }
    lock, runtime = {}, {}
    for name in names:
        data = name.encode('ascii')
        put(tmp_path/'voice'/name, data)
        digest = sha256(data).hexdigest()
        if name in voice_engine.ASSETS:
            runtime[name] = digest
        if not name.endswith('.dll'):
            lock[name] = {'size': len(data), 'sha256': digest}
    # An unrelated pinned input must not become part of this platform's release.
    lock['mobile.txt'] = {'size': 1, 'sha256': sha256(b'x').hexdigest()}
    put(tmp_path/'voice/mobile.txt', b'x')
    put(tmp_path/'voice/unused.dll', b'x')
    put(tmp_path/'voice/session.wav', b'x')
    put(tmp_path/'scripts/voice.lock.json', json.dumps(lock).encode())
    monkeypatch.setattr(voice_engine, 'ASSETS', runtime)
    return names


def test_voice_only_copies_pinned_nine_files(tmp_path, voice):
    stage = tmp_path/'stage'
    release.copy_voice(tmp_path, stage)
    assert len(voice) == 9
    assert {f.name for f in (stage/'voice').iterdir()} == voice


@pytest.mark.parametrize('name', ['Whisper-LICENSE.txt', 'onnxruntime.dll', 'base-encoder.int8.onnx'])
def test_changed_voice_file_blocks_delivery(tmp_path, voice, name):
    path = tmp_path/'voice'/name
    path.write_bytes(b'?' * path.stat().st_size)
    with pytest.raises(ValueError):
        release.copy_voice(tmp_path, tmp_path/'stage')


def test_disagreeing_model_hashes_block_delivery(tmp_path, voice):
    path = tmp_path/'scripts/voice.lock.json'
    lock = json.loads(path.read_text())
    lock['base-encoder.int8.onnx']['sha256'] = '0' * 64
    path.write_text(json.dumps(lock))
    with pytest.raises(ValueError):
        release.copy_voice(tmp_path, tmp_path/'stage')


@pytest.mark.parametrize('with_voice', [True, False])
def test_only_hidden_synthetic_checks(tmp_path, monkeypatch, with_voice):
    name = 'Handy.exe'
    stage = tmp_path/'stage'
    exe = put(stage/name, b'fake')
    sign_in = stage/'_internal/SignIn'
    helpers = [put(sign_in/'HandySession.exe', b'fake'), put(sign_in/'HandySignIn/HandySignIn.exe', b'fake')]
    calls = []
    def invoke(args, **options):
        assert Path(args[0]) == (helpers.pop(0) if args[1] == '--synthetic-check' else exe)
        assert options['cwd'] == stage
        assert options['creationflags'] & 0x08000000 and options['check']
        assert 0 < options['timeout'] <= 120
        calls.append(args[1])
        if args[1] == '--synthetic-codec-check':
            report = Path(args[2])
            assert not report.is_relative_to(stage)
            report.write_text(json.dumps({'synthetic_frames': 8, 'encoded_bytes': 128, 'size': [1920, 1080],
                                          'mobile_refresh_frames': 49, 'temporary_share': release.BUILD}))
    monkeypatch.setattr(subprocess, 'run', invoke)
    release.self_checks(exe, tmp_path, with_voice)
    assert not helpers
    assert calls == (['--synthetic-codec-check'] + (['--synthetic-voice-check'] if with_voice else [])
                     + ['--synthetic-check'] * 2)


def test_legacy_command_produces_only_full_windows(monkeypatch):
    import runpy
    import sys
    calls = []
    monkeypatch.setattr(release, 'package', lambda **kw: calls.append(kw))
    monkeypatch.setattr(sys, 'argv', ['package-handy-pc.py','--voice'])
    monkeypatch.setattr(sys, 'path', list(sys.path))
    runpy.run_path(str(release.ROOT/'scripts/package-handy-pc.py'), run_name='__main__')
    assert calls == [dict(version=release.BUILD, windows_only=True, voice=True)]


def test_old_runtime_without_unified_sharing_is_rejected(tmp_path, monkeypatch):
    exe = put(tmp_path/'old'/'LANRemote.exe', b'old')

    def old_probe(args, **options):
        Path(args[2]).write_text(json.dumps({'synthetic_frames': 8, 'encoded_bytes': 128,
                                              'size': [1920, 1080], 'mobile_refresh_frames': 49}))

    monkeypatch.setattr(subprocess, 'run', old_probe)
    with pytest.raises(RuntimeError, match='Invalid synthetic codec receipt'):
        release.self_checks(exe, tmp_path, False)


def test_old_runtime_without_mobile_refresh_check_is_rejected(tmp_path, monkeypatch):
    exe = put(tmp_path/'old'/'LANRemote.exe', b'old')

    def old_probe(args, **options):
        Path(args[2]).write_text(json.dumps({'synthetic_frames': 8, 'encoded_bytes': 128, 'size': [1920, 1080]}))

    monkeypatch.setattr(subprocess, 'run', old_probe)
    with pytest.raises(RuntimeError, match='Invalid synthetic codec receipt'):
        release.self_checks(exe, tmp_path, False)


def test_zero_exit_without_codec_receipt_is_rejected(tmp_path, monkeypatch):
    exe = put(tmp_path/'stage/Handy.exe', b'fake')
    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: None)
    with pytest.raises((RuntimeError, OSError)):
        release.self_checks(exe, tmp_path, False)


def test_reused_runtime_skips_stale_assets_and_private_state(tmp_path):
    src = tmp_path/'old'
    stage = tmp_path/'new'
    for name in ('Handy.exe', 'LANRemote.exe', 'HandyPC.exe', '_internal/base_library.zip', 'voice/onnxruntime.dll',
                 'connection.json', 'old.log', 'pc-authorized.json', '_internal/file-access.json', '_internal/.cache/notes.txt',
                 '_internal/voice/unknown.txt', '_internal/some.onnx', '_internal/__pycache__/x.pyc',
                 '_internal/secret.key', '_internal/recording.wav', '_internal/paired-state.json',
                 '_internal/paired-state.backup-abcd.json', '_internal/state.json',
                 '_internal/device-names.sqlite3', '_internal/device-names.sqlite3-journal',
                 '_internal/device-names.sqlite3-wal', '_internal/device-names.sqlite3-shm',
                 '_internal/handy-actions.json', '_internal/handy-keymap.json', '_internal/credentials/test.bin',
                 '_internal/display-leases/display-abc.json', '_internal/client-diagnostics.jsonl.1',
                 '_internal/apps.json', '_internal/sunshine.conf'):
        put(src/name, b'fixture')
    release.copy_runtime(src, stage)
    assert {f.relative_to(stage).as_posix() for f in stage.rglob('*') if f.is_file()} == {
        'Handy.exe', '_internal/base_library.zip'}


def test_reviewed_source_list_matches_product_inputs():
    wanted = set(release.source_paths(release.ROOT, release.BUILD))
    assert {'docs/release-0.15.0-rc.45.md', 'docs/release-android-0.15.0-rc.45.md',
            'docs/collaboration/windows-apple-105.md', 'tests/test_device_workspace.py',
            'windows/pc_mic.py', 'windows/pc_mic_host.py', 'windows/pc_mic_wire.py',
            'tests/test_pc_mic_ui.py', 'tests/test_pc_mic_session.py', 'tests/test_pc_mic_sender.py',
            'tests/test_pc_mic_wire.py', 'tests/java/OfficeMicTest.java', 'tests/test_android_mic.py',
            'docs/collaboration/windows-apple-android-rc45.md',
            'docs/collaboration/handy-design-v2-icons.svg', 'tests/android/tablet/Apple105Test.java',
            'docs/protocol/mic-opus-v1.json', 'docs/protocol/mic-opus-windows-v1.json'} <= wanted
    assert {'scripts/check_mobile_key_parity.py', 'docs/release-0.15.0-rc.43.md',
            'docs/release-0.15.0-rc.44.md', 'windows/viewer_bar.py',
            'tests/test_pc_window_layout.py', 'tests/pc_controller_smoke.py',
            'docs/release-android-0.15.0-rc.43.md',
            'docs/collaboration/keyboard-portrait-43.html', 'docs/collaboration/apple-keyboard-portrait-43.patch',
            'docs/collaboration/windows-apple-android-rc43.md', 'docs/collaboration/windows-android-portrait-43.md',
            'docs/release-0.15.0-rc.42.md', 'docs/release-0.15.0-rc.41.md',
            'tests/task_preview_smoke.py', 'docs/release-android-0.15.0-rc.40.md',
            'docs/collaboration/windows-apple-100.md', 'docs/collaboration/windows-apple-100-followup.md',
            'docs/collaboration/windows-apple-android-rc40.md',
            'docs/collaboration/windows-apple-android-rc42.md',
            'docs/collaboration/windows-login-compatibility-100.md',
            'docs/release-android-0.15.0-rc.42.md', 'tests/test_first_login_compatibility.py',
            'tests/test_pc_shortcut_order.py', 'tests/unattended_ui_smoke.py'} <= wanted
    assert {'docs/release-0.15.0-rc.39.md', 'docs/release-0.15.0-rc.40.md',
            'docs/collaboration/windows-rc40-scroll.md', 'scripts/benchmark_page_shift.py',
            'tests/test_pc_page_shift.py'} <= wanted
    assert {'windows/pc_picture.py', 'windows/picture_editor.py', 'windows/login_item.py', 'windows/pc_recovery.py',
            'tests/test_picture_profiles.py', 'tests/test_pc_recovery.py', 'tests/test_login_item.py',
            'tests/test_login_reception.py', 'tests/test_apple72_brand.py', 'tests/picture_ui_smoke.py',
            'tests/android/tablet/DragBadgeUiTest.java', 'tests/android/tablet/PictureSettingsUiTest.java',
            'tests/java/OfficeRecoveryUiTest.java', 'tests/recovery_ui_smoke.py',
            'patches/apple-72-device-check.patch', 'tests/pc_device_page_smoke.py',
            'patches/apple-73-mobile-appearance.patch', 'tests/test_mobile_appearance.py',
            'patches/apple-73-mobile-check.patch',
            'tests/android/tablet/LauncherIconUiTest.java', 'docs/release-android-0.15.0-rc.11.md',
            'tests/android/tablet/VideoDetailsTest.java',
            'docs/collaboration/mobile-appearance-73.md',
            'docs/collaboration/windows-apple-rc21.md',
            'docs/collaboration/windows-apple-rc22.md', 'docs/release-0.15.0-rc.22.md',
            'docs/collaboration/windows-apple-rc23.md', 'docs/release-0.15.0-rc.23.md',
            'docs/collaboration/windows-apple-rc24.md', 'docs/release-0.15.0-rc.24.md',
            'docs/collaboration/windows-apple-rc25.md', 'docs/release-0.15.0-rc.25.md',
            'docs/collaboration/windows-apple-rc26.md', 'docs/release-0.15.0-rc.26.md',
            'docs/collaboration/windows-apple-rc27.md', 'docs/release-0.15.0-rc.27.md',
            'docs/collaboration/windows-apple-rc28.md', 'docs/release-0.15.0-rc.28.md',
            'docs/release-0.15.0-rc.29.md', 'tests/pc_scroll_decode.py',
            'docs/release-0.15.0-rc.30.md', 'tests/pc_repeat_capture.py',
            'docs/release-0.15.0-rc.31.md', 'tests/pc_scroll_capture.py', 'tests/pc_mapped_capture.py',
            'docs/collaboration/windows-apple-android-rc22.md', 'docs/release-android-0.15.0-rc.22.md',
            'docs/collaboration/windows-apple-android-rc23.md', 'docs/release-android-0.15.0-rc.23.md',
            'docs/collaboration/windows-apple-android-rc24.md', 'docs/release-android-0.15.0-rc.24.md',
            'docs/collaboration/windows-apple-android-rc25.md', 'docs/release-android-0.15.0-rc.25.md',
            'docs/collaboration/windows-apple-android-rc26.md', 'docs/release-android-0.15.0-rc.26.md',
            'docs/collaboration/windows-apple-android-rc27.md', 'docs/release-android-0.15.0-rc.27.md',
            'docs/collaboration/windows-apple-android-rc28.md', 'docs/release-android-0.15.0-rc.28.md',
            'docs/collaboration/windows-apple-android-rc29.md', 'docs/release-android-0.15.0-rc.29.md',
            'docs/collaboration/windows-apple-android-rc30.md', 'docs/release-android-0.15.0-rc.30.md',
            'docs/collaboration/windows-apple-android-rc31.md', 'docs/release-android-0.15.0-rc.31.md',
            'docs/collaboration/windows-apple-android-rc32.md', 'docs/release-android-0.15.0-rc.32.md',
            'docs/collaboration/windows-apple-android-rc33.md', 'docs/release-android-0.15.0-rc.33.md',
            'docs/collaboration/windows-apple-android-rc34.md', 'docs/release-android-0.15.0-rc.34.md',
            'docs/collaboration/windows-apple-android-rc35.md', 'docs/release-android-0.15.0-rc.35.md',
            'docs/collaboration/windows-apple-android-rc36.md', 'docs/release-android-0.15.0-rc.36.md',
            'docs/collaboration/windows-apple-android-rc37.md', 'docs/release-android-0.15.0-rc.37.md',
            'docs/collaboration/windows-apple-android-rc38.md', 'docs/release-android-0.15.0-rc.38.md',
            'docs/release-0.15.0-rc.32.md', 'tests/android_clipboard_timing.py', 'tests/test_pc_input_clipboard.py',
            'docs/release-0.15.0-rc.33.md', 'docs/collaboration/windows-apple-rc33.md',
            'docs/release-0.15.0-rc.34.md', 'docs/collaboration/windows-apple-rc34.md',
            'docs/release-0.15.0-rc.35.md', 'docs/collaboration/windows-apple-rc35.md',
            'docs/release-0.15.0-rc.36.md',
            'docs/release-0.15.0-rc.37.md',
            'tests/pc_sender_window.py', 'tests/test_pc_sender_cost.py', 'tests/test_pc_sender_window.py',
            'tests/pc_receiver_compare.py', 'tests/pc_receiver_fixture.py',
            'tests/pc_receiver_replay.py', 'tests/test_pc_receiver_replay.py',
            'windows/pc_sync.py', 'windows/pc_sync_link.py', 'windows/pc_sync_native.py',
            'tests/test_pc_sync.py', 'tests/test_pc_sync_link.py', 'tests/test_pc_sync_native.py',
            'tests/test_pc_sync_host.py',
            'docs/collaboration/android-v2-controls.json', 'tests/test_android_v2_controls.py',
            'scripts/check_mobile_apk.py', 'tests/test_check_mobile_apk.py',
            'scripts/check_mobile_design.py', 'tests/test_check_mobile_design.py',
            'tests/android/tablet/AppleControlsTest.java',
            'tests/android/tablet/DesktopClipboardEditorTest.java', 'tests/android/tablet/KeyboardParityTest.java',
            'tests/android/tablet/MobileActionChecks.java',
            'tests/android/tablet/MobileWindowRangeTest.java',
            'tests/android/tablet/MobileIconsUiTest.java', 'tests/android/tablet/SessionChromeParityTest.java',
            'tests/android/tablet/WorkspaceParityTest.java', 'tests/android/tablet/WorkspaceProbeSmokeTest.java',
            'windows/pc_presence_ui.py', 'windows/pc_notice_ui.py',
            'tests/test_desktop_presence.py', 'tests/test_pc_status_ui.py',
            'docs/collaboration/handy-click-check.html', 'tests/pc_click_page_smoke.py',
            'patches/apple-77-double-click.patch', 'tests/test_device_grants.py',
            'patches/apple-78-device-check.patch', 'tests/pc_wheel_controls.py',
            'patches/apple-78-interop.patch', 'patches/apple-80-interop.patch',
            'patches/apple-80-check.patch',
            'patches/apple-81-interop.patch',
            'patches/apple-82-interop.patch',
            'patches/apple-82-visit-interop.patch',
            'patches/apple-84-interop.patch', 'patches/apple-85-interop.patch',
            'patches/apple-86-mobile.patch', 'docs/collaboration/windows-apple-check-86.md',
            'patches/apple-87-android-checks.patch', 'docs/collaboration/windows-apple-check-87-android29.md',
            'patches/apple-87-android-rc30-checks.patch', 'docs/collaboration/windows-apple-check-87-android30.md',
            'patches/apple-87-android-rc31-checks.patch',
            'patches/apple-88-android-rc33-checks.patch',
            'patches/apple-88-android-rc34-checks.patch',
            'patches/apple-92-android-rc35-checks.patch',
            'patches/apple-92-android-rc36-checks.patch',
            'patches/apple-214-android-rc37-checks.patch',
            'patches/apple-89-windows-rc30-checks.patch',
            'patches/apple-90-windows-rc31-checks.patch',
            'patches/apple-92-windows-rc32-checks.patch',
            'patches/apple-214-windows-rc33-checks.patch',
            'patches/apple-92-device-check-compact.patch',
            'docs/handy-design/DESIGN.md',
            'docs/collaboration/mobile-keyboard-75.md',
            'patches/apple-75-same-size-state.patch', 'tests/test_pc_mac_surfaces.py',
            'patches/apple-75-mobile-check.patch',
            'tests/pc_scroll_smoke.py', 'tests/test_pc_scroll_smoke.py',
            'tests/pc_switch_smoke.py', 'tests/pc_feedback.py',
            'tests/pc_marker_feedback.py', 'tests/test_pc_marker_feedback.py',
            'tests/android/tablet/DesktopKeyboardTest.java',
            'tests/android/tablet/DesktopPresenceUiTest.java', 'tests/android/tablet/SavedPollTest.java',
            'docs/handy-design/assets/brand/android/res/mipmap-anydpi-v21/ic_handy.xml'} <= wanted
    assert {'windows/unattended_ui.py', 'windows/login_system.py', 'windows/login_service.py',
            'windows/login_setup.py', 'windows/login_receiver.py', 'windows/login_console.py',
            'windows/unattended.py', 'windows/HandySession.cs', 'windows/pc_login_view.py',
            'docs/release-0.15.0-rc.38.md', 'docs/release-android-0.15.0-rc.39.md',
            'docs/protocol/unattended-v1.md', 'docs/collaboration/apple-unattended-98.patch',
            'tests/test_login_setup.py', 'tests/test_login_receiver.py', 'tests/test_pc_login_view.py',
            'tests/java/OfficeUnattendedTest.java', 'tests/test_android_unattended.py'} <= wanted
    for setting in ('receiver-manual', 'network-manual', 'pc-picture.json', 'unattended.enabled', 'local-provider.dat'):
        assert release.omitted(setting)
    assert {'scripts/package-handy-pc.py', 'scripts/package_windows.py', 'scripts/package.ps1',
            'scripts/prepare-voice.py', 'scripts/voice.lock.json', 'scripts/handy-share-temporary.ps1',
            'tests/test_packaging_windows.py', 'tests/test_pc_combo.py', 'tests/java/OfficeVoiceTest.java',
            'tests/android/HandyAppProbe.java', 'tests/native/capture.c', 'windows/file_access.py',
            'windows/pc_actions.py', 'windows/voice_engine.py', 'windows/codec_check.py', 'docs/files-v2.md',
            'native/include/stdio.h', 'patches/android.patch', 'ipad/Package.swift', 'docs/combo-012.md'} <= wanted
    assert {'windows/instance.py', 'windows/legacy_handy.py', 'windows/window_caption.py',
            'windows/device_names.py', 'windows/device_directory.py', 'windows/device_name_wire.py',
            'windows/name_ui.py', 'tests/name_ui_smoke.py', 'tests/android/DeviceNameProbe.java',
            'tests/test_name_channel.py', 'tests/test_device_name_vectors.py',
            'docs/protocol/device-name-v1.md', 'docs/protocol/device-name-v1.json'} <= wanted
    assert {'windows/temporary_ui.py', 'windows/pc_share.py', 'windows/pc_share_rule.py',
            'docs/release-0.15.0-rc.6.md', 'docs/release-0.15.0-rc.7.md', 'docs/release-0.15.0-rc.8.md',
            'docs/release-0.15.0-rc.9.md', 'docs/release-0.15.0-rc.10.md', 'docs/release-0.15.0-rc.11.md',
            'docs/release-0.15.0-rc.12.md', 'docs/release-0.15.0-rc.13.md', 'docs/release-0.15.0-rc.14.md',
            'docs/release-0.15.0-rc.15.md', 'docs/release-0.15.0-rc.16.md', 'docs/release-0.15.0-rc.17.md',
            'docs/release-0.15.0-rc.18.md', 'docs/release-0.15.0-rc.19.md',
            'docs/release-0.15.0-rc.20.md', 'docs/protocol/desktop-release-v1.md',
            'patches/apple-69-control-parity.patch', 'docs/collaboration/windows-apple-rc20.md',
            'windows/desktop_release.py', 'tests/test_desktop_release_host.py',
            'tests/test_desktop_release_client.py', 'tests/test_apple69_display.py',
            'tests/android/tablet/TabletUiTest.java', 'tests/android/tablet/ui-tests.gradle',
            'tests/test_android_release.py', 'tests/java/OfficeReleaseUiTest.java',
            'tests/test_android_resolution.py', 'tests/java/PcResolutionTest.java',
            'tests/test_android_paste_confirmed.py', 'tests/java/PcConfirmedPasteTest.java',
            'tests/java/PcDesktopReleaseTest.java',
            'docs/protocol/pc-physical-keys-v2.json', 'patches/apple-64-keyboard-104.patch', 'tests/test_pc_keyboard_104.py',
            'tests/instance_prompt_smoke.py', 'patches/apple-64-launch-handoff.patch',
            'tests/test_pc_clipboard_shortcuts.py', 'windows/pc_keyboard.py', 'tests/test_pc_key_chords.py',
            'tests/pc_shortcut_smoke.py', 'tests/test_android_key_buttons.py', 'tests/java/ShortcutKeysTest.java',
            'tests/test_pc_apple_conflicts.py', 'docs/collaboration/windows-apple-rc14.md',
            'windows/pc_win_shortcuts.py', 'tests/test_pc_win_shortcuts.py',
            'docs/protocol/display-pause-v1.json', 'tests/test_apple_display_pause.py',
            'docs/collaboration/windows-multisession.md', 'windows/session_tabs.py',
            'tests/office_sessions_emulator.py', 'tests/pc_sessions_window_smoke.py',
            'tests/android/HandySessionsProbe.java', 'tests/java/OfficeTitlesTest.java',
            'tests/pc_viewer_detail_probe.py', 'tests/test_pc_viewer_detail.py', 'tests/test_display_pause_host.py',
            'tests/test_temporary_share.py', 'tests/pc_share_window_smoke.py','tests/temporary_roundtrip.py'} <= wanted
    assert {'windows/bonjour.py', 'windows/pc_keymap.py', 'windows/pc_keymap_ui.py',
            'windows/pc_input_status.py', 'tests/android/HandyVisitProbe.java',
            'tests/pc_approval_roundtrip.py', 'tests/pc_guest_emulator.py', 'tests/pc_guest_window_smoke.py',
            'tests/pc_keymap_smoke.py', 'tests/test_pc_guest_client.py', 'tests/test_pc_guest_approval.py',
            'docs/collaboration/windows-apple-rc9.md', 'docs/collaboration/apple-temporary-57.patch',
            'docs/protocol/pc-physical-keys-v1.json'} <= wanted
    assert 'windows/pc_picker.py' not in wanted
    assert 'windows/file_permissions.py' in wanted and 'windows/file_requests.py' not in wanted
    for name in wanted:
        assert (release.ROOT/name).is_file()
        assert not name.startswith('android/')
        assert not set(Path(name).parts) & {'voice', 'build', 'dist', '.cache', '__pycache__'}
        assert not name.endswith(('.onnx', '.key', '.pyc', '.dll', '.log', '.pem', '.pfx'))


def test_verified_sunshine_omits_runtime_state(tmp_path):
    archive = tmp_path/'.cache/sunshine-windows.zip'
    archive.parent.mkdir()
    with zipfile.ZipFile(archive, 'x') as z:
        for name in ('sunshine.exe', 'assets/configuration.txt', 'config/apps.json', 'sunshine.log',
                     'credentials.dat', 'cert.pem', 'sunshine_state.json'):
            z.writestr('Sunshine/' + name, b'fixture')
    lock = {'downloads': {'sunshine': {'file': archive.name, 'sha256': sha256(archive.read_bytes()).hexdigest()}}}
    put(tmp_path/'dependencies.lock.json', json.dumps(lock).encode())
    stage = tmp_path/'stage'
    release.copy_sunshine(tmp_path, stage, tmp_path/'expand')
    assert {f.relative_to(stage).as_posix() for f in stage.rglob('*') if f.is_file()} == {
        'Sunshine/sunshine.exe', 'Sunshine/assets/configuration.txt'}


def test_names_and_transport_compatibility():
    # The current Windows-only release note is also the standalone ZIP's README.
    intro = (release.ROOT/'docs'/f'release-{release.BUILD}.md').read_text('utf8').split('## ', 1)[0]
    assert release.EXECUTABLE in intro
    assert release.product_name(release.BUILD, True)+'.zip' in intro
    assert release.android_filename(release.BUILD) in intro
    assert release.BUILD == '0.15.0-rc.45'
    assert release.ANDROID_BUILD == '0.15.0-rc.45'
    assert release.product_name(release.BUILD, True) == 'Handy-Windows-0.15.0-rc.45'
    assert release.product_name(release.BUILD, False) == 'Handy-Windows-Android-0.15.0-rc.45'
    with pytest.raises(TypeError):
        release.package(pc=True)
    for path in ('windows/start.cmd', 'windows/rtsp-10s-baseline.cmd', 'windows/rtsp-60s-test.cmd',
                 'windows/firewall.ps1', 'scripts/handy-share-temporary.ps1', 'windows/HandyNetwork.cs'):
        text = (release.ROOT/path).read_text('utf8')
        assert 'Handy.exe' in text and 'LANRemote.exe' not in text, path
    assert release.BUILD in (release.ROOT/'scripts/package.ps1').read_text('utf8')


def test_reuse_never_relabels_an_old_binary(tmp_path):
    old = tmp_path/'old'
    put(old/'LANRemote.exe', b'previous version')
    put(old/'_internal/base_library.zip', b'fixture')
    with pytest.raises((OSError, ValueError)):
        release.copy_runtime(old, tmp_path/'stage')
    assert not (tmp_path/'stage/Handy.exe').exists()


def test_hidden_freeze_has_correct_entrypoint_and_helper(tmp_path, monkeypatch):
    commands = []
    def invoke(args, **kwargs):
        assert kwargs['check'] and kwargs['creationflags'] & 0x08000000
        commands.append(args)
    monkeypatch.setattr(subprocess, 'run', invoke)
    def helper(root, scratch):
        return ['--add-data', str(scratch/'HandyNetwork.exe')+';HandyNetwork']
    monkeypatch.setattr(release, 'network_helper', helper)
    monkeypatch.setattr(release, 'sign_in_helper',lambda root,scratch: [
        '--hidden-import','handy_signin_stamp','--add-data',str(scratch/'HandySession.exe')+';SignIn'])
    release.freeze(release.ROOT, tmp_path/'scratch', tmp_path/'bin')
    command, = commands
    assert 'handy_signin_stamp' in command and any(arg.endswith('HandySession.exe;SignIn') for arg in command)
    assert '--windowed' in command and '--onedir' in command and 'av' in command
    assert command[command.index('--name') + 1] == 'Handy'
    resource = Path(command[command.index('--version-file') + 1]).read_text('utf8')
    for field, value in {'ProductName': 'Handy', 'FileDescription': 'Handy',
                         'InternalName': 'Handy', 'OriginalFilename': 'Handy.exe',
                         'ProductVersion': release.BUILD, 'FileVersion': release.BUILD}.items():
        assert f"StringStruct('{field}', '{value}')" in resource
    version, candidate = release.BUILD.split('-rc.')
    expected = tuple(int(part) for part in (*version.split('.'), candidate))
    assert f'filevers={expected}' in resource and f'prodvers={expected}' in resource
    assert Path(command[command.index('--icon') + 1]).name == 'Handy.ico'
    root=tmp_path/'scratch'/'interface'
    assert (root/'windows/art/icons.png').is_file()
    assert (root/'docs/handy-design/devices.json').is_file()
    assert len(list(root.glob('docs/handy-design/assets/devices/*/*.png'))) == 116
    assert not (root/'docs/handy-design/index.html').exists()
    assert not list(root.rglob('*.py'))
    assert command[-1] == 'windows/host.py' and 'pystray._win32' in command
    assert 'windows/pc_share.py' not in command
    assert any(part.endswith('handy-share-temporary.ps1;.') for part in command)
    assert command[command.index('--add-data')+1].endswith('HandyNetwork.exe;HandyNetwork')


@pytest.mark.parametrize('windows_only,with_voice', [(True, True), (True, False), (False, True), (False, False)])
def test_fixture_archive_and_source_scope(tmp_path, voice, windows_only, with_voice):
    files = ['LICENSE', 'README.md', 'dependencies.lock.json', 'docs/handy-pc.md',
             'docs/pc-mouse-check.md', 'docs/desktop-input-check.html', 'scripts/voice.lock.json',
             'scripts/package-sources.txt', 'windows/firewall.ps1', 'windows/start.cmd',
             'windows/rtsp-60s-test.cmd', 'windows/rtsp-10s-baseline.cmd', 'tests/android/HandyAppProbe.java']
    for filename in files:
        if not (tmp_path/filename).exists():
            put(tmp_path/filename, b'fixture')
    put(tmp_path/'scripts/package-sources.txt', '\n'.join(files).encode())
    put(tmp_path/f'docs/release-{release.BUILD}.md', b'new release')
    for private in ('scripts/unreviewed.py', 'windows/user.key', 'docs/personal.md', 'tests/.cache/test.py',
                    'android/local.properties', 'windows/__pycache__/host.pyc', 'voice/injected.dll'):
        put(tmp_path/private, b'private')
    stage = tmp_path/release.product_name(release.BUILD, windows_only)
    release.copy_sources(tmp_path, stage, release.BUILD, windows_only)
    if with_voice:
        release.copy_voice(tmp_path, stage)
    archive = release.write_archive(stage, with_voice)
    with zipfile.ZipFile(archive) as z:
        prefix = stage.name + '/'
        assert all(path.startswith(prefix) for path in z.namelist())
        entries = {path[len(prefix):] for path in z.namelist()}
        assert {name for name in entries if name.startswith('voice/')} == (
            {'voice/' + name for name in voice} if with_voice else set())
        assert {name for name in entries if name.startswith('source/')} == {
            'source/' + name for name in files + [f'docs/release-{release.BUILD}.md']}
        assert {x for x in entries if x.endswith('.exe')} == set()
        assert {'start.cmd', 'firewall.ps1', 'Handy-桌面交互验收.html'} <= entries
        if windows_only:
            assert z.read(prefix + 'README.md') == b'new release'
        manifest = z.read(prefix + 'SHA256SUMS.txt').decode('utf8').splitlines()
        assert len(manifest) == len(entries) - 1
        for line in manifest:
            digest, relative = line.split('  ', 1)
            assert sha256(z.read(prefix + relative)).hexdigest() == digest


@pytest.mark.parametrize('windows_only', [False, True])
def test_packaged_readme_links_reach_bundled_files_without_editing_source(tmp_path, windows_only):
    note = f'docs/release-{release.BUILD}.md' if windows_only else 'README.md'
    text = ('[文件访问](files-v2.md#roots) [帮助](../tests/android/README.md) '
            '[Apple](collaboration/apple-local-files.md) [当前](#help) '
            '[外部](https://example.org/docs) [未打包](not-in-package.md)\n').encode()
    files = ['LICENSE', 'README.md', 'dependencies.lock.json', 'docs/handy-pc.md',
             'docs/files-v2.md', 'docs/pc-mouse-check.md', 'docs/desktop-input-check.html',
             'docs/collaboration/apple-local-files.md', 'tests/android/README.md',
             'scripts/package-sources.txt', 'windows/firewall.ps1', 'windows/start.cmd',
             'windows/rtsp-60s-test.cmd', 'windows/rtsp-10s-baseline.cmd']
    for name in files:
        put(tmp_path/name, b'fixture')
    if not windows_only:
        text = (text.replace(b'](files-v2', b'](docs/files-v2').replace(b'](../tests/', b'](tests/')
                .replace(b'](collaboration/', b'](docs/collaboration/'))
    put(tmp_path/note, text)
    mirror = 'docs/collaboration/apple-local-files.md'
    links = ('[test](../../tests/android/README.md#demo) [doc](../files-v2.md) '
             '[net](https://example.org/) [outside](../../../README.md) [missing](unknown.md)\n')
    put(tmp_path/mirror, links.encode())
    put(tmp_path/'scripts/package-sources.txt', '\n'.join(files).encode())
    stage = tmp_path/'stage'
    release.copy_sources(tmp_path, stage, release.BUILD, windows_only)
    assert (stage/'source'/note).read_bytes() == text
    assert (stage/'source'/mirror).read_bytes() == links.encode()
    assert (stage/mirror).read_text('utf8') == links.replace('../../tests/', '../../source/tests/')
    current = (stage/'README.md').read_text('utf8')
    for target in ('source/docs/files-v2.md#roots', 'source/tests/android/README.md',
                   'source/docs/collaboration/apple-local-files.md'):
        assert f']({target})' in current
        assert (stage/target.split('#')[0]).is_file()
    assert '[当前](#help)' in current and '[外部](https://example.org/docs)' in current
    assert '[未打包](not-in-package.md)' in current


def test_unexpected_voice_file_blocks_archive(tmp_path, voice):
    stage = tmp_path/'stage'
    release.copy_voice(tmp_path, stage)
    put(stage/'voice/unexpected.txt', b'private')
    with pytest.raises(ValueError):
        release.write_archive(stage, True)
    assert not (tmp_path/'stage.zip').exists()


@pytest.mark.parametrize('name', ['../outside.py', 'android/local.properties', 'windows/.cache/old.py',
                                  'windows/handy-ui.json','windows/device-hints.json',
                                  'windows/handy-actions.json', 'windows/file-access.json', 'voice/base-tokens.txt'])
def test_manifest_cannot_reintroduce_private_paths(tmp_path, name):
    put(tmp_path/'scripts/package-sources.txt', name.encode())
    with pytest.raises(ValueError):
        list(release.source_paths(tmp_path, release.BUILD))


@pytest.mark.parametrize('include_voice', [False, True])
def test_unified_android_apk_is_independent_of_windows_voice(tmp_path, include_voice):
    apk = tmp_path/'android/app/build/outputs/apk/nonRoot/debug/app-nonRoot-debug.apk'
    apk.parent.mkdir(parents=True)
    stage = tmp_path/'stage'
    for kind in ('lite', 'bundled', 'unified'):
        with zipfile.ZipFile(apk, 'w') as z:
            z.writestr('fixture.txt', b'fixture')
            if kind != 'lite':
                for name in release.NOTICES:
                    z.writestr('assets/voice/' + name, b'fixture')
                z.writestr('lib/arm64-v8a/libsherpa-onnx-jni.so', b'fixture')
            if kind == 'bundled':
                for name in release.MODELS:
                    z.writestr('assets/voice/' + name, b'fixture')
        if kind != 'unified':
            with pytest.raises(ValueError):
                release.copy_apk(tmp_path, stage, release.BUILD, include_voice)
            assert not stage.exists()
    standalone = release.copy_apk(tmp_path, stage, release.BUILD, include_voice)
    assert standalone.name == f'Handy-Android-{release.ANDROID_BUILD}.apk'
    assert 'docs/handy-design/assets/brand/android/res/mipmap-anydpi-v26/ic_handy.xml' in set(
        release.source_paths(release.ROOT, release.BUILD))
    assert (stage/'Android'/standalone.name).read_bytes() == standalone.read_bytes() == apk.read_bytes()
