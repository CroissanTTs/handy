"""Reconnect uses another pinned TLS stream, never an approval shortcut."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display, wait_for
from windows import pc_pairing, pc_ui
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer, PeerError, StreamLost, transient
from windows.pc_desktop import Desktop, configuration
from windows.pc_ui import Hub, Reconnect


@pytest.mark.parametrize('rate', ALLOWED_RATES)
def test_selected_rate_is_in_first_display_config_and_resume_preserves_it(monkeypatch, tmp_path, rate):
    hub = Hub.__new__(Hub)
    hub.data, hub.local = tmp_path, []
    hub.job = hub.viewer = hub.retry_timer = None
    hub.cancel_button, hub.rate_box, hub.adapt_box = Mock(), Mock(), Mock()
    hub.address = SimpleNamespace(get=lambda: '192.0.2.4')
    hub.adapt = Mock()
    hub.adapt.get.return_value = False
    hub.rate = Mock()
    hub.rate.get.return_value = rate
    peer, desktop = Mock(), Mock()
    monkeypatch.setattr(pc_ui, 'Peer', Mock(return_value=peer))
    monkeypatch.setattr(pc_ui, 'Desktop', Mock(return_value=desktop))

    def immediate_job(peer, operation):
        job = Mock(peer=peer)
        operation(job)
        return job

    monkeypatch.setattr(pc_ui, 'Job', immediate_job)
    hub.start('desktop')
    expected = configuration(rate=rate)
    desktop.run.assert_called_once_with(expected)
    hub.rate_box.state.assert_called_with(['disabled'])
    hub.adapt_box.state.assert_called_with(['disabled'])
    assert not expected['adapt'] and expected['strategy'] == 'auto'
    hub.note = Mock()
    hub.cancel()
    hub.rate_box.state.assert_called_with(['!disabled'])
    hub.adapt_box.state.assert_called_with(['!disabled'])
    hub.rate.get.return_value = 4096 if rate != 4096 else 256
    plan = Reconnect('192.0.2.4', 'f' * 64, expected, True, False, 1)
    hub.start('desktop', resume=plan)
    assert desktop.run.call_count == 2
    desktop.run.assert_called_with(expected)
    assert peer.prepare.call_count == 1
    assert hub.config is not plan.config
    hub.rate.set.assert_called_once_with(rate)


def test_recovery_after_transport_cut_releases_chord_and_does_not_replay(service):
    receiver, _, _, _, inputs, _, _ = service
    setup_display(receiver)
    peer = approved(service)
    desk = Desktop(peer, ack_on_paint=True)
    held = dict(type='key', code=65, down=True)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            assert desk.presented(desk.frames.get(timeout=4)[0])
            desk.send(held)
            wait_for(lambda: held in inputs[0].events)
            socket.socket.shutdown(peer.sock, socket.SHUT_RDWR)
            with pytest.raises((StreamLost, ConnectionError, OSError)) as error:
                task.result(timeout=4)
            assert transient(error.value)
        finally:
            peer.cancel()
        wait_for(lambda: dict(held, down=False) in inputs[0].events and receiver._viewer is None)
        retry = Peer(peer.data, peer.address, peer.port, resume_pin=peer.fingerprint)
        resumed = Desktop(retry, ack_on_paint=True)
        task = pool.submit(resumed.run, configuration('office'))
        try:
            first = resumed.frames.get(timeout=4)
            assert resumed.presented(first[0]) and retry.fingerprint == peer.fingerprint
            assert not receiver.pc_pairs.reviews()
            assert sum(v.events.count(held) for v in inputs) == 1
            receiver.pc_pairs.revoke()
            with pytest.raises(PeerError, match='撤销') as error:
                task.result(timeout=4)
            assert not transient(error.value)
        finally:
            retry.cancel()


@pytest.mark.parametrize('change', ['removed', 'replaced', 'other-channel'])
def test_resume_never_pairs_or_follows_a_changed_identity(service, change):
    previous = approved(service)
    peer = Peer(previous.data, previous.address, previous.port, resume_pin=previous.fingerprint)
    operation = 'adaptive-v3'
    if change == 'other-channel':
        operation = 'pair'
    else:
        pc_pairing.write_map(peer.book, {} if change == 'removed' else {peer.address: '0' * 64})
    with pytest.raises(PeerError, match='手动连接') as error:
        peer.connect(operation)
    assert peer.sock is None and not transient(error.value) and not service[0].pc_pairs.reviews()


def test_backoff_is_bounded_cancellable_and_address_specific():
    hub = Hub.__new__(Hub)
    hub.window = Mock()
    hub.closed, hub.job, hub.viewer, hub.retry_timer = False, None, None, None
    hub.note, hub.cancel_button, hub.start = Mock(), Mock(), Mock()
    hub.address = SimpleNamespace(get=lambda: '192.0.2.3')
    plan = Reconnect('192.0.2.3', 'a'*64, configuration('office'), True, False)
    for index, delay in enumerate((800, 1800, 4000)):
        hub.reconnect(plan)
        wait, callback = hub.window.after.call_args.args
        assert wait == delay
        callback()
        plan = replace(plan, attempts=index+1)
        hub.start.assert_called_with('desktop', resume=plan)
    hub.reconnect(plan)
    assert hub.window.after.call_count == 3
    hub.reconnect(replace(plan, attempts=0))
    hub.cancel()
    hub.window.after_cancel.assert_called_once()
    assert hub.retry_timer is None
    hub.reconnect(replace(plan, attempts=0))
    hub.address = SimpleNamespace(get=lambda: '192.0.2.4')
    hub.window.after.call_args.args[1]()
    assert hub.start.call_count == 3 and hub.retry_timer is None
