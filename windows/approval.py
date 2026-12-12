"""Decode short-lived approval envelopes. Reading a request never authorizes it."""

import base64
import hashlib
import hmac
import re
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class ApprovalInbox:
    def __init__(self, key_path, clock=time.time):
        self.key_path, self.clock = Path(key_path), clock
        self._used = {}
        self._cache = {}

    @staticmethod
    def _decode(value):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', value):
            raise ValueError('无效的授权请求')
        return base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)

    def _read(self, item):
        now = int(self.clock())
        self._used = {nonce: expiry for nonce, expiry in self._used.items() if expiry >= now}
        envelope = item.get('name', '')
        if not isinstance(envelope, str) or len(envelope) > 1100:
            raise ValueError('无效的授权请求')
        parts = envelope.split('.')
        if len(parts) != 4 or parts[0] != 'LR1' or not re.fullmatch(r'[a-f0-9]{32}', parts[1]):
            raise ValueError('该设备使用旧版配对，请更新安卓 App 后重试')
        if not re.fullmatch(r'[a-fA-F0-9]{32}', item.get('id', '')):
            raise ValueError('无效的授权请求标识')
        if parts[1] in self._used:
            raise ValueError('该请求已处理，请在手机重新发起连接')
        cached = self._cache.get(envelope)
        if cached is None:
            key = serialization.load_pem_private_key(self.key_path.read_bytes(), password=None)
            if not isinstance(key, rsa.RSAPrivateKey) or not 2048 <= key.key_size <= 4096:
                raise ValueError('主机证书不支持安全的一次性授权')
            try:
                message = key.decrypt(self._decode(parts[2]), padding.OAEP(
                    mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)).decode('ascii')
                version, expiry, nonce, pin, name_hash = message.split('|')
                name_bytes = self._decode(parts[3])
                name = name_bytes.decode('utf-8')
                expiry = int(expiry)
            except (ValueError, UnicodeError) as error:
                raise ValueError('授权请求无效或不属于本机') from error
            if (version != 'LR1' or nonce != parts[1] or not re.fullmatch(r'[0-9]{4}', pin)
                    or not 1 <= len(name_bytes) <= 160 or not name.strip()
                    or any(ord(c) < 32 or ord(c) == 127 for c in name)
                    or not hmac.compare_digest(hashlib.sha256(name_bytes).hexdigest(), name_hash)):
                raise ValueError('授权请求已损坏，请重新连接')
            cached = (expiry, nonce, pin, name[:40])
            if len(self._cache) >= 64:
                self._cache.clear()
            self._cache[envelope] = cached
        expiry, nonce, pin, name = cached
        if not now <= expiry <= now + 300:
            raise ValueError('授权请求已过期或手机时钟不正确，请重新连接')
        return expiry, nonce, pin, name

    def review(self, item):
        expiry, nonce, _, name = self._read(item)
        return {'id': item['id'], 'nonce': nonce, 'name': name,
                'address': item.get('address', ''), 'expires': expiry}

    def take(self, item):
        expiry, nonce, pin, name = self._read(item)
        self._used[nonce] = expiry
        return pin, name

    def reject(self, item):
        expiry, nonce, _, _ = self._read(item)
        self._used[nonce] = expiry
