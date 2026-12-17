"""Opt-in, Windows-only lifetime tracking for the single peer's scoped rule."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


SCRIPT = 'handy-share-temporary.ps1'
SCRIPT_SHA = '6018d9b4f993fbc5cdd6a0da6da12fb3a9c4d213cc73d2f485b0ca93507df7ea'


def verified(data):
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest() == SCRIPT_SHA


def locked_script(path):
    """Hold read-only sharing during the UAC dialog as well as the grant."""
    import _winapi
    import msvcrt

    handle = _winapi.CreateFile(str(path), 0x80000000, 1, 0, 3, 0, 0)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except Exception:
        _winapi.CloseHandle(handle)
        raise
    file = os.fdopen(fd, 'rb')
    try:
        if not verified(file.read()):
            raise ValueError('Helper changed')
        return file
    except Exception:
        file.close()
        raise


def powershell():
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    if not 0 < n < len(buf):
        raise OSError('System folder unavailable')
    return Path(buf.value)/'WindowsPowerShell'/'v1.0'/'powershell.exe'


class TemporaryRule:
    """Call only after explicit opt-in, with an exclusive reservation, before listen().

    Only the short-lived helper requests elevation. Never terminate the helper:
    it owns cleanup, even if the window closes or its listener process dies.
    """
    def __init__(self, bind, peer, seconds):
        if type(seconds) is not int or not 60 <= seconds <= 86400:
            raise ValueError('临时共享时长无效')
        if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
            raise ValueError('Use the packaged tool')
        path = Path(sys._MEIPASS)/SCRIPT
        self.token = uuid.uuid4().hex
        self.command = [str(powershell()), '-NoProfile', '-NonInteractive', '-File', str(path),
                        '-TestProcessId', str(os.getpid()), '-Token', self.token, '-LocalIP', bind,
                        '-PeerIP', peer, '-DurationSeconds', str(seconds), '-Mode']
        self.lock = locked_script(path)
        self.probe = None
        self.next_probe = time.monotonic() + 1.0
        self.enforced = False
        try:
            self.process = self._launch('Request')
        except Exception:
            self.lock.close()
            raise

    def _launch(self, mode):
        return subprocess.Popen(self.command + [mode], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW, shell=False)

    def poll(self, active):
        code = self.process.poll()
        if code is not None:
            self.lock.close()
            if code == 5:
                return True, '请在防火墙中核查本次规则 Handy-Share-' + self.token
            if code or active:
                return True, '未能保持临时放行，请检查管理员确认及 Tailscale 专用网络配置。'
            return True, '临时规则已清除。'
        if not active:
            return False, '正在等待本次放行结束，请完成或取消管理员确认。'
        now = time.monotonic()
        if self.probe is not None and self.probe.poll() is not None:
            self.enforced = self.probe.returncode == 0
            self.probe = None
            self.next_probe = now + (30 if self.enforced else 0.8)
        if self.probe is None and now >= self.next_probe:
            try:
                self.probe = self._launch('Query')
            except OSError:
                self.enforced = False
                self.next_probe = now + 10
                return False, '暂时无法核实规则状态，可随时结束共享。'
        if self.enforced:
            return False, '已确认临时放行，仅限指定设备。'
        return False, '等待管理员确认或核实临时规则…'
