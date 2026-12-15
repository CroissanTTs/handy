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
    def __init__(self, root, runtime):
        self.root, self.runtime = root, runtime
        self.events = queue.Queue()
        self.tray_actions = queue.Queue()
        self.seen_requests = set()
        self.approval_prompt = False
        runtime.local_file_review = True
        self.network = (network_access.NetworkAccess(runtime.data) if network_access.packaged() else None)
        self.disk_prompt = None
        self.approval_window = None
        self.approval_timer = None
        self.pending = []
        self.working = False
        self.closing = False
        self.closed = False
        self.operation_id = 0
        self.qr_image = None
        self.logs_window = None
        self.pc_hub = None
        title = 'Handy  ·  Windows 0.13.0 RC 2'
        if runtime.connection_timeout_ms != 10000:
            title += f' · {runtime.connection_timeout_ms // 1000} 秒连接对照'
        root.title(title)
        root.geometry('940x720')
        root.minsize(800, 650)
        root.configure(bg='#0b1220')
        root.protocol('WM_DELETE_WINDOW', self.hide)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 11), background='#111d30', foreground='#e5edf8')
        style.configure('TButton', padding=(14, 9), background='#203653', borderwidth=0)
        style.map('TButton', background=[('active', '#304c70')])
        style.configure('Accent.TButton', background='#81e2cc', foreground='#0c1721')
        style.map('Accent.TButton', background=[('active', '#a2eddd')])
        style.configure('TEntry', fieldbackground='#0c1628', foreground='#edf5ff', padding=7)
        style.configure('TCombobox', fieldbackground='#0c1628', foreground='#edf5ff', padding=7)
        outer = tk.Frame(root, bg='#0b1220', padx=28, pady=24)
        outer.pack(fill='both', expand=True)
        heading = tk.Frame(outer, bg='#0b1220')
        heading.pack(fill='x')
        self.label(heading, 'Handy', 24).pack(side='left')
        self.label(heading, '  Windows   /   0.13.0 RC 2', 10, '#96a9c4').pack(side='left', pady=(8,0))
        ttk.Button(heading, text='连接电脑', style='Accent.TButton', command=self.connect_pc).pack(side='right', padx=(10, 0))
        ttk.Button(heading, text='传输目录', command=self.open_transfers).pack(side='right')
        self.grant_button = ttk.Button(heading, text='文件访问', command=self.manage_files)
        self.grant_button.pack(side='right', padx=8)
        root.after(1000, self.update_files)
        root.after(300, self.poll_disk_requests)
        self.pc_banner = self.label(outer, '本机接收  /  电脑与移动设备', 11, '#b3c5d4')
        self.pc_banner.pack(anchor='w', pady=(4, 0))
        self.status = tk.StringVar(value='准备启动接收端…')
        tk.Label(outer, textvariable=self.status, bg='#112b33', fg='#7de6d3',
                 anchor='w', padx=14, pady=10, font=('Segoe UI', 11)).pack(fill='x', pady=(20, 16))
        body = tk.Frame(outer, bg='#0b1220')
        body.pack(fill='both', expand=True)
        left = tk.Frame(body, bg='#111d30', padx=20, pady=18)
        left.pack(side='left', fill='both', expand=True, padx=(0, 14))
        right_shell = tk.Frame(body, bg='#111d30')
        right_shell.pack(side='right', fill='y')
        right_scroll = ttk.Scrollbar(right_shell, orient='vertical')
        right_scroll.pack(side='right', fill='y')
        self.details_canvas = tk.Canvas(right_shell, width=280, bg='#111d30', highlightthickness=0,
                                        yscrollcommand=right_scroll.set)
        self.details_canvas.pack(side='left', fill='both', expand=True)
        right_scroll.configure(command=self.details_canvas.yview)
        right = tk.Frame(self.details_canvas, bg='#111d30', padx=18, pady=18)
        right_window = self.details_canvas.create_window((0, 0), window=right, anchor='nw')
        right.bind('<Configure>', lambda event: self.details_canvas.configure(scrollregion=self.details_canvas.bbox('all')))
        self.details_canvas.bind('<Configure>', lambda event: self.details_canvas.itemconfigure(right_window, width=event.width))
        self._details_wheel = 0
        root.bind('<MouseWheel>', self.scroll_details, add='+')
        self.label(left, '电脑地址', 15, bg='#111d30').pack(anchor='w')
        addresses = local_addresses()
        self.address = tk.StringVar(value=load_connection_address(runtime.data, addresses))
        address = ttk.Combobox(left, textvariable=self.address, values=addresses)
        address.pack(fill='x', pady=(10, 4))
        address.bind('<<ComboboxSelected>>', lambda event: self.update_qr())
        address.bind('<Return>', lambda event: self.update_qr())
        self.address.trace_add('write', self.address_edited)
        address_actions = tk.Frame(left, bg='#111d30')
        address_actions.pack(anchor='w', pady=(4, 12))
        ttk.Button(address_actions, text='更新二维码', command=self.update_qr).pack(side='left')
        ttk.Button(address_actions, text='复制地址', command=self.copy_address).pack(side='left', padx=(8, 0))
        self.label(left, 'Mac 与电脑直接填此地址。Android 可扫码或手动添加。', 10, '#b3c5d4', '#111d30').pack(anchor='w')
        self.label(left, '设备授权', 15, bg='#111d30').pack(anchor='w', pady=(24, 8))
        self.request_summary = tk.StringVar(value='暂无待处理请求')
        request_label = self.label(left, '', 11, '#b3c5d4', '#111d30')
        request_label.configure(textvariable=self.request_summary)
        request_label.pack(anchor='w')
        self.selection = tk.StringVar(value='等待设备发起连接')
        self.requests = ttk.Combobox(left, textvariable=self.selection, state='readonly')
        self.requests.pack(fill='x', pady=(8, 6))
        request_actions = tk.Frame(left, bg='#111d30')
        request_actions.pack(anchor='w')
        self.allow_button = ttk.Button(request_actions, text='允许连接', style='Accent.TButton',
                                       command=self.pair, state='disabled')
        self.allow_button.pack(side='left')
        self.reject_button = ttk.Button(request_actions, text='拒绝连接', command=self.cancel_pairing, state='disabled')
        self.reject_button.pack(side='left', padx=(8, 0))
        ttk.Button(request_actions, text='刷新', command=self.refresh).pack(side='left', padx=(8, 0))
        self.label(right, '扫码添加电脑', 15, bg='#111d30').pack()
        self.qr_label = tk.Label(right, bg='#f2f7fb', fg='#142634', wraplength=224,
                                 padx=6, pady=6, font=('Segoe UI', 10))
        self.qr_label.pack(pady=(14, 10))
        self.label(right, '在安卓 App 扫码，再在此处允许。', 10, '#b3c5d4', '#111d30').pack()
        self.clipboard_button = ttk.Button(right, text='手机剪贴板', command=self.manage_clipboard)
        self.clipboard_button.pack(fill='x', pady=(12, 0))
        ttk.Button(right, text='已授权的电脑', command=self.trusted_pcs).pack(fill='x', pady=(14, 0))
        self.desktop_mode = tk.BooleanVar(value=runtime.stream_mode == 'desktop')
        self.saved_stream_mode = runtime.stream_mode
        ttk.Checkbutton(right, text='视频模式空闲省流', variable=self.desktop_mode,
                        command=self.change_stream_mode).pack(anchor='w', pady=(16, 4))
        self.label(right, '静止时减少重复画面，不改画质设置。\n切换后下次启动接收端生效。',
                   10, '#96a9c4', '#111d30').pack(anchor='w')
        actions = tk.Frame(outer, bg='#0b1220')
        actions.pack(fill='x', pady=(16, 0))
        ttk.Button(actions, text='启动', command=self.start).pack(side='left')
        ttk.Button(actions, text='停止接收', command=self.stop).pack(side='left', padx=8)
        ttk.Button(actions, text='撤销全部设备', command=self.revoke).pack(side='left')
        if self.network:
            ttk.Button(actions, text='网络授权', command=self.network_options).pack(side='left', padx=(8, 0))
        ttk.Button(actions, text='打开日志目录', command=lambda: os.startfile(runtime.data)).pack(side='right')
        ttk.Button(actions, text='连接日志', command=self.open_logs).pack(side='right', padx=8)
        self.update_qr()
        self.tray = TrayIcon(self.tray_actions.put)
        self.tray.start()
        root.after(100, self.pump)
        root.after(120, self.auto_start)
        root.after(1500, self.poll_requests)

    @staticmethod
    def label(parent, text, size=11, fg='#edf5ff', bg='#0b1220'):
        return tk.Label(parent, text=text, bg=bg, fg=fg, justify='left', font=('Segoe UI', size))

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
            if error:
                self.status.set(error)
            elif complete:
                complete(result)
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
        trusted_pcs(self.root, self.runtime.data)

    def update_qr(self):
        try:
            import qrcode
            from PIL import ImageTk
            address = self.address.get().strip()
            certificate = self.runtime.data / 'credentials/cert.pem'
            if not certificate.exists():
                save_connection_address(self.runtime.data, address)
                self.clear_qr('接收端就绪后显示二维码')
                return
            fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate.read_text(encoding='utf-8'))).hexdigest()
            image = qrcode.make(host_uri(address, fingerprint=fingerprint)).resize((224, 224))
            self.qr_image = ImageTk.PhotoImage(image)
            self.qr_label.configure(image=self.qr_image, text='')
            try:
                save_connection_address(self.runtime.data, address)
            except OSError:
                self.status.set('二维码已更新；地址未能保存，请检查本机数据目录的写入权限')
        except (ValueError, ImportError, OSError) as error:
            self.clear_qr('请核对电脑地址后更新二维码')
            self.status.set('无法生成二维码：' + str(error))

    def clear_qr(self, message):
        self.qr_image = None
        self.qr_label.configure(image='', text=message)

    def address_edited(self, *_):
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
            self.status.set('地址已复制，可在安卓 App 手动添加')

    def auto_start(self):
        if self.working or self.closing or self.closed or self.operation_id:
            return
        if self.network and self.network.paused():
            self.status.set('自动接收已暂停 · 点「启动」重新授权，或在「网络授权」中使用已有规则')
            return
        self.start()

    def network_options(self):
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
        body = tk.Frame(window, padx=22, pady=22, bg='#111d30')
        body.pack(fill='both', expand=True)
        def note(text, size=11, color='#b3c5d4'):
            label = self.label(body, text, size, color, '#111d30')
            label.configure(wraplength=446)
            label.pack(anchor='w', pady=(0, 10))
        note('这份 Windows 接收端的网络权限', 15, '#edf5ff')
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
        def action(title, callback, accent=False):
            ttk.Button(body, text=title, command=lambda: run(callback),
                       style='Accent.TButton' if accent else 'TButton').pack(fill='x', pady=(6, 0))
        action('检查授权并启动接收', self.start, True)
        action('仅本次使用已有规则', lambda: self.start(existing=True))
        action('撤销本目录的接收规则', self.withdraw_network)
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
        if self.working or self.closing:
            return
        if self.runtime.process is not None and self.runtime.process.poll() is None:
            self.status.set('请先停止接收，再撤销本目录的网络授权')
            return
        self.status.set('正在撤销本目录的网络授权 · 不更改其他程序')
        def complete(_):
            self.status.set('本目录的自动接收规则已撤销 · 点「启动」可重新授权')
        self.background(self.network.withdraw, complete)

    def start(self, *, existing=False):
        if self.working or self.closing:
            self.status.set('正在处理，请稍候…')
            return
        selected_mode = 'desktop' if self.desktop_mode.get() else 'realtime'
        if self.runtime.process is not None and self.runtime.process.poll() is None:
            self.status.set('接收端正在运行；模式切换后，请手动停止接收再启动生效')
            return
        self.runtime.stream_mode = selected_mode
        token = self.runtime.reserve_start()
        def complete(_):
            self.update_qr()
            if self.runtime.office_error:
                self.status.set('视频已就绪 · 自动桌面通道未启动，请点“连接日志”查看原因')
            elif self.runtime.diagnostics_error:
                self.status.set('接收已就绪 · 手机日志同步未启动，请点“连接日志”查看原因')
            elif self.runtime.discovery_error:
                self.status.set('接收已就绪 · 局域网搜索端口不可用，可扫码或复制地址手动添加')
            else:
                self.status.set('已就绪 · 可连接其他电脑，也可在这里允许设备接入。关闭主窗口会进入托盘')
        def launch(authorized):
            if not authorized or self.closing:
                return
            self.status.set('正在检测显示器和硬件编码器…')
            self.background(lambda: self.runtime.start(token), complete)
        network = getattr(self, 'network', None)
        if network is None or existing:
            launch(True)
        else:
            self.status.set('检查专用网络授权 · 缺少规则时，请确认一次 HandyNetwork 管理员提示')
            self.background(lambda: network.ensure(lambda: self.runtime._is_current(token)), launch)

    def scroll_details(self, event):
        canvas = self.details_canvas
        x, y = self.root.winfo_pointerx(), self.root.winfo_pointery()
        if (canvas.winfo_rootx() <= x < canvas.winfo_rootx()+canvas.winfo_width() and
                canvas.winfo_rooty() <= y < canvas.winfo_rooty()+canvas.winfo_height()):
            self._details_wheel += event.delta / 120
            units = int(self._details_wheel)
            if units:
                canvas.yview_scroll(-units, 'units')
                self._details_wheel -= units
            return 'break'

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
        window = getattr(self, 'clipboard_window', None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
        else:
            self.clipboard_window = manage(self.root, self.runtime)

    def poll_disk_requests(self):
        if self.closed or self.closing:
            return
        self.root.after(250, self.poll_disk_requests)
        inbox = getattr(self.runtime.office, 'file_requests', None)
        if not inbox or self.approval_prompt or (self.disk_prompt and self.disk_prompt.winfo_exists()):
            return
        try:
            if self.root.grab_current():
                return
        except (KeyError, tk.TclError):
            # ttk can own the grab through a native dropdown with no Tkinter wrapper.
            return
        review = inbox.current()
        if review is not None:
            from windows.file_grants_ui import confirm
            self.on_tray_action('open')
            self.disk_prompt = confirm(self.root, inbox, review)

    def manage_files(self):
        from windows.file_grants_ui import manage
        window = getattr(self, 'grants_window', None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
        else:
            self.grants_window = manage(self.root, self.runtime)

    def update_files(self):
        if self.closed or self.closing:
            return
        office = getattr(self.runtime, 'office', None)
        from windows.mobile_sync_ui import summary
        caption, active = summary(self.runtime.clipboard_grants, online=self.runtime.clipboard_receiver is not None)
        self.clipboard_button.config(text=caption, style='Accent.TButton' if active else 'TButton')
        if 1 < self.clipboard_button.winfo_width() < self.clipboard_button.winfo_reqwidth():
            self.clipboard_button.config(text=caption.replace(' · ', '\n'))
        grants = getattr(office, 'file_grants', None)
        count = len(grants.summary()) if grants else 0
        self.grant_button.config(text=f'磁盘开放 · {count}' if count else '文件访问',
                                 style='Accent.TButton' if count else 'TButton')
        self.root.after(1000, self.update_files)

    def open_transfers(self):
        try:
            os.startfile(transfer_folder(self.runtime.data))
            self.status.set('这是快捷传输目录。在「文件访问」中可向指定设备开放所有本机磁盘')
        except (OSError, TransferError):
            self.status.set('无法打开传输文件夹，请检查目录和访问权限')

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
        self.runtime.request_stop()
        self.status.set('正在停止接收与控制…')
        self.background(self.runtime.stop, lambda _: self.status.set('已停止 · 现有控制连接已断开'), force=True)

    def refresh(self):
        self.background(self.runtime.approval_requests, self.update_requests)

    def poll_requests(self):
        if self.closed or self.closing:
            return
        viewer = getattr(self.runtime.office, 'pc_viewer', None)
        if viewer:
            self.pc_banner.config(text=f'远程桌面连接中    {viewer[2]}    ·    可在“已授权的电脑”中撤销', fg='#81e2cc')
        else:
            self.pc_banner.config(text='本机接收  /  电脑与移动设备', fg='#b3c5d4')
        if not self.working and not self.approval_prompt and self.runtime.client is not None:
            self.background(self.runtime.approval_requests, self.update_requests)
        self.root.after(1500, self.poll_requests)

    def update_requests(self, items):
        previous = self.requests.current()
        selected_id = self.pending[previous]['id'] if 0 <= previous < len(self.pending) else None
        self.pending = items
        self.request_summary.set(f'等待处理 {len(items)} 台设备 · 请核对名称和地址' if items else '暂无待处理请求')
        for button in (self.allow_button, self.reject_button):
            button.state(['!disabled' if items else 'disabled'])
        self.requests['values'] = [f"{item.get('name', 'Android')} · {item.get('address', '')}" for item in items]
        if items:
            self.requests.current(next((i for i, item in enumerate(items) if item['id'] == selected_id), 0))
        else:
            self.selection.set('等待设备发起连接')
        disk = getattr(self, 'disk_prompt', None)
        if disk is not None and disk.winfo_exists():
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
        window = self.approval_window = tk.Toplevel(self.root)
        window.title('是否允许设备连接？')
        window.transient(self.root)
        window.resizable(False, False)
        body = tk.Frame(window, padx=24, pady=20)
        body.pack(fill='both', expand=True)
        check = f"\n请核对两边的安全码  {item['check']}" if item.get('check') else ''
        note = ('默认仅显示。请只选择需要的权限，稍后可在「已授权的电脑」中更改。' if check else
                '允许后可查看和控制电脑、收发传输目录的文件。浏览本机磁盘需要另行确认。')
        tk.Label(body, text=f"设备：{item['name']}\n来源：{item['address']}{check}\n\n{note}\n请只允许您刚刚发起连接的设备。",
                 justify='left', wraplength=420, font=('Segoe UI', 11)).pack(anchor='w')
        self.pc_access = None
        if check:
            from windows.pc_ui import AccessForm
            self.pc_access = AccessForm(body)
        buttons = tk.Frame(body)
        buttons.pack(anchor='e', pady=(20, 0))
        respond = lambda allow: self.respond_to_request(item['id'], allow)
        ttk.Button(buttons, text='允许连接', command=lambda: respond(True)).pack(side='left', padx=(0, 12))
        deny = ttk.Button(buttons, text='拒绝', command=lambda: respond(False))
        deny.pack(side='left')
        deny.focus_set()
        window.protocol('WM_DELETE_WINDOW', lambda: respond(False))
        window.bind('<Escape>', lambda _: respond(False))
        # Local grab keeps the main window from scheduling another operation;
        # no wait_window/mainloop call: tray actions keep being pumped.
        window.grab_set()
        self.approval_timer = self.root.after(max(1, int((item['expires'] - time.time()) * 1000)), lambda: respond(False))

    def dismiss_approval_prompt(self):
        self.approval_prompt = False
        timer = getattr(self, 'approval_timer', None)
        if timer is not None:
            self.root.after_cancel(timer)
            self.approval_timer = None
        window = getattr(self, 'approval_window', None)
        if window is not None:
            window.grab_release()
            window.destroy()
            self.approval_window = None

    def respond_to_request(self, pairing_id, allow):
        if not self.approval_prompt:
            return
        access = None
        if allow and pairing_id.startswith('pc-'):
            if not self.pc_access:
                return
            try:
                access = self.pc_access.access()
            except ValueError:
                self.pc_access.changed()
                return
        self.dismiss_approval_prompt()
        if self.closing or self.closed:
            return
        if allow:
            if pairing_id.startswith('pc-'):
                self.allow_request(pairing_id, access=access)
            else:
                self.allow_request(pairing_id)
        else:
            self.reject_request(pairing_id)

    def pair(self):
        index = self.requests.current()
        if index < 0 or index >= len(self.pending):
            self.status.set('请先选择设备的连接请求')
            return
        if self.pending[index].get('check'):
            self.approval_prompt = True
            self.show_approval_prompt(self.pending[index])
            return
        self.allow_request(self.pending[index]['id'])

    def allow_request(self, pairing_id, *, access=None):
        self.status.set('正在允许连接并验证设备身份…')
        def complete(ok):
            self.status.set('已允许连接' if ok else '授权未完成，请在对方设备重新连接')
        self.background(lambda: self.runtime.approve_request(pairing_id, access=access) if access is not None
                        else self.runtime.approve_request(pairing_id), complete)

    def reject_request(self, pairing_id):
        self.background(lambda: self.runtime.reject_request(pairing_id),
                        lambda ok: self.status.set('已拒绝连接' if ok else '该请求已结束'))

    def revoke(self):
        if messagebox.askyesno('撤销设备', '撤销本验证版的全部配对设备，并断开正在运行的会话？'):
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
        if getattr(self, 'pc_hub', None) is not None:
            self.pc_hub.close()
        self.dismiss_approval_prompt()
        self.runtime.request_stop()
        self.status.set('正在关闭并停止本机接收端…')
        def complete(_):
            self.closed = True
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
        synthetic_check(args.synthetic_codec_check)
        return
    data = args.data_dir or Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'LANRemote'
    if not 1000 <= args.connection_timeout_ms <= 120000:
        parser.error('--connection-timeout-ms 须为 1000–120000 毫秒')
    runtime = HostRuntime(sunshine_binary(product_root()), data, args.connection_timeout_ms, args.stream_mode)
    if args.headless_smoke:
        try:
            runtime.start()
            print(json.dumps({'host_started': True, 'pending': len(runtime.pending()),
                              'encryption_required': True, 'management': 'loopback+pinned-certificate'}))
        finally:
            runtime.stop()
        return
    root = tk.Tk()
    Companion(root, runtime)
    root.mainloop()


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
