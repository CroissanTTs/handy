"""Saved Windows grants survive receiver replacement, not revocation.

Every identity and image in these tests is generated in a private pytest
directory. Only the Python implementation of the shared protocol is used.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from windows import pc_pairing
from windows.office_server import OfficeReceiver
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


def display_session(receiver, peer, split):
    desk = Desktop(peer, ack_on_paint=True, split=split)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            sequence, image, _ = desk.frames.get(timeout=4)
            assert image.size == (80,80) and desk.presented(sequence)
            assert not desk.receiver.supports('input')
            assert not desk.receiver.supports('files-v1')
            assert not task.done() and not receiver.pc_pairs.reviews()
        finally:
            peer.cancel()
    wait_for(lambda: not receiver._collaborators)


@pytest.mark.parametrize('split', [False, True])
def test_signed_login_survives_receiver_restart_with_fresh_challenge(service, monkeypatch, split):
    first, _, _, captures, inputs, _, data = service
    setup_display(first)
    checked = []
    verify = pc_pairing.verify

    def observe(auth, host, nonce):
        public = verify(auth, host, nonce)
        checked.append((auth['codec'], host, nonce, public))
        return public

    monkeypatch.setattr(pc_pairing, 'verify', observe)
    client = scoped(service, pc_pairing.Access())
    saved = client.book.read_bytes()
    display_session(first, client, split)
    first.stop()
    second = OfficeReceiver(data, host='127.0.0.1', port=0,
                            capture_factory=first.capture_factory, input_factory=first.input_factory)
    setup_display(second)
    second.start()
    try:
        def login():
            peer = Peer(client.data, second.host, second.port)
            peer.prepare(lambda _: pytest.fail('unexpected second approval'))
            return peer

        display_session(second, login(), split)
        assert len(captures) == 2 and not inputs
        second.pc_pairs.revoke()
        denied = login()
        with pytest.raises(PeerError, match='重新授权'):
            Desktop(denied, split=split).run(configuration('office'))
        assert not second.pc_pairs.reviews() and len(captures) == 2 and not inputs
        assert client.book.read_bytes() == saved
        assert [r[0] for r in checked] == ['pair'] + ['adaptive-v4' if split else 'adaptive-v3']*3
        assert len({r[1] for r in checked}) == len({r[3] for r in checked}) == 1
        assert len({r[2] for r in checked}) == len(checked)
    finally:
        second.stop()
