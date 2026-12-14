"""Receive completed IME text from the focused Handy window only."""

import ctypes as c

from windows.office_input import validate_input

WM_IME_STARTCOMPOSITION = 0x010D
WM_IME_ENDCOMPOSITION = 0x010E
WM_IME_COMPOSITION = 0x010F
GCS_COMPSTR = 0x0008
GCS_RESULTSTR = 0x0800


class CompositionReader:
    """The window already owns the IME context. Never change or retain that context."""
    def __init__(self, api=None):
        if api is None:
            api = c.WinDLL('imm32')
            api.ImmGetContext.argtypes = [c.c_void_p]
            api.ImmGetContext.restype = c.c_void_p
            api.ImmReleaseContext.argtypes = [c.c_void_p, c.c_void_p]
            api.ImmReleaseContext.restype = c.c_int
            api.ImmGetCompositionStringW.argtypes = [c.c_void_p, c.c_uint32, c.c_void_p, c.c_uint32]
            api.ImmGetCompositionStringW.restype = c.c_int32
        self.api = api

    def __call__(self, hwnd):
        context = self.api.ImmGetContext(hwnd)
        if not context:
            raise OSError('输入法上下文不可用')
        try:
            read = self.api.ImmGetCompositionStringW
            length = read(context, GCS_RESULTSTR, None, 0)
            if not 0 <= length <= 32768 or length % 2:
                raise ValueError('输入法结果长度无效')
            if not length:
                return ''
            data = c.create_string_buffer(length)
            if read(context, GCS_RESULTSTR, data, length) != length:
                raise OSError('输入法结果已变化')
            return data.raw.decode('utf-16-le', errors='strict')
        finally:
            self.api.ImmReleaseContext(hwnd, context)


class CanvasComposition:
    """Ignore preedit and stale results. No character or composition history."""
    def __init__(self, read, send, notice):
        self.read, self.send, self.notice = read, send, notice
        self.owner = None
        self.generation = 0
        self.interrupted = False

    def reset(self):
        if self.owner is not None:
            self.interrupted = True
        self.owner = None
        self.generation += 1

    def process(self, hwnd, msg, flags):
        # Leave the actual composition and candidate UI with the normal window proc.
        if msg == WM_IME_STARTCOMPOSITION:
            self.generation += 1
            self.owner, self.interrupted = hwnd, False
        elif msg == WM_IME_ENDCOMPOSITION or (msg == WM_IME_COMPOSITION and not flags):
            if self.owner in (None, hwnd):
                self.owner, self.interrupted = None, False
                self.generation += 1
        elif msg == WM_IME_COMPOSITION:
            if self.interrupted or self.owner not in (None, hwnd):
                return bool(flags & GCS_RESULTSTR)
            if flags & GCS_COMPSTR:
                self.owner = hwnd
            if flags & GCS_RESULTSTR:
                generation = self.generation
                try:
                    text = self.read(hwnd)
                    if text and generation == self.generation:
                        self.send(validate_input(dict(type='text', text=text)))
                except (OSError, ValueError, UnicodeError):
                    if generation == self.generation:
                        self.notice('本次选词未发送，请在画面内重新输入')
                # Consume the result here. Never send a second copy via WM_IME_CHAR or WM_CHAR.
                return True
        return False
