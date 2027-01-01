"""A-067 RC 32 preview, menu-copy checks and unmodified RC 33 clipboard sync."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import os
import threading
import time
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from scripts.test_apple_loopback import run_swift_client
from scripts.test_apple_multisession import verified_child
from tests.test_office_server import service
from tests.test_office_session_v3 import setup


sync = pytest.mark.skipif(os.environ.get("HANDY_SYNC_PREVIEW") != "1" and os.environ.get("HANDY_SYNC_RC33") != "1",
                          reason="Use --rc15 --rc15-33 --sessions-only clipboard or the RC 32 preview")
TEXT = "  A中\r\n\n\n\t🙂  "
SYNC = "clipboard-sync-v1"


@contextmanager
def windows_desktop(tmp_path, monkeypatch, *, live_viewer=False, quick_win=0):
    from windows import pc_pairing
    from windows.pc_client import Peer
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testClipboardSyncPeer",
                                                  HANDY_SYNC_HOST=str(tmp_path),
                                                  HANDY_TEST_QUICK_WIN=str(quick_win),
                                                  HANDY_TEST_SYNC_VIEWER=str(int(live_viewer))))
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
        yield peer, viewer, nonce, wait, frame
        (tmp_path / "done").touch()
        viewer.cancel()
        task.result(timeout=5)


def _attach_window(tmp_path, peer, viewer):
    from tests.test_pc_clipboard_shortcuts import active
    from windows.pc_controls import Controls

    hub, _, view = active(tmp_path)
    hub.data = peer.data
    del hub.viewers[view.address]
    view.address = peer.address
    hub.viewers[view.address] = view
    view.job.peer, view.desktop = peer, viewer
    view.controls = Controls(viewer.send, platform="macos")
    return view


@pytest.mark.skipif(os.environ.get("HANDY_TEST_MENU_PASTE") != "1", reason="Use --clipboard-menu-fix")
def test_windows_menu_copy_keeps_its_revision(tmp_path, monkeypatch):
    from windows import pc_clipboard

    reads = []
    revision = [101]

    def memory(*, text_guard=None):
        if text_guard:
            text_guard()
        reads.append(revision[0])
        return TEXT

    monkeypatch.setattr(pc_clipboard, "clipboard", memory)
    monkeypatch.setattr(pc_clipboard, "sequence", lambda: revision[0])
    with windows_desktop(tmp_path, monkeypatch) as (peer, viewer, _, wait, _):
        assert viewer.receiver.platform == "macos" and viewer.receiver.supports("clipboard-copy-v1")
        assert not viewer.receiver.supports(SYNC)
        view = _attach_window(tmp_path, peer, viewer)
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


@sync
def test_windows_controls_mac(tmp_path, monkeypatch):
    from windows.pc_client import Peer

    with windows_desktop(tmp_path, monkeypatch) as (peer, viewer, nonce, _, _):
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


@pytest.mark.skipif(os.environ.get("HANDY_SYNC_RC33") != "1", reason="Requires Windows RC 33")
@pytest.mark.parametrize("immediate", [False, True])
def test_windows_sync_viewer(tmp_path, monkeypatch, immediate):
    """Drive RC 33's actual viewer, sync worker and shortcuts against a Swift host."""
    _sync_viewer(tmp_path, monkeypatch, immediate)


@pytest.mark.skipif(os.environ.get("HANDY_WIN_PASTE_CHECK") != "1", reason="Requires A-083 on RC 43")
@pytest.mark.parametrize("win", [91, 92])
def test_win_v_during_mac_menu_import(tmp_path, monkeypatch, win):
    """Release a physical Win+V while the in-memory Windows write is still open."""
    _sync_viewer(tmp_path, monkeypatch, True, quick_win=win)


def _sync_viewer(tmp_path, monkeypatch, immediate, *, quick_win=0):
    from tests.test_pc_sync import Memory
    from windows import pc_clipboard, pc_sync_link

    board = Memory("preexisting")
    publishing, release = threading.Event(), threading.Event()
    if quick_win:
        from tests.test_pc_win_shortcuts import FakeApi
        from windows.pc_win_shortcuts import WinShortcuts

        copy = board.copy

        def pause_menu_write(value):
            number = copy(value)
            if value == "menu B":
                publishing.set()
                if not release.wait(4):
                    raise OSError("No simulated shortcut during publication")
            return number

        board.copy = pause_menu_write
    monkeypatch.setattr(pc_sync_link, "pc_sync_native", board)
    monkeypatch.setattr(pc_sync_link, "available", lambda: board.live)
    for name in ("clipboard", "sequence"):
        monkeypatch.setattr(pc_clipboard, name, Mock(side_effect=AssertionError("Unexpected legacy access")))
    with windows_desktop(tmp_path, monkeypatch, live_viewer=True, quick_win=quick_win) as (peer, viewer, _, wait, frame):
        assert viewer.receiver.platform == "macos" and viewer.receiver.supports(SYNC)
        view = _attach_window(tmp_path, peer, viewer)

        def paste(index):
            if index == 1 and quick_win:
                api = FakeApi()
                gate = WinShortcuts(101, [101, 103], view.key, api=api)
                try:
                    assert gate.start()
                    for key, down in [(quick_win, True), (86, True), (86, False), (quick_win, False)]:
                        assert api.filters[0](key, down)
                    gate.dispatch()
                    assert not view.controls.keys
                finally:
                    gate.stop()
                    release.set()
            else:
                view.clipboard_shortcut(86)

            def observed():
                if quick_win and view._sync_link.ready.is_set():
                    assert not view._sync_link.model.refused.is_set()
                view.poll_sync()
                assert view._sync_link and not view._sync_link.failed.is_set()
                return (tmp_path / f"pasted-{index}").exists()

            wait("native Mac paste", observed)

        try:
            view.frame = frame
            view.focused()
            view.poll()
            link = view._sync_link
            assert link and link.ready.wait(3) and not link.failed.is_set()
            assert not board.reads and not board.writes
            first = board.copy(TEXT)
            wait("automatic write and receipt", lambda: board.reads == [first] and link.model._sent is None)
            paste(0)
            wait("Mac menu copy in Windows", publishing.is_set if quick_win else lambda: board.writes == ["menu B"])
            assert board.value == "menu B"
            paste(1)
            paste(2)
            assert board.reads == [first]
            view.window.focus_get.return_value = None
            view.canvas_focus_out()
            assert link.done.wait(2)
            again = board.copy(TEXT)
            view.window.focus_get.return_value = view.canvas
            view.canvas_focus_in()
            assert view._sync_link and view._sync_link is not link
            if not immediate:
                assert view._sync_link.ready.wait(3)
                time.sleep(.30)
                assert board.reads == [first] and board.value == TEXT
            paste(3)
            assert board.reads == [first, again] and board.writes == ["menu B"]
            assert not pc_clipboard.clipboard.called and not pc_clipboard.sequence.called
        finally:
            release.set()
            view.lost_focus()


@sync
def test_mac_controls_windows(service, monkeypatch):
    host, _, _, _, inputs, _, folder = service
    assert host.host == "127.0.0.1"
    if os.environ.get("HANDY_SYNC_RC33") == "1":
        return _production_host(service, monkeypatch)
    setup(host)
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


def _memory_board(host, monkeypatch):
    from tests.test_pc_sync_host import host_board

    assert host.host == "127.0.0.1"
    board = host_board(host)
    decide = host.pc_pairs.decide
    monkeypatch.setattr(host.pc_pairs, "decide", lambda token, allow: decide(token, allow, clipboard=True))
    return board


def _production_host(service, monkeypatch):
    """Keep the actual PC authentication, frame ACK, sync and version code."""
    from tests.test_pc_remote import wait_for

    host, _, _, _, inputs, _, folder = service
    board = _memory_board(host, monkeypatch)
    write = host._write
    receipts, menu = [], []

    async def written(writer, lock, kind, value, *args, **kwargs):
        result = await write(writer, lock, kind, value, *args, **kwargs)
        if kind == b"J" and type(value) is dict and value.get("type") == "sync_result":
            assert value["result"] == "ok" and UUID(value["id"]) not in receipts
            receipts.append(UUID(value["id"]))
            if len(receipts) == 1:
                # A new local selection after the first genuine receipt.
                assert board.writes == [TEXT]
                menu.append(board.copy("menu B"))
        return result

    monkeypatch.setattr(host, "_write", written)
    env = dict(os.environ, HANDY_TEST_PORT=str(host.port), HANDY_TEST_DIR=str(folder))
    run_swift_client(service, "PCSessionTests.testClipboardSyncHost", env)
    # The peer can finish reading before the server resumes after drain().
    wait_for(lambda: len(receipts) >= 2)
    assert len(receipts) == 2 and inputs and all(not item.events for item in inputs)
    assert board.writes == [TEXT, TEXT] and board.reads == menu and len(menu) == 1


@pytest.mark.skipif(os.environ.get("HANDY_SYNC_RC33") != "1", reason="Requires Windows RC 33")
def test_mac_sync_viewer(service, monkeypatch):
    """Check the clipboard at each V-down, including after the primary desktop was paused."""
    from tests.test_office_server import FakeInput
    from windows import pc_clipboard

    host, _, _, _, inputs, _, folder = service
    board = _memory_board(host, monkeypatch)
    monkeypatch.setattr(pc_clipboard, "clipboard", Mock(side_effect=AssertionError("Unexpected legacy write")))
    write, apply = host._write, FakeInput.apply
    pasted, receipts, menus, baselines = [], [], [], []

    async def written(writer, lock, kind, value, *args, **kwargs):
        result = await write(writer, lock, kind, value, *args, **kwargs)
        if kind == b"J" and type(value) is dict:
            if value.get("type") == "sync_ready":
                baselines.append(UUID(value["rev"]))
            if value.get("type") == "sync_result":
                assert value["result"] == "ok"
                receipts.append(UUID(value["id"]))
                (folder / f"receipt-{len(receipts)}").touch()
            if value.get("type") == "display_paused" and value["paused"]:
                (folder / "parked").touch()
        return result

    def observe(self, event):
        apply(self, event)
        if event.get("code") == 86 and event.get("down"):
            pasted.append(board.value)
            if len(pasted) == 1:
                menus.append(board.copy("menu B"))
        if event.get("code") == 17 and event.get("down") is False:
            (folder / f"pasted-{len(pasted)}").touch()

    monkeypatch.setattr(host, "_write", written)
    monkeypatch.setattr(FakeInput, "apply", observe)
    env = dict(os.environ, HANDY_TEST_PORT=str(host.port), HANDY_TEST_DIR=str(folder))
    run_swift_client(service, "PCSessionTests.testClipboardSyncReturn", env)
    assert len(baselines) == len(set(baselines)) == len(receipts) == len(set(receipts)) == 2
    assert pasted == [TEXT, "menu B", "menu B", TEXT]
    assert board.writes == [TEXT, TEXT] and board.reads == menus and len(menus) == 1
    assert not pc_clipboard.clipboard.called
    keys = [(e["code"], e["down"]) for sink in inputs for e in sink.events if e["type"] == "key"]
    assert keys == [(17, True), (86, True), (86, False), (17, False)] * 4
