"""Lazy primary-display capture on one private, non-blocking-close daemon."""
import asyncio
import queue
import threading
import time


def _gdi():
    from PIL import ImageGrab
    # Like DXGI, this path owns a fresh image. A same-mode convert creates
    # a full copy, and an unmarked source would be copied again by snapshot.
    frame = ImageGrab.grab(all_screens=False, include_layered_windows=True)
    if frame.mode != 'RGB':
        frame = frame.convert('RGB')
    frame._handy_frozen = True
    return frame


class _DesktopSource:
    """Lazy per-session owner. Never replay a prior desktop after access loss."""
    def __init__(self, log=None, factory=None, clock=time.monotonic):
        if factory is None:
            from windows.office_dxgi import DesktopDuplication
            factory = DesktopDuplication
        self.factory, self.log, self.clock = factory, log, clock
        self.dx = self.last_status = None
        self.next_attempt = self.failures = 0

    def _status(self, value):
        if self.last_status != value and self.log:
            self.log('capture_backend ' + value)
        self.last_status = value

    def close(self):
        if self.dx is not None:
            self.dx.close()
            self.dx = None

    def read(self):
        if self.clock() < self.next_attempt:
            return _gdi()
        from windows.office_dxgi import CaptureError
        # A display-mode switch (including exclusive fullscreen) invalidates
        # duplication. Re-enumerate the primary adapter once immediately.
        for attempt in range(2):
            try:
                if self.dx is None:
                    self.dx = self.factory()
                image = self.dx.read()
                if image is None:
                    # No initial presentation yet. Keep polling this instance.
                    self._status('source=gdi reason=awaiting_frame')
                    break
                self.failures = 0
                self._status(f'source=dxgi width={image.width} height={image.height} masked={int(self.dx.masked)}')
                return image
            except (OSError, ValueError, AttributeError) as exc:
                self.close()
                hr = exc.hr if isinstance(exc, CaptureError) else 0
                reason = exc.operation if isinstance(exc, CaptureError) else 'unavailable'
                if not attempt and hr in (0x887A0026, 0x887A0005, 0x887A0007):
                    self._status(f'source=restarting reason={reason} hr=0x{hr:08x}')
                    continue
                # Don't recreate a D3D device every frame on unsupported PCs.
                self.next_attempt = self.clock() + min(15, .5 * (2 ** min(self.failures, 5)))
                self.failures += 1
                self._status(f'source=gdi reason={reason} hr=0x{hr:08x}')
                break
        return _gdi()


def _grab(source=None):
    # Cursor metadata is sampled separately even on a static DXGI desktop.
    import ctypes
    from ctypes import wintypes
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
        image = source.read() if source is not None else _gdi()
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
    def __init__(self, log=None):
        self._log = log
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
        source = _DesktopSource(self._log)
        try:
            self._serve(source)
        finally:
            source.close()

    def _serve(self, source):
        while not self._closed.is_set():
            try:
                loop, future = self._queue.get(timeout=.1)
            except queue.Empty:
                continue
            result = error = None
            try:
                if self._closed.is_set():
                    raise RuntimeError('Capture closed')
                result = _grab(source)
            except Exception as exc:
                error = exc
            try:
                loop.call_soon_threadsafe(self._deliver, future, result, error)
            except RuntimeError:
                pass  # Session's event loop has already stopped.
            # The callback holds its own references until delivery. Do not
            # retain the previous GDI surface while waiting for a new request.
            future = result = error = None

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
