"""Machine enrollment and narrow, revocable read access for the sign-in service."""
import ctypes
import hmac
import ntpath
import os
from pathlib import Path
import re
import socket
import stat
import struct
from typing import NamedTuple

from windows.login_console import REQUIRED, ProviderError, console_settings

INSTALL = '0.15.0-rc.38'
BRIDGE = 'HandySignIn'
GUARD = 'HandySession'
REGISTRY = r'SOFTWARE\HandySignIn'
PROVIDER = r'SOFTWARE\TightVNC\Server'
MARK = 'unattended.enabled'
SERVICE_ACCESS = 0x120089  # FILE_GENERIC_READ. No execute, write or directory grants.


class Installation(NamedTuple):
    data: Path
    pin: str
    installation: str
    service_sid: str
    port: int
    version: str


def lookup_installation(values):
    source, pin, tag, sid, port, version = (
        values.get(key) for key in ('Source','Fingerprint','Installation','ServiceSid','Port','Version'))
    if (not all(isinstance(s, str) for s in (source,pin,tag,sid,version))
            or not re.fullmatch(r'[A-Za-z]:\\[^:*?"<>|\x00-\x1f]+\\LANRemote', source)
            or ntpath.normpath(source) != source
            or not re.fullmatch('[0-9a-f]{64}', pin)
            or not re.fullmatch('[0-9a-f]{32}', tag)
            or not re.fullmatch('S-1-5-80(-[0-9]{1,10}){5}', sid)
            or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+-rc\.[0-9]+', version)
            or type(port) is not int or not 1024 <= port <= 65535 or port in range(47984,48011)):
        raise ValueError('无人值守安装记录无效')
    return Installation(Path(source), pin, tag, sid, port, version)


def _values(branch, fields, optional=()):
    import winreg
    values = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, branch, 0, winreg.KEY_QUERY_VALUE|winreg.KEY_WOW64_64KEY) as key:
        for name in (*fields, *optional):
            try:
                val, kind = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                if name in optional:
                    continue
                raise
            if kind not in (winreg.REG_DWORD, winreg.REG_SZ):
                raise ValueError('配置类型无效')
            values[name] = val
    return values


def installed():
    if os.name != 'nt':
        return None
    try:
        return lookup_installation(_values(REGISTRY,
            ('Source','Fingerprint','Installation','ServiceSid','Port','Version')))
    except FileNotFoundError:
        return None


def provider_port():
    """Check the actual listener even if the service configuration is protected.

    TightVNC installations can limit registry access to Administrators and SYSTEM.
    Keep that ACL. The installer and boot guard independently check all settings.
    A TCP listener alone never attests configuration or enables access.
    """
    pid = provider_pid()
    if not pid:
        raise ProviderError('本机控制台服务未启动')
    table = _tcp_rows()
    if len(table) % 24:
        raise ProviderError('无法核对本机控制台端口')
    listeners = [(local, socket.ntohs(port & 65535))
                 for state, local, port, _, _, owner in struct.iter_unpack('<I4sI4sII', table)
                 if state == 2 and owner == pid]
    if len(listeners) != 1 or listeners[0][0] != socket.inet_aton('127.0.0.1'):
        raise ProviderError('请只保留本机回环上的主端口')
    port = listeners[0][1]
    if not 1024 <= port <= 65535 or 47984 <= port <= 48010 or provider_pid() != pid:
        raise ProviderError('本机控制台端口不可用')
    try:
        values = _values(PROVIDER, (*REQUIRED,'RfbPort'),
                         ('ExtraPorts','BlockLocalInput','BlockRemoteInput'))
    except PermissionError:
        return port
    if console_settings(values) != port:
        raise ProviderError('端口已变更，请先检查本机服务')
    return port


def guard_event(cfg, kind):
    """Read only a SYSTEM-owned readiness bit or boot gate, never a named substitute."""
    if kind not in ('gate','ready'):
        return False
    import pywintypes
    import win32event
    import win32security as security
    try:
        event = win32event.OpenEvent(0x120000, False,
                                     'Global\\HandySignIn.'+cfg.installation+'.'+kind)
        try:
            descriptor = security.GetSecurityInfo(event, security.SE_KERNEL_OBJECT,
                                                  security.OWNER_SECURITY_INFORMATION)
            owner = descriptor.GetSecurityDescriptorOwner()
            if not owner or security.ConvertSidToStringSid(owner) != 'S-1-5-18':
                return False
            return win32event.WaitForSingleObject(event,0) == win32event.WAIT_OBJECT_0
        finally:
            event.Close()
    except pywintypes.error:
        return False


def _direct_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or path.resolve(strict=True) != path.absolute()):
        raise PermissionError('请使用当前用户的普通本地设置目录')
    return info


def required_files():
    return ('credentials/cert.pem', 'credentials/key.pem', 'pc-authorized.json', 'paired-state.json')


def marker(cfg):
    return cfg.data/MARK


def _record(cfg):
    return ('Handy sign-in v1\n'+cfg.installation+'\n'+cfg.pin+'\n'+cfg.version+'\n').encode('ascii')


def accept_boot(cfg):
    """Absence, a partial install, old marker or unreadable user data always denies."""
    if cfg is None or cfg.version != INSTALL:
        return False
    try:
        path = marker(cfg)
        expected = _record(cfg)
        if _direct_file(path).st_size != len(expected):
            return False
        with path.open('rb') as f:
            return hmac.compare_digest(f.read(len(expected)+1), expected)
    except (OSError, ValueError, RuntimeError):
        return False


def _edit_read_access(path, sid, enable):
    """Only the service SID can read. Existing ACLs and inherited ACEs stay intact."""
    import pywintypes
    import win32file as file
    import win32security as sec
    try:
        target = sec.ConvertStringSidToSid(sid)
        if sec.LookupAccountName(None, 'NT SERVICE\\'+BRIDGE)[0] != target:
            raise PermissionError('服务标识不匹配')
        handle = file.CreateFile(str(path), 0x60080, 3, None, 3, 0x00200000, None)
        try:
            info = file.GetFileInformationByHandle(handle)
            actual = file.GetFinalPathNameByHandle(handle, 0).removeprefix('\\\\?\\')
            if (info[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT or info[7] != 1
                    or Path(actual) != path.absolute()):
                raise PermissionError('不支持链接文件')
            desc = sec.GetSecurityInfo(handle, sec.SE_FILE_OBJECT, sec.DACL_SECURITY_INFORMATION)
            acl = desc.GetSecurityDescriptorDacl()
            if acl is None:
                raise PermissionError('文件未设置访问控制')
            found = False
            for i in reversed(range(acl.GetAceCount())):
                head, mask, *rest = acl.GetAce(i)
                if (head[0] == 0 and head[1] == 0 and mask == SERVICE_ACCESS and rest[-1] == target):
                    found = True
                    if not enable:
                        acl.DeleteAce(i)
            if enable and not found:
                # Rebuild in canonical order. Explicit allows precede inherited ACEs.
                new_acl = sec.ACL()
                inserted = False
                for i in range(acl.GetAceCount()):
                    head, mask, *rest = acl.GetAce(i)
                    if head[0] not in (0,1) or len(rest) != 1:
                        raise PermissionError('请使用标准文件访问规则')
                    if not inserted and (head[1] & 16):
                        new_acl.AddAccessAllowedAceEx(sec.ACL_REVISION, 0, SERVICE_ACCESS, target)
                        inserted = True
                    add = new_acl.AddAccessAllowedAceEx if head[0] == 0 else new_acl.AddAccessDeniedAceEx
                    add(sec.ACL_REVISION, head[1], mask, rest[0])
                if not inserted:
                    new_acl.AddAccessAllowedAceEx(sec.ACL_REVISION, 0, SERVICE_ACCESS, target)
                acl = new_acl
            if found != enable:
                sec.SetSecurityInfo(handle, sec.SE_FILE_OBJECT, sec.DACL_SECURITY_INFORMATION,
                                    None, None, acl, None)
        finally:
            handle.Close()
    except pywintypes.error:
        raise PermissionError('未能更新本机服务的只读权限') from None


class AccessFiles:
    """Grant individual files, never a profile tree. Replace-on-write drops access safely."""
    def __init__(self, edit=_edit_read_access):
        self._edit = edit
        self._known = {}

    def _sync(self, cfg, names):
        for name in names:
            path = cfg.data/name
            try:
                info = _direct_file(path)
            except FileNotFoundError:
                self._known.pop(path,None)
                if name.endswith('.json'):
                    continue
                raise
            stamp = (cfg.installation,info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)
            if self._known.get(path) != stamp:
                self._edit(path, cfg.service_sid, True)
                self._known[path] = stamp

    def refresh(self, cfg):
        if accept_boot(cfg):
            self._sync(cfg, (*required_files(), MARK))

    def enable(self, cfg):
        if cfg.version != INSTALL:
            raise ValueError('请先更新本机服务')
        self._known.clear()
        marker(cfg).unlink(missing_ok=True)
        try:
            self._sync(cfg, required_files())
            with marker(cfg).open('xb') as f:
                f.write(_record(cfg))
                f.flush()
                os.fsync(f.fileno())
            self._sync(cfg, (MARK,))
        except BaseException:
            self.disable(cfg)
            raise

    def disable(self, cfg):
        marker(cfg).unlink(missing_ok=True)
        self._known.clear()
        failed = False
        for name in required_files():
            path = cfg.data/name
            try:
                _direct_file(path)
                self._edit(path, cfg.service_sid, False)
            except FileNotFoundError:
                continue
            except OSError:
                failed = True
        if failed:
            raise PermissionError('已撤下启用标记，部分文件权限需要重新检查')


def _tcp_rows():
    fn = ctypes.WinDLL('iphlpapi', winmode=0x800).GetExtendedTcpTable
    n = ctypes.c_uint32()
    for _ in range(4):
        if n.value > 16_777_216:
            break
        buf = ctypes.create_string_buffer(n.value) if n.value else None
        err = fn(buf, ctypes.byref(n), False, socket.AF_INET, 5, 0)
        if err == 122:
            continue
        if err or not buf or len(buf) < 4:
            break
        count, = struct.unpack_from('<I',buf)
        if 4+24*count <= len(buf):
            return buf[4:4+24*count]
        break
    raise ProviderError('无法核对本机端口')


def provider_owner(rows, client_port, port, pid):
    """A stale or replaced loopback listener must never receive the local secret."""
    if not pid or len(rows)%24:
        return False
    loopback = socket.inet_aton('127.0.0.1')
    matches = 0
    for state, local, lp, remote, rp, owner in struct.iter_unpack('<I4sI4sII',rows):
        if socket.ntohs(lp & 65535) != port:
            continue
        if state == 2 and (local != loopback or owner != pid):
            return False
        if (state == 5 and socket.ntohs(rp & 65535) == client_port
                and local == loopback and remote == loopback):
            if owner != pid:
                return False
            matches += 1
    return matches == 1


def service_state(name):
    import pywintypes
    import win32service as svc
    try:
        manager = svc.OpenSCManager(None, None, svc.SC_MANAGER_CONNECT)
        try:
            service = svc.OpenService(manager, name, svc.SERVICE_QUERY_STATUS)
            try:
                return svc.QueryServiceStatusEx(service)
            finally:
                svc.CloseServiceHandle(service)
        finally:
            svc.CloseServiceHandle(manager)
    except pywintypes.error:
        return {}


def provider_pid():
    state = service_state('tvnserver')
    return state.get('ProcessId', 0) if state.get('CurrentState') == 4 else 0


def provider_socket(port, *, dial=socket.create_connection, pid=provider_pid, table=_tcp_rows):
    expected = pid()
    if not expected:
        raise ProviderError('本机控制台服务未启动')
    peer = dial(('127.0.0.1', port), timeout=2)
    try:
        if (peer.getpeername() != ('127.0.0.1', port) or peer.getsockname()[0] != '127.0.0.1'
                or not provider_owner(table(), peer.getsockname()[1], port, expected)
                or pid() != expected):
            raise ProviderError('本机端口不属于已核对的控制台服务')
        return peer
    except BaseException:
        peer.close()
        raise
