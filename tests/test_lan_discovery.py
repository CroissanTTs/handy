import socket

import pytest

from windows.lan_discovery import LanDiscoveryResponder, QUERY, RESPONSE


def test_owned_listener_answers_only_discovery_and_keeps_reply_bounded():
    service = LanDiscoveryResponder(host='127.0.0.1', port=0)
    service.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(.15)
            target = ('127.0.0.1', service.port)
            challenge = bytes(range(16))
            for invalid in (b'other', QUERY + challenge + b'!', QUERY + challenge[:-1]):
                client.sendto(invalid, target)
            with pytest.raises(socket.timeout):
                client.recvfrom(128)
            client.sendto(QUERY + challenge, target)
            reply, sender = client.recvfrom(128)
            assert sender == target
            assert reply == RESPONSE + challenge and len(reply) <= len(QUERY + challenge)
    finally:
        service.stop()
    other = LanDiscoveryResponder(host='127.0.0.1', port=service.port)
    other.start()
    other.stop()
