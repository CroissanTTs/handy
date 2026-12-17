"""Entirely local. No live policy object, UAC, real firewall edits or listeners."""
from hashlib import sha256
from types import SimpleNamespace
import os
import subprocess
import sys
import threading

import pytest

from scripts.package_windows import ROOT, NO_WINDOW, network_compiler, network_helper
from tests.test_host_ui_lifecycle import companion, drain
from windows import network_access as net


class Calls:
    def __init__(self, *codes):
        self.queue = iter(codes)
        self.seen = []

    def __call__(self, action):
        self.seen.append(action)
        return next(self.queue)


def test_auto_consent_only_for_missing_rules(tmp_path):
    calls = Calls(10, 0, 0, 0)
    policy = net.NetworkAccess(tmp_path, calls)
    assert policy.ensure(lambda: True) and not policy.paused()
    assert policy.ensure(lambda: True) and not policy.paused()
    assert calls.seen == ['--check', '--apply', '--check', '--check']


@pytest.mark.parametrize('codes', [(10,16), (10,12), (10,14), (10,0,10), (11,), (12,), (13,), (17,)])
def test_denial_change_or_incomplete_rules_pause_auto_start(tmp_path, codes):
    calls = Calls(*codes, 0)
    policy = net.NetworkAccess(tmp_path, calls)
    with pytest.raises(net.NetworkError) as failure:
        policy.ensure(lambda: True)
    assert failure.value.code == codes[-1]
    assert policy.paused() and net.NetworkAccess(tmp_path).paused()
    assert calls.seen.count('--apply') == int(codes[0]==10)
    assert policy.ensure(lambda: True) and not policy.paused()


def test_stop_before_prompt_and_before_prepare(tmp_path):
    calls = Calls(10)
    access = net.NetworkAccess(tmp_path, calls)
    assert not access.ensure(lambda: False) and not calls.seen
    live = iter([True, False])
    assert not access.ensure(lambda: next(live))
    assert calls.seen == ['--check']


def test_never_retry_a_live_admin_dialog(tmp_path):
    access = net.NetworkAccess(tmp_path)
    def grant(action):
        if action == '--apply':
            with pytest.raises(net.NetworkError, match='等待'):
                access.ensure(lambda: True)
            with pytest.raises(net.NetworkError, match='等待'):
                access.withdraw()
        return next(codes)
    codes = iter([10, 0, 0])
    access.command = grant
    assert access.ensure(lambda: True)


def test_removal_is_local_verified_and_idempotent(tmp_path):
    calls = Calls(10, 0, 0, 0, 10, 0, 10)
    policy = net.NetworkAccess(tmp_path, calls)
    policy.withdraw()
    assert policy.paused()
    assert calls.seen == ['--present', '--remove', '--present']
    policy.withdraw()
    assert calls.seen[-1]=='--present' and calls.seen.count('--remove')==1
    with pytest.raises(net.NetworkError) as err:
        policy.withdraw()
    assert err.value.code == 15 and policy.paused()


def fake_companion(tmp_path, command):
    ui = companion()
    ui.network = net.NetworkAccess(tmp_path, command)
    ui.desktop_mode = SimpleNamespace(get=lambda: True)
    ui.runtime.process = None
    ui.runtime.discovery_error = ui.runtime.office_error = ui.runtime.diagnostics_error = None
    ui.runtime.reserve_start = lambda: 1
    ui.runtime._is_current = lambda token: token == 1 and not ui.runtime.canceled.is_set()
    ui.runtime.started = []
    ui.runtime.start = ui.runtime.started.append
    ui.update_qr = lambda: None
    return ui


def test_one_dialog_before_start_decline_does_not_open_ports(tmp_path):
    calls = Calls(10,16)
    ui = fake_companion(tmp_path, calls)
    ui.auto_start()
    drain(ui, lambda: not ui.working)
    assert not ui.runtime.started and '取消授权' in ui.status.value
    ui = fake_companion(tmp_path, calls)
    ui.auto_start()
    assert not ui.working and '暂停' in ui.status.value
    ui.start(existing=True)
    drain(ui, lambda: not ui.working)
    assert ui.runtime.started == [1] and calls.seen == ['--check','--apply']


def test_successful_preflight_and_start_use_same_token(tmp_path):
    ui = fake_companion(tmp_path, Calls(10,0,0))
    ui.auto_start()
    drain(ui, lambda: not ui.working)
    assert '已就绪' in ui.status.value and ui.runtime.started==[1]


def test_stop_while_approving_never_starts_receiving(tmp_path):
    release, waiting, done = threading.Event(), threading.Event(), threading.Event()
    queue = iter([10,0,0])
    def prompt(action):
        if action=='--apply':
            waiting.set()
            assert release.wait(2)
            done.set()
        return next(queue)
    ui = fake_companion(tmp_path, prompt)
    ui.auto_start()
    try:
        assert waiting.wait(1) and not ui.runtime.started
        ui.stop()
        drain(ui, lambda: not ui.working)
    finally:
        release.set()
    assert done.wait(1)
    ui.pump()
    assert not ui.runtime.started and ui.runtime.canceled.is_set()


def test_not_used_in_source_builds_or_controller(monkeypatch):
    monkeypatch.setattr(sys,'frozen',False,raising=False)
    assert not net.packaged()
    with pytest.raises(net.NetworkError):
        net.invoke('--apply')
    monkeypatch.setattr(sys,'frozen',True, raising=False)
    monkeypatch.setattr(sys,'executable','HandyPC.exe')
    assert not net.packaged()
    with pytest.raises(net.NetworkError):
        net.invoke('--remove')


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows packaged client')
@pytest.mark.parametrize('name, expected', [('Handy.exe', True), ('HANDY.EXE', True),
                                            ('LANRemote.exe', False), ('HandyPC.exe', False),
                                            ('NewHandy.exe', False)])
def test_network_setup_requires_the_full_client_name(monkeypatch, name, expected):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', name)
    assert net.packaged() is expected


def test_upload_never_supplies_our_network_or_runtime_dependencies(tmp_path, monkeypatch):
    from windows.file_transfer import TransferError, _check_runtime_destination
    folder = tmp_path/'Portable'
    helpers = folder/'_internal/HandyNetwork'
    helpers.mkdir(parents=True)
    (folder/'Sunshine').mkdir()
    (folder/'voice').mkdir()
    (folder/'ordinary').mkdir()
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(folder/'Handy.exe'))
    for path in (helpers, helpers.parent, folder, folder/'Sunshine', folder/'voice'):
        with pytest.raises(TransferError, match='read_only'):
            _check_runtime_destination(path)
    _check_runtime_destination(folder/'ordinary')
    _check_runtime_destination(tmp_path)


def test_helper_hash_private_location_and_lock(tmp_path):
    root = tmp_path/'本机 程序'
    (root/'Sunshine').mkdir(parents=True)
    helper = root/'_internal/HandyNetwork/HandyNetwork.exe'
    helper.parent.mkdir(parents=True)
    (root/'Handy.exe').write_bytes(b'main')
    (root/'Sunshine/sunshine.exe').write_bytes(b'stream')
    helper.write_bytes(b'fixture')
    expect = sha256(b'fixture').hexdigest()
    with net.verified_helper(root,expect) as current:
        assert current == helper
        if os.name=='nt':
            with pytest.raises(OSError):
                current.rename(current.with_suffix('.old'))
    with pytest.raises(net.NetworkError):
        with net.verified_helper(root,'00'*32):
            pytest.fail('unverified helper')
    helper.with_suffix('.exe.config').write_text('foreign')
    with pytest.raises(net.NetworkError):
        with net.verified_helper(root,expect):
            pytest.fail('unreviewed executable configuration')


@pytest.mark.skipif(sys.platform!='win32', reason='Windows COM value object')
def test_detached_network_definitions_and_mock_store(tmp_path):
    cli = network_compiler()
    folder = tmp_path.resolve()
    flags = network_helper(ROOT, folder)
    helper = folder/'HandyNetwork.exe'
    assert 'handy_network_stamp' in flags and flags[-1].endswith('HandyNetwork.exe;HandyNetwork')
    assert sha256(helper.read_bytes()).hexdigest() in (folder/'handy_network_stamp.py').read_text()
    # Deliberately compile with the in-memory test entry point, not the app helper.
    app = folder/'PlanTest.exe'
    compile_args = [cli, '/nologo', '/codepage:65001', '/platform:x64', '/main:PlanTest', '/out:'+str(app),
                    ROOT/'windows/HandyNetwork.cs', ROOT/'tests/HandyNetworkTest.cs']
    opts = dict(cwd=folder, timeout=30, capture_output=True, creationflags=NO_WINDOW)
    compile_result = subprocess.run(compile_args, **opts)
    assert compile_result.returncode == 0, compile_result.stdout
    check = subprocess.run([app], **opts)
    assert check.returncode == 0 and b'rollback and ownership OK' in check.stdout, check.stdout
