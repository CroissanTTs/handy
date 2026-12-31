"""Local owner's opt-in. There is no remote enrollment or setup command."""
from contextlib import contextmanager, ExitStack
import ctypes
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

from windows import login_system as system, network_access
from windows.file_access import guarded_folder, guarded_open
from windows.network_access import NetworkError


class SetupError(Exception):
    """A safe display message. No paths, device names or credentials."""


# The optional manual installer must match the official copy in the Windows distribution.
PROVIDER_DIGEST = '1e62d0c6a61ea0cbe8427c1ed4a926e84c53b0da85bf97056bd2261a88ac8bf8'


def provider_present():
    import winreg
    for branch in (system.PROVIDER, r'SYSTEM\CurrentControlSet\Services\tvnserver'):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, branch, 0, winreg.KEY_QUERY_VALUE|winreg.KEY_WOW64_64KEY):
                return True
        except FileNotFoundError:
            continue
        except PermissionError:
            # Protected service settings are evidence of an existing installation.
            return True
    return False


def provider_wizard(source, *, run=subprocess.run, system_folder=None):
    """Only from an explicit local file picker. Full Windows installer UI, no passwords on command line."""
    if provider_present():
        raise SetupError('已检测到 TightVNC，请先在其服务配置中核对用途及设置。不会替换现有服务。')
    if (not source.is_absolute() or str(source).startswith('\\\\') or len(source.parts)<3
            or source.suffix.lower()!='.msi'
            or os.name=='nt' and ctypes.windll.kernel32.GetDriveTypeW(source.anchor) != 3):
        raise SetupError('请选择本地下载文件夹里的官方 64 位 MSI。')
    if system_folder is None:
        path=ctypes.create_unicode_buffer(32768)
        n=ctypes.WinDLL('kernel32',use_last_error=True).GetSystemDirectoryW(path,len(path))
        if not 0<n<len(path):
            raise SetupError('无法核对 Windows 系统目录。')
        system_folder=Path(path.value)
    with guarded_folder(Path(*source.parts[:2]),source.parts[2:-1],None):
        if not network_access._regular(source):
            raise SetupError('请使用原始安装包，不支持链接文件。')
        with open(source,'rb',opener=guarded_open) as stream:
            if (hashlib.sha256(stream.read(4*1024*1024)).hexdigest()!=PROVIDER_DIGEST
                    or stream.read(1)):
                raise SetupError('安装包不匹配。请使用 TightVNC 2.8.91 官方 64 位 MSI。')
            args=[str(system_folder/'msiexec.exe'),'/i',str(source),'/norestart','ADDLOCAL=Server',
                  'REGISTER_AS_SERVICE=1','ALLOW_SAS=0','ADD_FIREWALL_EXCEPTION=0',
                  'SERVER_REGISTER_AS_SERVICE=1','SERVER_ALLOW_SAS=0','SERVER_ADD_FIREWALL_EXCEPTION=0',
                  'VIEWER_ADD_FIREWALL_EXCEPTION=0']
            for key,value in (('ALLOWLOOPBACK',1), ('LOOPBACKONLY',1), ('ENABLEFILETRANSFERS',0),
                              ('ACCEPTHTTPCONNECTIONS',0), ('ACCEPTRFBCONNECTIONS',1), ('RFBPORT',5900),
                              ('USEVNCAUTHENTICATION',1), ('USECONTROLAUTHENTICATION',1)):
                args.extend(('SET_'+key+'=1','VALUE_OF_'+key+'='+str(value)))
            result=run(args, cwd=system_folder, shell=False, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if result.returncode == 1602:
        return '已取消本机控制台安装。'
    if result.returncode == 3010:
        return 'Windows 提示本机控制台需要重启。请先在设备旁保存工作并按系统提示完成。'
    if result.returncode != 0:
        raise SetupError('本机控制台安装未完成，请查看系统安装提示。')
    return '安装向导已结束。请核对仅本机设置和两项密钥，再安装 Handy 登录组件。'


def fingerprint(data):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    path = data/'credentials/cert.pem'
    if system._direct_file(path).st_size > 65536:
        raise ValueError()
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    return cert.fingerprint(hashes.SHA256()).hex()


def _owner():
    import win32api
    import win32security as security
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), 8)
    try:
        user, _ = security.GetTokenInformation(token, security.TokenUser)
        return security.ConvertSidToStringSid(user)
    finally:
        token.Close()


def fixed_arguments(action, user, pin):
    if (action not in ('integrate', 'install', 'uninstall')
            or not re.fullmatch(r'S-1-[0-9]{1,10}(-[0-9]{1,10}){1,15}', user)
            or not re.fullmatch(r'[a-f0-9]{64}', pin)):
        raise ValueError('Invalid enrollment arguments')
    return '--'+action+' '+user+' '+pin


@contextmanager
def verified_setup(folder, expected):
    """Keep the same executable and all its parent folders locked through the UAC dialog."""
    try:
        with ExitStack() as stack:
            if (not folder.is_absolute() or str(folder).startswith('\\\\') or len(folder.parts)<2
                    or (os.name == 'nt' and ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) != 3)):
                raise NetworkError(13)
            sub = folder/'_internal'/'SignIn'
            exe = sub/'HandySession.exe'
            stack.enter_context(guarded_folder(Path(*folder.parts[:2]),
                [*folder.parts[2:], '_internal', 'SignIn'], None))
            if (set(sub.iterdir()) != {exe, sub/'HandySignIn'} or not network_access._regular(exe)):
                raise NetworkError(17)
            stream = stack.enter_context(open(exe,'rb',opener=guarded_open))
            if hashlib.sha256(stream.read(4*1024*1024)).hexdigest() != expected or stream.read(1):
                raise NetworkError(17)
            yield exe
    except NetworkError:
        raise
    except Exception as exc:
        raise NetworkError(17) from exc


def invoke(data, action, *, expected_pin=None):
    """The helper only installs. A separate, current local action must still grant access."""
    if not network_access.packaged():
        raise SetupError('请使用解压后的 Windows 完整版。')
    try:
        from handy_signin_stamp import SHA256
        # Removing a broken installation must be possible after rotating the host key.
        pin = '0'*64 if action == 'uninstall' else fingerprint(data)
        if expected_pin is not None and expected_pin != pin:
            raise ValueError('身份有变动')
        args = fixed_arguments(action, _owner(), pin)
        with verified_setup(Path(sys.executable).parent, SHA256) as exe:
            code = network_access._run_helper(exe, args, visible=True)
    except Exception:
        raise SetupError('无法核对登录组件或主机身份。请在本地磁盘解压完整安装包并启动常规共享。') from None
    if code in (1,16):
        return False
    if code:
        raise SetupError('服务操作未完成。请按本机安装窗口的提示检查。')
    return True


def local_console():
    try:
        if not system.provider_pid():
            raise SetupError('请安装并启动 TightVNC Server 服务。')
        return system.provider_port()
    except FileNotFoundError:
        raise SetupError('请安装 64 位 TightVNC Server 并按本机配置说明保存设置。') from None
    except (OSError,ValueError,RuntimeError):
        raise SetupError('需开启仅本机连接及两项认证，关闭文件、网页与额外端口。') from None


class Enrollment:
    def __init__(self, data, network, login_item, *, files=None):
        self.data = Path(data)
        self.network = network
        self.login = login_item
        self.files = files or system.AccessFiles()

    def record(self):
        try:
            cfg = system.installed()
        except (OSError,ValueError,RuntimeError):
            raise SetupError('安装记录不可用，请检查 Windows 服务。') from None
        if cfg and cfg.data != self.data:
            raise SetupError('请使用原安装账户管理此服务。')
        return cfg

    def check(self):
        cfg = self.record()
        if cfg is None:
            raise SetupError('请先安装 Handy 登录组件。')
        if cfg.version != system.INSTALL:
            raise SetupError('请用原安装包移除旧版登录组件，再安装本版。')
        if self.network.paused():
            raise SetupError('请先开始常规共享，再启用无人值守。')
        if system.service_state(system.GUARD).get('CurrentState') != 4:
            raise SetupError('Handy 登录状态服务未运行。')
        if local_console() != cfg.port:
            raise SetupError('控制台端口有变动，请恢复设置或重新安装登录组件。')
        if not system.guard_event(cfg, 'ready'):
            raise SetupError('服务尚未确认控制台配置，请核对仅本机访问和认证设置后重新检查。')
        try:
            if fingerprint(self.data) != cfg.pin:
                raise SetupError('本机身份已变更，需重新安装登录组件。')
        except (ValueError,OSError,RuntimeError):
            raise SetupError('请先启动常规共享，核对本机身份。') from None
        return cfg

    def _automatic(self):
        return (self.login.snapshot()[0] == self.login.REGISTERED and self.network.auto_receive()
                and not self.network.paused())

    def active(self):
        if not os.path.lexists(self.data/system.MARK):
            return False
        try:
            return self._automatic() and system.accept_boot(self.check())
        except (OSError,RuntimeError,ValueError,SetupError):
            return False

    def refresh(self):
        if not os.path.lexists(self.data/system.MARK):
            return False
        if not self._automatic():
            self.disable()
            return False
        cfg = self.check()
        if not system.accept_boot(cfg):
            return False
        try:
            self.files.refresh(cfg)
        except (OSError,ValueError,RuntimeError):
            raise SetupError('无法更新长期授权，请暂停后重新启用。') from None
        return True

    def enable(self, previous):
        cfg = self.check()
        if previous[0] == self.login.UNAVAILABLE or self.login.snapshot() != previous:
            raise SetupError('登录启动项不可用或有变动，请重新核对。')
        auto = self.network.auto_receive()
        failure = '未能启用。请检查本机配对文件与 NTFS 只读权限。'
        try:
            self.files.enable(cfg)
            if not auto:
                failure = '未能启用。请检查常规共享的自动接收设置。'
                self.network.set_auto_receive(True)
            failure = '未能启用。请检查 Windows 启动应用中的 Handy 登录启动项。'
            if previous[0] != self.login.REGISTERED and not self.login.update(previous, True):
                raise SetupError(failure)
            return
        except (SetupError,NetworkError,OSError,ValueError,RuntimeError):
            try:
                self.files.disable(cfg)
            finally:
                if not auto:
                    self.network.set_auto_receive(False)
        raise SetupError(failure)

    def disable(self):
        # Withdraw our own marker even when another user has replaced the registration.
        try:
            (self.data/system.MARK).unlink(missing_ok=True)
        except OSError:
            raise SetupError('未能撤回登录访问。请立即检查本机设置目录或移除服务。') from None
        try:
            cfg = self.record()
        except SetupError:
            return
        if cfg:
            try:
                self.files.disable(cfg)
            except (OSError,RuntimeError,ValueError):
                raise SetupError('登录访问已关闭，请检查配对文件的服务只读权限。') from None
