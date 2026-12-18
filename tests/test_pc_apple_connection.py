"""Apple 56/57 messages and Windows connection state. Synthetic, loopback only."""
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import approved, wait_for
from windows import pc_client, pc_pairing, pc_ui
from windows.pc_desktop import Desktop, configuration


def test_locked_mac_is_not_an_occupied_display_or_a_retry(service, monkeypatch):
    host = service[0]
    setup_display(host)
    original = approved(service)

    async def locked(writer, lock, encoder, closing, ready, view):
        await host._write(writer, lock, b'J', dict(type='error', code=-3, reason='host_locked',
                                                  message='untrusted diagnostic'))
        await closing.wait()

    monkeypatch.setattr(host, '_frames_v2', locked)
    for resume in (None, original.fingerprint):
        peer = pc_client.Peer(original.data, original.address, original.port, resume_pin=resume)
        viewer = Desktop(peer, split=False)
        with pytest.raises(pc_client.RemoteRejection) as caught:
            viewer.run(configuration())
        error = caught.value
        assert not isinstance(error, pc_client.SessionBusy)
        assert not pc_client.transient(error)
        assert pc_ui.connection_error(error, 'auth') == 'Mac 已锁定，请在 Mac 解锁后重试'
        assert viewer.frames.empty() and not host.pc_pairs.reviews()
        # This synthetic Windows host acquires a slot before delivering the
        # scripted Mac response. Wait for its asynchronous finally to finish.
        wait_for(lambda: host._viewer is None)


@pytest.mark.parametrize('extra', [{}, {'reason': 'other'}, {'reason': ['host_locked']},
                                   {'message': 'host_locked'}])
def test_only_specific_busy_reason_means_lock(extra):
    packet = pc_client.Channel.encode(dict(type='error', code=-3, **extra))[4:]
    with pytest.raises(pc_client.SessionBusy, match='占用'):
        pc_client.Channel.decode(packet)
    packet = pc_client.Channel.encode(dict(type='error', code=-2, reason='host_locked'))[4:]
    with pytest.raises(pc_client.AuthorizationRequired):
        pc_client.Channel.decode(packet)


@pytest.mark.parametrize('change', ['target', 'port', 'pin', 'key', 'cancel'])
def test_first_desktop_cannot_follow_a_different_approval(service, monkeypatch, change):
    peer = approved(service)
    opened = Mock(side_effect=AssertionError('should not connect to a changed target'))
    monkeypatch.setattr(pc_client.socket, 'create_connection', opened)
    if change == 'pin':
        pc_pairing.write_map(peer.book, {peer.address: 'e'*64})
    elif change == 'key':
        (peer.data/'credentials'/'pc-client.key').unlink()
        pc_pairing.identity(peer.data)
    elif change == 'target':
        peer.address = '192.0.2.84'
        pc_pairing.write_map(peer.book, {peer.address: peer.fingerprint})
    elif change == 'port':
        peer.port += 1
    else:
        peer.cancel()
    with pytest.raises(pc_client.PeerError) as exc:
        peer.connect('adaptive-v3')
    assert not pc_client.transient(exc.value) and not opened.called


def test_existing_pair_does_not_change_owner_while_connecting(service, monkeypatch):
    pair = approved(service)
    peer = pc_client.Peer(pair.data, pair.address, pair.port)
    proof = Mock(side_effect=AssertionError('a cancelled session must not send proof'))
    monkeypatch.setattr(pc_pairing, 'proof', proof)

    def rotate(stage):
        if stage == 'hello':
            pc_pairing.write_map(peer.book, {peer.address: '3'*64})

    peer.on_stage = rotate
    with pytest.raises(pc_client.IdentityChanged):
        peer.connect('adaptive-v3')
    assert not proof.called
