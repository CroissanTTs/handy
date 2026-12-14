"""Explicit loopback smoke. No real device, real desktop, or system input calls."""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import json
from queue import Empty
import time

import pytest

from tests.pc_continuity_smoke import Document, Screen
from tests.test_office_server import service
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import wait_for
from windows.office_input import INPUT, NativeInput, OfficeInput
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, configuration
from windows.pc_pairing import Access
from windows.pc_share import OneSessionReceiver


@pytest.mark.parametrize('rate', [4096, 1024, 256])
def test_mouse_under_refresh(service, rate):
    base, *_, folder = service
    assert base.host == '127.0.0.1'
    peer = scoped(service, Access())
    key, = base.pc_pairs.devices()
    base.stop()
    sent, received, keys = [], [], []
    def accept(count, records, size):
        if not 1 <= count <= 128 or size != ctypes.sizeof(INPUT):
            return 0
        for record in records[:count]:
            if record.type == 0:
                mouse = record.mi
                flags = mouse.dwFlags
                pixel = (mouse.dx*1920//65536, mouse.dy*1080//65536) if flags & 0x8000 else None
                received.append((flags, pixel, time.perf_counter()))
            else:
                keys.append(record.ki.dwFlags)
        return count
    # Make the test cross a native C callback boundary without loading the OS input API.
    prototype = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    native = NativeInput(send_input=prototype(accept), absolute_move=lambda x,y:True,
                         screen_size=lambda:(1920,1080))
    receiver = OneSessionReceiver(folder, base.host, base.host, selected=key, scope=Access(control=True),
                                  port=0, display_factory=lambda _:Screen(),
                                  capture_factory=Document, input_factory=lambda:OfficeInput(native))
    receiver.start()
    peer = Peer(peer.data,receiver.host,receiver.port)
    desk = Desktop(peer,ack_on_paint=True)
    try:
        with ThreadPoolExecutor(1) as pool:
            running = pool.submit(desk.run,configuration('auto',rate=rate))
            try:
                seq, _, _ = desk.frames.get(timeout=9)
                assert desk.presented(seq) and desk.receiver.supports('input')
                assert not desk.receiver.supports('files-v1')
                anchor = time.perf_counter()
                frames = 1
                for index in range(120):
                    # Several intervening motion updates should collapse, but never the button edges.
                    for i in range(4):
                        desk.send(dict(type='move_abs',x=50+index*3+i,y=180+i))
                    button = 1 if index%2 == 0 else 3
                    for down,flag in zip((True,False), (2,4) if button==1 else (8,16)):
                        if index%4 < 2:
                            x,y = index*9,520+index
                            sent.append((flag|0x8001,(x,y),time.perf_counter()))
                            desk.send(dict(type='pointer_button',button=button,down=down,x=x,y=y))
                        else:
                            sent.append((flag,None,time.perf_counter()))
                            desk.send(dict(type='button',button=button,down=down))
                    if index%4 == 0:
                        for down in (True,False):
                            desk.send(dict(type='key',code=0x11e,down=down))
                    due = anchor + (index+1)/30
                    while time.perf_counter() < due:
                        try:
                            seq,_,_ = desk.frames.get(timeout=max(0,due-time.perf_counter()))
                        except Empty:
                            break
                        assert desk.presented(seq)
                        frames += 1
                wait_for(lambda:len(received)==len(sent))
                assert not running.done()
                assert [(f,p) for f,p,_ in received] == [(f,p) for f,p,_ in sent]
                assert keys == [8,10]*30
                assert receiver.pc_input_totals.snapshot()[1] == (240,240,0)
                assert receiver.pc_input_totals.button_forms() == (120,120)
                assert frames > 1
                gaps = sorted(1000*(r[2]-s[2]) for r,s in zip(received,sent))
                print(json.dumps(dict(rate=rate, frames=frames, buttons=len(sent), key_events=len(keys),
                                      p95_ms=round(gaps[227],2), max_ms=round(gaps[-1],2))))
            finally:
                peer.cancel()
    finally:
        receiver.stop()
