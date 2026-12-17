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
        instance.legacy_handy.retire.assert_called_once_with('full')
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
        with instance.handover('full', data, 'first'):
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
        with instance.handover('full', data, 'first'):
            pytest.fail('unexpected startup')
    api.notify.assert_called_once_with('test.restore.' + instance._digest('first'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel objects')
def test_stalled_gui_does_not_act_on_requests_after_timeout(data, monkeypatch):
    monkeypatch.setattr(instance, '_OWNER_MS', 80)

    def attempt(version):
        with instance.handover('pc', data, version, legacy=False):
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
        with instance.handover(edition, data, 'test B', legacy=False) as replacement:
            assert replacement is not None
            assert reader.poll() and reader.recv() == 'quit'
            assert reader.poll() and reader.recv() == 'clean'
        with instance.handover(edition, data, 'test B', legacy=False) as reopened:
            assert reopened is not None
    finally:
        child.join(10)
        reader.close()
    assert child.exitcode == 0 and not data.exists()
