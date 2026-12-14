"""Loopback only. No screen reads, real mouse, clipboard or remote host.

Use two *model* responses. Selection changes on left down, and the synthetic
menu appears on right up. This measures our pipelines, not an OS shell.
"""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import json
from queue import Empty
import time

from PIL import Image, ImageDraw
import pytest

from tests.pc_continuity_smoke import Screen
from tests.test_office_server import FakeCapture, service
from tests.test_pc_permissions import scoped
from windows.office_adaptive import AdaptivePolicy
from windows.office_input import INPUT, NativeInput, OfficeInput
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, configuration
from windows.pc_pairing import Access
from windows.pc_share import OneSessionReceiver


@pytest.mark.parametrize('slow', [False, True], ids=['normal', 'adaptive-2hz'])
def test_button_feedback(service, monkeypatch, slow):
    base, *_, folder = service
    assert base.host == '127.0.0.1'
    p = scoped(service, Access())
    key, = base.pc_pairs.devices()
    base.stop()
    if slow:
        # Model adaptation, not a user's explicit maximum FPS.
        monkeypatch.setattr(AdaptivePolicy, 'settings', lambda self: (2, 85))
    seen = []
    colors = [(245, 248, 251), (46, 80, 112)]
    now = time.perf_counter

    def inject(n, records, size):
        if n != 1 or size != ctypes.sizeof(INPUT) or records[0].type != 0:
            return 0
        seen.append((records[0].mi.dwFlags & 30, now()))
        return n

    class Menu(FakeCapture):
        async def read(self):
            image = Image.new('RGB', (1920, 1080), '#e4eef7')
            count = sum(flag in (2, 16) for flag, _ in seen)
            ImageDraw.Draw(image).rectangle((96, 96, 336, 416), fill=colors[count % 2])
            return image, (0, 0, False)

    callback = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    native = NativeInput(send_input=callback(inject), absolute_move=lambda x, y: True,
                         screen_size=lambda: (1920, 1080))
    receiver = OneSessionReceiver(folder, base.host, base.host, selected=key, scope=Access(control=True),
                                  port=0, display_factory=lambda _: Screen(),
                                  capture_factory=Menu, input_factory=lambda: OfficeInput(native))
    receiver.start()
    peer = Peer(p.data, receiver.host, receiver.port)
    desktop = Desktop(peer, ack_on_paint=True)
    try:
        with ThreadPoolExecutor(1) as pool:
            running = pool.submit(desktop.run, configuration('auto', rate=4096))
            try:
                seq, _, _ = desktop.frames.get(timeout=10)
                assert desktop.presented(seq)
                cases = [(1, 0.22), (3, 0.22), (3, 0)] * 2
                for i, (which, hold) in enumerate(cases):
                    def edge(down):
                        desktop.send(dict(type='pointer_button', button=which, down=down, x=120, y=120))

                    start = now()
                    edge(True)
                    shown = up = None
                    while shown is None or up is None or len(seen) < 2*i+2:
                        assert not running.done() and now() - start < 4
                        if up is None and now() >= start + hold:
                            up = now()
                            edge(False)
                        timeout = max(0, start + hold - now()) if up is None else .01
                        try:
                            sequence, pixels, _ = desktop.frames.get(timeout=timeout)
                        except Empty:
                            continue
                        assert desktop.presented(sequence)
                        sample = pixels.getpixel((170, 170))[0]
                        if shown is None and (sample < 138) == (i % 2 == 0):
                            shown = now()
                    first, last = seen[-2:]
                    assert (first[0], last[0]) == ((2, 4) if which == 1 else (8, 16))
                    reacted = first[1] if which == 1 else last[1]
                    assert shown >= reacted
                    def ms(seconds):
                        return round(1000 * seconds, 1)
                    print(json.dumps(dict(slow=slow, button=which, hold=ms(up-start),
                                          down_to_driver=ms(first[1]-start), up_to_driver=ms(last[1]-up),
                                          feedback=ms(shown-reacted), total=ms(shown-start))), flush=True)
                meter = receiver.pc_input_totals
                assert meter.snapshot()[1] == (len(cases)*2, len(cases)*2, 0)
                limit = now() + 2
                while meter.timing()[-1] is None and now() < limit:
                    time.sleep(.01)
                assert meter.timing()[0] == 3 and meter.timing()[-1] is not None
            finally:
                peer.cancel()
    finally:
        receiver.stop()
