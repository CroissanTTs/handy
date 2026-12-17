"""Authoritative Handy name for this device and a bounded display-only cache.

Names have no effect on pairing, certificate checks, addresses or grants. Only
explicit edits generate timestamps. A local revision guards concurrent UI edits.
"""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import stat
import threading
import unicodedata

from windows.file_access import reparse


ALPN = 'handy-name-v1'
CODEC = 'device-name-v1'
FILE = 'device-names.sqlite3'
MAX_VERSION = 2**31 - 1
_PEER = re.compile(r'(host|pc|mobile):[0-9a-f]{64}')
_LOCK = threading.RLock()


@dataclass(frozen=True)
class Profile:
    name: str
    revision: int
    writable: bool = True
    status: str = 'ok'


def normalize(value):
    if (not isinstance(value, str) or len(value) > 256 or
            any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in value)):
        raise ValueError('设备名称不能包含换行、控制符或隐藏的格式字符')
    clean = unicodedata.normalize('NFC', value.strip())
    if not 1 <= len(clean) <= 32 or not any(unicodedata.category(c)[0] in 'LNPS' for c in clean):
        raise ValueError('请填写 1 至 32 个字符的设备名称')
    return clean


def _wire_name(value, *, optional=False):
    if optional and value == '':
        return ''
    if normalize(value) != value:
        raise ValueError('设备名称格式无效')
    return value


def _version(value):
    if type(value) is not int or not 0 <= value <= MAX_VERSION:
        raise ValueError('设备名称版本无效')
    return value


def _peer(key):
    if not isinstance(key, str) or not _PEER.fullmatch(key):
        raise ValueError('未知的配对身份')


def _exists(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or reparse(info) or info.st_nlink != 1:
        raise OSError('请检查设备名称存储文件')
    return True


@contextmanager
def _store(data, *, write=False):
    path = Path(data) / FILE
    if not _exists(path):
        if not write:
            yield None
            return
        path.parent.mkdir(exist_ok=True, parents=True)
    try:
        with closing(sqlite3.connect(path, timeout=.35)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            if write:
                # Both Windows editions share the profile. Serialize writes
                # across processes as well as requests from different phones.
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS names('
                           'identity TEXT UNIQUE NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL)')
                from windows.device_directory import schema
                schema(db)
            else:
                db.execute('PRAGMA query_only=ON')
            yield db
            if write:
                db.commit()
    except sqlite3.Error as exc:
        raise OSError('暂时无法访问设备名称，请稍后重试') from exc


def _get(db, identity):
    if db is not None:
        row = db.execute('SELECT name, version FROM names WHERE identity=?', (identity,)).fetchone()
        if row is not None:
            return Profile(_wire_name(row[0], optional=True), _version(row[1]))
    return Profile('', 0)


def local(data):
    with _LOCK, _store(data) as db:
        return _get(db, 'local')


def label(data, key):
    try:
        if key != 'local':
            _peer(key)
        with _LOCK, _store(data) as db:
            return _get(db, key).name
    except (ValueError, OSError):
        return ''


def rename_local(data, name, revision):
    name = normalize(name)
    _version(revision)
    with _LOCK, _store(data, write=True) as db:
        before = _get(db, 'local')
        if revision != before.revision:
            return Profile(before.name, before.revision, status='conflict')
        if before.name == name:
            return before
        from windows.device_directory import mark_edit
        return mark_edit(db, 'local', name)


def labels(data, keys):
    """Read one consistent snapshot for the whole list, including missing names."""
    result = dict.fromkeys(keys, '')
    try:
        with _LOCK, _store(data) as db:
            if db is not None:
                for key, value in db.execute('SELECT identity, name FROM names'):
                    if key in result and (key == 'local' or _PEER.fullmatch(key)):
                        result[key] = _wire_name(value)
    except (ValueError, OSError):
        return dict.fromkeys(result, '')
    return result


def rename_peer(data, key, name):
    """An offline edit for a direct pairing. Never initiates network traffic."""
    from windows.device_directory import rename
    _peer(key)
    return rename(data, key, normalize(name))
