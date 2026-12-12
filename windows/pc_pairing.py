"""Windows peer identities. Pairing and each data channel sign distinct TLS challenges."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

LOCK = threading.RLock()
CHANNELS = ('pair', 'adaptive-v3', 'files-v1', 'clipboard-v1')


def read_map(path):
    try:
        result = json.loads(path.read_text(encoding='utf-8'))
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


def identity(data):
    path = Path(data) / 'credentials' / 'pc-client.key'
    with LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            key = Ed25519PrivateKey.generate()
            with path.open('xb') as stream:
                stream.write(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                               serialization.NoEncryption()))
        return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def challenge(host, nonce, codec, name):
    if (not re.fullmatch('[0-9a-f]{64}', host) or not re.fullmatch('[A-Za-z0-9_-]{43}', nonce)
            or codec not in CHANNELS or not re.fullmatch(r'[\w. -]{1,63}', name) or not name.strip()):
        raise ValueError('无效的电脑身份')
    return '\n'.join(('LRPC1', host, nonce, codec, name)).encode()


def proof(key, host, nonce, codec):
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    name = re.sub(r'[^\w. -]', '_', socket.gethostname())[:63].strip() or 'Windows'
    signature = key.sign(challenge(host, nonce, codec, name))
    return dict(type='pc_auth', key=public.hex(), signature=signature.hex(), name=name, codec=codec)


def verify(auth, host, nonce):
    if (set(auth) != {'type', 'key', 'name', 'signature', 'codec'} or auth['type'] != 'pc_auth'
            or not re.fullmatch('[0-9a-f]{64}', auth['key']) or not re.fullmatch('[0-9a-f]{128}', auth['signature'])):
        raise ValueError('无效的电脑签名')
    public = bytes.fromhex(auth['key'])
    Ed25519PublicKey.from_public_bytes(public).verify(
        bytes.fromhex(auth['signature']), challenge(host, nonce, auth['codec'], auth['name']))
    return public


def check_code(auth):
    digest = hashlib.sha256(bytes.fromhex(auth['signature'])).hexdigest().upper()
    return digest[:4] + ' ' + digest[4:8] + ' ' + digest[8:12]


class PcPairs:
    def __init__(self, data):
        self.path = Path(data) / 'pc-authorized.json'
        self.pending = {}

    async def request(self, auth, address, reader):
        token = 'pc-' + uuid.uuid4().hex
        item = dict(id=token, name=auth['name'], address=address, check=check_code(auth),
                    expires=time.time() + 90)
        with LOCK:
            if len(self.pending) >= 6 or any(p[1] == auth['key'] for p in self.pending.values()):
                return False
            entry = [item, auth['key'], None]
            self.pending[token] = entry
        try:
            while entry[2] is None and time.time() < item['expires'] and not reader.at_eof():
                await asyncio.sleep(.1)
            return entry[2] is True
        finally:
            with LOCK:
                self.pending.pop(token, None)

    def reviews(self):
        with LOCK:
            return [dict(item) for item, _, decision in self.pending.values()
                    if decision is None and item['expires'] > time.time()]

    def decide(self, token, allow, clipboard=False):
        with LOCK:
            entry = self.pending.get(token)
            if not entry or entry[2] is not None or time.time() >= entry[0]['expires']:
                return False
            if allow:
                records = read_map(self.path)
                records[entry[1]] = dict(name=entry[0]['name'], clipboard=bool(clipboard))
                write_map(self.path, records)
            entry[2] = bool(allow)
            return True

    def require(self, public, clipboard=False):
        with LOCK:
            record = read_map(self.path).get(public.hex())
        if not isinstance(record, dict) or (clipboard and record.get('clipboard') is not True):
            raise PermissionError('电脑尚未授权')

    def revoke(self):
        with LOCK:
            for entry in self.pending.values():
                entry[2] = False
            write_map(self.path, {})

    def devices(self):
        with LOCK:
            return read_map(self.path)

    def remove(self, public):
        with LOCK:
            records = read_map(self.path)
            records.pop(public, None)
            write_map(self.path, records)
