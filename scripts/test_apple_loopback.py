"""Run with python -m pytest scripts/test_apple_loopback.py on macOS."""
import os
from pathlib import Path
import subprocess
import time

from tests.test_office_server import service
from tests.test_office_session_v3 import setup


def test_swift_desktop(service):
    receiver, _, _, captures, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    displays, _ = setup(receiver)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder))
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen(["swift", "test", "--package-path", "ipad", "--filter",
                           "PCSessionTests.testPythonLoopback"], env=env, cwd=root) as child:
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
    assert not displays[0].calls[-1][2]
    assert captures[0].closed
    events = inputs[0].events
    assert dict(type="move_abs", x=12, y=30) in events
    assert dict(type="button", button=1, down=False) in events
    assert dict(type="text", text="输入😀") in events
    assert dict(type="key", code=65, down=True) in events
    assert dict(type="key", code=65, down=False) in events
    assert "first_render_ack_ms=" in (folder / "office.log").read_text()


def test_mac_receiver(tmp_path):
    import pytest
    from windows.pc_client import Peer, PeerError
    from windows.pc_desktop import Decoder, configuration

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

            with pytest.raises(PeerError, match="拒绝"):
                peer.prepare(check(1))
            peer.prepare(check(2))
            with peer.connect("adaptive-v3") as channel:
                channel.send(configuration("office"))
                assert channel.receive("ready")["codec"] == "adaptive-v3"
                assert channel.receive("state")["display"]
                decoder = Decoder()
                for expected in (1, 2):
                    seq, image, cursor = decoder.decode(*channel.packet())
                    assert seq == expected and image.size == (128, 64)
                    assert cursor == (17, 6, True)
                    channel.send(dict(type="ack", sequence=seq))
                channel.send(dict(type="pointer_button", button=1, down=True, x=37, y=12))
                channel.send(dict(type="stop"))
            assert child.wait(timeout=10) == 0
        finally:
            if child.poll() is None:
                child.terminate()
