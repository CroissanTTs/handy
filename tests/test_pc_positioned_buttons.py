"""PC input ABI, only memory buffers and a synthetic desktop. Never use OS input."""
import ctypes
import struct
import threading

import pytest

from windows.office_collaboration import SharedInputArbiter
from windows.office_input import INPUT, NativeInput, OfficeInput
from windows.pc_input_status import InputTotals, ObservedInput


def capture(size=(1920,1080), read_size=None):
    rows, located = [], []
    def send(count, packets, size_bytes):
        # Check the raw ABI rather than accessing packets with the writer's own field definitions.
        assert count == 1 and size_bytes == ctypes.sizeof(INPUT)
        raw = bytes(packets[0])
        assert int.from_bytes(raw[:4], 'little') == 0  # INPUT_MOUSE
        offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
        dx,dy,data,flags,stamp = struct.unpack_from('<iiIII', raw, offset)
        assert data == stamp == 0 and not any(raw[offset+20:])
        rows.append((dx,dy,flags))
        return count

    native = NativeInput(send, absolute_move=lambda x,y: located.append((x,y)) or True,
                         screen_size=read_size or (lambda: size))
    target = OfficeInput(native)
    meter = InputTotals()
    arbiter = SharedInputArbiter(ObservedInput(target,meter))
    return rows,located,target,meter,arbiter


def click(num,down,x,y):
    return dict(type='pointer_button',button=num,down=down,x=x,y=y)


@pytest.mark.parametrize('width,height', [(1,1),(1200,1920),(1366,768),(1536,864),(1920,1080),
                                          (2560,1440),(3440,1440),(3840,2160),(4096,2160)])
def test_pc_button_pixel_and_transition_share_one_native_record(width,height):
    rows,located,target,meter,arbiter = capture((width,height))
    owner = arbiter.owner('desktop',pc=True)
    for x,y in [(0,0),(width//2,height//2),(width-1,height-1),(0,height-1),(width-1,0)]:
        for num,press,release in ((1,2,4),(2,32,64),(3,8,16)):
            for down,bits in ((True,press),(False,release)):
                owner.apply(click(num,down,x,y))
                owner.apply(click(num,down,x,y))  # repeated transition cannot generate a second click
                assert len(rows) == 1 and not located
                nx,ny,flags = rows.pop()
                assert 0 <= nx <= 65535 and 0 <= ny <= 65535
                assert (nx*width//65536,ny*height//65536) == (x,y)
                assert flags == 0x8001 | bits
                assert (num in target.buttons) == down
    assert meter.snapshot()[1] == (0,30,0)
    assert not target.buttons and not arbiter._buttons


def test_held_drag_releases_without_warping_on_disconnect_and_does_not_leak_to_viewer():
    rows,located,target,_,arbiter = capture()
    pc,other = arbiter.owner('pc',pc=True),arbiter.owner('other',pc=True)
    pc.apply(click(1,True,20,20))
    assert other.apply(click(3,True,50,50)) == 'pointer_busy'
    pc.apply(dict(type='move_abs',x=100,y=201))
    pc.request_stop()
    pc.release_all()
    other.apply(click(3,False,50,50))
    assert located == [(100,201)]
    assert [r[2] for r in rows] == [0x8003,4]
    assert not target.buttons and not arbiter._buttons
    other.apply(click(3,True,51,51))
    other.apply(click(3,False,51,51))
    assert [r[2] for r in rows[-2:]] == [0x8009,0x8011]


def test_android_and_relative_buttons_keep_existing_paths():
    rows,located,_,_,arbiter = capture()
    phone = arbiter.owner('phone')
    for down in (True,False):
        phone.apply(click(1,down,9,12))
    pc = arbiter.owner('desktop',pc=True)
    for down in (True,False):
        pc.apply(dict(type='button',button=3,down=down))
    assert located == [(9,12),(9,12)]
    assert rows == [(0,0,f) for f in (2,4,8,16)]


def test_stop_during_metrics_or_rejected_placement_never_injects_or_keeps_a_button():
    abort = threading.Event()
    def size():
        if abort.is_set():
            owner.request_stop()
        return (1920,1080)
    rows,located,target,meter,arbiter = capture(read_size=size)
    owner = arbiter.owner('pc',pc=True)
    with pytest.raises(OSError):
        owner.apply(click(1,True,1920,0))
    abort.set()
    owner.apply(click(3,True,30,50))
    assert not rows and not located and not target.buttons and not arbiter._buttons
    assert meter.snapshot()[1] == (0,0,1)


def test_pad_counts_are_independent_from_the_native_send_result_and_local_clicks():
    rows,_,_,meter,arbiter = capture()
    meter.pad((101,200,301,350))
    pc = arbiter.owner('pc',pc=True)
    for x,y in [(101,200),(300,349),(301,330),(100,202),(102,350)]:
        pc.apply(click(1,True,x,y))
        pc.apply(click(1,False,x,y))
    assert len(rows)==10 and meter.pad_snapshot() == ((2,2,0,0),(0,0,0,0))
    meter.received(3,True)
    meter.received(3,False)
    assert meter.pad_snapshot() == ((2,2,0,0),(0,0,1,1))
    meter.pad(None)
    pc.apply(click(3,True,102,202))
    pc.release_all()
    assert meter.pad_snapshot() == ((2,2,0,0),(0,0,1,1))
    assert '102' not in meter.pad_label()
