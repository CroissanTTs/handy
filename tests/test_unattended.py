"""Remote restart requests are exercised only with an in-memory OS substitute."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import approved, wait_for
from windows.pc_desktop import Desktop, configuration
from windows.unattended import Restart, LOGIN, RESTART, restart_message, reboot_windows


def gate():
    sent, state = [], SimpleNamespace(enabled=True, live=True, now=0)
    control = Restart(lambda: state.enabled, lambda: sent.append(1), clock=lambda: state.now)
    return control, state, sent


@pytest.mark.parametrize('value', [
    None, {}, [], {'type': 'restart'}, {'type': 'restart', 'action': 'shutdown'},
    {'type': 'restart', 'action': 'request', 'delay': 0},
    {'type': 'restart', 'action': 'request', 'command': 'anything'},
    {'type': 'restart', 'action': 1}, {'type': 'restart', 'action': 'request\n'},
])
def test_restart_has_no_remote_arguments(value):
    assert not restart_message(value)
    assert restart_message({'type': 'restart', 'action': 'request'})


def test_one_countdown_and_fresh_authorization():
    c, s, sent = gate()
    s.enabled = False
    assert not c.request(lambda: True)
    s.enabled = True
    assert c.request(lambda: s.live)
    assert not c.request(lambda: True)
    # The timer only starts once the user can see the window.
    s.now = 4
    assert c.tick() == 30
    s.now = 33.1
    assert c.tick() == 1 and not sent
    s.now = 34
    assert c.tick() == 'sent' and sent == [1]
    assert c.tick() is None
    assert not c.request(lambda: True)  # No queued repeat while the OS is busy.


@pytest.mark.parametrize('how', ['revoke', 'off', 'cancel', 'stalled', 'late', 'exception'])
def test_no_unattended_restart_after_authorization_or_prompt_lost(how):
    c, s, sent = gate()

    def live():
        if s.now and how == 'exception':
            raise PermissionError()
        return s.live

    assert c.request(live)
    if how != 'late':
        assert c.tick() == 30
    if how == 'revoke':
        s.live = False
    if how == 'off':
        s.enabled = False
    if how == 'cancel':
        c.cancel()
    s.now = 150 if how == 'stalled' else 30
    assert c.tick() in ('cancelled', None)
    assert not sent and not c.pending


def test_countdown_abort_is_atomic_and_never_abort_someone_elses_shutdown():
    c, s, sent = gate()
    with ThreadPoolExecutor(10) as pool:
        assert sum(pool.map(lambda _: c.request(lambda: True), range(60))) == 1
    assert c.tick() == 30
    c.cancel()
    assert c.tick() is None
    assert c.request(lambda: True) and not sent


def test_reboot_fixed_local_exe_nonforcing(monkeypatch):
    calls = []
    reboot_windows(system_folder=r'C:\Windows\System32', run=lambda args, **opts: calls.append((args, opts)))
    assert len(calls) == 1
    args, opts = calls[0]
    assert args == [r'C:\Windows\System32\shutdown.exe', '/r', '/t', '0']
    assert not opts.get('shell') and opts.get('check')


def test_os_failure_is_terminal_for_this_request():
    active = Restart(lambda: True, lambda: (_ for _ in ()).throw(OSError()), clock=lambda: now[0])
    now = [2]
    assert active.request(lambda: True)
    assert active.tick() == 30
    now[0] += 30
    assert active.tick() == 'failed' and active.tick() is None


@pytest.mark.parametrize("split", [True, False])
@pytest.mark.parametrize("kind", ['request', 'off', 'withdraw', 'cancel'])
def test_remote_restart_belongs_to_current_authorized_tls_session(service, split, kind):
    host, _, _, _, inputs, *_ = service
    setup_display(host)
    c, s, sent = gate()
    s.enabled = kind != 'off'
    host.restart = c
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True, split=split)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.receiver.supports(RESTART) == (kind != 'off')
            assert not desk.receiver.supports(LOGIN)
            if kind == 'off':
                return
            wait_for(lambda: host._release_desktop and host._release_desktop.view.first_ack)
            wait_for(lambda: desk.can_restart(desk.input_generation))
            assert desk.request_restart(desk.input_generation, lambda: True)
            wait_for(lambda: c.pending)
            assert not desk.request_restart(desk.input_generation, lambda: True)
            assert c.tick() == 30
            assert all(e['type'] != 'restart' for sink in inputs for e in sink.events)
            if kind == 'cancel':
                c.cancel()
                assert not host._release_desktop.view.restart_request()
                assert not c.pending and not sent
                return
            if kind == 'withdraw':
                host.pc_pairs.revoke()
            s.now = 30
            assert c.tick() == ('sent' if kind == 'request' else 'cancelled')
            assert len(sent) == (kind == 'request')
        finally:
            desk.cancel()
            task.exception(timeout=5)


def test_viewer_without_requested_input_never_gets_power(service):
    host = service[0]
    setup_display(host)
    host.restart, _, _ = gate()
    peer = approved(service)
    with peer.connect('adaptive-v3', split=True) as channel:
        channel.send(dict(configuration(), input=False))
        features = channel.receive('ready')['capabilities']
        assert 'input' not in features and RESTART not in features


@pytest.mark.parametrize('change',['stale','reconfigure','closed','blocked','revoked','ok'])
def test_split_input_before_first_ack_is_one_shot_and_bound_to_display(monkeypatch,change):
    from windows import office_server
    ctrl,s,sent = gate()
    monkeypatch.setattr(office_server,'time',SimpleNamespace(monotonic=lambda:s.now))
    false = SimpleNamespace(is_set=lambda:False)
    true = SimpleNamespace(is_set=lambda:True)
    owner = object()
    host = SimpleNamespace(restart=ctrl,_viewer=owner,_stopping=False,_release_transfers=0,
        reviewing_files=lambda:False,pc_pairs=SimpleNamespace(temporary_guest=False,has_visit=lambda:False))
    def check(refresh):
        if not s.live:
            raise PermissionError()
    view = SimpleNamespace(pc_lease=SimpleNamespace(access=SimpleNamespace(view=True,control=True),check=check),
        first_packet=True,first_ack=False,pause=None,pc_ready={},generation=2,selected_visit_name=None,
        split_control=True,split=SimpleNamespace(bound=true,finished=false,blocked=False),
        worker=SimpleNamespace(closed=false,failed=false,retired=false),config={'display':True})
    office_server.OfficeReceiver._offer_restart(host,view,b'',false,owner)
    assert view.pc_ready['capabilities']==[RESTART]
    assert not view.restart_request() and not ctrl.pending
    if change=='stale':
        s.now=1.01
    elif change=='reconfigure':
        view.generation+=1
    elif change=='closed':
        view.worker.closed=true
    elif change=='blocked':
        view.split.blocked=True
    elif change=='revoked':
        s.live=False
    view.first_ack=True
    view.restart_on_ack()
    assert ctrl.pending==(change=='ok')
    ctrl.cancel()
    assert not view.restart_request() and not ctrl.pending and not sent
