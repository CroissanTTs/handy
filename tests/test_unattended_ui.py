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
    assert window.switch.text=='启用无人值守' and '尚未启用' in window.scope.text


@pytest.mark.parametrize('kind',['legacy','pc','side','busy','viewer'])
def test_connected_desktop_can_only_open_a_dismissible_status(owner,monkeypatch,kind):
    from windows.office_server import OfficeReceiver
    import threading
    office=OfficeReceiver.__new__(OfficeReceiver)
    office._claim_lock=threading.Lock()
    office._viewer=object() if kind=='viewer' else None
    office._active=kind=='legacy'
    office._collaborators={object(): 'controller' if kind=='side' else 'display'} if kind in ('pc','side') else {}
    if kind=='busy':
        office._claim_lock.acquire()
    a,m=owner.app,owner.controller
    a.runtime.office=office
    a.working=False
    a._local_dialog=lambda *_:pytest.fail('owner interlock would block remote clicks')
    m.enrollment.refresh=lambda:pytest.fail('status must not touch configuration')
    hits=[]
    monkeypatch.setattr(m,'show_status',lambda: hits.append('read only'))
    m.open()
    assert hits==['read only'] and not a.runtime.file_grants.reviewing.is_set()
    assert not owner.results and owner.paused==0


def test_unattended_management_is_still_protected_without_a_session(owner,monkeypatch):
    a,m=owner.app,owner.controller
    a.working=False
    opened=[]
    a._local_dialog=lambda name,build:opened.append(name)
    monkeypatch.setattr(m,'show_status',lambda:pytest.fail('not a remote session'))
    m.open()
    assert opened==['signin_window']


def test_read_only_status_never_enrolls_or_reports_installation_as_enabled(owner):
    m=owner.controller
    from unittest.mock import Mock
    m.enrollment=Mock()
    m.enrollment.active.return_value=False
    m.enrollment.record.return_value=object()
    assert '需要本机检查' in m.status_text()
    (owner.app.runtime.data/ui.system.MARK).unlink()
    assert '尚未启用' in m.status_text()
    m.enrollment.active.return_value=True
    m.ready=True
    assert m.status_text()=='已启用'
    m.enrollment.active.side_effect=PermissionError('private path')
    assert '检查' in m.status_text() and 'private' not in m.status_text()
    assert not any(call[0] in ('refresh','enable','disable') for call in m.enrollment.mock_calls)


def test_summary_has_no_grab_no_settings_and_does_not_cancel_restart(owner,monkeypatch):
    from unittest.mock import Mock
    a,m=owner.app,owner.controller
    a.working=False
    a.runtime.office.desktop_in_use=True
    w=Mock()
    w.winfo_exists.return_value=True
    t=Mock()
    t.u=lambda n:n
    a.home=SimpleNamespace(theme=t)
    monkeypatch.setattr(ui.tk,'Toplevel',Mock(return_value=w))
    monkeypatch.setattr(ui.tk,'Frame',Mock())
    a._local_dialog=Mock()
    assert m.restart.request(lambda:True)
    m.open()
    m.open()
    assert t.button.call_count==1 and t.button.call_args.args[1]=='关闭'
    assert m.summary is w and not w.grab_set.called and not w.wait_window.called
    assert w.lift.called and not a._local_dialog.called and m.restart.pending
    a.runtime.office.desktop_in_use=False
    t.button.call_args.args[2]()
    assert w.destroy.called and not a._local_dialog.called and m.summary is None
    assert m.restart.pending
    m.open()
    assert not m.restart.pending and a._local_dialog.call_count==1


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
