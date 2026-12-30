"""One foreground restart countdown. No power command is built from network text."""
import ctypes
import math
import ntpath
import subprocess
import threading
import time

RESTART = 'restart-v1'
LOGIN = 'login-v1'
SECONDS = 30


def restart_message(value):
    return value == {'type': 'restart', 'action': 'request'}


def reboot_windows(*, system_folder=None, run=subprocess.run):
    """Windows may still block restart for unsaved work. Do not force applications closed."""
    if system_folder is None:
        path = ctypes.create_unicode_buffer(32768)
        size = ctypes.WinDLL('kernel32', use_last_error=True).GetSystemDirectoryW(path, len(path))
        if not 0 < size < len(path):
            raise OSError('系统目录不可用')
        system_folder = path.value
    # shutdown.exe implies /f for a nonzero /t. Wait in our own UI instead.
    run([ntpath.join(system_folder, 'shutdown.exe'), '/r', '/t', '0'],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        check=True, timeout=8, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _valid(check):
    try:
        return check() is True
    except Exception:
        return False


class Restart:
    """UI owns tick and cancel. A verified desktop can only enqueue one short-lived request."""
    def __init__(self, enabled, execute=reboot_windows, *, clock=time.monotonic):
        self.enabled, self._execute, self._clock = enabled, execute, clock
        self._lock = threading.RLock()
        self._pending = None
        self._cooldown = 0

    @property
    def pending(self):
        with self._lock:
            return self._pending is not None

    def available(self):
        return _valid(self.enabled)

    def request(self, live):
        if not self.available() or not _valid(live):
            return False
        with self._lock:
            now = self._clock()
            if self._pending is not None or now < self._cooldown:
                return False
            self._pending = (live, now, None)
            return True

    def cancel(self):
        with self._lock:
            self._pending = None

    def tick(self):
        """Returns seconds to show, a terminal state, or None while idle."""
        with self._lock:
            old = self._pending
        if old is None:
            return
        live, requested, deadline = old
        allowed = self.available() and _valid(live)
        with self._lock:
            if self._pending is not old:
                return
            now = self._clock()
            if (not allowed or now < requested
                    or (now > requested+5 if deadline is None else now > deadline+2)):
                self._pending = None
                return 'cancelled'
            if deadline is None:
                deadline = now + SECONDS
                self._pending = live, requested, deadline
            if now < deadline:
                return math.ceil(deadline - now)
            self._pending = None
            self._cooldown = now + 90
        if not self.available() or not _valid(live):
            return 'cancelled'
        try:
            self._execute()
        except (OSError, subprocess.SubprocessError):
            return 'failed'
        return 'sent'
