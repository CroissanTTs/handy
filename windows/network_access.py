"""Prepare both packaged receiver programs before their first listen.

The only privileged operation is a fixed, hash-pinned helper. UI, streaming,
files and input remain in the original, unelevated process. No UAC request
in source builds, controller-only tools, headless tests or hidden checks.
"""
from contextlib import contextmanager, ExitStack
import ctypes
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading

from windows import EXECUTABLE
from windows.file_access import guarded_folder, guarded_open

NEEDED = 10
ERRORS = {
    10: '接收规则不全，请打开「网络授权」重试',
    11: '本目录的网络规则已被修改，请在「网络授权」核对。没有覆盖现有规则',
    12: '无法核实接收规则，请检查 Windows 防火墙服务或单位策略',
    13: '请将完整 Windows 包解压到本地硬盘，避免网盘、链接和单独复制程序',
    14: '没有获得网络授权。可在「网络授权」中改用现有规则',
    15: '部分更改未能确认，请在「网络授权」核对并撤销本目录规则',
    16: '已取消授权，接收未启动。可点「启动」重试，或在「网络授权」中使用已有规则',
    17: '网络组件校验失败，请重新完整解压，未请求管理员授权',
    18: '请等待本次网络授权结束后重试',
}


class NetworkError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(ERRORS.get(code, ERRORS[12]))


def packaged():
    return (sys.platform == 'win32' and getattr(sys, 'frozen', False)
            and Path(sys.executable).name.casefold() == EXECUTABLE.casefold())


def _regular(path):
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
            not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


@contextmanager
def verified_helper(folder, expected):
    """Lock the helper and its parent directories through the UAC wait."""
    try:
        with ExitStack() as stack:
            if not folder.is_absolute() or str(folder).startswith('\\\\'):
                raise NetworkError(13)
            if os.name == 'nt' and ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) != 3:
                raise NetworkError(13)
            # The drive root has no movable parent. Start at its first child.
            if len(folder.parts) < 2:
                raise NetworkError(13)
            stack.enter_context(guarded_folder(Path(*folder.parts[:2]),
                [*folder.parts[2:], '_internal', 'HandyNetwork'], None))
            child = folder/'_internal'/'HandyNetwork'
            exe = child/'HandyNetwork.exe'
            if (list(child.iterdir()) != [exe] or not _regular(exe)
                    or not _regular(folder/EXECUTABLE) or not _regular(folder/'Sunshine/sunshine.exe')):
                raise NetworkError(17)
            stream = stack.enter_context(open(exe, 'rb', opener=guarded_open))
            digest = hashlib.sha256(stream.read(2**20)).hexdigest()
            if stream.read(1) or digest != expected:
                raise NetworkError(17)
            yield exe
    except NetworkError:
        raise
    except Exception as exc:
        raise NetworkError(17) from exc


def elevate(exe, action):
    """Use runas for the fixed signed-off operation, never elevate ourselves."""
    if action not in ('--apply', '--remove'):
        raise ValueError('invalid network action')
    return _run_helper(exe, action, visible=False)


def _run_helper(exe, action, *, visible):
    """Common runas plumbing. Callers validate the exact arguments and lock their pinned exe."""
    from ctypes import wintypes as wt

    class Info(ctypes.Structure):
        _fields_ = [('cbSize', wt.DWORD), ('fMask', wt.ULONG), ('hwnd', wt.HWND),
                    ('lpVerb', wt.LPCWSTR), ('lpFile', wt.LPCWSTR), ('lpParameters', wt.LPCWSTR),
                    ('lpDirectory', wt.LPCWSTR), ('nShow', ctypes.c_int), ('hInstApp', wt.HANDLE),
                    ('lpIDList', wt.LPVOID), ('lpClass', wt.LPCWSTR), ('hkeyClass', wt.HKEY),
                    ('dwHotKey', wt.DWORD), ('hIcon', wt.HANDLE), ('hProcess', wt.HANDLE)]

    shell = ctypes.WinDLL('shell32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    ole = ctypes.WinDLL('ole32', use_last_error=True)
    launch = shell.ShellExecuteExW
    launch.argtypes, launch.restype = [ctypes.POINTER(Info)], wt.BOOL
    kernel.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    kernel.WaitForSingleObject.restype = wt.DWORD
    kernel.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x140, lpVerb='runas', lpFile=str(exe),
                lpParameters=action, lpDirectory=str(exe.parent), nShow=int(visible))
    if ole.CoInitializeEx(None, 2) < 0:
        raise NetworkError(12)
    try:
        if not launch(ctypes.byref(info)):
            return 16 if ctypes.get_last_error() == 1223 else 14
        if not info.hProcess:
            return 12
        code = wt.DWORD()
        if (kernel.WaitForSingleObject(info.hProcess, 0xffffffff if visible else 45000) != 0 or
                not kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code))):
            return 15
        return code.value
    finally:
        if info.hProcess:
            kernel.CloseHandle(info.hProcess)
        ole.CoUninitialize()


def invoke(action):
    if not packaged() or action not in ('--apply', '--remove', '--check', '--present'):
        raise NetworkError(13)
    try:
        from handy_network_stamp import SHA256
    except ImportError as exc:
        raise NetworkError(17) from exc
    with verified_helper(Path(sys.executable).parent, SHA256) as helper:
        try:
            if action in ('--apply', '--remove'):
                return elevate(helper, action)
            return subprocess.run([str(helper), action], cwd=helper.parent, timeout=12,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, shell=False,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode
        except (OSError, subprocess.SubprocessError) as exc:
            raise NetworkError(12) from exc


class NetworkAccess:
    """A denied or withdrawn grant pauses auto-start, not outgoing control."""
    def __init__(self, data, command=invoke):
        self.command = command
        self.pause_file = Path(data)/'network-manual'
        self.manual_file = Path(data)/'receiver-manual'
        self._busy = threading.Lock()
        self._marker = threading.Lock()

    def paused(self):
        return os.path.lexists(self.pause_file)

    @staticmethod
    def _mark(path):
        path.parent.mkdir(exist_ok=True, parents=True)
        try:
            with open(path, 'xb', opener=guarded_open) as marker:
                marker.write(b'pause automatic receiver\n')
        except FileExistsError:
            pass

    def pause(self):
        with self._marker:
            self._mark(self.pause_file)

    def auto_receive(self):
        # A standing user preference is different from a temporary pause.
        return not os.path.lexists(self.manual_file)

    def set_auto_receive(self, enabled):
        if not enabled:
            self._mark(self.manual_file)
        elif not self.auto_receive():
            if not _regular(self.manual_file):
                raise NetworkError(13)
            self.manual_file.unlink()

    def ensure(self, live, *, may_prompt=True):
        if not self._busy.acquire(blocking=False):
            raise NetworkError(18)
        try:
            if not live():
                return False
            code = self.command('--check')
            if code == NEEDED and may_prompt:
                if not live():
                    return False
                code = self.command('--apply')
                if not code:
                    code = self.command('--check')
            if code:
                raise NetworkError(code)
            with self._marker:
                if not live():
                    return False
                if self.paused():
                    if not may_prompt:
                        return False
                    if not _regular(self.pause_file):
                        raise NetworkError(13)
                    self.pause_file.unlink()
            return True
        except NetworkError:
            self.pause()
            raise
        finally:
            self._busy.release()

    def withdraw(self):
        if not self._busy.acquire(blocking=False):
            raise NetworkError(18)
        try:
            self.pause()
            code = self.command('--present')
            if code == NEEDED:
                code = self.command('--remove')
                if not code:
                    code = self.command('--present')
                    if code == NEEDED:
                        code = 15
            if code:
                raise NetworkError(code)
        finally:
            self._busy.release()
