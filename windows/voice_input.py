"""Foreground Windows dictation. No hooks, audio files, clipboard or network."""
import ctypes as c
import multiprocessing
from pathlib import Path
import queue
import threading
import time

from windows.voice_engine import ASSETS, SAMPLE_RATE, MAX_SECONDS, installation, recognize_once

_ACTIVE = threading.Lock()


class _Format(c.Structure):
    _pack_ = 1
    _fields_ = [('format',c.c_ushort),('channels',c.c_ushort),('rate',c.c_uint32),
                ('bytes_sec',c.c_uint32),('align',c.c_ushort),('bits',c.c_ushort),('extra',c.c_ushort)]


class _Header(c.Structure):
    _fields_ = [('data',c.c_void_p),('capacity',c.c_uint32),('used',c.c_uint32),
                ('user',c.c_size_t),('flags',c.c_uint32),('loops',c.c_uint32),
                ('next',c.c_void_p),('reserved',c.c_size_t)]


def available(folder=None):
    root = Path(folder) if folder else installation()
    return all((root / name).is_file() for name in ASSETS)


def _capture(stop, cancel, ready, *, driver=None):
    """A bounded waveIn buffer. Reset completes before samples are copied."""
    mm = driver or c.WinDLL('winmm.dll', winmode=0x800)
    fmt = _Format(1,1,SAMPLE_RATE,2*SAMPLE_RATE,2,16,0)
    device = c.c_void_p()
    audio = c.create_string_buffer(MAX_SECONDS*SAMPLE_RATE*2)
    header = _Header(c.addressof(audio), c.sizeof(audio))
    args = (device,c.byref(header),c.sizeof(header))
    if stop.is_set() or cancel.is_set():
        return b''
    if mm.waveInOpen(c.byref(device), -1, c.byref(fmt), 0, 0, 0):
        raise OSError('麦克风不可用')
    prepared = False
    try:
        if mm.waveInPrepareHeader(*args):
            raise OSError('录音初始化失败')
        prepared = True
        if mm.waveInAddBuffer(*args):
            raise OSError('录音准备失败')
        try:
            if stop.is_set() or cancel.is_set():
                return b''
            if mm.waveInStart(device):
                raise OSError('录音启动失败')
            ready()
            stop.wait(MAX_SECONDS)
        finally:
            if mm.waveInReset(device):
                raise OSError('录音未能完成')
        if cancel.is_set() or header.used > header.capacity or header.used % 2:
            return b''
        return audio.raw[:header.used]
    finally:
        try:
            if prepared:
                mm.waveInUnprepareHeader(*args)
            mm.waveInClose(device)
        finally:
            c.memset(c.addressof(audio),0,c.sizeof(audio))


def _recognize(root, pcm, cancel, timeout=60, *, check=False):
    """Only a disposable helper parses model data. Never put speech on the command line."""
    if cancel.is_set():
        return ''
    ctx = multiprocessing.get_context('spawn')
    read, write = ctx.Pipe(duplex=False)
    helper = ctx.Process(target=recognize_once, args=(write,root,pcm,check),daemon=True)
    with read, write:
        helper.start()
        write.close()
        try:
            deadline = time.monotonic()+timeout
            while not cancel.is_set():
                if read.poll(.05):
                    return read.recv_bytes(16384).decode('utf8')
                if not helper.is_alive() or time.monotonic() >= deadline:
                    break
            return ''
        finally:
            helper.join(.15)
            if helper.is_alive():
                helper.terminate()
                helper.join(2)
            if not helper.is_alive():
                helper.close()


def synthetic_check():
    """Exercise the frozen helper with a generated tone. Do not open an input device."""
    import array
    import math
    data = array.array('h', (int(12000 * math.sin(2*math.pi*213*n/SAMPLE_RATE))
                              for n in range(SAMPLE_RATE//2))).tobytes()
    if _recognize(installation(), data, threading.Event(), check=True) != 'ok':
        raise RuntimeError('本地语音推理自检失败')


class Dictation:
    def __init__(self, *, folder=None, capture=_capture, decode=_recognize):
        self.root = Path(folder) if folder else installation()
        self.events = queue.SimpleQueue()
        self._stop, self._cancel = threading.Event(), threading.Event()
        self.capture, self.decode = capture, decode
        self.started = False

    def start(self):
        if self.started or not _ACTIVE.acquire(blocking=False):
            raise ValueError('另一个窗口正在处理语音输入')
        try:
            self.started = True
            self.worker = threading.Thread(target=self._run, name='local-dictation', daemon=True)
            self.worker.start()
        except BaseException:
            _ACTIVE.release()
            raise

    def _publish(self, kind, text=''):
        if not self._cancel.is_set():
            self.events.put((kind,text))

    def _run(self):
        try:
            pcm = self.capture(self._stop, self._cancel, lambda:self._publish('recording'))
            if self._cancel.is_set():
                return
            if len(pcm)<6400:
                self._publish('error','录音太短，请说一句完整的话')
                return
            self._publish('recognizing')
            text=self.decode(self.root, pcm, self._cancel)
            if text:
                self._publish('draft', text)
            else:
                self._publish('error','没有听清或模型无法加载，请检查语音版组件')
        except Exception:
            self._publish('error','录音或识别失败，请检查麦克风权限与语音组件')
        finally:
            _ACTIVE.release()

    def stop(self):
        self._stop.set()

    def cancel(self):
        self._cancel.set()
        self._stop.set()
