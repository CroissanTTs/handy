"""Receiver contract tests: generated identities and actual loopback HTTPS only."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import importlib.util
import json
import os
import socket
import ssl
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID


def identity():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'loopback test')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return key, cert


def b64(value):
    return base64.urlsafe_b64encode(value).decode('ascii').rstrip('=')


@pytest.fixture
def receiver(tmp_path):
    assert importlib.util.find_spec('windows.diagnostics') is not None, 'TLS diagnostics receiver is missing'
    from windows.diagnostics import DiagnosticReceiver
    credentials = tmp_path / 'credentials'
    credentials.mkdir()
    host_key, host_cert = identity()
    (credentials / 'key.pem').write_bytes(host_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (credentials / 'cert.pem').write_bytes(host_cert.public_bytes(serialization.Encoding.PEM))
    key, cert = identity()
    device = {'name': 'test phone', 'cert': cert.public_bytes(serialization.Encoding.PEM).decode(), 'enabled': True}
    (tmp_path / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device]}}))
    service = DiagnosticReceiver(tmp_path, host='127.0.0.1', port=0)
    service.start()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cadata=host_cert.public_bytes(serialization.Encoding.PEM).decode())
    host_hash = host_cert.fingerprint(hashes.SHA256()).hex()
    # Generated fixtures only; never inspect credentials from the real receiver.
    (tmp_path / 'host.der').write_bytes(host_cert.public_bytes(serialization.Encoding.DER))
    (tmp_path / 'client.der').write_bytes(cert.public_bytes(serialization.Encoding.DER))
    (tmp_path / 'client.pk8').write_bytes(key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    def envelope(event=None, signer=None, certificate=None, host=None):
        event = event or {'id': str(uuid.uuid4()), 'session': str(uuid.uuid4()), 'time_ms': 123456789,
                          'kind': 'stage_failed', 'stage': 'rtsp', 'error': -1,
                          'message': 'connect failed\nnext line', 'profile': '720p', 'network': 'wifi'}
        payload = b64(json.dumps(event).encode())
        host = host or host_hash
        signature = (signer or key).sign(f'LRD1\n{host}\n{payload}'.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
        return {'v': 1, 'host': host, 'cert': b64((certificate or cert).public_bytes(serialization.Encoding.DER)),
                'payload': payload, 'signature': b64(signature)}

    def request(body=None, method='POST', headers=None, path='/v1/diagnostics'):
        connection = http.client.HTTPSConnection('127.0.0.1', service.port, context=context, timeout=3)
        raw = json.dumps(body).encode() if isinstance(body, dict) else body
        connection.request(method, path, body=raw, headers=headers or {'Content-Type': 'application/json'})
        response = connection.getresponse()
        status = response.status
        response.read()
        connection.close()
        return status

    yield service, envelope, request, tmp_path, device
    service.stop()


def test_signed_report_is_persisted_and_viewer_distinguishes_times(receiver):
    service, envelope, request, data, _ = receiver
    report = envelope()
    assert request(report) == 204
    record = json.loads((data / 'client-diagnostics.jsonl').read_text(encoding='utf-8'))
    assert record['event']['time_ms'] == 123456789
    assert record['received_time_ms'] > record['event']['time_ms']
    assert record['client_name'] == 'test phone'
    assert record['client_fingerprint'] == hashlib.sha256(base64.urlsafe_b64decode(report['cert'] + '==')).hexdigest()
    (data / 'launcher.log').write_text('host test line', encoding='utf-8')
    (data / 'sunshine.log').write_text('old sunshine line', encoding='utf-8')
    from windows.diagnostics import read_diagnostics
    text = read_diagnostics(data)
    assert 'connect failed' in text and 'host test line' in text
    assert '手机上报' in text and '电脑接收' in text
    assert 'UTC' in text and 'old sunshine line' not in text
    assert len(read_diagnostics(data, max_chars=100)) <= 100


def test_replays_are_deduplicated_across_restart_but_reauthorization_is_required(receiver):
    service, envelope, request, data, device = receiver
    report = envelope()
    assert request(report) == request(report) == 204
    service.stop()
    service.start()
    service.start()
    assert request(report) == 204
    assert len((data / 'client-diagnostics.jsonl').read_text().splitlines()) == 1
    (data / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device, dict(device, enabled=False)]}}))
    assert request(report) == 403


def test_unknown_tampered_and_wrong_host_reports_are_forbidden(receiver):
    _, envelope, request, _, _ = receiver
    stranger_key, stranger = identity()
    assert request(envelope(signer=stranger_key, certificate=stranger)) == 403
    tampered = envelope()
    tampered['payload'] = b64(b'{}')
    assert request(tampered) == 403
    assert request(envelope(host='0' * 64)) == 403


def test_authorization_read_failure_fails_closed(receiver):
    service, envelope, request, data, _ = receiver
    (data / 'paired-state.json').write_text('broken')
    assert request(envelope()) == 403
    assert not service._rates


@pytest.mark.parametrize('change', [
    {'time_ms': True}, {'time_ms': -1}, {'time_ms': 2**64}, {'id': 'oops'},
    {'session': 'oops'}, {'kind': 'unknown'}, {'stage': 'x' * 161},
    {'message': 'x' * 4097}, {'error': 2**31}, {'error': True}, {'network': []},
])
def test_invalid_verified_payload_rejected(receiver, change):
    _, envelope, request, _, _ = receiver
    event = json.loads(base64.urlsafe_b64decode(envelope()['payload'] + '=='))
    event.update(change)
    assert request(envelope(event)) == 400


def test_limits_bad_framing_and_unsupported_get(receiver):
    _, envelope, request, _, _ = receiver
    assert request(b'x' * 16385) == 413
    assert request(b'{}', headers={'Transfer-Encoding': 'chunked'}) == 400
    assert request(b'{bad json') == 400
    assert request(method='GET') in (405, 501)
    report = envelope()
    report['cert'] += '='
    assert request(report) == 400
    event = json.loads(base64.urlsafe_b64decode(envelope()['payload'] + '=='))
    event['message'] = '中' * 4000
    assert request(envelope(event)) == 413


def test_control_characters_are_removed_before_logging(receiver):
    _, envelope, request, data, _ = receiver
    event = json.loads(base64.urlsafe_b64decode(envelope()['payload'] + '=='))
    event.update(message='hello\x00\x1b\n\tworld', stage='rt\x00sp\n')
    assert request(envelope(event)) == 204
    saved = json.loads((data / 'client-diagnostics.jsonl').read_text())['event']
    assert saved['message'] == 'hello\n\tworld' and saved['stage'] == 'rtsp'


def test_per_client_rate_limit(receiver):
    _, envelope, request, data, _ = receiver
    for _ in range(60):
        assert request(envelope()) == 204
    assert request(envelope()) == 429
    assert len((data / 'client-diagnostics.jsonl').read_text().splitlines()) == 60


def test_full_rate_table_cannot_evict_active_client_limit(receiver, monkeypatch):
    import windows.diagnostics as diagnostics
    monkeypatch.setattr(diagnostics, 'MAX_RATE_CLIENTS', 1)
    service, envelope, request, data, device = receiver
    for _ in range(60):
        assert request(envelope()) == 204
    key, cert = identity()
    second = dict(device, cert=cert.public_bytes(serialization.Encoding.PEM).decode())
    (data / 'paired-state.json').write_text(json.dumps({'root': {'named_devices': [device, second]}}))
    assert request(envelope(signer=key, certificate=cert)) == 429
    assert request(envelope()) == 429
    assert len(service._rates) == 1


def test_rotation_keeps_one_backup_and_restart_reads_backup_ids(receiver):
    service, envelope, request, data, _ = receiver
    report = envelope()
    assert request(report) == 204
    log = data / 'client-diagnostics.jsonl'
    with log.open('ab') as stream:
        stream.write(b' ' * (2 * 1024 * 1024 - log.stat().st_size - 1) + b'\n')
    assert request(envelope()) == 204
    backup = data / 'client-diagnostics.jsonl.1'
    assert backup.exists() and backup.stat().st_size <= 2 * 1024 * 1024
    service.stop()
    service.start()
    assert request(report) == 204
    assert len(log.read_text().splitlines()) == 1
    assert len(list(data.glob('client-diagnostics.jsonl.*'))) == 1


def test_worker_limit_and_stop_restart_with_stalled_tls(receiver):
    service, envelope, request, _, _ = receiver
    stalled = [socket.create_connection(('127.0.0.1', service.port), timeout=2) for _ in range(4)]
    try:
        time.sleep(0.1)
        assert len(service._server._threads) <= 4
        for connection in stalled:
            connection.close()
        stalled.clear()
        assert request(envelope()) == 204
    finally:
        for connection in stalled:
            connection.close()
    service.stop()
    service.stop()
    service.start()
    assert request(envelope()) == 204


@pytest.mark.parametrize('tls', [False, True])
def test_stop_closes_active_connections_without_waiting_for_idle_timeout(receiver, tls):
    service, _, _, _, _ = receiver
    stalled = socket.create_connection(('127.0.0.1', service.port), timeout=2)
    if tls:
        stalled = ssl._create_unverified_context().wrap_socket(stalled, server_hostname='localhost')
    time.sleep(0.1)
    started = time.monotonic()
    try:
        service.stop()
        assert time.monotonic() - started < 2
    finally:
        stalled.close()


def test_request_has_absolute_deadline_even_when_bytes_keep_arriving(receiver, monkeypatch):
    import windows.diagnostics as diagnostics
    monkeypatch.setattr(diagnostics, 'IO_TIMEOUT', 0.5)
    service, _, _, _, _ = receiver
    context = ssl._create_unverified_context()
    connection = context.wrap_socket(socket.create_connection(('127.0.0.1', service.port)), server_hostname='localhost')
    finished = threading.Event()
    def drip():
        try:
            for _ in range(20):
                connection.sendall(b'P')
                time.sleep(0.1)
        except OSError:
            pass
        finally:
            finished.set()
    writer = threading.Thread(target=drip, daemon=True)
    writer.start()
    try:
        assert finished.wait(1.5), 'Active slow-drip connection bypassed absolute deadline'
    finally:
        connection.close()
        writer.join(timeout=1)


def test_legitimate_delayed_segmented_http_request_survives_polling(receiver):
    service, envelope, _, data, _ = receiver
    context = ssl.create_default_context(cafile=str(data / 'credentials/cert.pem'))
    context.check_hostname = False
    connection = context.wrap_socket(socket.create_connection(('127.0.0.1', service.port)), server_hostname='localhost')
    try:
        body = json.dumps(envelope()).encode()
        connection.sendall(b'POST /v1/diagnostics HTTP/1.0\r\nContent-Length: ')
        time.sleep(0.35)
        connection.sendall(str(len(body)).encode() + b'\r\nContent-Type: application/json\r\n\r\n' + body[:100])
        time.sleep(0.35)
        connection.sendall(body[100:])
        assert b'204' in connection.recv(4096).split(b'\r\n', 1)[0]
    finally:
        connection.close()


def test_start_raises_on_missing_credentials_and_bind_conflict(tmp_path):
    assert importlib.util.find_spec('windows.diagnostics') is not None, 'TLS diagnostics receiver is missing'
    from windows.diagnostics import DiagnosticReceiver
    with pytest.raises((OSError, ValueError)):
        DiagnosticReceiver(tmp_path, host='127.0.0.1', port=0).start()


def test_occupied_port_raises_without_leaking_listener(receiver):
    from windows.diagnostics import DiagnosticReceiver
    service, _, _, data, _ = receiver
    conflict = DiagnosticReceiver(data, host='127.0.0.1', port=service.port)
    with pytest.raises(OSError):
        conflict.start()
    conflict.stop()
    assert conflict._server is None


def test_java_signed_envelope_is_accepted_over_real_tls(receiver):
    _, envelope, request, data, _ = receiver
    project = Path(__file__).resolve().parents[1]
    classes = data / 'java-classes'
    classes.mkdir()
    java = Path('C:/Program Files/Java/jdk-21/bin')
    if not (java / 'javac.exe').exists():
        java = Path(os.environ.get('JAVA_HOME', '')) / 'bin'
    subprocess.run([str(java / 'javac.exe'), '-encoding', 'UTF-8', '-d', str(classes),
                    str(project / 'android/app/src/main/java/com/limelight/control/DiagnosticEnvelope.java'),
                    str(project / 'tests/java/DiagnosticEnvelopeTest.java')], check=True, capture_output=True, timeout=30)
    event = json.loads(base64.urlsafe_b64decode(envelope()['payload'] + '=='))
    event['message'] = 'Java 回环互通\n下一行'
    payload = data / 'payload.json'
    payload.write_text(json.dumps(event, ensure_ascii=False), encoding='utf-8')
    result = subprocess.run([str(java / 'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(classes), 'DiagnosticEnvelopeTest',
                             str(data / 'host.der'), str(data / 'client.der'), str(data / 'client.pk8'), str(payload)],
                            check=True, capture_output=True, timeout=10)
    assert request(result.stdout) == 204
    record = json.loads((data / 'client-diagnostics.jsonl').read_text(encoding='utf-8'))
    assert record['event']['message'] == event['message']


def test_explicit_ipv6_loopback_accepts_signed_report(receiver):
    if not socket.has_ipv6:
        pytest.skip('IPv6 unavailable')
    probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    try:
        probe.bind(('::1', 0))
    except OSError:
        pytest.skip('IPv6 loopback unavailable')
    finally:
        probe.close()
    service, envelope, _, data, _ = receiver
    service.stop()
    service.host = '::1'
    service.start()
    context = ssl.create_default_context(cafile=str(data / 'credentials/cert.pem'))
    context.check_hostname = False
    connection = http.client.HTTPSConnection('::1', service.port, context=context, timeout=3)
    connection.request('POST', '/v1/diagnostics', body=json.dumps(envelope()), headers={'Content-Type': 'application/json'})
    assert connection.getresponse().status == 204
    connection.close()


def test_default_listener_accepts_ipv4_and_uses_dual_stack_when_available(receiver):
    from windows.diagnostics import DiagnosticReceiver
    _, _, _, data, _ = receiver
    service = DiagnosticReceiver(data, port=0)
    try:
        service.start()
        expected = socket.AF_INET6 if socket.has_dualstack_ipv6() else socket.AF_INET
        assert service._server.socket.family == expected
        connection = socket.create_connection(('127.0.0.1', service.port), timeout=2)
        connection.close()
    finally:
        service.stop()
