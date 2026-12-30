"""Windows companion for pairing, signed diagnostics and office desktop sessions."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import socket
import ssl
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

from windows.host_core import host_uri, load_connection_address, save_connection_address
from windows.host_runtime import HostRuntime
from windows.login_item import LoginItem
from windows.host_ui import FONT, PANEL, SOFT, WHITE, Home, VERSION
from windows import network_access
from windows.file_transfer import transfer_folder, TransferError
from windows.tray import TrayIcon
from windows.log_viewer import show_logs
from windows.stream_policy import save_stream_mode


class WindowedArgumentParser(argparse.ArgumentParser):
    def _print_message(self, message, file=None):
        destination = file if file is not None else sys.stderr
        if message and destination is not None:
            destination.write(message)


def product_root():
    return Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]


def sunshine_binary(root):
    candidates = [root / 'Sunshine/sunshine.exe', root / '.cache/sunshine/Sunshine/sunshine.exe']
    return next((path for path in candidates if path.is_file()), candidates[0])


def local_addresses():
    try:
        addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        result = sorted({item[4][0] for item in addresses if not item[4][0].startswith(('127.', '169.254.'))})
    except OSError:
        result = []
    return result or ['127.0.0.1']


class Companion:
    temporary = unattended = None
    auto_timer = request_timer = file_timer = None
    READY_HINT = '接收已就绪。关闭主窗口后，Handy 会在系统托盘继续运行。'

    def __init__(self, root, runtime):
        self.root, self.runtime = root, runtime
        self.events = queue.Queue()
        self.tray_actions = queue.Queue()
        self.seen_requests = set()
        self.approval_prompt = False
        self.network = (network_access.NetworkAccess(runtime.data) if network_access.packaged() else None)
        self.login_item = LoginItem.installed(runtime.data) if self.network else None
        self.approval_window = None
        self.approval_timer = None
        self.pending = []
        self.working = False
        self.closing = False
        self.closed = False
        self.operation_id = 0
        self.qr_image = self.qr_source = None
        self.logs_window = None
        self.pc_hub = None
        self.transition = ''
        title = f'Handy  ·  Windows {VERSION}'
        if runtime.connection_timeout_ms != 10000:
            title += f' · {runtime.connection_timeout_ms // 1000} 秒连接对照'
        root.title(title)
        root.protocol('WM_DELETE_WINDOW', self.hide)
        addresses = local_addresses()
        self.address = tk.StringVar(root, load_connection_address(runtime.data, addresses))
        self.status = tk.StringVar(root, '准备启动接收端…')
        self.request_summary = tk.StringVar(root, '暂无连接请求')
        self.selection = tk.StringVar(root, '等待设备发起连接')
        self.desktop_mode = tk.BooleanVar(root, runtime.stream_mode == 'desktop')
        self.saved_stream_mode = runtime.stream_mode
        if self.login_item:
            from windows.unattended_ui import Controller
            self.unattended = Controller(self)
        self.home = Home(self, addresses)
        self.temporary = self.home.temporary
        if self.unattended:
            self.unattended.poll()
        self.file_timer = root.after(1000, self.update_files)
        self.update_qr()
        self.tray = TrayIcon(self.tray_actions.put)
        self.tray.start()
        root.after(100, self.pump)
        self.auto_timer = root.after(120, self.auto_start)
        self.request_timer = root.after(1500, self.poll_requests)

    def background(self, work, complete, force=False):
        if self.closed or (self.closing and not force):
            return
        if self.working and not force:
            self.status.set('正在处理，请稍候…')
            return
        self.working = True
        self.operation_id += 1
        operation = self.operation_id
        def run():
            try:
                result = work()
                self.events.put((operation, complete, result, None))
            except Exception as error:
                self.events.put((operation, None, None, str(error)))
        threading.Thread(target=run, daemon=True).start()

    def pump(self):
        while not self.tray_actions.empty():
            self.on_tray_action(self.tray_actions.get())
        while not self.events.empty():
            operation, complete, result, error = self.events.get()
            if operation != self.operation_id or self.closed:
                continue
            self.working = False
            if error is not None:
                if self.closing:
                    # A failed shutdown must remain retryable from the tray.
                    self.closing = False
                    self.on_tray_action('open')
                self.transition = ''
                self.status.set(error or '操作未完成，请查看连接日志')
            elif complete:
                complete(result)
            if not self.closed and hasattr(self, 'home'):
                self.home.sync()
        if not self.closed:
            self.root.after(100, self.pump)

    def connect_pc(self):
        from windows.pc_ui import Hub
        if self.pc_hub is None or not self.pc_hub.window.winfo_exists():
            self.pc_hub = Hub(self.root, self.runtime.data, local_addresses())
        else:
            self.pc_hub.show()

    def trusted_pcs(self):
        from windows.pc_ui import trusted_pcs
        self._local_dialog('trust_window', lambda: trusted_pcs(self.root, self.runtime.data))

    def _local_dialog(self, key, build):
        from contextlib import ExitStack
        from windows.access_page import local_review
        window = getattr(self,key,None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
            return
        if self.runtime.file_grants.reviewing.is_set() or self.approval_prompt:
            self.status.set('请先完成当前授权核对。')
            return
        with ExitStack() as pending:
            pending.enter_context(local_review(self.runtime))
            window = build()
            # Avoid nested event loops. Keep remote input paused until dismissal.
            def done(event):
                if event.widget is window:
                    guard.close()
            try:
                window.transient(self.root)
                window.grab_set()
                setattr(self,key,window)
                window.bind('<Destroy>',done,add='+')
            except tk.TclError:
                window.destroy()
                raise
            guard = pending.pop_all()

    def update_qr(self):
        try:
            import qrcode
            address = self.address.get().strip()
            certificate = self.runtime.data / 'credentials/cert.pem'
            if not certificate.exists():
                save_connection_address(self.runtime.data, address)
                self.clear_qr('接收端就绪后显示二维码')
                return
            fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate.read_text(encoding='utf-8'))).hexdigest()
            self.qr_source = qrcode.make(host_uri(address, fingerprint=fingerprint)).get_image()
            self.home.paint_qr()
            try:
                save_connection_address(self.runtime.data, address)
            except OSError:
                self.status.set('二维码已更新；地址未能保存，请检查本机数据目录的写入权限')
        except (ValueError, ImportError, OSError) as error:
            self.clear_qr('请核对电脑地址后更新二维码')
            self.status.set('无法生成二维码：' + str(error))

    def clear_qr(self, message):
        self.qr_image = self.qr_source = None
        self.qr_label.configure(image='', text=message)
        if hasattr(self, 'home'):
            self.home.empty_qr(message)

    def address_edited(self, *_):
        if getattr(getattr(self, 'home', None), 'discovery_lease', None) is not None:
            self.home.stop_discovery()
            self.home.sync_discovery()
            self.status.set('电脑地址已更改，Apple 局域网发现已关闭。')
        self.clear_qr('地址已更改，请更新二维码')

    def copy_address(self):
        address = self.address.get().strip()
        try:
            host_uri(address)
            self.root.clipboard_clear()
            self.root.clipboard_append(address)
        except (ValueError, tk.TclError):
            self.status.set('无法复制，请核对电脑地址')
        else:
            self.status.set('地址已复制，可在另一台设备上粘贴')

    def manage_unattended(self):
        if self.unattended:
            self.unattended.open()
        else:
            self.status.set('请使用本地磁盘上的 Windows 完整版，并保留默认数据目录。')

    def edit_login_item(self, previous, enable):
        item = self.login_item
        if previous[0] == item.OTHER_BUILD:
            if not messagebox.askyesno('切换启动版本', '已登记另一位置的 Handy。改为登录后打开当前版本？',
                                       parent=self.root, default='no'):
                return
        if not enable and self.unattended and not self.unattended.pause():
            return
        if not item.update(previous, enable):
            self.status.set('未能更新启动项。请重新查看登记状态或检查系统设置。')
        else:
            self.status.set('已登记 Handy 登录启动，请在 Windows 启动应用中确认允许。'
                            if enable else '已移除 Handy 登录启动项。')

    def startup_settings(self):
        try:
            os.startfile('ms-settings:startupapps')
        except OSError:
            self.status.set('请在 Windows 设置的应用中查看启动项。')

    def edit_auto_receive(self, enabled):
        if not enabled and self.unattended and not self.unattended.pause():
            return
        try:
            self.network.set_auto_receive(enabled)
        except (OSError, network_access.NetworkError):
            self.status.set('未能保存自动接收设置，请检查数据目录。')
            return
        if enabled and self.network.paused():
            self.status.set('接收仍处于暂停状态，点「开始接收」后才会恢复自动接收。')
        else:
            self.status.set('下次打开时会检查已有授权并接收。' if enabled
                            else '下次打开时请手动开始接收。当前连接不受影响。')

    def auto_start(self):
        if self.working or self.closing or self.closed or self.operation_id:
            return
        if self.temporary and self.home.temporary_selected:
            self.status.set('请设置本次共享的时长和权限。')
            return
        if self.network and self.network.paused():
            self.status.set('接收已暂停。点「开始接收」重新授权，或前往「设置与诊断」检查网络授权。')
            return
        if self.network and not self.network.auto_receive():
            self.status.set('自动接收已关闭。可在「共享本机」手动开始。')
            return
        # An automatic login launch must not provoke a UAC request. With a
        # registered copy the same constraint applies when opened manually.
        item = getattr(self, 'login_item', None)
        if item and item.snapshot()[0] in (item.REGISTERED, LoginItem.UNAVAILABLE):
            self.start(may_prompt=False)
        else:
            self.start()

    def network_options(self):
        if self.temporary and self.temporary.active:
            self.status.set('请先结束临时共享，再调整常规网络授权。')
            return
        if self.working or self.closing:
            self.status.set('请先完成或取消正在进行的操作')
            return
        if self.runtime.process is not None and self.runtime.process.poll() is None:
            self.status.set('接收中 · 请先「停止接收」，再调整本目录的网络授权')
            return
        window = tk.Toplevel(self.root)
        window.title('Handy  ·  网络授权')
        window.transient(self.root)
        window.resizable(False, False)
        body = tk.Frame(window, padx=22, pady=22, bg=PANEL)
        body.pack(fill='both', expand=True)
        def note(text, size=14, color=SOFT):
            tk.Label(body, text=text, fg=color, bg=PANEL, justify='left', wraplength=462,
                     font=(FONT, -size, 'bold' if size > 14 else 'normal')).pack(anchor='w', pady=(0, 10))
        note('接收端的网络授权', 20, WHITE)
        note('仅在首次使用、移动程序或缺少规则时，HandyNetwork 会请求一次管理员确认。'
             '主程序和文件服务保留当前用户权限。')
        note('只对专用网络的本地子网开放本目录的接收端口。检测到 Tailscale 时，也匹配它的本机 IPv4 和对端网段。'
             '不开放管理端口，不修改拦截规则或公用网络。')
        note('若已自行配置防火墙，可以仅本次使用现有规则。系统仍可能询问。'
             '撤销只影响这份程序创建的规则，并暂停下次自动接收。')
        def run(action):
            window.grab_release()
            window.destroy()
            action()
        def action(title, callback, style='TButton'):
            ttk.Button(body, text=title, command=lambda: run(callback),
                       style=style).pack(fill='x', pady=(6, 0))
        action('检查授权并启动接收', self.start, 'Accent.TButton')
        action('仅本次使用已有规则', lambda: self.start(existing=True))
        action('撤销本目录的接收规则', self.withdraw_network, 'Warning.TButton')
        def dismiss():
            window.grab_release()
            window.destroy()
        cancel = ttk.Button(body, text='返回', command=dismiss)
        cancel.pack(fill='x', pady=(6, 0))
        window.bind('<Escape>', lambda _: dismiss())
        window.protocol('WM_DELETE_WINDOW', dismiss)
        window.grab_set()
        cancel.focus_set()

    def withdraw_network(self):
        if self.temporary and self.temporary.active:
            self.status.set('请先结束临时共享，再撤销常规网络授权。')
            return
        if self.working or self.closing:
            return
        if self.runtime.process is not None and self.runtime.process.poll() is None:
            self.status.set('请先停止接收，再撤销本目录的网络授权')
            return
        if self.unattended and not self.unattended.pause():
            return
        self.status.set('正在撤销本目录的网络授权 · 不更改其他程序')
        def complete(_):
            self.status.set('本目录的自动接收规则已撤销 · 点「开始接收」可重新授权')
        self.background(self.network.withdraw, complete)

    def start(self, *, existing=False, may_prompt=True):
        if self.temporary and (self.temporary.active or self.temporary.diagnostic is not None):
            self.status.set('请先结束临时共享或本机鼠标自检。')
            return
        if self.working or self.closing:
            self.status.set('正在处理，请稍候…')
            return
        selected_mode = 'desktop' if self.desktop_mode.get() else 'realtime'
        if self.runtime.process is not None and self.runtime.process.poll() is None:
            self.status.set('接收端正在运行；模式切换后，请手动停止接收再启动生效')
            return
        self.runtime.stream_mode = selected_mode
        token = self.runtime.reserve_start()
        self.transition = 'starting'
        if hasattr(self, 'home'):
            self.home.sync()
        def complete(_):
            self.transition = ''
            self.update_qr()
            if self.runtime.office_error:
                self.status.set('视频已就绪 · 自动桌面通道未启动，请点“连接日志”查看原因')
            elif self.runtime.diagnostics_error:
                self.status.set('接收已就绪 · 手机日志同步未启动，请点“连接日志”查看原因')
            elif self.runtime.discovery_error:
                self.status.set('接收已就绪 · 局域网搜索端口不可用，可扫码或复制地址手动添加')
            else:
                self.status.set(self.READY_HINT)
        def launch(authorized):
            if not authorized or self.closing:
                self.transition = ''
                return
            self.status.set('正在检测显示器和硬件编码器…')
            self.background(lambda: self.runtime.start(token), complete)
        network = getattr(self, 'network', None)
        if network is None or existing:
            launch(True)
        else:
            self.status.set('检查专用网络授权 · 缺少规则时，请确认一次 HandyNetwork 管理员提示'
                            if may_prompt else '正在检查已有的网络授权…')
            self.background(lambda: network.ensure(lambda: self.runtime._is_current(token),
                                                   may_prompt=may_prompt), launch)

    def change_stream_mode(self):
        if self.closed or self.closing:
            return
        mode = 'desktop' if self.desktop_mode.get() else 'realtime'
        try:
            save_stream_mode(self.runtime.data, mode)
        except OSError as error:
            self.desktop_mode.set(self.saved_stream_mode == 'desktop')
            self.status.set('模式未能保存：' + str(error))
        else:
            self.saved_stream_mode = mode
            self.status.set('空闲省流模式已保存，下次启动接收端生效；当前连接不受影响')

    def manage_clipboard(self):
        from windows.mobile_sync_ui import manage
        self._local_dialog('clipboard_window',lambda: manage(self.root,self.runtime))

    def manage_files(self):
        from windows.file_grants_ui import manage
        window = getattr(self, 'grants_window', None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
        elif not self.runtime.file_grants.reviewing.is_set():
            self.grants_window = manage(self.root, self.runtime)

    def update_files(self):
        if self.closed or self.closing:
            return
        from windows.mobile_sync_ui import summary
        caption, active = summary(self.runtime.clipboard_grants, online=self.runtime.clipboard_receiver is not None)
        self.clipboard_button.config(text=caption, style='Accent.TButton' if active else 'TButton')
        if 1 < self.clipboard_button.winfo_width() < self.clipboard_button.winfo_reqwidth():
            self.clipboard_button.config(text=caption.replace(' · ', '\n'))
        grants = self.runtime.file_grants
        count = len(grants.summary())
        warning = grants.pending_revoke()
        text = ('文件访问 · 重试' if warning else '文件访问 · 检查' if grants.unavailable else
                f'文件访问 · {count}' if count else '文件访问')
        file_status = text if count or warning or grants.unavailable else None
        self.grant_button.config(text=text, style='Accent.TButton' if file_status else 'TButton')
        if hasattr(self, 'home'):
            self.home.notice(caption if active else None, file_status)
        self.file_timer = self.root.after(1000, self.update_files)

    def open_transfers(self):
        try:
            os.startfile(transfer_folder(self.runtime.data))
            self.status.set('这是快捷传输目录。在「文件访问」中可向指定设备开放所有本机磁盘')
        except (OSError, TransferError):
            self.status.set('无法打开传输文件夹，请检查目录和访问权限')

    def open_logs_folder(self):
        try:
            os.startfile(self.runtime.data)
        except OSError:
            self.status.set('无法打开日志目录，请检查目录和访问权限')

    def open_logs(self):
        if self.closed or self.closing:
            return
        window = getattr(self, 'logs_window', None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
        else:
            self.logs_window = show_logs(self.root, self.runtime)

    def stop(self):
        if self.temporary and self.temporary.active:
            self.temporary.stop()
            return
        self.runtime.request_stop()
        pause_failed = bool(self.unattended and not self.unattended.pause())
        network = getattr(self, 'network', None)
        if network:
            try:
                network.pause()
            except OSError:
                # Never let a local preference write prevent an explicit stop.
                pause_failed = True
        self.status.set('正在停止接收与控制…')
        self.transition = 'stopping'
        self.dismiss_approval_prompt()
        if hasattr(self, 'home'):
            self.update_requests([])
            self.home.show_viewer(None)
            self.home.sync()
        def complete(_):
            self.transition = ''
            self.status.set('已停止当前接收，暂停操作未完全生效。请核对无人值守和自动接收。'
                            if pause_failed else '已停止接收，现有控制连接已断开。')
        self.background(self.runtime.stop, complete, force=True)

    def refresh(self):
        self.background(self.runtime.approval_requests, self.update_requests)

    def poll_requests(self):
        if self.closed or self.closing:
            return
        viewer = getattr(self.runtime.office, 'pc_viewer', None)
        self.home.sync()
        self.home.show_viewer(viewer if not self.transition else None)
        if (not self.working and not self.approval_prompt and self.runtime.client is not None
                and not self.runtime.file_grants.reviewing.is_set()):
            self.background(self.runtime.approval_requests, self.update_requests)
        self.request_timer = self.root.after(1500, self.poll_requests)

    def update_requests(self, items):
        previous = self.requests.current()
        selected_id = self.pending[previous]['id'] if 0 <= previous < len(self.pending) else None
        self.pending = items
        self.request_summary.set(f'等待处理 {len(items)} 台设备 · 请核对名称和地址' if items else '暂无连接请求')
        for button in (self.allow_button, self.reject_button):
            button.state(['!disabled' if items else 'disabled'])
        self.requests['values'] = [f"{item.get('name', 'Android')} · {item.get('address', '')}" for item in items]
        if items:
            self.requests.current(next((i for i, item in enumerate(items) if item['id'] == selected_id), 0))
        else:
            self.selection.set('等待设备发起连接')
        if hasattr(self, 'home'):
            self.home.request_state()
        if self.approval_prompt or self.runtime.file_grants.reviewing.is_set():
            return
        for item in items:
            if item.get('legacy') or item['id'] in self.seen_requests:
                continue
            self.seen_requests.add(item['id'])
            if len(self.seen_requests) > 1024:
                self.seen_requests = {entry['id'] for entry in items}
            self.approval_prompt = True
            self.on_tray_action('open')
            self.show_approval_prompt(item)
            break

    def show_approval_prompt(self, item):
        from contextlib import ExitStack
        from windows.access_page import local_review

        office = self.runtime.office
        if office is not None and office is getattr(self.runtime, 'temporary', None):
            self.approval_prompt = False
            self.status.set('请在「共享本机」的临时共享中核对访客请求。')
            return
        if self.runtime.file_grants.reviewing.is_set():
            self.approval_prompt = False
            self.status.set('请先完成当前授权核对。')
            return
        self.approval_id = item['id']
        self.approval_expires = item['expires']
        self.approval_guard = ExitStack()
        try:
            # Existing remote controllers must not operate a new visitor's approval.
            self.approval_guard.enter_context(local_review(self.runtime))
            pairs = None
            if item.get('check') and office is not None:
                pairs = office.pc_pairs
                previous = pairs.review_access(item['id'])
                item = dict(item, previous_access=previous)
                if previous is not None and previous.files:
                    item['file_grant'] = pairs.review_files(item['id'], self.runtime.file_grants)
            self._build_approval_prompt(item, pairs)
        except (OSError, ValueError, RecursionError, tk.TclError):
            self.dismiss_approval_prompt()
            self.status.set('此次授权核对未完成，请确认设备记录后重新连接。')
            self.reject_request(item['id'])
        except Exception:
            self.dismiss_approval_prompt()
            raise

    def _build_approval_prompt(self, item, pairs):
        window = self.approval_window = tk.Toplevel(self.root)
        window.title('是否允许设备连接？')
        window.transient(self.root)
        window.resizable(False, False)
        def respond(allow):
            self.respond_to_request(item['id'], allow)
        def destroyed(event):
            if event.widget is window and self.approval_window is window:
                self.approval_window = None
                respond(False)
        def watch():
            if self.approval_window is not window:
                return
            # A withdrawn request must not block other controllers until expiry.
            if pairs is not None and not pairs.waiting(item['id']):
                self.dismiss_approval_prompt()
                self.status.set('连接请求已取消或过期。')
                return
            remaining = max(1, int((item['expires'] - time.time()) * 1000))
            if pairs is not None and remaining > 250:
                self.approval_timer = self.root.after(250, watch)
            else:
                self.approval_timer = self.root.after(remaining, lambda: respond(False))
        self.pc_access = self.home.approval(window, item, respond)
        window.protocol('WM_DELETE_WINDOW', lambda: respond(False))
        window.bind('<Escape>', lambda _: respond(False))
        window.bind('<Destroy>', destroyed, add='+')
        # Local grab keeps the main window from scheduling another operation;
        # no wait_window/mainloop call: tray actions keep being pumped.
        window.grab_set()
        watch()

    def dismiss_approval_prompt(self):
        from contextlib import suppress

        self.approval_prompt = False
        timer = getattr(self, 'approval_timer', None)
        window = getattr(self, 'approval_window', None)
        guard = getattr(self, 'approval_guard', None)
        self.approval_timer = self.approval_window = self.approval_guard = None
        try:
            if timer is not None:
                with suppress(tk.TclError):
                    self.root.after_cancel(timer)
            if window is not None:
                with suppress(tk.TclError):
                    window.grab_release()
                with suppress(tk.TclError):
                    window.destroy()
        finally:
            if guard is not None:
                guard.close()

    def respond_to_request(self, pairing_id, allow):
        if not self.approval_prompt or pairing_id != self.approval_id:
            return
        allow = allow and time.time() < self.approval_expires
        access = None
        choices = {}
        if allow and pairing_id.startswith('pc-'):
            if not self.pc_access:
                return
            try:
                access = self.pc_access.access()
                if self.pc_access.temporary.get():
                    choices['temporary'] = True
                elif self.pc_access.first:
                    choices['file_mode'] = self.pc_access.file_mode()
            except ValueError:
                self.pc_access.changed()
                return
        self.dismiss_approval_prompt()
        if self.closing or self.closed:
            return
        if allow:
            if pairing_id.startswith('pc-'):
                self.allow_request(pairing_id, access=access, **choices)
            else:
                self.allow_request(pairing_id)
        else:
            self.reject_request(pairing_id)

    def pair(self):
        if self.working or self.closed or self.closing or self.approval_prompt:
            return
        index = self.requests.current()
        if index < 0 or index >= len(self.pending):
            self.status.set('请先选择设备的连接请求')
            return
        item = self.pending[index]
        if item.get('legacy'):
            self.status.set('此请求无效，只能拒绝。请在对方设备更新应用后重试。')
            return
        self.approval_prompt = True
        self.show_approval_prompt(item)

    def allow_request(self, pairing_id, *, access=None, temporary=False, file_mode='write'):
        self.status.set('正在允许连接并验证设备身份…')
        def complete(ok):
            allowed = '已允许本次桌面连接，最多 15 分钟，断开即结束。' if temporary else '已允许连接'
            self.status.set(allowed if ok else '授权未完成，请在对方设备重新连接')
        self.background(lambda: self.runtime.approve_request(pairing_id, access=access,
                                                             temporary=temporary, file_mode=file_mode)
                        if access is not None
                        else self.runtime.approve_request(pairing_id), complete)

    def reject_request(self, pairing_id):
        self.background(lambda: self.runtime.reject_request(pairing_id),
                        lambda ok: self.status.set('已拒绝连接' if ok else '该请求已结束'))

    def revoke(self):
        if messagebox.askyesno('撤销全部设备', '撤销所有配对设备的授权并断开正在运行的会话？\n下次连接需要重新授权。',
                               parent=self.root, default='no'):
            self.background(self.runtime.revoke_all, lambda ok: self.status.set('已撤销全部设备' if ok else '撤销未成功'))

    def cancel_pairing(self):
        index = self.requests.current()
        if index < 0 or index >= len(self.pending):
            self.status.set('请先刷新并选择要取消的未完成配对请求')
            return
        pairing_id = self.pending[index]['id']
        self.reject_request(pairing_id)

    def hide(self):
        if self.closing or self.closed:
            return
        if self.tray.is_ready():
            for key in ('grants_window','clipboard_window','trust_window'):
                panel = getattr(self,key,None)
                if panel is not None and panel.winfo_exists():
                    panel.destroy()
            self.root.withdraw()
        else:
            self.status.set('托盘尚未就绪，窗口保持打开；请稍候再关闭')

    def on_tray_action(self, action):
        if action == 'open' and not self.closed:
            self.root.deiconify()
            self.root.lift()
        elif action == 'exit':
            self.close()
        elif action == 'tray-error' and not self.closed:
            self.root.deiconify()
            self.status.set('托盘不可用，窗口保持可见，请检查运行包是否完整')

    def close(self):
        if self.closing:
            return
        self.closing = True
        publisher = getattr(getattr(self, 'home', None), 'publisher', None)
        if publisher is not None:
            publisher.close()
        if self.temporary is not None:
            self.temporary.close_check()
        if getattr(self, 'pc_hub', None) is not None:
            self.pc_hub.close()
        self.dismiss_approval_prompt()
        self.runtime.request_stop()
        self.status.set('正在关闭并停止本机接收端…')
        def complete(_):
            self.closed = True
            if self.unattended:
                self.unattended.close()
            # A pending Tcl timer can run later in the same event dispatch,
            # even after destroy() removes the Python callback.
            artwork = getattr(getattr(self, 'home', None), 'art_timers', ())
            for timer in (self.auto_timer, self.request_timer, self.file_timer,
                          getattr(self.temporary, 'timer', None), *artwork):
                if timer:
                    self.root.after_cancel(timer)
            self.tray.stop()
            self.root.destroy()
        self.background(self.runtime.stop, complete, force=True)


def main():
    parser = WindowedArgumentParser()
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--display-watchdog', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--synthetic-codec-check', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--synthetic-voice-check', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--headless-smoke', action='store_true')
    parser.add_argument('--stream-mode', choices=('desktop', 'realtime'), default=None,
                        help='desktop 减少空闲重复帧；realtime 恢复原重复帧下限；不改变手机画质设置')
    parser.add_argument('--connection-timeout-ms', type=int, default=10000,
                        help='连接等待上限，1000–120000 毫秒；同时影响断线清理时间')
    args = parser.parse_args()
    if args.display_watchdog is not None:
        from windows.office_display import run_watchdog
        raise SystemExit(run_watchdog(args.display_watchdog))
    if args.synthetic_voice_check:
        from windows.voice_input import synthetic_check
        synthetic_check()
        return
    if args.synthetic_codec_check is not None:
        from windows.codec_check import synthetic_check
        if network_access.packaged():
            # Verify the embedded digest against this exact onedir layout. Do
            # not launch the helper, request elevation or access policy here.
            from handy_network_stamp import SHA256
            with network_access.verified_helper(product_root(), SHA256):
                pass
            from handy_signin_stamp import SHA256 as sign_in_pin
            from windows.login_setup import verified_setup
            with verified_setup(product_root(), sign_in_pin):
                pass
        synthetic_check(args.synthetic_codec_check)
        return
    data = args.data_dir or Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'LANRemote'
    if not 1000 <= args.connection_timeout_ms <= 120000:
        parser.error('--connection-timeout-ms 须为 1000–120000 毫秒')
    def new_runtime():
        return HostRuntime(sunshine_binary(product_root()), data, args.connection_timeout_ms, args.stream_mode)

    if args.headless_smoke:
        runtime = new_runtime()
        try:
            runtime.start()
            print(json.dumps({'host_started': True, 'pending': len(runtime.pending()),
                              'encryption_required': True, 'management': 'loopback+pinned-certificate'}))
        finally:
            runtime.stop()
        return
    from windows import instance

    def open_window(owner):
        runtime = new_runtime()
        root = tk.Tk()
        app = Companion(root, runtime)
        instance.watch(owner, root, app)
        root.mainloop()

    instance.launch('full', data, VERSION, open_window, legacy=args.data_dir is None)


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
