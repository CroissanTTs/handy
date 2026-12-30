"""Small RFB client for an authenticated, machine-local console provider.

Never takes a host from a controller. The Windows integration verifies the
listener and its process before passing a connected socket to LocalConsole.
Only raw 32-bit rectangles and ordinary pointer/key events are supported.
"""
import select
import socket
import struct
import threading
import time

from PIL import Image

from windows.office_input import key_identity, validate_input
from windows.pc_keymap import canonical

REQUIRED = dict(AllowLoopback=1, LoopbackOnly=1, UseVncAuthentication=1,
                AcceptHttpConnections=0, EnableFileTransfers=0, UseControlAuthentication=1,
                AcceptRfbConnections=1)
MAX_PIXELS = 8_847_360
_RAW = 0
_RESIZE = -223


class ProviderError(OSError):
    """Messages are local constants. Never include data from the wire."""


def console_settings(values):
    if any(type(values.get(k)) is not int or values[k] != v for k, v in REQUIRED.items()):
        raise ProviderError('请按说明限制本机控制台的访问权限')
    if (values.get('ExtraPorts', '') or values.get('BlockRemoteInput', 0)
            or values.get('BlockLocalInput', 0)):
        raise ProviderError('请关闭扩展端口并保留本机和远程键鼠')
    port = values.get('RfbPort')
    if type(port) is not int or not 1024 <= port <= 65535 or port in range(47984, 48011):
        raise ProviderError('本机控制台端口无效')
    return port


_PLAIN = {canonical(ord(c)): c.lower() for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'}
_PLAIN.update({0x129: chr(96), 0x10c:'-', 0x10d:'=', 0x11a:'[', 0x11b:']',
               0x12b:'\\', 0x127:';', 0x128:"'", 0x133:',', 0x134:'.', 0x135:'/', 0x139:' '})
_SHIFT = dict(zip(chr(96)+"1234567890-=[]\\;',./", '~!@#$%^&*()_+{}|:"<>?'))
_FIXED = {0x101:0xff1b, 0x10e:0xff08, 0x10f:0xff09, 0x11c:0xff0d, 0x19c:0xff8d,
          0x12a:0xffe1, 0x136:0xffe2, 0x11d:0xffe3, 0x19d:0xffe4,
          0x138:0xffe9, 0x1b8:0xffea, 0x13a:0xffe5, 0x1c5:0xff7f,
          0x1c7:0xff50, 0x1cb:0xff51, 0x1c8:0xff52, 0x1cd:0xff53, 0x1d0:0xff54,
          0x1c9:0xff55, 0x1d1:0xff56, 0x1cf:0xff57, 0x1d2:0xff63, 0x1d3:0xffff,
          0x137:0xffaa, 0x14e:0xffab, 0x14a:0xffad, 0x153:0xffae, 0x1b5:0xffaf,
          **{canonical(96+i):0xffb0+i for i in range(10)}}


def keysym(code, shift=False):
    pos = canonical(key_identity(code))
    if pos in _PLAIN:
        char = _PLAIN[pos]
        return ord(_SHIFT.get(char, char.upper()) if shift else char)
    return _FIXED.get(pos)


def _size(w, h):
    if not (1 <= w <= 4096 and 1 <= h <= 4096 and w*h <= MAX_PIXELS):
        raise ProviderError('登录画面尺寸不受支持')
    return w, h


def _readable(sock, wait):
    return bool(select.select([sock], [], [], wait)[0])


def _challenge_response(secret, challenge):
    # RFC 6143 VNC authentication, solely on the verified local connection.
    # This is the provider's separate eight-byte key, never a Windows password.
    from Crypto.Cipher import DES
    if len(secret) != 8 or not all(33 <= b <= 126 for b in secret):
        raise ProviderError('本机控制台专用密钥无效')
    key = bytes(int(format(c, '08b')[::-1], 2) for c in secret)
    return DES.new(key, DES.MODE_ECB).encrypt(challenge)


class LocalConsole:
    def __init__(self, peer, secret, *, readable=_readable):
        self.peer, self.readable = peer, readable
        self._lock = threading.RLock()
        self._closed = False
        self._keys = {}
        self._buttons = 0
        self._position = (0, 0)
        self._sent_pointer = False
        self._image = None
        self._outstanding = False
        self._deadline = time.monotonic() + 3
        try:
            self._initialize(secret)
        except BaseException:
            self.close()
            raise

    def _read(self, n):
        if not 0 <= n <= MAX_PIXELS*4:
            raise ProviderError('控制台数据长度无效')
        result = bytearray()
        while len(result) < n:
            if self._closed or time.monotonic() > self._deadline:
                raise ProviderError('读取控制台超时')
            block = self.peer.recv(min(n-len(result), 262144))
            if not block:
                raise ProviderError('本机控制台已断开')
            result.extend(block)
        return bytes(result)

    def _send(self, data):
        with self._lock:
            if self._closed:
                raise ProviderError('已结束')
            self.peer.sendall(data)

    def _initialize(self, secret):
        if self._read(12) != b'RFB 003.008\n':
            raise ProviderError('控制台协议不受支持')
        self._send(b'RFB 003.008\n')
        count = self._read(1)[0]
        if not 1 <= count <= 32:
            raise ProviderError('本机控制台不可用')
        kinds = self._read(count)
        if 2 not in kinds or 1 in kinds:
            raise ProviderError('必须启用本机控制台认证')
        self._send(b'\x02')
        self._send(_challenge_response(secret, self._read(16)))
        if self._read(4) != bytes(4):
            raise ProviderError('本机控制台认证失败')
        self._send(b'\x01')  # Shared. Never evict another operator.
        w, h, n = struct.unpack('!HH16xI', self._read(24))
        self.size = _size(w, h)
        if n > 4096:
            raise ProviderError('控制台响应过大')
        self._read(n)  # Ignore the label. It is never displayed or logged.
        self._send(struct.pack('!B3xBBBBHHHBBB3x',0,32,24,0,1,255,255,255,16,8,0))
        self._send(struct.pack('!BBHii',2,0,2,_RAW,_RESIZE))

    def _update(self):
        _, count = struct.unpack('!BH', self._read(3))
        if count > 4096:
            raise ProviderError('图块数量无效')
        w, h = self.size
        image = self._image.copy() if self._image else Image.new('RGB', self.size)
        pixels = 0
        for i in range(count):
            x,y,rw,rh,kind = struct.unpack('!HHHHi', self._read(12))
            if kind == _RESIZE and i == count-1 and x == y == 0:
                self.size = _size(rw, rh)
                self._image = None
                return
            pixels += rw*rh
            if kind != _RAW or not rw or not rh or x+rw > w or y+rh > h or pixels > 2*w*h:
                raise ProviderError('控制台图块无效')
            tile = Image.frombytes('RGB', (rw,rh), self._read(rw*rh*4), 'raw','BGRX')
            image.paste(tile,(x,y))
        if count or self._image is not None:
            self._image = image

    def frame(self):
        self._deadline = time.monotonic()+3
        for _ in range(32):
            if not self._outstanding:
                self._send(struct.pack('!BBHHHH', 3, int(self._image is not None), 0, 0, *self.size))
                self._outstanding = True
            if self._image is not None and not self.readable(self.peer, .05):
                break  # Nothing changed. Keep the one outstanding request.
            tag = self._read(1)[0]
            if tag == 0:
                self._outstanding = False
                self._update()
                if self._image is not None:
                    break
            elif tag == 2:
                continue  # Bell
            elif tag == 3:
                # Discard bounded server-cut-text, never store or forward it.
                n, = struct.unpack('!3xI', self._read(7))
                if n > 1_048_576:
                    raise ProviderError('控制台数据长度无效')
                while n:
                    block = min(n, 4096)
                    self._read(block)
                    n -= block
            else:
                raise ProviderError('不支持的控制台消息')
        else:
            raise ProviderError('控制台响应无效')
        with self._lock:
            if self._closed or self._image is None:
                raise ProviderError('控制台不可用')
            return self._image, (*self._position, self._sent_pointer)

    def _pointer(self, mask):
        self._send(struct.pack('!BBHH',5,mask,*self._position))
        self._sent_pointer = True

    def _key(self, code, down):
        pos = canonical(key_identity(code))
        if down:
            if pos in self._keys:
                return
            shift = 0x12a in self._keys or 0x136 in self._keys
            if (pos == 0x12f and (0x11d in self._keys or 0x19d in self._keys)
                    or pos == 0x1d2 and shift):
                return  # No paste shortcut during sign-in.
            sym = keysym(pos, shift)
            if sym is None:
                return
            self._keys[pos] = sym
        else:
            sym = self._keys.pop(pos, None)
            if sym is None:
                return
        self._send(struct.pack('!BBHI',4,int(down),0,sym))

    def apply(self, message):
        value = validate_input(message)
        kind = value['type']
        with self._lock:
            if self._closed:
                raise ProviderError('已结束')
            if kind == 'key':
                self._key(value['code'], value['down'])
            elif kind in ('move_abs','move'):
                w, h = self.size
                if kind == 'move_abs':
                    self._position = (round(value['x']*(w-1)/4095),round(value['y']*(h-1)/4095))
                else:
                    x, y = self._position
                    self._position = (max(0,min(w-1,x+value['dx'])),max(0,min(h-1,y+value['dy'])))
                self._pointer(self._buttons)
            elif kind == 'button':
                mask = 1 << (value['button']-1)
                self._buttons = (self._buttons | mask) if value['down'] else (self._buttons & ~mask)
                self._pointer(self._buttons)
            elif kind == 'wheel':
                delta = value['vertical']
                for _ in range(min(6,(abs(delta)+119)//120)):
                    self._pointer(self._buttons | (8 if delta > 0 else 16))
                    self._pointer(self._buttons)
            else:
                raise ProviderError('登录时只支持按键和指针')

    def close(self):
        with self._lock:
            if self._closed:
                return
            try:
                for code in reversed(tuple(self._keys)):
                    self._key(code, False)
                if self._buttons:
                    self._pointer(0)
            except OSError:
                pass
            self._closed = True
            self._keys.clear()
            self._image = None
            try:
                self.peer.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.peer.close()
