"""Run with python -m pytest scripts/test_apple_loopback.py on macOS."""
import asyncio
import base64
import hashlib
import json
import os
import struct
from pathlib import Path
import subprocess
import time

import pytest

from tests.test_office_server import service
from tests.test_office_session_v3 import setup


def run_swift_client(service, case, env):
    receiver, _, _, captures, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen(["swift", "test", "--package-path", "ipad", "--filter",
                           case], env=env, cwd=root) as child:
        try:
            deadline = time.monotonic() + 90
            while child.poll() is None and time.monotonic() < deadline:
                check = folder / "synthetic-check"
                if check.exists():
                    for item in receiver.pc_pairs.reviews():
                        if item["address"] == "127.0.0.1" and item["check"] == check.read_text():
                            assert not captures and not inputs
                            assert receiver.pc_pairs.decide(item["id"], True)
                            check.unlink()
                            break
                time.sleep(.02)
            assert child.wait(timeout=2) == 0
        finally:
            if child.poll() is None:
                child.terminate()


def test_swift_files(service):
    receiver, _, _, captures, inputs, _, folder = service
    env = dict(os.environ, HANDY_FILE_PORT=str(receiver.port), HANDY_FILE_TEST_DIR=str(folder),
               HANDY_FILE_PIN=hashlib.sha256((folder / "host.der").read_bytes()).hexdigest())
    run_swift_client(service, "PCFileTests.testPythonFileChannel", env)
    assert not captures and not inputs
    assert (folder / "Transfers" / "中文 空格.dat").read_bytes() == bytes(i % 251 for i in range(151257))
    assert (folder / "Transfers" / "empty (1).bin").read_bytes() == b""


def test_swift_desktop(service):
    receiver, _, _, captures, inputs, _, folder = service
    displays, _ = setup(receiver)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder))
    run_swift_client(service, "PCSessionTests.testPythonLoopback", env)
    assert not displays[0].calls[-1][2]
    assert captures[0].closed
    events = inputs[0].events
    assert dict(type="move_abs", x=12, y=30) in events
    assert dict(type="button", button=1, down=False) in events
    assert dict(type="text", text="输入😀") in events
    assert dict(type="key", code=65, down=True) in events
    assert dict(type="key", code=65, down=False) in events
    assert "first_render_ack_ms=" in (folder / "office.log").read_text()


@pytest.mark.parametrize("damage", [False, True])
def test_swift_video(service, monkeypatch, damage):
    """Replay Windows encoder output over a real PC TLS socket. Never start a capture."""
    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    path = Path(__file__).resolve().parents[1] / "docs/protocol/pc-v3-video.json"
    packets = json.loads(path.read_text(encoding="utf-8"))["packets"]
    received = []
    original_read = receiver._read

    async def read(reader):
        message = await original_read(reader)
        if message["type"] in ("video_error", "ack", "stop"):
            received.append(message)
        return message

    async def replay(writer, lock, encoder, closing, ready, view):
        assert view.config["strategy"] == "auto" and view.config["video"] and not view.config["adapt"]
        await receiver._write(writer, lock, b"J", dict(type="ready", width=1280, height=720,
                              tile=64, fps_limit=60, codec="adaptive-v3", platform="windows",
                              capabilities=["input", "files-v1", "h264"]))
        size = None
        for item in packets:
            if size != item["size"]:
                size = item["size"]
                await receiver._write(writer, lock, b"J", dict(type="state", width=size[0], height=size[1],
                                      display=True, adapted=False, reason="user_changed"))
            sequence = item["sequence"]
            wire = base64.b64decode(item["wire_base64"], validate=True)
            body = wire[5:-1] if damage and sequence == 2 else wire[5:]

            def register():
                encoder.policy.sent(sequence, len(body) + 5)
                ready.set()

            await receiver._write(writer, lock, wire[4:5], body, queued=register)
            if damage and sequence in (3, 4, 5):
                continue  # Simulate frames already in flight at the time of video_error.
            expected = dict(type="video_error") if damage and sequence == 2 else dict(type="ack", sequence=sequence)
            deadline = time.monotonic() + 4
            while expected not in received and time.monotonic() < deadline:
                await asyncio.sleep(.005)
            assert expected in received
        await closing.wait()

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_frames_v2", replay)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_AVC_DAMAGE=str(int(damage)))
    run_swift_client(service, "PCSessionTests.testPythonVideo", env)
    expected = [dict(type="ack", sequence=i) for i in range(1, 7)]
    if damage:
        expected[1:5] = [dict(type="video_error")]
    assert received == [*expected, dict(type="stop")]
    assert not captures
    # v3 releases only this input owner, not the shared OS target.
    deadline = time.monotonic() + 2
    while receiver._collaborators and time.monotonic() < deadline:
        time.sleep(.01)
    assert not receiver._collaborators and all(not target.events for target in inputs)


def test_mac_receiver(tmp_path, monkeypatch):
    from tests.test_apple_interop_fixture import verify_apple_sessions
    from windows import pc_client, pc_pairing
    from windows.pc_client import Peer, PeerError
    from windows.pc_desktop import Decoder, configuration

    # Limit the recording to labelled test connections. No real machine name, files or credentials.
    sessions = []
    scenario = None

    class SyntheticChannel(pc_client.Channel):
        def __init__(self, sock):
            super().__init__(sock)
            self.case = None
            if scenario:
                self.case = dict(scenario=scenario, events=[])
                sessions.append(self.case)

        def send(self, value):
            super().send(value)
            if self.case:
                if value["type"] == "pc_auth":
                    assert value["name"] == "Handy Loopback"
                    self.case["codec"] = value["codec"]
                    if value["codec"] == "pair":
                        self.case["check"] = pc_pairing.check_code(value)
                self.case["events"].append(dict(direction="client_to_host", kind="J", message=value))

        def packet(self):
            kind, value = super().packet()
            if self.case:
                event = dict(direction="host_to_client", kind=kind.decode("ascii"))
                if kind == b"J":
                    event["message"] = value
                else:
                    wire = struct.pack("!I", len(value)+1) + kind + value
                    event["wire_base64"] = base64.b64encode(wire).decode("ascii")
                self.case["events"].append(event)
            return kind, value

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    monkeypatch.setattr(pc_client, "Channel", SyntheticChannel)
    env = dict(os.environ, HANDY_REVERSE_TEST_DIR=str(tmp_path))
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen(["swift", "test", "--package-path", "ipad", "--filter",
                           "MacReceiverTests.testWindowsClient"], env=env, cwd=root) as child:
        try:
            deadline = time.monotonic() + 90
            port = tmp_path / "port"
            while not port.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            peer = Peer(tmp_path / "synthetic", "127.0.0.1", int(port.read_text()))

            def check(index):
                def note(message):
                    if message.startswith("请在对方电脑核对 "):
                        (tmp_path / f"check-{index}").write_text(message.split("核对 ")[1][:14])
                return note

            scenario = "pair_denied"
            with pytest.raises(PeerError, match="拒绝"):
                peer.prepare(check(1))
            scenario = "pair_allowed"
            peer.prepare(check(2))
            scenario = "files_list"
            assert peer.listing() == ([], False)
            scenario = None
            for name, data in [("合成 文档.dat", bytes(i % 253 for i in range(152437))), ("empty.bin", b"")]:
                file = tmp_path / name
                file.write_bytes(data)
                assert peer.upload(file, lambda *_: None) == name
                assert peer.upload(file, lambda *_: None) != name
                received = peer.download(name, tmp_path, lambda *_: None)
                assert received != file and received.read_bytes() == file.read_bytes() == data
            for chunk, declared in [(b"abc", 3), (b"", 65537)]:
                with peer.connect("files-v1") as bad:
                    bad.send(dict(type="upload", name="bad", size=declared))
                    bad.receive("accept")
                    bad.sock.sendall(struct.pack("!I", declared) + chunk)
                    if chunk:
                        bad.sock.sendall(bytes(4))
                        bad.send(dict(type="finish", size=3, sha256="0"*64))
                    with pytest.raises(PeerError):
                        bad.receive("saved")
            assert len(peer.listing()[0]) == 4
            assert len(list((tmp_path / "shared").iterdir())) == 4
            scenario = "display_stop"
            with peer.connect("adaptive-v3") as channel:
                scenario = None
                channel.send(configuration("office"))
                ready = channel.receive("ready")
                assert ready["codec"] == "adaptive-v3" and ready["platform"] == "macos"
                assert ready["capabilities"] == ["input", "files-v1"]
                assert ready["fps_limit"] == 24
                assert channel.receive("state")["display"]
                decoder = Decoder()
                for expected in (1, 2, 3, 4):
                    seq, image, cursor = decoder.decode(*channel.packet())
                    assert seq == expected and image.size == (128, 64)
                    assert cursor == ((17, 6, True) if seq == 1 else (37, 12, True))
                    if expected == 1:
                        channel.send(dict(type="pointer_button", button=1, down=True, x=37, y=12))
                        # Legacy Windows viewers send config again even when reconfigure is absent.
                        channel.send(configuration("video", adapt=True, rate=512))
                        channel.send(dict(type="video_error"))
                        with pytest.raises(PeerError, match="剪贴板"):
                            peer.connect("clipboard-v1")
                    channel.send(dict(type="ack", sequence=seq))
                channel.receive("ping")
                channel.send(dict(type="pong"))
                kind, body = channel.packet()
                assert kind == b"F" and len(body) == 19
                seq, next_image, cursor = decoder.decode(kind, body)
                assert seq == 5 and cursor == (82, 23, True)
                assert next_image.tobytes() == image.tobytes()
                # A separate file socket must not disconnect the viewer.
                assert len(peer.listing()[0]) == 4
                channel.send(dict(type="ack", sequence=5))
                channel.send(dict(type="stop"))
            assert child.wait(timeout=10) == 0
            verify_apple_sessions(sessions)
            if os.environ.get("HANDY_PRINT_APPLE_FIXTURE") == "1":
                print("HANDY_APPLE_SESSIONS=" + json.dumps(sessions, separators=(",", ":")))
        finally:
            if child.poll() is None:
                child.terminate()
