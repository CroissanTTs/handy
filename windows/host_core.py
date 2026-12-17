"""Host configuration and authenticated loopback management helpers.

The Sunshine administration certificate is self-signed. The loopback client
pins its on-disk certificate BEFORE sending any HTTP bytes or credentials.
"""

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import ssl
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode
from windows import PRODUCT_NAME
from windows.stream_policy import validate_stream_mode


class CertificateMismatch(ConnectionError):
    pass


def load_connection_address(directory, addresses):
    """Keep the explicit QR destination even if a VPN is temporarily offline."""
    fallback = next(iter(addresses), '127.0.0.1')
    try:
        with (Path(directory) / 'connection.json').open('r', encoding='utf-8') as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return fallback
        settings = json.loads(raw)
        if not isinstance(settings, dict):
            return fallback
        address = settings.get('host')
        host_uri(address)
        return address
    except (OSError, ValueError, TypeError):
        return fallback


def save_connection_address(directory, address):
    host_uri(address)  # Validate before touching the previous preference.
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                         prefix='connection-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'host': address}, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / 'connection.json')
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def config_text(directory, connection_timeout_ms=10000, stream_mode='desktop'):
    if type(connection_timeout_ms) is not int or not 1000 <= connection_timeout_ms <= 120000:
        raise ValueError('连接等待上限须为 1000–120000 毫秒')
    validate_stream_mode(stream_mode)
    directory = Path(directory).resolve()
    if any(c in str(directory) for c in '\r\n'):
        raise ValueError('Invalid configuration directory')
    settings = {
        'sunshine_name': PRODUCT_NAME,
        'lan_encryption_mode': '2',
        'wan_encryption_mode': '2',
        'origin_web_ui_allowed': 'pc',
        'upnp': 'disabled',
        'stream_audio': 'disabled',
        'install_steam_audio_drivers': 'disabled',
        # This is the duplicate-frame floor, not a cap on new captured frames.
        # Sunshine's 0 default uses half of the client FPS (30 at 60 FPS).
        'minimum_fps_target': '1' if stream_mode == 'desktop' else '0',
        # Sunshine shares this timer across pairing, pending RTSP and dead-peer cleanup.
        'ping_timeout': str(connection_timeout_ms),
        'external_ip': '127.0.0.1',
        'credentials_file': (directory / 'state.json').as_posix(),
        'file_state': (directory / 'paired-state.json').as_posix(),
        'file_apps': (directory / 'apps.json').as_posix(),
        'pkey': (directory / 'credentials/key.pem').as_posix(),
        'cert': (directory / 'credentials/cert.pem').as_posix(),
        'log_path': (directory / 'sunshine.log').as_posix(),
    }
    return ''.join(f'{key} = {value}\n' for key, value in settings.items())


def host_uri(host, port=47989, fingerprint=None):
    if not isinstance(host, str) or not host or len(host) > 253:
        raise ValueError('Invalid host')
    host = host.removeprefix('[').removesuffix(']')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', host):
            raise ValueError('Invalid host') from None
        if any(not label or len(label) > 63 or label.startswith('-') or label.endswith('-')
               for label in host.split('.')):
            raise ValueError('Invalid hostname')
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError('Invalid port')
    fields = {'host': host, 'port': port}
    if fingerprint is not None:
        if not isinstance(fingerprint, str) or not re.fullmatch(r'[a-f0-9]{64}', fingerprint):
            raise ValueError('Invalid certificate fingerprint')
        fields['fp'] = fingerprint
    return 'lanremote://add?' + urlencode(fields)


def safe_extract(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as source:
        infos = source.infolist()
        if len(infos) > 20000 or sum(info.file_size for info in infos) > 1024**3:
            raise ValueError('Archive too large')
        for info in infos:
            name = info.filename.replace('\\', '/')
            path = PurePosixPath(name)
            if (path.is_absolute() or '..' in path.parts or ':' in name
                    or stat.S_ISLNK(info.external_attr >> 16)):
                raise ValueError('Unsafe archive path')
            target = (destination / name).resolve()
            if not target.is_relative_to(destination):
                raise ValueError('Archive escapes destination')
        source.extractall(destination)


def validate_pin(pin):
    if not isinstance(pin, str) or re.fullmatch(r'[0-9]{4}', pin) is None:
        raise ValueError('PIN 必须为手机上显示的 4 位数字')
    return pin


def verify_digest(path, expected):
    if re.fullmatch(r'[a-fA-F0-9]{64}', expected) is None:
        raise ValueError('Invalid expected SHA256')
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    if not hmac.compare_digest(digest.hexdigest(), expected.lower()):
        raise ValueError(f'SHA256 mismatch: {Path(path).name}')


class PinnedLocalClient:
    def __init__(self, host, port, fingerprint, user, password):
        if host not in ('127.0.0.1', '::1'):
            raise ValueError('Management endpoint must be loopback')
        if not 1 <= port <= 65535 or not re.fullmatch(r'[a-fA-F0-9]{64}', fingerprint):
            raise ValueError('Invalid endpoint or certificate fingerprint')
        self.host, self.port = host, port
        self.fingerprint = fingerprint.lower()
        self.authorization = 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode('ascii')

    def request(self, method, path, payload=None, connection=None):
        if method not in ('GET', 'POST', 'DELETE') or not path.startswith('/api/') or any(c in path for c in '\r\n'):
            raise ValueError('Invalid management request')
        if method == 'DELETE' and path != '/api/pin':
            raise ValueError('Invalid management request')
        if connection is None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE  # Explicit certificate pin replaces CA/name validation.
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            connection = http.client.HTTPSConnection(self.host, self.port, context=context, timeout=15)
        try:
            connection.connect()
            fingerprint = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()
            if not hmac.compare_digest(fingerprint, self.fingerprint):
                raise CertificateMismatch('本机 Sunshine 证书与启动器记录不一致；请求已阻止')
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
            connection.request(method, path, body, {
                'Authorization': self.authorization,
                'Content-Type': 'application/json',
            })
            response = connection.getresponse()
            data = response.read(1024 * 1024 + 1)
            if not 200 <= response.status < 300:
                raise ConnectionError(f'本机管理接口返回 HTTP {response.status}')
            if len(data) > 1024 * 1024:
                raise ConnectionError('Management response too large')
            result = json.loads(data)
            if not isinstance(result, dict):
                raise ConnectionError('Invalid management response')
            return result
        finally:
            connection.close()
