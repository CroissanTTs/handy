"""Run with python -m pytest scripts/test_apple_loopback.py on macOS."""
import asyncio
import base64
from contextlib import ExitStack, contextmanager
from functools import cache
import hashlib
import inspect
import json
import os
import struct
from pathlib import Path
import subprocess
import time
from uuid import UUID

import pytest

from tests.test_office_server import service
from tests.test_office_session_v3 import setup

ROOT = Path(__file__).resolve().parents[1]


@cache
def mac_test_bundle():
    """Build once per run. Native Apple peers share a test process, never a TLS identity."""
    build = ["swift", "build", "-j", "1", "-Xswiftc", "-j1", "--package-path", "ipad"]
    if os.environ.get("HANDY_RELEASE_MOTION") == "1":
        assert os.environ.get("HANDY_PC_MOTION_FIXTURE") == "1"
        build.extend(["-c", "release", "-Xswiftc", "-enable-testing", "-Xswiftc", "-num-threads", "-Xswiftc", "1"])
        build.extend(["-Xswiftc", "-DHANDY_VIDEO_TIMING"])
    subprocess.run(build + ["--build-tests"], cwd=ROOT, check=True, timeout=180)
    products = Path(subprocess.check_output(build + ["--show-bin-path"], cwd=ROOT, text=True).strip())
    bundle = products / "OfficeDisplayCorePackageTests.xctest"
    assert bundle.is_dir()
    return bundle


def mac_test_command(case):
    selector = "OfficeDisplayCoreTests." + case.replace(".", "/")
    return ["xcrun", "xctest", "-XCTest", selector, str(mac_test_bundle())]


def swift_client_command(case, env):
    simulator = env.get("HANDY_TEST_SIMULATOR")
    if simulator and case in ("DeviceNameNetworkTests.testPythonNameExchange", "DeviceNameNetworkTests.testPythonGuest",
                              "PCSessionTests.testPythonReconnect", "PCSessionTests.testPythonLoopback",
                              "PCSessionTests.testPythonHelloCheck", "PCSessionTests.testPythonBusyDisplay",
                              "PCSessionTests.testPythonLiveRates", "PCSessionTests.testAppleControllerClient",
                              "PCSessionTests.testAppleCompanionDisplay", "PCSessionTests.testAppleVideoDisplay",
                              "PCSessionTests.testAppleLargePreview", "PCSessionTests.testAppleEarlyEdit",
                              "PCFileTests.testPythonFileChannel", "PCFileTests.testPythonFileRecovery"):
        assert "," not in simulator
        for key in ("HANDY_TEST_DIR", "HANDY_TEST_PORT", "HANDY_TEST_RECONNECT", "HANDY_TEST_HELLO_PORT",
                    "HANDY_TEST_VIEW_ONLY", "HANDY_TEST_BUSY_DISPLAY", "HANDY_FILE_PORT", "HANDY_TEST_EARLY_STATUS",
                    "HANDY_DEVICE_NAMES_FIXTURE", "HANDY_NAMES_ROLE", "HANDY_GUEST_FIXTURE", "HANDY_GUEST_ROLE",
                    "HANDY_FILE_PIN", "HANDY_FILE_TEST_DIR", "HANDY_PC_HINTS_FIXTURE", "HANDY_PC_CLIENT_KIND",
                    "HANDY_PC_RC9_FIXTURE"):
            if key in env:
                env["TEST_RUNNER_" + key] = env[key]
        build = hashlib.sha256(simulator.encode()).hexdigest()[:12]
        try:
            destination = "id=" + str(UUID(simulator)).upper()
        except ValueError:
            destination = "name=" + simulator
        command = ["xcodebuild", "test", "-jobs", "1", "-scheme", "OfficeDisplayCore-Package",
                   "-destination", f"platform=iOS Simulator,{destination}",
                   "-maximum-concurrent-test-simulator-destinations", "1", "-collect-test-diagnostics", "never",
                   "OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1",
                   "SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO", "SWIFT_USE_PARALLEL_WMO_TARGETS=NO",
                   "-derivedDataPath", f"../.tmp/RecoveryTests-{build}", "-parallel-testing-enabled", "NO",
                   "-only-testing:OfficeDisplayCoreTests/" + case.replace(".", "/")]
        return command, ROOT / "ipad"
    return mac_test_command(case), ROOT


def run_swift_client(service, case, env):
    receiver, _, _, captures, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    command, root = swift_client_command(case, env)
    with subprocess.Popen(command, env=env, cwd=root) as child:
        try:
            deadline = time.monotonic() + 90
            while child.poll() is None and time.monotonic() < deadline:
                check = folder / "synthetic-check"
                if check.exists():
                    assert case != "PCSessionTests.testPythonHelloCheck"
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


@pytest.mark.parametrize("role", ["view", "control", "files"])
def test_apple_guest(service, monkeypatch, role):
    def run(active):
        receiver, *_, folder = active
        env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder), HANDY_GUEST_ROLE=role)
        run_swift_client(active, "DeviceNameNetworkTests.testPythonGuest", env)

    exercise_guest(service, monkeypatch, role, run)


def exercise_guest(service, monkeypatch, role, run, *, explicit=False, mixed=None):
    """Exercise the guest listener without the Windows UI, firewall or a real desktop."""
    if os.environ.get("HANDY_GUEST_FIXTURE") != "1":
        pytest.skip("Requires a reviewed Windows temporary sharing fixture")
    from windows import pc_share
    from windows.pc_pairing import Access

    previous, _, _, captures, inputs, _, folder = service
    assert previous.host == "127.0.0.1"
    assert not previous.pc_pairs.devices()
    hint_fixture(monkeypatch)
    previous.stop()
    clip = role == "clipboard"
    rc26_guest = clip and os.environ.get("HANDY_PC_RC26_FIXTURE") == "1"
    guest_read = rc26_guest and os.environ.get("HANDY_PC_RC27_FIXTURE") == "1"
    guest_reads, guest_writes, requests = [], [], []
    if clip:
        from windows import pc_clipboard
        original_clipboard = pc_clipboard.clipboard

        def guest_board(value=None, *, text_guard=None):
            if value is None:
                assert guest_read and text_guard is not None
                guest_reads.append(True)
                if len(guest_reads) == 2:
                    assert mixed is not None
                    return mixed(original_clipboard, text_guard)
                text_guard()
                if len(guest_reads) == 3:
                    raise PermissionError("synthetic editor read grant withdrawn")
                return "LOOPBACK"
            # Old and new hosts must still accept a separately authorized write.
            assert value == "GUEST-WRITE"
            guest_writes.append(value)

        monkeypatch.setattr(pc_clipboard, "clipboard", guest_board)
    access = Access(view=role != "files", control=role == "control" or clip,
                    files=role == "files" or clip, clipboard=clip)
    receiver = pc_share.OneSessionReceiver(
        folder, previous.host, previous.host, selected=None, scope=access, seconds=420,
        file_scope="write" if clip else "folder-read" if access.files else "off", port=0,
        capture_factory=previous.capture_factory, input_factory=previous.input_factory)
    if access.view:
        setup(receiver)
    seen, reads, labels = [], [], []
    if clip:
        allows = receiver.allows

        def observe_scope(value, *, reader=None):
            accepted = allows(value, reader=reader)
            if value.get("type") in ("get", "get_text"):
                requests.append((value, accepted))
            return accepted

        monkeypatch.setattr(receiver, "allows", observe_scope)
    original = receiver._read

    async def read(reader):
        value = await original(reader)
        reads.append(value.get("type"))
        if value.get("type") == "pc_auth":
            seen.append(value["codec"])
            labels.append(value["name"])
        return value

    monkeypatch.setattr(receiver, "_read", read)
    receiver.start()
    try:
        run((receiver, *service[1:]))
        if access.view:
            assert receiver.ended.wait(5)
            assert receiver.reason == "disconnected"
            assert "ack" in reads and captures
            # RC 25 opens no editor channel, RC 26 rejects the one request up
            # front. RC 27 checks success, mixed files, and a denied read.
            attempts = 3 if guest_read else int(rc26_guest)
            assert seen == (["pair", "adaptive-v4"] + (["input-v1"] if access.control else [])
                            + ["clipboard-v1"] * (attempts + int(rc26_guest)))
            assert requests == [({"type": "get_text"}, guest_read)] * attempts
            assert guest_reads == ([True] * 3 if guest_read else [])
            assert guest_writes == (["GUEST-WRITE"] if rc26_guest else [])
            assert "get" not in reads and reads.count("get_text") == len(guest_reads)
        else:
            assert not receiver.ended.is_set() and not receiver.done
            assert seen == ["pair", "files-v2", "files-v2"]
            assert not captures and not inputs
        if os.environ.get("HANDY_PC_RC9_FIXTURE") == "1":
            # Explicit visitors and ordinary applications narrowed by the
            # receiver must both retain their guest label across every lane.
            assert labels == ["Handy Apple Guest" if explicit else "Handy Apple"] + ["Handy Apple Guest"] * (len(labels)-1)
        assert receiver.counts["tcp"] == len(seen)
        assert not any(item.events for item in inputs)
        assert receiver.rule is None
        assert not (folder / "device-hints.json").exists()
        assert not previous.pc_pairs.devices()
    finally:
        receiver.stop()
    assert receiver.pc_pairs.closed and receiver.ended.is_set()
    assert not previous.pc_pairs.devices()


@pytest.mark.parametrize("role", ["desktop", "controller", "files"])
def test_apple_name_client(service, monkeypatch, role):
    """Only a completed session may open the pinned device name channel."""
    if os.environ.get("HANDY_DEVICE_NAMES_FIXTURE") != "1":
        pytest.skip("Requires a reviewed Windows name channel")
    from windows import device_names as names, device_directory as directory

    receiver, _, _, captures, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    hint_fixture(monkeypatch)
    if role != "files":
        setup(receiver)
    names.rename_local(folder, "接收端样例", 0)
    original_read, original_write = receiver._read, receiver._write
    phases, owners = [], set()

    async def read(reader):
        value = await original_read(reader)
        tag = value.get("type")
        if tag == "pc_auth" and value.get("codec") == names.CODEC:
            assert "ready" in phases
            actor = "pc:" + value["key"]
            owners.add(actor)
            directory.set_sharing(folder, actor, True)
            phases.append("auth")
        elif tag == "ack" and role == "desktop":
            phases.append("ready")
        elif tag in ("name_hello", "name_sync", "name_confirm"):
            assert "不应向外发出" not in json.dumps(value, ensure_ascii=False)
            phases.append(tag)
        return value

    async def write(writer, lock, kind, value, *args, **kwargs):
        if kind == b"J":
            if ((role == "files" and value["type"] == "files")
                    or (role == "controller" and value["type"] == "state")):
                phases.append("ready")
            if value["type"] == "name_done":
                phases.append("done")
        return await original_write(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_write", write)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder), HANDY_NAMES_ROLE=role)
    run_swift_client(service, "DeviceNameNetworkTests.testPythonNameExchange", env)
    assert len(owners) == 1
    assert names.label(folder, next(iter(owners))) == "苹果样例"
    assert names.local(folder).name == ("接收端样例" if role == "files" else "已核对的名称")
    expected = ["auth", "name_hello", "name_sync", "name_confirm", "done"]
    assert [v for v in phases if v != "ready"] == expected * (1 if role == "files" else 2)
    assert not receiver.pc_pairs.reviews()
    assert not any(target.events for target in inputs)
    if role != "desktop":
        assert not captures


def test_windows_name_client(tmp_path, monkeypatch):
    if os.environ.get("HANDY_DEVICE_NAMES_FIXTURE") != "1":
        pytest.skip("Requires a reviewed Windows name channel")
    from windows import pc_pairing, device_names as names
    from windows.pc_client import Peer, PeerError
    from windows.pc_desktop import configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    hint_fixture(monkeypatch)
    env = dict(os.environ, HANDY_NAMES_HOST_DIR=str(tmp_path))
    command = mac_test_command("DeviceNameNetworkTests.testPythonToMacNames")
    with subprocess.Popen(command, env=env, cwd=ROOT) as child:
        try:
            def wait(name):
                deadline = time.monotonic() + 8
                while not (tmp_path / name).exists():
                    assert child.poll() is None and time.monotonic() < deadline
                    time.sleep(.02)

            wait("port")
            peer = Peer(tmp_path / "synthetic", "127.0.0.1", int((tmp_path / "port").read_text()))

            def check(note):
                if note.startswith("请在对方电脑核对 "):
                    (tmp_path / "synthetic-check").write_text(note.split("核对 ")[1][:14])

            def sync():
                contact = Peer(peer.data, peer.address, peer.port)
                contact.expected_public_id = peer.public_id
                return contact.device_name(peer.fingerprint)

            peer.prepare(check)
            names.rename_local(peer.data, "控制端样例", 0)
            with pytest.raises(PeerError):
                sync()
            with peer.connect("adaptive-v3") as channel:
                channel.send(dict(configuration("office"), role="controller", display=False))
                assert channel.receive("ready")["platform"] == "macos"
                assert not channel.receive("state")["display"]
                assert sync().name == "合成接收器"
                names.rename_peer(peer.data, "host:" + peer.fingerprint, "接收器新名称")
                assert sync().name == "接收器新名称"
                channel.send(dict(type="stop"))
            wait("released")
            with pytest.raises(PeerError):
                sync()
            (tmp_path / "done").touch()
            assert child.wait(timeout=8) == 0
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


def test_swift_file_recovery(service, monkeypatch):
    """Interrupt only file connections. The signed desktop stays up throughout the test."""
    from windows import file_transfer

    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    capture = receiver.capture_factory
    original_read = receiver._read
    original_download, original_upload = file_transfer._download, file_transfer._upload
    uploads, downloads, acks, interrupted_at = [], [], [], []
    feedback = folder / "input-frame"
    cursor = (0, 0, False)

    def make_capture():
        item = capture()
        sample = item.read

        async def read():
            image, _ = await sample()
            if inputs and dict(type="text", text="重试完成") in inputs[0].events:
                return image, (42, 32, True)
            return image, cursor

        item.read = read
        return item

    async def command(reader):
        value = await original_read(reader)
        if value["type"] == "ack":
            acks.append(value["sequence"])
        return value

    async def download(directory, name, writer, send, check_active=None):
        nonlocal cursor
        downloads.append(name)
        if len(downloads) > 1:
            if check_active is None:  # Legacy Windows fixture
                return await original_download(directory, name, writer, send)
            return await original_download(directory, name, writer, send, check_active)
        if check_active is not None:
            check_active()
        # Do not send a second chunk. Return and close this socket after the desktop round trip.
        data = (directory / name).read_bytes()
        await send(dict(type="download", size=len(data)))
        if check_active is not None:
            check_active()
        writer.write(struct.pack("!I", 65536) + data[:65536])
        await writer.drain()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if dict(type="text", text="传输中") in inputs[0].events:
                cursor = (13, 19, True)
            if feedback.exists() and int(feedback.read_text()) in acks:
                interrupted_at.append(int(feedback.read_text()))
                return
            await asyncio.sleep(.005)
        raise AssertionError("Desktop did not update during the download")

    async def upload(directory, request, reader, receive, send, authorize, check_active=None):
        name = request["name"]
        uploads.append(name)

        async def response(value):
            if value["type"] == "saved":
                if name == "回执.bin":
                    return
                if name == "取消确认.bin":
                    (folder / "saved-wait").touch()
                    await asyncio.wait_for(reader.read(1), 5)
                    return
                if name == "空文件.bin":
                    value = dict(value, name="../invalid")
                if name == "异常.bin":
                    value = dict(type="error")
            await send(value)

        async def finish():
            value = await receive()
            return dict(value, sha256="0" * 64) if name == "拒绝.bin" else value

        if check_active is None:
            return await original_upload(directory, request, reader, finish, response, authorize)
        return await original_upload(directory, request, reader, finish, response, authorize, check_active)

    monkeypatch.setattr(receiver, "capture_factory", make_capture)
    monkeypatch.setattr(receiver, "_read", command)
    monkeypatch.setattr(file_transfer, "_download", download)
    monkeypatch.setattr(file_transfer, "_upload", upload)
    env = dict(os.environ, HANDY_FILE_PORT=str(receiver.port), HANDY_FILE_TEST_DIR=str(folder),
               HANDY_FILE_PIN=hashlib.sha256((folder / "host.der").read_bytes()).hexdigest())
    run_swift_client(service, "PCFileTests.testPythonFileRecovery", env)
    deadline = time.monotonic() + 2
    while receiver._collaborators and time.monotonic() < deadline:
        time.sleep(.01)
    assert len(captures) == len(inputs) == 1 and captures[0].closed
    assert not receiver._collaborators and interrupted_at == [int(feedback.read_text())]
    assert [e for e in inputs[0].events if e["type"] in ("text", "key")] == [
        dict(type="key", code=65, down=True), dict(type="key", code=65, down=False),
        dict(type="text", text="传输中"), dict(type="text", text="重试完成")]
    assert uploads == ["并行.bin"] * 4 + ["回执.bin", "取消确认.bin", "空文件.bin", "异常.bin", "拒绝.bin"]
    assert downloads == ["并行.bin"] * 3
    data = bytes(i % 251 for i in range(131073))
    expected = dict.fromkeys(("并行.bin", "并行 (1).bin", "回执.bin", "取消确认.bin", "异常.bin"), data)
    expected["空文件.bin"] = b""
    assert {p.name: p.read_bytes() for p in (folder / "Transfers").iterdir()} == expected


def test_swift_hello_only(service, monkeypatch):
    receiver, _, _, captures, inputs, _, _ = service
    original = receiver._connection
    read = receiver._read
    sessions, commands = [], []

    async def connection(raw):
        sessions.append("opened")
        try:
            return await original(raw)
        finally:
            sessions.append("closed")

    async def receive(reader):
        value = await read(reader)
        commands.append(value["type"])
        return value

    monkeypatch.setattr(receiver, "_connection", connection)
    monkeypatch.setattr(receiver, "_read", receive)
    env = dict(os.environ, HANDY_TEST_HELLO_PORT=str(receiver.port))
    run_swift_client(service, "PCSessionTests.testPythonHelloCheck", env)
    deadline = time.monotonic() + 2
    while "closed" not in sessions and time.monotonic() < deadline:
        time.sleep(.01)
    assert sessions == ["opened", "closed"]
    assert not commands and not receiver.pc_pairs.reviews()
    assert not captures and not inputs


def hint_fixture(monkeypatch):
    if os.environ.get("HANDY_PC_HINTS_FIXTURE") != "1":
        return None
    from windows import device_profiles

    # The archived server runs on the Mac. No firmware query, no real identifiers.
    monkeypatch.setattr(device_profiles, "warm_up", lambda: None)
    monkeypatch.setattr(device_profiles, "local_kind", lambda: "laptop")
    return os.environ.get("HANDY_PC_CLIENT_KIND", "pro")


def check_hint_record(folder, kind, key):
    if not kind:
        assert not (folder / "device-hints.json").exists()
        return
    from windows import device_profiles

    assert device_profiles._idle.wait(3)
    entries = json.loads((folder / "device-hints.json").read_text(encoding="utf-8"))
    assert entries == {"pc:" + key: kind}


@pytest.mark.parametrize("view_only", [False, True], ids=["desktop", "view"])
def test_swift_desktop(service, monkeypatch, view_only):
    receiver, _, _, captures, inputs, _, folder = service
    displays, _ = setup(receiver)
    original_read, original_write = receiver._read, receiver._write
    expected = hint_fixture(monkeypatch)
    pointer, configs, keys, ready_kinds = [], [], [], []

    async def read(reader):
        value = await original_read(reader)
        if value["type"] == "config":
            assert value.get("device_kind") == expected
            configs.append((value["role"], value["strategy"], value["rate_kbps"]))
        else:
            assert "device_kind" not in value
        if value["type"] == "pc_auth" and value["codec"].startswith("adaptive-"):
            keys.append(value["key"])
        if value["type"] in ("pointer_button", "pointer_wheel", "wheel", "move", "move_abs", "button"):
            pointer.append(value)
        return value

    async def write(writer, lock, kind, value, *args, **kwargs):
        if kind == b"J":
            if value["type"] == "ready":
                ready_kinds.append(value.get("device_kind"))
            else:
                assert "device_kind" not in value
        if view_only and kind == b"J" and value["type"] == "ready":
            # Advertise input but no live reconfiguration. Local view-only still wins.
            value = dict(value, capabilities=["input"])
        return await original_write(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_write", write)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_VIEW_ONLY=str(int(view_only)))
    run_swift_client(service, "PCSessionTests.testPythonLoopback", env)
    assert ready_kinds == ["laptop" if expected else None]
    assert len(keys) == 1
    check_hint_record(folder, expected, keys[0])
    assert configs == [("display", "auto", 512) if view_only else ("display", "office", 4096)]
    if view_only:
        assert not pointer and all(not target.events for target in inputs)
        assert captures and all(c.closed for c in captures)
        return
    assert pointer == [
        dict(type="pointer_button", button=1, down=True, x=12, y=30),
        dict(type="pointer_button", button=1, down=False, x=12, y=30),
        dict(type="pointer_wheel", x=30, y=40, vertical=-240, horizontal=0),
        dict(type="wheel", vertical=0, horizontal=120),
    ]
    assert not displays[0].calls[-1][2]
    assert captures[0].closed
    events = inputs[0].events
    anchored = events.index(dict(type="move_abs", x=30, y=40))
    assert events[anchored+1:anchored+3] == [dict(type="wheel", vertical=-240, horizontal=0),
                                           dict(type="wheel", vertical=0, horizontal=120)]
    assert [e["down"] for e in events if e["type"] == "button"] == [True, False]
    assert dict(type="move_abs", x=12, y=30) in events
    assert dict(type="button", button=1, down=False) in events
    assert dict(type="text", text="输入😀") in events
    assert dict(type="key", code=65, down=True) in events
    assert dict(type="key", code=65, down=False) in events
    assert "first_render_ack_ms=" in (folder / "office.log").read_text()


async def wait_until(condition):
    deadline = time.monotonic() + 8
    while not condition() and time.monotonic() < deadline:
        await asyncio.sleep(.005)
    assert condition()


@pytest.fixture
def archived_pc_v3(monkeypatch, request):
    """A v3 wire archive must negotiate v3 before we send its recorded ready and media.

    Only the disposable replay listener omits v4. Real encoder, input and
    file tests keep the reviewed receiver's normal protocol selection.
    """
    from windows.office_server import OfficeReceiver

    if hasattr(OfficeReceiver, "pc_split"):
        monkeypatch.setattr(OfficeReceiver, "pc_split", False)
    service = request.getfixturevalue("service")
    receiver = service[0]
    assert receiver.host == "127.0.0.1"
    original = receiver._read
    codecs = []

    async def read(reader):
        value = await original(reader)
        if value["type"] == "pc_auth":
            codecs.append(value["codec"])
        return value

    monkeypatch.setattr(receiver, "_read", read)
    return service, codecs


def test_swift_live_rates(archived_pc_v3, monkeypatch):
    """Stop inside a valid JPEG until the client reports partial bytes without a second frame."""
    service, codecs = archived_pc_v3
    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    fixture = Path(__file__).resolve().parents[1] / "docs/protocol/pc-v3-fixture.json"
    wire = base64.b64decode(json.loads(fixture.read_text())["packets"][1]["wire_base64"], validate=True)
    assert len(wire) == 800 and wire[4:5] == b"V" and wire[24:26] == b"\xff\xd8"
    # A JPEG application segment grows the payload without changing a pixel.
    jpeg = wire[24:26] + b"\xff\xe2" + struct.pack("!H", 60002) + bytes(60000) + wire[26:]
    body = wire[4:7] + struct.pack("!I", 2) + wire[11:20] + struct.pack("!I", len(jpeg)) + jpeg
    second = struct.pack("!I", len(body)) + body
    original = receiver._read
    replies = []

    async def read(reader):
        value = await original(reader)
        if value["type"] in ("ack", "pong"):
            replies.append(value)
        return value

    async def quiet(*args):
        # The scripted ping below is the only heartbeat in this measurement.
        await asyncio.Future()

    async def replay(writer, lock, encoder, closing, ready, view):
        async def message(kind, **fields):
            await receiver._write(writer, lock, b"J", dict(type=kind, **fields))

        await message("ready", width=128, height=64, tile=64, fps_limit=60, codec="adaptive-v3",
                      platform="windows", capabilities=["files-v1"])
        await message("state", width=128, height=64, display=True)
        encoder.policy.sent(1, len(wire))
        ready.set()
        await receiver._write(writer, lock, wire[4:5], wire[5:])
        await wait_until(lambda: (folder / "start-large").exists())
        assert replies == [dict(type="ack", sequence=1)]
        async with lock:
            writer.write(second[:32773])
            await writer.drain()
            await wait_until(lambda: (folder / "finish-large").exists())
            assert replies == [dict(type="ack", sequence=1)]
            encoder.policy.sent(2, len(second))
            writer.write(second[32773:])
            await writer.drain()
        await wait_until(lambda: dict(type="ack", sequence=2) in replies)
        await message("ping")
        await closing.wait()

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_heartbeat", quiet)
    monkeypatch.setattr(receiver, "_frames_v2", replay)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder))
    run_swift_client(service, "PCSessionTests.testPythonLiveRates", env)
    assert codecs == ["pair", "adaptive-v3", "files-v1", "files-v1"]
    assert not captures and not any(target.events for target in inputs)
    assert replies == [dict(type="ack", sequence=1), dict(type="ack", sequence=2), dict(type="pong")]


@pytest.mark.parametrize("scenario", ["burst", "resize", "repair"])
def test_swift_busy_display(archived_pc_v3, monkeypatch, scenario):
    """Block only the test UI while the TLS receiver decodes a dependent tile burst."""
    service, codecs = archived_pc_v3
    receiver, _, _, captures, _, _, folder = service
    setup(receiver)
    resize = scenario == "resize"
    repair = scenario == "repair"
    final = 7 if repair else 6 if resize else 5
    base = Path(__file__).resolve().parents[1] / "docs/protocol"
    original = receiver._read
    commands = []

    def packets(file):
        items = json.loads((base / file).read_text(encoding="utf-8"))["packets"]
        return [base64.b64decode(item["wire_base64"], validate=True) for item in items]

    frames = packets("pc-v3-fixture.json")[1:]
    reset = packets("pc-v3-refine.json")[0]

    async def read(reader):
        message = await original(reader)
        if message["type"] not in ("config", "pc_auth"):
            commands.append(message)
        return message

    async def replay(writer, lock, encoder, closing, ready, view):
        async def message(kind, **fields):
            await receiver._write(writer, lock, b"J", dict(type=kind, **fields))

        async def frame(wire, number):
            body = wire[5:7] + struct.pack("!I", number) + wire[11:]

            def register():
                encoder.policy.sent(number, len(body) + 5)
                ready.set()

            await receiver._write(writer, lock, wire[4:5], body, queued=register)

        await message("ready", width=128, height=64, tile=64, fps_limit=60, codec="adaptive-v3",
                      platform="windows", capabilities=["input"])
        await message("state", width=128, height=64, display=True)
        await frame(frames[0], 1)
        await wait_until(lambda: any(c["type"] == "pointer_button" for c in commands))
        for n, wire in enumerate(frames[1:], 2):
            await frame(wire, n)
        width, height = (576, 512) if resize else (128, 64)
        if resize:
            await message("state", width=width, height=height, display=True, reason="user_changed")
        if repair:
            # A truncated AVC access unit must invalidate earlier unaffirmed frames.
            damaged = packets("pc-v3-video.json")[0][:-1]
            await frame(damaged, 6)
        for i in range(1, 25):
            await message("status", role="display", width=width, height=height, encode_ms=i)
        await message("ping")
        await wait_until(lambda: {"type": "pong"} in commands)
        (folder / "decoded").touch()
        await wait_until(lambda: (folder / "resumed").exists())
        if resize:
            await frame(reset, 6)
        if repair:
            await frame(frames[0], 7)
        await wait_until(lambda: dict(type="ack", sequence=final) in commands)
        await message("status", role="display", width=width, height=height, encode_ms=900)
        await closing.wait()

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_frames_v2", replay)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_BUSY_DISPLAY=scenario)
    run_swift_client(service, "PCSessionTests.testPythonBusyDisplay", env)
    assert codecs == ["pair", "adaptive-v3"]
    assert not captures
    down = [dict(type="key", code=65, down=True),
            dict(type="pointer_button", x=7, y=5, button=1, down=True)]
    released = [dict(type="button", button=1, down=False), dict(type="key", code=65, down=False)]
    fresh = dict(type="text", text="fresh")
    ack = dict(type="ack", sequence=final)
    before = [dict(type="ack", sequence=1), *down]
    if resize or repair:
        before.extend(released)
    if repair:
        before.append(dict(type="video_error"))
    expected = [dict(type="pong"), ack, fresh]
    if not (resize or repair):
        expected.extend(released)
    assert commands == [*before, *expected, dict(type="stop")]


@pytest.mark.parametrize("scenario", [
    pytest.param("normal", id="False"), pytest.param("damage", id="True"), "coalesced", "inflight",
])
def test_swift_video(archived_pc_v3, monkeypatch, scenario):
    """Replay Windows encoder output over a real PC TLS socket. Never start a capture."""
    damage = scenario == "damage"
    capped = scenario in ("coalesced", "inflight")
    service, codecs = archived_pc_v3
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
            if scenario == "inflight" and sequence == 1:
                continue  # The receiver hands off 2 before its UI acknowledges 1.
            if scenario == "coalesced" and sequence == 2:
                # Send both predictions in one display slot. Wait after 3 and 5
                # so the receiver must deliver the last surface without a new packet.
                continue
            if damage and sequence in (3, 4, 5):
                continue  # Simulate frames already in flight at the time of video_error.
            required = 1 if scenario == "inflight" and sequence == 2 else sequence
            expected = dict(type="video_error") if damage and sequence == 2 else dict(type="ack", sequence=required)
            deadline = time.monotonic() + 4
            while expected not in received and time.monotonic() < deadline:
                await asyncio.sleep(.005)
            assert expected in received
        await closing.wait()

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_frames_v2", replay)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_AVC_DAMAGE=str(int(damage)), HANDY_TEST_AVC_SCENARIO=scenario)
    run_swift_client(service, "PCSessionTests.testPythonVideo", env)
    assert codecs == ["pair", "adaptive-v3"]
    expected = [dict(type="ack", sequence=i) for i in range(1, 7)]
    if damage:
        expected[1:5] = [dict(type="video_error")]
    if capped:
        del expected[1]  # The ACK for 3 covers 2, which never reached the viewer.
    assert received == [*expected, dict(type="stop")]
    assert not captures
    # v3 releases only this input owner, not the shared OS target.
    deadline = time.monotonic() + 2
    while receiver._collaborators and time.monotonic() < deadline:
        time.sleep(.01)
    assert not receiver._collaborators and all(not target.events for target in inputs)


def rotated_loopback_context(folder):
    """A different ephemeral certificate on the same synthetic test listener."""
    import ssl
    import tempfile
    from cryptography.hazmat.primitives import serialization
    from tests.test_office_server import identity

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        key, cert = identity()
        leaf, secret = Path(tmp) / "cert.pem", Path(tmp) / "key.pem"
        leaf.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        secret.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
        context.load_cert_chain(leaf, secret)
    return context


@pytest.mark.skipif(os.environ.get("HANDY_PC_LOGIN_GUARD_FIXTURE") != "1",
                    reason="Use the isolated RC 40/41 login-guard fixture")
@pytest.mark.parametrize("version", ["v3", "v4"])
@pytest.mark.parametrize("phase", ["opening", "recovery"])
def test_swift_login_boundary(service, monkeypatch, version, phase):
    """Mark a fake desktop's ready as login. Never run a login or power service."""
    receiver, _, _, _, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    setup(receiver)
    read_message, send_message = receiver._read, receiver._write
    ordinary = phase == "recovery"
    streams, commands = [], []

    async def write(writer, lock, kind, value, *args, **kwargs):
        if kind == b"J" and value["type"] == "ready":
            if not ordinary or streams:
                caps = ["input", "login-v1", "display-pause-v1"]
                if version == "v4":
                    caps.append("input-v1")
                value = dict(value, platform="windows", capabilities=caps)
            streams.append((writer, value["codec"]))
        return await send_message(writer, lock, kind, value, *args, **kwargs)

    async def read(reader):
        message = await read_message(reader)
        if len(streams) > int(ordinary):
            commands.append(message["type"])
        if ordinary and len(streams) == 1 and message["type"] == "ack":
            # Wait until Apple has presented the first ordinary frame.
            streams[0][0].transport.abort()
        return message

    monkeypatch.setattr(receiver, "_write", write)
    monkeypatch.setattr(receiver, "_read", read)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_LOGIN_BOUNDARY=version + "-" + phase)
    run_swift_client(service, "PCSessionTests.testPythonLoginBoundary", env)
    assert [codec for _, codec in streams] == ["adaptive-" + version] * (1 + int(ordinary))
    assert not commands
    assert not any(target.events for target in inputs)


@pytest.mark.parametrize("scenario", ["desktop", "controller", "busy", "flap", "stall", "cancel", "disabled",
                                      "binding", "rotate", "revoked", "reauth", "stop", "invalid", "heartbeat", "touch",
                                      "controller-stop", "controller-reauth", "controller-readonly"])
def test_swift_reconnect(service, monkeypatch, scenario):
    """Drop a live test socket while fake inputs are held. Observe both sides of the next handshake."""
    check_swift_reconnect(service, monkeypatch, scenario)


@pytest.mark.skipif(os.environ.get("HANDY_PC_SPLIT_FIXTURE") != "1",
                    reason="Requires separate display and input channels")
def test_swift_input_recovery(service, monkeypatch):
    """Only the input socket fails. The new desktop must get a new input binding."""
    check_swift_reconnect(service, monkeypatch, "desktop", drop_input=True)


def check_swift_reconnect(service, monkeypatch, scenario, *, drop_input=False):
    from windows.office_server import _SessionError

    receiver, _, _, captures, inputs, _, folder = service
    setup(receiver)
    env = dict(os.environ, HANDY_TEST_PORT=str(receiver.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_RECONNECT=scenario, HANDY_TEST_EARLY_STATUS='1' if drop_input else '0')
    controller_failure = scenario.startswith("controller-")
    scenario = scenario.removeprefix("controller-")
    controller = controller_failure or scenario == "controller"
    split = scenario == "desktop" and os.environ.get("HANDY_PC_SPLIT_FIXTURE") == "1"
    tiles = split and os.environ.get("HANDY_PC_REGIONS_FIXTURE") == "1"
    assert not drop_input or split
    expected = hint_fixture(monkeypatch)
    original_read, original_write = receiver._read, receiver._write
    viewers, proofs, configs, faults = [], [], [], []
    input_writers = []
    live_changes = []
    commands = {}
    side_commands = {}
    before_recovery = []
    hellos = 0
    replacement = rotated_loopback_context(folder) if scenario == "rotate" else None

    async def write(writer, lock, kind, value, *args, **kwargs):
        nonlocal hellos
        if kind == b"J" and value["type"] == "hello":
            hellos += 1
        if kind == b"J" and value["type"] == "input_ready":
            input_writers.append(writer)
        if kind == b"J" and value["type"] == "ready":
            if split:
                # Preserve the receiver's actual input grant. Removing input-v1
                # from a v4 session would make this a read-only desktop.
                assert {"input", "input-v1", "reconfigure"} <= set(value["capabilities"])
            elif scenario == "desktop":
                value = dict(value, capabilities=["input", "reconfigure"])
            if scenario == "readonly" and viewers:
                # Same signed host on retry, but it no longer offers input.
                value = dict(value, capabilities=["files-v1"])
            if scenario == "stall" and viewers:
                # The new TLS connection succeeds, but no ready/frame arrives before expiry.
                await asyncio.sleep(28)
            viewers.append((writer, lock))
        if scenario == "desktop" and kind == b"J" and viewers:
            # Status may reach the UI with the first frame after reconnect.
            # Mark each generation so its own sample is distinguishable from
            # stale telemetry, even if both real encodes rounded to 1 ms.
            marker = 71 if writer is viewers[0][0] else 72
            # Synthetic markers deliberately differ from the received codec.
            # A host diagnostic never authorizes a local change of strategy.
            report = (dict(status_codec="jpeg", fps=1, reason="video_encode_failed") if marker == 71 else
                      dict(status_codec="h264", fps=60, reason="motion_cost"))
            if value["type"] == "status" and value.get("role") == "display":
                value = dict(value, encode_ms=marker, **report)
            if value["type"] == "state" and value.get("display") and (marker == 71 or drop_input):
                result = await original_write(writer, lock, kind, value, *args, **kwargs)
                status = dict(type="status", role="display", width=value["width"], height=value["height"])
                if marker == 71:
                    # Unknown optional fields cannot close an otherwise valid display.
                    await original_write(writer, lock, b"J", dict(status, fps=True, reason={}, status_codec=[]))
                await original_write(writer, lock, b"J", dict(status, encode_ms=marker, **report))
                return result
        return await original_write(writer, lock, kind, value, *args, **kwargs)

    async def interrupt():
        deadline = time.monotonic() + 2
        while ((split and not live_changes) or
               not any(e.get("text") == "before" for target in inputs for e in target.events)):
            assert time.monotonic() < deadline
            await asyncio.sleep(.01)
        writer, lock = viewers[0]
        if scenario in ("revoked", "reauth"):
            receiver.pc_pairs.remove(proofs[0]["key"])
            if scenario == "revoked":
                return  # Let the Windows revocation watcher send -4 and release this owner.
        if scenario in ("stop", "invalid"):
            await receiver._write(writer, lock, b"J", dict(type=scenario))
            return
        if scenario == "heartbeat":
            await receiver._write(writer, lock, b"J", dict(type="error", code=-7))
            return
        if replacement is not None:
            receiver._context = replacement
        lost = input_writers[0] if drop_input else writer
        lost.transport.abort()

    async def read(reader):
        message = await original_read(reader)
        action = message["type"]
        if action == "pc_auth":
            proofs.append(message)
            if split and message["codec"] == "input-v1":
                side_commands[reader] = []
        elif action == "config" and reader in commands:
            live_changes.append((len(configs), message.copy()))
        elif action == "config":
            # The receiver consumes tile_codec from the decoded object.
            configs.append(message.copy())
            commands[reader] = []
            if scenario == "touch" and len(configs) == 2:
                # The receiver shares one input target across connections.
                before_recovery.extend(e for target in inputs for e in target.events)
            if scenario == "busy" and len(configs) == 2:
                raise _SessionError(-3, "Simulated previous viewer still closing")
        elif scenario == "flap" and action == "ack" and message["sequence"] == 1 and len(viewers) > 1:
            viewers[-1][0].transport.abort()
        elif action in ("key", "button", "text", "stop", "pointer_button", "pointer_wheel",
                        "move_abs", "move", "wheel"):
            lane = side_commands if split and action != "stop" else commands
            lane[reader].append(message)
            if message.get("text") == "before":
                faults.append(asyncio.create_task(interrupt()))
            if action == "stop":
                if scenario == "touch":
                    # Drain through the marker before stop can discard queued input.
                    await wait_until(lambda: any(e.get("text") == "after" for target in inputs for e in target.events))
                (folder / "stop-seen").touch()
        return message

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_write", write)
    run_swift_client(service, "PCSessionTests.testPythonReconnect", env)
    assert len(faults) == 1 and faults[0].done()
    faults[0].result()
    recovered = scenario in ("desktop", "controller", "busy", "heartbeat", "touch")
    attempts = {"busy": 3, "flap": 4, "stall": 2, "reauth": 2, "readonly": 2}.get(scenario, 2 if recovered else 1)
    session = ["adaptive-v4", "input-v1"] if split else ["adaptive-v3"]
    assert [p["codec"] for p in proofs] == ["pair"] + session * attempts
    assert len({p["key"] for p in proofs}) == 1
    assert len({p["signature"] for p in proofs}) == len(proofs)
    assert len(viewers) == (4 if scenario == "flap" else 2 if recovered or scenario == "readonly" else 1)
    assert len(configs) == (attempts if scenario != "reauth" else 1)
    assert not configs[0]["adapt"]
    assert all(config.get("device_kind") == expected for config in configs)
    assert all("device_kind" not in proof for proof in proofs)
    check_hint_record(folder, expected, proofs[0]["key"])
    if scenario == "desktop":
        revised = dict(configs[0], rate_kbps=512)
        assert configs[0]["rate_kbps"] == 256
        if split:
            assert len(input_writers) == attempts
            assert len({p["session"] for p in proofs if p["codec"] == "input-v1"}) == attempts
            assert configs[0]["input"] is True
            if tiles:
                assert configs[0]["tile_codec"] == "dict-v1"
        # A live rate update cannot renegotiate input or the dictionary.
        change = {k: v for k, v in revised.items() if k not in ("input", "tile_codec", "device_kind")}
        assert live_changes == [(1, change)]
        assert configs[1] == revised
    else:
        assert not live_changes
        requested = {"busy": 512, "flap": 1024, "heartbeat": 2048}.get(scenario, 4096)
        assert all(c == configs[0] and c["rate_kbps"] == requested for c in configs)
    assert (not captures) == controller
    if controller:
        assert hellos == 1 + attempts  # Initial synthetic pairing, then one hello per login.
        assert all(c["role"] == "controller" and not c["display"] and not c["video"] for c in configs)
    # The server unregisters the claim only after the input worker releases held keys.
    # Even a closed capture can precede that asynchronous cleanup.
    deadline = time.monotonic() + 2
    while receiver._collaborators and time.monotonic() < deadline:
        time.sleep(.01)
    assert not receiver._collaborators
    assert all(c.closed for c in captures)
    assert not receiver.pc_pairs.reviews()
    events = [e for target in inputs for e in target.events]
    original = before_recovery if scenario == "touch" else events
    for kind, field, code in (("key", "code", 65), ("button", "button", 1)):
        assert [e["down"] for e in original if e["type"] == kind and e[field] == code] == [True, False]
    press = [dict(type="button", button=1, down=True)]
    resumed = []
    if controller_failure:
        pad = [dict(type="move", dx=17, dy=-9), dict(type="wheel", vertical=0, horizontal=-120)]
        press.extend(pad)
        assert [e for e in events if e["type"] in ("move", "wheel")] == pad
        assert [e["text"] for e in events if e["type"] == "text"] == ["before"]
    if scenario == "touch":
        press = [dict(type="pointer_button", x=12, y=30, button=1, down=True), dict(type="move_abs", x=28, y=40)]
        resumed = [dict(type="pointer_button", x=50, y=24, button=1, down=down) for down in (True, False)]
        resumed.append(dict(type="pointer_wheel", x=30, y=40, vertical=-240, horizontal=0))
        fresh = events[len(before_recovery):]
        assert not any(e["type"] == "key" and e["code"] == 65 for e in fresh)
        assert fresh[:6] == [
            dict(type="move_abs", x=50, y=24), dict(type="button", button=1, down=True),
            dict(type="move_abs", x=50, y=24), dict(type="button", button=1, down=False),
            dict(type="move_abs", x=30, y=40), dict(type="wheel", vertical=-240, horizontal=0)
        ]
        assert not any(e.get("button") == 1 or e["type"] == "wheel" for e in fresh[6:])
    expected = [[] for _ in configs]
    expected[0] = [dict(type="key", code=65, down=True), *press, dict(type="text", text="before")]
    if recovered:
        expected[-1] = resumed + [
            dict(type="key", code=66, down=True), dict(type="button", button=2, down=True),
            dict(type="button", button=2, down=False), dict(type="key", code=66, down=False),
            dict(type="text", text="after"), dict(type="key", code=67, down=True),
            dict(type="key", code=67, down=False), dict(type="stop")
        ]
    if split:
        assert list(commands.values()) == [[], [dict(type="stop")]]
        assert list(side_commands.values()) == [expected[0], expected[1][:-1]]
    else:
        assert list(commands.values()) == expected


@pytest.fixture(scope="module")
def mac_tile_packets(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("mac-tiles")
    command = mac_test_command("MacFrameEncoderTests.testCacheWrapOverwritesOldSlotAndPreservesCurrentReference")
    subprocess.run(command, env=dict(os.environ, HANDY_CACHE_TEST_DIR=str(tmp_path)), cwd=ROOT, timeout=90, check=True)
    packets = read_mac_packets(tmp_path / "synthetic-cache.bin")
    assert len(packets) == 262
    return packets


def read_mac_packets(path):
    wire = path.read_bytes()
    packets = []
    offset = 0
    while offset < len(wire):
        length, kind = struct.unpack_from("!Ic", wire, offset)
        end = offset + 4 + length
        assert 1 < length and end <= len(wire)
        packets.append((kind, wire[offset + 5:end]))
        offset = end
    return packets


def test_mac_scroll_replay(tmp_path):
    """Check every pixel after a sidebar change and a speculative frame the Mac never sent."""
    from PIL import Image, ImageChops
    from windows.pc_desktop import Decoder

    command = mac_test_command(
        "MacFrameEncoderTests.testChangingSidebarDoesNotReuseSignaturesFromAnotherViewportOrAnUnsentFrame")
    subprocess.run(command, env=dict(os.environ, HANDY_SCROLL_TEST_DIR=str(tmp_path)), cwd=ROOT,
                   timeout=90, check=True)
    packets = read_mac_packets(tmp_path / "synthetic-scroll.bin")
    moves = [(12, 40), (26, 40), (51, 55), (42, 55), (24, 40), (2, 40)]
    assert len(packets) > len(moves)
    # The bundled v3 decoder predates the platform hint. Replay the same
    # wire bytes and check every retained output on both implementations.
    decoder = Decoder(source_platform="macos") if "source_platform" in inspect.signature(Decoder).parameters else Decoder()
    retained = []
    for index, (kind, body) in enumerate(packets):
        assert kind == (b"F" if index else b"V")
        seq, image, _ = decoder.decode(kind, body)
        assert seq == index + 1
        if index < len(packets) - len(moves):
            continue
        assert body[15:17] == b"\x00\x01"  # One COPY before any patches.
        offset, left = moves[len(retained)]
        expected = Image.new("RGB", (512, 512))
        for y in range(512):
            source = (y + offset) % 512
            expected.paste((source % 256, source // 256 * 255, 0), (left, y, 501, y + 1))
        retained.append((image, expected))
    # The partial-paint viewer may still be displaying any of these snapshots.
    for index, (image, expected) in enumerate(retained):
        assert ImageChops.difference(image, expected).getbbox() is None, index


def test_mac_tile_cache_replay(mac_tile_packets):
    """Offline. Check the full RGB result of every Swift packet on both Windows decoders."""
    from PIL import Image, ImageChops
    from windows.pc_desktop import Decoder

    decoder = Decoder()
    expected = Image.new("RGB", (1024, 1024))
    for number, (kind, body) in enumerate(mac_tile_packets, 1):
        assert kind == (b"V" if number == 1 else b"F")
        seq, image, cursor = decoder.decode(kind, body)
        assert seq == number and cursor == (0, 0, False)
        if number == 2:
            expected.paste((0, 255, 0), (0, 0, 1024, 256))
            assert len(decoder.tiles) == 1
        elif number > 2:
            color = {261: 1, 262: 258}.get(number, number - 2)
            expected.paste((color & 255, color >> 8, 255), (960, 960, 1024, 1024))
        assert len(decoder.tiles) <= 256
        assert image.size == expected.size and ImageChops.difference(image, expected).getbbox() is None, number
    assert len(decoder.tiles) == 256


def test_mac_tile_viewer_snapshots(mac_tile_packets):
    """The newer partial-paint viewer must preserve every published base, including JPEG."""
    from windows import pc_desktop

    if not hasattr(pc_desktop, "update_box"):
        pytest.skip("Legacy viewer shares its JPEG canvas. Requires the Windows partial-paint viewer.")
    decoder = pc_desktop.Decoder()
    first, band, bottom = [decoder.decode(*packet)[1] for packet in mac_tile_packets[:3]]
    assert first.getbbox() is None
    assert band.getbbox() == (0, 0, 1024, 256)
    assert pc_desktop.update_box(band, first, first.size) == (0, 0, 1024, 256)
    assert pc_desktop.update_box(bottom, band, band.size) == (960, 960, 1024, 1024)
    assert pc_desktop.update_box(bottom, first, first.size) is None
    for packet in mac_tile_packets[3:]:
        decoder.decode(*packet)
    assert first.getbbox() is None
    assert band.getbbox() == (0, 0, 1024, 256)
    assert bottom.getpixel((1023, 1023)) == (1, 0, 255)


def run_mac_media_host(tmp_path, preview=False, edit=False, local_viewer=False):
    env = dict(os.environ, HANDY_TEST_LARGE_PREVIEW=str(int(preview)), HANDY_LOCAL_VIEWER=str(int(local_viewer)))
    env["HANDY_EDIT_HOST_DIR" if edit else "HANDY_VIDEO_HOST_DIR"] = str(tmp_path)
    case = "testEditHost" if edit else "testVideoHost"
    command = mac_test_command("MacReceiverTests." + case)
    with subprocess.Popen(command, env=env, cwd=ROOT) as child:
        try:
            deadline = time.monotonic() + 10
            port = tmp_path / "port"
            while not port.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            assert port.exists()
            if local_viewer:
                # A missing or older test bundle cannot silently pass without a viewer.
                deadline = time.monotonic() + 6
                while not (tmp_path / "synthetic-check").exists() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(.02)
                assert (tmp_path / "synthetic-check").exists()
                assert child.wait(timeout=40) == 0
                yield None
            else:
                yield int(port.read_text())
                assert child.wait(timeout=10) == 0
        finally:
            if child.poll() is None:
                child.terminate()


@pytest.fixture
def mac_video_host(tmp_path):
    yield from run_mac_media_host(tmp_path)


@pytest.fixture
def mac_preview_host(tmp_path):
    yield from run_mac_media_host(tmp_path, preview=True)


@pytest.fixture
def mac_edit_host(tmp_path):
    yield from run_mac_media_host(tmp_path, edit=True)


def apple_media_viewer(case, tmp_path, **options):
    local = not os.getenv("HANDY_TEST_SIMULATOR")
    with contextmanager(run_mac_media_host)(tmp_path, **options, local_viewer=local) as port:
        if not local:
            env = dict(os.environ, HANDY_TEST_DIR=str(tmp_path), HANDY_TEST_PORT=str(port))
            command, root = swift_client_command("PCSessionTests." + case, env)
            subprocess.run(command, env=env, cwd=root, check=True, timeout=90)


def test_swift_mac_edit(tmp_path):
    apple_media_viewer("testAppleEarlyEdit", tmp_path, edit=True)


def test_swift_mac_preview(tmp_path):
    apple_media_viewer("testAppleLargePreview", tmp_path, preview=True)


def test_swift_mac_video(tmp_path):
    apple_media_viewer("testAppleVideoDisplay", tmp_path)


def synthetic_viewer(port, tmp_path, monkeypatch):
    from windows import pc_pairing
    from windows.pc_client import Peer

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    peer = Peer(tmp_path / "synthetic", "127.0.0.1", port)

    def check(note):
        if note.startswith("请在对方电脑核对 "):
            (tmp_path / "synthetic-check").write_text(note.split("核对 ")[1][:14])

    peer.prepare(check)
    return peer


@pytest.mark.parametrize("rate", [256, 1024])
def test_windows_mac_edit(mac_edit_host, tmp_path, monkeypatch, rate):
    from windows.pc_desktop import Decoder, configuration

    peer = synthetic_viewer(mac_edit_host, tmp_path, monkeypatch)
    decoder = Decoder()
    with peer.connect("adaptive-v3") as channel:
        channel.send(configuration("office", rate=rate))
        assert channel.receive("ready")["capabilities"] == [
            "input", "keyboard-104-v1", "mac-regional-keys-v1", "reconfigure", "display-pause-v1", "desktop-end-v1"
        ]
        assert channel.receive("state")["width"] == 1920
        kind, body = channel.packet()
        charge = (5 + len(body)) / (rate * 125)
        seq, base, pos = decoder.decode(kind, body)
        assert kind == b"V" and seq == 1 and pos == (1919, 1079, True)
        channel.send(dict(type="ack", sequence=seq))
        start = time.monotonic()
        for down in (True, False):
            channel.send(dict(type="pointer_button", x=350, y=350, button=1, down=down))
        channel.send(dict(type="text", text="更新🙂"))
        kind, body = channel.packet()
        seq, frame, pos = decoder.decode(kind, body)
        cursor = time.monotonic() - start
        assert (kind, seq, len(body), pos) == (b"F", 2, 19, (350, 350, True)) and frame is base
        channel.send(dict(type="ack", sequence=seq))
        kind, body = channel.packet()
        seq, frame, pos = decoder.decode(kind, body)
        updated = time.monotonic() - start
        assert (kind, seq, pos) == (b"F", 3, (350, 350, True))
        assert struct.unpack_from("!HH", body, 15) == (0, 1)
        assert len(body) + 5 <= min(16384, rate * 125 // 10)
        assert frame.getpixel((350, 350)) == (0, 255, 0)
        assert frame.getpixel((300, 300)) == base.getpixel((300, 300))
        assert cursor < updated < charge
        channel.send(dict(type="ack", sequence=seq))
        channel.send(dict(type="stop"))
        print("Click to cursor and changed pixels, milliseconds", rate, round(cursor * 1000), round(updated * 1000))


@pytest.mark.parametrize("rate", [256, 1024])
def test_windows_mac_preview(mac_preview_host, tmp_path, monkeypatch, rate):
    from windows.pc_desktop import Decoder, configuration

    peer = synthetic_viewer(mac_preview_host, tmp_path, monkeypatch)
    decoder = Decoder()
    arrivals = []
    with peer.connect("adaptive-v3") as channel:
        channel.send(configuration("office", rate=rate))
        assert channel.receive("ready")["capabilities"] == ["reconfigure", "display-pause-v1", "desktop-end-v1"]
        assert channel.receive("state")["width"] == 4095
        for expected in (1, 2, 3):
            kind, body = channel.packet()
            while kind == b"J":
                assert body == {"type": "ping"}
                channel.send(dict(type="pong"))
                kind, body = channel.packet()
            seq, image, cursor = decoder.decode(kind, body)
            arrivals.append(time.monotonic())
            assert seq == expected and image.size == (4095, 2159)
            if expected == 1:
                assert kind == b"V" and len(body) + 5 <= max(120512, rate * 125)
                charge = (len(body) + 5) / (rate * 125)
                assert cursor == (4094, 2158, True)
                assert image.getpixel((110, 110))[2] > 180
                assert image.getpixel((3985, 2049))[0] > 180
                base = image
                print("Synthetic preview", rate, "kbps", len(body) + 5, "bytes")
            else:
                assert kind == b"F" and cursor == (350, 350, True)
                if expected == 2:
                    assert len(body) == 19 and image is base
                else:
                    assert struct.unpack_from("!HH", body, 15) == (0, 1)
                    assert image.getpixel((350, 350)) == (0, 255, 0)
                    assert image.getpixel((110, 110)) == base.getpixel((110, 110))
            channel.send(dict(type="ack", sequence=seq))
        channel.send(dict(type="stop"))
    cursor_seconds, edit_seconds = (t - arrivals[0] for t in arrivals[1:])
    assert cursor_seconds < charge
    assert edit_seconds > cursor_seconds
    print("Preview to cursor and edit, milliseconds", round(cursor_seconds * 1000), round(edit_seconds * 1000))


@pytest.mark.parametrize("strategy,enabled,rate,reject_at", [
    ("video", True, 4096, None), ("video", True, 4096, 2), ("video", True, 4096, 5),
    ("auto", True, 4096, None), ("video", False, 4096, None), ("video", True, 512, None),
])
def test_windows_mac_video(mac_video_host, tmp_path, monkeypatch, strategy, enabled, rate, reject_at):
    from windows.pc_desktop import Decoder, VideoError, configuration

    peer = synthetic_viewer(mac_video_host, tmp_path, monkeypatch)
    decoder = Decoder()
    with peer.connect("adaptive-v3") as channel:
        channel.send(dict(configuration(strategy, rate=rate), video=enabled))
        expect_video = strategy != "office" and enabled and rate >= 1024
        first_video = 2 if strategy == "auto" else 1
        ready = channel.receive("ready")
        assert ready["platform"] == "macos"
        assert ready["capabilities"] == (["reconfigure", "display-pause-v1"] +
                                         (["h264"] if expect_video else []) + ["desktop-end-v1"])
        assert channel.receive("state")["width"] == 321
        # Failure on the last motion still needs a fresh JPEG before any repair.
        repair = 7 if reject_at == 5 else 6
        for step in range(repair + 1):
            kind, body = channel.packet()
            if kind == b"J":
                assert body == {"type": "ping"}
                channel.send(dict(type="pong"))
                kind, body = channel.packet()
            if step == repair:
                assert kind == b"F"
            elif not expect_video or step < first_video or (reject_at is not None and step > reject_at):
                assert kind == b"V" and body[1] == 3
            else:
                assert kind == b"H" and body[1] == (3 if step == first_video else 2)
            if step == reject_at:
                # Damage the predictive picture only at the viewer. Real viewers skip its ACK.
                with pytest.raises(VideoError):
                    decoder.decode(kind, body[:19] + bytes(len(body) - 19))
                # Queue a new video budget *before* rejecting the current H.
                # A pending change must not re-enable a failed decoder.
                channel.send(configuration("video", rate=2048))
                channel.send(dict(type="video_error"))
                channel.send(dict(type="video_error"))
                status = channel.receive("status")
                assert status["rate_kbps"] == 2048 and status["strategy"] == "office"
                continue
            seq, image, cursor = decoder.decode(kind, body)
            assert seq == step + 1 and image.size == (321, 181) and cursor == (320, 180, True)
            t = min(step, 5)
            for point, rgb in [((0, 0), (204, 51 + 4 * t, 26)), ((320, 180), (26, 51 + 4 * t, 204)),
                               ((40 + 16 * t, 20), (255, 255, 255))]:
                assert max(abs(a - b) for a, b in zip(image.getpixel(point), rgb)) <= (1 if step == repair else 14)
            channel.send(dict(type="ack", sequence=seq))
        channel.send(dict(type="stop"))


@pytest.mark.skipif(os.environ.get("HANDY_PC_REGIONS_FIXTURE") != "1",
                    reason="Requires split adaptive-v4 with dict-v1. Run check-apple-windows.py --rc15 --rc15-4")
def test_windows_rejects_pending_mac_video(mac_video_host, tmp_path, monkeypatch):
    """Defer presentation, then reject a group of five pending AVC pictures."""
    from windows.pc_desktop import Decoder, VideoError, configuration

    peer = synthetic_viewer(mac_video_host, tmp_path, monkeypatch)
    with peer.connect("adaptive-v3", split=True, dict_tiles=True) as channel:
        assert channel.codec == "adaptive-v4" and channel.dict_tiles
        channel.send(dict(configuration("video"), input=False, tile_codec="dict-v1"))
        assert "h264" in channel.receive("ready")["capabilities"]
        assert channel.receive("state")["width"] == 321
        decoder = Decoder(source_platform="macos", dict_tiles=True)
        kind, body = channel.packet()
        assert kind == b"V" and decoder.decode(kind, body)[0] == 1
        channel.send(dict(type="ack", sequence=1))
        # A single blocked or unpresented H must not throttle a split desktop to one RTT.
        channel.sock.settimeout(4)

        def media():
            kind, body = channel.packet()
            if kind == b"J":
                assert body == {"type": "ping"}
                channel.send(dict(type="pong"))
                kind, body = channel.packet()
            return kind, body

        for seq in range(2, 7):
            kind, body = media()
            assert kind == b"H" and int.from_bytes(body[2:6], "big") == seq
            if seq == 2:
                assert decoder.decode(kind, body)[0] == 2
            if seq == 3:
                with pytest.raises(VideoError):
                    decoder.decode(kind, body[:19] + bytes(len(body) - 19))
        channel.send(dict(type="video_error"))
        channel.send(dict(type="video_error"))
        channel.send(dict(type="ack", sequence=2))  # Late paint from the retired group.
        decoder = Decoder(source_platform="macos", dict_tiles=True)
        for seq, wanted in [(7, b"V"), (8, b"F")]:
            kind, body = media()
            assert kind == wanted
            got, image, _ = decoder.decode(kind, body)
            assert got == seq and image.size == (321, 181)
            if kind == b"F":
                assert decoder.packed_frame and image.getpixel((120, 20)) == (255, 255, 255)
            channel.send(dict(type="ack", sequence=got))
        channel.send(dict(type="stop"))


def test_windows_mac_live_video(mac_video_host, tmp_path, monkeypatch):
    """Retune AVC, go below the video threshold, and return with an independent picture."""
    from windows.pc_desktop import Decoder, configuration

    decoder = Decoder()
    peer = synthetic_viewer(mac_video_host, tmp_path, monkeypatch)
    with peer.connect("adaptive-v3") as channel:
        channel.send(configuration("video", rate=4096))
        assert channel.receive("ready")["capabilities"] == ["reconfigure", "display-pause-v1", "h264", "desktop-end-v1"]
        assert channel.receive("state")["width"] == 321
        changes = {2: (2048, "video"), 3: (512, "office"), 4: (4096, "video")}
        for sequence, expected in enumerate((b"V", b"H", b"H", b"V", b"H", b"H", b"F"), 1):
            kind, body = channel.packet()
            assert kind == expected
            if kind == b"H":
                assert body[1] == (2 if sequence == 6 else 3)
            seq, image, cursor = decoder.decode(kind, body)
            assert seq == sequence and image.size == (321, 181) and cursor == (320, 180, True)
            if sequence == 4:
                assert channel.receive("ping") == {"type": "ping"}
                channel.send(dict(type="pong"))
            if sequence in changes:
                rate, effective = changes[sequence]
                channel.send(configuration("video", rate=rate))
            channel.send(dict(type="ack", sequence=seq))
            if sequence in changes:
                status = channel.receive("status")
                assert (status["rate_kbps"], status["strategy"]) == (rate, effective)
        channel.send(dict(type="stop"))


@pytest.fixture(params=["standalone", "companion"])
def mac_controller_host(tmp_path, request):
    dual = request.param == "companion"
    display_simulator = os.getenv("HANDY_TEST_DISPLAY_SIMULATOR") if dual else None
    local = request.function is test_swift_mac_controller and not (os.getenv("HANDY_TEST_SIMULATOR") or display_simulator)
    env = dict(os.environ, HANDY_CONTROLLER_HOST_DIR=str(tmp_path), HANDY_COMPANION_DISPLAY=str(int(dual)),
               HANDY_LOCAL_VIEWER=str(int(dual and not display_simulator)), HANDY_LOCAL_CONTROLLER=str(int(local)))
    command = mac_test_command("MacReceiverTests.testControllerHost")
    if local:
        subprocess.run(command, env=env, cwd=ROOT, check=True, timeout=55)
        assert (tmp_path / "released-1").exists()
        assert (tmp_path / "released-2").exists()
        if dual:
            assert (tmp_path / "invited").exists()
        yield None
        return
    with ExitStack() as stack:
        child = stack.enter_context(subprocess.Popen(command, env=env, cwd=ROOT))
        display = None
        try:
            deadline = time.monotonic() + 10
            port = tmp_path / "port"
            while not port.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            assert port.exists()
            if dual:
                if display_simulator:
                    assert display_simulator != os.getenv("HANDY_TEST_SIMULATOR")
                    viewer = dict(os.environ, HANDY_TEST_PORT=port.read_text(), HANDY_TEST_DIR=str(tmp_path),
                                  HANDY_TEST_SIMULATOR=display_simulator)
                    cmd, cwd = swift_client_command("PCSessionTests.testAppleCompanionDisplay", viewer)
                    display = stack.enter_context(subprocess.Popen(cmd, env=viewer, cwd=cwd))
                deadline = time.monotonic() + 90
                while not (tmp_path / "invited").exists():
                    assert child.poll() is None and (not display or display.poll() is None) and time.monotonic() < deadline
                    time.sleep(.02)
            yield int(port.read_text())
            assert (tmp_path / "released-2").exists()
            if display:
                assert display.wait(timeout=15) == 0
            assert child.wait(timeout=10) == 0
        finally:
            for process in (display, child):
                if process and process.poll() is None:
                    process.terminate()


def test_swift_mac_controller(mac_controller_host, tmp_path):
    if mac_controller_host is None:
        return  # Both native clients already ran within the host test.
    env = dict(os.environ, HANDY_TEST_DIR=str(tmp_path), HANDY_TEST_PORT=str(mac_controller_host))
    command, root = swift_client_command("PCSessionTests.testAppleControllerClient", env)
    subprocess.run(command, env=env, cwd=root, check=True, timeout=90)


def test_windows_mac_controller(mac_controller_host, tmp_path, monkeypatch):
    from windows import pc_pairing
    from windows.pc_client import Peer, PeerError
    from windows.pc_desktop import configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    peer = Peer(tmp_path / "synthetic", "127.0.0.1", mac_controller_host)

    def check(note):
        if note.startswith("请在对方电脑核对 "):
            (tmp_path / "synthetic-check").write_text(note.split("核对 ")[1][:14])

    peer.prepare(check)
    for number in (1, 2):
        with peer.connect("adaptive-v3") as channel:
            config = dict(configuration("office"), role="controller", display=False)
            channel.send(config)
            ready = channel.receive("ready")
            assert ready["platform"] == "macos" and ready["capabilities"] == ["input"]
            state = channel.receive("state")
            assert not state["display"] and not state["adapted"]
            rotated = number == 2 and (tmp_path / "invited").exists()
            assert (state["width"], state["height"]) == ((64, 128) if rotated else (128, 64))
            if number == 1:
                channel.send(config)
                channel.send(dict(type="move", dx=12, dy=-8))
                channel.send(dict(type="wheel", vertical=120, horizontal=0))
                channel.send(dict(type="key", code=65, down=True))
                channel.send(dict(type="button", button=1, down=True))
                channel.send(dict(type="text", text="控制😀"))
                with pytest.raises(PeerError, match="占用"):
                    with peer.connect("adaptive-v3") as other:
                        other.receive("ready")
                channel.sock.settimeout(7)
                channel.receive("ping")
                channel.send(dict(type="pong"))
                channel.send(dict(type="button", button=1, down=False))
                channel.send(dict(type="key", code=65, down=False))
            else:
                channel.send(dict(type="text", text="纯文字🙂\n"))
            channel.send(dict(type="stop"))
        deadline = time.monotonic() + 4
        while not (tmp_path / f"released-{number}").exists():
            assert time.monotonic() < deadline
            time.sleep(.01)


def test_mac_receiver(tmp_path, monkeypatch):
    from PIL import Image
    from tests.test_apple_interop_fixture import CURRENT_DESKTOP_CAPABILITIES, verify_apple_sessions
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
    command = mac_test_command("MacReceiverTests.testWindowsClient")
    with subprocess.Popen(command, env=env, cwd=ROOT) as child:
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
                assert ready["capabilities"] == CURRENT_DESKTOP_CAPABILITIES
                assert ready["fps_limit"] == 30
                assert channel.receive("state")["display"]
                decoder = Decoder()
                for expected in (1, 2, 3, 4):
                    seq, image, cursor = decoder.decode(*channel.packet())
                    assert seq == expected and image.size == (128, 64)
                    assert cursor == ((17, 6, True) if seq == 1 else (37, 12, True))
                    if expected == 1:
                        channel.send(dict(type="pointer_button", button=1, down=True, x=37, y=12))
                        # An unadvertised resolution change cannot mutate the native Mac canvas.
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

            # A separate, unrecorded display connection starts with an empty cache.
            released = tmp_path / "released"
            deadline = time.monotonic() + 4
            while not released.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            assert released.exists()
            with peer.connect("adaptive-v3") as channel:
                channel.send(configuration("office", rate=256))
                assert channel.receive("ready")["tile"] == 64
                assert channel.receive("state")["width"] == 259
                decoder = Decoder()
                expected = Image.new("RGB", (259, 131))
                for number, tag in enumerate((b"V", b"F", b"F"), 1):
                    kind, body = channel.packet()
                    assert kind == tag
                    seq, image, cursor = decoder.decode(kind, body)
                    assert seq == number and cursor == (0, 0, False)
                    if number == 2:
                        expected.paste((255, 0, 0), (64, 0, 128, 32))
                        expected.paste((0, 255, 0), (64, 32, 128, 64))
                        expected.paste((0, 0, 255), (256, 128, 259, 131))
                    if number == 3:
                        assert len(body) == 19 + 16
                        assert struct.unpack_from("!HHHHII", body, 19) == (128, 64, 64, 64, 1, 0)
                        expected.paste(expected.crop((64, 0, 128, 64)), (128, 64))
                    assert image.size == expected.size and image.tobytes() == expected.tobytes()
                    # Frame 3 depends on frame 2's tile cache, but only 3 is presented.
                    if number != 2:
                        channel.send(dict(type="ack", sequence=seq))
                for stale in (2, 3):
                    channel.send(dict(type="ack", sequence=stale))

                # The 3 tiles sent as real changes above need no JPEG repair.
                kind, body = channel.packet()
                assert kind == b"F" and struct.unpack_from("!HH", body, 15) == (0, 12)
                seq, image, cursor = decoder.decode(kind, body)
                assert seq == 4 and image.tobytes() == expected.tobytes()
                channel.receive("ping")
                channel.send(dict(type="pong"))
                channel.send(dict(type="move_abs", x=10, y=10))
                channel.send(dict(type="ack", sequence=seq))

                # A resize produces a new JPEG. Interleave a real edit with its two
                # independently acknowledged repairs, without sending any live pixels.
                assert channel.receive("state")["width"] == 513
                kind, body = channel.packet()
                assert kind == b"V"
                seq, preview, _ = decoder.decode(kind, body)
                expected = Image.new("RGB", (513, 513), "white")
                for y in range(3, 513, 16):
                    expected.paste("blue", (2, y, 511, y + 1))
                expected.paste("red", (510, 510, 513, 513))
                assert seq == 5 and preview.tobytes() != expected.tobytes()
                # A delayed ACK from the previous size must not enable old input on the new desktop.
                channel.send(dict(type="ack", sequence=4))
                channel.send(dict(type="text", text="obsolete"))
                channel.send(dict(type="ack", sequence=seq))
                channel.sock.settimeout(7)
                for number, count in [(6, 64), (7, 1), (8, 17)]:
                    kind, body = channel.packet()
                    while kind == b"J" and body["type"] == "ping":
                        channel.send(dict(type="pong"))
                        kind, body = channel.packet()
                    assert kind == b"F" and len(body) + 5 <= 3200
                    assert struct.unpack_from("!HH", body, 15) == (0, count)
                    seq, image, _ = decoder.decode(kind, body)
                    assert seq == number
                    if number == 6:
                        pressed = time.monotonic()
                        channel.send(dict(type="key", code=65, down=True))
                        channel.send(dict(type="key", code=65, down=False))
                    elif number == 7:
                        expected.paste("red", (12, 5, 13, 18))
                        assert image.getpixel((12, 5)) == (255, 0, 0)
                    else:
                        assert time.monotonic() - pressed >= .90
                        assert image.size == expected.size and image.tobytes() == expected.tobytes()
                        channel.receive("ping")
                        channel.send(dict(type="pong"))
                    channel.send(dict(type="ack", sequence=seq))

                # Both wheel forms move only the blue rules. A fixed red caret crosses
                # the copy boundary, so the post-copy PNGs must restore it too.
                for number, event, y0, count, copy in (
                    (9, dict(type="pointer_wheel", x=120, y=85, vertical=120, horizontal=0),
                     8, 8, (2, 3, 2, 8, 509, 497)),
                    # The reverse move includes five trailing blank rows, leaving only the caret.
                    (10, dict(type="wheel", vertical=-120, horizontal=0),
                     3, 1, (2, 8, 2, 3, 509, 502)),
                ):
                    channel.send(event)
                    kind, body = channel.packet()
                    assert kind == b"F" and len(body) + 5 <= 3200
                    assert struct.unpack_from("!HH", body, 15) == (1, count)
                    assert struct.unpack_from("!6H", body, 19) == copy
                    seq, image, cursor = decoder.decode(kind, body)
                    expected.paste("white", (0, 0, 513, 513))
                    for y in range(y0, 513, 16):
                        expected.paste("blue", (2, y, 511, y + 1))
                    expected.paste("red", (510, 510, 513, 513))
                    expected.paste("red", (12, 5, 13, 18))
                    assert seq == number and cursor == (0, 0, False)
                    assert image.tobytes() == expected.tobytes()
                    channel.send(dict(type="ack", sequence=seq))

                # Outlast the 15 s watchdog with only J keepalives. Motion resumes at
                # the next sequence without sending any of the unchanged captures.
                idle = time.monotonic()
                channel.sock.settimeout(7)
                while time.monotonic() - idle < 15:
                    channel.receive("ping")
                    channel.send(dict(type="pong"))
                channel.send(dict(type="move_abs", x=258, y=130))
                kind, body = channel.packet()
                assert kind == b"F" and len(body) == 19
                seq, image, cursor = decoder.decode(kind, body)
                assert seq == 11 and cursor == (258, 130, True)
                assert image.tobytes() == expected.tobytes()
                channel.send(dict(type="ack", sequence=seq))
                # A silent peer must still lose control despite continued static capture.
                idle = time.monotonic()
                with pytest.raises(PeerError, match="断开连接"):
                    for _ in range(7):
                        channel.receive("ping")
                assert 13 < time.monotonic() - idle < 22
            assert child.wait(timeout=10) == 0
            verify_apple_sessions(sessions, current_host=True)
            if os.environ.get("HANDY_PRINT_APPLE_FIXTURE") == "1":
                print("HANDY_APPLE_SESSIONS=" + json.dumps(sessions, separators=(",", ":")))
        finally:
            if child.poll() is None:
                child.terminate()


@pytest.mark.skipif(os.environ.get("HANDY_PC_SPLIT_FIXTURE") != "1",
                    reason="Requires the reviewed Windows RC, use check-apple-windows.py --rc")
def test_windows_approval_and_lock(tmp_path, monkeypatch):
    """A real RC 9 PC peer, in-memory Swift ledger and synthetic loopback screen."""
    if os.environ.get("HANDY_PC_RC9_FIXTURE") != "1":
        pytest.skip("Requires Windows RC 9")
    from windows import pc_pairing
    from windows.pc_client import HostLocked, Peer, PeerError, SessionBusy
    from windows.pc_desktop import configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    program = mac_test_command("MacPairingTests.testWindowsApprovalAndLock")
    env = dict(os.environ, HANDY_RC9_AUTH_DIR=str(tmp_path))
    with subprocess.Popen(program, env=env, cwd=ROOT) as child:
        def wait(name):
            marker = tmp_path / name
            deadline = time.monotonic() + 9
            while not marker.exists():
                assert child.poll() is None and time.monotonic() < deadline, name
                time.sleep(.02)
            return marker

        def peer(*, temporary=False):
            return Peer(tmp_path / "viewer", "127.0.0.1", port, temporary=temporary)

        def display(client):
            return client.connect("adaptive-v3", split=True)

        def configure(channel, *, control=True):
            config = configuration("office", rate=1024)
            config["input"] = control
            channel.send(config)
            return channel.receive("ready")

        try:
            port = int(wait("port").read_text())
            assert 0 < port < 65536
            for i in range(3):
                def approve(note):
                    if note.startswith("请在对方电脑核对 "):
                        (tmp_path / f"check-{i}").write_text(note.split("核对 ")[1][:14])

                client = peer(temporary=i == 0)
                client.prepare(approve)
                assert client.temporary is (i < 2)
                assert bool(pc_pairing.read_map(client.book)) is (i == 2)
                with display(client) as main:
                    ready = configure(main)
                    for feature in ["input", "input-v1"]:
                        assert (feature in ready["capabilities"]) is (i != 0)
                    if i != 0:
                        with client.connect_input(main.nonce):
                            if i == 2:
                                with display(peer()) as duplicate, pytest.raises(SessionBusy):
                                    configure(duplicate)
                            main.send(dict(type="stop"))
                    else:
                        main.send(dict(type="stop"))
                (tmp_path / f"end-{i}").touch()
                wait(f"ended-{i}")
                if i < 2:
                    # RC 9 consumes the ticket locally before a second TLS
                    # attempt. MacPairingTests separately replays a fresh signed
                    # visitor proof against the receiver after cancellation.
                    with pytest.raises(PeerError, match="临时访问已使用"):
                        display(client)
                client.cancel()

            # The remembered client should have no second approval request.
            resumed = peer()
            resumed.prepare(lambda _: pytest.fail("unexpected second review"))
            with display(resumed) as main:
                ready = configure(main, control=False)
                assert not {"input", "input-v1"}.intersection(ready["capabilities"])
                # Separate sockets can deliver the authenticated reconnect
                # before the previous stop reaches the receiver.
                returning = peer()
                returning.prepare(lambda _: pytest.fail("unexpected handoff review"))
                with display(returning) as replacement:
                    time.sleep(.08)
                    main.send(dict(type="stop"))
                    next_ready = configure(replacement)
                    assert "input-v1" in next_ready["capabilities"]
                    with returning.connect_input(replacement.nonce):
                        replacement.send(dict(type="stop"))
                returning.cancel()
            (tmp_path / "lock").touch()
            wait("locked")
            with display(peer()) as locked, pytest.raises(HostLocked):
                configure(locked)
            (tmp_path / "done").touch()
            assert child.wait(timeout=8) == 0
        finally:
            if child.poll() is None:
                child.terminate()


def rc9_viewer_keys(send):
    """Route synthetic Win32 messages through the real RC 9 viewer and its
    physical map. No Tk window, system input registration or actual desktop."""
    from types import SimpleNamespace
    from windows.pc_controls import Controls
    from windows.pc_viewer import Viewer

    view = Viewer.__new__(Viewer)
    view.native = SimpleNamespace(enabled=True)
    view.controls = Controls(send, platform="macos")
    view.cross_keys = view.win_next = False
    for vk, left, right in [(17, 0x1d, 0x11d), (16, 0x2a, 0x36), (18, 0x38, 0x138)]:
        view.key(vk, left << 16, True)
        view.key(vk, right << 16, True)
        first, last = (right, left) if vk == 16 else (left, right)
        view.key(vk, first << 16, False)
        view.key(vk, last << 16, False)
    for vk, scan in [(91, 0x15b), (92, 0x15c)]:
        view.key(vk, scan << 16, True)
        view.key(vk, (scan << 16) | (1 << 30), True)
        view.key(vk, scan << 16, False)
    view.controls.set_mapping({0x19d: 92, 0x136: 0x101})
    view.key(17, 0x11d << 16, True)
    view.key(92, 0x15c << 16, True)
    view.key(17, 0x11d << 16, False)
    view.key(16, 0x36 << 16, True)
    view.key(16, 0x36 << 16, False)
    view.key(92, 0x15c << 16, False)
    view.key(91, 0x15b << 16, True)
    view.release()
    view.key(92, 0x15c << 16, True)  # focus lost
    assert not view.controls.keys and not view.native.enabled


def test_windows_split_mac(monkeypatch):
    """The real RC Python client and a loopback-only Mac receiver with artificial I/O."""
    from tempfile import TemporaryDirectory
    from windows.pc_client import Peer, PeerError
    from windows.pc_controls import Controls
    from windows.pc_desktop import Decoder, ReceiverFeatures, configuration

    with TemporaryDirectory(prefix="handy-split-") as directory:
        folder = Path(directory)
        rc16 = os.environ.get("HANDY_PC_RC16_FIXTURE") == "1"
        styled = os.environ.get("HANDY_PC_STYLED_FIXTURE") == "1"
        hints = os.environ.get("HANDY_PC_HINTS_FIXTURE") == "1"
        env = dict(os.environ, HANDY_RC_HOST_DIR=directory)
        command = mac_test_command("MacReceiverTests.testWindowsSplitClient")
        with subprocess.Popen(command, env=env, cwd=ROOT) as child:
            def wait(name):
                deadline = time.monotonic() + 8
                marker = folder / name
                while not marker.exists():
                    assert child.poll() is None and time.monotonic() < deadline, name
                    time.sleep(.02)
                return marker

            try:
                port = int(wait("port").read_text())
                assert 0 < port < 65536
                first = synthetic_viewer(port, folder, monkeypatch)
                identity = folder / "synthetic"

                def secondary():
                    return Peer(identity, "127.0.0.1", port)

                def display(peer, *, dictionary=True):
                    options = {"device_hints": True} if hints else {}
                    return peer.connect("adaptive-v3", split=True, dict_tiles=dictionary, **options)

                def first_frame(channel, number, keys=None):
                    assert channel.receive("state")["display"] is True
                    kind, body = channel.packet()
                    decoder = Decoder(source_platform="macos", dict_tiles=channel.dict_tiles)
                    seq, image, _ = decoder.decode(kind, body)
                    assert seq == 1 and image.size == (259, 131)
                    # Send before the first presentation. Neither the new budget nor the
                    # coalesced interim choice may release that frame or reset the canvas.
                    channel.send(configuration("office", rate=2048))
                    channel.send(configuration("office", rate=512))
                    channel.send(dict(type="ack", sequence=seq))
                    wait(f"ack-{number}")
                    status = channel.receive("status")
                    assert (status["width"], status["height"], status["role"]) == (259, 131, "display")
                    assert (status["rate_kbps"], status["strategy"]) == (512, "office")
                    kind, body = channel.packet()
                    seq, changed, _ = decoder.decode(kind, body)
                    assert kind == b"F" and seq == 2 and changed.size == image.size
                    assert decoder.packed_frame is channel.dict_tiles
                    assert changed.getpixel((258, 130)) == (0, 0, 255)
                    if keys is not None:
                        (folder / "remap").touch()
                    channel.send(dict(type="ack", sequence=2))
                    if keys is not None:
                        # Same transmitted size, new logical display. The host must
                        # ignore input on both sides of the display acknowledgment
                        # until the independent input channel confirms its marker.
                        wait("source-paused")
                        state = channel.receive("state")
                        assert (state["width"], state["height"]) == changed.size
                        kind, body = channel.packet()
                        seq, refreshed, _ = decoder.decode(kind, body)
                        assert kind == b"V" and seq == 3 and refreshed.size == changed.size
                        keys.send(dict(type="text", text="before-ack"))
                        channel.send(dict(type="ack", sequence=seq))
                        ping = keys.receive("ping")
                        assert ping["fence"] and not (folder / "source-confirmed").exists()
                        keys.send(dict(type="text", text="before-fence"))
                        keys.send(dict(ping, type="pong"))
                        wait("source-confirmed")

                def configure(channel, control):
                    assert channel.codec == "adaptive-v4"
                    config = configuration("office", rate=1024)
                    config["input"] = control
                    if channel.dict_tiles:
                        config["tile_codec"] = "dict-v1"
                    if hints:
                        assert channel.device_hints
                        config["device_kind"] = "tower"
                    channel.send(config)
                    ready = channel.receive("ready")
                    assert ready.get("device_kind") == ("air" if hints else None)
                    assert ready["codec"] == "adaptive-v4" and ready["platform"] == "macos"
                    features = ReceiverFeatures(ready, request_control=control)
                    assert features.supports("files-v2") and features.supports("reconfigure")
                    assert not features.supports("display-mode")
                    for name in ("input", "input-v1", "clipboard-v1", "clipboard-runs-v1"):
                        assert features.supports(name) is control
                        assert (name in ready["capabilities"]) is control
                    assert ("clipboard-copy-v1" in ready["capabilities"]) is (control and rc16)
                    if rc16:
                        assert features.supports("clipboard-copy-v1") is control

                with display(first) as main:
                    assert main.dict_tiles
                    configure(main, True)
                    nonce = main.nonce
                    with first.connect_input(nonce) as keys:
                        if hints:
                            assert not keys.device_hints
                        first_frame(main, 1, keys)
                        if rc16:
                            # Actual Windows button mapping over the bound TLS input link.
                            mouse = Controls(keys.send, platform="macos")
                            for _ in range(3):
                                mouse.button(1, True, (37, 12))
                                mouse.button(1, False, (37, 12))
                            assert not mouse.buttons
                        else:
                            for down in (True, False):
                                keys.send(dict(type="pointer_button", x=37, y=12, button=1, down=down))
                        keys.send(dict(type="text", text="更新🙂"))
                        wait("input")
                        with secondary().connect("clipboard-v1") as board:
                            board.send(dict(type="get"))
                            assert board.receive("text") == {"type": "text", "text": "SYNTHETIC"}
                        with secondary().connect("clipboard-v1") as board:
                            board.send(dict(type="text", text="本机回环🙂"))
                            assert board.receive("done") == {"type": "done"}
                        if styled:
                            # Exercise the wire contract with the PC client transport. No native clipboard.
                            text = "A中🙂<&>\n混排Z"
                            runs = [dict(start=1, length=3, style=1), dict(start=4, length=3, style=6),
                                    dict(start=8, length=2, style=7)]
                            with secondary().connect("clipboard-v1") as board:
                                board.send(dict(type="styled", text=text, runs=runs))
                                assert board.receive("done") == {"type": "done"}
                            with secondary().connect("clipboard-v1") as board:
                                # The start falls inside a surrogate pair.
                                board.send(dict(type="styled", text=text, runs=[dict(start=3, length=1, style=1)]))
                                with pytest.raises(PeerError, match="剪贴板忙或内容不支持"):
                                    board.receive("done")

                        if rc16:
                            from windows import pc_clipboard
                            from windows.pc_viewer import MAC_SHORTCUTS

                            pasted = []

                            def memory_board(value=None, *, text_guard):
                                text_guard()
                                if value is None:
                                    return "Windows 新选区🙂"
                                pasted.append(value)

                            controls = Controls(keys.send, platform="macos")
                            modifier = controls.shortcut_modifier
                            with monkeypatch.context() as isolated:
                                isolated.setattr(pc_clipboard, "clipboard", memory_board)
                                isolated.setattr(pc_clipboard, "sequence", lambda: 71)
                                pc_clipboard.exchange(secondary(), True, None, text_sequence=71)
                                controls.chord(modifier, 86)
                                pc_clipboard.exchange(secondary(), False, None, lambda: controls.chord(modifier, 67),
                                                      text_sequence=71)
                            assert pasted == ["Mac 新选区🙂"]
                            for label in ("左侧桌面", "右侧桌面", "聚焦搜索"):
                                controls.chord(*next(codes for name, codes in MAC_SHORTCUTS if name.startswith(label)))

                        browser = secondary()
                        root = browser.browse()
                        assert root.location.root == "transfer" and root.writable
                        assert root.rows == [("资料", None)]
                        sub = root.location.child("资料")
                        sample = folder / "样本.bin"
                        sample.write_bytes(bytes(range(256)) * 509)
                        stored = browser.upload(sample, lambda *_: None, location=sub)
                        assert stored == sample.name
                        assert browser.browse(sub, roots=root.roots).rows == [(stored, sample.stat().st_size)]
                        saved = browser.download(stored, folder, lambda *_: None, location=sub)
                        assert saved != sample and saved.read_bytes() == sample.read_bytes()
                        if os.environ.get("HANDY_PC_RC9_FIXTURE") == "1":
                            rc9_viewer_keys(keys.send)
                        else:
                            # Older viewers filter Win. Test those wire codes separately.
                            focused = Controls(keys.send)
                            for vk, scan, down in [(17, 0x1d, True), (17, 0x11d, True),
                                                   (17, 0x1d, False), (17, 0x11d, False),
                                                   (16, 0x2a, True), (16, 0x36, True),
                                                   (16, 0x36, False), (16, 0x2a, False)]:
                                focused.key(vk, scan << 16, down)
                            for code in (91, 92):
                                keys.send(dict(type="key", code=code, down=True))
                                keys.send(dict(type="key", code=code, down=False))
                        for code in (0x1db, 0x1dc):
                            keys.send(dict(type="key", code=code, down=True))
                            keys.send(dict(type="key", code=code, down=False))
                        keys.send(dict(type="key", code=65, down=True))
                        wait("held")
                        main.send(dict(type="stop"))
                        wait("released-1")

                with pytest.raises(PeerError, match="剪贴板"):
                    secondary().connect("clipboard-v1")
                # Reuse only the previously authorized identity with a fresh nonce.
                resumed = Peer(identity, "127.0.0.1", port, resume_pin=first.fingerprint)
                with display(resumed, dictionary=False) as main:
                    assert main.nonce != nonce and not main.dict_tiles
                    configure(main, False)
                    first_frame(main, 2)
                    with pytest.raises(PeerError, match="剪贴板"):
                        secondary().connect("clipboard-v1")
                    main.send(dict(type="stop"))
                    wait("released-2")
                assert child.wait(timeout=8) == 0
            finally:
                if child.poll() is None:
                    child.terminate()
