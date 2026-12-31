"""Integrated console enrollment. No service, actual user configuration or UAC is touched."""
from hashlib import sha256
from pathlib import Path
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import package_windows as package
from tests.test_login_setup import home
from windows import login_setup as setup, unattended_ui as ui


def screen(home, monkeypatch, *, installed=False, external=False):
    expected = home.cfg
    if not installed:
        home.cfg = None
    service = SimpleNamespace(listening=True)
    a = SimpleNamespace(runtime=SimpleNamespace(temporary=None, office=service, data=home.data),
                        closing=False, closed=False, working=False)
    w = ui.Settings.__new__(ui.Settings)
    w.owner, w.app, w.busy = home.owner, a, False
    w.manager = SimpleNamespace(app=a, closed=False, epoch=0, ready=False, refresh=Mock())
    w.top = SimpleNamespace()
    for key in ('guide', 'local', 'service', 'scope', 'setup', 'switch', 'note', 'reload', 'done'):
        node = SimpleNamespace()
        node.configure = lambda node=node, **kw: node.__dict__.update(kw)
        node.state = lambda flags, node=node: setattr(node, 'disabled', 'disabled' in flags)
        node.pack = node.pack_forget = Mock()
        node.winfo_manager = lambda:'pack'
        setattr(w, key, node)
    def prompt(*args, **kw):
        pytest.fail('a second confirmation is not part of one-click setup')
    monkeypatch.setattr(ui.messagebox, 'askyesno', prompt)
    monkeypatch.setattr(setup, 'provider_present', lambda: external or home.cfg is not None)
    calls, pending = [], []
    def request(data, action, **kw):
        assert data == home.data and not home.owner.active()
        assert not home.login.saved and not home.entries
        calls.append(action)
        if w.cancel:
            return False
        home.cfg = expected
        return True
    monkeypatch.setattr(setup, 'invoke', request)
    def launch(work, success=None):
        assert not w.busy
        w.busy = True
        def finish():
            result = work()
            w.busy = False
            if result is True:
                success()
            else:
                w.inspect('已取消')
        pending.append(finish)
    w.cancel, w._launch = False, launch
    w.inspect()
    return w, calls, pending


@pytest.mark.parametrize('external,action', [(False,'integrate'), (True,'install')])
def test_one_action_one_helper_then_enroll(home, monkeypatch, external, action):
    w, calls, pending = screen(home, monkeypatch, external=external)
    assert not w.switch.disabled
    assert '启用' in w.switch.text
    assert 'TightVNC' in (w.service.text+w.local.text)
    w.toggle()
    w.toggle()
    assert len(pending) == 1 and not home.entries
    pending.pop()()
    assert calls == [action] and home.owner.active() and home.login.saved == [True]
    assert w.enabled
    w.toggle()
    assert not home.owner.active()
    w.toggle()
    assert home.owner.active() and calls == [action] and not pending


@pytest.mark.parametrize('case', ['decline','stop','switch','close','temporary','pause','identity','startup','guard'])
def test_no_activation_from_cancelled_or_obsolete_owner_dialog(home, monkeypatch, case):
    w, calls, pending = screen(home, monkeypatch)
    w.toggle()
    assert len(pending)==1
    if case=='decline':
        w.cancel=True
    if case=='stop':
        w.app.runtime.office.listening=False
    if case=='switch':
        w.app.runtime.office=SimpleNamespace(listening=True)
    if case=='close':
        w.app.closing=True
    if case=='temporary':
        w.app.runtime.temporary=object()
    if case=='pause':
        w.manager.epoch+=1
    if case=='identity':
        home.pin='d'*64
    if case=='startup':
        home.login.state=home.login.OTHER_BUILD
    if case=='guard':
        home.attested=False
    pending.pop()()
    assert len(calls)<=1 and not home.owner.active()
    assert not home.login.saved and not home.entries
    assert not (home.data/ui.system.MARK).exists()


def test_installed_but_not_enabled_is_explicit_and_never_reinstalls(home,monkeypatch):
    w,calls,pending=screen(home,monkeypatch,installed=True)
    assert '尚未启用' in w.scope.text and w.switch.text=='启用无人值守'
    assert not home.owner.active() and not home.login.saved
    w.toggle()
    assert home.owner.active() and not calls and not pending and home.login.saved==[True]


@pytest.mark.parametrize('inactive', ['stopped','temporary','unavailable','paused'])
def test_does_not_elevate_in_unavailable_state(home, monkeypatch, inactive):
    w, calls, pending = screen(home, monkeypatch)
    if inactive=='stopped':
        w.app.runtime.office=None
    if inactive=='temporary':
        w.app.runtime.temporary=object()
    if inactive=='unavailable':
        home.login.state=home.login.UNAVAILABLE
    if inactive=='paused':
        home.network.pause()
    w.inspect()
    w.toggle()
    assert not pending and not calls and not home.login.saved and not home.entries


def test_integrate_is_a_fixed_operation_not_an_install_command(monkeypatch):
    user='S-1-5-21-123-456-789-1000'
    pin='b'*64
    assert setup.fixed_arguments('integrate',user,pin)=='--integrate '+user+' '+pin
    for action in ('integrate /i', 'integrate --force', 'integrate\n', 'update'):
        with pytest.raises(ValueError):
            setup.fixed_arguments(action,user,pin)


def test_exact_offline_source_and_binary_are_both_required(tmp_path):
    base=tmp_path/'.cache'/'provider-2.8.91'
    base.mkdir(parents=True)
    for name, original in package.CONSOLE_DIST.items():
        sample=base/name
        sample.write_bytes(b'unverified')
        assert len(original)==64 and sha256(sample.read_bytes()).hexdigest()!=original
        with pytest.raises(ValueError):
            package.console_file(tmp_path,name)
    with pytest.raises(ValueError):
        package.console_file(tmp_path,'../other.msi')


@pytest.mark.skipif(os.name!='nt', reason='Windows managed bootstrap')
def test_installer_plan_can_be_checked_without_installing_anything(tmp_path):
    root=Path(__file__).parents[1]
    fake=tmp_path/'HandySignIn'
    fake.mkdir()
    (fake/'HandySignIn.exe').write_bytes(b'inert')
    exe=package.session_helper(root,tmp_path,fake)
    proc=subprocess.run([exe,'--check-console-plan'],check=False,timeout=14,
                        creationflags=subprocess.CREATE_NO_WINDOW)
    assert proc.returncode==0
