"""Reviewed RC 19+ controllers. Only isolated test peers and in-memory event sinks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os

import pytest

from scripts.test_apple_loopback import ROOT, run_swift_client, synthetic_viewer
from scripts.test_apple_multisession import verified_child
from tests.test_office_server import service, FakeInput
from tests.test_office_session_v3 import setup

pytestmark = pytest.mark.skipif(os.environ.get("HANDY_PC_RC19_FIXTURE") != "1",
                                reason="Requires the reviewed Windows RC 19 peer")


def positions():
    directory = ROOT / "docs/protocol"
    previous = json.loads((directory / "pc-physical-keys-v1.json").read_text())
    current = json.loads((directory / "pc-physical-keys-v2.json").read_text())
    assert current["schema"] == 2 and current["capability"] == "keyboard-104-v1"
    assert len(current["positions"]) == 104
    pairs = dict(current["positions"])
    assert len(pairs) == len(set(pairs.values())) == 104
    assert dict(previous["positions"]).items() <= pairs.items()
    return sorted(pairs, key=pairs.get)


def chord(*codes):
    return [dict(type="key", code=code, down=down) for down in (True, False)
            for code in (codes if down else reversed(codes))]


def send_rc37_shortcuts(controls, menu):
    from tests.test_pc_win_shortcuts import FakeApi
    from windows.pc_win_shortcuts import WinShortcuts

    controls.set_mac_shortcuts(False)
    controls.chord(*next(keys for name, keys in menu if name.startswith("当前应用设置")))
    api = FakeApi()
    gate = WinShortcuts(101, [103], controls.key, api=api)
    assert gate.start()
    try:
        handler, = api.filters
        for win, key in ((91, 188), (92, 65), (91, 49)):
            # Deliver a complete physical chord before the next UI tick.
            # Holding either key must not duplicate the remote shortcut.
            for vk in (win, win, key, key):
                assert handler(vk, True)
            assert handler(key, False) and handler(win, False)
            assert gate.pending and not controls.keys
            gate.dispatch()
            assert not gate.failed and not gate.pending and not controls.keys
    finally:
        gate.stop()


@pytest.mark.parametrize("split", (False, True), ids=["single", "split"])
def test_apple_keys_to_windows(service, monkeypatch, split):
    receiver, _, _, _, inputs, _, folder = service
    setup(receiver)
    expected = [event for wire in positions() for event in chord(wire)]
    expected.extend(chord(0x102, 0x14f, 0x19d, 0x14e))
    expected.append(dict(type="text", text="中文"))
    apply = FakeInput.apply

    def record(target, event):
        apply(target, event)
        count = len(target.events)
        if count % 16 == 0 or count == len(expected):
            (folder / f"events-{count}").touch()

    monkeypatch.setattr(FakeInput, "apply", record)
    env = dict(os.environ, HANDY_TEST_DIR=str(folder), HANDY_TEST_PORT=str(receiver.port),
               HANDY_104_SPLIT=str(int(split)))
    run_swift_client(service, "PCSessionTests.testApple104PositionsAtWindowsReceiver", env)
    assert len(inputs) == 1 and inputs[0].events == expected


@pytest.mark.parametrize("split", (False, True), ids=["single", "split"])
def test_windows_keys_to_apple(tmp_path, monkeypatch, split):
    from windows.pc_controls import Controls
    from windows.pc_desktop import Desktop, configuration
    from windows.pc_keymap import EXTENDED_MAC

    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testWindows104PositionsAtMacReceiver",
                                                  HANDY_104_HOST=str(tmp_path)))

        def expect(name):
            wait(name, lambda: (tmp_path / name).exists())

        expect("port")
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536
        peer = synthetic_viewer(port, tmp_path, monkeypatch)
        expect("ready")
        desk = Desktop(peer, ack_on_paint=True, split=split)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        stack.callback(desk.cancel)
        worker = pool.submit(desk.run, configuration("office"))
        seq, image, _ = desk.frames.get(timeout=5)
        assert desk.presented(seq) and desk.split_input == split
        assert image.width > 37 and image.height > 12
        assert desk.receiver.supports("input") and desk.receiver.supports(EXTENDED_MAC)
        for index, wire in enumerate(positions(), 1):
            assert desk.send_actions(chord(wire))
            if index % 8 == 0:
                expect(f"keys-{index}")
        controls = Controls(desk.send, platform=desk.receiver.platform)
        for down in (True, False):
            controls.button(3, down, (37, 12))
        for vk, scan in ((49, 0x02), (97, 0x4f), (163, 0x11d), (107, 0x4e)):
            controls.key(vk, scan << 16, True)
        controls.release()
        # Two menu actions, physical Left/Right Control, an arrow missing
        # its E0 bit, and the optional Left Control -> Command compatibility mode.
        from windows.pc_viewer import MAC_SHORTCUTS
        for label in ("左侧桌面", "右侧桌面"):
            controls.chord(*next(keys for name, keys in MAC_SHORTCUTS if name.startswith(label)))

        def physical_space(control, arrow, scan):
            for down, group in ((True, (control, arrow)), (False, (arrow, control))):
                for key in group:
                    params = ((0x1d if control == 162 else 0x11d) if key == control else scan) << 16
                    controls.key(key, params, down)

        physical_space(162, 37, 0x14b)
        physical_space(163, 39, 0x14d)
        physical_space(162, 37, 0x4b)
        controls.set_mac_shortcuts(True)
        physical_space(162, 39, 0x14d)
        physical_space(163, 37, 0x14b)
        if os.environ.get("HANDY_PC_RC37_KEYS") == "1":
            send_rc37_shortcuts(controls, MAC_SHORTCUTS)
        expect("done")
        assert not desk._held and not controls.keys and not controls.buttons and not worker.done()
        desk.cancel()
        worker.result(timeout=5)
