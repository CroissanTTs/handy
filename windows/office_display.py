"""Session-owned, reversible display adaptation. Native work is always off-loop.

Tests inject the complete backend (including start_watchdog); constructing this
module does not load user32, inspect a screen, or create a process.
"""
import asyncio
import base64
import concurrent.futures
import ctypes
import json
import logging
import os
from pathlib import Path
import queue
import re
import secrets
import struct
import subprocess
import sys
import threading
import time


LOG = logging.getLogger(__name__)
MAX_PIXELS = 8847360
MAX_MODES = 2048
MAX_SNAPSHOT = 400000
_NAME = re.compile(r'display-([a-f0-9]{32})\.json\Z')


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Invalid display value')
    return value


def _mode(value):
    if type(value) is not dict or set(value) != {'width','height','frequency','raw'}:
        raise ValueError('Invalid display snapshot')
    _integer(value['width'],1,32768)
    _integer(value['height'],1,32768)
    _integer(value['frequency'],0,1000)
    raw = value['raw']
    if type(raw) is not str or not 1 <= len(raw) <= 90000:
        raise ValueError('Invalid display snapshot')
    decoded = base64.b64decode(raw,validate=True)
    if not decoded or len(decoded)>65755:
        raise ValueError('Invalid display snapshot')
    if len(decoded)>=220:
        size,extra = struct.unpack_from('<HH',decoded,68)
        if size!=220 or len(decoded)!=size+extra:
            raise ValueError('Invalid DEVMODE size')
        if struct.unpack_from('<II',decoded,172) != (value['width'],value['height']):
            raise ValueError('Invalid DEVMODE dimensions')
        if struct.unpack_from('<I',decoded,184)[0] != value['frequency']:
            raise ValueError('Invalid DEVMODE frequency')
    return dict(value)


def _same_mode(left,right):
    # dmFields and driver private bytes can differ between advertised and current
    # modes. Ownership follows all physical display parameters, not those flags.
    a,b = (base64.b64decode(v['raw']) for v in (left,right))
    if len(a)>=220 and len(b)>=220:
        return a[76:92] == b[76:92] and a[168:188] == b[168:188] and a[212:220] == b[212:220]
    return left == right


def _requested_mode(current,width,height):
    """Request dimensions without a driver rotation or permanent mode change."""
    raw=bytearray(base64.b64decode(current['raw'],validate=True))
    if len(raw)<220:
        return None  # Synthetic/foreign snapshots cannot authorize a native custom mode.
    fields=struct.unpack_from('<I',raw,72)[0]|0x180080  # Width, height and normal orientation.
    struct.pack_into('<I',raw,84,0)  # DMDO_DEFAULT, never relative +90 degree rotation.
    struct.pack_into('<I',raw,72,fields)
    struct.pack_into('<II',raw,172,width,height)
    return _mode(dict(width=width,height=height,frequency=current['frequency'],
                      raw=base64.b64encode(raw).decode('ascii')))


def _atomic(path,value):
    temporary = path.with_suffix('.tmp')
    try:
        with temporary.open('x',encoding='utf-8') as stream:
            json.dump(value,stream,separators=(',',':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def _user_identity():
    if os.name!='nt':
        return str(os.getuid())
    # A SID from the process token does not depend on mutable environment names.
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    advapi = ctypes.WinDLL('advapi32',use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE,wintypes.DWORD,ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_wchar_p)]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(),8,ctypes.byref(token)):
        raise OSError('Display owner unavailable')
    try:
        needed = wintypes.DWORD()
        advapi.GetTokenInformation(token,1,None,0,ctypes.byref(needed))
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi.GetTokenInformation(token,1,buffer,len(buffer),ctypes.byref(needed)):
            raise OSError('Display owner unavailable')
        sid = ctypes.cast(buffer,ctypes.POINTER(ctypes.c_void_p))[0]
        text = ctypes.c_wchar_p()
        if not advapi.ConvertSidToStringSidW(sid,ctypes.byref(text)):
            raise OSError('Display owner unavailable')
        try: return text.value
        finally: kernel.LocalFree(ctypes.cast(text,ctypes.c_void_p))
    finally:
        kernel.CloseHandle(token)


def _owner_stamp(pid):
    if os.name!='nt':
        return str(Path(f'/proc/{pid}').stat().st_ctime_ns)
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000,False,pid)
    if not handle: raise OSError('Display owner unavailable')
    try:
        stamps = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle,*(ctypes.byref(s) for s in stamps)):
            raise OSError('Display owner unavailable')
        return str((stamps[0].dwHighDateTime<<32)|stamps[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


def _file_user_identity(path):
    if os.name!='nt': return str(path.stat().st_uid)
    from ctypes import wintypes
    advapi = ctypes.WinDLL('advapi32',use_last_error=True)
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = [ctypes.c_wchar_p,ctypes.c_int,wintypes.DWORD,
                                           ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p,
                                           ctypes.c_void_p,ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_wchar_p)]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    owner,descriptor = ctypes.c_void_p(),ctypes.c_void_p()
    if advapi.GetNamedSecurityInfoW(str(path),1,1,ctypes.byref(owner),None,None,None,ctypes.byref(descriptor)):
        raise OSError('Display file owner unavailable')
    try:
        text = ctypes.c_wchar_p()
        if not advapi.ConvertSidToStringSidW(owner,ctypes.byref(text)):
            raise OSError('Display file owner unavailable')
        try: return text.value
        finally: kernel.LocalFree(ctypes.cast(text,ctypes.c_void_p))
    finally:
        kernel.LocalFree(descriptor)


def _read_snapshot(path):
    path = Path(path)
    if not path.is_absolute() or not _NAME.fullmatch(path.name) or path.parent.name!='display-leases':
        raise ValueError('Invalid display recovery path')
    if path.resolve()!=path or path.is_symlink() or path.stat().st_size>MAX_SNAPSHOT:
        raise ValueError('Invalid display recovery file')
    with path.open('r',encoding='utf-8') as stream:
        value = json.load(stream)
    if type(value) is not dict or set(value)!={'version','token','owner','device','original','applied','previous'}:
        raise ValueError('Invalid display recovery file')
    if value['version']!=1 or type(value['version']) is not int or value['token']!=_NAME.fullmatch(path.name)[1]:
        raise ValueError('Invalid display recovery file')
    owner = value['owner']
    if type(owner) is not dict or set(owner)!={'pid','stamp','user'}:
        raise ValueError('Invalid display recovery owner')
    _integer(owner['pid'],1,0xffffffff)
    if type(owner['stamp']) is not str or not owner['stamp'].isdigit() or len(owner['stamp'])>32:
        raise ValueError('Invalid display recovery owner')
    if owner['user'] != _user_identity() or owner['user'] != _file_user_identity(path):
        raise ValueError('Invalid display recovery owner')
    if type(value['device']) is not str or not re.fullmatch(r'\\\\\.\\DISPLAY[0-9]{1,3}',value['device']):
        raise ValueError('Invalid display device')
    value['original'] = _mode(value['original'])
    value['applied'] = _mode(value['applied'])
    value['previous'] = _mode(value['previous'])
    return value


def _wait_owner(owner,marker):
    while marker.exists():
        try:
            if _owner_stamp(owner['pid'])!=owner['stamp']:
                break
        except OSError:
            break
        time.sleep(.2)
    return True


def _remove_recovery(path):
    # Remove the snapshot first: a watchdog observing a removed lease should
    # never see a stale request after a successful normal restore.
    path.unlink(missing_ok=True)
    path.with_suffix('.lease').unlink(missing_ok=True)
    path.with_suffix('.ready').unlink(missing_ok=True)


def run_watchdog(path, *, backend=None, wait_owner=None):
    """Fixed-path helper entry; tests inject backend and a fake owner-exit wait.

    No executable, command, module, or arbitrary callable is accepted from disk.
    A corrupt snapshot never reaches the native display backend.
    """
    path = Path(path)
    try:
        value = _read_snapshot(path)
        if backend is None and any(len(base64.b64decode(value[key]['raw']))<220
                                   for key in ('original','applied','previous')):
            raise ValueError('Invalid native display recovery')
        path.with_suffix('.ready').touch(exist_ok=False)
        if not (wait_owner or _wait_owner)(value['owner'],path.with_suffix('.lease')):
            return 1
        if not path.exists():
            path.with_suffix('.ready').unlink(missing_ok=True)
            return 0
        # Rotation may have updated the record while this process was waiting.
        value = _read_snapshot(path)
        backend = backend if backend is not None else NativeDisplay()
        if backend.primary()!=value['device']:
            _remove_recovery(path)
            return 0
        current = _mode(backend.current(value['device']))
        if _same_mode(current,value['applied']) or _same_mode(current,value['previous']):
            for _ in range(3):
                # Re-check ownership before every retry: a user mode change
                # between failed calls must immediately stop restoration.
                current = _mode(backend.current(value['device']))
                if not any(_same_mode(current,value[key]) for key in ('applied','previous')):
                    break
                if (backend.apply(value['device'],value['original']) and
                        _same_mode(_mode(backend.current(value['device'])),value['original'])):
                    break
            else:
                LOG.warning('display_restore_failed')
                return 1
        _remove_recovery(path)
        return 0
    except FileNotFoundError:
        return 0
    except Exception:
        LOG.warning('display_recovery_failed')
        return 1


class OfficeDisplayLease:
    """One authenticated session; close/configure cancellation retains cleanup."""
    def __init__(self,data,backend=None):
        self.data = Path(data).resolve()
        self.backend = backend
        self._queue = queue.Queue(maxsize=1)
        self._stop = threading.Event()
        self._finished = concurrent.futures.Future()
        self._serial = asyncio.Lock()
        self._thread = None
        self._device = None
        self._original = self._applied = self._record = self._path = None
        self._previous = None
        self._user_changed = False
        self._logged = set()
        self._last = dict(width=1,height=1,adapted=False,reason='closed')
        self._last_request = None

    def _start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._work,name='office-display',daemon=True)
            self._thread.start()

    async def configure(self,width,height,enabled=True,*,match_viewport=False):
        _integer(width,1,4096); _integer(height,1,4096)
        if (width*height>MAX_PIXELS or type(enabled) is not bool or type(match_viewport) is not bool
                or (match_viewport and (not enabled or min(width,height)<600))):
            raise ValueError('Invalid display request')
        async with self._serial:
            if self._stop.is_set():
                return dict(self._last,adapted=False,reason='closed')
            self._start()
            future = concurrent.futures.Future()
            self._queue.put_nowait((future,width,height,enabled,match_viewport))
            try:
                return await asyncio.shield(asyncio.wrap_future(future))
            except asyncio.CancelledError:
                # The daemon continues through apply and restore even after the
                # TLS coroutine has gone away. Never cancel the work future.
                self._stop.set()
                raise

    async def close(self):
        self._stop.set()
        if self._thread is None:
            return
        await asyncio.shield(asyncio.wrap_future(self._finished))

    def _work(self):
        try:
            while not self._stop.is_set():
                try: future,width,height,enabled,match_viewport = self._queue.get(timeout=.1)
                except queue.Empty: continue
                try:
                    self._last = self._configure(width,height,enabled,match_viewport)
                    stamp=(width,height,enabled,self._last['width'],self._last['height'],self._last['reason'])
                    if stamp!=self._last_request:
                        self._last_request=stamp
                        LOG.info('display_result requested=%sx%s enabled=%s actual=%sx%s adapted=%s reason=%s',
                                 width,height,enabled,self._last['width'],self._last['height'],self._last['adapted'],self._last['reason'])
                except Exception:
                    self._warn('display_configure_failed')
                    self._restore()
                    self._last = self._result('display_failed')
                future.set_result(dict(self._last))
        finally:
            try:
                self._restore()
            except Exception:
                self._warn('display_restore_failed')
            finally:
                while True:
                    try: future,*_ = self._queue.get_nowait()
                    except queue.Empty: break
                    future.set_result(dict(self._last,adapted=False,reason='closed'))
                self._finished.set_result(None)

    def _warn(self,label):
        if label not in self._logged:
            self._logged.add(label)
            LOG.warning(label)

    def _result(self,reason,adapted=False):
        current = None
        if self.backend is not None and self._device is not None:
            try: current = _mode(self.backend.current(self._device))
            except Exception: pass
        return dict(width=current['width'] if current else self._last['width'],
                    height=current['height'] if current else self._last['height'],
                    adapted=adapted,reason=reason)

    def _configure(self,width,height,enabled,match_viewport):
        if self.backend is None:
            self.backend = NativeDisplay()
        device = self.backend.primary()
        if not device:
            return self._result('display_unavailable')
        if self._device is not None and device!=self._device:
            self._user_changed = True
        self._device = device
        current = _mode(self.backend.current(device))
        if self._applied is not None and not _same_mode(current,self._applied):
            self._user_changed = True
        if self._user_changed:
            self._discard()
            return self._result('user_changed')
        if not enabled:
            return self._result('disabled' if self._restore() else 'display_failed')
        # A phone's window size has never been a request to rotate the host.
        # Only an explicitly opted-in display may use the viewport dimensions.
        if not match_viewport:
            width,height=1920,1080
        candidates = []
        target=_requested_mode(current,width,height)
        exact_attempted=target is not None
        reason='exact_mode'
        if target is not None and _same_mode(current,target):
            return self._result('exact_mode' if self._applied else 'unchanged',self._applied is not None)
        if target is not None and not self.backend.test(device,target):
            target=None
        if target is None:
            # Compare the usable fraction of the tablet with what the user
            # would see if we restored their original mode. Never crop or stretch.
            def unused(w,h):
                a,b = w*height,h*width
                return abs(a-b)/max(a,b)
            original = self._original or current
            original_loss = unused(original['width'],original['height'])
            for index,advertised in enumerate(self.backend.modes(device)):
                if index>=MAX_MODES: break
                try: value = _mode(advertised)
                except (ValueError,TypeError): continue
                w,h = value['width'],value['height']
                loss = unused(w,h)
                if (w,h)!=(width,height):
                    if not match_viewport or min(w,h)<600 or max(w,h)>4096 or w*h>MAX_PIXELS:
                        continue
                    # 0.5% accommodates panel rounding. For other ratios only
                    # switch if at least 90% is usable and the result improves.
                    if loss>0.10 or (loss>0.005 and loss>=original_loss):
                        continue
                    if original_loss<=0.005 and (loss>0.005 or
                            abs(w-width)+abs(h-height)>=abs(original['width']-width)+abs(original['height']-height)):
                        continue
                raw=base64.b64decode(value['raw'],validate=True)
                if len(raw)>=220 and struct.unpack_from('<I',raw,84)[0]!=0: continue
                candidates.append((0 if loss<=0.005 else loss,abs(w-width)+abs(h-height),
                                   abs(value['frequency']-60),value))
            candidates.sort(key=lambda row: row[:-1])
            target = next((row[-1] for row in candidates if self.backend.test(device,row[-1])),None)
            if target is not None:
                reason='adapted'
                if match_viewport:
                    reason='exact_mode' if (target['width'],target['height'])==(width,height) else 'nearest_mode'
        if target is None:
            return self._result(('exact_rejected' if exact_attempted else 'no_matching_mode') if self._restore() else 'display_failed')
        if _same_mode(current,target):
            return self._result(reason if self._applied else 'unchanged',self._applied is not None)
        if self._original is None:
            self._original = current
            LOG.info('display_original width=%s height=%s frequency=%s',current['width'],current['height'],current['frequency'])
        self._prepare(target)
        self._applied = target
        if self._stop.is_set():
            self._restore()
            return self._result('closed')
        if not self.backend.apply(device,target):
            self._restore()
            return self._result('display_failed')
        actual = _mode(self.backend.current(device))
        if not _same_mode(actual,target):
            self._restore()
            return self._result('display_failed')
        self._applied = actual
        self._previous = None
        self._record['applied'] = actual
        # The previous mode is owned only during a switch. Once committed, a
        # later return to that mode is a user choice and must be preserved.
        self._record['previous'] = actual
        _atomic(self._path,self._record)
        return self._result(reason,True)

    def _prepare(self,target):
        if self._path is None:
            folder = self.data/'display-leases'
            folder.mkdir(parents=True,exist_ok=True)
            if folder.is_symlink() or folder.resolve()!=folder:
                raise ValueError('Invalid display recovery directory')
            token = secrets.token_hex(16)
            self._path = folder/f'display-{token}.json'
            self._record = dict(version=1,token=token,
                                owner=dict(pid=os.getpid(),stamp=_owner_stamp(os.getpid()),user=_user_identity()),
                                device=self._device,original=self._original,applied=target,
                                previous=self._applied or self._original)
            _atomic(self._path,self._record)
            self._path.with_suffix('.lease').touch(exist_ok=False)
            # Fake backends own this hook; tests never fall through to Popen.
            self.backend.start_watchdog(self._path)
        else:
            self._previous = self._applied
            self._record['previous'] = self._previous
            self._record['applied'] = target
            _atomic(self._path,self._record)

    def _discard(self):
        if self._path:
            try: _remove_recovery(self._path)
            except OSError: self._warn('display_recovery_cleanup_failed')
        self._original = self._applied = self._record = self._path = None
        self._previous = None

    def _restore(self):
        if self._original is None:
            return True
        restored = False
        try:
            current = _mode(self.backend.current(self._device))
            owned = lambda current: any(value is not None and _same_mode(current,value)
                                       for value in (self._applied,self._previous))
            if not owned(current):
                restored = True  # Already restored, or manually changed.
            else:
                for _ in range(3):
                    current = _mode(self.backend.current(self._device))
                    if not owned(current):
                        restored = True
                        break
                    if (self.backend.apply(self._device,self._original) and
                            _same_mode(_mode(self.backend.current(self._device)),self._original)):
                        restored = True
                        break
        except Exception:
            pass
        if restored:
            try:
                actual=_mode(self.backend.current(self._device))
                LOG.info('display_lease_released original=%sx%s actual=%sx%s',
                         self._original['width'],self._original['height'],actual['width'],actual['height'])
            except Exception:
                self._warn('display_release_state_unavailable')
            self._discard()
        elif self._path:
            # Trigger the helper while the owner is still alive, retaining the
            # snapshot until recovery succeeds.
            self._warn('display_restore_failed')
            try: self._path.with_suffix('.lease').unlink(missing_ok=True)
            except OSError: self._warn('display_recovery_cleanup_failed')
        return restored


class _DisplayDevice(ctypes.Structure):
    _fields_ = [('cb',ctypes.c_uint32),('name',ctypes.c_wchar*32),
                ('description',ctypes.c_wchar*128),('flags',ctypes.c_uint32),
                ('device_id',ctypes.c_wchar*128),('key',ctypes.c_wchar*128)]


class NativeDisplay:
    """Windows APIs; instantiate only for a real, authenticated display session."""
    def __init__(self):
        if os.name!='nt': raise OSError('Display adaptation requires Windows')
        self.user = ctypes.WinDLL('user32',use_last_error=True)
        self.user.EnumDisplayDevicesW.argtypes = [ctypes.c_wchar_p,ctypes.c_uint32,ctypes.POINTER(_DisplayDevice),ctypes.c_uint32]
        self.user.EnumDisplayDevicesW.restype = ctypes.c_int
        self.user.EnumDisplaySettingsExW.argtypes = [ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32]
        self.user.EnumDisplaySettingsExW.restype = ctypes.c_int
        self.user.ChangeDisplaySettingsExW.argtypes = [ctypes.c_wchar_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_void_p]
        self.user.ChangeDisplaySettingsExW.restype = ctypes.c_int32

    def primary(self):
        for index in range(64):
            device = _DisplayDevice(); device.cb = ctypes.sizeof(device)
            if not self.user.EnumDisplayDevicesW(None,index,ctypes.byref(device),0): break
            if device.flags&1 and device.flags&4: return device.name
        raise OSError('Primary display unavailable')

    def _read(self,device,index):
        # DEVMODEW is 220 bytes; preserve all driver-private bytes too.
        buffer = ctypes.create_string_buffer(220+65535)
        struct.pack_into('<HH',buffer,68,220,65535)
        if not self.user.EnumDisplaySettingsExW(device,index,buffer,4): return None
        size,extra = struct.unpack_from('<HH',buffer,68)
        if size!=220 or extra>65535: raise OSError('Invalid display snapshot')
        raw = buffer.raw[:size+extra]
        width,height = struct.unpack_from('<II',raw,172)
        return _mode(dict(width=width,height=height,frequency=struct.unpack_from('<I',raw,184)[0],
                          raw=base64.b64encode(raw).decode('ascii')))

    def current(self,device):
        result = self._read(device,0xffffffff)
        if result is None: raise OSError('Current display unavailable')
        return result

    def modes(self,device):
        for index in range(MAX_MODES):
            result = self._read(device,index)
            if result is None: break
            yield result

    def _change(self,device,value,flags):
        raw = base64.b64decode(_mode(value)['raw'],validate=True)
        if len(raw)<220: raise ValueError('Invalid native display mode')
        buffer = ctypes.create_string_buffer(raw,len(raw))
        return self.user.ChangeDisplaySettingsExW(device,buffer,None,flags,None)==0

    def test(self,device,value): return self._change(device,value,2)  # CDS_TEST only.
    def apply(self,device,value): return self._change(device,value,0)  # Never CDS_UPDATEREGISTRY.

    def start_watchdog(self,path):
        if getattr(sys,'frozen',False):
            command = [sys.executable,'--display-watchdog',str(path)]
        else:
            command = [sys.executable,'-m','windows.office_display','--display-watchdog',str(path)]
        process = subprocess.Popen(command,cwd=Path(__file__).resolve().parent.parent,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),close_fds=True)
        deadline = time.monotonic()+5
        while time.monotonic()<deadline:
            if path.with_suffix('.ready').is_file(): return process
            if process.poll() is not None: break
            time.sleep(.02)
        raise OSError('Display recovery helper unavailable')


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--display-watchdog':
        raise SystemExit(run_watchdog(sys.argv[2]))
    raise SystemExit(2)
