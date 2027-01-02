"""State-machine tests. Neither end uses a system clipboard or wall-clock ordering."""
import uuid
from unittest.mock import Mock

import pytest

from windows import pc_sync
from windows.mobile_clipboard import ConflictError


class Memory:
    def __init__(self, text):
        self.value, self.number = text, 17
        self.reads, self.writes = [], []
        self.owned = None
        self.before_read = self.before_write = lambda: None
        self.live = True

    def check(self):
        if not self.live:
            raise PermissionError()

    def sequence(self):
        return self.number

    def is_written(self, number):
        return self.owned == number

    def copy(self, text):
        self.number += 3
        self.value = text
        return self.number

    def guard(self, expected, authorize):
        authorize()
        if expected != self.number:
            raise ConflictError()

    def read(self, expected, *, authorize):
        self.guard(expected, authorize)
        self.reads.append(expected)
        self.before_read()
        self.guard(expected, authorize)
        return self.value

    def write(self, text, expected, *, authorize):
        self.guard(expected, authorize)
        self.before_write()
        self.guard(expected, authorize)
        self.owned = self.copy(text)
        self.writes.append(text)
        return self.owned


class Pair:
    def __init__(self):
        self.now = 1.
        self.local, self.remote = Memory('旧控制端'), Memory('旧被控端')
        self.host = pc_sync.Host(self.remote, self.remote.check, clock=self.clock)
        self.ready = self.host.ready()
        self.client = pc_sync.Controller(self.local, self.local.check, self.ready, clock=self.clock)

    def clock(self):
        return self.now

    def settle(self, side):
        assert not side.poll()
        self.now += .12
        return side.poll()

    def change(self, text):
        self.remote.copy(text)
        notice, = self.settle(self.host)
        self.client.receive(notice)
        return notice

    def put(self, text):
        self.local.copy(text)
        request = self.settle(self.client)
        assert request['text'] == text
        return request

    def exchange(self, request):
        replies = self.host.put(request)
        for reply in replies:
            self.client.receive(reply)
        return replies


def uid():
    return str(uuid.uuid4())


@pytest.mark.parametrize('reverse', [False, True])
def test_ready_never_reads_old_data_and_each_new_copy_writes_once(reverse):
    p = Pair()
    assert set(p.ready) == {'type', 'rev'} and p.ready['type'] == 'sync_ready'
    assert str(uuid.UUID(p.ready['rev'])) == p.ready['rev'].lower()
    assert p.client.paste()  # A native key only.
    for _ in range(8):
        p.now += 45
        assert not p.host.poll() and not p.client.poll()
    assert not p.local.reads and not p.remote.reads
    a, b = ('甲 \r\n🙂', '乙') if not reverse else ('乙', '甲 \r\n🙂')
    first = p.change if reverse else lambda value: p.exchange(p.put(value))
    second = (lambda value: p.exchange(p.put(value))) if reverse else p.change
    first(a)
    assert p.remote.value == p.local.value == a
    assert p.client.paste() and p.client.paste()
    assert not p.host.poll() and not p.client.poll()
    second(b)  # Menu copy. Neither side requested a keyboard shortcut.
    assert p.remote.value == p.local.value == b
    assert p.client.paste() and p.client.take_paste() is None
    first(a)
    first(a)  # Identical bytes with a new operating system revision.
    assert (p.local.writes if reverse else p.remote.writes) == [a, a, a]
    assert (p.remote.writes if reverse else p.local.writes) == [b]
    assert not p.client.poll() and not p.host.poll()
    for side in (p.host, p.client):
        assert a not in repr(vars(side)) and b not in repr(vars(side))


@pytest.mark.parametrize('when', ['press', 'twice', 'cancel', 'newer', 'no_press', 'error'])
def test_remote_menu_copy_paste_during_local_publication(when):
    """The UI may see the new counter before write() can return it to the worker."""
    p = Pair()
    write = p.local.copy

    def publishing(value):
        number = write(value)
        if when != 'no_press':
            assert not p.client.paste()
            if when == 'twice':
                assert not p.client.paste()
            if when == 'cancel':
                p.client.cancel_paste()
            if when == 'newer':
                write('另一次本机复制')
            if when == 'error':
                raise OSError()
        return number

    p.local.copy = publishing
    notice = p.change('远端菜单复制')
    assert p.client.rev == notice['rev']
    if when in ('press', 'twice'):
        assert p.client.take_paste() == p.local.number
        assert not p.client.refused.is_set()
    assert p.client.take_paste() is None
    assert not p.remote.writes and not p.local.reads


def test_new_host_change_must_not_transfer_a_pending_local_press():
    p = Pair()
    p.local.copy('本机复制')
    assert not p.client.paste()
    p.change('目标刚刚复制')
    assert p.client.take_paste() is None and p.client.refused.is_set()
    assert not p.local.writes and not p.remote.writes
    assert p.client.paste()  # Only another deliberate key may paste at the host.


def test_host_announcement_retires_prior_paste_before_slow_native_write():
    p = Pair()
    request = p.put('控制端')
    assert not p.client.paste()
    p.exchange(request)  # The matching receipt has arrived, but V is still queued.
    prior = p.client.rev

    def during_import():
        assert p.client.take_paste() is None
        assert p.client.rev != prior

    p.local.before_write = during_import
    p.change('目标应用复制')
    assert p.client.take_paste() is None and p.client.paste()


def test_press_never_samples_an_unfinished_import_counter():
    p = Pair()

    def during_import():
        read = p.local.sequence
        p.local.sequence = Mock(side_effect=AssertionError('unstable counter'))
        try:
            assert not p.client.paste()
        finally:
            p.local.sequence = read

    p.local.before_write = during_import
    p.change('当前目标')
    assert p.client.take_paste() == p.local.number
    assert p.client.take_paste() is None


def test_debounce_observes_only_counters_until_stable():
    p = Pair()
    for text in ('第', '第一', '第一行'):
        p.local.copy(text)
        p.remote.copy('变更')
        assert not p.client.poll() and not p.host.poll()
        p.now += .005
    assert p.local.reads == p.remote.reads == []
    p.now += .1
    assert p.client.poll()['text'] == '第一行'
    assert p.host.poll()[0]['text'] == '变更'
    assert p.local.reads == [p.local.number] and p.remote.reads == [p.remote.number]


@pytest.mark.parametrize('at', ['before_poll', 'debouncing', 'in_flight'])
def test_explicit_paste_waits_for_exactly_one_matching_receipt(at):
    p = Pair()
    n = p.local.copy('本次文字')
    if at == 'before_poll':
        assert not p.client.paste()
    assert not p.client.poll()
    if at == 'debouncing':
        assert not p.client.paste()
    p.now += .1
    request = p.client.poll()
    if at == 'in_flight':
        assert not p.client.paste()
    assert not p.client.paste() and p.client.take_paste() is None
    reply, = p.host.put(request)
    assert not p.client.poll() and p.client.take_paste() is None
    p.client.receive(dict(reply, id=reply['id'].upper(), rev=reply['rev'].upper()))
    assert p.client.take_paste() == n and p.client.take_paste() is None
    assert p.client.paste() and p.remote.writes == ['本次文字']


def test_one_in_flight_coalesces_latest_and_forgets_obsolete_paste():
    p = Pair()
    old = p.put('旧')
    assert not p.client.paste()
    p.local.copy('中间')
    assert not p.client.poll()
    p.local.copy('最新')
    assert not p.client.poll()
    p.now += .5
    assert not p.client.poll() and len(p.local.reads) == 1
    p.exchange(old)
    assert p.client.take_paste() is None
    current = p.client.poll()
    assert current['text'] == '最新'
    assert current['base'].lower() == p.host.rev.lower()
    p.exchange(current)
    assert p.remote.writes == ['旧', '最新'] and p.client.take_paste() is None


@pytest.mark.parametrize('race', ['before_debounce', 'during_debounce', 'before_write', 'within_write'])
def test_simultaneous_updates_never_replace_either_new_copy_or_retry(race):
    p = Pair()
    if race in ('before_debounce', 'during_debounce'):
        p.local.copy('本地保留')
        if race == 'during_debounce':
            assert not p.client.poll()
        p.change('远端保留')
    else:
        request = p.put('本地保留')
        assert not p.client.paste()
        if race == 'before_write':
            p.remote.copy('远端保留')
        else:
            p.remote.before_write = lambda: p.remote.copy('远端保留')
        change, reply = p.exchange(request)
        assert change['type'] == 'sync_change' and change['rev'] == reply['rev']
        assert reply['result'] == 'conflict'
    assert p.local.value == '本地保留' and p.remote.value == '远端保留'
    for _ in range(5):
        p.now += 1
        assert not p.client.poll() and not p.host.poll()
    assert p.client.take_paste() is None and not p.remote.writes and not p.local.writes


def test_local_owner_changes_while_importing_a_host_update():
    p = Pair()
    p.local.before_write = lambda: p.local.copy('最新本地')
    p.change('最新远端')
    assert p.local.value == '最新本地' and not p.local.writes
    assert not p.settle(p.client) and not p.remote.writes


@pytest.mark.parametrize('case', ['failed', 'timeout', 'revoked', 'wrong', 'other_session', 'after_receipt'])
def test_late_or_unconfirmed_receipts_have_no_keyboard_effect(case):
    p = Pair()
    request = p.put('甲')
    assert not p.client.paste()
    if case == 'failed':
        p.remote.before_write = Mock(side_effect=OSError())
        response, = p.exchange(request)
        assert response['result'] == 'failed' and not p.client.poll()
    elif case == 'after_receipt':
        p.exchange(request)
        p.local.copy('乙')
    else:
        receipt, = p.host.put(request)
        if case == 'timeout':
            p.now += 10
        if case == 'revoked':
            p.local.live = False
        if case == 'wrong':
            receipt['id'] = uid()
        if case == 'other_session':
            p.client = Pair().client
        with pytest.raises((ValueError, PermissionError, TimeoutError)):
            p.client.receive(receipt)
    assert p.client.take_paste() is None


@pytest.mark.parametrize('text', [None, '', 'a\0b', '😀'*4097, '\n'*16384, '\ud800', ['file']],
                         ids=['none', 'empty', 'nul', 'over-utf8', 'over-json', 'surrogate', 'files'])
def test_non_shareable_items_only_invalidate_never_fall_back(text):
    p = Pair()
    p.local.copy(text)
    assert not p.client.paste() and not p.settle(p.client)
    change = p.change(text)
    assert set(change) == {'type', 'rev'} and change['rev'] != p.ready['rev']
    assert p.client.take_paste() is None and not p.local.writes and not p.remote.writes


def test_other_handy_writes_are_not_read_or_forwarded():
    p = Pair()
    p.local.owned = p.local.copy('手动从另一台电脑取回')
    p.remote.owned = p.remote.copy('手动写入')
    assert not p.settle(p.client)
    note, = p.settle(p.host)
    assert 'text' not in note and not p.local.reads and not p.remote.reads


@pytest.mark.parametrize('bad', [None, [], {}, 3, '1', 'x'*36, uuid.uuid4().hex, '{'+uid()+'}', uid()+'\n'])
@pytest.mark.parametrize('field', ['rev', 'id', 'base'])
def test_strict_identifiers_and_envelopes(bad, field):
    p = Pair()
    with pytest.raises(ValueError):
        if field == 'rev':
            p.client.receive(dict(type='sync_change', rev=bad, text='坏'))
        else:
            packet = dict(type='sync_put', id=uid(), base=p.host.rev, text='坏')
            packet[field] = bad
            p.host.put(packet)
    assert not p.local.writes and not p.remote.writes


@pytest.mark.parametrize('bad', [None, [], {}, True, '', 'a\0b', '😀'*4097, '\n'*16384],
                         ids=['none', 'list', 'object', 'bool', 'empty', 'nul', 'over-utf8', 'over-json'])
def test_both_ends_reject_malformed_or_oversized_text(bad):
    p = Pair()
    with pytest.raises(ValueError):
        p.host.put(dict(type='sync_put', id=uid(), base=p.host.rev, text=bad))
    with pytest.raises(ValueError):
        p.client.receive(dict(type='sync_change', rev=uid(), text=bad))
    assert not p.local.writes and not p.remote.writes


def test_strict_messages_and_success_revisions():
    p = Pair()
    sent = p.put('😀'*4096)
    for invalid in (dict(sent, extra=1), dict(sent, type='text'), {}, [], None):
        with pytest.raises(ValueError):
            p.host.put(invalid)
    with pytest.raises(ValueError):
        pc_sync.Controller(p.local, p.local.check, dict(p.ready, text='旧'))
    assert not p.remote.writes
    receipt, = p.host.put(dict(sent, base=sent['base'].upper()))
    for invalid in (dict(receipt, extra=1), dict(receipt, result=True), dict(receipt, rev=sent['base']),
                    dict(receipt, result='unknown'), {}, [], None):
        with pytest.raises(ValueError):
            p.client.receive(invalid)
    assert p.client.take_paste() is None


def test_revocation_while_publishing_does_not_masquerade_as_a_write_error():
    p = Pair()
    def revoke():
        p.remote.live = False
    p.remote.before_write = revoke
    with pytest.raises(PermissionError):
        p.host.put(p.put('甲'))
    assert not p.remote.writes


@pytest.mark.parametrize('result', ['failed', 'conflict'])
def test_old_negative_receipt_does_not_discard_a_newer_copy_or_its_explicit_paste(result):
    p = Pair()
    old = p.put('第一次')
    assert not p.client.paste()
    if result == 'conflict':
        p.change('主机更新')
    number = p.local.copy('新的独立复制')
    assert not p.client.paste()
    assert not p.client.poll()
    p.client.receive(dict(type='sync_result', id=old['id'], rev=p.host.rev, result=result))
    assert p.client.take_paste() is None
    p.now += .2
    next_put = p.client.poll()
    assert next_put and next_put['id'] != old['id'] and next_put['text'] == '新的独立复制'
    p.exchange(next_put)
    assert p.remote.writes == ['新的独立复制']
    assert p.client.take_paste() == number and p.client.take_paste() is None


@pytest.mark.parametrize('change', ['explicit', 'cancel', 'host', 'again', 'imported', 'failed', 'unsupported'])
def test_only_explicit_return_paste_can_consume_a_background_copy(change):
    p = Pair()
    active = p.local.sequence()
    queued = p.local.copy(None if change == 'unsupported' else '  本机复制\n😀')
    if change == 'imported':
        p.local.owned = queued
    p.client = pc_sync.Controller(p.local, p.local.check, p.ready, clock=p.clock, last_active=active)
    assert not p.settle(p.client) and not p.local.reads
    if change == 'imported':
        assert p.client.paste() and not p.client.poll() and not p.local.reads
        return
    if change == 'host':
        p.change('目标刚复制')
        assert p.client.paste() and not p.client.poll() and not p.local.reads
        assert p.local.value == '目标刚复制'
        return
    assert not p.client.paste() and not p.local.reads
    if change == 'cancel':
        p.client.cancel_paste()
        assert not p.client.poll() and not p.local.reads
        assert not p.client.paste()
    if change == 'again':
        p.local.copy('返回后再复制')
        action = p.settle(p.client)
        assert action['text'] == '返回后再复制'
        p.exchange(action)
        assert p.client.take_paste() is None and queued not in p.local.reads
        return
    action = p.client.poll()
    if change == 'unsupported':
        assert not action
    else:
        assert action['text'] == p.local.value and action['base'] == p.host.rev
        if change == 'failed':
            failed, = p.host.put(action, writable=False)
            p.client.receive(failed)
        else:
            p.exchange(action)
    assert p.local.reads == [queued]
    if change in ('failed', 'unsupported'):
        assert not p.client.paste() and not p.client.poll() and not p.remote.writes
        assert p.client.take_paste() is None
        assert p.client.refused.is_set()
        p.change('可用')
    else:
        assert p.client.take_paste() == queued and p.client.take_paste() is None
        assert p.remote.writes == ['  本机复制\n😀']
    assert p.client.paste() and not p.client.poll() and p.local.reads == [queued]


@pytest.mark.parametrize('failure', ['failed', 'conflict'])
def test_negative_receipt_needs_the_announced_host_revision(failure):
    p = Pair()
    pending = p.put('A')
    with pytest.raises(ValueError):
        p.client.receive(dict(type='sync_result', id=pending['id'], rev=uid(), result=failure))
    assert p.client.rev == p.ready['rev'] and not p.remote.writes


@pytest.mark.parametrize('race', ['none', 'before_notice', 'inside_write', 'revoked', 'new_session'])
def test_mobile_revision_feasibility_without_joining_the_desktop_text_stream(race):
    """A-070 model only. No new codec, hotkeys, network or native board access."""
    p = Pair()
    # A normal PC subscriber would read and export the new text.
    p.remote.copy('普通电脑同步')
    change, = p.settle(p.host)
    assert change['text'] == '普通电脑同步' and len(p.remote.reads) == 1

    class RevisionProbe(pc_sync.Host):
        def _read(self, number):
            return None  # Decide before any attempt to open or classify the clipboard.

    board = Memory('初始内容')
    board.read = Mock(side_effect=AssertionError('No native read permitted'))
    probe = RevisionProbe(board, board.check, clock=p.clock)
    initial = probe.ready()
    assert set(initial) == {'type', 'rev'} and not probe.poll()
    board.copy('菜单复制')
    notice, = p.settle(probe)
    assert set(notice) == {'type', 'rev'} and notice['rev'] != initial['rev']
    update = dict(type='sync_put', id=uid(), base=notice['rev'], text='手机新复制')
    if race == 'before_notice':
        board.copy('较新的菜单复制')
    elif race == 'inside_write':
        board.before_write = lambda: board.copy('较新的菜单复制')
    elif race == 'revoked':
        board.live = False
        with pytest.raises(PermissionError):
            probe.put(update)
        with pytest.raises(PermissionError):
            probe.poll()
        assert not board.writes
        board.read.assert_not_called()
        return
    elif race == 'new_session':
        probe = RevisionProbe(board, board.check, clock=p.clock)
        assert probe.ready()['rev'] != notice['rev']
    *changes, receipt = probe.put(update)
    assert receipt['id'] == update['id']
    assert set(receipt) == {'type', 'id', 'rev', 'result'}
    if race == 'none':
        assert receipt['result'] == 'ok' and not changes
        assert receipt['rev'] != update['base'] and board.writes == [update['text']]
        assert not p.settle(probe)  # No same-session echo.
        board.copy(update['text'])
        again, = p.settle(probe)
        assert set(again) == {'type', 'rev'} and again['rev'] != receipt['rev']
    else:
        assert receipt['result'] == 'conflict' and not board.writes
        if race == 'new_session':
            assert not changes
        else:
            assert changes == [dict(type='sync_change', rev=receipt['rev'])]
            assert board.value == '较新的菜单复制'
    board.read.assert_not_called()
