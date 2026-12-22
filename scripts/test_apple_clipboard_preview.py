"""A-067 independent preview and unmodified post-RC 32 clipboard shortcut checks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import os
from uuid import UUID, uuid4

import pytest

from scripts.test_apple_loopback import run_swift_client
from scripts.test_apple_multisession import verified_child
from tests.test_office_server import service
from tests.test_office_session_v3 import setup


preview = pytest.mark.skipif(os.environ.get("HANDY_SYNC_PREVIEW") != "1",
                             reason="Use --rc15 --rc15-32 --sessions-only clipboard --preview-clipboard-sync")
TEXT = "  A中\r\n\n\n\t🙂  "
SYNC = "clipboard-sync-v1"


@contextmanager
def windows_desktop(tmp_path, monkeypatch):
    from windows import pc_pairing
    from windows.pc_client import Peer
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testClipboardSyncPeer",
                                                  HANDY_SYNC_HOST=str(tmp_path)))
        wait("listener", lambda: (tmp_path / "port").is_file())
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536
        peer = Peer(tmp_path / "viewer", "127.0.0.1", port)

        def approve(note):
            if note.startswith("请在对方电脑核对 "):
                partial = tmp_path / "partial"
                partial.write_text(note.split("核对 ")[1][:14])
                partial.replace(tmp_path / "check")

        peer.prepare(approve)
        assert not peer.temporary
        parent = []
        attach = peer.connect_input

        def bind(session, **kwargs):
            side = attach(session, **kwargs)
            parent.append(session)
            return side

        monkeypatch.setattr(peer, "connect_input", bind)
        viewer = Desktop(peer, ack_on_paint=True)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        stack.callback(viewer.cancel)
        task = pool.submit(viewer.run, configuration())
        frame = viewer.frames.get(timeout=5)
        assert viewer.presented(frame[0]) and viewer.split_input and viewer.receiver.supports("clipboard-v1")
        wait("first acknowledged frame", lambda: (tmp_path / "ack").exists())
        nonce, = parent
        yield peer, viewer, nonce, wait
        (tmp_path / "done").touch()
        viewer.cancel()
        task.result(timeout=5)


@pytest.mark.skipif(os.environ.get("HANDY_TEST_MENU_PASTE") != "1", reason="Use --clipboard-menu-fix")
def test_windows_menu_copy_keeps_its_revision(tmp_path, monkeypatch):
    from tests.test_pc_clipboard_shortcuts import active
    from windows import pc_clipboard
    from windows.pc_controls import Controls

    reads = []
    revision = [101]

    def memory(*, text_guard=None):
        if text_guard:
            text_guard()
        reads.append(revision[0])
        return TEXT

    monkeypatch.setattr(pc_clipboard, "clipboard", memory)
    monkeypatch.setattr(pc_clipboard, "sequence", lambda: revision[0])
    with windows_desktop(tmp_path, monkeypatch) as (peer, viewer, _, wait):
        assert viewer.receiver.platform == "macos" and viewer.receiver.supports("clipboard-copy-v1")
        hub, _, view = active(tmp_path)
        hub.data = peer.data
        del hub.viewers[view.address]
        view.address = peer.address
        hub.viewers[view.address] = view
        view.job.peer, view.desktop = peer, viewer
        view.controls = Controls(viewer.send, platform="macos")
        try:
            for i, value in enumerate((102, 102, 102, 103)):
                revision[0] = value
                view.clipboard_shortcut(86)
                if job := view.clip_job:
                    assert job.done.wait(4) and not job.error
                view.poll()
                wait("Mac paste", lambda: (tmp_path / f"pasted-{i}").is_file())
            assert reads == [102, 103]
        finally:
            view.cancel_clip()


@pytest.mark.skipif(os.environ.get("HANDY_TEST_MENU_PASTE") != "1", reason="Use --clipboard-menu-fix")
@pytest.mark.parametrize("inline", [True, False])
def test_mac_preserves_the_windows_menu_copy(service, monkeypatch, inline):
    from tests.test_office_server import FakeInput
    from windows import pc_clipboard

    host, _, _, _, inputs, _, folder = service
    setup(host)
    assert host.host == "127.0.0.1"
    decide = host.pc_pairs.decide
    monkeypatch.setattr(host.pc_pairs, "decide", lambda token, allow: decide(token, allow, clipboard=True))
    monkeypatch.setattr(host, "_input_clipboard_enabled", inline)
    original = FakeInput.apply
    board, writes, pasted = [None], [], []
    # This loopback has no Windows desktop. Use the same fake availability
    # as the Windows tests, then lock the fake desktop before one last write.
    monkeypatch.setattr(host, "_desktop_available", lambda: len(pasted) < 4)

    def write(value):
        assert value == TEXT
        board[0] = value
        writes.append(value)

    def observe(self, event):
        original(self, event)
        if event.get("code") == 86 and event.get("down"):
            pasted.append(board[0])
            if len(pasted) == 1:
                board[0] = "menu B"
        if event.get("code") == 17 and event.get("down") is False:
            (folder / f"pasted-{len(pasted) - 1}").touch()

    monkeypatch.setattr(FakeInput, "apply", observe)
    monkeypatch.setattr(pc_clipboard, "clipboard", write)
    env = dict(os.environ, HANDY_TEST_PORT=str(host.port), HANDY_TEST_DIR=str(folder),
               HANDY_TEST_MENU_INLINE=str(int(inline)))
    run_swift_client(service, "PCSessionTests.testMenuPasteHost", env)
    assert len(inputs) == 1 and len(inputs[0].events) == 16
    assert writes == [TEXT, TEXT] and pasted == [TEXT, "menu B", "menu B", TEXT]


@preview
def test_windows_controls_mac(tmp_path, monkeypatch):
    from windows.pc_client import Peer

    with windows_desktop(tmp_path, monkeypatch) as (peer, viewer, nonce, _):
        assert viewer.receiver.supports(SYNC)
        side = Peer(peer.data, peer.address, peer.port)
        side.expected_pin, side.expected_public_id = peer.fingerprint, peer.public_id
        with side.connect(SYNC, session=nonce) as channel:
            ready = channel.receive("sync_ready")
            assert set(ready) == {"type", "rev"} and UUID(ready["rev"])

            def put(base, expected):
                request = str(uuid4())
                channel.send(dict(type="sync_put", id=request, base=base, text=TEXT))
                result = channel.receive("sync_result")
                assert set(result) == {"type", "id", "rev", "result"}
                assert UUID(result["id"]) == UUID(request) and result["result"] == expected
                return UUID(result["rev"])

            first = put(ready["rev"], "ok")
            change = channel.receive("sync_change")
            assert set(change) == {"type", "rev", "text"} and change["text"] == "menu B"
            newest = UUID(change["rev"])
            assert first != newest
            assert put(str(first), "conflict") == newest
            assert put(str(newest), "ok") != newest


@preview
def test_mac_controls_windows(service, monkeypatch):
    host, _, _, _, inputs, _, folder = service
    setup(host)
    assert host.host == "127.0.0.1"
    decide = host.pc_pairs.decide
    monkeypatch.setattr(host.pc_pairs, "decide", lambda token, allow: decide(token, allow, clipboard=True))
    monkeypatch.setattr(host, "_input_clipboard_enabled", True)
    replies = []

    async def serve(receive, send, current):
        version = str(uuid4())
        current()
        await send(dict(type="sync_ready", rev=version))
        for turn in range(2):
            value = await receive()
            current()
            assert set(value) == {"type", "id", "base", "text"}
            assert value["type"] == "sync_put" and UUID(value["base"]) == UUID(version)
            assert value["text"].encode() == TEXT.encode()
            assert UUID(value["id"]) not in replies
            replies.append(UUID(value["id"]))
            version = str(uuid4())
            await send(dict(type="sync_result", id=value["id"], rev=version, result="ok"))
            if turn == 0:
                version = str(uuid4())
                current()
                await send(dict(type="sync_change", rev=version, text="menu B"))

    monkeypatch.setattr(host, "_clipboard_preview", serve, raising=False)
    env = dict(os.environ, HANDY_TEST_PORT=str(host.port), HANDY_TEST_DIR=str(folder))
    run_swift_client(service, "PCSessionTests.testClipboardSyncHost", env)
    assert len(replies) == 2 and inputs and all(not item.events for item in inputs)
