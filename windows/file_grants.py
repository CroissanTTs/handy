"""Temporary file permissions. A connection cannot inherit a later, broader grant."""
from dataclasses import dataclass
import threading
import time
import unicodedata

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from windows import diagnostics
from windows.pairing_state import read_pairing_file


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

    @property
    def label(self):
        kind, key = identity(self.cert)
        name = ''.join(ch for ch in self.name if unicodedata.category(ch)[0] != 'C').strip()[:28]
        return f'{"Handy 配对" if kind == "pc" else "安卓配对"}  ·  {key.hex()[:12].upper()}  ·  {name or "已配对设备"}'


def paired_devices(receiver):
    """Only currently paired identities that can use the file channel."""
    result = {}
    for key, record in receiver.pc_pairs.devices().items():
        if record['files']:
            cert = bytes.fromhex(key)
            result[identity(cert)] = Device(cert, record['name'])
    state = read_pairing_file(receiver.data / 'paired-state.json') or {}
    for item in state.get('root', {}).get('named_devices', []):
        try:
            cert = x509.load_pem_x509_certificate(item['cert'].encode('ascii'))
            name = diagnostics.authorized_client_name(receiver.data, cert)
        except (KeyError, AttributeError, ValueError, TypeError, PermissionError):
            continue
        result[identity(cert)] = Device(cert, name)
    return tuple(result.values())


@dataclass(frozen=True)
class Grant:
    writable: bool
    deadline: float
    lease: object
    label: str

    def valid(self, now):
        if self.lease is not None:
            try:
                self.lease.check()
            except PermissionError:
                return False
        return now < self.deadline


@dataclass(frozen=True)
class Ticket:
    grants: object
    principal: tuple
    generation: object
    scope: str
    writable: bool

    def check(self):
        if self.grants.current(self.principal) is not self.generation:
            raise PermissionError('文件权限已更改')


class FileGrants:
    """Temporary device roots extend an existing file permission. Never persisted."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._active = {}

    def allow(self, cert, *, writable, seconds, lease=None, label=''):
        key = identity(cert)
        if (type(writable) is not bool or type(seconds) is not int or not 1 <= seconds <= 3600
                or (key[0] == 'pc' and (lease is None or lease.public != cert))
                or (key[0] == 'mobile' and lease is not None)):
            raise ValueError('无效的文件权限')
        if lease is not None:
            lease.check(refresh=True)
        with self._lock:
            self._active[key] = Grant(writable, self._clock() + seconds, lease, label)

    def revoke(self, cert=None):
        with self._lock:
            if cert is None:
                self._active.clear()
            else:
                self._active.pop(identity(cert), None)

    def revoke_if_current(self, key, expected):
        """Revoke only the live grant selected in the local management window."""
        with self._lock:
            if expected is None or self.current(key) is not expected:
                return False
            del self._active[key]
            return True

    def current(self, key):
        with self._lock:
            grant = self._active.get(key)
            if grant and not grant.valid(self._clock()):
                self._active.pop(key, None)
                return None
            return grant

    def entries(self):
        with self._lock:
            now = self._clock()
            return [(key, item, max(1, int(item.deadline - now)))
                    for key in list(self._active) if (item := self.current(key))]

    def summary(self):
        return [(grant.label, grant.writable, seconds) for _, grant, seconds in self.entries()]

    def bind(self, cert, codec):
        key = identity(cert)
        grant = self.current(key)
        scope = 'device' if grant is not None and codec == 'files-v2' else 'transfer'
        return Ticket(self, key, grant, scope, grant.writable if grant is not None else True)


def authorize_device(receiver, device, *, writable, seconds=900):
    """Called by a local approval gesture, never by a network request."""
    cert = device.cert
    lease = None
    if isinstance(cert, bytes):
        lease = receiver.pc_pairs.lease(cert)
        if not lease.access.files:
            raise PermissionError('该设备尚未获得文件权限')
    else:
        diagnostics.authorized_client_name(receiver.data, cert)
    receiver.file_grants.allow(cert, writable=writable, seconds=seconds, lease=lease, label=device.label)
