"""Host-selected file access. Each file connection holds one immutable generation."""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
import threading
import time
import unicodedata
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from windows import file_permissions as policy, pc_pairing
from windows.pairing_state import enabled, read_pairing_file


def identity(cert):
    if isinstance(cert, bytes) and len(cert) == 32:
        return 'pc', cert
    if isinstance(cert, x509.Certificate):
        return 'mobile', cert.fingerprint(hashes.SHA256())
    raise PermissionError('无效的设备身份')


@dataclass(frozen=True)
class Device:
    cert: object
    name: str
    anchor: str = ''
    lease: object = field(default=None, compare=False)

    @property
    def files(self):
        return self.lease is None or self.lease.access.files

    @property
    def label(self):
        kind, key = identity(self.cert)
        name = ''.join(ch for ch in self.name if unicodedata.category(ch)[0] != 'C').strip()[:28]
        return f'{"Handy 配对" if kind == "pc" else "安卓配对"}  ·  {key.hex()[:12].upper()}  ·  {name or "已配对设备"}'


def _device(receiver, cert):
    # Re-read on every decision. Never reuse a UI snapshot as proof of pairing.
    devices = _devices(receiver, wanted={policy.key(identity(cert))})
    if len(devices) != 1 or devices[0].cert != cert:
        raise PermissionError('配对或文件传输权限已变更')
    return devices[0]


def _devices(receiver, *, wanted=None, include_disabled=False):
    """One fresh snapshot per policy check, with no cache across connections."""
    result = []
    host = None

    def anchor(key, pair):
        nonlocal host
        if host is None:
            host = policy.host_fingerprint(receiver.data)
        return policy.binding(host, key, pair)

    if wanted is None or any(k.startswith('pc:') for k in wanted):
        with pc_pairing.LOCK:
            for public, record in receiver.pc_pairs.devices().items():
                cert = bytes.fromhex(public)
                key = identity(cert)
                if wanted is not None and policy.key(key) not in wanted:
                    continue
                if record['files'] or include_disabled:
                    lease = receiver.pc_pairs.lease(cert)
                    if lease.access.files or include_disabled:
                        result.append(Device(cert, record['name'], anchor(key, ''), lease))

    if wanted is not None and not any(k.startswith('mobile:') for k in wanted):
        return tuple(result)
    state = read_pairing_file(Path(receiver.data)/'paired-state.json') or {}
    groups = {}
    for item in state.get('root', {}).get('named_devices', []):
        try:
            cert = x509.load_pem_x509_certificate(item['cert'].encode('ascii'))
        except (KeyError, AttributeError, ValueError, TypeError):
            continue
        key = identity(cert)
        if wanted is None or policy.key(key) in wanted:
            groups.setdefault(key, (cert, []))[1].append(item)

    for key, (cert, matches) in groups.items():
        # Match the TLS identity check: one disabled duplicate forbids the key.
        if not all(enabled(item) for item in matches):
            continue
        name = matches[-1].get('name')
        token = ''
        if len(matches) == 1:
            try:
                pair = uuid.UUID(matches[0]['uuid'])
            except (ValueError, KeyError, TypeError, AttributeError):
                pair = None
            if pair and pair.int:
                token = anchor(key, pair.hex)
        # Legacy or ambiguous pairings can only receive a timed grant.
        result.append(Device(cert, name[:160] if isinstance(name, str) else '', token))
    return tuple(result)


def enable_file_channel(receiver, device):
    """Only on an explicit local click. No disk grant, control or clipboard change."""
    with pc_pairing.LOCK:
        if device.lease is None or device.files or device.lease.public != device.cert:
            raise PermissionError('请重新选择设备')
        if device.lease.pairs.path != receiver.pc_pairs.path:
            raise PermissionError('配对已变更')
        device.lease.check(refresh=True)
        previous = device.lease.access
        receiver.pc_pairs.update_access(device.cert.hex(), replace(previous, files=True), expected=previous)
        return _device(receiver, device.cert)


def paired_devices(receiver, *, include_disabled=False):
    """Include PC pairs without file transfer only for the local setup screen."""
    return _devices(receiver, include_disabled=include_disabled)


@dataclass(frozen=True)
class Grant:
    writable: bool
    deadline: float | None
    lease: object
    label: str
    serial: str = ''
    anchor: str = ''

    def valid(self, now):
        if self.lease is not None:
            try:
                self.lease.check()
            except PermissionError:
                return False
        return self.deadline is None or now < self.deadline


@dataclass(frozen=True)
class Ticket:
    grants: object
    principal: tuple
    generation: object
    scope: str
    writable: bool

    def check(self, *, refresh=False):
        if self.grants.current(self.principal, refresh=refresh) is not self.generation:
            raise PermissionError('文件权限已更改')


class FileGrants:
    """No persistence for a standalone, test, or one-session receiver."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._active = {}
        self.reviewing = threading.Event()

    def allow(self, cert, *, writable, seconds, lease=None, label='', anchor=''):
        key = identity(cert)
        if (type(writable) is not bool or type(seconds) is not int or not 1 <= seconds <= 3600
                or (key[0] == 'pc' and (lease is None or lease.public != cert))
                or (key[0] == 'mobile' and lease is not None)):
            raise ValueError('无效的文件权限')
        if lease is not None:
            lease.check(refresh=True)
        with self._lock:
            self._replace(key, Grant(writable, self._clock() + seconds, lease, label, anchor=anchor))

    def _replace(self, key, grant):
        if grant is None:
            self._active.pop(key, None)
        else:
            self._active[key] = grant

    def revoke(self, cert=None):
        with self._lock:
            if cert is None:
                self._active.clear()
            else:
                self._replace(identity(cert), None)

    def disconnect(self):
        """Retire every in-memory ticket, independently of saved decisions."""
        with self._lock:
            self._active.clear()

    def revoke_if_current(self, key, expected):
        with self._lock:
            if expected is None or self.current(key, refresh=True) is not expected:
                return False
            self._replace(key, None)
            return True

    def current(self, key, *, refresh=False):
        with self._lock:
            grant = self._active.get(key)
            if grant and not grant.valid(self._clock()):
                self._active.pop(key, None)
                return None
            return grant

    def entries(self):
        with self._lock:
            now = self._clock()
            return [(key, item, None if item.deadline is None else max(1, int(item.deadline - now)))
                    for key in list(self._active) if (item := self.current(key))]

    def summary(self):
        return [(grant.label, grant.writable, seconds) for _, grant, seconds in self.entries()]

    def pending_revoke(self):
        return False

    def bind(self, cert, codec):
        key = identity(cert)
        with self._lock:
            grant = self.current(key, refresh=True)
            scope = 'device' if grant is not None and codec == 'files-v2' else 'transfer'
            return Ticket(self, key, grant, scope, grant.writable if grant is not None else True)


class RememberedGrants(FileGrants):
    """Installed solely by HostRuntime. The private file never grants a pairing."""
    def __init__(self, data):
        super().__init__()
        # Coordinate writes with all PcPairs instances (including the settings UI).
        self._lock = pc_pairing.LOCK
        self.data = Path(data)
        self.pc_pairs = pc_pairing.PcPairs(data)
        self._retry = False
        self.unavailable = False

    @contextmanager
    def first_pair(self, public, *, writable):
        """Stage host-bound disk access before publishing a new trusted identity."""
        with self._lock:
            if self._retry or self.unavailable:
                raise PermissionError('请先核对本机的文件授权记录')
            principal = identity(public)
            entries = policy.read(self.data)
            name = policy.key(principal)
            if name in entries:
                raise PermissionError('旧的文件授权仍存在，请先核对或收回')
            anchor = policy.binding(policy.host_fingerprint(self.data), principal, '')
            policy.write(self.data, {**entries, name: policy.record(anchor, writable)})
            try:
                yield
            except BaseException:
                # The public key is still unpaired. Do not leave an orphaned rule.
                policy.write(self.data, entries)
                raise

    def _sync(self):
        # Timed scopes also belong to one pairing. Replacing a
        # saved pairing must retire these tickets even if its key is reused.
        timed = {k: g for k, g in self._active.items() if not g.serial}
        restored = {}
        try:
            saved = {} if self._retry else policy.read(self.data)
            if saved or timed:
                wanted = set(saved) | {policy.key(k) for k in timed}
                for device in _devices(self, wanted=wanted):
                    key = identity(device.cert)
                    if key in timed and timed[key].anchor == device.anchor:
                        restored[key] = timed[key]
                    value = saved.get(policy.key(key))
                    if not device.anchor or not value or value['binding'] != device.anchor:
                        continue
                    old = self._active.get(key)
                    writable = value['mode'] == 'write'
                    if (old and old.serial == value['serial'] and old.writable == writable
                            and old.valid(self._clock())):
                        restored[key] = old
                    else:
                        restored[key] = Grant(writable, None, device.lease, device.label, value['serial'])
            self.unavailable = False
        except (OSError, ValueError, AttributeError, RecursionError, TypeError, KeyError):
            # An incomplete or unreadable policy must never become a broader grant.
            restored.clear()
            self.unavailable = True
        self._active = restored

    def current(self, key, *, refresh=False):
        with self._lock:
            if refresh:
                self._sync()
            return super().current(key)

    def entries(self):
        with self._lock:
            self._sync()
            return super().entries()

    def remember(self, device, writable):
        if type(writable) is not bool or not device.anchor:
            raise ValueError('当前配对缺少唯一标识，请使用限时授权或重新配对')
        with self._lock:
            if self._retry:
                raise PermissionError('请先重试收回授权')
            current = _device(self, device.cert)
            if device.lease:
                device.lease.check(refresh=True)
            if not current.anchor or device != current:
                raise PermissionError('配对已变更')
            key = identity(device.cert)
            items = policy.read(self.data)
            value = policy.record(device.anchor, writable)
            items[policy.key(key)] = value
            policy.write(self.data, items)
            self._active[key] = Grant(writable, None, current.lease, device.label, value['serial'])

    def _save_revoke(self, key):
        try:
            if key is None:
                if (self.data/policy.NAME).exists() or self._retry or self.unavailable:
                    policy.write(self.data, {})
                self._retry = self.unavailable = False
            else:
                saved = policy.read(self.data)
                if saved.pop(policy.key(key), None) is not None:
                    policy.write(self.data, saved)
        except (OSError, ValueError, RecursionError) as error:
            self._retry = True
            self._active.clear()
            raise OSError('磁盘授权未能写入，本次已暂停，请重试收回') from error

    def _replace(self, key, grant):
        # Switching to a timed grant must not silently reinstate a permanent one later.
        self._save_revoke(key)
        super()._replace(key, grant)

    def pending_revoke(self):
        with self._lock:
            return self._retry

    def revoke(self, cert=None):
        with self._lock:
            if cert is None:
                self._save_revoke(None)
            super().revoke(cert)


def authorize_device(receiver, device, *, writable, seconds=900):
    """Only the local host UI selects the identity, mode, and duration."""
    with pc_pairing.LOCK:
        if seconds is None:
            receiver.file_grants.remember(device, writable)
            return
        cert = device.cert
        lease = None
        if isinstance(cert, bytes):
            if device.lease:
                device.lease.check(refresh=True)
            lease = receiver.pc_pairs.file_limit(cert)
        elif _device(receiver, cert) != device:
            raise PermissionError('配对已变更')
        receiver.file_grants.allow(cert, writable=writable, seconds=seconds, lease=lease,
                                   label=device.label, anchor=device.anchor)
