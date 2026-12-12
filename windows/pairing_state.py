"""Repair duplicate X.509 identities without resetting devices or enabling revoked keys."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import serialization


def read_pairing_file(path):
    path = Path(path)
    if not path.exists():
        return None
    with path.open('rb') as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('设备授权文件过大，未更改')
    value = json.loads(raw)
    if not isinstance(value, dict) or not isinstance(value.get('root', {}), dict):
        raise ValueError('设备授权文件格式无效，未更改')
    devices = value.get('root', {}).get('named_devices', [])
    if not isinstance(devices, list) or any(not isinstance(item, dict) for item in devices):
        raise ValueError('设备授权列表格式无效，未更改')
    return value


def enabled(item):
    return item.get('enabled', True) in (True, 'true', 1, '1')


def duplicate_groups(state):
    groups = {}
    for index, item in enumerate(state.get('root', {}).get('named_devices', [])):
        try:
            certificate = x509.load_pem_x509_certificate(item['cert'].encode('ascii'))
            identity = hashlib.sha256(certificate.public_bytes(serialization.Encoding.DER)).digest()
        except (ValueError, KeyError, AttributeError, UnicodeError):
            continue
        groups.setdefault(identity, []).append((index, item))
    return [group for group in groups.values() if len(group) > 1]


def backup_pairing_file(path):
    path = Path(path)
    backup = path.with_name('paired-state.backup-' + uuid.uuid4().hex + '.json')
    shutil.copy2(path, backup)
    return backup


def repair_pairing_file(path):
    """Call only after proving the receiver is stopped, before starting it."""
    path = Path(path)
    state = read_pairing_file(path)
    if state is None:
        return 0
    remove = set()
    for group in duplicate_groups(state):
        denied = [entry for entry in group if not enabled(entry[1])]
        keep_index = (denied or group)[-1][0]
        remove.update(index for index, _ in group if index != keep_index)
    if not remove:
        return 0
    state['root']['named_devices'] = [item for index, item in enumerate(state['root']['named_devices']) if index not in remove]
    backup_pairing_file(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return len(remove)


def duplicate_client_ids(state, clients):
    """Only remove old enabled entries when the distinct keeper is still present."""
    devices = state.get('root', {}).get('named_devices', [])
    all_ids = [item.get('uuid') for item in devices]
    if not all(isinstance(value, str) for value in all_ids) or len(all_ids) != len(set(all_ids)):
        return []
    current = {item.get('uuid'): item for item in clients}
    result = []
    for group in duplicate_groups(state):
        if not all(enabled(item) and item.get('uuid') in current and enabled(current[item['uuid']]) for _, item in group):
            continue
        ids = [item.get('uuid') for _, item in group]
        try:
            for value in ids:
                uuid.UUID(value)
        except (ValueError, TypeError, AttributeError):
            continue
        result.extend(ids[:-1])
    return result
