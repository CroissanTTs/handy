"""The LocalService endpoint. SCM is its only production entry point.

A separate local Windows session observer issues a revocable boot gate,
which must remain signalled for every frame and every input. No command line
can enable access. The provider's DPAPI key is separate from Windows logon.
"""
from pathlib import Path
import sys
import threading

from windows.login_console import LocalConsole, ProviderError
from windows.login_receiver import LoginReceiver
from windows.login_system import (BRIDGE, INSTALL, accept_boot, installed, guard_event,
                                  provider_port, provider_socket, _direct_file)


def _key(cfg):
    import win32crypt
    # A protected, installation-specific file. No key in arguments, config or logs.
    path = Path(sys.executable).parent.parent/'local-provider.dat'
    if not 0 < _direct_file(path).st_size <= 4096:
        raise PermissionError()
    desc, raw = win32crypt.CryptUnprotectData(path.read_bytes(), cfg.installation.encode('ascii'),
                                              None, None, 1)
    if len(raw) != 8:
        raise PermissionError()
    return raw


def open_console(cfg, *, port=provider_port, connect=provider_socket, key=_key):
    if port() != cfg.port:
        raise ProviderError('控制台端口已变更')
    peer = connect(cfg.port)
    try:
        return LocalConsole(peer, key(cfg))
    except BaseException:
        peer.close()
        raise


def _event(cfg, kind, *, signal=False):
    if kind == 'gate':
        return not signal and guard_event(cfg, kind)
    if (kind,signal) not in (('check',False),('passed',True)):
        return False
    import pywintypes
    import win32event
    try:
        rights = 2 if signal else 0x100000
        event = win32event.OpenEvent(rights, False,
                                     'Global\\HandySignIn.'+cfg.installation+'.'+kind)
        try:
            if signal:
                win32event.SetEvent(event)
                return True
            return win32event.WaitForSingleObject(event,0) == win32event.WAIT_OBJECT_0
        finally:
            event.Close()
    except pywintypes.error:
        return False


def run_sign_in(cfg, stopped, guard, *, check=accept_boot, wait=None,
                receiver=LoginReceiver, opener=open_console):
    retired = threading.Event()
    wait = wait or stopped.wait

    def allowed():
        try:
            if (retired.is_set() or stopped.is_set() or not guard()
                    or not check(cfg)):
                retired.set()
                return False
            return True
        except Exception:
            retired.set()
            return False

    def opened():
        if not allowed():
            raise PermissionError()
        source = opener(cfg)
        if not allowed():
            source.close()
            raise PermissionError()
        return source

    if not allowed():
        return
    host = receiver(cfg.data, cfg.pin, allowed, opened)
    try:
        if not allowed():
            return
        host.start()
        while allowed() and host.listening and not wait(.1):
            pass
    finally:
        retired.set()
        host.stop()


def _load_windows():
    import servicemanager
    import win32service
    import win32serviceutil
    import win32crypt
    import win32event
    import win32security
    import win32file
    import Crypto.Cipher.DES
    return servicemanager, win32service, win32serviceutil


def _dispatch():
    manager, svc, util = _load_windows()

    class Bridge(util.ServiceFramework):
        _svc_name_ = BRIDGE
        _svc_display_name_ = 'Handy Windows 登录接收'

        def __init__(self, args):
            super().__init__(args)
            self.stopped = threading.Event()
            self.operation = tuple(args[1:])

        def SvcStop(self):
            self.stopped.set()
            self.ReportServiceStatus(svc.SERVICE_STOP_PENDING, waitHint=5000)

        def SvcShutdown(self):
            self.SvcStop()

        def SvcDoRun(self):
            try:
                cfg = installed()
                if cfg is None or cfg.version != INSTALL:
                    return
                if self.operation == ('probe',):
                    # Local setup only. A ServerInit does not request any pixels or input.
                    if _event(cfg, 'check'):
                        provider = open_console(cfg)
                        provider.close()
                        _event(cfg, 'passed', signal=True)
                    return
                if not self.operation:
                    run_sign_in(cfg, self.stopped, lambda: _event(cfg, 'gate'))
            except Exception:
                # Don't let exception messages include user data in the Windows event log.
                return

    manager.Initialize()
    manager.PrepareToHostSingle(Bridge)
    manager.StartServiceCtrlDispatcher()


def main():
    if sys.argv[1:] == ['--synthetic-check']:
        _load_windows()
        from windows.login_console import _challenge_response
        from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
        from PIL import Image
        if (len(_challenge_response(b'testonly', bytes(16))) != 16
                or Image.new('RGB', (8,8)).size != (8,8)):
            raise RuntimeError('Missing runtime')
        encoder = AdaptiveEncoder(AdaptivePolicy(15))
        try:
            encoder.configure_strategy('office',4096)
            encoder.configure_video(False)
            if not encoder.encode(Image.new('RGB',(128,96),'#175C41')):
                raise RuntimeError('Missing image encoder')
        finally:
            encoder.close()
        return
    if sys.argv[1:] or not getattr(sys, 'frozen', False):
        raise SystemExit(2)
    _dispatch()


if __name__ == '__main__':
    main()
