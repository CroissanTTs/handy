"""Local file policy for the full Windows host. Never supplied on a wire."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from windows.file_access import guarded_open, reparse


NAME = 'file-access.json'
LIMIT = 1024 * 1024


def key(principal):
    kind, raw = principal
    return kind + ':' + hashlib.sha256(raw).hexdigest()


def host_fingerprint(data):
    with (Path(data)/'credentials'/'cert.pem').open('rb') as src:
        return x509.load_pem_x509_certificate(src.read(65536)).fingerprint(hashes.SHA256())


def binding(host, principal, pair):
    """Changing the host certificate or Android pairing invalidates saved consent."""
    return hashlib.sha256(host + key(principal).encode('ascii') + b'\0' + pair.encode('ascii')).hexdigest()


def record(anchor, writable):
    return dict(binding=anchor, mode='write' if writable else 'read', serial=uuid.uuid4().hex)


def _distinct(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError('Duplicate file policy field')
    return obj


def _valid(entry):
    return (isinstance(entry, dict) and set(entry) == {'binding', 'mode', 'serial'}
            and entry['mode'] in ('read', 'write')
            and isinstance(entry['binding'], str) and re.fullmatch('[0-9a-f]{64}', entry['binding'])
            and isinstance(entry['serial'], str) and re.fullmatch('[0-9a-f]{32}', entry['serial']))


def read(data):
    path = Path(data)/NAME
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if (not stat.S_ISREG(info.st_mode) or reparse(info) or info.st_nlink != 1 or info.st_size > LIMIT):
        raise ValueError('Invalid file policy path')
    with open(path, 'rb', opener=guarded_open) as src:
        raw = src.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('File policy too large')
    value = json.loads(raw.decode('utf8'), object_pairs_hook=_distinct)
    if (not isinstance(value, dict) or set(value) != {'version', 'devices'}
            or type(value['version']) is not int or value['version'] != 1
            or not isinstance(value['devices'], dict) or not all(
                re.fullmatch('(?:mobile|pc):[0-9a-f]{64}', name) and _valid(entry)
                for name, entry in value['devices'].items())):
        raise ValueError('Invalid file policy')
    return value['devices']


def write(data, devices):
    path = Path(data)/NAME
    content = json.dumps(dict(version=1, devices=devices), sort_keys=True).encode('ascii')
    if len(content) > LIMIT:
        raise OSError('Too many device permissions')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        pending = Path(temp)/'policy'
        with open(pending, 'xb', opener=guarded_open) as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)


def forget_pc(data, public=None, *, revoked=False):
    """Caller holds pc_pairing.LOCK. Re-pairing must not resurrect a prior consent."""
    try:
        entries = read(data)
    except (ValueError, RecursionError) as error:
        # A broken policy already denies all disk grants. Preserve it for local
        # recovery without preventing a removal. Re-enabling files must still
        # clear the previous record before it can be accepted.
        if revoked:
            return
        raise OSError('请在本机「文件访问」中检查授权记录') from error
    if public is not None:
        removed = entries.pop(key(('pc', bytes.fromhex(public))), None)
        if removed is not None:
            write(data, entries)
    elif any(name.startswith('pc:') for name in entries):
        write(data, {name: item for name, item in entries.items() if not name.startswith('pc:')})
