"""Manage only the isolated Sunshine instance owned by this companion."""

import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path

from windows.host_core import PinnedLocalClient, config_text, validate_pin
from windows.approval import ApprovalInbox
from windows.mobile_sync import ClipboardGrants
from windows.file_grants import RememberedGrants
from windows.stream_policy import load_stream_mode, validate_stream_mode
from windows.pairing_state import (read_pairing_file, repair_pairing_file,
                                   duplicate_client_ids, duplicate_groups, backup_pairing_file)


class HostRuntime:
    def __init__(self, executable, data, connection_timeout_ms=10000, stream_mode=None):
        if type(connection_timeout_ms) is not int or not 1000 <= connection_timeout_ms <= 120000:
            raise ValueError('连接等待上限须为 1000–120000 毫秒')
        self.executable, self.data = Path(executable).resolve(), Path(data).resolve()
        self.stream_mode = load_stream_mode(self.data) if stream_mode is None else validate_stream_mode(stream_mode)
        self.connection_timeout_ms = connection_timeout_ms
        self.config = self.data / 'sunshine.conf'
        self.process = None
        self.client = None
        self.diagnostics = None
        self.diagnostics_error = ''
        self.office = None
        self.restart = None
        self.temporary = None
        self.office_error = ''
        # Keep revocation and its retry state available even while stopped.
        self.clipboard_grants = ClipboardGrants(self.data)
        self.file_grants = RememberedGrants(self.data)
        self.pc_pairs = self.file_grants.pc_pairs
        self.discovery = None
        self.discovery_error = ''
        self._log = None
        self._password = None
        self._cancel = threading.Event()
        self._process_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._generation_lock = threading.Lock()
        self._generation = 0
        self.approval = ApprovalInbox(self.data / 'credentials/key.pem')

    def prepare(self):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'credentials').mkdir(exist_ok=True)
        self.config.write_text(config_text(self.data, self.connection_timeout_ms, self.stream_mode) + 'system_tray = disabled\n', encoding='utf-8')
        (self.data / 'apps.json').write_text(json.dumps({
            'env': {}, 'apps': [{'name': 'Desktop', 'image-path': 'desktop.png'}],
        }), encoding='utf-8')

    def reserve_start(self):
        """Capture the accepted Start operation before scheduling its worker."""
        with self._generation_lock:
            self._generation += 1
            self._cancel.clear()
            return self._generation

    def _is_current(self, token):
        with self._generation_lock:
            return self._generation == token and not self._cancel.is_set()

    def start(self, token=None):
        if token is None:
            token = self.reserve_start()
        with self._lifecycle_lock:
            self._start_owned(token)

    def _start_owned(self, token):
        if not self._is_current(token):
            raise RuntimeError('启动已取消')
        if getattr(self, 'temporary', None) is not None:
            raise RuntimeError('请先结束临时共享')
        if self.process is not None and self.process.poll() is None:
            return
        if not self.executable.is_file():
            raise FileNotFoundError('未找到 Sunshine，请使用包含 Sunshine 文件夹的完整 Windows 包')
        for port in (47984, 47989, 47990, 48010):
            with socket.socket() as probe:
                probe.settimeout(0.2)
                if probe.connect_ex(('127.0.0.1', port)) == 0:
                    raise RuntimeError(f'端口 {port} 已被占用；请先退出其他串流实例，不会自动终止它们')
        # Ports were checked above: never rewrite a live receiver's backing state.
        repair_pairing_file(self.data / 'paired-state.json')
        self.prepare()
        self._password = secrets.token_urlsafe(32)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        completed = subprocess.run(
            [str(self.executable), str(self.config), '--creds', 'lanremote', self._password],
            cwd=self.executable.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=flags, timeout=15,
        )
        if completed.returncode != 0:
            self._password = None
            raise RuntimeError('无法初始化本机管理凭证；请检查运行目录权限')
        log_path = self.data / 'launcher.log'
        if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
            log_path.replace(self.data / 'launcher.previous.log')
        self._log = log_path.open('ab')
        with self._process_lock:
            if not self._is_current(token):
                self._log.close()
                self._log = None
                raise RuntimeError('启动已取消')
            process = self.process = subprocess.Popen(
                [str(self.executable), str(self.config)], cwd=self.executable.parent,
                stdout=self._log, stderr=subprocess.STDOUT, creationflags=flags,
            )
        try:
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                if not self._is_current(token):
                    raise RuntimeError('启动已取消')
                if process.poll() is not None:
                    raise RuntimeError('Sunshine 启动失败；请查看本机日志（可能没有可用的显示器或硬件编码器）')
                certificate = self.data / 'credentials/cert.pem'
                if certificate.exists():
                    der = ssl.PEM_cert_to_DER_cert(certificate.read_text(encoding='utf-8'))
                    client = PinnedLocalClient('127.0.0.1', 47990,
                                              hashlib.sha256(der).hexdigest(), 'lanremote', self._password)
                    try:
                        client.request('GET', '/api/pin')
                    except (OSError, ValueError):
                        time.sleep(0.2)
                    else:
                        with self._process_lock:
                            if not self._is_current(token) or self.process is not process or process.poll() is not None:
                                raise RuntimeError('启动已取消')
                            self.client = client
                            self._password = None
                            self._start_diagnostics()
                            self._start_office()
                            self._start_discovery()
                            return
                else:
                    time.sleep(0.2)
            raise TimeoutError('启动超时，请查看日志后重试')
        except Exception:
            self._stop_owned()
            raise

    @staticmethod
    def probe_local_address(bind):
        # Catch a typo or disconnected adapter before touching a live receiver.
        # Use a different local port, never listen or send a connection request.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((bind, 0))

    def prepare_temporary(self, token, config, *, pause=None):
        """Switch our receiver only after local confirmation. Never run both listeners."""
        from windows.pc_share import OneSessionReceiver, Plan, endpoints
        with self._lifecycle_lock:
            if not self._is_current(token):
                raise RuntimeError('临时共享已取消')
            if self.temporary is not None:
                raise RuntimeError('请先结束当前临时共享')
            if not isinstance(config, Plan):
                raise ValueError('临时共享设置无效')
            endpoints(config.bind, config.peer)
            credentials = self.data / 'credentials'
            if not all((credentials / name).is_file() for name in ('cert.pem', 'key.pem')):
                raise RuntimeError('首次使用请先启动一次常规共享，生成本机证书')
            # Resolve the selected key while the original service is still alive.
            server = OneSessionReceiver(self.data, config.bind, config.peer, selected=config.selected,
                                        scope=config.scope, file_scope=config.file_scope, seconds=config.seconds)
            server.file_grants.reviewing = self.file_grants.reviewing
            if self.office is not None or self.client is not None:
                self.probe_local_address(config.bind)
            if not self._is_current(token):
                raise RuntimeError('临时共享已取消')
            if pause is not None:
                pause()
            self._stop_owned()
            self.office = self.temporary = server
            self.office_error = ''
            try:
                if not self._is_current(token):
                    raise RuntimeError('临时共享已取消')
                server.reserve_endpoint()
                if config.firewall:
                    server.request_rule(config)
                if not self._is_current(token):
                    raise RuntimeError('临时共享已取消')
                server.start()
                return server
            except Exception:
                self._stop_owned()
                raise

    def request_stop(self):
        with self._generation_lock:
            self._generation += 1
            self._cancel.set()
        temporary = getattr(self, 'temporary', None)
        if temporary is not None:
            temporary.finish()

    @property
    def clipboard_receiver(self):
        # The Stop button invalidates pending approval immediately, even if
        # the background thread is still shutting down other services.
        receiver = self.office
        if self._cancel.is_set() or getattr(receiver, 'clipboard_grants', None) is not self.clipboard_grants:
            return None
        return receiver

    def _start_diagnostics(self):
        if self.diagnostics is not None:
            return
        receiver = None
        try:
            from windows.diagnostics import DiagnosticReceiver
            receiver = DiagnosticReceiver(self.data)
            receiver.start()
        except Exception as error:
            self.diagnostics_error = str(error)[:500]
            if receiver is not None:
                try:
                    receiver.stop()
                except Exception:
                    pass
        else:
            self.diagnostics = receiver
            self.diagnostics_error = ''

    def stop(self):
        self.request_stop()
        # Do not report stopped until any in-flight credential/start worker
        # has observed cancellation. A subsequent start cannot revive it.
        with self._lifecycle_lock:
            self._stop_owned()

    def _start_office(self):
        if self.office is not None:
            return
        receiver = None
        try:
            from windows.office_server import OfficeReceiver
            receiver = OfficeReceiver(self.data)
            receiver.restart = getattr(self, 'restart', None)
            receiver.clipboard_grants = self.clipboard_grants
            receiver.file_grants = self.file_grants
            receiver.start()
        except Exception as error:
            self.office_error = str(error)[:500]
            if receiver is not None:
                try:
                    receiver.stop()
                except Exception:
                    pass
        else:
            self.office = receiver
            self.office_error = ''

    def _stop_owned(self):
        discovery, self.discovery = self.discovery, None
        if discovery is not None:
            discovery.stop()
        office, self.office = self.office, None
        if office is not None:
            try:
                office.stop()
            except Exception as error:
                self.office_error = str(error)[:500]
        self.temporary = None
        receiver, self.diagnostics = self.diagnostics, None
        if receiver is not None:
            try:
                receiver.stop()
            except Exception as error:
                self.diagnostics_error = str(error)[:500]
        with self._process_lock:
            process, self.process = self.process, None
        if process is not None and process.poll() is None:
            if self.client is not None:
                try:
                    self.client.request('POST', '/api/apps/close', {})
                except (OSError, ValueError):
                    pass
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        if self._log:
            self._log.close()
            self._log = None
        self.client = None
        self._password = None

    def _start_discovery(self):
        from windows.lan_discovery import LanDiscoveryResponder
        discovery = LanDiscoveryResponder()
        try:
            discovery.start()
        except (OSError, RuntimeError) as error:
            self.discovery_error = str(error)[:500]
        else:
            self.discovery = discovery
            self.discovery_error = ''

    def pending(self):
        if self.client is None:
            raise RuntimeError('请先启动接收端')
        return self.client.request('GET', '/api/pin').get('pairings', [])

    def pair(self, pairing_id, pin, name):
        validate_pin(pin)
        if self.client is None:
            raise RuntimeError('请先启动接收端')
        return self.client.request('POST', '/api/pin', {
            'pairing_id': pairing_id, 'pin': pin, 'name': name[:40] or 'Android',
        }).get('status') is True

    def approval_requests(self):
        result = self.office.pc_pairs.reviews() if getattr(self.office, 'pc_pairs', None) else []
        for item in self.pending()[:64]:
            try:
                result.append(self.approval.review(item))
            except ValueError:
                # Legacy/expired requests remain cancellable, never auto-approved.
                result.append({'id': item.get('id', ''), 'name': '旧版或无效请求（只能拒绝）',
                               'address': item.get('address', ''), 'legacy': True})
        return result

    def approve_request(self, pairing_id, clipboard=False, *, access=None, temporary=False, file_mode='write'):
        if pairing_id.startswith('pc-'):
            if access is None and not clipboard:
                from windows.pc_pairing import Access
                access = Access()
            office = self.office
            if office is None or office is self.temporary:
                return False
            if temporary:
                return office.approve_visit(pairing_id, access)
            grants = self.file_grants if office.file_grants is self.file_grants else None
            return office.pc_pairs.decide(pairing_id, True, clipboard, access=access,
                                          file_grants=grants, file_mode=file_mode)
        if temporary:
            return False  # The legacy PIN channel cannot express a one-desktop grant.
        item = next((item for item in self.pending() if item.get('id') == pairing_id), None)
        if item is None:
            raise ValueError('该请求已结束，请让手机重新连接')
        pin, name = self.approval.take(item)
        ok = self.pair(pairing_id, pin, name)
        if ok:
            self.reconcile_client_identities()
        return ok

    def reconcile_client_identities(self):
        path = self.data / 'paired-state.json'
        state = read_pairing_file(path)
        if state is None or not duplicate_groups(state):
            return
        candidates = duplicate_client_ids(state, self.clients())
        if not candidates:
            raise ValueError('设备身份存在重复或禁用记录，未自动放行；请停止接收后重新启动以修复重复记录')
        backup_pairing_file(path)
        for client_id in candidates:
            if not self.client.request('POST', '/api/clients/unpair', {'uuid': client_id}).get('status'):
                raise ValueError('未能合并重复设备身份，请停止接收后重新启动')
        final = read_pairing_file(path)
        if final is not None and duplicate_groups(final):
            raise ValueError('仍存在重复设备身份，请停止接收后重新启动')

    def reject_request(self, pairing_id):
        if pairing_id.startswith('pc-'):
            return bool(self.office and self.office.pc_pairs.decide(pairing_id, False))
        item = next((item for item in self.pending() if item.get('id') == pairing_id), None)
        if item is None:
            return False
        try:
            self.approval.reject(item)
        except ValueError:
            pass
        return self.cancel_pairing(pairing_id)

    def revoke_all(self):
        if self.client is None:
            raise RuntimeError('请先启动接收端')
        from windows.pc_pairing import PcPairs
        grants = getattr(self.office, 'clipboard_grants', None) or self.clipboard_grants
        steps = [grants.revoke]
        files = getattr(self.office, 'file_grants', None) or getattr(self, 'file_grants', None)
        if files is not None:
            steps.append(files.revoke)
        steps.append((self.office.pc_pairs if self.office else PcPairs(self.data)).revoke)
        error = None
        for step in steps:
            try:
                step()
            except OSError as failure:
                error = error or failure
        phones = self.client.request('POST', '/api/clients/unpair-all', {}).get('status') is True
        if phones:
            from windows.device_directory import forget_group
            try:
                forget_group(self.data, 'mobile')
            except OSError as failure:
                error = error or failure
        if error is not None:
            raise OSError('部分授权记录无法清除，请检查目录写入权限后重试') from error
        return phones

    def cancel_pairing(self, pairing_id):
        if not isinstance(pairing_id, str) or not re.fullmatch(r'[a-fA-F0-9]{32}', pairing_id):
            raise ValueError('无效的待配对请求，请刷新后重试')
        if self.client is None:
            raise RuntimeError('请先启动接收端')
        return self.client.request('DELETE', '/api/pin', {'pairing_id': pairing_id}).get('status') is True

    def clients(self):
        if self.client is None:
            return []
        return self.client.request('GET', '/api/clients/list').get('named_certs', [])
