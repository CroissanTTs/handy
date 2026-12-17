import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from windows.host_core import (
    CertificateMismatch, PinnedLocalClient, config_text, host_uri, safe_extract,
    validate_pin, verify_digest,
)


def test_config_requires_encryption_and_local_management(tmp_path):
    result = config_text(tmp_path)
    assert 'sunshine_name = Handy\n' in result
    assert 'lan_encryption_mode = 2\n' in result
    assert 'wan_encryption_mode = 2\n' in result
    assert 'origin_web_ui_allowed = pc\n' in result
    assert 'upnp = disabled\n' in result
    assert 'stream_audio = disabled\n' in result
    assert 'ping_timeout = 10000\n' in result
    assert f"file_state = {(tmp_path / 'paired-state.json').as_posix()}\n" in result
    assert str(tmp_path).replace('\\', '/') in result


def test_qr_address_is_only_an_address_not_a_credential():
    assert host_uri('192.168.1.20') == 'lanremote://add?host=192.168.1.20&port=47989'
    assert 'host=fd00%3A%3A1' in host_uri('fd00::1')
    assert 'host=100.64.1.2' in host_uri('100.64.1.2')


@pytest.mark.parametrize('host', ['', 'user@host', 'example.com/path', 'a\nupnp = enabled', '127.0.0.1?token=x'])
def test_invalid_qr_hosts_rejected(host):
    with pytest.raises(ValueError):
        host_uri(host)


@pytest.mark.parametrize('pin', ['123', '12345', '１２３４', 'abcd', '12\n3'])
def test_pin_requires_four_ascii_digits(pin):
    with pytest.raises(ValueError):
        validate_pin(pin)


def test_pin_preserves_leading_zero():
    assert validate_pin('0123') == '0123'


def test_download_digest_is_mandatory(tmp_path):
    path = tmp_path / 'download.zip'
    path.write_bytes(b'actual download')
    verify_digest(path, hashlib.sha256(b'actual download').hexdigest())
    with pytest.raises(ValueError):
        verify_digest(path, '0' * 64)


@pytest.mark.parametrize('entry', ['../escape.txt', '/escape.txt', 'C:/escape.txt', '..\\escape.txt'])
def test_zip_cannot_write_outside_destination(tmp_path, entry):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('good.txt', 'normal')
        z.writestr(entry, 'escape')
    archive.seek(0)
    with pytest.raises(ValueError):
        safe_extract(archive, tmp_path / 'output')
    assert not (tmp_path / 'output' / 'good.txt').exists(), 'validate entire archive before extracting'


def test_zip_can_extract_normal_relative_paths(tmp_path):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('assets/apps.json', '{}')
    archive.seek(0)
    safe_extract(archive, tmp_path / 'output')
    assert (tmp_path / 'output/assets/apps.json').read_text() == '{}'


def test_pinned_client_rejects_non_loopback_endpoint():
    with pytest.raises(ValueError):
        PinnedLocalClient('192.168.1.2', 47990, '0' * 64, 'user', 'secret')


def test_qr_can_pin_the_public_host_certificate():
    from urllib.parse import parse_qs, urlsplit
    fields = parse_qs(urlsplit(host_uri('192.0.2.20', fingerprint='ab'*32)).query)
    assert fields['fp'] == ['ab'*32]
    with pytest.raises(ValueError): host_uri('192.0.2.20', fingerprint='wrong')


@pytest.mark.parametrize('method', ['POST', 'DELETE'])
def test_pinned_client_checks_cert_before_sending_authentication(method):
    class Socket:
        def getpeercert(self, binary_form=False):
            assert binary_form
            return b'attacker certificate'

    class Connection:
        sock = Socket()
        sent = False
        closed = False
        def connect(self):
            pass
        def request(self, *args, **kwargs):
            self.sent = True
        def close(self):
            self.closed = True

    connection = Connection()
    client = PinnedLocalClient('127.0.0.1', 47990, '0' * 64, 'user', 'secret')
    with pytest.raises(CertificateMismatch):
        client.request(method, '/api/pin', {'pin': '1234'}, connection=connection)
    assert not connection.sent
    assert connection.closed


def test_pinned_client_sends_json_only_after_matching_pin():
    class Response:
        status = 200
        def read(self, amount=None):
            return b'{"status":true}'

    class Socket:
        def getpeercert(self, binary_form=False):
            return b'expected certificate'

    class Connection:
        sock = Socket()
        def connect(self):
            pass
        def request(self, method, path, body, headers):
            assert method == 'POST' and path == '/api/pin'
            assert json.loads(body) == {'pin': '0123'}
            assert headers['Authorization'].startswith('Basic ')
        def getresponse(self):
            return Response()
        def close(self):
            pass

    fingerprint = hashlib.sha256(b'expected certificate').hexdigest()
    client = PinnedLocalClient('127.0.0.1', 47990, fingerprint, 'user', 'secret')
    assert client.request('POST', '/api/pin', {'pin': '0123'}, connection=Connection()) == {'status': True}
