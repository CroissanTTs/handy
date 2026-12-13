"""Replay the public Swift receiver traces on Windows without a Mac or a live device."""
import base64
import json
from pathlib import Path
import struct

from windows import pc_pairing
from windows.pc_client import Channel
from windows.pc_desktop import Decoder, configuration


FIXTURE = Path(__file__).resolve().parents[1] / "docs/protocol/apple-pc-v3-sessions.json"


def verify_apple_sessions(sessions):
    assert [s["scenario"] for s in sessions] == [
        "pair_denied", "pair_allowed", "files_list", "display_stop"]
    hosts, identities, nonces = set(), set(), set()
    for case in sessions:
        events = case["events"]
        hello, auth = [event["message"] for event in events[:2]]
        assert hello["type"] == "hello" and auth["codec"] == case["codec"]
        assert auth["name"] == "Handy Loopback"
        assert hello["nonce"] not in nonces
        nonces.add(hello["nonce"])
        hosts.add(hello["host"])
        identities.add(pc_pairing.verify(auth, hello["host"], hello["nonce"]))
        decoder = Decoder()
        actions = []
        frames = []
        pending = None
        for event in events:
            if event["kind"] == "J":
                message = event["message"]
                action = message["type"]
                client = action in {"pc_auth", "config", "list", "ack", "pointer_button", "pong", "stop"}
                assert event["direction"] == ("client_to_host" if client else "host_to_client")
                if action == "ack":
                    assert pending is not None and message["sequence"] == pending
                    pending = None
                elif action == "config":
                    assert message == configuration("office")
                elif action in ("ready", "state"):
                    assert (message["width"], message["height"]) == (128, 64)
                elif action == "list":
                    assert message["offset"] == 0
                elif action == "end":
                    assert message["more"] is False
                actions.append(action)
                continue
            assert event["kind"] == "V" and event["direction"] == "host_to_client"
            wire = base64.b64decode(event["wire_base64"], validate=True)
            assert struct.unpack_from("!I", wire)[0] == len(wire) - 4
            kind, body = Channel.decode(wire[4:])
            assert kind == b"V"
            sequence, picture, cursor = decoder.decode(kind, body)
            assert pending is None and sequence == len(frames) + 1
            pending = sequence
            assert picture.size == (128, 64)
            assert cursor == ((17, 6, True) if sequence == 1 else (37, 12, True))
            # JPEG colours are allowed a small decoding tolerance.
            assert all(abs(a - b) < 12 for a, b in zip(picture.getpixel((16, 32)), (26, 64, 92)))
            frames.append(sequence)
            actions.append("V")
        assert pending is None
        if case["codec"] == "pair":
            assert pc_pairing.check_code(auth) == case["check"]
            end = "paired" if case["scenario"] == "pair_allowed" else "denied"
            assert actions == ["hello", "pc_auth", end]
        elif case["codec"] == "files-v1":
            assert actions == ["hello", "pc_auth", "files", "list", "end"]
        else:
            assert case["codec"] == "adaptive-v3"
            assert actions[:5] == ["hello", "pc_auth", "config", "ready", "state"]
            assert actions[5:] == ["V", "pointer_button", "ack", "V", "ack", "V", "ack", "V", "ack",
                                   "ping", "pong", "stop"]
            assert frames == [1, 2, 3, 4]
    assert len(hosts) == len(identities) == 1


def test_swift_receiver_offline():
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert document["schema"] == 1
    verify_apple_sessions(document["sessions"])
