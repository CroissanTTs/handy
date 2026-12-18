"""A-027. Temporary authority belongs to one window, not an address book."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, wait_for
from tests.test_temporary_share import session
from windows import pc_client, pc_pairing, device_profiles
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration
from windows.pc_pairing import Access


def grant(server, peer, renew=False, *, requested=None):
    notes = []
    with ThreadPoolExecutor(1) as pool:
        done = pool.submit(peer.prepare, notes.append, renew)
        wait_for(lambda: server.pc_pairs.reviews() or done.done())
        if done.done():
            done.result()
            pytest.fail("expected an explicit approval")
        review, = server.pc_pairs.reviews()
        server.pc_pairs.decide(review['id'], True)
        done.result(5)
        if requested is not None:
            assert review['name'] == requested
        assert review['check'] in notes[0]
        return notes[-1]


def reply(server, monkeypatch, **fields):
    write = server._write

    async def wrapped(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'paired':
            value = dict(type='paired', **fields)
        return await write(writer, lock, kind, value, *args, **kwargs)
    monkeypatch.setattr(server, '_write', wrapped)


@pytest.mark.parametrize('explicit,legacy', [(True, False), (True, True), (False, False)])
def test_guest_desktop_input_and_files_without_remembering(service, monkeypatch, explicit, legacy):
    host = session(service, Access(control=True, files=True), selected=False)
    remember = Mock()
    monkeypatch.setattr(device_profiles, 'remember_host', remember)
    if legacy:
        reply(host, monkeypatch)
    host.start()
    try:
        peer = Peer(host.data/'guest', host.host, host.port, temporary=explicit)
        note = grant(host, peer, requested='Handy Windows Guest' if explicit else None)
        assert peer.temporary and '临时' in note and peer.visit
        assert not peer.book.exists() and not host.pc_pairs.path.exists()
        if explicit:
            assert not (peer.data/'credentials'/'pc-client.key').exists()
        desk = Desktop(peer, ack_on_paint=True, device_hints=True)
        with ThreadPoolExecutor(1) as pool:
            run = pool.submit(desk.run, configuration('office'))
            try:
                n, _, _ = desk.frames.get(timeout=6)
                assert desk.presented(n)
                assert desk.split_input and desk.receiver.supports('input')
                assert not remember.called
                desk.send(dict(type='key', code=65, down=True))
                wait_for(lambda: service[4] and service[4][0].events)
                files = peer.visit.borrow()
                assert files.places().roots and files.public_id == peer.public_id
                with pytest.raises(PeerError):
                    peer.visit.borrow().connect('adaptive-v3')
                with pytest.raises(PeerError):
                    peer.visit.borrow().connect('device-name-v1')
                with pytest.raises(PeerError):
                    Peer(peer.data, host.host, host.port).places()
                assert not peer.book.exists()
            finally:
                peer.cancel()
            wait_for(run.done)
        assert files.cancelled.is_set()
        with pytest.raises(PeerError):
            peer.visit.borrow().places()
        assert not peer.book.exists()
    finally:
        host.stop()


@pytest.mark.parametrize('explicit', [False, True])
def test_temporary_approval_never_replaces_existing_trust(service, explicit):
    old = approved(service)
    book = old.book.read_bytes()
    key = old.data/'credentials'/'pc-client.key'
    original_key = key.read_bytes()
    host = session(service, Access(view=False, files=True), files='folder-read', selected=False)
    host.start()
    try:
        peer = Peer(old.data, host.host, host.port, temporary=explicit)
        grant(host, peer, renew=not explicit)
        assert peer.temporary and peer.places().roots
        assert (peer.public_id != old.public_id) is explicit
        assert key.read_bytes() == original_key and peer.book.read_bytes() == book
        child = peer.visit.borrow()
        assert child.places().roots
        child.cancel()  # A file request can be cancelled without ending the owning window.
        assert peer.visit.borrow().places().roots
        key.unlink()
        pc_pairing.identity(old.data)
        with pytest.raises(PeerError, match='变化'):
            peer.visit.borrow().places()
        assert peer.book.read_bytes() == book
    finally:
        host.stop()


@pytest.mark.parametrize('change', ['record', 'endpoint', 'cancel', 'identity', 'port'])
def test_temporary_followup_requires_unchanged_snapshot(service, monkeypatch, change):
    host = session(service, Access(), selected=False)
    host.start()
    try:
        peer = Peer(host.data/'guest', host.host, host.port, temporary=True)
        grant(host, peer)
        if change == 'record':
            pc_pairing.write_map(peer.book, {peer.address: 'f'*64})
        elif change == 'endpoint':
            peer.address = '192.0.2.80'
        elif change == 'cancel':
            peer.cancel()
        elif change == 'identity':
            pc_pairing.identity(peer.data)
        elif change == 'port':
            peer.port += 1
        opened = Mock(side_effect=AssertionError('must fail before dial'))
        monkeypatch.setattr(pc_client.socket, 'create_connection', opened)
        with pytest.raises(PeerError):
            peer.connect('adaptive-v3')
        assert not opened.called
    finally:
        host.stop()


@pytest.mark.parametrize('bad', [None, 1, 0, 'true', {}, []])
def test_untrusted_temporary_flag_rejects_without_saving(service, monkeypatch, bad):
    host = service[0]
    reply(host, monkeypatch, temporary=bad)
    peer = Peer(host.data/'client', host.host, host.port)
    with pytest.raises(PeerError):
        grant(host, peer)
    assert not peer.book.exists() and not peer.visit


def test_ambiguous_approval_is_never_a_permanent_grant(service, monkeypatch):
    # A last-key-wins JSON parser could silently turn temporary into permanent.
    with pytest.raises(PeerError):
        pc_client.Channel.decode(b'J{"type":"paired","temporary":true,"temporary":false}')
    host = service[0]
    reply(host, monkeypatch, temporAry=True)
    peer = Peer(host.data/'client', host.host, host.port)
    with pytest.raises(PeerError):
        grant(host, peer)
    assert not peer.book.exists() and not peer.visit


def test_file_only_guest_must_end_before_regular_desktop(tmp_path, monkeypatch):
    from windows import pc_ui
    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.setup_connections(tmp_path, [])
    hub.note, hub.address = Mock(), Mock()
    hub.address.get.return_value = '192.0.2.3'
    hub.transfers['192.0.2.3'] = Mock(visit=object())
    monkeypatch.setattr(pc_ui, 'Peer', Mock())
    hub.start('desktop')
    pc_ui.Peer.assert_not_called()
    assert '临时' in hub.note.set.call_args.args[0]


def test_expired_file_visit_never_runs_a_job_or_displays_a_late_result(tmp_path, monkeypatch):
    from windows import pc_ui
    browser = pc_ui.Transfers.__new__(pc_ui.Transfers)
    visit = Mock()
    browser.initialize(Mock(data=tmp_path), '192.0.2.3', None, None, visit=visit)
    browser.note, browser.window, browser.stop, browser.progress = Mock(), Mock(), Mock(), Mock()
    browser.invalidate, browser.complete, browser.job = Mock(), Mock(), Mock()
    late = browser.complete
    browser.expire_visit()
    browser.poll()
    late.assert_not_called()
    assert browser.job is None and browser.complete is None
    monkeypatch.setattr(pc_ui, 'Job', Mock())
    browser.run(Mock(), Mock())
    visit.borrow.assert_not_called()
    pc_ui.Job.assert_not_called()
    assert '已结束' in browser.note.set.call_args.args[0]


def test_guest_is_not_a_request_for_a_permanent_grant(service):
    host = service[0]
    peer = Peer(host.data/'client', host.host, host.port, temporary=True)
    with pytest.raises(PeerError, match='临时共享'):
        peer.prepare(lambda _: None)
    assert not host.pc_pairs.reviews() and not host.pc_pairs.devices()
    assert not peer.book.exists()


def test_legacy_regular_and_explicit_false_are_regular_grants(service, monkeypatch):
    first = approved(service)
    assert not first.temporary and not first.visit and first.book.exists()
    host = service[0]
    reply(host, monkeypatch, temporary=False)
    peer = Peer(host.data/'second', host.host, host.port)
    grant(host, peer)
    assert not peer.temporary and not peer.visit and peer.book.exists()


def test_temporary_viewer_is_neither_a_recent_device_nor_a_name_sync_target(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from windows import devices_ui, pc_ui
    hub = devices_ui.Devices.__new__(devices_ui.Devices)
    hub.home = Mock()
    hub.window = Mock()
    hub.prefs = Mock()
    hub.names = Mock()
    peer = Peer(tmp_path, '192.0.2.3', temporary=True)
    peer.fingerprint, peer.public_id = '3'*64, '4'*64
    job = SimpleNamespace(peer=peer)
    hub.viewers[peer.address] = SimpleNamespace(job=job, interactive=True)
    hub.known = {}
    hub.data = tmp_path
    hub.nearby = []
    hub.labels = {}
    monkeypatch.setattr(pc_ui.Hub, 'open_viewer', Mock())
    hub.open_viewer(None, job, {})
    hub.prefs.update.assert_not_called()
    hub.names.connected.assert_not_called()
    assert not hub.window.after.called


def test_temporary_file_only_flows_through_hub_without_name_exchange(service, monkeypatch):
    from types import SimpleNamespace
    from windows import pc_ui
    host = session(service, Access(view=False, files=True), selected=False)
    host.start()
    try:
        peer = Peer(host.data/'guest', host.host, host.port, temporary=True)
        grant(host, peer)
        hub = pc_ui.Hub.__new__(pc_ui.Hub)
        hub.setup_connections(peer.data, [])
        job = SimpleNamespace(done=Mock(is_set=lambda: True), peer=peer, note='', error=None,
                              resume=None, result=peer.places())
        hub.job, hub.mode = job, 'files'
        for name in ('window','note','files','names','cancel_button','refresh','_display_controls'):
            setattr(hub, name, Mock())
        hub.poll()
        assert hub.files.call_args.kwargs['visit'] is peer.visit
        hub.names.connected.assert_not_called()
        assert not peer.book.exists()
    finally:
        host.stop()
