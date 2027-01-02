"""Windows peer identities. Pairing and each data channel sign distinct TLS challenges."""
import asyncio
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
import unicodedata
import uuid
import weakref

from windows import device_names
from windows.file_permissions import forget_pc

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

LOCK = threading.RLock()
DESKTOP_RELEASE = 'desktop-release-v1'
DESKTOP_STATUS_ALPN = 'handy-desktop-status-v1'
DESKTOP_STATUS = 'desktop-status-v1'
DESKTOP_OWNER = 'desktop-owner-v1'
DESKTOP_QUERIES = (DESKTOP_STATUS, DESKTOP_OWNER)
CLIPBOARD_SYNC = 'clipboard-sync-v1'
MICROPHONE = 'mic-opus-v1'
_SESSION_CHANNELS = ('input-v1', CLIPBOARD_SYNC, MICROPHONE, DESKTOP_RELEASE, DESKTOP_OWNER)
CHANNELS = ('pair', 'adaptive-v3', 'adaptive-v4', 'input-v1', 'files-v1', 'files-v2', 'clipboard-v1', 'device-name-v1',
            CLIPBOARD_SYNC, MICROPHONE, DESKTOP_RELEASE, *DESKTOP_QUERIES)
PC_SPLIT_ALPN = 'handy-pc-v4'
PC_TILES_ALPN = 'handy-pc-tiles-v1'
WINDOWS_NAME_PREFIX = 'Handy Windows - '
WINDOWS_GUEST = 'Handy Windows Guest'
# The slash is outside the ordinary LRPC1 name alphabet, including on older
# receivers. This signed marker can never resume a regular grant on reconnect.
ANDROID_SELECTED_VISIT = 'Handy Android/Selected-v1'
APPLE_SELECTED_VISIT = 'Handy Apple/Selected-v1'
SELECTED_VISIT_NAMES = (ANDROID_SELECTED_VISIT, APPLE_SELECTED_VISIT)
_SELECTED_CHANNELS = frozenset(('adaptive-v3', 'adaptive-v4', 'input-v1', 'files-v2'))
_GUEST_NAMES = frozenset((WINDOWS_GUEST, 'Handy Apple Guest', 'Handy Android Guest'))
_SCOPED = 'restricted-v1:'
_LEASES = weakref.WeakSet()
VISIT_SECONDS = 15 * 60


def desktop_owner_name(value):
    """One alert only. Filter on both sides, before disclosure and before display."""
    if not isinstance(value, str):
        return ''
    try:
        name = device_names.normalize(value.removeprefix(WINDOWS_NAME_PREFIX))
    except ValueError:
        return ''
    text = unicodedata.normalize('NFKC', name)
    if (text in _GUEST_NAMES or text in ('Handy', 'Handy Apple', 'Handy Android', 'Handy Android v2',
                                         'Handy Windows', 'Handy Windows -')
            or any(c in text for c in '.:/\\@「」<>。') or text.isdecimal()):
        return ''
    return name


def accepts_temporary(name):
    # Only describes reply compatibility. The owner must approve a verified key.
    windows = name.startswith(WINDOWS_NAME_PREFIX) and bool(name[len(WINDOWS_NAME_PREFIX):].strip())
    return windows or name in _GUEST_NAMES or name in ('Handy Apple', 'Handy Android v2')


@dataclass(frozen=True)
class Access:
    """Permissions granted on the host, independent of the client's selected UI."""
    view: bool = True
    control: bool = False
    files: bool = False
    clipboard: bool = False

    def __post_init__(self):
        if not all(type(flag) is bool for flag in vars(self).values()):
            raise ValueError('无效的设备权限')
        if not (self.view or self.control or self.files):
            raise ValueError('请至少选择一项权限')
        if self.clipboard and not (self.view and self.control and self.files):
            raise ValueError('剪贴板可传送文件，需要同时允许桌面、键鼠和文件传输')

    def summary(self):
        return '、'.join(name for name, flag in (
            ('画面', self.view), ('键鼠', self.control), ('文件', self.files),
            ('剪贴板', self.clipboard)) if flag)


class _Lease:
    """Invalidate a running channel on edits, including a fast revoke and re-pair."""
    def __init__(self, pairs, public):
        self.pairs, self.public = pairs, public
        self.access = pairs.require(public)
        self.cancelled = threading.Event()

    def check(self, *, refresh=False):
        if self.cancelled.is_set() or (refresh and self.pairs.require(self.public) != self.access):
            raise PermissionError('电脑权限已更改')


class _FileLimit:
    """Only the timed file rule survives edits to unrelated desktop rights.

    A live file connection still holds a normal _Lease and must reconnect.
    """
    def __init__(self, pairs, public):
        self.pairs, self.public = pairs, public
        self.cancelled = threading.Event()

    def check(self, *, refresh=False):
        if self.cancelled.is_set() or (refresh and not self.pairs.require(self.public).files):
            raise PermissionError('文件权限已更改')


class _VisitEnd(threading.Event):
    """The input thread must see expiry even while the host loop is busy."""
    def __init__(self):
        super().__init__()
        self.deadline = time.monotonic() + VISIT_SECONDS

    def is_set(self):
        return super().is_set() or time.monotonic() >= self.deadline


class TemporaryDesktop:
    """One reviewed primary desktop and its bound input. Never a saved pairing."""
    def __init__(self, pairs, public, access):
        if not access.view or access.files or access.clipboard:
            raise ValueError('本次只可授权查看或控制主桌面')
        self.pairs, self.public, self.access = pairs, public, access
        self.cancelled = _VisitEnd()
        self.deadline = self.cancelled.deadline
        self.claimed = False

    def check(self, *, refresh=False):
        if self.cancelled.is_set():
            raise PermissionError('本次临时连接已结束')


def _distinct(items):
    values = dict(items)
    if len(values) != len(items):
        raise ValueError('设备记录中有重复字段')
    return values


def read_map(path):
    try:
        result = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_distinct)
    except FileNotFoundError:
        return {}
    if not isinstance(result, dict):
        raise ValueError('设备记录损坏，请检查 ' + path.name)
    return result


def write_map(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(json.dumps(value, ensure_ascii=False).encode('utf-8'))
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def identity(data, *, create=True):
    path = Path(data) / 'credentials' / 'pc-client.key'
    with LOCK:
        if create and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            key = Ed25519PrivateKey.generate()
            with path.open('xb') as stream:
                stream.write(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                               serialization.NoEncryption()))
        return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def challenge(host, nonce, codec, name, *, session=None, allow_selected=False):
    selected = allow_selected and name in SELECTED_VISIT_NAMES and codec in _SELECTED_CHANNELS
    if (not re.fullmatch('[0-9a-f]{64}', host) or not re.fullmatch('[A-Za-z0-9_-]{43}', nonce)
            or codec not in CHANNELS or (not selected and not re.fullmatch(r'[\w. -]{1,63}', name)) or not name.strip()):
        raise ValueError('无效的电脑身份')
    fields = ['LRPC1', host, nonce, codec, name]
    if codec in _SESSION_CHANNELS:
        if (not isinstance(session, str) or not re.fullmatch('[A-Za-z0-9_-]{43}', session)
                or codec in (DESKTOP_OWNER, CLIPBOARD_SYNC, MICROPHONE) and session == nonce
                or codec == MICROPHONE and name in _GUEST_NAMES):
            raise ValueError('缺少有效的画面连接标识')
        fields.append(session)
    elif session is not None:
        raise ValueError('当前信道不接受画面连接标识')
    return '\n'.join(fields).encode()


def public_id(key):
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def windows_name():
    return re.sub(r'[^\w. -]', '_', socket.gethostname())[:63].strip() or 'Windows'


def proof(key, host, nonce, codec, *, session=None, name=None):
    if name is None:
        name = windows_name()
    signature = key.sign(challenge(host, nonce, codec, name, session=session))
    result = dict(type='pc_auth', key=public_id(key), signature=signature.hex(), name=name, codec=codec)
    if session is not None:
        result['session'] = session
    return result


def verify(auth, host, nonce, *, allow_selected=False):
    fields = {'type', 'key', 'name', 'signature', 'codec'}
    if auth.get('codec') in _SESSION_CHANNELS:
        fields.add('session')
    if (set(auth) != fields or auth['type'] != 'pc_auth'
            or not re.fullmatch('[0-9a-f]{64}', auth['key']) or not re.fullmatch('[0-9a-f]{128}', auth['signature'])):
        raise ValueError('无效的电脑签名')
    public = bytes.fromhex(auth['key'])
    Ed25519PublicKey.from_public_bytes(public).verify(
        bytes.fromhex(auth['signature']), challenge(host, nonce, auth['codec'], auth['name'],
                                                  session=auth.get('session'), allow_selected=allow_selected))
    return public


def check_code(auth):
    digest = hashlib.sha256(bytes.fromhex(auth['signature'])).hexdigest().upper()
    return digest[:4] + ' ' + digest[4:8] + ' ' + digest[8:12]


@dataclass
class _Review:
    reader: asyncio.StreamReader
    opened: bool = False
    previous: _Lease | None = None
    checked_files: bool = False
    files: object = None


class PcPairs:
    temporary_guest = False

    def __init__(self, data):
        self.path = Path(data) / 'pc-authorized.json'
        self.pending = {}
        self._reviews = {}
        self._visit = None

    def visit(self):
        with LOCK:
            if self._visit and self._visit.cancelled.is_set():
                self._visit = None
            return self._visit

    def has_visit(self):
        """Read-only occupancy checks must not retire or extend even a stale visit."""
        with LOCK:
            return self._visit is not None and not self._visit.cancelled.is_set()

    def end_visit(self, expected=None):
        with LOCK:
            if self._visit and (expected is None or expected is self._visit):
                self._visit.cancelled.set()
                self._visit = None

    def channel_lease(self, public, name, codec):
        """Resolve only a verified proof. A late visitor never inherits saved rights."""
        with LOCK:
            if self.requires_invitation(name):
                visit = self.visit()
                if (visit is None or visit.public != public or
                        codec not in ('adaptive-v3', 'adaptive-v4', 'input-v1')):
                    raise PermissionError('此设备未获本次授权')
                return visit
            return self.lease(public)

    def requires_invitation(self, name):
        # A signed label may rule out a permanent grant. It can never grant access.
        return not self.temporary_guest and name in _GUEST_NAMES

    async def request(self, auth, address, reader):
        if self.requires_invitation(auth['name']):
            return False
        token = 'pc-' + uuid.uuid4().hex
        item = dict(id=token, name=auth['name'], address=address, check=check_code(auth),
                    expires=time.time() + 90)
        with LOCK:
            if self.visit() or len(self.pending) >= 6 or any(p[1] == auth['key'] for p in self.pending.values()):
                return False
            entry = [item, auth['key'], None]
            self.pending[token] = entry
            self._reviews[token] = _Review(reader)
        try:
            while self.waiting(token):
                await asyncio.sleep(.1)
            return entry[2] if isinstance(entry[2], TemporaryDesktop) else entry[2] is True
        finally:
            with LOCK:
                self.pending.pop(token, None)
                self._reviews.pop(token, None)

    def pairing_result(self, name, accepted):
        """Called only for a verified pair proof. Legacy Android rejects extra fields."""
        if self.requires_invitation(name):
            return dict(type='denied', reason='temporary_required')
        if not accepted:
            return dict(type='denied')
        if isinstance(accepted, TemporaryDesktop):
            return dict(type='paired', temporary=True) if self.visit() is accepted else dict(type='denied')
        if self.temporary_guest and accepts_temporary(name):
            return dict(type='paired', temporary=True)
        return dict(type='paired')

    def reviews(self):
        with LOCK:
            return [dict(entry[0]) for token, entry in self.pending.items() if self._waiting(token)]

    def waiting(self, token):
        with LOCK:
            return self._waiting(token) is not None

    def _waiting(self, token):
        entry = self.pending.get(token)
        review = self._reviews.get(token)
        if review and (review.reader.at_eof() or review.reader.exception() is not None):
            return None
        if entry and entry[2] is None and time.time() < entry[0]['expires']:
            return entry

    def review_access(self, token):
        """Snapshot a local approval, only after signature verification. None means new."""
        if self.temporary_guest:
            raise PermissionError('请在临时共享中核对访客请求')
        with LOCK:
            entry = self._waiting(token)
            review = self._reviews.get(token)
            if not entry or not review:
                raise PermissionError('连接请求已结束')
            if not review.opened:
                key, records = entry[1], read_map(self.path)
                known = key in records or _SCOPED + key in records
                review.previous = self.lease(bytes.fromhex(key)) if known else None
                review.opened = True
            if review.previous is not None:
                review.previous.check(refresh=True)
                return review.previous.access

    def review_files(self, token, book):
        """Display the actual saved or timed limit. Never issue or extend a grant."""
        with LOCK:
            previous = self.review_access(token)
            if not previous or not previous.files:
                return None
            review = self._reviews[token]
            grant = book.current(('pc', review.previous.public), refresh=True)
            if review.checked_files and review.files is not grant:
                raise PermissionError('文件授权已更改')
            review.checked_files, review.files = True, grant
            return grant

    @staticmethod
    def _review_matches(previous, key, records, access):
        if not isinstance(access, Access):
            return False
        if previous is None:
            return key not in records and _SCOPED + key not in records
        try:
            previous.check(refresh=True)
        except PermissionError:
            return False
        return all(not enabled or getattr(previous.access, flag) for flag, enabled in vars(access).items())

    def _invalidate(self, key=None, *, preserve_files=False):
        # Called under LOCK. A local management window can use another PcPairs
        # instance that points at the same authorization file.
        for lease in list(_LEASES):
            if preserve_files and isinstance(lease, _FileLimit):
                continue
            if lease.pairs.path == self.path and (key is None or lease.public.hex() == key):
                lease.cancelled.set()

    def _store(self, records, key, name, access, *, preserve_files=False, file_grants=None, file_mode='write'):
        if not isinstance(access, Access):
            raise ValueError('无效的设备权限')
        # Old releases grant input and files to every bare key. Never put a
        # restricted record under that key, even during an in-place downgrade.
        records.pop(key, None)
        records.pop(_SCOPED + key, None)
        if access.view and access.control and access.files:
            records[key] = dict(name=name, clipboard=access.clipboard)
        else:
            records[_SCOPED + key] = dict(name=name, **vars(access))
        if (file_grants is not None and file_mode != 'transfer'
                and access.view and access.control and access.files):
            # Only a locally reviewed first approval on the full receiver.
            if file_grants.pc_pairs.path != self.path:
                raise PermissionError('授权记录已变更')
            with file_grants.first_pair(bytes.fromhex(key), writable=file_mode == 'write'):
                write_map(self.path, records)
        else:
            if access.files and not preserve_files:
                # Never let a new pairing reuse a disk grant for the same public key.
                forget_pc(self.path.parent, key)
            write_map(self.path, records)
        self._invalidate(key, preserve_files=preserve_files and access.files)
        if not access.files:
            forget_pc(self.path.parent, key, revoked=True)

    @staticmethod
    def _read(records, key):
        if type(key) is not str or not re.fullmatch('[0-9a-f]{64}', key):
            raise PermissionError('无效的设备标识')
        restricted = _SCOPED + key in records
        entry = records.get(_SCOPED + key if restricted else key)
        if not isinstance(entry, dict) or type(entry.get('name')) is not str or not entry['name']:
            raise PermissionError('电脑尚未授权')
        try:
            if restricted:
                if set(entry) != {'name', 'view', 'control', 'files', 'clipboard'}:
                    raise ValueError()
                access = Access(entry['view'], entry['control'], entry['files'], entry['clipboard'])
            else:
                if set(entry) - {'name', 'clipboard'}:
                    raise ValueError()
                access = Access(control=True, files=True, clipboard=entry.get('clipboard', False))
        except ValueError as error:
            raise PermissionError('无效的设备授权记录') from error
        return entry['name'], access

    def decide(self, token, allow, clipboard=False, *, access=None, temporary=False, file_grants=None,
               file_mode='write'):
        with LOCK:
            entry = self._waiting(token)
            if not entry:
                return False
            if allow:
                records = read_map(self.path)
                review = self._reviews.get(token)
                reviewed = review is not None and review.opened
                if (self.visit() or (file_grants is not None and not reviewed)
                        or file_mode not in ('write', 'read', 'transfer') or
                        (reviewed and not self._review_matches(review.previous, entry[1], records, access))):
                    entry[2] = False
                    return False
                if reviewed and review.checked_files and (file_grants is None or file_grants.current(
                        ('pc', review.previous.public), refresh=True) is not review.files):
                    entry[2] = False
                    return False
                if temporary:
                    if (not reviewed or review.previous is not None or not accepts_temporary(entry[0]['name'])
                            or not access.view or access.files or access.clipboard or not self._waiting(token)):
                        entry[2] = False
                        return False
                    self._visit = TemporaryDesktop(self, bytes.fromhex(entry[1]), access)
                    _LEASES.add(self._visit)
                    entry[2] = self._visit
                    for other in self.pending.values():
                        if other[2] is None:
                            other[2] = False
                    return True
                if access is None:
                    # Explicit legacy approval API used by the test-pattern host.
                    access = Access(control=True, files=True, clipboard=clipboard)
                if not self._waiting(token):
                    return False
                previous = review.previous.access if reviewed and review.previous else None
                if previous != access:
                    try:
                        self._store(records, entry[1], entry[0]['name'], access,
                                    preserve_files=bool(previous and previous.files and access.files),
                                    file_grants=file_grants if reviewed and previous is None else None,
                                    file_mode=file_mode)
                    except (OSError, ValueError, RecursionError):
                        entry[2] = False
                        raise
            entry[2] = bool(allow)
            return True

    def require(self, public, clipboard=False):
        with LOCK:
            _, access = self._read(read_map(self.path), public.hex())
        if clipboard and not access.clipboard:
            raise PermissionError('电脑尚未授权')
        return access

    def saved_name(self, public):
        with LOCK:
            return self._read(read_map(self.path), public.hex())[0]

    def lease(self, public):
        with LOCK:
            lease = _Lease(self, public)
            _LEASES.add(lease)
            return lease

    def file_limit(self, public):
        with LOCK:
            if not self.lease(public).access.files:
                raise PermissionError('该设备尚未获得文件权限')
            limit = _FileLimit(self, public)
            _LEASES.add(limit)
            return limit

    def update_access(self, key, access, *, expected=None):
        with LOCK:
            records = read_map(self.path)
            name, previous = self._read(records, key)
            if expected is not None and previous != expected:
                raise ValueError('设备权限已经改变，请刷新后重试')
            if previous != access:
                self._store(records, key, name, access, preserve_files=previous.files and access.files)

    def revoke(self):
        with LOCK:
            for entry in self.pending.values():
                entry[2] = False
            write_map(self.path, {})
            self._invalidate()
            forget_pc(self.path.parent, revoked=True)
            from windows.device_directory import forget_group
            forget_group(self.path.parent, 'pc')

    def devices(self):
        with LOCK:
            records = read_map(self.path)
            result = {}
            for index in records:
                key = index.removeprefix(_SCOPED)
                name, access = self._read(records, key)
                result[key] = dict(name=name, **vars(access))
            return result

    def remove(self, public):
        with LOCK:
            records = read_map(self.path)
            records.pop(public, None)
            records.pop(_SCOPED + public, None)
            write_map(self.path, records)
            self._invalidate(public)
            forget_pc(self.path.parent, public, revoked=True)
            from windows.device_directory import forget
            forget(self.path.parent, 'pc:' + public)
