"""Blocking, cancellable Windows peer transport. Call from a worker thread."""
from dataclasses import dataclass
import unicodedata
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import select
import socket
import ssl
import struct
import tempfile
import threading
import time
import weakref

from windows import device_names, device_profiles, file_transfer as files, lan_discovery, pc_pairing
from windows.office_delta import MAX_FRAME

PORT = 47993
PC_SPLIT_ALPN = pc_pairing.PC_SPLIT_ALPN
PC_TILES_ALPN = pc_pairing.PC_TILES_ALPN
STREAM_TIMEOUT = 35
DESKTOP_QUERY_TIMEOUT = 3
LENGTH = struct.Struct('!I')
MESSAGES = {
    -1: '连接协议不兼容，请确认两台电脑均为 v0.10.0 或更新版本',
    -2: '这台电脑未获授权，请点击“重新授权”',
    -3: '远端资源正被占用，请核对已有的桌面、键鼠或文件会话',
    -4: '远端已撤销授权',
    -5: '连接超时，请检查网络和接收端状态',
    -6: '远端键鼠输入不可用',
    -7: '传输中断，请检查网络、文件和剩余空间',
    -8: '未允许剪贴板，请在桌面连接中使用，或重新授权并勾选剪贴板权限',
    -9: '剪贴板忙或内容不支持，请复制文字或普通文件后重试',
    -10: '对方剪贴板未更新，请在远端选中要复制的文字或文件再试',
}


# Apple 60. A reason is optional and is never itself displayed or persisted.
DESKTOP_CONFLICTS = {
    'desktop_active': '已有桌面正在使用，请切回原窗口或先断开该桌面',
    'desktop_paused': '已有桌面在后台保持连接，请切回或关闭原标签',
    'controller_active': '已有键鼠连接，请先断开原来的仅控制会话',
    'approval_pending': '对方正在核对连接请求，请稍后重试',
    'temporary_access': '对方仍有临时访问，请先结束临时连接',
    'transfer_active': '另一台设备正在传输文件，请在传输结束后重试',
    'desktop_transition': '桌面暂时被占用，原连接正在建立或释放，请稍后重试',
}

FILE_PERMISSION = '尚未获准传输文件。请在被控端为这台电脑开启「文件传输」后重试。'
FILE_ERRORS = {
    'invalid_request': '接收端不支持这项文件操作，请核对双方版本',
    'invalid_name': '对方不接受这个文件名，请修改后再试',
    'file_unavailable': '远端文件已变化或不可用，请刷新文件列表',
    'folder_unavailable': '远端目录不可用，请检查访问权限或返回上一级',
    'file_changed': '文件已变化，请刷新列表后重新选择',
    'checksum': '文件校验失败，请确认源文件没有变化后重传',
    'disk_full': '对方磁盘剩余空间不足',
    'storage_error': '对方无法读写所选目录，请检查权限和可用空间',
    'read_only': '远端仅开放只读访问',
    'invalid_path': '所选路径不可用，请检查目录或返回上一级',
    'root_unavailable': '位置未开放或已收回，请刷新文件位置',
    'name_conflict': '同名文件过多，请更换名称后重试',
}


class PeerError(Exception):
    pass


class NameUnsupported(PeerError):
    """Older hosts do not offer the optional name exchange."""


class _QueryUnsupported(PeerError):
    """No desktop-status ALPN. Do not send a proof or try a different protocol."""


class RemoteRejection(PeerError):
    """A negative error code from the peer, distinct from a malformed response."""


class AccessRevoked(RemoteRejection):
    """Previously listed locations or write rights can no longer be used."""


class _InputUnavailable(RemoteRejection):
    """On the read-only presence channel -6 denotes a restricted desktop."""


class LegacyFiles(RemoteRejection):
    """Pinned older receiver explicitly reports an unknown protocol."""


@dataclass(frozen=True)
class Location:
    root: str
    path: tuple = ()

    def __post_init__(self):
        if not isinstance(self.path, tuple) or not files._valid_location(self.root, list(self.path)):
            raise PeerError('文件位置无效')

    def child(self, name):
        return Location(self.root, self.path + (safe_name(name),))

    def parent(self):
        return Location(self.root, self.path[:-1])

    def fields(self):
        return {'root': self.root, 'path': list(self.path)}


@dataclass(frozen=True)
class FileRoot:
    key: str
    name: str
    writable: bool


@dataclass(frozen=True)
class FilePage:
    location: Location | None
    roots: tuple
    rows: list
    more: bool
    writable: bool
    next_offset: int | None = None

    @property
    def is_places(self):
        # A legacy listing also has no Location, but it has no roots.
        return self.location is None and bool(self.roots)


class AuthorizationRequired(RemoteRejection):
    """Only a verified peer's explicit -2 can offer a manual reauthorization."""


class IdentityChanged(PeerError):
    """The paired client key or pinned receiver identity has changed."""


class CertificateChanged(IdentityChanged):
    """Fingerprints are for local comparison only. Never put them in the error text."""
    def __init__(self, previous, current):
        super().__init__('远端证书已变更，已停止连接。请在两台设备上核对指纹，原记录已保留。')
        self.previous, self.current = previous, current


class UploadUnconfirmed(PeerError):
    """The receiver may have published this file. Never replay it automatically."""
    def __init__(self, name):
        self.name = name
        super().__init__('未收到有效保存回执，文件可能已保存。请先刷新远端列表，核对文件名、大小和带编号的副本。')


class HostLocked(RemoteRejection):
    """A paired Mac cannot share until it is unlocked. Do not retry a busy slot."""


class SessionBusy(RemoteRejection):
    """No retry unless a pinned display is already resuming during handoff."""
    def __init__(self, message, *, possible_release=False, token=None, nonce=None, reason=None):
        super().__init__(message)
        self.possible_release = possible_release
        self.reason = reason if isinstance(reason, str) and reason in DESKTOP_CONFLICTS else None
        self._token = token
        self._nonce = nonce

    def desktop_offer(self, peer, config):
        """Detach an offer only from the initial refusal of a saved desktop."""
        token, self._token = self._token, None
        if (not token or peer.phase != 'auth' or not peer.public_id or not peer.fingerprint
                or peer.temporary or peer.visit or peer._approval or peer.renewal or peer.resume_pin
                or config.get('role') != 'display' or config.get('display') is not True
                or config.get('input', True) is not True):
            return None
        return DesktopOffer(peer, token, self._nonce, reason=self.reason)


class DesktopOffer:
    """One short-lived, in-memory choice. Never include the token in a status or repr."""
    def __init__(self, peer, token, nonce, *, reason=None):
        self.address, self.port = peer.address, peer.port
        self.fingerprint, self.public_id = peer.fingerprint, peer.public_id
        self.nonce = nonce
        self.reason = reason
        self.expires = time.monotonic() + 55
        self._token = token
        self._lock = threading.Lock()

    def validate(self, peer):
        if (time.monotonic() >= self.expires or peer.cancelled.is_set()
                or peer.temporary or peer.visit or peer._approval or peer.renewal or peer.resume_pin
                or (peer.address, peer.port, peer.expected_pin, peer.expected_public_id) !=
                   (self.address, self.port, self.fingerprint, self.public_id)):
            raise IdentityChanged('授权或桌面状态已变化，请重新连接')

    def _read(self, peer, consume):
        with self._lock:
            self.validate(peer)
            if self._token is None:
                raise PeerError('这次断开请求已使用，请重新检查桌面状态')
            token = self._token
            if (not isinstance(token, str) or token == self.nonce
                    or not re.fullmatch('[A-Za-z0-9_-]{43}', token)):
                raise PeerError('无效的桌面断开请求')
            if consume:
                self._token = None
            return token

    def peek(self, peer):
        return self._read(peer, False)

    def take(self, peer):
        return self._read(peer, True)

    def discard(self):
        with self._lock:
            self._token = None


class DesktopEnded(PeerError):
    """A deliberate remote stop on either lane must never schedule a reconnect."""


class DesktopReplaced(DesktopEnded):
    """Only the explicit terminal reason identifies a takeover."""


class ResumeBusy(SessionBusy):
    """Keep the specific message while spending an existing display retry."""


class StreamLost(PeerError):
    """Loss of an existing transport. Denials and protocol errors are final."""


def transient(error):
    return isinstance(error, (StreamLost, ResumeBusy, ConnectionError, TimeoutError, socket.gaierror, ssl.SSLEOFError))


class StreamWake:
    """Wake the single TLS owner for input or available decode capacity."""
    def __init__(self):
        self.reader = self.writer = None
        try:
            self.reader, self.writer = socket.socketpair()
            for sock in (self.reader, self.writer):
                sock.setblocking(False)
                if sock.family in (socket.AF_INET, socket.AF_INET6):
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            self.close()  # Retain the polling fallback if a socket pair is unavailable.

    def notify(self):
        writer = self.writer
        if writer is not None:
            try:
                writer.send(b'\0')
            except OSError:
                # A full socket already contains a wakeup. Late UI callbacks
                # can race with closing the local signal, never the TLS socket.
                pass

    def drain(self):
        try:
            self.reader.recv(4096)
        except BlockingIOError:
            pass

    def close(self):
        for sock in (self.reader, self.writer):
            if sock is not None:
                sock.close()
        self.reader = self.writer = None


def address_of(value):
    value = value.strip().lower().rstrip('.')
    if value.endswith(':47993') and value.count(':') == 1:
        value = value[:-6]
    try:
        ip = ipaddress.ip_address(value.strip('[]'))
    except ValueError:
        if (not value or len(value) > 253 or re.fullmatch('[.0-9]+', value) or
                any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', p) for p in value.split('.'))):
            raise PeerError('请输入电脑 IP 或主机名，电脑连接使用 TCP 47993')
        return value
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback:
        raise PeerError('请输入另一台电脑的地址')
    return str(ip)


def discover(local, timeout=2):
    nonce = os.urandom(lan_discovery.NONCE_BYTES)
    found = set()
    end = time.monotonic() + timeout
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(.25)
        retry = 0
        while time.monotonic() < end:
            if time.monotonic() >= retry:
                sock.sendto(lan_discovery.QUERY + nonce, ('255.255.255.255', lan_discovery.PORT))
                retry = time.monotonic() + .7
            try:
                reply, (host, port) = sock.recvfrom(128)
            except (socket.timeout, ConnectionResetError):
                continue
            if port == lan_discovery.PORT and host not in local and reply == lan_discovery.RESPONSE + nonce:
                found.add(host)
    return sorted(found)


def _unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise PeerError('远端消息含有重复字段')
    return value


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError()
    return left


def _query_targets(endpoint, deadline, cancelled):
    """A slow system resolver must not hold the one foreground probe slot forever."""
    host, port = endpoint
    try:
        ipaddress.ip_address(host)
        return [endpoint]
    except ValueError:
        pass
    done = threading.Event()
    targets = []
    errors = []

    def resolve():
        # Resolution alone may outlive a cancelled query. Only the original
        # worker can open a socket, after rechecking the current binding.
        try:
            for _, _, _, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
                ip = address[0]
                if len(address) > 3 and address[3]:
                    ip += '%' + str(address[3])
                if (ip, port) not in targets:
                    targets.append((ip, port))
        except (OSError, ValueError) as error:
            errors.append(error)
        finally:
            done.set()

    threading.Thread(target=resolve, daemon=True, name='Handy status lookup').start()
    while not done.wait(min(.05, _remaining(deadline))):
        if cancelled.is_set():
            raise PeerError('已取消')
    if errors:
        raise errors[0]
    if not targets:
        raise socket.gaierror()
    return targets


class Channel:
    def __init__(self, sock, *, traffic=None):
        self.sock = sock
        self.traffic = traffic
        self.codec = self.nonce = None
        self.deadline = None
        self.dict_tiles = False
        self.device_hints = False

    def __enter__(self):
        return self

    def __exit__(self, exception, value, tb):
        try:
            if exception is None and self.sock.fileno() >= 0:
                self.sock.settimeout(.5 if self.deadline is None else min(.5, _remaining(self.deadline)))
                self.sock.unwrap().close()
        except (OSError, ValueError):
            pass
        finally:
            self.sock.close()

    def exact(self, length):
        data = bytearray()
        while len(data) < length:
            if self.deadline is not None:
                self.sock.settimeout(_remaining(self.deadline))
            block = self.sock.recv(length - len(data))
            if not block:
                raise StreamLost('对方已断开连接')
            data.extend(block)
            if self.traffic is not None:
                self.traffic.record(received=len(block))
        return bytes(data)

    @staticmethod
    def encode(value):
        raw = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
        if len(raw) > 32768:
            raise PeerError('单次内容过长，请分批发送')
        return LENGTH.pack(len(raw) + 1) + b'J' + raw

    def send(self, value):
        packet = self.encode(value)
        if self.deadline is not None:
            self.sock.settimeout(_remaining(self.deadline))
        self.sock.sendall(packet)
        if self.traffic is not None:
            self.traffic.record(sent=len(packet))

    def packet(self):
        length, = LENGTH.unpack(self.exact(4))
        limit = 32769 if self.codec in ('files-v1', 'files-v2', device_names.CODEC, pc_pairing.CLIPBOARD_SYNC,
                                        pc_pairing.DESKTOP_RELEASE, *pc_pairing.DESKTOP_QUERIES) else MAX_FRAME + 1
        if self.codec == pc_pairing.MICROPHONE:
            limit = 129 if self.nonce is not None else 1025
        if not 2 <= length <= limit:
            raise PeerError('远端数据长度异常')
        # The desktop codec is set only after the pinned hello. The first
        # response to the signed display request is the only conflict offer.
        raw = self.exact(length)
        if self.codec == pc_pairing.MICROPHONE:
            if raw[:1] != b'J' or b'\0' in raw:
                raise PeerError('麦克风握手消息无效')
            raw[1:].decode('utf-8')
        if self.codec == pc_pairing.CLIPBOARD_SYNC:
            if raw[:1] != b'J' or b'\0' in raw:
                raise PeerError('剪贴板消息无效')
            raw[1:].decode('utf-8')  # Do not accept an implicitly detected UTF-16/32 packet.
        return self.decode(raw, desktop_offer=self.codec in ('adaptive-v3', 'adaptive-v4'),
                           nonce=self.nonce)

    @staticmethod
    def decode(raw, *, desktop_stream=False, desktop_offer=False, nonce=None):
        kind = raw[:1]
        if kind in (b'F', b'V', b'H'):
            return kind, raw[1:]
        if kind != b'J' or len(raw) > 32769:
            raise PeerError('未知的远端数据类型')
        value = json.loads(raw[1:], object_pairs_hook=_unique_fields)
        if not isinstance(value, dict) or not isinstance(value.get('type'), str):
            raise PeerError('无效的远端消息')
        if value['type'] == 'error':
            code, reason = value.get('code'), value.get('message')
            if type(code) is not int or code >= 0:
                raise PeerError('无效的远端错误码')
            if code == -2 and reason == 'Invalid PC identity':
                raise LegacyFiles(MESSAGES[code])
            if code == -2:
                raise AuthorizationRequired(MESSAGES[code])
            if code == -3:
                detail = value.get('reason') if desktop_offer else None
                if detail == 'host_locked':
                    raise HostLocked('暂时无法接入这台 Mac')
                if not isinstance(detail, str):
                    detail = None
                # Legacy hosts omit reason, including during a delayed key
                # release. An explicit unknown value never implies a retry.
                releasing = desktop_offer and ('reason' not in value or detail == 'desktop_transition')
                token = value.get('release')
                if (detail not in ('desktop_active', 'desktop_paused')
                        or set(value) != {'type', 'code', 'reason', 'release'}
                        or not isinstance(token, str) or token == nonce
                        or not re.fullmatch('[A-Za-z0-9_-]{43}', token)):
                    token = None
                raise SessionBusy(DESKTOP_CONFLICTS.get(detail, MESSAGES[code]),
                                  possible_release=releasing, token=token, nonce=nonce, reason=detail)
            if code == -4:
                raise AccessRevoked(MESSAGES[code])
            if code == -6:
                raise _InputUnavailable(MESSAGES[code])
            if code == -7:
                if reason in ('read_only', 'root_unavailable'):
                    raise AccessRevoked(FILE_ERRORS[reason])
                # File operations share -7. Only an established desktop can
                # report the heartbeat failure or its code-only equivalent.
                if desktop_stream and reason == 'Office peer heartbeat timed out':
                    raise StreamLost('远端桌面心跳超时，连接已中断')
                if desktop_stream and set(value) == {'type', 'code'}:
                    raise StreamLost('远端桌面连接已中断')
                if isinstance(reason, str) and reason in FILE_ERRORS:
                    raise RemoteRejection(FILE_ERRORS[reason])
            raise RemoteRejection(MESSAGES.get(code, '远端操作失败'))
        if value['type'] == 'display_paused':
            if not desktop_stream or set(value) != {'type', 'paused'} or type(value['paused']) is not bool:
                raise PeerError('无效的画面暂停确认')
        elif desktop_stream:
            if value['type'] in ('stop', 'disconnect'):
                if value == {'type': 'disconnect', 'reason': 'desktop_replaced'}:
                    raise DesktopReplaced('另一台设备已接管桌面')
                raise DesktopEnded('对方已结束远程桌面')
            if value['type'] not in ('ping', 'status', 'state', 'keepalive'):
                raise PeerError('收到不支持的桌面控制消息')
        return kind, value

    def duplex(self, take_commands, cancelled, wake=None, can_read=None, *,
               desktop_stream=False, on_partial=None):
        """One TLS owner. Pause reads under decoder pressure, never input writes."""
        received = bytearray()
        outgoing = b''
        writing_pause = False
        traffic = self.traffic
        counted = 0
        media_started = None
        last = time.monotonic()
        sock = self.sock
        sock.setblocking(False)
        while not cancelled.is_set():
            # Check outbound work between parsed packets, including packets
            # already present in one recv(). Never discard H.264/PNG dependencies.
            allowed = can_read is None or can_read()
            # Process a complete, buffered control message before another
            # write. Otherwise a reset on that write can hide a stop or
            # revocation and wrongly trigger an automatic reconnect.
            packet = None
            if len(received) >= 4 and (allowed or (desktop_stream and received[4:5] == b'J')):
                length, = LENGTH.unpack_from(received)
                if not 2 <= length <= MAX_FRAME + 1:
                    raise PeerError('远端数据长度异常')
                if self.codec == 'input-v1' and (length > 32769 or (len(received) >= 5 and received[4:5] != b'J')):
                    raise PeerError('独立输入通道收到无效数据')
                if (traffic is not None or on_partial is not None) and len(received) >= 5:
                    # Reuse the framing cursor, never buffer a second image.
                    # Count the header once its type is known, then each prefix
                    # just once across short reads, wakeups and partial writes.
                    progress = min(len(received), length + 4)
                    if progress > counted:
                        is_media = received[4] in b'FVH'
                        if on_partial is not None and is_media and progress < length + 4:
                            if not counted:
                                media_started = last
                            # Only the current incomplete packet. Release the
                            # view before the next read can resize the buffer.
                            with memoryview(received)[5:] as prefix:
                                on_partial(bytes(received[4:5]), prefix, length - 1, last - media_started)
                        if traffic is not None:
                            if is_media and not counted:
                                traffic.begin(buffered=len(received))  # Older hosts may omit state.
                            traffic.record(media=progress - counted if is_media else 0,
                                           unclassified=len(received) - progress)
                        counted = progress
                if len(received) >= length + 4:
                    packet = self.decode(bytes(received[4:4+length]), desktop_stream=desktop_stream)
                    if self.codec == 'input-v1':
                        kind, reply = packet
                        if kind != b'J' or reply.get('type') != 'ping':
                            raise PeerError('独立输入通道响应异常')
                        if set(reply) != {'type'} and (
                                set(reply) != {'type', 'fence'} or not isinstance(reply['fence'], str)
                                or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', reply['fence'])):
                            raise PeerError('独立输入通道确认无效')
                    elif desktop_stream and packet[0] == b'J' and 'fence' in packet[1]:
                        raise PeerError('错误的显示确认通道')
                    del received[:4+length]
                    counted = 0
            complete = packet is not None
            if (complete and desktop_stream and packet[0] == b'J'
                    and packet[1]['type'] in ('state', 'display_paused')):
                # Apply display transitions before taking another command. A
                # buffered receipt cannot acknowledge a request still queued.
                if packet[1]['type'] == 'display_paused':
                    if self.codec not in ('adaptive-v3', 'adaptive-v4'):
                        raise PeerError('错误的画面暂停确认通道')
                    if outgoing and writing_pause:
                        raise PeerError('画面暂停请求尚未发出')
                if traffic is not None and packet[1]['type'] == 'state':
                    traffic.begin(buffered=len(received))
                yield packet
                continue
            if not outgoing:
                commands = take_commands()
                # Desktop ends a write batch at the pause request. A reply
                # before the final byte cannot be for that transition.
                writing_pause = bool(commands and commands[-1]['type'] == 'display_pause')
                outgoing = b''.join(self.encode(event) for event in commands)
                if traffic is not None and outgoing:
                    traffic.record(pending=len(outgoing))
            signal = wake.reader if wake is not None else None
            watch = [sock] if allowed and not complete else []
            if signal is not None:
                watch.append(signal)
            pending = allowed and not complete and sock.pending()
            if not watch and not outgoing and not complete:
                cancelled.wait(.006)
                continue
            readable = writable = ()
            if not complete or outgoing:
                timeout = 0 if pending or complete else (.2 if signal is not None else .006)
                readable, writable, _ = select.select(watch, [sock] if outgoing else [], [], timeout)
            if cancelled.is_set():
                return  # A concurrent shutdown also makes the socket writable.
            if signal in readable:
                wake.drain()
            if writable:
                try:
                    sent = sock.send(outgoing)
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                    pass
                else:
                    if not sent:
                        raise StreamLost('无法发送控制消息')
                    outgoing = outgoing[sent:]
                    if traffic is not None:
                        traffic.record(sent=sent, pending=len(outgoing))
            if time.monotonic() - last > STREAM_TIMEOUT:
                raise StreamLost('远端长时间没有响应，连接已断开')
            if complete:
                yield packet
                continue
            if not (sock in readable or pending):
                continue
            try:
                chunk = sock.recv(65536)
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                continue
            if not chunk:
                raise StreamLost('对方已断开连接')
            last = time.monotonic()
            received.extend(chunk)
            if traffic is not None:
                traffic.record(received=len(chunk), unclassified=len(received) - counted)

    def receive(self, *expected):
        kind, value = self.packet()
        if kind != b'J' or value['type'] not in expected:
            raise PeerError('远端响应异常')
        return value


def safe_name(name):
    if not files._valid_name(name):
        raise PeerError('文件名不受支持')
    return name


def size_of(size):
    if type(size) is not int or not 0 <= size < 2**63:
        raise PeerError('无效的文件大小')
    return size


def _local_snapshot(data):
    """Detect key replacement even for visitors using a fresh session key."""
    try:
        return pc_pairing.public_id(pc_pairing.identity(data, create=False))
    except FileNotFoundError:
        return None


class _Visit:
    """Window-owned authority. Auxiliary requests never consult a new pairing."""
    def __init__(self, peer, key, local_id, previous_pin):
        self.data = peer.data
        self.endpoint = peer.address, peer.port
        self.pin, self.public_id = peer.fingerprint, peer.public_id
        self.previous_pin, self.local_id = previous_pin, local_id
        self._key = key
        self._desktop = False
        self._children = weakref.WeakSet()

    def borrow(self):
        """Create an independent channel. Cancelling it cannot cancel the owner."""
        peer = Peer(self.data, *self.endpoint)
        peer.visit, peer.temporary = self, True
        peer.expected_pin, peer.expected_public_id = self.pin, self.public_id
        with pc_pairing.LOCK:
            if self._key is None:
                peer.cancelled.set()
            else:
                self._children.add(peer)
        return peer

    def key(self, peer, codec, previous_pin):
        with pc_pairing.LOCK:
            self.check(peer, previous_pin, _local_snapshot(self.data))
            if codec in ('adaptive-v3', 'adaptive-v4'):
                if not peer._owns_visit or self._desktop:
                    raise PeerError('临时访问已使用，请重新申请')
                self._desktop = True
            elif codec in ('input-v1', 'clipboard-v1'):
                if not self._desktop or peer._owns_visit:
                    raise PeerError('请在当前临时桌面中操作')
            elif codec not in ('files-v1', 'files-v2'):
                raise PeerError('本次临时访问不支持该操作')
            return self._key

    def check(self, peer, previous_pin, current):
        if self._key is None:
            raise PeerError('本次临时访问已结束')
        if (peer.data != self.data or (peer.address, peer.port) != self.endpoint
                or previous_pin != self.previous_pin or current != self.local_id):
            raise IdentityChanged('临时访问的目标或设备记录已变化，请重新申请')

    def close_files(self):
        # An auxiliary file browser does not own the connected desktop.
        if not self._desktop:
            self.close()

    def close(self):
        with pc_pairing.LOCK:
            self._key = None
            children = list(self._children)
            self._children.clear()
        for child in children:
            child.cancel()


class Peer:
    """One operation at a time per instance. Pin is never replaced on failure."""
    def __init__(self, data, address, port=PORT, *, resume_pin=None, temporary=False):
        self.temporary = self._explicit_guest = temporary
        self.visit = None
        self._owns_visit = False
        self.data, self.address, self.port = Path(data), address, port
        self.resume_pin = resume_pin
        self.expected_pin = None  # Set by the originating desktop or file window, never by the peer.
        self.fingerprint = None
        self.public_id = self.renewal = None
        self.phase = ''
        self.on_stage = None
        self.book = self.data / 'pc-peers.json'
        self.sock = None
        self.input_peer = None
        self.expected_public_id = None
        self._approval = None
        self.cancelled = threading.Event()

    def cancel(self):
        self.cancelled.set()
        if self._owns_visit:
            self.visit.close()
        if self.input_peer is not None:
            self.input_peer.cancel()
        sock = self.sock
        if sock is not None:
            try:
                # Wake blocked I/O without mutating the worker-owned SSL state.
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except OSError:
                pass

    def stage(self, name):
        self.phase = name
        if self.on_stage is not None:
            self.on_stage(name)

    def connect_input(self, session, *, traffic=None):
        """Bind a fresh TLS owner to exactly this pinned desktop and local key."""
        if (not self.fingerprint or not self.public_id or self.input_peer is not None
                or self.cancelled.is_set()):
            raise PeerError('当前桌面无法绑定输入通道')
        side = self.input_peer = (self.visit.borrow() if self.visit else
                                  Peer(self.data, self.address, self.port))
        side.expected_pin = self.fingerprint
        side.expected_public_id = self.public_id
        if self.cancelled.is_set():
            side.cancel()
        return side.connect('input-v1', session=session, traffic=traffic)

    def microphone_peer(self):
        """Separate TLS owner. Muting never tears down video, clipboard or input."""
        if (self.cancelled.is_set() or self.temporary or self.visit or self._explicit_guest
                or not self.fingerprint or not self.public_id or self.input_peer is None
                or self.input_peer.cancelled.is_set()):
            raise PeerError('麦克风需要已配对的桌面和键鼠权限')
        side = Peer(self.data, self.address, self.port)
        side.expected_pin, side.expected_public_id = self.fingerprint, self.public_id
        return side

    def _check_binding(self, endpoint, pin, public_id):
        with pc_pairing.LOCK:
            try:
                current = (pc_pairing.read_map(self.book).get(self.address), _local_snapshot(self.data))
            except (OSError, ValueError, RecursionError) as exc:
                raise IdentityChanged('设备记录已变化，请重新连接') from exc
            if (self.cancelled.is_set() or endpoint != (self.address, self.port)
                    or current != (pin, public_id) or not public_id):
                raise IdentityChanged('配对目标或设备记录已变化，请重新连接')

    def _desktop_query(self, pin, offer=None):
        """One fresh, bound, read-only connection. No pair, visit, fallback or admission."""
        if (self.phase or self.sock is not None or self.cancelled.is_set() or self.temporary
                or self.visit or self._approval or self.renewal or self.resume_pin
                or self.expected_pin not in (None, pin)):
            raise PeerError('请从已配对设备重新检查')
        if not isinstance(pin, str) or not re.fullmatch('[0-9a-f]{64}', pin):
            raise IdentityChanged('设备证书记录异常')
        if (type(self.port) is not int or not 1 <= self.port <= 65535
                or not isinstance(self.address, str)):
            raise PeerError('无效的设备地址')
        try:
            ip = ipaddress.ip_address(self.address)
        except ValueError:
            if address_of(self.address) != self.address:
                raise PeerError('设备地址已变化')
        else:
            if ip.is_unspecified or ip.is_multicast:
                raise PeerError('无效的设备地址')
        self.expected_pin = pin
        endpoint = self.address, self.port
        codec = pc_pairing.DESKTOP_STATUS
        if offer is not None:
            if self.expected_public_id not in (None, offer.public_id):
                raise IdentityChanged('本机设备身份已变化')
            self.expected_public_id = offer.public_id
            codec = pc_pairing.DESKTOP_OWNER
        try:
            with self.connect(codec, release=offer, _query=True) as channel:
                reply = channel.receive('desktop_status' if offer is None else 'desktop_owner')
                _remaining(channel.deadline)
        except _QueryUnsupported:
            # An older pinned host can still issue a valid legacy offer.
            reply = None
        self._check_binding(endpoint, pin, self.public_id)
        if offer is not None:
            offer.peek(self)
        return reply

    def desktop_status(self, pin):
        """Return a display hint only. A successful observation grants no access."""
        if not pin:
            return 'unpaired'
        try:
            reply = self._desktop_query(pin)
            if reply is None or set(reply) != {'type', 'state'}:
                return 'unknown'
            state = reply['state']
            if state in ('desktop_active', 'desktop_paused'):
                return 'controlled'
            if state == 'host_locked':
                return 'locked'
            if state == 'idle':
                return 'idle'
            return 'busy' if isinstance(state, str) and state in DESKTOP_CONFLICTS else 'unknown'
        except (AuthorizationRequired, LegacyFiles):
            return 'unpaired' if self.phase in ('identity', 'auth') else 'unknown'
        except (AccessRevoked, _InputUnavailable):
            return 'restricted' if self.phase == 'auth' else 'unknown'
        except PermissionError:
            return 'restricted'
        except IdentityChanged:
            return 'unknown' if self.cancelled.is_set() else 'identity_changed'
        except TimeoutError:
            return 'unknown' if self.cancelled.is_set() else 'offline'
        except (PeerError, ssl.SSLError, ValueError, KeyError, RecursionError):
            return 'unknown'
        except OSError:
            return 'offline' if not self.cancelled.is_set() and self.phase in ('tcp', 'hello', 'auth') else 'unknown'

    def desktop_owner(self, offer):
        """Read a name for this alert only. A stale or ambiguous reply stops takeover."""
        if not isinstance(offer, DesktopOffer):
            raise PeerError('请从当前桌面占用提示重新检查')
        try:
            reply = self._desktop_query(offer.fingerprint, offer)
            if reply is None:
                return '另一台设备'
            if set(reply) != {'type', 'controller_name'} or not isinstance(reply['controller_name'], str):
                raise PeerError('无效的桌面状态')
            return pc_pairing.desktop_owner_name(reply['controller_name']) or '另一台设备'
        except IdentityChanged:
            offer.discard()
            raise
        except (OSError, PeerError, ValueError, KeyError, RecursionError):
            offer.discard()
            raise PeerError('配对、权限或桌面状态已变化，请重新连接') from None

    def release_desktop(self, offer):
        """Fresh, pinned TLS, one signed request and one exact acknowledgement."""
        if self.sock is not None or self.phase or not isinstance(offer, DesktopOffer):
            raise PeerError('请从当前桌面占用提示重新检查')
        self.expected_pin, self.expected_public_id = offer.fingerprint, offer.public_id
        try:
            with self.connect(pc_pairing.DESKTOP_RELEASE, release=offer) as channel:
                if channel.receive('desktop_released') != {'type': 'desktop_released'}:
                    raise PeerError('无效的断开确认')
                offer.validate(self)
                self._check_binding((offer.address, offer.port), offer.fingerprint, offer.public_id)
        except IdentityChanged:
            raise
        except RemoteRejection:
            raise PeerError('配对、权限或桌面状态已变化，请重新连接') from None
        except (OSError, PeerError, ValueError, KeyError):
            raise PeerError('未能确认断开结果，请重新检查桌面状态') from None

    def connect(self, codec, progress=lambda note: None, *, traffic=None, split=False, session=None,
                dict_tiles=False, device_hints=False, release=None, _query=False):
        if self.cancelled.is_set():
            raise PeerError('已取消')
        if (codec in pc_pairing.DESKTOP_QUERIES) != _query or (_query and (
                not self.expected_pin or self.phase or self.sock is not None or self.temporary
                or self.visit or self._approval or self.renewal or self.resume_pin)):
            raise PeerError('仅可检查已绑定的设备')
        deadline = time.monotonic() + DESKTOP_QUERY_TIMEOUT if _query else None
        if dict_tiles and not (split and codec == 'adaptive-v3'):
            raise PeerError('仅双通道显示连接支持压缩图块协商')
        if split and codec != 'adaptive-v3':
            raise PeerError('当前连接不支持双通道协商')
        if device_hints and codec != 'adaptive-v3':
            raise PeerError('仅桌面连接支持设备外观协商')
        if (codec in (pc_pairing.DESKTOP_RELEASE, pc_pairing.DESKTOP_OWNER)) != (release is not None):
            raise PeerError('桌面断开需要当前授权和确认')
        syncing = codec == pc_pairing.CLIPBOARD_SYNC
        mic = codec == pc_pairing.MICROPHONE
        if (codec == 'input-v1' or syncing or mic) != (session is not None):
            raise PeerError('输入通道缺少有效的画面绑定')
        if mic:
            if (not self.expected_pin or not self.expected_public_id or self.temporary or self.visit
                    or self.phase or self.sock is not None or self._approval or self.renewal or self.resume_pin
                    or self._explicit_guest or not ssl.HAS_ALPN or not isinstance(session, str)
                    or not re.fullmatch('[A-Za-z0-9_-]{43}', session)):
                raise PeerError('麦克风需要已绑定的常规桌面')
            deadline = time.monotonic() + 6
        if syncing and (not self.expected_pin or not self.expected_public_id or self.temporary or self.visit
                        or self.phase or self.sock is not None or self._approval or self.renewal or self.resume_pin):
            raise PeerError('剪贴板同步需要已绑定的常规桌面')
        if release is not None:
            session = release.peek(self) if _query else release.take(self)
        endpoint = self.address, self.port
        if self._approval is not None and endpoint != self._approval[0]:
            raise IdentityChanged('配对目标已变化，请重新连接')
        self.stage('identity')
        try:
            pin = pc_pairing.read_map(self.book).get(self.address)
        except (OSError, ValueError, RecursionError) as error:
            if _query:
                raise IdentityChanged('设备证书记录异常') from error
            raise
        if _query and pin is None:
            raise AuthorizationRequired('请先完成电脑授权')
        if pin is not None and (not isinstance(pin, str) or not re.fullmatch('[0-9a-f]{64}', pin)):
            raise IdentityChanged('设备证书记录异常，已停止连接，请核实设备')
        previous_pin = pin
        visit = self.visit
        if visit:
            if self.renewal or self.resume_pin:
                raise PeerError('临时访问不支持自动重连')
            key = visit.key(self, codec, previous_pin)
            pin = visit.pin
        elif self.temporary and (codec != 'pair' or self.renewal or self.resume_pin):
            raise PeerError('请先申请临时访问')
        if self._approval is not None and pin != self._approval[1]:
            raise IdentityChanged('配对证书记录已变化，请重新连接')
        if self.expected_pin is not None and (pin != self.expected_pin or codec == 'pair'):
            raise IdentityChanged('目标或证书记录已变化，请重新连接')
        files_channel = codec in ('files-v1', 'files-v2')
        if files_channel and self.fingerprint is not None and pin != self.fingerprint:
            raise IdentityChanged('文件连接的证书记录已变化，请重新连接')
        if self.resume_pin is not None and (codec != 'adaptive-v3' or pin != self.resume_pin
                                            or not (self.data/'credentials'/'pc-client.key').is_file()):
            raise PeerError('设备或授权记录已变化，请手动连接')
        if self.renewal is not None and (codec not in ('pair','adaptive-v3') or
                                         (self.address, pin) != self.renewal[:2]):
            raise PeerError('目标或证书记录已变化，请重新连接')
        if codec != 'pair' and not pin:
            raise PeerError('请先完成电脑授权')
        try:
            if visit is not None:
                local_id = visit.local_id
            elif self._explicit_guest:
                # No private key or peer record is written for a guest request.
                local_id = _local_snapshot(self.data)
                key = pc_pairing.Ed25519PrivateKey.generate()
            else:
                key = pc_pairing.identity(self.data, create=codec == 'pair' and self.renewal is None)
                local_id = pc_pairing.public_id(key)
        except FileNotFoundError as error:
            raise IdentityChanged('本机设备身份缺失，请核实设备后手动重新授权') from error
        except (OSError, ValueError) as error:
            if _query:
                raise IdentityChanged('本机设备身份异常') from error
            raise
        public_id = pc_pairing.public_id(key)
        if ((self._approval is not None and public_id != self._approval[2])
                or (self.expected_public_id is not None and public_id != self.expected_public_id)
                or (files_channel and self.public_id is not None and public_id != self.public_id)):
            raise IdentityChanged('本机设备身份已变化，请重新连接')
        self.public_id = public_id
        if self.renewal is not None and self.public_id != self.renewal[2]:
            raise PeerError('本机设备身份已变化，请重新连接')
        def verify_context():
            # Never continue a request after cancellation, address edits, a
            # different pairing, or replacement of this controller's key.
            if self.cancelled.is_set():
                raise PeerError('已取消')
            with pc_pairing.LOCK:
                try:
                    peers = pc_pairing.read_map(self.book)
                    current = _local_snapshot(self.data)
                    if visit:
                        visit.check(self, peers.get(self.address), current)
                except (OSError, ValueError) as exc:
                    raise IdentityChanged('设备记录已变化，请重新连接') from exc
                if ((self.address, self.port) != endpoint or peers.get(self.address) != previous_pin
                        or current != local_id or self.visit is not visit):
                    raise IdentityChanged('配对目标或设备记录已变化，请重新连接')
                return peers

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        offers = [device_names.ALPN] if codec == device_names.CODEC else []
        if _query:
            if not ssl.HAS_ALPN:
                raise _QueryUnsupported()
            offers = [pc_pairing.DESKTOP_STATUS_ALPN]
        if dict_tiles:
            if device_hints:
                offers.append(device_profiles.PC_TILES)
            offers.append(PC_TILES_ALPN)
        if split or syncing or mic or codec in ('adaptive-v4', 'input-v1'):
            if device_hints:
                offers.append(device_profiles.PC_SPLIT)
            offers.append(PC_SPLIT_ALPN)
        if device_hints:
            offers.append(device_profiles.V3)
        if offers and ssl.HAS_ALPN:
            context.set_alpn_protocols(offers)
        context.check_hostname = False
        # Self-signed receiver. Verify the exact DER pin before signing any session.
        context.verify_mode = ssl.CERT_NONE
        self.stage('tcp')
        if (self.address, self.port) != endpoint or self.cancelled.is_set():
            raise IdentityChanged('连接已取消或目标已更改')
        if _query:
            verify_context()
            targets = _query_targets(endpoint, deadline, self.cancelled)
            for target in targets:
                verify_context()
                if release is not None:
                    release.peek(self)
                try:
                    raw = socket.create_connection(target, timeout=_remaining(deadline))
                    break
                except OSError:
                    if target == targets[-1]:
                        raise
        else:
            raw = socket.create_connection(endpoint, timeout=_remaining(deadline) if mic else 8)
        with raw:
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock = self.sock = context.wrap_socket(raw, do_handshake_on_connect=False)
        try:
            if self.cancelled.is_set():
                raise PeerError('已取消')
            self.stage('tls')
            if _query or mic:
                sock.settimeout(_remaining(deadline))
            try:
                sock.do_handshake()
            except ssl.SSLError as exc:
                if _query and getattr(exc, 'reason', None) in ('TLSV1_ALERT_NO_APPLICATION_PROTOCOL',
                                                               'NO_APPLICATION_PROTOCOL'):
                    raise _QueryUnsupported() from None
                raise
            fingerprint = hashlib.sha256(sock.getpeercert(True)).hexdigest()
            self.stage('certificate')
            if pin is not None and fingerprint != pin:
                raise CertificateChanged(pin, fingerprint)
            self.fingerprint = fingerprint
            local = self.data / 'credentials' / 'cert.pem'
            if local.exists() and hashlib.sha256(ssl.PEM_cert_to_DER_cert(local.read_text())).hexdigest() == fingerprint:
                raise PeerError('无法连接本机，请选择另一台电脑')
            channel = Channel(sock, traffic=traffic if syncing or mic or codec in ('adaptive-v3', 'adaptive-v4', 'input-v1') else None)
            if syncing:
                channel.codec = codec
            if mic:
                if sock.selected_alpn_protocol() != PC_SPLIT_ALPN:
                    raise PeerError('麦克风通道协商失败')
                channel.codec, channel.deadline = codec, deadline
            if _query:
                if sock.selected_alpn_protocol() != pc_pairing.DESKTOP_STATUS_ALPN:
                    raise _QueryUnsupported()
                channel.codec, channel.deadline = codec, deadline
            elif release is not None:
                channel.codec = codec
                sock.settimeout(5)
            if codec == device_names.CODEC:
                channel.codec = codec
                if not ssl.HAS_ALPN or sock.selected_alpn_protocol() != device_names.ALPN:
                    raise NameUnsupported('对方版本暂不支持同步设备名称')
            self.stage('hello')
            hello = channel.receive('hello')
            if self.cancelled.is_set() or hello.get('host') != fingerprint:
                raise PeerError('接收端身份验证失败或连接已取消')
            if (_query or mic or release is not None) and (set(hello) != {'type', 'host', 'nonce'}
                    or not isinstance(hello.get('nonce'), str)
                    or not re.fullmatch('[A-Za-z0-9_-]{43}', hello['nonce'])
                    or mic and hello['nonce'] == session
                    or release is not None and hello['nonce'] in (session, release.nonce)):
                raise PeerError('无效的主机验证消息')
            if offers:
                selected = sock.selected_alpn_protocol() if ssl.HAS_ALPN else None
                # Absence on the first, verified connection is the only legacy
                # path. No second proof or downgrade after a failed attempt.
                if ((selected is not None and selected not in offers)
                        or (selected is None and codec != 'adaptive-v3')):
                    raise PeerError('独立输入通道协商失败')
                channel.device_hints = selected in (device_profiles.PC_TILES, device_profiles.PC_SPLIT,
                                                    device_profiles.V3)
                channel.dict_tiles = selected in (PC_TILES_ALPN, device_profiles.PC_TILES)
                if split and selected not in (None, device_profiles.V3):
                    codec = 'adaptive-v4'
            channel.codec, channel.nonce = codec, hello['nonce']
            verify_context()
            name = None
            if _query or mic:
                name = 'Handy Windows'
            elif self._explicit_guest or visit is not None:
                name = pc_pairing.WINDOWS_GUEST
            elif codec == 'pair':
                name = (pc_pairing.WINDOWS_NAME_PREFIX + pc_pairing.windows_name())[:63].rstrip()
            auth = pc_pairing.proof(key, fingerprint, channel.nonce, codec, session=session, name=name)
            self.stage('pair' if codec == 'pair' else 'auth')
            if codec == 'pair':
                progress('请在对方电脑核对 ' + pc_pairing.check_code(auth) + ' 并点击允许')
            if _query:
                verify_context()
                if release is not None:
                    release.peek(self)
            elif release is not None:
                sock.settimeout(5)
                verify_context()
                release.validate(self)
            elif mic:
                verify_context()
            elif syncing or codec in ('input-v1', device_names.CODEC):
                sock.settimeout(8)
            else:
                sock.settimeout(100 if codec == 'pair' else 35)
            channel.send(auth)
            if mic:
                if channel.receive('mic_ready') != {'type': 'mic_ready'}:
                    raise PeerError('麦克风通道确认无效')
                verify_context()
                _remaining(deadline)
                channel.deadline = None
                sock.settimeout(.06)
            elif codec == 'input-v1':
                if channel.receive('input_ready') != {'type': 'input_ready'}:
                    raise PeerError('独立输入通道确认无效')
            elif codec == 'pair':
                result = channel.receive('paired', 'denied')
                if result['type'] != 'paired':
                    if result.get('reason') == 'temporary_required':
                        raise PeerError('请让对方在「共享本机」开启临时共享，然后再试')
                    raise PeerError('授权被拒绝、已超时或有重复请求')
                if (set(result) - {'type', 'temporary'}
                        or type(result.get('temporary', False)) is not bool):
                    raise PeerError('临时授权标记无效，请重新核对')
                with pc_pairing.LOCK:
                    peers = verify_context()
                    if self._explicit_guest or result.get('temporary'):
                        self.visit = _Visit(self, key, local_id, previous_pin)
                        self.temporary = self._owns_visit = True
                        if self.cancelled.is_set():
                            self.visit.close()
                            raise PeerError('已取消')
                        self.renewal = None
                    elif pin is None:
                        peers[self.address] = fingerprint
                        pc_pairing.write_map(self.book, peers)
                    # Automatic display/files follow-up uses exactly this approval.
                    self._approval = (endpoint, fingerprint, public_id)
            elif codec == 'files-v1':
                channel.receive('files')
            elif codec == 'files-v2':
                files_hello = channel.receive('files')
                if (set(files_hello) != {'type','scope','writable'} or
                        files_hello['scope'] not in ('device','transfer') or type(files_hello['writable']) is not bool):
                    raise PeerError('无效的远端文件权限')
                channel.file_scope = files_hello['scope']
                channel.file_write = files_hello['writable']
            elif codec == 'clipboard-v1':
                if channel.receive('clipboard') != {'type': 'clipboard'}:
                    raise PeerError('剪贴板授权响应无效')
            return channel
        except BaseException:
            sock.close()
            raise

    def device_name(self, pin):
        """Only called by the successful session. No pairing or legacy fallback."""
        from windows.device_directory import Session
        if not pin or not self.expected_public_id or self.expected_pin not in (None, pin):
            raise IdentityChanged('请先完成设备连接')
        self.expected_pin = pin

        def verify():
            if (self.cancelled.is_set() or pc_pairing.read_map(self.book).get(self.address) != pin
                    or pc_pairing.public_id(pc_pairing.identity(self.data, create=False)) != self.expected_public_id):
                raise IdentityChanged('设备记录已变化，请重新连接')

        with self.connect(device_names.CODEC) as channel:
            with pc_pairing.LOCK:
                verify()
                link = Session(self.data, 'host:' + pin, self.address, pin, channel.nonce, server=False)
            channel.send(link.hello())
            hello = channel.receive('name_hello')
            with pc_pairing.LOCK:
                verify()
                link.accept(hello)
                outgoing = link.packet()
            channel.send(outgoing)
            incoming = channel.receive('name_sync')
            with pc_pairing.LOCK:
                verify()
                link.receive(incoming)
                confirmation = link.confirmation()
            channel.send(confirmation)
            if channel.receive('name_done') != {'type': 'name_done'}:
                raise PeerError('设备名称同步未完成')
            with pc_pairing.LOCK, device_names._LOCK, device_names._store(self.data) as db:
                verify()
                result = device_names._get(db, link.key)
                if link.denied:
                    return device_names.Profile(result.name, result.revision, False, 'denied')
                return result

    def prepare(self, progress, renew=False):
        if self.temporary or renew or self.address not in pc_pairing.read_map(self.book):
            with self.connect('pair', progress):
                pass
            progress('已获临时授权，仅本次有效…' if self.temporary else '已获授权，正在建立加密连接…')

    def roots(self):
        with self.connect('files-v2') as channel:
            channel.send({'type': 'roots'})
            result, seen = [], set()
            while len(result) <= 64:
                try:
                    entry = channel.receive('root', 'end')
                except LegacyFiles as exc:
                    # A successful v2 handshake precludes any legacy fallback.
                    raise RemoteRejection('远端拒绝读取文件位置') from exc
                if entry['type'] == 'end':
                    if entry.get('more') is not False or not seen:
                        raise PeerError('远端文件位置不完整，请刷新')
                    return tuple(result)
                key, name, writable = entry.get('id'), entry.get('name'), entry.get('writable')
                if (set(entry) != {'type','id','name','writable'} or not files._valid_location(key, [])
                        or key in seen or not isinstance(name, str) or not 1 <= len(name) <= 255
                        or any(unicodedata.category(c).startswith('C') for c in name)
                        or type(writable) is not bool or (writable and not channel.file_write)
                        or (key != 'transfer' and channel.file_scope != 'device')):
                    raise PeerError('远端文件位置无效')
                seen.add(key)
                result.append(FileRoot(key,name,writable))
            raise PeerError('远端文件位置过多')

    def places(self, *, legacy=True):
        """Start on the host's volumes without listing or selecting a default folder."""
        try:
            try:
                roots = self.roots()
            except LegacyFiles:
                if not legacy:
                    raise
                rows, more = self.listing()
                return FilePage(None, (), rows, more, True, len(rows) if more else None)
        except AuthorizationRequired:
            raise AuthorizationRequired(FILE_PERMISSION) from None
        ordered = tuple(sorted(roots, key=lambda root: root.key == 'transfer'))
        return FilePage(None, ordered, [], False, False)

    def _file_channel(self, location, *, writing=False):
        if location is None:
            return self.connect('files-v1')
        if not isinstance(location, Location):
            raise PeerError('文件位置无效')
        channel = self.connect('files-v2')
        if ((writing and not channel.file_write)
                or (location.root != 'transfer' and channel.file_scope != 'device')):
            channel.sock.close()
            raise AccessRevoked('当前目录只读或已收回，请刷新文件位置')
        return channel

    def browse(self, location=None, offset=0, *, roots=(), refresh=False):
        # Probe only on entry. Never retry a path or write on a weaker codec.
        if location is None:
            try:
                roots = self.roots()
            except LegacyFiles:
                rows, more = self.listing(offset)
                return FilePage(None, (), rows, more, True, offset + len(rows) if more else None)
            # A Mac may share only its local volumes. Choose a default on entry
            # only, never retarget a previously selected directory or a write.
            location = Location(next((r.key for r in roots if r.key == 'transfer'), roots[0].key))
        elif not roots or refresh:
            roots = self.roots()
        root = next((item for item in roots if item.key == location.root), None)
        if root is None:
            raise AccessRevoked('文件位置已收回，请刷新位置后重新选择')
        with self._file_channel(location) as ch:
            rows, more = self._listing(ch, offset, location)
            # A host can narrow the grant between the picker and this listing.
            # Prune stale rights immediately. Only a fresh roots reply can add any.
            if ch.file_scope == 'transfer':
                roots = (root,)
            if not ch.file_write:
                roots = tuple(FileRoot(r.key, r.name, False) for r in roots)
            return FilePage(location, roots, rows, more, root.writable and ch.file_write,
                            offset + len(rows) if more else None)

    def listing(self, offset=0):
        ch = self.connect('files-v1')
        with ch:
            return self._listing(ch, offset, None)

    def _listing(self, channel, offset, location):
        if type(offset) is not int or not 0 <= offset <= 2**31 - 1:
            raise PeerError('无效的文件列表位置')
        channel.send(dict(type='list', offset=offset, **(location.fields() if location else {})))
        entries, seen = [], set()
        while len(entries) <= files.PAGE_SIZE:
            entry = channel.receive(*(('file','dir','end') if location else ('file','end')))
            if entry['type'] == 'end':
                more = entry.get('more')
                if type(more) is not bool or (more and not entries):
                    raise PeerError('远端文件列表不完整，请刷新重试')
                return entries, more
            directory = entry['type'] == 'dir'
            if directory and set(entry) != {'type','name'}:
                raise PeerError('远端目录无效')
            name = safe_name(entry.get('name'))
            if name in seen:
                raise PeerError('远端文件名重复，请刷新列表')
            seen.add(name)
            entries.append((name, None if directory else size_of(entry.get('size'))))
        raise PeerError('文件列表过长')

    def upload(self, path, progress, *, waiting=None, location=None):
        """Progress counts payload bytes. Only saved(name) confirms publication."""
        path = Path(path)
        name = safe_name(path.name)
        stream, info = files._open_download(path.parent, name)
        with stream:
            channel = self._file_channel(location, writing=True)
            with channel:
                channel.send(dict(type='upload', name=name, size=info.st_size, **(location.fields() if location else {})))
                channel.receive('accept')
                digest, count = hashlib.sha256(), 0
                while count < info.st_size:
                    if self.cancelled.is_set():
                        raise PeerError('已取消上传')
                    chunk = stream.read(min(files.CHUNK, info.st_size - count))
                    if not chunk:
                        raise PeerError('传输期间文件发生变化')
                    digest.update(chunk)
                    count += len(chunk)
                    channel.sock.sendall(LENGTH.pack(len(chunk)) + chunk)
                    progress(name, count, info.st_size)
                current = os.fstat(stream.fileno())
                if current.st_size != info.st_size or current.st_mtime_ns != info.st_mtime_ns:
                    raise PeerError('传输期间文件发生变化')
                if self.cancelled.is_set():
                    raise PeerError('已取消上传')
                channel.sock.sendall(bytes(4))
                if waiting is not None:
                    waiting()
                if self.cancelled.is_set():
                    raise PeerError('已取消上传')
                # The terminator alone cannot publish the file. Once the finish
                # write starts, even a failed sendall can have reached the peer.
                try:
                    channel.send(dict(type='finish', size=count, sha256=digest.hexdigest()))
                    saved = safe_name(channel.receive('saved').get('name'))
                except RemoteRejection:
                    raise
                except (PeerError, OSError, ValueError, RecursionError):
                    raise UploadUnconfirmed(name) from None
                if not count:
                    progress(name, 0, 0)
                return saved

    def download(self, name, folder, progress, *, location=None):
        channel = self._file_channel(location)
        with channel:
            channel.send(dict(type='download', name=safe_name(name), **(location.fields() if location else {})))
            return self.read_file(channel, name, folder, progress)

    def read_file(self, channel, name, folder, progress):
        target = Path(folder) / safe_name(name)
        size = size_of(channel.receive('download')['size'])
        files._check_space(folder, size)
        digest, count = hashlib.sha256(), 0
        stream = tempfile.NamedTemporaryFile(dir=folder, prefix=files.TEMP_PREFIX, delete=False)
        try:
            with stream:
                while True:
                    length, = LENGTH.unpack(channel.exact(4))
                    if not length:
                        break
                    if length > files.CHUNK or count + length > size:
                        raise PeerError('下载长度异常')
                    chunk = channel.exact(length)
                    stream.write(chunk)
                    count += length
                    digest.update(chunk)
                    progress(name, count, size)
            finish = channel.receive('finish')
            if (count != size or self.cancelled.is_set() or type(finish.get('size')) is not int or
                    finish != dict(type='finish', size=size, sha256=digest.hexdigest())):
                raise PeerError('文件校验未通过，已丢弃临时文件')
            saved = target.parent / files._publish(stream.name, target)
            if not count:
                progress(name, 0, 0)
            return saved
        finally:
            Path(stream.name).unlink(missing_ok=True)
