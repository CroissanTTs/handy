"""One selected peer, one time limit. The full receiver owns the only Windows entry point."""
from collections import Counter
import ctypes
from ctypes.wintypes import RECT
from dataclasses import dataclass
import ipaddress
import json
import math
import os
import re
import threading
import time
import tkinter as tk

from windows import device_names, file_grants, pc_pairing
from windows.office_server import OfficeReceiver, ProtocolError
from windows.pc_pairing import Access, PcPairs
from windows.pc_input_status import InputTotals, ObservedInput
from windows.pc_share_rule import TemporaryRule

NETWORK = ipaddress.IPv4Network('100.64.0.0/10')
DURATION = 420
MAX_MINUTES = 24 * 60
FILES = ('off', 'folder-read', 'transfer', 'read', 'write')
MODES = ('view', 'control', 'files')


@dataclass(frozen=True)
class Plan:
    bind: str
    peer: str
    seconds: int
    scope: Access
    file_scope: str
    selected: str | None
    firewall: bool


def endpoints(bind, peer):
    from windows.device_name_wire import shareable_ip
    if not all(isinstance(v, str) and shareable_ip(v.strip()) for v in (bind, peer)):
        raise ValueError('请填写本机和对方的局域网或 Tailscale IPv4 地址')
    local, other = (ipaddress.IPv4Address(value.strip()) for value in (bind, peer))
    if local == other or (local in NETWORK) != (other in NETWORK):
        raise ValueError('请使用同一类网络中两个不同的设备地址')
    return str(local), str(other)


def plan(bind, peer, minutes, *, mode='view', files='off', selected=None, clipboard=False, firewall=False):
    bind, peer = endpoints(bind, peer)
    value = minutes.strip() if isinstance(minutes, str) else ''
    if not re.fullmatch('[0-9０-９]{1,4}', value) or not 1 <= int(value) <= MAX_MINUTES:
        raise ValueError('请填写 1 到 1440 之间的整数分钟')
    if type(firewall) is not bool or (firewall and ipaddress.IPv4Address(bind) not in NETWORK):
        raise ValueError('临时防火墙放行仅支持专用网络下的 Tailscale 地址')
    if selected is not None and (not isinstance(selected, str) or not re.fullmatch('[a-f0-9]{64}', selected)):
        raise ValueError('请选择一台已配对的设备')
    if files not in FILES or mode not in MODES or (mode == 'files' and files == 'off'):
        raise ValueError('仅文件模式需要选择文件范围')
    if clipboard and (mode != 'control' or files != 'write'):
        raise ValueError('剪贴板可读取本机复制的文件，需要允许键鼠和本机磁盘读写')
    scope = Access(view=mode != 'files', control=mode == 'control', files=files != 'off', clipboard=clipboard)
    return Plan(bind, peer, int(value) * 60, scope, files, selected, firewall)


def remaining(seconds):
    minutes, seconds = divmod(max(0, math.ceil(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return (f'{hours}:' if hours else '') + f'{minutes:02d}:{seconds:02d}'


def pad_bounds(widget):
    """The test widget's own physical rectangle on the primary capture."""
    if os.name != 'nt' or not widget.winfo_ismapped():
        return None
    try:
        hwnd = widget.winfo_id()
        user = ctypes.WinDLL('user32')
        rect = RECT()
        get = user.GetWindowRect
        get.argtypes, get.restype = [ctypes.c_void_p,ctypes.POINTER(RECT)], ctypes.c_int
        dpi = getattr(user, 'SetThreadDpiAwarenessContext', None)
        previous = None
        if dpi:
            dpi.argtypes, dpi.restype = [ctypes.c_void_p], ctypes.c_void_p
            previous = dpi(ctypes.c_void_p(-4))
        try:
            if get(hwnd, ctypes.byref(rect)) and rect.right > rect.left and rect.bottom > rect.top:
                return rect.left, rect.top, rect.right, rect.bottom
        finally:
            if previous and dpi:
                dpi(ctypes.c_void_p(previous))
    except (AttributeError, OSError, tk.TclError):
        pass
    return None


def defaults(folder):
    try:
        with (folder/'targets.json').open('rb') as stream:
            obj = json.loads(stream.read(1025).decode('utf-8-sig'))
        if type(obj) is dict and set(obj) == {'bind','peer'} and all(type(v) is str for v in obj.values()):
            return endpoints(obj['bind'], obj['peer'])
    except (OSError, ValueError, RecursionError):
        pass
    return '', ''


class ViewPairs(PcPairs):
    def decide(self, token, allow, clipboard=False, *, access=None):
        return super().decide(token, allow, access=Access())

    def lease(self, public):
        lease = super().lease(public)
        if not lease.access.view:
            raise PermissionError('未授权显示')
        return lease


class ViewReceiver(OfficeReceiver):
    """Keep the regular signing key and authorized peer store. Cap each session locally."""
    allow_remote_resize = False
    allow_input_clipboard = False  # Temporary receivers only use their scoped clipboard socket.
    allow_microphone = False
    display_release_timeout = 0  # A one-time grant cannot lend its slot to a new visit.
    scope = Access()

    def __init__(self, data, bind, peer, **options):
        super().__init__(data, host=bind, **options)
        self.pc_pairs = ViewPairs(data)
        self.peer = peer
        self.counts = Counter()
        self.stage = ''
        self.done = False

    async def _connection(self, raw):
        try:
            if self.done or raw.getpeername()[0] != self.peer:
                raw.close()
                return
        except OSError:
            raw.close()
            return
        self.counts['tcp'] += 1
        await super()._connection(raw)

    def _session_access(self, lease):
        return self.scope

    async def _read(self, reader):
        value = await super()._read(reader)
        if (value.get('type') == 'pc_auth' and value.get('codec') == device_names.CODEC
                and not hasattr(reader, '_handy_channel')):
            # The base receiver also checks ALPN, proof, selected peer, the
            # live session and its permission ceiling before reading any names.
            reader._handy_channel = 'names'
            return value
        if not hasattr(reader, '_handy_channel'):
            desktop = value.get('type') == 'pc_auth' and value.get('codec') in ('adaptive-v3', 'adaptive-v4')
            clipboard = value.get('type') == 'pc_auth' and value.get('codec') == 'clipboard-v1'
            reader._handy_channel = 'display' if desktop else 'clipboard' if clipboard else 'ordinary'
        if reader._handy_channel == 'names':
            if value.get('type') not in ('name_hello', 'name_sync', 'name_confirm'):
                raise ProtocolError('Outside device name exchange')
            return value
        if not self.allows(value, reader=reader):
            raise ProtocolError('Outside local sharing scope')
        return value

    def allows(self, value, *, reader=None):
        kind = value.get('type')
        if kind == 'pc_auth':
            return value.get('codec') in ('pair','adaptive-v3','adaptive-v4')
        if kind == 'config':
            return value.get('role') == 'display' and value.get('display') is True
        if kind == 'display_pause':
            # The base receiver also checks the grant, current display phase
            # and exact command schema. No file or controller grant is needed.
            return getattr(reader, '_handy_channel', '') == 'display'
        return kind in ('ack','pong','stop','video_error')

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        result = await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ == b'J' and value.get('type') in ('hello','paired','ready','denied','files'):
            self.counts[value['type']] += 1
        return result

    def _log(self, event):
        if event.startswith('startup_first_render '):
            self.counts['shown'] += 1
        if event == 'session_closed':
            self.done = True
        if event.startswith(('session_failed ', 'session_rejected ')):
            self.stage = event.split(' stage=')[-1].split(' ')[0]
        super()._log(event)


class InvitedPairs(PcPairs):
    """One interactive pairing. Never open, write or expand a stored grant."""
    temporary_guest = True

    def __init__(self, data, scope):
        super().__init__(data)
        self.scope = scope
        self.selected = self._approved = None
        self.closed = False

    async def request(self, auth, address, reader):
        # All requests run on one server event loop. Only one review can be visible.
        if self.closed or self.selected is not None or self.pending:
            return False
        return await super().request(auth, address, reader)

    def decide(self, token, allow, clipboard=False, *, access=None):
        with pc_pairing.LOCK:
            entry = self._waiting(token)
            if self.closed or self.selected is not None or entry is None:
                return False
            if allow:
                self._approved = bytes.fromhex(entry[1])
                self.selected = super().lease(self._approved)
            entry[2] = bool(allow)
            return True

    def require(self, public, clipboard=False):
        if (self.closed or public != self._approved or self._approved is None
                or (clipboard and not self.scope.clipboard)):
            raise PermissionError('此设备未获本次授权')
        return self.scope

    def lease(self, public):
        with pc_pairing.LOCK:
            self.require(public)
            self.selected.check()
            return self.selected

    def finish(self):
        with pc_pairing.LOCK:
            self.closed = True
            if self.selected:
                self.selected.cancelled.set()
            for entry in self.pending.values():
                entry[2] = False


@dataclass(frozen=True)
class TemporaryFiles:
    """A file connection cannot outlive the receiver, even after its initial authorization."""
    server: object
    lease: object
    scope: str
    writable: bool

    def check(self, *, refresh=False):
        self.server.check_time()
        self.lease.check(refresh=refresh)


class SessionFiles(file_grants.FileGrants):
    def __init__(self, server, mode):
        super().__init__()
        self.server, self.mode = server, mode

    def bind(self, cert, codec):
        if not self.server.scope.files or codec not in ('files-v1', 'files-v2'):
            raise PermissionError('本次未授权文件访问')
        lease = self.server.pc_pairs.lease(cert)
        full = self.mode in ('read', 'write') and codec == 'files-v2'
        ticket = TemporaryFiles(self.server, lease, 'device' if full else 'transfer',
                                self.mode in ('transfer', 'write'))
        ticket.check(refresh=True)
        return ticket


class SelectedPairs(PcPairs):
    """One previously paired, locally selected identity. Never change the stored grant."""
    # Explicitly selected, already paired key. Ordinary guest proofs are
    # still ineligible, and lease() below rechecks the exact saved key.
    accepts_selected_visit = True

    def __init__(self, data, selected):
        super().__init__(data)
        if type(selected) is not str or len(selected) != 64:
            raise ValueError('请先选择已配对的设备')
        self.selected = super().lease(bytes.fromhex(selected))

    async def request(self, auth, address, reader):
        return False

    def lease(self, public):
        if public != self.selected.public:
            raise PermissionError('本次未选择该设备')
        self.selected.check(refresh=True)
        return self.selected


class OneSessionReceiver(ViewReceiver):
    """An explicit local grant for one host-selected peer, discarded on Stop."""
    remember_device_hints = False

    def __init__(self, data, bind, peer, *, selected, scope, file_scope='transfer', seconds=DURATION, **options):
        if not isinstance(scope, Access) or (not scope.view and scope.control):
            raise ValueError('无效的单次权限')
        if type(seconds) is not int or not 1 <= seconds <= 60 * MAX_MINUTES:
            raise ValueError('无效的临时共享时长')
        if (file_scope not in FILES or (scope.files and file_scope == 'off')
                or (not scope.files and file_scope not in ('off', 'transfer'))
                or (scope.clipboard and file_scope != 'write')):
            raise ValueError('无效的文件范围')
        super().__init__(data, bind, peer, **options)
        self.pc_pairs = InvitedPairs(data, scope) if selected is None else SelectedPairs(data, selected)
        self.scope, self.seconds = scope, seconds
        self.file_grants = SessionFiles(self, file_scope)
        self.deadline = None
        self.reason = ''
        self.rule, self.rule_info = None, ''
        self._rule_lock = threading.Lock()
        self.ended = threading.Event()
        self._wake = threading.Event()
        self._finish_lock = threading.Lock()
        self._pausable_display = None
        if scope.control:
            self.pc_input_totals = InputTotals()
            driver = self.input_factory
            self.input_factory = lambda: ObservedInput(driver(), self.pc_input_totals)

    def request_rule(self, config):
        """Keep the endpoint reserved and inactive until the narrow exception is verified."""
        if self.done or self._reservation is None or self.deadline is not None:
            raise RuntimeError('临时共享已取消')
        self.rule = TemporaryRule(config.bind, config.peer, config.seconds)
        limit = time.monotonic() + 90
        while not self.done and time.monotonic() < limit:
            finished, self.rule_info = self.rule.poll(True)
            if finished:
                self.rule = None
                raise RuntimeError(self.rule_info)
            if self.rule.enforced:
                return
            self._wake.wait(.25)
        raise RuntimeError('临时共享已取消' if self.done else '未能确认本次放行，临时共享未开始')

    def _release_rule(self):
        # The helper watches the exact socket. It must get a chance to remove
        # its own rule before the application can reuse the same port.
        with self._rule_lock:
            while self.rule is not None:
                finished, self.rule_info = self.rule.poll(False)
                if finished:
                    self.rule = None
                    break
                time.sleep(.15)

    def check_time(self):
        if self.done or (self.deadline is not None and time.monotonic() >= self.deadline):
            raise PermissionError('临时共享已结束')

    def start(self):
        # Start the clock only after any UAC / rule workflow, at listen time.
        with self._finish_lock:
            self.check_time()
            if self.deadline is not None:
                return
            selected = self.pc_pairs.selected
            if selected:
                selected.check(refresh=True)
            self.deadline = time.monotonic() + self.seconds
            super().start()
            threading.Thread(target=self._watch, daemon=True, name='Handy temporary sharing').start()

    def _watch(self):
        # Even a failed rule query must never disable the deadline.
        try:
            self._monitor()
        except (OSError, ValueError):
            self.rule_info = '临时放行状态无法核实，已停止接收。'
            self.finish('rule')
        finally:
            self.stop()

    def _monitor(self):
        while not self.done:
            left = self.deadline - time.monotonic()
            if left <= 0:
                self.finish('expired')
                break
            lease = self.pc_pairs.selected
            if lease is not None and lease.cancelled.is_set():
                self.finish('revoked')
                break
            with self._rule_lock:
                if self.rule is not None and not self.done:
                    ended, self.rule_info = self.rule.poll(True)
                    if ended or not self.rule.enforced:
                        if ended:
                            self.rule = None
                        self.finish('rule')
                        break
            self._wake.wait(min(.25, left))

    def finish(self, reason='stopped'):
        """Immediately invalidate input, approval and file leases before asynchronous stop."""
        with pc_pairing.LOCK:
            if not self.reason:
                self.reason = reason
            self.done = True
            if isinstance(self.pc_pairs, InvitedPairs):
                self.pc_pairs.finish()
            else:
                self.pc_pairs.selected.cancelled.set()
            self._wake.set()

    def _log(self, event):
        if event == 'session_closed':
            expired = self.deadline is not None and time.monotonic() >= self.deadline
            self.finish('expired' if expired else 'disconnected')
        super()._log(event)

    def _session_access(self, lease):
        self.check_time()
        return self.scope

    async def _read(self, reader):
        value = await super()._read(reader)
        self.check_time()
        if getattr(reader, '_handy_channel', '') == 'names':
            # A temporary guest never receives the saved device list or renames this host.
            raise ProtocolError('Name exchange requires regular sharing')
        return value

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        self.check_time()
        return await super()._write(writer, lock, typ, value, *args, **kwargs)

    async def _inputs(self, reader, worker, ready, last_seen, encoder=None, view=None, *, side=False):
        # A primary viewer can pause for Files or switch to a granted mouse /
        # keyboard without authorizing an independent controller or new files.
        controls = (self.scope.control and worker is not None and view is not None
                    and view.split_control is not False)
        if ((self.scope.files or controls) and not side and view is not None and view.pc_lease is self.pc_pairs.selected
                and view.claim is not None and view.claim is self._viewer and view.config['role'] == 'display'):
            self._pausable_display = reader, ready
        try:
            await super()._inputs(reader, worker, ready, last_seen, encoder, view, side=side)
        finally:
            if self._pausable_display is not None and self._pausable_display[0] is reader:
                self._pausable_display = None

    def allows(self, value, *, reader=None):
        kind = value.get('type')
        if kind == 'config' and value.get('display') is False:
            return (self._pausable_display is not None and self._pausable_display[0] is reader
                    and self._pausable_display[1].is_set() and value.get('role') == 'display'
                    and value.get('adapt') is False)
        if kind == 'pc_auth':
            if value.get('codec') == 'pair':
                return isinstance(self.pc_pairs, InvitedPairs) and self.pc_pairs.selected is None
            return (self.scope.view and value.get('codec') in ('adaptive-v3','adaptive-v4')) or (
                self.scope.clipboard and value.get('codec') == 'clipboard-v1') or (
                self.scope.control and value.get('codec') == 'input-v1') or (
                self.scope.files and value.get('codec') in ('files-v1','files-v2'))
        if kind in ('move', 'move_abs', 'key', 'button', 'wheel', 'pointer_button', 'pointer_wheel', 'text'):
            return self.scope.control
        if kind == 'get_text':
            # The first proof selects this independent channel. OfficeReceiver
            # rechecks the original display, live input and lease under the
            # clipboard lock. Never route an editor read to the legacy get.
            return (self.scope.clipboard and getattr(reader, '_handy_channel', '') == 'clipboard'
                    and value == {'type': 'get_text'})
        if kind in ('copy', 'get', 'styled', 'names'):
            return self.scope.clipboard
        if kind in ('roots', 'list', 'upload', 'download', 'finish'):
            return self.scope.files
        return super().allows(value, reader=reader)

    def stop(self):
        self.finish()
        with self._finish_lock:
            if self.ended.is_set():
                return
            try:
                super().stop()
            finally:
                try:
                    self._release_rule()
                finally:
                    self.ended.set()
