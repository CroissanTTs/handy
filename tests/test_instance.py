"""Cooperative handover, using disposable namespaces and no user windows."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
import multiprocessing
import os
from pathlib import Path
import threading
import time
from unittest.mock import Mock, call
from uuid import uuid4

import pytest

from windows import instance


class QueueRoot:
    def __init__(self):
        self.pending = deque()

    def after(self, delay, callback):
        self.pending.append(callback)

    def tick(self):
        self.pending.popleft()()


@pytest.fixture
def data():
    return Path.cwd() / '.cache' / ('synthetic-instance-' + uuid4().hex)


def test_namespace_is_stable_and_separates_user_session_profile_and_edition(data, monkeypatch):
    monkeypatch.setattr(instance, '_user_identity', lambda: 'synthetic-user')
    key = instance._namespace('full', data)
    assert key.startswith('Local\\Handy.GUI.')
    assert data.name not in key and 'synthetic-user' not in key
    assert key == instance._namespace('full', data / 'ignored' / '..')
    assert key != instance._namespace('pc', data)
    assert key != instance._namespace('full', data / 'other')
    monkeypatch.setattr(instance, '_user_identity', lambda: 'synthetic-other')
    assert key != instance._namespace('full', data)
    assert not data.exists()


@pytest.fixture
def api(monkeypatch):
    native = Mock()
    native.wait.return_value = 0
    native.opened.return_value = nullcontext('shown')

    def handle(stack, name):
        stack.callback(native.close, name)
        return name

    native.mutex.side_effect = native.event.side_effect = handle
    monkeypatch.setattr(instance, '_Windows', lambda: native)
    monkeypatch.setattr(instance, '_namespace', lambda *_: 'test')
    monkeypatch.setattr(instance.legacy_handy, 'retire', Mock())
    return native


def test_only_gate_released_at_startup_and_quit_waits_for_normal_cleanup(api, data):
    queue, events = QueueRoot(), []
    with instance.handover('full', data, 'first') as owner:
        instance.legacy_handy.retire.assert_called_once()
        assert instance.legacy_handy.retire.call_args.args == ('full',)
        api.release.assert_called_once_with('test.gate')
        api.wait.side_effect = [None, 1, 0]
        owner.watch(queue, lambda: events.append('close'), lambda: events.append('show'))
        assert events == []
        queue.tick()
        assert events == []
        queue.tick()
        assert events == ['show']
        api.signal.assert_called_once_with('test.shown')
        queue.tick()
        assert events == ['show', 'close'] and not queue.pending
        api.release.assert_called_once_with('test.gate')
    assert api.mock_calls[-5:] == [
        call.close('test.restore.' + instance._digest('first')), call.close('test.retire'),
        call.close('test.shown'), call.release('test.owner'), call.close('test.owner'),
    ]


def test_no_callback_after_teardown_or_legacy_when_disabled(api, data):
    queue = QueueRoot()
    with instance.handover('pc', data, 'first', legacy=False) as owner:
        owner.watch(queue, pytest.fail, pytest.fail)
    queue.tick()
    assert not queue.pending
    instance.legacy_handy.retire.assert_not_called()


def test_failed_migration_frees_both_locks_without_starting_ui(api, data):
    instance.legacy_handy.retire.side_effect = OSError('退出旧版')
    with pytest.raises(OSError, match='退出旧版'):
        with instance.handover('pc', data, 'first'):
            pytest.fail('unexpected startup')
    api.release.assert_has_calls([call('test.gate'), call('test.owner')])
    api.event.assert_not_called()


@pytest.mark.parametrize('ack,expected', [(1, False), (0, True)])
def test_restore_or_resume_after_simultaneous_shutdown(api, data, ack, expected):
    api.wait.side_effect = [0, None, None, ack]
    with instance.handover('full', data, 'first', legacy=False) as owner:
        assert (owner is not None) == expected
    api.notify.assert_called_once_with('test.restore.' + instance._digest('first'))
    assert (call('test.owner') in api.release.call_args_list) == expected


@pytest.mark.parametrize('state,pattern', [('gate', '正在启动'), ('restore', '没有响应'), ('quit', '尚未退出')])
def test_timeout_does_not_start_a_second_instance(api, data, state, pattern):
    api.wait.side_effect = [None] if state == 'gate' else [0, None, None, None]
    api.notify.side_effect = lambda name: state == 'restore' or name == 'test.retire'
    with pytest.raises(OSError, match=pattern):
        with instance.handover('full', data, 'first', confirm=lambda: True):
            pytest.fail('unexpected startup')
    instance.legacy_handy.retire.assert_not_called()
    assert call('test.owner') not in api.release.call_args_list
    assert (call('test.retire') in api.notify.call_args_list) == (state == 'quit')
    if state != 'gate':
        api.withdraw.assert_called_once_with(api.notify.call_args.args[0])


def test_denied_restore_is_not_mistaken_for_a_version_change(api, data):
    api.wait.side_effect = [0, None, None]
    api.notify.side_effect = OSError('无权访问')
    with pytest.raises(OSError, match='无权访问'):
        with instance.handover('full', data, 'first', confirm=lambda: True):
            pytest.fail('unexpected startup')
    api.notify.assert_called_once_with('test.restore.' + instance._digest('first'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel objects')
def test_stalled_gui_does_not_act_on_requests_after_timeout(data, monkeypatch):
    monkeypatch.setattr(instance, '_OWNER_MS', 80)

    def attempt(version):
        with instance.handover('pc', data, version, legacy=False, confirm=lambda: True):
            pytest.fail('stalled GUI must retain ownership')

    queue = QueueRoot()
    with instance.handover('pc', data, 'A', legacy=False) as owner, ThreadPoolExecutor(1) as pool:
        owner.watch(queue, pytest.fail, pytest.fail)
        for version, reason in [('A', '没有响应'), ('B', '尚未退出')]:
            with pytest.raises(OSError, match=reason):
                pool.submit(attempt, version).result(timeout=3)
            queue.tick()
            assert queue.pending


@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel objects')
def test_abandoned_mutex_can_be_reclaimed(data):
    api = instance._Windows()
    key = instance._namespace('pc', data)
    with ExitStack() as held:
        mutex = api.mutex(held, key + '.owner')
        with ThreadPoolExecutor(1) as thread:
            assert thread.submit(api.wait, (mutex,), 0).result() == 0
        # The synthetic owner thread has exited without releasing its mutex.
        with instance.handover('pc', data, 'first', legacy=False) as recovered:
            assert recovered is not None


@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel objects')
def test_simultaneous_cold_starts_have_one_owner(data):
    start, done = threading.Barrier(5, timeout=5), threading.Barrier(5, timeout=5)

    def launch(_):
        start.wait()
        with instance.handover('full', data, 'test', legacy=False) as owner:
            if owner is not None:
                queue, shown = QueueRoot(), []
                owner.watch(queue, pytest.fail, lambda: shown.append(True))
                deadline = time.monotonic() + 4
                while len(shown) < 4 and time.monotonic() < deadline:
                    queue.tick()
                    time.sleep(.005)
                assert len(shown) == 4
            done.wait()
            return owner is not None

    with ThreadPoolExecutor(5) as pool:
        assert sum(pool.map(launch, range(5))) == 1


def _synthetic_gui(data, edition, channel):
    """A child process with only a fake main loop, no real receiver or GUI."""
    queue = QueueRoot()
    with instance.handover(edition, data, 'test A', legacy=False) as owner:
        owner.watch(queue, lambda: channel.send('quit'), lambda: channel.send('show'))
        channel.send('ready')
        deadline = time.monotonic() + 8
        while queue.pending and time.monotonic() < deadline:
            queue.tick()
            time.sleep(.005)
        assert not queue.pending
        time.sleep(.08)  # The owner must protect the asynchronous cleanup too.
        channel.send('clean')


@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel objects')
@pytest.mark.parametrize('edition', ['full', 'pc'])
def test_cross_process_restore_isolation_replacement_and_reuse(data, edition, monkeypatch):
    monkeypatch.setattr(instance, '_OWNER_MS', 3500)
    context = multiprocessing.get_context('spawn')
    reader, writer = context.Pipe(duplex=False)
    child = context.Process(target=_synthetic_gui, args=(data, edition, writer))
    child.start()
    writer.close()
    try:
        assert reader.poll(5) and reader.recv() == 'ready'
        other = 'pc' if edition == 'full' else 'full'
        for product, profile in ((other, data), (edition, data / 'different')):
            with instance.handover(product, profile, 'test B', legacy=False) as first:
                assert first is not None
        assert not reader.poll()
        for _ in range(3):
            with instance.handover(edition, data, 'test A', legacy=False) as duplicate:
                assert duplicate is None
                assert reader.poll() and reader.recv() == 'show'
        with instance.handover(edition, data, 'test B', legacy=False, confirm=lambda: True) as replacement:
            assert replacement is not None
            assert reader.poll() and reader.recv() == 'quit'
            assert reader.poll() and reader.recv() == 'clean'
        with instance.handover(edition, data, 'test B', legacy=False) as reopened:
            assert reopened is not None
    finally:
        child.join(10)
        reader.close()
    assert child.exitcode == 0 and not data.exists()


def test_first_launch_and_restore_never_request_an_exit(api, data):
    ask = Mock(return_value=True)
    with instance.handover('full', data, 'same', legacy=False, confirm=ask) as owner:
        assert owner is not None
    api.wait.side_effect = [0, None, None, 1]
    with instance.handover('full', data, 'same', legacy=False, confirm=ask) as owner:
        assert owner is None
    ask.assert_not_called()
    api.notify.assert_called_once_with('test.restore.' + instance._digest('same'))


@pytest.mark.parametrize('decision', [False, None, True])
def test_prompt_is_before_retire_and_declining_never_starts_or_signals_exit(api, data, decision):
    order = []
    def signal(name):
        if name.endswith('.retire'):
            order.append('exit')
            return True
        return False
    def ask():
        order.append('question')
        return decision
    api.notify.side_effect = signal
    api.wait.side_effect = [0, None, None, 0]
    with instance.handover('full', data, 'next', legacy=False, confirm=ask) as owner:
        assert (owner is not None) == (decision is True)
        if owner:
            order.append('start')
    assert order == (['question', 'exit', 'start'] if decision is True else ['question'])
    assert (call('test.owner') in api.release.call_args_list) == (decision is True)
    assert call('test.gate') in api.release.call_args_list
    if decision is not True:
        api.event.assert_not_called()


def test_prompt_failure_never_sends_retire_or_opens_another_gui(api, data):
    api.wait.side_effect = [0, None, None]
    api.notify.return_value = False
    with pytest.raises(OSError, match='界面'):
        with instance.handover('full', data, 'next', legacy=False, confirm=Mock(side_effect=OSError('界面'))):
            pytest.fail('must not start')
    api.notify.assert_called_once_with('test.restore.' + instance._digest('next'))
    api.event.assert_not_called()
    api.release.assert_called_once_with('test.gate')


def test_one_decision_covers_full_and_old_pc_build_in_the_default_profile(api, data, monkeypatch):
    monkeypatch.setattr(instance, '_namespace', lambda e, _: e)
    api.wait.side_effect = lambda locks, ms: None if ms == 0 else 0
    api.notify.side_effect = lambda name: name.endswith('.retire')
    ask = Mock(return_value=True)
    with instance.handover('full', data, 'next', legacy=True, confirm=ask, include_pc=True) as owner:
        assert owner is not None
        assert [a.args[0] for a in api.notify.call_args_list if a.args[0].endswith('.retire')] == [
            'full.retire', 'pc.retire']
        assert not any(o.args[0].startswith('pc.restore.') for o in api.notify.call_args_list)
        assert [a.args[0] for a in instance.legacy_handy.retire.call_args_list] == ['full','pc']
        for action in instance.legacy_handy.retire.call_args_list:
            assert action.kwargs['confirm']()
        ask.assert_called_once_with()
    assert {c.args[0] for c in api.release.call_args_list} == {'full.gate','full.owner','pc.gate','pc.owner'}


def test_cancel_independent_pc_takeover_releases_launch_locks(api, data, monkeypatch):
    monkeypatch.setattr(instance, '_namespace', lambda e, _: e)
    api.wait.side_effect = lambda locks, ms: None if locks == ('pc.owner',) else 0
    ask = Mock(return_value=False)
    with instance.handover('full', data, 'next', confirm=ask, include_pc=True) as owner:
        assert owner is None
    ask.assert_called_once_with()
    api.notify.assert_not_called()
    api.event.assert_not_called()
    assert call('full.owner') in api.release.call_args_list
    assert call('pc.owner') not in api.release.call_args_list


def test_decline_legacy_is_not_treated_as_no_old_gui(api, data):
    def candidate(edition, *, confirm):
        return 1 if confirm() else None
    instance.legacy_handy.retire.side_effect = candidate
    with instance.handover('full', data, 'next', confirm=lambda: False) as owner:
        assert owner is None
    api.event.assert_not_called()


@pytest.mark.parametrize('frozen,legacy,default', [(True, True, True), (True, False, False), (False, True, True)])
def test_launch_routes_source_and_package_to_the_same_gate(monkeypatch, data, frozen, legacy, default):
    import sys
    if os.name != 'nt':
        pytest.skip('Windows GUI launch')
    monkeypatch.setattr(sys, 'frozen', frozen, raising=False)
    monkeypatch.setattr(sys, 'executable', str(data/'Handy.exe'))
    gate = Mock(return_value=nullcontext(None))
    ask = Mock(return_value=False)
    monkeypatch.setattr(instance, 'handover', gate)
    monkeypatch.setattr(instance, 'confirm_switch', ask)
    start = Mock()
    instance.launch('full', data, 'new', start, legacy=legacy)
    assert gate.call_args.kwargs['include_pc'] is default
    assert gate.call_args.kwargs['confirm']() is False
    ask.assert_called_once_with(data, 'new')
    start.assert_not_called()


def test_failed_shutdown_can_retry_without_a_second_start(api, data):
    from types import SimpleNamespace
    root = QueueRoot()
    root.deiconify, root.lift = Mock(), Mock()
    app = SimpleNamespace(closing=False, closed=False, close=Mock())
    with instance.handover('full', data, 'current', legacy=False) as owner:
        instance.watch(owner, root, app)
        api.wait.side_effect = [0, 1, 0]
        root.tick()
        # Mirror Companion.pump restoring the old tray after cleanup failed.
        app.closing = False
        root.tick()
        root.lift.assert_called_once()
        root.tick()
        assert app.close.call_count == 2


@pytest.mark.skipif(os.name != 'nt', reason='real Windows events, disposable namespaces')
def test_other_build_survives_cancel_then_hands_off_after_consent(data):
    ctx = multiprocessing.get_context('spawn')
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_synthetic_gui, args=(data, 'pc', writer))
    child.start()
    writer.close()
    try:
        assert reader.poll(5) and reader.recv() == 'ready'
        for answer in [False, True]:
            ask = Mock(return_value=answer)
            with instance.handover('full', data, 'next', legacy=False, include_pc=True, confirm=ask) as owner:
                ask.assert_called_once()
                assert (owner is not None) == answer
                if not answer:
                    assert not reader.poll(.1) and child.is_alive()
                else:
                    assert reader.poll(2) and reader.recv() == 'quit'
                    assert reader.poll(2) and reader.recv() == 'clean'
    finally:
        child.join(10)
        reader.close()
    assert child.exitcode == 0
