"""Drive the same UI clock as Host with a fake owner, fake time and no real reboot."""
from types import SimpleNamespace

import pytest

from windows import unattended_ui as ui


@pytest.fixture
def owner(tmp_path,monkeypatch):
    (tmp_path/ui.system.MARK).write_bytes(b'fixture only')
    state = SimpleNamespace(now=0, saved=True, results=[], renders=[], status=[], paused=0)
    app = SimpleNamespace(
        root=SimpleNamespace(after=lambda ms,f:'timer',after_cancel=lambda _:None),
        runtime=SimpleNamespace(office=SimpleNamespace(listening=True),temporary=None, data=tmp_path,
            file_grants=SimpleNamespace(reviewing=SimpleNamespace(is_set=lambda:False))),
        closing=False,closed=False,network=object(),login_item=object(),
        status=SimpleNamespace(set=state.status.append))
    def pause():
        state.paused += 1
        state.saved = False
    fake = SimpleNamespace(refresh=lambda:state.saved,active=lambda:state.saved,disable=pause)
    mgr = ui.Controller(app,enrollment=fake,execute=lambda:state.results.append('requested'),
                        clock=lambda:state.now)
    monkeypatch.setattr(mgr, 'render', state.renders.append)
    state.controller,state.app = mgr,app
    mgr.poll()
    assert app.runtime.restart is mgr.restart
    return state


def test_must_present_the_full_countdown_on_this_desktop(owner):
    m = owner.controller
    assert m.restart.request(lambda: True)
    m.poll()
    assert owner.renders[-1] == 30
    owner.now = 29
    m.poll()
    assert owner.renders[-1] == 1
    assert not owner.results
    owner.now = 30
    m.poll()
    assert owner.renders[-1] == 'sent'
    assert owner.results == ['requested']
    m.poll()
    assert owner.results == ['requested']


def test_existing_marker_without_fresh_check_does_not_claim_ready(owner,monkeypatch):
    window=ui.Settings.__new__(ui.Settings)
    window.app=owner.app
    window.manager=owner.controller
    login=SimpleNamespace(snapshot=lambda:(0,None),UNAVAILABLE=3,OTHER_BUILD=2)
    window.owner=SimpleNamespace(data=owner.app.runtime.data,record=lambda:None,check=lambda:None,
                                 login=login,network=SimpleNamespace(paused=lambda:False))
    monkeypatch.setattr(ui.setup,'local_console',lambda:5900)
    owner.saved=False
    for name in ('local','service','scope','setup','switch','note'):
        node=SimpleNamespace()
        node.configure=lambda node=node,**options:node.__dict__.update(options)
        node.state=lambda *args:None
        node.pack_forget=lambda:None
        setattr(window,name,node)
    window.inspect()
    assert window.switch.text=='暂停' and '未通过' in window.scope.text
    assert '已就绪' not in window.scope.text
    (window.owner.data/ui.system.MARK).unlink()
    window.inspect()
    assert window.switch.text=='启用' and '已就绪' in window.scope.text


@pytest.mark.parametrize('which',['revoke','disable','review','pause','temporary','stop','close','cancel','delayed'])
def test_pending_reboot_cannot_outlive_session_or_explicit_consent(owner,which):
    m,runtime = owner.controller,owner.app.runtime
    live = True
    assert m.restart.request(lambda:live)
    m.poll()
    if which == 'revoke':
        live = False
    if which == 'disable':
        owner.saved = False
    if which == 'review':
        runtime.file_grants.reviewing.is_set=lambda:True
    if which == 'pause':
        m.pause()
        assert owner.paused == 1
    if which == 'temporary':
        runtime.temporary = object()
    if which == 'stop':
        runtime.office = None
    if which == 'close':
        m.close()
    if which == 'cancel':
        m.cancel()
    owner.now = 30 if which != 'delayed' else 37
    m.poll()
    assert not owner.results
    assert not m.restart.pending
    if which not in ('pause',):
        assert owner.paused == 0


def test_check_failures_hide_restart_and_cannot_leak_error_message(owner):
    m=owner.controller
    def bad():
        raise OSError('sensitive')
    m.enrollment.refresh=bad
    owner.now=5
    m.poll()
    assert not m.restart.available()
    assert all('sensitive' not in s for s in owner.status)
    assert not owner.results


def test_failed_presentation_cancels_pending_request(owner,monkeypatch):
    def bad(value):
        raise ui.tk.TclError()
    m=owner.controller
    monkeypatch.setattr(m,'render',bad)
    assert m.restart.request(lambda:True)
    m.poll()
    owner.now=30
    m.poll()
    assert not m.restart.pending and not owner.results
