"""Run the real Swift app model against scoped test fixtures. No live receiver or user identity."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
import ssl
import struct
import subprocess
import time

import pytest

from scripts.apple_build_objects import core_objects
from scripts.test_apple_loopback import rotated_loopback_context
from tests.test_office_server import service
from tests.test_office_session_v3 import setup

pytestmark = pytest.mark.skipif(platform.system() != "Darwin", reason="Apple frameworks required")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def app_probe(tmp_path_factory, request):
    program = tmp_path_factory.mktemp("app-model") / "connection-check"
    request.addfinalizer(lambda: program.unlink(missing_ok=True))
    build = ["swift", "build", "-j", "1", "-Xswiftc", "-j1", "--package-path", "ipad"]
    subprocess.run(build + ["--target", "OfficeDisplayCore"], cwd=ROOT, check=True)
    products = Path(subprocess.check_output(build + ["--show-bin-path"], cwd=ROOT, text=True).strip())
    runtime = ROOT / "ipad/Vendor/HandyWhisperRuntime.xcframework/macos-arm64_x86_64"
    libraries = []
    if runtime.is_dir():
        libraries = ["-I", runtime / "Headers", runtime / "libHandyWhisperRuntime.a", "-lc++", "-lz",
                     "-framework", "Accelerate", "-framework", "CoreML",
                     "-framework", "AudioToolbox", "-framework", "CoreAudio"]
    target = platform.machine() + ("-apple-macosx13.4" if libraries else "-apple-macosx13.0")
    subprocess.run(["xcrun", "swiftc", "-j", "1", "-num-threads", "1", "-target", target,
                    "-parse-as-library", "-whole-module-optimization", "-D", "HANDY_ENTRY_CHECK",
                    "-I", products / "Modules", *core_objects(products),
                    *libraries, *sorted((ROOT / "AppleApp" / "Handy").glob("*.swift")),
                    "scripts/MacConnectionCheck.swift", "-o", program], cwd=ROOT, check=True)
    return program


def drive(program, case, folder, port, receiver=None, seen=None, closed=None, clipboard=False):
    if receiver:
        assert receiver.host == "127.0.0.1" and receiver.port == port
    with subprocess.Popen([program, case, str(port)], cwd=folder) as child:
        try:
            deadline = time.monotonic() + (38 if case.startswith("compare_") else 28)
            marker = folder / "synthetic-check"
            while child.poll() is None and time.monotonic() < deadline:
                if receiver and marker.exists() and case != "approval":
                    for request in receiver.pc_pairs.reviews():
                        if request["address"] == "127.0.0.1" and request["check"] == marker.read_text():
                            if case.startswith("file_"):
                                from windows.pc_pairing import Access
                                assert receiver.pc_pairs.decide(request["id"], True, access=Access(view=False, files=True))
                            else:
                                assert receiver.pc_pairs.decide(request["id"], case != "denied", clipboard)
                            marker.unlink()
                            break
                if seen and seen():
                    (folder / "input-seen").touch()
                    seen = None
                if closed and closed():
                    (folder / "session-closed").touch()
                    closed = None
                time.sleep(.01)
            assert child.wait(timeout=2) == 0
            assert closed is None, "Probe exited before receiver shutdown"
        finally:
            if child.poll() is None:
                child.terminate()


def observe_visit(server, received, saved, monkeypatch):
    original = server._read

    async def read(reader):
        message = await original(reader)
        if message.get("type") == "pc_auth":
            received.append((message["codec"], message["name"], message["key"] == saved))
        return message

    monkeypatch.setattr(server, "_read", read)


def regular_after_visit(previous, folder, port, key, received, bindings, monkeypatch):
    # Preserve the ephemeral loopback bind policy, the OS-assigned port
    # and the TLS identity. Stop before enumerating any ordinary folder.
    server = type(previous)(folder, host=previous.host, port=0, capture_factory=previous.capture_factory,
                            input_factory=previous.input_factory)
    server.port = port
    observe_visit(server, received, key, monkeypatch)

    def refuse(cert, codec):
        bindings.append((codec, cert == bytes.fromhex(key)))
        raise PermissionError("Unexpected ordinary file lease")

    monkeypatch.setattr(server.file_grants, "bind", refuse)
    server.start()
    return server


@pytest.mark.parametrize("scenario", [
    "view", "control", "files", "changed", "changed_files", "missing", "wrong_pin", "ordinary", "expired", "revoked",
    "stopped", "control_files", "view_extra", "control_extra", "live_revoked", "live_expired",
])
def test_selected_host_visit(app_probe, service, monkeypatch, scenario):
    if os.environ.get("HANDY_PC_RC28_FIXTURE") != "1":
        pytest.skip("Requires a reviewed Windows RC 28 selected receiver")
    exercise_selected_host(app_probe, service, monkeypatch, scenario)


@pytest.mark.parametrize("scenario", ["legacy", "legacy_files"])
def test_selected_visit_legacy(app_probe, service, monkeypatch, scenario):
    if os.environ.get("HANDY_PC_RC27_FIXTURE") != "1" or os.environ.get("HANDY_PC_RC28_FIXTURE") == "1":
        pytest.skip("Requires the reviewed RC 27 peer without Apple selected support")
    exercise_selected_host(app_probe, service, monkeypatch, scenario)


def exercise_selected_host(app_probe, service, monkeypatch, scenario):
    """Prove the visit stays distinct even with the same host, port, TLS identity and durable key."""
    from windows import pc_share
    from windows.pc_pairing import Access

    previous, _, _, _, inputs, _, folder = service
    assert previous.host == "127.0.0.1" and not previous.pc_pairs.devices()
    setup(previous)
    file_case = scenario in ("files", "expired", "revoked", "stopped", "changed_files", "legacy_files")
    control = scenario in ("control", "control_files", "control_extra", "live_revoked", "live_expired")
    extra = scenario in ("view_extra", "control_extra")
    files = file_case or scenario == "control_files" or extra
    termination = scenario.removeprefix("live_")
    guest = ordinary = None
    seen, later, regular_grants = [], [], []
    requests = []
    label = "Handy Apple/Selected-v1"

    def switch():
        nonlocal guest, ordinary
        if not (folder / "select").exists():
            return False
        key, = previous.pc_pairs.devices()
        requests.append(key)
        previous.stop()
        if scenario == "ordinary":
            ordinary = regular_after_visit(previous, folder, previous.port, key, seen, regular_grants, monkeypatch)
            port = ordinary.port
        else:
            guest = pc_share.OneSessionReceiver(
                folder, previous.host, previous.host, selected=key,
                scope=Access(view=not file_case, control=control or extra, files=files, clipboard=extra),
                seconds=2 if termination == "expired" else 420,
                file_scope="write" if extra else "folder-read" if files else "off", port=0,
                capture_factory=previous.capture_factory, input_factory=previous.input_factory)
            (folder / "Transfers").mkdir(exist_ok=True)
            (folder / "Transfers" / "visit.txt").write_bytes(b"synthetic")
            observe_visit(guest, seen, key, monkeypatch)
            guest.start()
            port = guest.port
        (folder / "next-port").write_text(str(port))
        (folder / "next-port").rename(folder / "selected-port")
        return True

    def checkpoint():
        nonlocal ordinary
        if guest is None:
            return False
        if not file_case:
            if not (folder / "input-attempt").exists():
                return False
            if control and not any(e.get("text") == "SYNTHETIC-VISIT" for s in inputs for e in s.events):
                return False
            if not scenario.startswith("live_"):
                return True
        elif not (folder / "switch-regular").exists():
            return False
        if termination == "revoked":
            guest.pc_pairs.remove(requests[0])
        if termination in ("expired", "revoked"):
            assert guest.ended.wait(5), "The selected receiver did not stop"
            assert guest.reason == termination
        port = guest.port
        guest.stop()
        if file_case and scenario != "stopped":
            ordinary = regular_after_visit(previous, folder, port, requests[0], later, regular_grants, monkeypatch)
        return True

    valid = control or scenario in ("view", "view_extra", "files", "expired", "revoked", "stopped")
    try:
        drive(app_probe, "guest_selected_" + scenario, folder, previous.port, previous, seen=switch,
              closed=checkpoint if valid else None)
        assert len(requests) == 1
        channels = ([] if scenario in ("missing", "wrong_pin") else ["files-v2"] if file_case
                    else ["adaptive-v4", "input-v1"] if control else ["adaptive-v4"])
        if scenario == "control_files":
            channels.append("files-v2")
        assert seen == [(codec, label, not scenario.startswith("changed")) for codec in channels]
        assert later == ([("files-v2", label, True)] if file_case and valid and scenario != "stopped" else [])
        assert not regular_grants and not previous.pc_pairs.reviews()
        assert len(previous.pc_pairs.devices()) == (0 if termination == "revoked" else 1)
        events = [e.get("text") for s in inputs for e in s.events]
        assert events == (["SYNTHETIC-VISIT"] if control else [])
    finally:
        if guest is not None:
            guest.stop()
        if ordinary is not None:
            ordinary.stop()


def test_guest_saved_host_isolation(app_probe, service, monkeypatch):
    """A temporary file page must not inherit the key when normal sharing returns."""
    if os.environ.get("HANDY_PC_RC9_FIXTURE") != "1":
        pytest.skip("Requires Windows RC 9")
    from windows import pc_share
    from windows.pc_pairing import Access

    previous, _, _, _, inputs, _, folder = service
    assert previous.host == "127.0.0.1" and not previous.pc_pairs.devices()
    setup(previous)
    guest = ordinary = None
    seen, ordinary_requests, bindings = [], [], []

    def switch():
        nonlocal guest
        if not (folder / "select").exists():
            return False
        previous.stop()
        key, = previous.pc_pairs.devices()
        guest = pc_share.OneSessionReceiver(
            folder, previous.host, previous.host, selected=None, scope=Access(view=False, files=True),
            seconds=420, file_scope="folder-read", port=0, capture_factory=previous.capture_factory,
            input_factory=previous.input_factory)
        (folder / "Transfers").mkdir(exist_ok=True)
        (folder / "Transfers" / "visit.txt").write_bytes(b"synthetic")
        observe_visit(guest, seen, key, monkeypatch)
        guest.start()
        (folder / "next-port").write_text(str(guest.port))
        (folder / "next-port").rename(folder / "selected-port")
        return True

    def review_and_restart():
        nonlocal ordinary
        if guest is None:
            return False
        marker = folder / "guest-check"
        if marker.exists():
            for item in guest.pc_pairs.reviews():
                if item["address"] == "127.0.0.1" and item["check"] == marker.read_text():
                    assert guest.pc_pairs.decide(item["id"], True)
                    marker.unlink()
                    break
        if not (folder / "switch-regular").exists():
            return False
        port = guest.port
        guest.stop()
        key, = previous.pc_pairs.devices()
        ordinary = regular_after_visit(previous, folder, port, key, ordinary_requests, bindings, monkeypatch)
        return True

    try:
        drive(app_probe, "guest_saved_host", folder, previous.port, previous, seen=switch, closed=review_and_restart)
        assert guest and guest.pc_pairs.closed and ordinary
        assert seen == [("pair", "Handy Apple Guest", False), ("files-v2", "Handy Apple Guest", False)]
        assert ordinary_requests == [("files-v2", "Handy Apple Guest", False)]
        assert not bindings and not ordinary.pc_pairs.reviews()
        assert not any(item.events for item in inputs)
        assert len(previous.pc_pairs.devices()) == 1
    finally:
        if guest is not None:
            guest.stop()
        if ordinary is not None:
            ordinary.stop()


@pytest.mark.parametrize("role", ["view", "control", "files", "clipboard"])
def test_guest_entry(app_probe, service, monkeypatch, role):
    if os.environ.get("HANDY_GUEST_FIXTURE") != "1":
        pytest.skip("Requires a reviewed Windows temporary sharing fixture")
    from scripts.test_apple_loopback import exercise_guest

    def run(active):
        receiver, *_, folder = active
        drive(app_probe, "guest_" + role, folder, receiver.port, receiver)

    exercise_guest(service, monkeypatch, role, run, explicit=True, mixed=mixed_selection)


def test_two_way_saved_apple_pairing(app_probe, tmp_path):
    """Exercise both Apple roles together on an anonymous in-memory loopback host."""
    subprocess.run([app_probe, "receiver_pairing"], check=True, cwd=tmp_path, timeout=30)


@pytest.mark.parametrize("case", ["shortcuts", "address", "invalid_mode", "wrong_port", "refused", "silent",
                                  "probe_changed", "probe_refused", "probe_unanswered", "probe_silent", "probe_cancel",
                                  "compare_changed", "compare_preference_changed", "compare_refused",
                                  "compare_unanswered", "compare_cancel"])
def test_no_listener(app_probe, tmp_path, case):
    # On macOS a bound TCP socket can silently drop SYNs. Close it for the refused case.
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        if case in ("refused", "probe_refused", "compare_refused"):
            unused.close()
        elif case in ("silent", "probe_silent", "probe_cancel"):
            unused.listen(1)  # Complete TCP but never supply a TLS certificate.
        drive(app_probe, case, tmp_path, port)
        if case in ("probe_silent", "probe_cancel"):
            unused.settimeout(2)
            with unused.accept()[0] as accepted:
                if case == "probe_silent":
                    assert accepted.recv(1) == b"\x16"  # TLS ClientHello


def accept_plain(listener):
    client, (peer, _) = listener.accept()
    with client:
        assert peer == "127.0.0.1"
        client.settimeout(2)
        assert client.recv(1) == b""  # First connection closes without even a TLS ClientHello.


@pytest.mark.parametrize("case", ["compare_silent", "compare_cancel_tls"])
def test_comparison_no_certificate(app_probe, tmp_path, case):
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as worker:
        listener.bind(("127.0.0.1", 0))
        listener.listen(3)
        listener.settimeout(5)

        def collect():
            accept_plain(listener)
            with listener.accept()[0] as client:
                client.settimeout(14)
                assert client.recv(1) == b"\x16"
                (tmp_path / "handshake-seen").touch()
                while client.recv(16384):
                    pass

        result = worker.submit(collect)
        drive(app_probe, case, tmp_path, listener.getsockname()[1])
        result.result(timeout=5)
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()


@pytest.mark.parametrize("case", ["tls", "probe_tls", "compare_tls"])
def test_tls_failure(app_probe, tmp_path, case):
    # A TLS server with no certificate rejects the ClientHello before any PC handshake.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    with socket.socket() as server, ThreadPoolExecutor(max_workers=1) as worker:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(12)

        def reject():
            if case == "compare_tls":
                accept_plain(server)
            client, (host, _) = server.accept()
            with client:
                assert host == "127.0.0.1"
                client.settimeout(5)
                with pytest.raises(ssl.SSLError):
                    context.wrap_socket(client, server_side=True)

        refusal = worker.submit(reject)
        drive(app_probe, case, tmp_path, server.getsockname()[1])
        refusal.result(timeout=10)
        server.setblocking(False)
        with pytest.raises(BlockingIOError):
            server.accept()


@pytest.mark.parametrize("case", ["compare_early_close", "compare_after_cert", "compare_before_hello"])
def test_comparison_tls_milestones(app_probe, service, case):
    _, _, _, captures, inputs, _, folder = service
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "credentials/cert.pem", folder / "credentials/key.pem")
    if case == "compare_after_cert":
        # TLS 1.2 requests a client certificate after the server's leaf was presented.
        # Handy has no TLS client identity and must not retry with other credentials.
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
    with socket.socket() as server, ThreadPoolExecutor(max_workers=1) as worker:
        server.bind(("127.0.0.1", 0))
        server.listen(3)
        server.settimeout(5)

        def respond():
            accept_plain(server)
            client, (peer, _) = server.accept()
            assert peer == "127.0.0.1"
            with client:
                client.settimeout(5)
                if case == "compare_early_close":
                    assert client.recv(1) == b"\x16"
                    return
                if case == "compare_after_cert":
                    with pytest.raises(ssl.SSLError, match="PEER_DID_NOT_RETURN_A_CERTIFICATE"):
                        context.wrap_socket(client, server_side=True)
                    return
                with context.wrap_socket(client, server_side=True) as channel:
                    # Read through TLS. Socket shutdown would expose an encrypted
                    # close alert to recv() as if it were application data.
                    channel.settimeout(.25)
                    with pytest.raises(socket.timeout):
                        channel.recv(1)
                    channel.settimeout(5)
                    channel.unwrap().close()

        result = worker.submit(respond)
        drive(app_probe, case, folder, server.getsockname()[1])
        result.result(timeout=7)
        server.setblocking(False)
        with pytest.raises(BlockingIOError):
            server.accept()
    assert not captures and not inputs and not (folder / "synthetic-check").exists()


@pytest.mark.parametrize("case", ["probe_hello", "probe_host", "probe_nonce", "probe_header",
                                  "probe_partial", "probe_wait", "compare_hello", "compare_host"])
def test_read_only_hello(app_probe, service, case):
    _, _, _, captures, inputs, _, folder = service
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "credentials/cert.pem", folder / "credentials/key.pem")
    host = hashlib.sha256((folder / "host.der").read_bytes()).hexdigest()
    hello = dict(type="hello", host="0"*64 if case.endswith("_host") else host,
                 nonce="!"*43 if case == "probe_nonce" else "A"*43)
    data = b"J" + json.dumps(hello).encode()
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as worker:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)

        def respond():
            if case.startswith("compare_"):
                accept_plain(listener)
            client, (peer, _) = listener.accept()
            assert peer == "127.0.0.1"
            client.settimeout(14)
            with context.wrap_socket(client, server_side=True) as channel:
                if case == "probe_header":
                    channel.sendall(struct.pack("!I", 65536) + b"J")
                elif case == "probe_partial":
                    channel.sendall(struct.pack("!I", len(data)) + data[:8])
                    channel.shutdown(socket.SHUT_WR)
                    return
                elif case != "probe_wait":
                    channel.sendall(struct.pack("!I", len(data)) + data)
                assert channel.recv(1) == b""  # No pc_auth or other application bytes.

        result = worker.submit(respond)
        drive(app_probe, case, folder, listener.getsockname()[1])
        result.result(timeout=6)
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()
    assert not captures and not inputs and not (folder / "synthetic-check").exists()


@pytest.mark.parametrize("case, expected", [("probe_hello", 1), ("compare_hello", 2), ("compare_preferred", 2)])
def test_probe_against_handycheck(app_probe, tmp_path, case, expected):
    module = pytest.importorskip("tests.pc_synthetic_host", reason="Windows synthetic fixture required")
    stages = []

    class Receiver(module.SyntheticReceiver):
        def _log(self, event):
            super()._log(event)
            if event.startswith(("session_failed", "session_rejected")):
                stages.append(self.last_stage)

    receiver = Receiver(tmp_path, "127.0.0.1", "127.0.0.1", 0)
    receiver.start()
    try:
        drive(app_probe, case, tmp_path, receiver.port)
        deadline = time.monotonic() + 2
        while len(stages) < expected and time.monotonic() < deadline:
            time.sleep(.01)
        # The two sessions can finish in either order on the server.
        assert sorted(stages) == (["auth", "tls"] if expected == 2 else ["auth"])
        assert receiver.tally["connections"] == expected
        assert receiver.tally["hello"] == 1
        assert not receiver.tally["filtered"] and not receiver.tally["accept_errors"]
        assert not any(receiver.tally[k] for k in ("requests", "paired", "ready", "ack", "media_bytes"))
        assert not receiver.pc_pairs.reviews() and not receiver.pattern.counts
    finally:
        receiver.stop()


def test_tcp_ready_can_precede_handycheck_peer_filter(app_probe, tmp_path):
    module = pytest.importorskip("tests.pc_synthetic_host", reason="Windows synthetic fixture required")
    arrivals = []

    class Receiver(module.SyntheticReceiver):
        async def _connection(self, raw):
            assert raw.getpeername()[0] == "127.0.0.1"
            arrivals.append(True)
            # Let the client observe the TCP handshake before the application rejects the peer.
            await asyncio.sleep(.1)
            await super()._connection(raw)

    receiver = Receiver(tmp_path, "127.0.0.1", "127.0.0.2", 0)
    receiver.start()
    try:
        drive(app_probe, "compare_filtered", tmp_path, receiver.port)
        assert len(arrivals) == 2
        assert not any(receiver.tally[k] for k in ("connections", "hello", "requests", "paired", "ack"))
        if hasattr(module.OfficeReceiver, "_accept_socket"):  # HandyCheck r3
            assert receiver.tally["filtered"] == 2 and receiver.tally["accept_errors"] == 0
        assert not receiver.pc_pairs.reviews() and not receiver.pattern.counts
    finally:
        receiver.stop()


def test_handycheck_retries_accept_between_plain_and_secure(app_probe, tmp_path):
    module = pytest.importorskip("tests.pc_synthetic_host", reason="Windows synthetic fixture required")
    if not hasattr(module.OfficeReceiver, "_accept_socket"):
        pytest.skip("Requires the HandyCheck r3 listener")

    class Receiver(module.SyntheticReceiver):
        accepts = 0
        interruptions = 0

        async def _accept_socket(self, loop):
            # In every other comparison fail once between plain TCP and TLS.
            # The same receiver must continue accepting without restarting.
            if self.accepts == 4 * self.interruptions + 1:
                self.interruptions += 1
                raise ConnectionResetError()
            raw = await super()._accept_socket(loop)
            self.accepts += 1
            return raw

    receiver = Receiver(tmp_path, "127.0.0.1", "127.0.0.1", 0)
    receiver.start()
    try:
        for count in range(1, 25):
            # Both route preferences see six ordinary and six interrupted comparisons.
            case = "compare_preferred" if count % 4 in (2, 3) else "compare_hello"
            drive(app_probe, case, tmp_path, receiver.port)
            assert not receiver._accept_task.done()
            assert receiver.tally["accept_errors"] == receiver.interruptions == (count + 1) // 2
            assert receiver.tally["connections"] == receiver.accepts == count * 2
            assert receiver.tally["hello"] == count
            assert not any(receiver.tally[k] for k in ("filtered", "requests", "paired", "ready", "ack", "media_bytes"))
            assert not receiver.pc_pairs.reviews() and not receiver.pattern.counts
    finally:
        receiver.stop()


class SyntheticLocalFiles:
    """The scratch host chooses the sole pre-paired test peer. No client grants."""
    def __init__(self, receiver, folder, monkeypatch, case):
        from windows import file_grants, file_transfer
        assert receiver.host == "127.0.0.1" and receiver.data == folder
        self.receiver, self.folder = receiver, folder
        self.phase, self.files = "initial", []
        self.case, self.saved = case, []
        monkeypatch.setattr(receiver, "file_grants", file_grants.RememberedGrants(folder))
        volume, readonly = folder / "scratch", folder / "readonly"
        self.documents = volume / "项目"
        self.documents.mkdir(parents=True)
        readonly.mkdir()
        (self.documents / "样本.bin").write_bytes(b"read-me")
        if case == "file_withdrawn":
            (folder / "second.bin").write_bytes(b"second")
            (folder / "third.bin").write_bytes(b"third")
        if case == "file_batch":
            (volume / "样本.bin").write_bytes(b"another")
            (volume / "changed.bin").write_bytes(b"listed")
            (folder / "other").mkdir()
            (folder / "other/upload.bin").write_bytes(bytes(65537))
        (folder / "received").mkdir()
        (folder / "upload.bin").write_bytes(b"from-apple")
        monkeypatch.setattr(file_transfer, "_device_roots", lambda: {"V": (volume, True), "R": (readonly, False)})

    def received(self, value):
        from windows import file_grants
        kind = value["type"]
        if kind == "pc_auth" and value["codec"] == "files-v2":
            # Only the fixture changes the local permission, before the
            # next fresh channel. Never use a peer-supplied name or key.
            if self.phase in ("initial", "downloaded"):
                peer, = [p for p in file_grants.paired_devices(self.receiver) if isinstance(p.cert, bytes)]
                write = self.case != "permanent" or self.phase == "downloaded"
                file_grants.authorize_device(self.receiver, peer, writable=write, seconds=None)
                self.receiver.file_grants.disconnect()
                self.receiver.file_grants = file_grants.RememberedGrants(self.folder)
                self.phase = "write" if write else "read"
            elif self.phase == "saved":
                self.receiver.file_grants.revoke()
                self.phase = "withdrawn"
        elif kind in ("roots", "list", "download", "upload"):
            self.files.append((kind, value.get("root")))
            if kind == "download" and value["name"] == "changed.bin":
                (self.folder / "scratch/changed.bin").write_bytes(b"changed after the listing")

    def sending(self, value):
        if value["type"] == "finish" and self.phase == "read":
            self.phase = "downloaded"
        elif value["type"] == "saved":
            assert self.phase == "write"
            self.saved.append(value["name"])
            if self.case != "file_batch" or len(self.saved) == 2:
                self.phase = "saved"

    def verify(self):
        assert self.phase == "withdrawn" and not self.receiver.file_grants.entries()
        if self.case == "file_withdrawn":
            assert self.saved == ["upload.bin"]
            assert self.files == [("roots", None), ("list", "transfer"),
                                  ("upload", "transfer"), ("list", "transfer")]
            assert sorted(p.name for p in (self.folder / "Transfers").iterdir()) == ["example.txt", "upload.bin"]
            assert (self.folder / "Transfers/upload.bin").read_bytes() == b"from-apple"
            # The second authentication sees a narrower scope and sends no upload.
            return len(self.files) + 1
        expected = [("roots", None), ("list", "V"), ("list", "V")]
        if self.case == "file_batch":
            expected += [("list", "V"), ("download", "V"), ("download", "V"), ("download", "V"),
                         ("list", "V"), ("upload", "V")]
            assert self.saved == ["upload.bin", "upload (1).bin"]
            assert (self.documents / "upload (1).bin").read_bytes() == bytes(65537)
            assert (self.folder / "received/样本 (1).bin").read_bytes() == b"another"
        else:
            expected += [("download", "V"), ("roots", None), ("list", "R"),
                         ("roots", None), ("list", "V"), ("list", "V")]
            assert self.saved == ["upload.bin"]
        assert self.files == expected + [("upload", "V"), ("list", "transfer")]
        assert len(list((self.folder / "received").iterdir())) == (2 if self.case == "file_batch" else 1)
        assert (self.folder / "received/样本.bin").read_bytes() == b"read-me"
        assert (self.documents / "upload.bin").read_bytes() == b"from-apple"
        assert not list((self.folder / "readonly").iterdir())
        assert sorted(p.name for p in (self.folder / "Transfers").iterdir()) == ["example.txt"]
        # The old location is refused after authentication, before a new list.
        return len(self.files) + 1


def mixed_selection(clipboard, text_guard):
    """Run Windows' real format checks against an in-memory clipboard with both formats."""
    from unittest.mock import MagicMock, patch
    from windows import pc_clipboard

    user = MagicMock()
    user.CreateWindowExW.return_value = user.OpenClipboard.return_value = 1
    user.IsClipboardFormatAvailable.side_effect = lambda fmt: fmt in (13, 15)
    user.GetClipboardData.side_effect = AssertionError("Enumerated clipboard data before rejecting files")
    api = MagicMock(wraps=pc_clipboard.c)
    api.WinDLL = MagicMock(side_effect=[user, MagicMock()])
    with patch.object(pc_clipboard, "c", api):
        try:
            return clipboard(text_guard=text_guard)
        finally:
            user.IsClipboardFormatAvailable.assert_called_once_with(15)
            user.GetClipboardData.assert_not_called()
            user.CloseClipboard.assert_called_once_with()


@pytest.mark.parametrize("case", ["pin", "pin_port", "pin_preferred", "hello", "approval", "denied", "address_change", "rotated",
                                  "unauthorized", "first_frame", "success", "default_port", "permanent", "drop",
                                  "file_pair", "file_identity_changed", "file_batch", "file_withdrawn"])
def test_stages_and_temporary_identity(app_probe, service, monkeypatch, case):
    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    if case.startswith("file_") and os.environ.get("HANDY_PC_STYLED_FIXTURE") != "1":
        pytest.skip("Use the reviewed Windows files-v2 receiver")
    split = case == "permanent" and os.environ.get("HANDY_PC_SPLIT_FIXTURE") == "1"
    styled = split and os.environ.get("HANDY_PC_STYLED_FIXTURE") == "1"
    local_files = None
    needs_grant = case in ("file_batch", "file_withdrawn")
    if needs_grant and os.environ.get("HANDY_PC_LOCAL_FILES_FIXTURE") != "1":
        pytest.skip("Use the reviewed host-side grant fixture")
    if (styled or needs_grant) and os.environ.get("HANDY_PC_LOCAL_FILES_FIXTURE") == "1":
        local_files = SyntheticLocalFiles(receiver, folder, monkeypatch, case)
    synthetic_clipboard = ["LOOPBACK"]
    style_attempts = []
    text_read = os.environ.get("HANDY_PC_RC26_FIXTURE") == "1"
    text_attempts = []
    if split:
        # Only an in-memory implementation, and only in this loopback receiver.
        assert receiver.host == "127.0.0.1"
        from windows import pc_clipboard
        original_clipboard = pc_clipboard.clipboard

        def exchange(value=None, *, text_guard=None):
            if value is None:
                # A legacy get can enumerate files. Even a text-only success
                # must arrive guarded on a negotiated RC 26 read.
                assert text_read and text_guard is not None
                text_attempts.append(True)
                if len(text_attempts) == 2:
                    return mixed_selection(original_clipboard, text_guard)
                text_guard()
                if len(text_attempts) == 3:
                    raise PermissionError("synthetic clipboard grant withdrawn")
                if len(text_attempts) == 4:
                    return "LATE-REPLY"
                return synthetic_clipboard[-1]
            assert isinstance(value, str)
            synthetic_clipboard.append(value)
        monkeypatch.setattr(pc_clipboard, "clipboard", exchange)
        if styled:
            from windows import mobile_clipboard

            def publish(value, check):
                check()
                text = "A中🙂<&>\n\n  混排Z"
                # RC22 normalizes only the native CF_UNICODETEXT buffer. HTML
                # and its style runs must retain the original UTF-16 offsets.
                native = text.replace("\n", "\r\n") if os.environ.get("HANDY_PC_RC22_FIXTURE") == "1" else text
                assert value.unicode == native.encode("utf-16-le") + bytes(2)
                header = dict(line.split(b":", 1) for line in value.html.split(b"\r\n")[:5])
                fragment = value.html[int(header[b"StartFragment"]):int(header[b"EndFragment"])]
                assert fragment.decode() == ('<span style="white-space:pre-wrap">A<b>中🙂</b>'
                                             '<i><u>&lt;&amp;&gt;</u></i>\n\n  <b><i><u>混排</u></i></b>Z</span>')
                assert int(header[b"EndHTML"]) == len(value.html) - 1
                style_attempts.append(True)
                if len(style_attempts) == 2:
                    raise PermissionError("synthetic rejected publication")
                check()
                synthetic_clipboard.append(text)

            def forbidden():
                raise AssertionError("No system clipboard in a loopback")

            assert receiver.mobile_clipboard is None
            monkeypatch.setattr(mobile_clipboard, "_local", forbidden)
            monkeypatch.setattr(pc_clipboard, "_write_styled", publish)
    if split or case == "file_pair" or needs_grant:
        transfer = folder / "Transfers"
        transfer.mkdir(exist_ok=True)
        (transfer / "example.txt").write_text("Sample", encoding="utf-8")
    read, write = receiver._read, receiver._write
    proofs, pongs, viewers, configs = [], [], [], []
    check_pc_media = split and os.environ.get("HANDY_PC_REGIONS_FIXTURE") == "1"
    hints = split and os.environ.get("HANDY_PC_HINTS_FIXTURE") == "1"
    wire = []
    replacement = rotated_loopback_context(folder) if case == "rotated" else None

    async def receive(reader):
        value = await read(reader)
        assert value["type"] != "request_access"
        if local_files:
            local_files.received(value)
        if value["type"] == "pc_auth":
            proofs.append(value)
            if case == "unauthorized" and value["codec"] == "adaptive-v3":
                receiver.pc_pairs.remove(value["key"])
        elif value["type"] == "config":
            configs.append(dict(value))  # The host consumes first-config negotiation fields.
        elif value["type"] == "pong":
            pongs.append(True)
        elif value["type"] == "text" and case == "drop":
            viewers[-1].transport.abort()
        return value

    async def send(writer, lock, kind, value, *args, **kwargs):
        if check_pc_media and kind in (b"V", b"H", b"F"):
            # Inspect the real Windows encoder's output before it reaches the Swift decoder.
            tls = writer.get_extra_info("ssl_object")
            wire.append((writer, tls.selected_alpn_protocol(), kind, value[0]))
        if kind == b"J":
            if text_read and value == {"type": "text", "text": "LATE-REPLY"}:
                # Pause only the outgoing reply, after Windows completed its
                # authorization checks. The app should discard this valid text.
                (folder / "clipboard-reply-ready").touch()
                deadline = time.monotonic() + 4
                while not (folder / "clipboard-other-tab").exists():
                    assert time.monotonic() < deadline
                    await asyncio.sleep(.01)
            if local_files:
                local_files.sending(value)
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
    trace = None
    if case == "permanent" and os.environ.get("HANDY_PC_RC12_FIXTURE") == "1":
        from scripts.apple_pause_trace import PauseTrace
        trace = PauseTrace(receiver, captures, delay=.12)

    def first_session_closed():
        return captures and captures[0].closed and not receiver._collaborators

    drive(app_probe, case, folder, receiver.port, receiver,
          lambda: any(e.get("text") == "SYNTHETIC" for target in inputs for e in target.events),
          closed=first_session_closed if case == "permanent" else None, clipboard=split)
    expected = [] if case in ("pin", "pin_port", "pin_preferred", "hello") else ["pair"]
    session = ["adaptive-v4", "input-v1"] if split else ["adaptive-v3"]
    if case in ("first_frame", "success", "default_port", "permanent", "drop", "unauthorized"):
        expected.extend(session)
    if case.startswith("file_"):
        assert not captures and not configs and not inputs
        if case == "file_pair":
            expected.extend(["files-v2", "files-v2"])
        if needs_grant:
            expected.extend(["files-v2"] * local_files.verify())
    if case == "permanent":
        if split:
            assert text_attempts == [True] * (4 if text_read else 0)
            expected.extend(["clipboard-v1"] * (1 + len(text_attempts) + (2 if styled else 0)))
            expected.extend(["files-v2"] * (local_files.verify() if local_files else 1))
            assert style_attempts == ([True, True] if styled else [])
            assert synthetic_clipboard == ["LOOPBACK", "SYNTHETIC-CLIP"] + (["A中🙂<&>\n\n  混排Z"] if styled else [])
        expected.extend(session)
        returns = 2 if text_read else 1
        if trace:
            trace.check_return(returns)
        assert len(captures) == (2 + returns if trace else 2) and not receiver.pc_pairs.reviews()
    assert [p["codec"] for p in proofs] == expected
    if check_pc_media:
        assert len(viewers) == 2 and {entry[0] for entry in wire} == set(viewers)
        for _, alpn, kind, version in wire:
            assert alpn == ("handy-pc-tiles-hints-v1" if hints else "handy-pc-tiles-v1")
            if kind == b"V":
                assert version == 1  # No mobile JPEG region.
            if kind == b"H":
                assert version in (1, 2)  # No mobile H3/H4 packet.
    if split:
        parents = [p["session"] for p in proofs if p["codec"] == "input-v1"]
        assert len(set(parents)) == 2
        assert len(configs) == 3 and configs[0]["input"] is configs[-1]["input"] is True
        # Updating a budget on the same TLS stream cannot request control, alter
        # display geometry or change the original rendering strategy.
        initial, change, resumed = configs
        assert initial["tile_codec"] == resumed["tile_codec"] == "dict-v1"
        if hints:
            assert initial.get("device_kind") == resumed.get("device_kind")
            assert initial.get("device_kind") in {
                "mac", "macstudio", "macpro", "mini", "imac", "imacpro", "book", "air", "pro", "neo"
            }
        else:
            assert "device_kind" not in initial and "device_kind" not in resumed
        once = ("input", "tile_codec", "device_kind")
        assert change == dict({k: v for k, v in initial.items() if k not in once}, rate_kbps=512)
        assert change["adapt"] is False
    if len(expected) >= 2:
        assert len({p["key"] for p in proofs}) == 1
        assert len({p["signature"] for p in proofs}) == len(proofs)
    if case == "first_frame":
        assert len(pongs) >= 5
    if case in ("success", "default_port", "permanent", "drop", "first_frame"):
        rates = {"success": 256, "default_port": 512, "permanent": 1024, "drop": 2048}
        requested = [(rates.get(case, 4096), "auto", "display")]
        if split:
            requested.append((512, "auto", "display"))
        if case == "permanent":
            requested.append((4096, "auto", "display"))
        assert all(v["video"] is True for v in configs)
        assert [(v["rate_kbps"], v["strategy"], v["role"]) for v in configs] == requested
    if case not in ("success", "default_port", "permanent", "drop"):
        assert not captures
    if case in ("success", "default_port", "permanent"):
        events = [e for target in inputs for e in target.events]
        buttons = [(e["button"], e["down"]) for e in events if e["type"] == "button"]
        assert buttons == [(1, True), (1, False)] + ([(3, True), (3, False), (1, True), (1, False)] if split else [])
        if split:
            assert [(e["code"], e["down"]) for e in events if e["type"] == "key"] == [
                (17, True), (67, True), (67, False), (17, False),
                (18, True), (9, True), (9, False), (18, False),
                # AppKit canvas -> authenticated, split Windows receiver.
                (0x11e, True), (0x11e, False),
                (91, True), (0x113, True), (0x113, False), (91, False),
                (0x19d, True), (0x12e, True), (0x12e, False), (0x19d, False),
                (0x1b8, True), (0x1cb, True), (0x1cb, False), (0x1b8, False),
                (0x136, True), (0x11e, True), (0x11e, False), (0x136, False),
                *((position, state) for position in (0x11d, 0x12a, 0x138, 91, 0x19d, 0x136, 0x1b8, 92)
                  for state in (True, False)),
                (92, True), (0x12f, True), (0x12f, False), (92, False),
                (92, True), (0x101, True), (0x101, False), (92, False),
                (0x11e, True), (0x11e, False),
            ]
            right = events.index(dict(type="button", button=3, down=True))
            assert events[right:right+6] == [
                dict(type="button", button=3, down=True), dict(type="button", button=3, down=False),
                dict(type="button", button=1, down=True), dict(type="move", dx=14, dy=-7),
                dict(type="button", button=1, down=False), dict(type="wheel", vertical=-120, horizontal=0),
            ]
        assert [e["text"] for e in events if e["type"] == "text"] == ["SYNTHETIC"]


@pytest.mark.parametrize("case", ["pattern", "pattern_auto", "pattern_preferred"])
def test_current_windows_pattern(app_probe, tmp_path, case):
    """Optional on the Apple branch. Run with the reviewed Windows fixture in an isolated checkout."""
    module = pytest.importorskip("tests.pc_synthetic_host", reason="Windows synthetic fixture required")

    class CheckedReceiver(module.SyntheticReceiver):
        stops = 0
        config = None

        async def _read(self, reader):
            message = await super()._read(reader)
            if message == {"type": "stop"}:
                self.stops += 1
            if message["type"] == "config":
                assert self.config is None
                self.config = (message["strategy"], message["rate_kbps"])
            return message

    receiver = CheckedReceiver(tmp_path, "127.0.0.1", "127.0.0.1", 0)
    receiver.start()
    try:
        drive(app_probe, case, tmp_path, receiver.port, receiver,
              seen=lambda: receiver.pattern.counts["text"] == 1 and receiver.tally["ack"] >= 2,
              closed=lambda: receiver.done_at is not None)
        assert receiver.stops == 1
        assert receiver.config == (("auto", 2048) if case == "pattern_auto" else ("office", 4096))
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
