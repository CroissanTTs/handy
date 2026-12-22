"""Isolated PC clipboard channel. Loopback fixtures inject the board explicitly."""
from contextlib import closing, contextmanager
import json
import struct
import threading

import pytest

from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import setup, configured
from tests.test_pc_input_clipboard import FULL
from tests.test_pc_permissions import scoped, change
from tests.test_pc_remote import wait_for
from tests.test_pc_split_host import connect, display
from tests.test_pc_sync import Memory, uid
from windows import pc_pairing, pc_share


SYNC = 'clipboard-sync-v1'


def host_board(host):
    setup(host)
    host._sync_board = Memory('启动前')
    host._input_clipboard_enabled = True
    host._desktop_available = lambda: True
    return host._sync_board


def open_sync(service, peer, session, **kw):
    return closing(connect(service, peer, session=session, request_codec=SYNC, **kw)[0])


@contextmanager
def active(service):
    host = service[0]
    board = host_board(host)
    peer = scoped(service, FULL)
    screen, session, caps = display(service, peer)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as inputs:
        until(inputs, 'input_ready')
        assert {SYNC, 'input-v1', 'clipboard-v1', 'clipboard-input-v1'} <= caps
        yield host, board, peer, session, screen, inputs


def put(ready, text='  测试👋\t\r\n'):
    return dict(type='sync_put', id=uid(), base=ready['rev'], text=text)


def check_input(service, inputs):
    for down in (True, False):
        send(inputs, dict(type='key', code=68, down=down))
    wait_for(lambda: any(event.get('code') == 68 and not event['down'] for event in service[4][0].events))


@pytest.mark.parametrize('case', ['no-device', 'view', 'no-clipboard', 'test-receiver', 'no-input'])
def test_only_regular_authorized_split_display_advertises(service, case):
    host = service[0]
    board = host_board(host)
    assert not pc_share.ViewReceiver.allow_input_clipboard and not pc_share.OneSessionReceiver.allow_input_clipboard
    if case == 'no-device':
        host._sync_board = None
    if case == 'test-receiver':
        host.allow_input_clipboard = False
    grant = (pc_pairing.Access(control=True, files=True) if case == 'no-clipboard' else
             pc_pairing.Access() if case == 'view' else FULL)
    peer = scoped(service, grant)
    screen, session, features = display(service, peer, control=case != 'no-input')
    with closing(screen):
        assert SYNC not in features
        with open_sync(service, peer, session) as rejected:
            assert until(rejected, 'error')['code'] < 0
        assert not board.reads and not board.writes


def test_no_sync_before_first_render_and_input_binding(service):
    host = service[0]
    board = host_board(host)
    peer = scoped(service, FULL)
    screen, session = connect(service, peer)
    with closing(screen):
        send(screen, configured(role='display', display=True, input=True))
        assert SYNC in until(screen, 'ready')['capabilities']
        until(screen, 'state')
        kind, raw = receive(screen)
        assert kind in (b'F', b'V')
        with open_sync(service, peer, session) as rejected:
            assert until(rejected, 'error')['code'] < 0
        with closing(connect(service, peer, session=session)[0]) as side:
            until(side, 'input_ready')
            with open_sync(service, peer, session) as rejected:
                assert until(rejected, 'error')['code'] < 0
            assert not board.reads and not board.writes
            send(screen, dict(type='ack', sequence=struct.unpack_from('!I', raw, 2)[0]))
            with open_sync(service, peer, session) as good:
                assert set(until(good, 'sync_ready')) == {'type', 'rev'}


def test_isolated_stream_requires_current_session_and_one_owner(service):
    with active(service) as (host, board, peer, session, screen, inputs):
        for token, kwargs in [('b'*43, {}), (session, dict(negotiate=False)), (session, dict(tiles=True))]:
            with open_sync(service, peer, token, **kwargs) as denied:
                assert until(denied, 'error')['code'] < 0
        with open_sync(service, peer, session) as good:
            first = until(good, 'sync_ready')
            assert set(first) == {'type', 'rev'} and not board.reads and not board.writes
            with open_sync(service, peer, session) as duplicate:
                assert until(duplicate, 'error')['code'] < 0
            item = put(first)
            send(good, item)
            result = until(good, 'sync_result')
            assert result == dict(type='sync_result', id=item['id'], rev=result['rev'], result='ok')
            assert result['rev'] != first['rev'] and board.writes == [item['text']]
            send(good, item)  # An obsolete base cannot perform the same write twice.
            assert until(good, 'sync_result')['result'] == 'conflict'
            assert board.writes == [item['text']] and not board.reads
            board.copy('菜单复制')
            next_change = until(good, 'sync_change')
            assert next_change['text'] == '菜单复制' and next_change['rev'] != result['rev']
            board.copy(None)
            assert set(until(good, 'sync_change')) == {'type', 'rev'}
            assert not service[4][0].events
        wait_for(lambda: host._split_sessions[session].clipboard_sync is None)
        with open_sync(service, peer, session) as fresh:
            assert until(fresh, 'sync_ready')['rev'] != first['rev']
        check_input(service, inputs)


@pytest.mark.parametrize('case', ['wrong', 'oversized', 'extra-field', 'duplicate-field', 'truncated', 'wrong-kind'])
def test_sync_fault_does_not_end_primary_desktop(service, case):
    with active(service) as (host, board, peer, session, screen, inputs):
        with open_sync(service, peer, session) as link:
            req = put(until(link, 'sync_ready'))
            if case == 'extra-field':
                req['extra'] = 1
            if case == 'wrong':
                req['type'] = 'clipboard_write'
            raw = json.dumps(req).encode()
            if case == 'oversized':
                raw += b' ' * (32769 - len(raw))
            if case == 'duplicate-field':
                raw = b'{"text":"other",' + raw[1:]
            if case == 'truncated':
                raw = raw[:-2]
            kind = b'H' if case == 'wrong-kind' else b'J'
            link.sendall(struct.pack('!I', len(raw) + 1) + kind + raw)
            assert until(link, 'error')['code'] < 0
        assert not board.reads and not board.writes
        check_input(service, inputs)


def test_sync_is_not_allowed_to_upgrade_a_selected_or_temporary_invitation():
    key = pc_pairing.Ed25519PrivateKey.generate()
    for name in pc_pairing.SELECTED_VISIT_NAMES:
        with pytest.raises(ValueError):
            pc_pairing.challenge('a'*64, 'b'*43, SYNC, name, session='c'*43, allow_selected=True)
    for session in (None, '', 'b'*43):
        with pytest.raises(ValueError):
            pc_pairing.proof(key, 'a'*64, 'b'*43, SYNC, session=session)


@pytest.mark.parametrize('reason', ['generation', 'revoked', 'locked', 'disconnected'])
def test_while_native_write_is_waiting_recheck_authorization(service, reason):
    with active(service) as (host, board, peer, session, screen, inputs):
        started, release = threading.Event(), threading.Event()
        def stall():
            started.set()
            assert release.wait(3)
        board.before_write = stall
        split = host._split_sessions[session]
        with open_sync(service, peer, session) as link:
            try:
                send(link, put(until(link, 'sync_ready')))
                assert started.wait(2)
                check_input(service, inputs)
                if reason == 'generation':
                    split.worker.invalidate_input()
                elif reason == 'revoked':
                    change(service, pc_pairing.Access())
                elif reason == 'locked':
                    host._desktop_available = lambda: False
                else:
                    link.close()
                    wait_for(lambda: split.clipboard_sync is None or split.clipboard_sync.reader.at_eof())
            finally:
                release.set()
            wait_for(lambda: split.clipboard_sync is None and host._pc_clipboard_owner is None)
            assert board.writes == []


def test_manual_transfer_and_sync_are_exclusive_only_for_actual_work(service):
    with active(service) as (host, board, peer, session, screen, inputs):
        with open_sync(service, peer, session) as link:
            ready = until(link, 'sync_ready')
            assert host._pc_clipboard_owner is None
            with closing(connect(service, peer, negotiate=False, request_codec='clipboard-v1')[0]) as explicit:
                until(explicit, 'clipboard')
                send(link, put(ready))
                assert until(link, 'sync_result')['result'] == 'failed'
                assert not board.writes
            wait_for(lambda: host._pc_clipboard_owner is None)
            board.copy('新内容')
            assert until(link, 'sync_change')['text'] == '新内容'


def test_slow_workspace_check_does_not_block_input_or_frame_reader(service):
    with active(service) as (host, board, peer, session, screen, inputs):
        with open_sync(service, peer, session) as link:
            until(link, 'sync_ready')
            started, release = threading.Event(), threading.Event()
            first = [True]

            def slow_check():
                if first[0]:
                    first[0] = False
                    started.set()
                    release.wait(2)
                return True

            host._desktop_available = slow_check
            try:
                assert started.wait(1)
                tick = threading.Event()
                host._loop.call_soon_threadsafe(tick.set)
                assert tick.wait(.5), 'A local session check blocked all other TLS channels'
                check_input(service, inputs)
            finally:
                release.set()
                host._desktop_available = lambda: True
            assert not board.reads and not board.writes


def test_legacy_writes_register_the_revision_before_unlock(monkeypatch):
    from tests.test_pc_clipboard_styled import MESSAGE
    from windows import pc_clipboard, pc_sync_native
    from unittest.mock import Mock
    import ctypes as c
    user, kernel = Mock(), Mock()
    user.GetClipboardSequenceNumber.return_value = -1
    monkeypatch.setattr(c, 'WinDLL', lambda name, **_: user if name == 'user32' else kernel, raising=False)
    monkeypatch.setattr(pc_clipboard, '_publish', Mock(return_value=True))
    monkeypatch.setattr(pc_sync_native, '_written', 0)
    releases = []
    user.CloseClipboard.side_effect = lambda: releases.append(pc_sync_native.is_written(0xffffffff))
    assert pc_clipboard.clipboard('仅一次') == 0xffffffff
    pc_sync_native.mark_written(17)
    assert pc_clipboard.clipboard(pc_clipboard.styled_value(MESSAGE)) == (True, 0xffffffff)
    assert releases == [True, True]
