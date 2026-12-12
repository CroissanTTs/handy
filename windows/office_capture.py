"""Lazy primary-display capture on one private, non-blocking-close daemon."""
import asyncio
import queue
import threading


def _grab():
    # Pillow's Windows primary-display grab uses SRCCOPY without CAPTUREBLT and
    # does not draw the pointer. The pointer is transported separately.
    import ctypes
    from ctypes import wintypes
    from PIL import ImageGrab
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    set_dpi = getattr(user32, 'SetThreadDpiAwarenessContext', None)
    previous_dpi = None
    if set_dpi is not None:
        set_dpi.argtypes = [ctypes.c_void_p]
        set_dpi.restype = ctypes.c_void_p
        previous_dpi = set_dpi(ctypes.c_void_p(-4))
    class CursorInfo(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                    ('hCursor', wintypes.HANDLE), ('ptScreenPos', wintypes.POINT)]
    try:
        # A thread-local context keeps cursor coordinates in the same physical
        # pixel space as capture, without changing Tk or other applications.
        image = ImageGrab.grab(all_screens=False).convert('RGB')
        info = CursorInfo()
        info.cbSize = ctypes.sizeof(info)
        shown = bool(user32.GetCursorInfo(ctypes.byref(info)) and info.flags & 1)
        x, y = info.ptScreenPos.x, info.ptScreenPos.y
        shown = shown and 0 <= x < image.width and 0 <= y < image.height
        return image, (x if shown else 0, y if shown else 0, shown)
    finally:
        if previous_dpi is not None and set_dpi is not None:
            set_dpi(ctypes.c_void_p(previous_dpi))


class OfficeCapture:
    def __init__(self):
        self._queue = queue.Queue(maxsize=1)
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, name='office-capture', daemon=True)
        self._thread.start()

    @staticmethod
    def _deliver(future, result, error):
        if not future.done():
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(result)

    def _run(self):
        while not self._closed.is_set():
            try:
                loop, future = self._queue.get(timeout=.1)
            except queue.Empty:
                continue
            result = error = None
            try:
                if self._closed.is_set():
                    raise RuntimeError('Capture closed')
                result = _grab()
            except Exception as exc:
                error = exc
            try:
                loop.call_soon_threadsafe(self._deliver, future, result, error)
            except RuntimeError:
                pass  # Session's event loop has already stopped.

    async def read(self):
        if self._closed.is_set():
            raise RuntimeError('Capture closed')
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        try:
            self._queue.put_nowait((loop, future))
        except queue.Full:
            raise RuntimeError('Capture request already pending') from None
        return await future

    def close(self):
        self._closed.set()
        # Never join: a blocked OS capture must not hold up session shutdown.
        try:
            loop, future = self._queue.get_nowait()
            loop.call_soon_threadsafe(future.cancel)
        except (queue.Empty, RuntimeError):
            pass
