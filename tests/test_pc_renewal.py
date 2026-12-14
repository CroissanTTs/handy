"""Manual recovery after a Mac restarts sharing. No real Mac or GUI required."""
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from windows import pc_client, pc_fingerprint, pc_pairing, pc_ui


TARGET = '192.0.2.8'


def fake_hub(service, monkeypatch):
    host, *_, data = service
    setup_display(host)
    client = scoped(service, pc_pairing.Access())
    host.pc_pairs.revoke()
    original = pc_pairing.read_map(client.book)[client.address]
    pc_pairing.write_map(client.book, {TARGET: original})
    actual_connection = pc_client.socket.create_connection

    def local(address, **opts):
        assert address == (TARGET, pc_client.PORT)
        return actual_connection(('127.0.0.1', host.port), **opts)

    monkeypatch.setattr(pc_client.socket, 'create_connection', local)
    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.address, hub.rate, hub.adapt = Mock(), Mock(), Mock()
    hub.address.get.return_value = TARGET
    hub.rate.get.return_value = 1024
    hub.adapt.get.return_value = False
    hub.data, hub.book, hub.local = client.data, client.book, []
    hub.job = hub.viewer = hub.retry_timer = hub.renewal = hub.changed = None
    hub.closed = False
    hub.window, hub.results, hub.refresh, hub.note = Mock(), Mock(), Mock(), Mock()
    hub.rate_box, hub.adapt_box, hub.cancel_button, hub.recover_button = Mock(), Mock(), Mock(), Mock()
    return hub


def offer(hub, host):
    hub.start('desktop')
    assert hub.job.done.wait(4)
    assert hub.job.authorization_required and not hub.job.retryable
    assert not host.pc_pairs.reviews()
    hub.poll()
    assert hub.renewal and hub.renewal.address == TARGET
    hub.recover_button.configure.assert_called_with(text='重新授权并连接')
    assert hub.job is None and not host.pc_pairs.reviews()


def test_renewal_is_explicit_one_shot_bound_to_desktop(service, monkeypatch):
    host = service[0]
    hub = fake_hub(service, monkeypatch)
    before = hub.book.read_bytes()
    offer(hub, host)
    hub.rate.get.return_value = 256
    hub.recover()
    job = hub.job
    try:
        hub.recover()
        assert hub.job is job and not hub.renewal
        wait_for(lambda: host.pc_pairs.reviews())
        item, = host.pc_pairs.reviews()
        assert host.pc_pairs.decide(item['id'], True, access=pc_pairing.Access())
        assert hub.config['rate_kbps'] == 1024
        seq, image, _ = hub.desktop.frames.get(timeout=4)
        assert hub.desktop.presented(seq)
        assert image.size == (80,80) and not job.done.is_set()
        assert job.peer.phase == 'stream'
        assert len(service[3]) == 1 and not service[4]
        assert not host.pc_pairs.reviews() and hub.book.read_bytes() == before
    finally:
        hub.cancel()
        assert job.done.wait(4)


@pytest.mark.parametrize('action', ['deny','cancel','switch','edit_pin','remove_pin','change_key','lose_key'])
def test_never_continue_if_request_or_context_changes(service, monkeypatch, action):
    host = service[0]
    hub = fake_hub(service, monkeypatch)
    offer(hub, host)
    key = hub.data/'credentials'/'pc-client.key'
    if action in ('edit_pin','remove_pin'):
        pc_pairing.write_map(hub.book, {} if action == 'remove_pin' else {TARGET:'9'*64})
    if action in ('change_key','lose_key'):
        key.unlink()
        if action == 'change_key':
            pc_pairing.identity(hub.data)
    before = hub.book.read_bytes()
    hub.recover()
    job = hub.job
    try:
        if action in ('deny','cancel','switch'):
            wait_for(lambda: host.pc_pairs.reviews())
            request, = host.pc_pairs.reviews()
            if action == 'deny':
                assert host.pc_pairs.decide(request['id'], False)
            elif action == 'switch':
                hub.address.get.return_value = '192.0.2.9'
                hub._target_changed()
                assert not hub.job
            else:
                hub.cancel()
        assert job.done.wait(4) and job.error
        if hub.job:
            hub.poll()
        wait_for(lambda: not host.pc_pairs.reviews())
        assert not hub.renewal and not hub.changed
        assert not host.pc_pairs.devices()
        assert not service[3] and not service[4] and hub.book.read_bytes() == before
        if action == 'lose_key':
            assert not key.exists()
    finally:
        hub.cancel()


def test_switch_before_click_invalidates_offer(service, monkeypatch):
    hub = fake_hub(service, monkeypatch)
    offer(hub, service[0])
    hub.address.get.return_value = '192.0.2.10'
    hub._target_changed()
    hub.recover()
    assert not hub.job and not hub.renewal and not service[0].pc_pairs.reviews()


def test_different_certificate_can_only_be_inspected(service, monkeypatch):
    hub = fake_hub(service, monkeypatch)
    pc_pairing.write_map(hub.book, {TARGET:'9'*64})
    before = hub.book.read_bytes()
    hub.start('desktop')
    assert hub.job.done.wait(4)
    assert not hub.job.authorization_required
    assert '9'*64 not in hub.job.error and '证书' in hub.job.error
    hub.poll()
    assert not hub.renewal and hub.changed
    hub.recover_button.configure.assert_called_with(text='核对指纹')
    compare = Mock()
    monkeypatch.setattr(pc_fingerprint, 'show', compare)
    hub.recover()
    compare.assert_called_once_with(hub.window, service[0]._host_hash, '9'*64)
    assert not hub.job and not service[0].pc_pairs.reviews() and hub.book.read_bytes() == before


def test_stages_and_fingerprint_have_no_truncated_or_private_data():
    assert 'TCP' in pc_ui.connection_error(TimeoutError(), 'tcp')
    assert 'TLS' in pc_ui.connection_error(TimeoutError(), 'tls')
    assert '首帧' in pc_ui.connection_error(pc_client.StreamLost(), 'frame')
    assert '握手' not in pc_ui.connection_error(pc_client.AuthorizationRequired('未授权'), 'tls')
    assert pc_fingerprint.groups('af'*32).splitlines() == [':'.join(['AF']*16)]*2
    for value in ('0'*63, '0'*65, 'X'*64, '', None):
        with pytest.raises(ValueError):
            pc_fingerprint.groups(value)
