"""Stop before git archive. No peer code, socket, compiler or system prompt."""
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


runner = runpy.run_path(str(Path(__file__).with_name('check-apple-windows.py')))


class Selected(Exception):
    pass


def select(monkeypatch, arguments, *, inherited=None):
    for key in list(os.environ):
        if key.startswith('HANDY_'):
            monkeypatch.delenv(key)
    monkeypatch.setattr(os, 'environ', {**os.environ, **(inherited or {})})
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(sys, 'argv', ['check-apple-windows.py', *arguments])
    monkeypatch.setattr(sys, 'dont_write_bytecode', True)
    monkeypatch.setattr(os, 'nice', lambda _: None, raising=False)
    monkeypatch.setattr(os, 'chdir', lambda _: None)

    def archive(cmd):
        assert cmd[:4] == ['git', '--no-replace-objects', 'archive', '--format=tar']
        raise Selected(cmd[4])
    monkeypatch.setattr(subprocess, 'check_output', archive)
    with pytest.raises(Selected) as selected:
        runner['main']()
    return selected.value.args[0]


@pytest.mark.parametrize('extra', [[], ['--preview-win-paste']])
def test_windows_menu_import_selects_only_reviewed_rc43(monkeypatch, extra):
    args = ['--rc15', '--rc15-43', '--sessions-only', 'clipboard', *extra]
    assert select(monkeypatch, args) == '3779dd891d6442996c51a65683ba5275e475f167'


@pytest.mark.parametrize('rc', range(20, 33))
def test_reviewed_host_keeps_its_release_and_capabilities(monkeypatch, rc):
    chosen = select(monkeypatch, ['--rc15', f'--rc15-{rc}', '--low-load-interop'])
    assert chosen == runner[f'REVIEWED_015_RC{rc}']
    for feature in (20, 22, 24, 26, 27, 28):
        assert (os.environ.get(f'HANDY_PC_RC{feature}_FIXTURE') == '1') == (rc >= feature)


@pytest.mark.parametrize('rc, mode', [(29, 'scroll'), (30, 'scroll'), (30, 'repeat'),
                                      (30, 'clipboard'), (30, 'motion'), (30, 'selected'),
                                      (31, 'scroll'), (31, 'repeat'), (31, 'selected'),
                                      (32, 'scroll'), (32, 'repeat'), (32, 'clipboard'), (32, 'selected'),
                                      (31, 'onset'), (32, 'onset'), (33, 'clipboard'), (33, 'motion'), (33, 'onset'),
                                      (35, 'motion'), (35, 'onset'), (35, 'swift'),
                                      (37, 'motion'), (37, 'onset'), (37, 'swift'), (37, 'keys')])
def test_isolated_session_selects_correct_peer(monkeypatch, rc, mode):
    args = ['--rc15', f'--rc15-{rc}', '--sessions-only', mode]
    assert select(monkeypatch, args, inherited={'HANDY_PC_RC37_KEYS': '1'}) == runner[f'REVIEWED_015_RC{rc}']
    assert (os.environ.get('HANDY_PC_RC37_KEYS') == '1') == (mode == 'keys')


@pytest.mark.parametrize('rc', [38, 40])
@pytest.mark.parametrize('args', [
    ['--rc15-link', '--low-load-interop'],
    ['--rc15-link', '--low-load-interop', '--return-timing'],
    ['--rc15', '--sessions-only', 'swift'],
])
def test_ordinary_resume_selects_only_the_reviewed_peer(monkeypatch, args, rc):
    assert select(monkeypatch, args + [f'--rc15-{rc}']) == runner[f'REVIEWED_015_RC{rc}']


def test_page_shift_uses_the_exact_reviewed_rc40_encoder(monkeypatch):
    assert select(monkeypatch, ['--rc15', '--rc15-40', '--sessions-only', 'scroll']) == (
        '7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29')


def test_protected_mac_uses_the_reviewed_rc40_viewer(monkeypatch):
    assert select(monkeypatch, ['--rc15', '--rc15-40', '--sessions-only', 'lock']) == (
        '7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29')


def test_login_guard_uses_only_the_reviewed_rc40_loopback(monkeypatch):
    assert select(monkeypatch, ['--rc15', '--rc15-40', '--sessions-only', 'login-guard']) == (
        '7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29')


@pytest.mark.parametrize('mode', ['keys', 'lock', 'login-guard', 'swift'])
def test_apple101_pins_the_reviewed_rc41_endpoints(monkeypatch, mode):
    assert select(monkeypatch, ['--rc15', '--rc15-41', '--sessions-only', mode],
                  inherited={'HANDY_PC_RC37_KEYS': '1'}) == '103f8d186344376b3f4258682cb0a59c3c24bb1a'
    assert (os.environ.get('HANDY_PC_RC37_KEYS') == '1') == (mode == 'keys')


@pytest.mark.parametrize('flags', [[], ['--return-timing']])
def test_apple102_mobile_resume_uses_the_reviewed_rc42_desktop(monkeypatch, flags):
    args = ['--rc15-link', '--rc15-42', '--low-load-interop', *flags]
    assert select(monkeypatch, args) == '8d14bcf36b6fe93d834b272762c8f3bfc70a51b1'


@pytest.mark.parametrize('rc', [32, 33, 34, 35, 37, 38, 40])
@pytest.mark.parametrize('flags', [[], ['--paste-input']])
def test_isolated_paste_selects_reviewed_source(monkeypatch, rc, flags):
    args = ['--rc15-link', f'--rc15-{rc}', '--paste-only', *flags]
    assert select(monkeypatch, args) == runner[f'REVIEWED_015_RC{rc}']


@pytest.mark.parametrize('rc', [34, 35, 37])
@pytest.mark.parametrize('client', ['--rc15-video', '--rc15-video-mobile'])
@pytest.mark.parametrize('extra', [[], ['--weak-link']])
def test_prepared_sender_uses_the_requested_windows_host(monkeypatch, rc, client, extra):
    args = [client, 'LAB', 'auto', f'--rc15-{rc}', '--prepared-motion', *extra]
    inherited = {'HANDY_PC_MOTION_FIXTURE': '1', 'HANDY_PC_VIDEO_CLOCK': '1', 'HANDY_SYNC_HOST': '1'}
    assert select(monkeypatch, args, inherited=inherited) == runner[f'REVIEWED_015_RC{rc}']
    assert not inherited.keys() & os.environ.keys()
    assert select(monkeypatch, args + ['--source-cadence']) == runner[f'REVIEWED_015_RC{rc}']
    if client == '--rc15-video-mobile':
        assert select(monkeypatch, args + ['--hidden-pad']) == runner[f'REVIEWED_015_RC{rc}']


@pytest.mark.parametrize('endpoint', ['--hidden-pad', '--hidden-phone'])
@pytest.mark.parametrize('network', [[], ['--weak-link']])
def test_rc40_video_uses_only_reviewed_hidden_mobile_endpoints(monkeypatch, endpoint, network):
    args = ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-40', '--prepared-motion', endpoint, *network]
    assert select(monkeypatch, args) == '7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29'
    assert select(monkeypatch, args + ['--cycle-keyboard']) == runner['REVIEWED_015_RC40']
    for extra in (['--source-cadence'], ['--pc-phase', 'on'], ['--trial-rolling-refresh'],
                  ['--pc-names'], ['--paste-only'], ['--sessions-only', 'swift']):
        with pytest.raises(SystemExit):
            select(monkeypatch, args + extra)


@pytest.mark.parametrize('mobile', [False, True])
def test_rolling_refresh_is_opt_in_and_only_for_prepared_rc35_peers(monkeypatch, mobile):
    flags = ['--rc15-video-mobile'] if mobile else ['--rc15-video']
    args = flags + ['LAB', 'auto', '--rc15-35', '--prepared-motion', '--trial-rolling-refresh']
    if mobile:
        with pytest.raises(SystemExit):
            select(monkeypatch, args)
        args.append('--hidden-pad')
    for extra in ([], ['--weak-link'], ['--source-cadence']):
        assert select(monkeypatch, args + extra) == runner['REVIEWED_015_RC35']
    for change in (['--rc15-37' if a == '--rc15-35' else a for a in args],
                   ['--rc15-34' if a == '--rc15-35' else a for a in args],
                   [a for a in args if a != '--prepared-motion'],
                   ['--rc15', '--rc15-35', '--sessions-only', 'swift', '--trial-rolling-refresh']):
        with pytest.raises(SystemExit):
            select(monkeypatch, change)


def test_rolling_refresh_overrides_only_one_encoder_argument_in_the_private_copy(tmp_path):
    trial = runner['trial_rolling_refresh']
    archive = tmp_path / 'windows'
    archive.mkdir()
    source = archive / 'office_adaptive.py'
    body = "encoder = H264Encoder(size, rolling_refresh=self.mobile_tiles)\n"
    source.write_text(body)
    with pytest.raises(ValueError):
        trial(tmp_path, runner['REVIEWED_015_RC34'])
    assert source.read_text() == body
    trial(tmp_path, runner['REVIEWED_015_RC35'])
    assert source.read_text() == body.replace('self.mobile_tiles', 'True')
    for unexpected in [body + body, 'different call']:
        source.write_text(unexpected)
        with pytest.raises(ValueError):
            trial(tmp_path, runner['REVIEWED_015_RC35'])
        assert source.read_text() == unexpected


def test_clipboard_preview_is_explicit_and_only_in_the_private_archive(monkeypatch):
    args = ['--rc15', '--rc15-32', '--sessions-only', 'clipboard']
    for flags in [[], ['--preview-clipboard-sync']]:
        assert select(monkeypatch, args + flags, inherited={'HANDY_SYNC_PREVIEW': '1', 'HANDY_SYNC_HOST': '1'}) == (
            runner['REVIEWED_015_RC32'])
        assert 'HANDY_SYNC_PREVIEW' not in os.environ
        assert 'HANDY_SYNC_HOST' not in os.environ


def test_menu_copy_uses_the_unmodified_post_rc32_shortcut_implementation(monkeypatch):
    args = ['--rc15', '--rc15-32', '--sessions-only', 'clipboard']
    assert select(monkeypatch, args + ['--clipboard-menu-fix']) == '71364838631e0af13cfa1a422ba46152e693df16'
    assert select(monkeypatch, args, inherited={'HANDY_TEST_MENU_PASTE': '1'}) == runner['REVIEWED_015_RC32']
    assert 'HANDY_TEST_MENU_PASTE' not in os.environ


@pytest.mark.parametrize('rc', [33, 34, 35, 37])
def test_sync_and_menu_use_the_same_unmodified_source(monkeypatch, rc):
    args = ['--rc15', f'--rc15-{rc}', '--sessions-only', 'clipboard']
    for extra in ([], ['--clipboard-menu-fix']):
        inherited = dict(HANDY_SYNC_RC33='1', HANDY_TEST_MENU_PASTE='1', HANDY_SYNC_PREVIEW='1',
                         HANDY_TEST_SYNC_VIEWER='1')
        assert select(monkeypatch, args + extra, inherited=inherited) == runner[f'REVIEWED_015_RC{rc}']
        assert not inherited.keys() & os.environ.keys()


def test_decoder_preload_requires_release_onset(monkeypatch):
    args = ['--rc15', '--rc15-32', '--sessions-only', 'onset', '--release-motion', '--preload-decoder']
    assert select(monkeypatch, args) == runner['REVIEWED_015_RC32']
    assert 'HANDY_PC_PRELOAD_AV' not in os.environ
    assert select(monkeypatch, args[:-1], inherited={'HANDY_PC_PRELOAD_AV': '1'}) == runner['REVIEWED_015_RC32']
    assert 'HANDY_PC_PRELOAD_AV' not in os.environ


@pytest.mark.parametrize('rc', [32, 33, 35, 37])
def test_weak_motion_is_an_explicit_release_check(monkeypatch, rc):
    args = ['--rc15', f'--rc15-{rc}', '--sessions-only', 'motion', '--release-motion', '--weak-link']
    assert select(monkeypatch, args) == runner[f'REVIEWED_015_RC{rc}']
    assert select(monkeypatch, args[:-1], inherited={'HANDY_PC_MOTION_WEAK': '1', 'HANDY_SYNC_RC33': '1'}) == (
        runner[f'REVIEWED_015_RC{rc}'])
    assert 'HANDY_PC_MOTION_WEAK' not in os.environ
    assert 'HANDY_SYNC_RC33' not in os.environ


@pytest.mark.parametrize("link", ["--weak-link", "--bandwidth-drop"])
@pytest.mark.parametrize("rc", [35, 37])
def test_slow_video_requires_the_reviewed_release_display_clock(monkeypatch, link, rc):
    args = ['--rc15', f'--rc15-{rc}', '--sessions-only', 'video', '--release-motion', '--display-clock', link]
    flag = "HANDY_PC_BANDWIDTH_DROP"
    assert select(monkeypatch, args, inherited={flag: '1'}) == runner[f'REVIEWED_015_RC{rc}']
    assert flag not in os.environ
    with pytest.raises(SystemExit):
        select(monkeypatch, [*args[:-1], '--weak-link', '--bandwidth-drop'])
    for skip in ('--release-motion', '--display-clock'):
        with pytest.raises(SystemExit):
            select(monkeypatch, [arg for arg in args if arg != skip])
    for unsupported in ('--rc15-32', '--rc15-33'):
        with pytest.raises(SystemExit):
            select(monkeypatch, [args[0], unsupported, *args[2:]])


@pytest.mark.parametrize('rc', [31, 32, 33, 35, 37])
@pytest.mark.parametrize('source', [None, 'pool', 'opaque', 'odd-copy', 'odd-pool', 'opaque-900', 'opaque-720'])
def test_synthetic_video_source_stays_on_the_reviewed_peer(monkeypatch, rc, source):
    args = ['--rc15', f'--rc15-{rc}', '--sessions-only', 'video', '--release-motion', '--display-clock']
    if source:
        args.extend(['--synthetic-surface', source])
    flag = 'HANDY_PC_SYNTHETIC_SURFACE'
    assert select(monkeypatch, args, inherited={flag: 'opaque'}) == runner[f'REVIEWED_015_RC{rc}']
    # The runner clears inherited fixture flags before loading any peer code.
    assert flag not in os.environ


@pytest.mark.parametrize('arguments', [
    ['--rc15', '--rc15-31', '--sessions-only', 'video', '--release-motion', '--synthetic-surface', 'pool'],
    ['--rc15', '--rc15-30', '--sessions-only', 'video', '--release-motion', '--display-clock',
     '--synthetic-surface', 'opaque'],
    ['--rc15', '--rc15-31', '--sessions-only', 'video', '--release-motion', '--display-clock',
     '--synthetic-surface', 'live'],
    ['--rc15', '--rc15-31', '--sessions-only', 'video', '--display-clock', '--synthetic-surface', 'pool'],
    ['--rc15', '--rc15-31', '--sessions-only', 'motion', '--release-motion', '--display-clock',
     '--synthetic-surface', 'opaque'],
    ['--rc15', '--rc15-29', '--sessions-only', 'repeat'],
    ['--rc15', '--rc15-28', '--sessions-only', 'scroll'],
    ['--rc15', '--rc15-26', '--sessions-only', 'selected'],
    ['--rc15', '--rc15-24', '--sessions-only', 'clipboard'],
    ['--rc15', '--rc15-31', '--sessions-only', 'clipboard', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-31', '--sessions-only', 'clipboard', '--clipboard-menu-fix'],
    ['--rc15', '--rc15-32', '--sessions-only', 'windows', '--clipboard-menu-fix'],
    ['--rc15', '--rc15-32', '--sessions-only', 'clipboard', '--clipboard-menu-fix', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-32', '--sessions-only', 'selected', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-32', '--low-load-interop', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-22', '--sessions-only', 'motion'],
    ['--rc15', '--rc15-30', '--sessions-only', 'onset'],
    ['--rc15', '--rc15-32', '--sessions-only', 'onset', '--display-clock'],
    ['--rc15', '--rc15-32', '--sessions-only', 'onset', '--preload-decoder'],
    ['--rc15', '--rc15-32', '--sessions-only', 'motion', '--release-motion', '--preload-decoder'],
    ['--rc15', '--rc15-32', '--sessions-only', 'motion', '--weak-link'],
    ['--rc15', '--rc15-31', '--sessions-only', 'motion', '--release-motion', '--weak-link'],
    ['--rc15', '--rc15-32', '--sessions-only', 'onset', '--release-motion', '--weak-link'],
    ['--rc15', '--rc15-19', '--low-load-interop'],
    ['--rc15', '--rc15-29', '--rc15-30'],
    ['--rc15-30'],
    ['--rc15-31'],
    ['--rc15-32'],
    ['--rc15-33'],
    ['--rc15', '--rc15-33'],
    ['--rc15-link', '--rc15-33', '--sessions-only', 'clipboard'],
    ['--rc15', '--rc15-33', '--sessions-only', 'repeat'],
    ['--rc15', '--rc15-33', '--sessions-only', 'motion', '--weak-link'],
    ['--rc15', '--rc15-33', '--sessions-only', 'video', '--release-motion', '--clipboard-menu-fix'],
    ['--rc15', '--rc15-33', '--sessions-only', 'clipboard', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-33', '--low-load-interop'],
    ['--rc15-link', '--rc15-35'],
    ['--rc15-link', '--rc15-34', '--paste-only', '--clipboard-menu-fix'],
    ['--rc15-link', '--rc15-35', '--paste-only', '--preview-clipboard-sync'],
    ['--rc15-link', '--rc15-35', '--paste-only', '--sessions-only', 'clipboard'],
    ['--rc15', '--rc15-34', '--sessions-only', 'clipboard', '--preview-clipboard-sync'],
    ['--rc15', '--rc15-35', '--low-load-interop'],
    ['--rc15', '--rc15-35', '--sessions-only', 'both'],
    ['--rc15', '--rc15-32', '--sessions-only', 'keys'],
    ['--rc15', '--rc15-35', '--sessions-only', 'keys'],
    ['--rc15-link', '--rc15-37', '--sessions-only', 'keys'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-34', '--prepared-motion', '--hidden-pad'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-32', '--prepared-motion', '--hidden-pad'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-35', '--prepared-motion', '--hidden-pad', '--pc-phase', 'on'],
    ['--rc15', '--rc15-34', '--sessions-only', 'motion', '--release-motion'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-34'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-35'],
    ['--rc15-video', 'LAB', 'office', '--rc15-34', '--prepared-motion'],
    ['--rc15-video-mobile', 'LAB', 'video', '--rc15-35', '--prepared-motion'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-35', '--prepared-motion', '--paste-only'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-34', '--prepared-motion', '--sessions-only', 'clipboard'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-33', '--prepared-motion'],
    ['--rc15', '--rc15-34', '--rc15-35'],
    ['--rc15', '--rc15-35', '--rc15-37'],
    ['--rc15', '--rc15-36', '--sessions-only', 'swift'],
    ['--rc15', '--rc15-37', '--low-load-interop'],
    ['--rc15', '--rc15-38', '--low-load-interop'],
    ['--rc15-link', '--rc15-38'],
    ['--rc15-link', '--rc15-32', '--low-load-interop', '--return-timing'],
    ['--rc15-link', '--rc15-38', '--low-load-interop', '--return-timing', '--paste-only'],
    ['--rc15-link', '--rc15-38', '--return-timing'],
    ['--rc15', '--rc15-38', '--sessions-only', 'swift', '--return-timing'],
    ['--rc15', '--rc15-38', '--sessions-only', 'windows'],
    ['--rc15', '--rc15-38', '--sessions-only', 'keys'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-38', '--prepared-motion'],
    ['--rc15-link', '--rc15-39', '--low-load-interop'],
    ['--rc15', '--rc15-40'],
    ['--rc15', '--rc15-40', '--low-load-interop'],
    ['--rc15-link', '--rc15-40'],
    ['--rc15-link', '--rc15-40', '--low-load-interop', '--return-timing', '--paste-only'],
    ['--rc15', '--rc15-40', '--sessions-only', 'swift', '--return-timing'],
    ['--rc15', '--rc15-40', '--sessions-only', 'windows'],
    ['--rc15', '--rc15-38', '--sessions-only', 'lock'],
    ['--rc15-link', '--rc15-40', '--sessions-only', 'lock'],
    ['--rc15', '--rc15-40', '--sessions-only', 'lock', '--low-load-interop'],
    ['--rc15', '--rc15-40', '--sessions-only', 'lock', '--input-only'],
    ['--rc15', '--rc15-40', '--sessions-only', 'login-guard', '--input-only'],
    ['--rc15', '--rc15-38', '--sessions-only', 'login-guard'],
    ['--rc15-link', '--rc15-40', '--sessions-only', 'login-guard'],
    ['--rc15', '--rc15-40', '--sessions-only', 'keys'],
    ['--rc15', '--rc15-40', '--sessions-only', 'repeat'],
    ['--rc15', '--rc15-41'],
    ['--rc15', '--rc15-41', '--sessions-only', 'windows'],
    ['--rc15', '--rc15-41', '--sessions-only', 'login-guard', '--input-only'],
    ['--rc15', '--rc15-41', '--sessions-only', 'scroll'],
    ['--rc15-link', '--rc15-41', '--low-load-interop'],
    ['--rc15-link', '--rc15-41', '--paste-only'],
    ['--rc15-link', '--rc15-42'],
    ['--rc15-link', '--rc15-42', '--low-load-interop', '--paste-only'],
    ['--rc15', '--rc15-42', '--sessions-only', 'swift'],
    ['--rc15', '--rc15-42', '--low-load-interop'],
    ['--rc15', '--rc15-43'],
    ['--rc15', '--rc15-43', '--sessions-only', 'swift'],
    ['--rc15-link', '--rc15-43', '--paste-only'],
    ['--rc15', '--rc15-37', '--sessions-only', 'clipboard', '--preview-win-paste'],
    ['--rc15', '--rc15-43', '--sessions-only', 'clipboard', '--clipboard-menu-fix'],
    ['--rc15', '--rc15-38', '--sessions-only', 'scroll'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-40', '--prepared-motion'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-40', '--prepared-motion', '--hidden-phone', '--hidden-pad'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-38', '--prepared-motion', '--hidden-phone'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-37', '--prepared-motion', '--hidden-phone'],
    ['--rc15-video-mobile', 'LAB', 'view', '--rc15-40', '--prepared-motion', '--hidden-pad'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-40', '--hidden-phone'],
    ['--rc15-video', 'LAB', 'auto', '--rc15-40', '--prepared-motion', '--hidden-phone'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-37', '--prepared-motion', '--hidden-pad', '--cycle-keyboard'],
    ['--rc15-link', '--rc15-40', '--low-load-interop', '--cycle-keyboard'],
    ['--rc15-video-mobile', 'LAB', 'auto', '--rc15-40', '--prepared-motion', '--cycle-keyboard'],
    ['--rc15', '--rc15-31', '--rc15-32'],
    ['--rc15-link', '--rc15-31', '--paste-only', '--paste-input'],
    ['--rc15-link', '--rc15-32', '--paste-input'],
    ['--rc15', '--rc15-32', '--paste-input'],
    ['--rc15', '--rc15-32', '--sessions-only', 'video', '--release-motion',
     '--synthetic-surface', 'pool'],
    ['--rc15', '--rc15-30', '--rc15-31'],
])
def test_incompatible_selection_never_loads_sources(monkeypatch, arguments):
    with pytest.raises(SystemExit) as error:
        select(monkeypatch, arguments)
    assert error.value.code == 2
