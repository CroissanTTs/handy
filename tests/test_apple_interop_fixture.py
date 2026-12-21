"""Replay the public Swift receiver traces on Windows without a Mac or a live device."""
import base64
import json
from pathlib import Path
import struct

from windows import pc_pairing
from windows.pc_client import Channel
from windows.pc_desktop import Decoder, configuration


FIXTURE = Path(__file__).resolve().parents[1] / "docs/protocol/apple-pc-v3-sessions.json"


# This synthetic desktop grants files and input, with clipboard and video off.
CURRENT_DESKTOP_CAPABILITIES = [
    "input", "keyboard-104-v1", "mac-regional-keys-v1", "files-v1", "files-v2",
    "reconfigure", "display-pause-v1", "desktop-end-v1",
]


def verify_apple_sessions(sessions, *, current_host=False):
    # Preserve the exact legacy trace while checking the current live receiver.
    expected = CURRENT_DESKTOP_CAPABILITIES if current_host else ["input", "files-v1"]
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
        capabilities = False
        last_pixels = None
        for event in events:
            if event["kind"] == "J":
                message = event["message"]
                action = message["type"]
                client = action in {"pc_auth", "config", "list", "ack", "pointer_button", "pong", "stop",
                                    "video_error"}
                assert event["direction"] == ("client_to_host" if client else "host_to_client")
                if action == "ack":
                    assert pending is not None and message["sequence"] == pending
                    pending = None
                elif action == "config":
                    assert message == (configuration("video", adapt=True, rate=512)
                                       if frames else configuration("office"))
                elif action in ("ready", "state"):
                    assert (message["width"], message["height"]) == (128, 64)
                    if action == "ready" and "platform" in message:
                        assert message["platform"] == "macos"
                        assert message["capabilities"] == expected
                        assert message["fps_limit"] == (30 if current_host else 24)
                        capabilities = True
                    if action == "state":
                        assert message["display"] and not message["adapted"]
                elif action == "list":
                    assert message["offset"] == 0
                elif action == "end":
                    assert message["more"] is False
                actions.append(action)
                continue
            assert event["kind"] in ("V", "F") and event["direction"] == "host_to_client"
            wire = base64.b64decode(event["wire_base64"], validate=True)
            assert struct.unpack_from("!I", wire)[0] == len(wire) - 4
            kind, body = Channel.decode(wire[4:])
            assert kind == event["kind"].encode()
            sequence, picture, cursor = decoder.decode(kind, body)
            assert pending is None and sequence == len(frames) + 1
            pending = sequence
            assert picture.size == (128, 64)
            if kind == b"F":
                assert sequence == 5 and len(wire) == 24 and cursor == (82, 23, True)
                assert picture.tobytes() == last_pixels
            else:
                assert cursor == ((17, 6, True) if sequence == 1 else (37, 12, True))
                last_pixels = picture.tobytes()
            # JPEG colours are allowed a small decoding tolerance.
            assert all(abs(a - b) < 12 for a, b in zip(picture.getpixel((16, 32)), (26, 64, 92)))
            frames.append(sequence)
            actions.append(event["kind"])
        assert pending is None
        if case["codec"] == "pair":
            assert pc_pairing.check_code(auth) == case["check"]
            end = "paired" if case["scenario"] == "pair_allowed" else "denied"
            assert actions == ["hello", "pc_auth", end]
        elif case["codec"] == "files-v1":
            assert actions == ["hello", "pc_auth", "files", "list", "end"]
        else:
            assert case["codec"] == "adaptive-v3"
            if current_host:
                assert capabilities
            assert actions[:5] == ["hello", "pc_auth", "config", "ready", "state"]
            extra = ["config", "video_error"] if capabilities else []
            cursor_update = ["F", "ack"] if capabilities else []
            assert actions[5:] == ["V", "pointer_button", *extra, "ack", "V", "ack", "V", "ack", "V", "ack",
                                   "ping", "pong", *cursor_update, "stop"]
            assert frames == ([1, 2, 3, 4, 5] if capabilities else [1, 2, 3, 4])
    assert len(hosts) == len(identities) == 1


def test_swift_receiver_offline():
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert document["schema"] == 1
    verify_apple_sessions(document["sessions"])
