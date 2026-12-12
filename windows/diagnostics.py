"""Bounded HTTPS receiver for signed diagnostics from currently paired clients.

Replay memory is capped at 8192 IDs and restored from the two retained logs on
startup. This deliberately gives deduplication the same retention window as logs.
No network operations other than this listener are performed by this module.
"""
import base64
from collections import OrderedDict, deque
from datetime import datetime, timezone
import errno
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import re
import select
import socket
import socketserver
import ssl
import threading
import time
import unicodedata
import uuid

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from windows.pairing_state import enabled, read_pairing_file


MAX_ENVELOPE = 16384
MAX_PAYLOAD = 10240
MAX_LOG = 2 * 1024 * 1024
MAX_IDS = 8192
MAX_RATE_CLIENTS = 1024
IO_TIMEOUT = 5
_EVENT_FIELDS = {'id', 'session', 'time_ms', 'kind', 'stage', 'error', 'message', 'profile', 'network'}


class _Rejected(Exception):
    def __init__(self, status):
        self.status = status


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _json(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite JSON')))


def _decode(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ValueError('Invalid base64url')
    raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
    if base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=') != value:
        raise ValueError('Non-canonical base64url')
    return raw


def _clean(text, multiline=False):
    return ''.join(character for character in text
                   if (multiline and character in '\n\t') or unicodedata.category(character) != 'Cc')


def _event(raw):
    event = _json(raw)
    if not isinstance(event, dict) or set(event) != _EVENT_FIELDS:
        raise ValueError('Invalid event fields')
    for field in ('id', 'session'):
        value = event[field]
        if not isinstance(value, str) or len(value) != 36 or str(uuid.UUID(value)) != value.lower():
            raise ValueError('Invalid UUID')
        event[field] = str(uuid.UUID(value))
    if type(event['time_ms']) is not int or not 0 < event['time_ms'] <= 2**63 - 1:
        raise ValueError('Invalid timestamp')
    if event['kind'] not in ('started', 'stage_failed', 'terminated'):
        raise ValueError('Invalid kind')
    if event['error'] is not None and (type(event['error']) is not int or not -2**31 <= event['error'] < 2**31):
        raise ValueError('Invalid error')
    for field, limit in (('stage', 160), ('message', 4096), ('profile', 160), ('network', 160)):
        text = event[field]
        if not isinstance(text, str) or len(text) > limit:
            raise ValueError('Invalid text')
        text.encode('utf-8')  # Reject escaped surrogate code points.
        event[field] = _clean(text, field == 'message')
    return event


def authorized_client_name(data, certificate):
    """Shared current-authorization check; never re-enables disabled duplicate keys."""
    der = certificate.public_bytes(serialization.Encoding.DER)
    matches = []
    try:
        state = read_pairing_file(Path(data) / 'paired-state.json')
        if state is None:
            raise PermissionError('Device is not authorized')
        for item in state.get('root', {}).get('named_devices', []):
            try:
                paired = x509.load_pem_x509_certificate(item['cert'].encode('ascii'))
            except (ValueError, KeyError, AttributeError, UnicodeError):
                continue
            if paired.public_bytes(serialization.Encoding.DER) == der:
                matches.append(item)
    except (OSError, ValueError, TypeError, RecursionError):
        raise PermissionError('Device is not authorized') from None
    if not matches or any(not enabled(item) for item in matches):
        raise PermissionError('Device is not authorized')
    name = matches[-1].get('name', '')
    return _clean(name[:160]) if isinstance(name, str) else ''


class _Reader(io.RawIOBase):
    def __init__(self, connection):
        self.connection = connection

    def readable(self):
        return True

    def readinto(self, buffer):
        return self.connection._io(lambda: self.connection.socket.recv_into(buffer))


class _Connection:
    """Keep OpenSSL nonblocking through HTTP, including buffered header reads."""
    def __init__(self, secured, server, deadline):
        self.socket, self.server, self.deadline = secured, server, deadline

    def __getattr__(self, name):
        return getattr(self.socket, name)

    def _io(self, operation):
        while True:
            if self.server.closing or time.monotonic() >= self.deadline:
                raise TimeoutError('Diagnostics request deadline')
            try:
                return operation()
            except ssl.SSLWantReadError:
                select.select([self.socket], [], [], 0.05)
            except ssl.SSLWantWriteError:
                select.select([], [self.socket], [], 0.05)

    def makefile(self, mode, buffering=-1):
        if mode != 'rb':
            raise ValueError('Unsupported diagnostics socket stream')
        return io.BufferedReader(_Reader(self), io.DEFAULT_BUFFER_SIZE if buffering < 0 else buffering)

    def sendall(self, data):
        remaining = memoryview(data)
        while remaining:
            sent = self._io(lambda: self.socket.send(remaining))
            if not sent:
                raise OSError('Diagnostics socket closed')
            remaining = remaining[sent:]


class _Server(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = False
    block_on_close = True
    request_queue_size = 4
    allow_reuse_address = False

    def __init__(self, address, receiver, context):
        self.address_family = socket.AF_INET6 if ':' in address[0] else socket.AF_INET
        self.receiver = receiver
        self.context = context
        self.slots = threading.BoundedSemaphore(4)
        self.active = {}
        self.active_lock = threading.Lock()
        self.closing = False
        super().__init__(address, _Handler)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self.active_lock:
            if self.closing:
                self.slots.release()
                self.shutdown_request(request)
                return
            self.active[request] = time.monotonic() + IO_TIMEOUT
        try:
            super().process_request(request, address)
        except BaseException:
            with self.active_lock:
                self.active.pop(request, None)
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        secured = None
        try:
            request.settimeout(IO_TIMEOUT)
            # Register the SSL socket before doing any blocking TLS work. The
            # listener's deadline sweep can then interrupt handshake or reads.
            with self.active_lock:
                deadline = self.active.pop(request)
                secured = self.context.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
                self.active[secured] = deadline
            # Windows does not reliably interrupt a blocking OpenSSL handshake
            # with shutdown(). Poll nonblocking TLS so stop and the absolute
            # deadline are honored without closing a handle underneath OpenSSL.
            secured.setblocking(False)
            while True:
                if self.closing or time.monotonic() >= deadline:
                    return
                try:
                    secured.do_handshake()
                    break
                except ssl.SSLWantReadError:
                    select.select([secured], [], [], 0.05)
                except ssl.SSLWantWriteError:
                    select.select([], [secured], [], 0.05)
            self.finish_request(_Connection(secured, self, deadline), address)
        except (OSError, ValueError, KeyError):
            pass
        finally:
            with self.active_lock:
                self.active.pop(secured if secured is not None else request, None)
            self.shutdown_request(secured if secured is not None else request)
            self.slots.release()

    def _close_active(self, all_connections=False):
        with self.active_lock:
            if all_connections:
                self.closing = True
            now = time.monotonic()
            for connection, deadline in list(self.active.items()):
                if all_connections or deadline <= now:
                    try:
                        # SSLSocket.shutdown() mutates its SSL state. Invoke the
                        # base socket syscall so only the owning worker touches
                        # OpenSSL state or closes the Windows socket handle.
                        socket.socket.shutdown(connection, socket.SHUT_RDWR)
                    except OSError:
                        pass
                    # The worker owns close(). Closing a Windows socket handle
                    # while OpenSSL is inside do_handshake can crash Python;
                    # shutdown safely interrupts I/O without invalidating it.

    def service_actions(self):
        # One listener handles all deadlines; no extra timer threads per client.
        self._close_active()


class _Handler(BaseHTTPRequestHandler):
    # One request per connection, with bounded TLS/header/body reads.
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args):
        pass

    def _reply(self, status):
        self.send_response(status)
        self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True

    def do_POST(self):
        try:
            if self.path != '/v1/diagnostics':
                raise _Rejected(404)
            lengths = self.headers.get_all('Content-Length', [])
            if self.headers.get_all('Transfer-Encoding') or len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
                raise _Rejected(400)
            length = int(lengths[0])
            if length > MAX_ENVELOPE:
                raise _Rejected(413)
            if not length:
                raise _Rejected(400)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise _Rejected(400)
            status = self.server.receiver._receive(raw, self.client_address[0])
        except _Rejected as error:
            status = error.status
        except (ValueError, UnicodeError, RecursionError, UnsupportedAlgorithm):
            status = 400
        except OSError:
            status = 503
        self._reply(status)


class DiagnosticReceiver:
    """Listen on dual-stack by default; an explicit host selects an interface."""
    def __init__(self, data, host=None, port=47992):
        self.data = Path(data)
        self.host = host
        self.port = port
        self._requested_port = port
        self._server = None
        self._thread = None
        self._lifecycle = threading.Lock()
        self._write_lock = threading.Lock()
        self._ids = OrderedDict()
        self._rates = OrderedDict()
        self._log = self.data / 'client-diagnostics.jsonl'
        self._backup = self.data / 'client-diagnostics.jsonl.1'

    def start(self):
        with self._lifecycle:
            if self._server is not None:
                return
            credentials = self.data / 'credentials'
            certificate = x509.load_pem_x509_certificate((credentials / 'cert.pem').read_bytes())
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(str(credentials / 'cert.pem'), str(credentials / 'key.pem'))
            self._host_fingerprint = certificate.fingerprint(hashes.SHA256()).hex()
            self._restore_ids()
            self._rates.clear()
            # Prefer a dual-stack listener so IPv6 streaming hosts can report.
            # Explicit host arguments retain their selected interface/family.
            bind_host = self.host if self.host is not None else ('::' if socket.has_dualstack_ipv6() else '0.0.0.0')
            try:
                server = _Server((bind_host, self._requested_port), self, context)
            except OSError as error:
                unavailable = (errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT, errno.EADDRNOTAVAIL,
                               errno.ENOPROTOOPT, 10047, 10043, 10049, 10042)
                if self.host is not None or bind_host != '::' or error.errno not in unavailable:
                    raise
                server = _Server(('0.0.0.0', self._requested_port), self, context)
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.1},
                                      name='diagnostics-listener', daemon=True)
            try:
                thread.start()
            except BaseException:
                server.server_close()
                raise
            self._server, self._thread = server, thread
            self.port = server.server_address[1]

    def stop(self):
        with self._lifecycle:
            if self._server is None:
                return
            self._server.shutdown()
            self._server._close_active(all_connections=True)
            self._server.server_close()
            self._thread.join()
            self._server = self._thread = None

    def _remember(self, key):
        self._ids[key] = None
        self._ids.move_to_end(key)
        while len(self._ids) > MAX_IDS:
            self._ids.popitem(last=False)

    def _restore_ids(self):
        self._ids.clear()
        for path in (self._backup, self._log):
            try:
                with path.open('rb') as stream:
                    # Existing files cannot cause unlimited reads or line allocation.
                    remaining = MAX_LOG
                    while remaining:
                        line = stream.readline(min(remaining, MAX_ENVELOPE * 2) + 1)
                        if not line:
                            break
                        remaining -= min(len(line), remaining)
                        if len(line) > MAX_ENVELOPE * 2:
                            continue
                        try:
                            record = _json(line)
                            fingerprint, event_id = record['client_fingerprint'], record['event']['id']
                            if (isinstance(fingerprint, str) and re.fullmatch('[0-9a-f]{64}', fingerprint)
                                    and isinstance(event_id, str) and len(event_id) == 36):
                                self._remember((fingerprint, str(uuid.UUID(event_id))))
                        except (ValueError, KeyError, TypeError, RecursionError):
                            continue
            except FileNotFoundError:
                pass

    def _authorized_name(self, certificate):
        try:
            return authorized_client_name(self.data, certificate)
        except PermissionError:
            raise _Rejected(403) from None

    def _receive(self, raw, source):
        envelope = _json(raw)
        if not isinstance(envelope, dict) or set(envelope) != {'v', 'host', 'cert', 'payload', 'signature'}:
            raise ValueError('Invalid envelope')
        if type(envelope['v']) is not int or envelope['v'] != 1:
            raise ValueError('Invalid version')
        host = envelope['host']
        if not isinstance(host, str) or not re.fullmatch('[0-9a-f]{64}', host):
            raise ValueError('Invalid host')
        certificate = x509.load_der_x509_certificate(_decode(envelope['cert']))
        signature = _decode(envelope['signature'])
        payload = _decode(envelope['payload'])
        if len(payload) > MAX_PAYLOAD:
            raise _Rejected(413)
        if host != self._host_fingerprint:
            raise _Rejected(403)
        name = self._authorized_name(certificate)
        public_key = certificate.public_key()
        if not isinstance(public_key, rsa.RSAPublicKey):
            raise _Rejected(403)
        try:
            public_key.verify(signature, f'LRD1\n{host}\n{envelope["payload"]}'.encode('ascii'),
                              padding.PKCS1v15(), hashes.SHA256())
        except InvalidSignature:
            raise _Rejected(403) from None
        event = _event(payload)
        fingerprint = certificate.fingerprint(hashes.SHA256()).hex()
        key = (fingerprint, event['id'])
        with self._write_lock:
            # Re-read authorization after signature verification and before dedup.
            name = self._authorized_name(certificate)
            if key in self._ids:
                return 204
            now = time.monotonic()
            # Never evict a live bucket: cycling authorized identities must not
            # reset a client's quota. Expired buckets can be safely discarded.
            if fingerprint not in self._rates:
                expired = [identity for identity, values in self._rates.items()
                           if not values or values[-1] <= now - 60]
                for identity in expired:
                    del self._rates[identity]
                if len(self._rates) >= MAX_RATE_CLIENTS:
                    return 429
                self._rates[fingerprint] = deque()
            bucket = self._rates[fingerprint]
            self._rates.move_to_end(fingerprint)
            while bucket and bucket[0] <= now - 60:
                bucket.popleft()
            if len(bucket) >= 60:
                return 429
            record = {'received_time_ms': int(time.time() * 1000), 'client_fingerprint': fingerprint,
                      'client_name': name, 'source': source, 'event': event}
            line = (json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
            if self._log.exists() and self._log.stat().st_size + len(line) > MAX_LOG:
                os.replace(self._log, self._backup)
            with self._log.open('ab') as stream:
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())
            bucket.append(now)
            self._remember(key)
            return 204


def _tail(path, budget):
    try:
        with path.open('rb') as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - budget))
            raw = stream.read(budget)
        return raw.decode('utf-8', errors='replace')
    except OSError:
        return ''


def read_diagnostics(data, max_chars=100000):
    """Return bounded local-only text, with phone and computer clocks labeled."""
    if type(max_chars) is not int or max_chars <= 0:
        return ''
    max_chars = min(max_chars, 1000000)
    data = Path(data)
    budget = max_chars // 3
    reports = []
    for path in (data / 'client-diagnostics.jsonl.1', data / 'client-diagnostics.jsonl'):
        for line in _tail(path, budget * 4).splitlines():
            try:
                record = _json(line.encode('utf-8'))
                event = record['event']
                reports.append(f"电脑接收 {_display_time(record['received_time_ms'])} | 手机上报 {_display_time(event['time_ms'])} | "
                               f"会话 {event['session']} | {record['client_name']} ({record['source']})\n"
                               f"{event['kind']} / {event['stage']} / {event['error']}\n{event['message']}\n")
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
    client_text = ''.join(reports)[-budget:] or '暂无手机日志\n'
    host_text = (_tail(data / 'launcher.log', budget * 4) or _tail(data / 'sunshine.log', budget * 4))[-budget:] or '暂无主机日志\n'
    office_text = _tail(data / 'office.log', budget * 4)[-budget:] or '暂无办公模式日志\n'
    return ('手机日志（保留历史记录；会话以 session 标识）\n' + client_text + '\n主机日志末尾\n' +
            host_text + '\n办公模式日志末尾\n' + office_text)[:max_chars]


def _display_time(milliseconds):
    try:
        if type(milliseconds) is not int or not 0 < milliseconds <= 253402300799999:
            return '时间超出可显示范围'
        return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat(timespec='milliseconds') + ' UTC'
    except (OverflowError, OSError, ValueError):
        return '时间超出可显示范围'
