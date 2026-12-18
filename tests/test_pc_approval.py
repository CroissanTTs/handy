"""Approval defaults are local UI choices, never wire defaults or stored-rights upgrades."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace
import asyncio
import threading
import time
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from windows import host, pc_pairing
from windows.pc_client import Peer, PeerError


VIEW = pc_pairing.Access()
ALL = pc_pairing.Access(control=True, files=True, clipboard=True)


@contextmanager
def review(service, peer=None):
    receiver, *_, data = service
    peer = peer or Peer(data/'new', receiver.host, receiver.port)
    pairs = receiver.pc_pairs
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(peer.prepare, lambda msg: None, True)
        try:
            wait_for(lambda: pairs.reviews() or future.done())
            if future.done():
                future.result()
            row, = pairs.reviews()
            yield pairs, row['id'], peer, future
        finally:
            peer.cancel()
    wait_for(lambda: not pairs.pending)


def test_only_signed_new_request_offers_all_and_no_default_permission_is_saved(service):
    with review(service) as (pairs, token, peer, future):
        with pytest.raises(PermissionError):
            pairs.review_access('unknown')
        assert pairs.review_access(token) is None
        assert pairs.devices() == {} and not peer.book.exists()
        assert pairs.decide(token, False)
        with pytest.raises(PeerError):
            future.result(4)
        assert pairs.devices() == {} and not peer.book.exists()
    with pytest.raises(PermissionError):
        pairs.review_access(token)
    assert pc_pairing.Access() == VIEW


@pytest.mark.parametrize('old', [VIEW, pc_pairing.Access(files=True), pc_pairing.Access(view=False, control=True),
                                 pc_pairing.Access(control=True, files=True)])
def test_repair_cannot_expand_a_stored_grant(service, old):
    existing = scoped(service, old)
    with review(service, existing) as (pairs, token, peer, future):
        before = pairs.path.read_bytes()
        assert pairs.review_access(token) == old
        assert not pairs.decide(token, True, access=ALL)
        with pytest.raises(PeerError):
            future.result(4)
        assert pairs.path.read_bytes() == before


def test_repair_can_be_narrowed_and_cannot_be_replayed(service):
    existing = scoped(service, ALL)
    with review(service, existing) as (pairs, token, peer, future):
        assert pairs.review_access(token) == ALL
        assert pairs.decide(token, True, access=VIEW)
        future.result(4)
        assert not pairs.decide(token, True, access=ALL)
        assert pairs.require(bytes.fromhex(peer.public_id)) == VIEW


@pytest.mark.parametrize('change', ['revoke', 'narrow', 'narrow_and_restore', 'remove', 'new_grant'])
def test_changed_record_while_reviewing_invalidates_approval(service, change):
    peer = None if change == 'new_grant' else scoped(service, ALL)
    with review(service, peer) as (pairs, token, client, future):
        assert pairs.review_access(token) == (None if change == 'new_grant' else ALL)
        other = pc_pairing.PcPairs(service[-1])
        key = client.public_id
        if change == 'revoke':
            other.revoke()
        elif change == 'remove':
            other.remove(key)
        elif change == 'new_grant':
            other._store({}, key, 'test', VIEW)
        else:
            other.update_access(key, VIEW)
            if change == 'narrow_and_restore':
                other.update_access(key, ALL)
        before = pairs.path.read_bytes()
        assert not pairs.decide(token, True, access=ALL)
        with pytest.raises(PeerError):
            future.result(4)
        assert pairs.path.read_bytes() == before


def test_corrupt_record_never_counts_as_a_first_pair(service):
    with review(service) as (pairs, token, peer, future):
        pc_pairing.write_map(pairs.path, {peer.public_id: {'name': 'previous', 'clipboard': 1}})
        with pytest.raises(PermissionError):
            pairs.review_access(token)
        assert pairs.decide(token, False)
        with pytest.raises(PeerError):
            future.result(4)


def test_cancellation_prevents_accepting_a_stale_prompt(service):
    with review(service) as (pairs, token, peer, future):
        assert pairs.review_access(token) is None
        peer.cancel()
        wait_for(lambda: not pairs.reviews())
        assert not pairs.decide(token, True, access=ALL)
        assert not peer.book.exists() and pairs.devices() == {}


def prompt_app(monkeypatch):
    app = host.Companion.__new__(host.Companion)
    app.root = Mock()
    app.status = Mock()
    app.closing = app.closed = False
    app.approval_prompt = True
    app.home = Mock()
    app.allow_request, app.reject_request = Mock(), Mock()
    app.runtime = SimpleNamespace(office=Mock(), file_grants=SimpleNamespace(reviewing=threading.Event()))
    monkeypatch.setattr(host.tk, 'Toplevel', Mock())
    return app


@pytest.mark.parametrize('result', ['deny', 'accept', 'expire', 'stop', 'failed_setup'])
def test_input_interlock_covers_whole_local_approval(monkeypatch, result):
    app = prompt_app(monkeypatch)
    gate = app.runtime.file_grants.reviewing
    item = dict(id='mobile', expires=time.time()+60)

    def build(*args):
        assert gate.is_set()
        if result == 'failed_setup':
            raise host.tk.TclError('synthetic failure')

    app.home.approval.side_effect = build
    app.show_approval_prompt(item)
    if result != 'failed_setup':
        assert gate.is_set()
        app.runtime.office.begin_file_review.assert_called_once_with()
        if result == 'stop':
            app.dismiss_approval_prompt()
        elif result == 'expire':
            app.root.after.call_args.args[1]()
        else:
            app.respond_to_request(item['id'], result == 'accept')
    assert not gate.is_set() and not app.approval_prompt
    assert app.allow_request.called is (result == 'accept')


def test_existing_review_cannot_be_released_by_a_second_dialog(monkeypatch):
    app = prompt_app(monkeypatch)
    gate = app.runtime.file_grants.reviewing
    gate.set()
    app.show_approval_prompt(dict(id='mobile', expires=time.time()+60))
    assert gate.is_set()
    assert not app.approval_prompt
    app.home.approval.assert_not_called()
    app.allow_request.assert_not_called()


def test_temporary_review_never_opens_a_regular_access_form(monkeypatch):
    app = prompt_app(monkeypatch)
    app.runtime.temporary = app.runtime.office
    app.show_approval_prompt(dict(id='pc-example', check='synthetic', expires=time.time()+60))
    assert not app.approval_prompt and not app.runtime.file_grants.reviewing.is_set()
    app.home.approval.assert_not_called()
    app.runtime.office.pc_pairs.review_access.assert_not_called()
    app.reject_request.assert_not_called()


@pytest.mark.parametrize('closed', ['eof', 'error'])
def test_cancelled_controller_cannot_grant_rights_before_next_poll(tmp_path, monkeypatch, closed):
    """Resolve cancellation without waiting for the server's polling coroutine."""
    app = prompt_app(monkeypatch)
    pairs = app.runtime.office.pc_pairs = pc_pairing.PcPairs(tmp_path)
    request = dict(key='f'*64, name='Synthetic', signature='a'*128)

    async def cancel():
        reader = asyncio.StreamReader()
        pending = asyncio.create_task(pairs.request(request, '127.0.0.1', reader))
        await asyncio.sleep(0)
        item, = pairs.reviews()
        app.show_approval_prompt(item)
        assert app.runtime.file_grants.reviewing.is_set()
        if closed == 'eof':
            reader.feed_eof()
        else:
            reader.set_exception(ConnectionResetError())
        assert not pairs.decide(item['id'], True, access=ALL)
        assert not pairs.devices()
        delay, callback = app.root.after.call_args.args
        assert delay <= 500
        callback()
        assert not app.runtime.file_grants.reviewing.is_set()
        assert not app.approval_prompt and not pairs.reviews()
        app.allow_request.assert_not_called()
        assert not await pending

    asyncio.run(cancel())


def test_worker_drops_queued_action_before_async_pause_callback():
    from windows.office_server import _InputWorker

    gate = threading.Event()
    ready, released, resumed = threading.Event(), threading.Event(), threading.Event()
    applied = []

    class Target:
        def __init__(self):
            assert ready.wait(2)

        def advance_pointer(self):
            assert not gate.is_set()
            return .05

        def apply(self, action):
            applied.append(action['type'])
            (released if action['type'] == 'stop' else resumed).set()

        def release_all(self):
            pass

    worker = _InputWorker(Target, reviewing=gate)
    try:
        worker.apply(dict(type='button', button=1, down=True))
        gate.set()
        worker.apply(dict(type='stop'))
        ready.set()
        assert released.wait(2) and applied == ['stop']
        gate.clear()
        worker.apply(dict(type='key', code=41, down=True))
        assert resumed.wait(2) and applied == ['stop', 'key']
    finally:
        ready.set()
        worker.close()
        assert worker.finished.wait(2)
