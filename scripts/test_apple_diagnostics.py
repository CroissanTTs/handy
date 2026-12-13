"""Run the real Swift app model against scoped test fixtures. No live receiver or user identity."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import platform
import socket
import ssl
import subprocess
import time

import pytest

from scripts.test_apple_loopback import rotated_loopback_context
from tests.test_office_server import service
from tests.test_office_session_v3 import setup

pytestmark = pytest.mark.skipif(platform.system() != "Darwin", reason="Apple frameworks required")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def app_probe(tmp_path_factory):
    program = tmp_path_factory.mktemp("app-model") / "connection-check"
    build = ["swift", "build", "--package-path", "ipad"]
    subprocess.run(build + ["--target", "OfficeDisplayCore"], cwd=ROOT, check=True)
    products = Path(subprocess.check_output(build + ["--show-bin-path"], cwd=ROOT, text=True).strip())
    subprocess.run(["xcrun", "swiftc", "-target", platform.machine() + "-apple-macosx13.0",
                    "-parse-as-library", "-whole-module-optimization", "-D", "HANDY_ENTRY_CHECK",
                    "-I", products / "Modules", *sorted((products / "OfficeDisplayCore.build").glob("*.swift.o")),
                    *sorted((ROOT / "AppleApp" / "Handy").glob("*.swift")),
                    "scripts/MacConnectionCheck.swift", "-o", program], cwd=ROOT, check=True)
    return program


def drive(program, case, folder, port, receiver=None, seen=None):
    if receiver:
        assert receiver.host == "127.0.0.1" and receiver.port == port
    with subprocess.Popen([program, case, str(port)], cwd=folder) as child:
        try:
            deadline = time.monotonic() + 28
            marker = folder / "synthetic-check"
            while child.poll() is None and time.monotonic() < deadline:
                if receiver and marker.exists() and case != "approval":
                    for request in receiver.pc_pairs.reviews():
                        if request["address"] == "127.0.0.1" and request["check"] == marker.read_text():
                            assert receiver.pc_pairs.decide(request["id"], case != "denied", False)
                            marker.unlink()
                            break
                if seen and seen():
                    (folder / "input-seen").touch()
                    seen = None
                time.sleep(.01)
            assert child.wait(timeout=2) == 0
        finally:
            if child.poll() is None:
                child.terminate()


@pytest.mark.parametrize("case", ["address", "invalid_mode", "wrong_port", "refused", "silent"])
def test_no_listener(app_probe, tmp_path, case):
    # On macOS a bound TCP socket can silently drop SYNs. Close it for the refused case.
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        if case == "refused":
            unused.close()
        elif case == "silent":
            unused.listen(1)  # Complete TCP but never supply a TLS certificate.
        drive(app_probe, case, tmp_path, port)


def test_tls_failure(app_probe, tmp_path):
    # A TLS server with no certificate rejects the ClientHello before any PC handshake.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    with socket.socket() as server, ThreadPoolExecutor(max_workers=1) as worker:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(12)

        def reject():
            client, (host, _) = server.accept()
            with client:
                assert host == "127.0.0.1"
                client.settimeout(5)
                with pytest.raises(ssl.SSLError):
                    context.wrap_socket(client, server_side=True)

        refusal = worker.submit(reject)
        drive(app_probe, "tls", tmp_path, server.getsockname()[1])
        refusal.result(timeout=10)


@pytest.mark.parametrize("case", ["pin", "pin_port", "hello", "approval", "denied", "address_change", "rotated",
                                  "unauthorized", "first_frame", "success", "default_port", "permanent", "drop"])
def test_stages_and_temporary_identity(app_probe, service, monkeypatch, case):
    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    read, write = receiver._read, receiver._write
    proofs, pongs, viewers = [], [], []
    replacement = rotated_loopback_context(folder) if case == "rotated" else None

    async def receive(reader):
        value = await read(reader)
        if value["type"] == "pc_auth":
            proofs.append(value)
            if case == "unauthorized" and value["codec"] == "adaptive-v3":
                receiver.pc_pairs.remove(value["key"])
        elif value["type"] == "pong":
            pongs.append(True)
        elif value["type"] == "text" and case == "drop":
            viewers[-1].transport.abort()
        return value

    async def send(writer, lock, kind, value, *args, **kwargs):
        if kind == b"J":
            if case == "hello" and value["type"] == "hello":
                value = dict(value, host="0" * 64)
            if replacement and value["type"] == "paired":
                receiver._context = replacement
            if value["type"] == "ready":
                viewers.append(writer)
        return await write(writer, lock, kind, value, *args, **kwargs)

    async def keepalive_without_picture(writer, lock, encoder, closing, ready, view):
        await receiver._write(writer, lock, b"J", dict(type="ready", codec="adaptive-v3", tile=64,
                              width=80, height=80, fps_limit=60))
        await receiver._write(writer, lock, b"J", dict(type="state", width=80, height=80, display=True))
        while not closing.is_set():
            await receiver._write(writer, lock, b"J", dict(type="ping"))
            await asyncio.sleep(.05)

    monkeypatch.setattr(receiver, "_read", receive)
    monkeypatch.setattr(receiver, "_write", send)
    if case == "first_frame":
        monkeypatch.setattr(receiver, "_frames_v2", keepalive_without_picture)
    drive(app_probe, case, folder, receiver.port, receiver,
          lambda: any(e.get("text") == "SYNTHETIC" for target in inputs for e in target.events))
    expected = [] if case in ("pin", "pin_port", "hello") else ["pair"]
    if case in ("first_frame", "success", "default_port", "permanent", "drop", "unauthorized"):
        expected.append("adaptive-v3")
    assert [p["codec"] for p in proofs] == expected
    if len(expected) == 2:
        assert proofs[0]["key"] == proofs[1]["key"]
        assert proofs[0]["signature"] != proofs[1]["signature"]
    if case == "first_frame":
        assert len(pongs) >= 5
    if case not in ("success", "default_port", "permanent", "drop"):
        assert not captures
    if case in ("success", "default_port", "permanent"):
        events = [e for target in inputs for e in target.events]
        assert [e["down"] for e in events if e["type"] == "button"] == [True, False]
        assert [e["text"] for e in events if e["type"] == "text"] == ["SYNTHETIC"]


@pytest.mark.parametrize("case", ["pattern", "pattern_auto"])
def test_current_windows_pattern(app_probe, tmp_path, case):
    """Optional on the Apple branch. Run with the reviewed Windows fixture in an isolated checkout."""
    module = pytest.importorskip("tests.pc_synthetic_host", reason="Windows synthetic fixture required")
    receiver = module.SyntheticReceiver(tmp_path, "127.0.0.1", "127.0.0.1", 0)
    receiver.start()
    try:
        drive(app_probe, case, tmp_path, receiver.port, receiver,
              lambda: receiver.pattern.counts["text"] == 1 and receiver.tally["ack"] >= 2)
        assert receiver.pattern.cursor_position() == (73, 75)
        assert receiver.pattern.counts["button"] == 2
        assert receiver.pattern.counts["wheel"] == 2
        assert receiver.pattern.counts["text"] == 1
        assert receiver.tally["connections"] == receiver.tally["hello"] == receiver.tally["requests"] == 2
        assert receiver.tally["paired"] == receiver.tally["ready"] == 1
        assert receiver.tally["ack"] >= 2
        assert receiver.tally["failed"] == 0
        assert receiver.tally["fallback"] == 0
        assert (receiver.tally["H"] > 0) == (case == "pattern_auto")
    finally:
        receiver.stop()
