"""Short, interruptible Windows pointer waits without changing system timer resolution."""
import ctypes
from ctypes import wintypes as win
import time


def _bind(name, result, *arguments):
    function = getattr(_kernel, name)
    function.restype = result
    function.argtypes = arguments
    return function


_kernel = ctypes.WinDLL('kernel32', use_last_error=True)
_create_timer = _bind('CreateWaitableTimerExW', win.HANDLE, win.LPVOID, win.LPCWSTR, win.DWORD, win.DWORD)
_create_event = _bind('CreateEventW', win.HANDLE, win.LPVOID, win.BOOL, win.BOOL, win.LPCWSTR)
_set_timer = _bind('SetWaitableTimer', win.BOOL, win.HANDLE, ctypes.POINTER(ctypes.c_longlong),
                   win.LONG, win.LPVOID, win.LPVOID, win.BOOL)
_signal = _bind('SetEvent', win.BOOL, win.HANDLE)
_wait = _bind('WaitForMultipleObjects', win.DWORD, win.DWORD, ctypes.POINTER(win.HANDLE),
              win.BOOL, win.DWORD)
_close = _bind('CloseHandle', win.BOOL, win.HANDLE)


class PointerWait:
    def __init__(self):
        # CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, SYNCHRONIZE | TIMER_MODIFY_STATE
        timer = _create_timer(None, None, 0x2, 0x100002)
        if not timer:
            raise ctypes.WinError(ctypes.get_last_error())
        event = _create_event(None, False, False, None)
        if not event:
            error = ctypes.get_last_error()
            _close(timer)
            raise ctypes.WinError(error)
        self._handles = (win.HANDLE * 2)(event, timer)

    def wake(self):
        # Auto-reset event also covers input arriving just before wait().
        _signal(self._handles[0])

    def wait(self, deadline):
        seconds = deadline - time.perf_counter()
        if seconds <= 0:
            return
        due = ctypes.c_longlong(-max(1, round(seconds * 10_000_000)))
        if not _set_timer(self._handles[1], ctypes.byref(due), 0, None, None, False):
            raise ctypes.WinError(ctypes.get_last_error())
        # A button or new target preempts the one-shot timer.
        if _wait(2, self._handles, False, 50) not in (0, 1):
            raise OSError('Pointer timer unavailable')

    def close(self):
        for handle in self._handles:
            _close(handle)
