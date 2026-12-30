"""The console adapter is verified only against in-memory RFB bytes."""
from collections import deque
import struct

import pytest

from windows.login_console import LocalConsole, ProviderError, console_settings, keysym


SETTINGS = dict(AllowLoopback=1, LoopbackOnly=1, UseVncAuthentication=1, AcceptHttpConnections=0,
                EnableFileTransfers=0, UseControlAuthentication=1, AcceptRfbConnections=1,
                RfbPort=5900)


class FakeSocket:
    def __init__(self, wire):
        self.queue = deque(wire)
        self.output = []
        self.closed = False

    def recv(self, size):
        return bytes(self.queue.popleft() for i in range(min(4, size, len(self.queue))))

    def sendall(self, buf):
        self.output.append(bytes(buf))

    def close(self):
        self.closed = True

    def shutdown(self, how):
        self.closed = True


def greeting(*, width=3, height=2, result=0, name=b'test'):
    return (b'RFB 003.008\n'+bytes((1, 2))+bytes(range(16))+struct.pack('!IHH', result, width, height)
            +bytes(16)+struct.pack('!I',len(name))+name)


def update(x, y, w, h, data, codec=0):
    return struct.pack('!BBHHHHHi', 0, 0, 1, x, y, w, h, codec)+data


def start(wire=b'', **kw):
    peer = FakeSocket(greeting(**kw)+wire)
    local = LocalConsole(peer, b'testonly', readable=lambda sock, _: bool(sock.queue))
    assert peer.output[0:2] == [b'RFB 003.008\n', b'\x02']
    assert len(peer.output[2]) == 16 and b'testonly' not in b''.join(peer.output)
    assert peer.output[3] == b'\x01'
    return local, peer


@pytest.mark.parametrize('field', tuple(SETTINGS))
def test_loopback_access_and_no_alternate_transports_are_mandatory(field):
    assert console_settings(SETTINGS) == 5900
    with pytest.raises(ProviderError):
        console_settings(dict(SETTINGS, **{field: int(not SETTINGS[field])}))
    with pytest.raises(ProviderError):
        console_settings({k:v for k,v in SETTINGS.items() if k != field})


@pytest.mark.parametrize('wire', [
    b'RFB 003.008\n\x01\x01', b'RFB 003.003\n', b'RFB 003.008\n\x00',
    greeting(result=1), greeting(width=0), greeting(height=6000),
    greeting(name=b'A'*4097), greeting(width=4096,height=4096),
])
def test_untrusted_greeting_is_bounded_and_never_falls_back_to_no_auth(wire):
    peer = FakeSocket(wire)
    with pytest.raises((OSError, ProviderError)):
        LocalConsole(peer, b'testonly')
    assert peer.closed
    assert b'testonly' not in b''.join(peer.output)


def test_full_then_incremental_updates_and_idle():
    red = b'\x00\x00\xff\x00'
    blue = b'\xff\x00\x00\x00'
    local, peer = start(update(0,0,3,2,red*6)+update(2,1,1,1,blue))
    assert local.size == (3,2)
    frame, _ = local.frame()
    assert frame.getpixel((2,1)) == (255,0,0)
    frame2, _ = local.frame()
    assert frame2.getpixel((0,0)) == (255,0,0)
    assert frame2.getpixel((2,1)) == (0,0,255)
    assert frame.getpixel((2,1)) == (255,0,0)
    assert local.frame()[0].tobytes() == frame2.tobytes()
    local.frame()
    requests = [msg for msg in peer.output if msg.startswith(b'\x03')]
    assert [msg[1] for msg in requests] == [0,1,1]
    local.close()
    assert peer.closed


@pytest.mark.parametrize('wire', [
    update(3,0,1,1,b''), update(0,0,3,2,b'bad'), update(0,0,1,1,b'',999),
    b'\x00\x00\xff\xff', b'\x07', b'\x03\x00\x00\x00\xff\xff\xff\xff',
])
def test_invalid_or_oversized_packets_are_refused(wire):
    local, _ = start(wire)
    with pytest.raises((ProviderError, OSError)):
        local.frame()


def test_clipboard_packets_are_discarded_and_never_sent():
    clip = b'synthetic'
    local, peer = start(b'\x03\x00\x00\x00'+struct.pack('!I', len(clip))+clip+
                        update(0,0,3,2,bytes(24)))
    local.frame()
    before = len(peer.output)
    for msg in [dict(type='text',text='test'), dict(type='paste'), dict(type='restart',action='request')]:
        with pytest.raises((ProviderError, ValueError, PermissionError)):
            local.apply(msg)
    assert len(peer.output) == before and clip not in b''.join(peer.output)


def test_known_key_positions_and_release_stability():
    local, peer = start()
    assert keysym(0x11c) == 0xff0d
    assert keysym(0x1c8) == 0xff52
    assert keysym(0x153) == 0xffae
    assert keysym(0x8000|65) == keysym(0x11e) == ord('a')
    assert keysym(0x8000|48) == keysym(0x10b) == ord('0')
    assert keysym(0x8000|13) == 0xff0d
    assert keysym(0x8000|97) == 0xffb1
    assert keysym(0x136) == 0xffe2 and keysym(0x19d) == 0xffe4
    local.apply(dict(type='key', code=0x12a, down=True))
    local.apply(dict(type='key', code=0x102, down=True))
    local.apply(dict(type='key', code=0x12a, down=False))
    local.apply(dict(type='key', code=0x102, down=False))
    keys = [struct.unpack('!BBHI', row)[-1] for row in peer.output if row.startswith(b'\x04')]
    assert keys == [0xffe1,ord('!'),0xffe1,ord('!')]


def test_mouse_clamps_position_and_drops_drag_on_disconnect():
    local, peer = start()
    local.apply(dict(type='move_abs',x=4095,y=4095))
    local.apply(dict(type='button',button=1,down=True))
    assert peer.output[-1] == struct.pack('!BBHH',5,1,2,1)
    local.close()
    assert peer.output[-1] == struct.pack('!BBHH',5,0,2,1)
    assert peer.closed
