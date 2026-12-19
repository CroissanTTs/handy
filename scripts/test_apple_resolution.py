"""Windows RC 19 display negotiation with an entirely in-memory desktop."""
import os

import pytest

from scripts.test_apple_loopback import run_swift_client
from tests.test_office_server import FakeCapture, service

pytestmark = pytest.mark.skipif(os.environ.get("HANDY_PC_RC19_FIXTURE") != "1",
                                reason="Requires the reviewed Windows RC 19 peer")


@pytest.mark.parametrize("split", (False, True), ids=["single", "split"])
def test_apple_changes_only_the_active_display(service, monkeypatch, split):
    from PIL import Image

    receiver, _, _, _, inputs, _, folder = service
    assert receiver.host == "127.0.0.1"
    original, nearest = (80, 80), (800, 600)
    calls, requests = [], []

    class Screen:
        size = original

        async def configure(self, width, height, enabled=False, match_viewport=False):
            calls.append((width, height, enabled, match_viewport))
            assert enabled == match_viewport
            if enabled:
                assert (width, height) == (1440, 1080)
            self.size = nearest if enabled else original
            return dict(width=self.size[0], height=self.size[1], adapted=enabled,
                        reason="nearest_mode" if enabled else "disabled")

        async def close(self):
            self.size = original

    display = Screen()
    monkeypatch.setattr(receiver, "display_factory", lambda _: display)
    read, capture = receiver._read, FakeCapture.read

    async def request(reader):
        value = await read(reader)
        if value["type"] == "config":
            requests.append(dict(value))
        return value

    async def frame(source):
        _, cursor = await capture(source)
        return Image.new("RGB", display.size, "#112244"), cursor

    monkeypatch.setattr(receiver, "_read", request)
    monkeypatch.setattr(FakeCapture, "read", frame)
    env = dict(os.environ, HANDY_TEST_DIR=str(folder), HANDY_TEST_PORT=str(receiver.port),
               HANDY_RESOLUTION_SPLIT=str(int(split)))
    run_swift_client(service, "PCSessionTests.testWindowsResolutionAndRestoration", env)
    assert len(requests) == 4
    initial, resize, rate, restore = requests
    assert initial["adapt"] is restore["adapt"] is False
    assert "display_target" not in initial and "display_target" not in restore
    assert resize["display_target"] == "viewport" and resize["adapt"] is True
    assert rate == dict(resize, rate_kbps=2048)
    assert (1440, 1080, True, True) in calls and not calls[-1][2]
    assert len(inputs) == 1
    assert not [event for event in inputs[0].events if event["type"] != "stop"]
