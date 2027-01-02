"""Explicit, foreground PC microphone. No automatic restart and no speech logs."""
import ctypes as c
import select
import threading
import time

from windows import desktop_release, pc_mic_wire as wire, pc_pairing, voice_input


class _Caps(c.Structure):
    _fields_ = [('manufacturer', c.c_ushort), ('product', c.c_ushort), ('version', c.c_uint32),
                ('name', c.c_wchar * 32), ('formats', c.c_uint32),
                ('channels', c.c_ushort), ('reserved', c.c_ushort)]


def _preferred(mm):
    index, flags, caps = c.c_uint32(), c.c_uint32(), _Caps()
    # DRVM_MAPPER_PREFERRED_GET. Open exactly this route, never a mapper fallback.
    if (mm.waveInMessage(c.c_void_p(0xffffffff), 0x2015, c.byref(index), c.byref(flags))
            or index.value == 0xffffffff
            or mm.waveInGetDevCapsW(c.c_size_t(index.value), c.byref(caps), c.sizeof(caps))
            or not caps.name or 'handy' in caps.name.casefold()):
        raise OSError('请选择可用的本机麦克风')
    return index.value, caps.manufacturer, caps.product, caps.name


def capture(cancelled, *, driver=None):
    """Three prepared 20 ms waveIn buffers. No cursor polling or callback into Python."""
    if cancelled.is_set():
        return
    mm = driver or c.WinDLL('winmm.dll', winmode=0x800)
    source = _preferred(mm)
    kernel = None
    event = c.c_void_p()
    if driver is None:
        kernel = c.WinDLL('kernel32.dll', winmode=0x800)
        kernel.CreateEventW.restype = c.c_void_p
        event = c.c_void_p(kernel.CreateEventW(None, False, False, None))
        if not event.value:
            raise OSError('无法准备录音')
    fmt = voice_input._Format(1, 1, wire.RATE, wire.RATE * 2, 2, 16, 0)
    device = c.c_void_p()
    prepared = []
    opened = False
    try:
        if cancelled.is_set():
            return
        if mm.waveInOpen(c.byref(device), source[0], c.byref(fmt), event, 0, 0x50000):  # CALLBACK_EVENT
            raise OSError('无法打开麦克风')
        opened = True
        for _ in range(3):
            block = c.create_string_buffer(wire.PCM_BYTES)
            header = voice_input._Header(c.addressof(block), wire.PCM_BYTES)
            args = (device, c.byref(header), c.sizeof(header))
            if mm.waveInPrepareHeader(*args):
                raise OSError('麦克风初始化失败')
            prepared.append((block, header, args))
            if cancelled.is_set():
                return
            if mm.waveInAddBuffer(*args):
                raise OSError('麦克风准备失败')
        if source != _preferred(mm) or cancelled.is_set():
            return
        if mm.waveInStart(device):
            raise OSError('录音启动失败')
        sequence = 0
        last = time.monotonic()
        while not cancelled.is_set():
            block, header, args = prepared[sequence % len(prepared)]
            if _preferred(mm) != source:
                raise OSError('输入设备已更改')
            while not header.flags & 1:  # WHDR_DONE
                if cancelled.is_set():
                    return
                if time.monotonic() - last > (wire.GAP if sequence else 1.5):
                    raise OSError('麦克风没有响应')
                if kernel is None:
                    cancelled.wait(.01)
                elif kernel.WaitForSingleObject(event, 15) not in (0, 258):
                    raise OSError('麦克风已中断')
            now = time.monotonic()
            if (header.used != wire.PCM_BYTES or all(h.flags & 1 for _, h, _ in prepared)
                    or sequence and now - last > wire.AGE):
                raise OSError('麦克风已中断')
            pcm = block.raw
            c.memset(c.addressof(block), 0, wire.PCM_BYTES)
            header.used = 0
            if mm.waveInAddBuffer(*args):
                raise OSError('麦克风准备失败')
            if cancelled.is_set() or source != _preferred(mm):
                return
            last = now
            yield sequence, now, pcm
            del pcm
            sequence += 1
    finally:
        if opened:
            mm.waveInReset(device)
            for block, _, args in prepared:
                mm.waveInUnprepareHeader(*args)
                c.memset(c.addressof(block), 0, wire.PCM_BYTES)
            mm.waveInClose(device)
        if kernel is not None:
            kernel.CloseHandle(event)


def foreground_check(window):
    """Resolve the Tk handle on the UI thread. Never call Tk from the mic thread."""
    user = c.WinDLL('user32.dll', winmode=0x800)
    user.GetAncestor.restype = user.GetForegroundWindow.restype = c.c_void_p
    root = user.GetAncestor(c.c_void_p(window.winfo_id()), 2)
    def check():
        return (bool(root) and root == user.GetForegroundWindow()
                and not user.IsIconic(c.c_void_p(root)) and desktop_release.desktop_available())
    return check


def _receipts(channel, window):
    sock = channel.sock
    # Exactly one reader/writer owns the SSL socket. A receipt cannot be followed
    # by a desktop event, an unsolicited receipt, or an unbounded length.
    while sock.pending() or select.select([sock], [], [], 0)[0]:
        if not window.pending:
            raise ValueError('unexpected microphone data')
        channel.deadline = time.monotonic() + wire.AGE
        window.confirm(wire.unpack_ack(channel.exact(9)))
        channel.deadline = None
        sock.settimeout(wire.AGE)


class _CaptureGuard:
    """Recheck the desktop even while the native driver is opening or waiting."""
    def __init__(self, owner):
        self.owner = owner

    def is_set(self):
        return not self.owner.current()

    def wait(self, seconds):
        return self.is_set() or self.owner.stop_event.wait(seconds) or self.is_set()


class Sender:
    """One irreversible click-to-unmute lifetime, tied to this painted generation."""
    def __init__(self, desktop, foreground, *, capture=capture):
        self.desktop, self.foreground = desktop, foreground
        self.generation = desktop.input_generation
        self.session = desktop.mic_session(self.generation)
        self.capture = capture
        self.stop_event = threading.Event()
        self.done = threading.Event()
        self.live = threading.Event()
        self._state = threading.Lock()
        self.error = ''
        self.side = None
        self.started = False

    def current(self):
        return bool(not self.stop_event.is_set() and self.session
                    and self.desktop.mic_session(self.generation) == self.session
                    and (self.side is None or not self.side.cancelled.is_set()) and self.foreground())

    def start(self):
        if self.started or not self.current():
            raise ValueError('请切回已连接的桌面后再开麦')
        if not voice_input._ACTIVE.acquire(blocking=False):
            raise ValueError('请先结束语音输入或其他窗口的麦克风传输')
        try:
            self.started = True
            self.side = self.desktop.peer.microphone_peer()
            threading.Thread(target=self._run, name='Handy microphone', daemon=True).start()
        except BaseException:
            voice_input._ACTIVE.release()
            raise

    def stop(self):
        with self._state:
            self.stop_event.set()
            self.live.clear()
        if self.side is not None:
            self.side.cancel()  # Shut down the independent transport, never queue a mute message.

    def _run(self):
        reason = '本机不支持麦克风编码'
        try:
            if not self.current():
                return
            encode = wire.Encoder()
            reason = '麦克风未连接，请检查对方的输入设备'
            with self.side.connect(pc_pairing.MICROPHONE, session=self.session, traffic=self.desktop.traffic) as channel:
                if not self.current():
                    return
                self._send(channel, encode)
        except OSError:
            if not self.stop_event.is_set():
                self.error = '麦克风已停止，请检查系统麦克风权限、输入设备和网络'
        except Exception:
            if not self.stop_event.is_set():
                self.error = reason
        finally:
            self.stop()
            voice_input._ACTIVE.release()
            self.done.set()

    def _send(self, channel, encode):
        pending = wire.Window()
        last_ack = None
        blocks = self.capture(_CaptureGuard(self))
        try:
            for number, captured, pcm in blocks:
                if not self.current():
                    return
                before = len(pending.pending)
                _receipts(channel, pending)
                now = time.monotonic()
                if not before or before > len(pending.pending):
                    last_ack = now
                if now - last_ack > wire.GAP or now - captured > wire.AGE:
                    raise TimeoutError()
                if not pending.admit(number):
                    continue
                packet = wire.frame(number, encode(pcm))
                if not self.current():
                    return
                remaining = captured + wire.AGE - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                channel.sock.settimeout(remaining)
                channel.sock.sendall(packet)
                if channel.traffic is not None:
                    channel.traffic.record(sent=len(packet))
                # Muting may finish while sendall is draining the last frame.
                # Do not re-arm the badge or ask the driver for another block.
                if not self.current():
                    return
                with self._state:
                    if self.stop_event.is_set():
                        return
                    self.live.set()
                del pcm, packet
        finally:
            blocks.close()
