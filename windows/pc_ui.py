"""Windows peer picker and transfer windows. Tk updates stay on the owner thread."""
from dataclasses import dataclass, replace
from pathlib import Path
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from windows import file_transfer, pc_fingerprint, pc_pairing
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import (AuthorizationRequired, CertificateChanged, Peer, PeerError,
                               RemoteRejection, StreamLost, UploadUnconfirmed, address_of, discover, transient)
from windows.pc_desktop import Desktop, configuration
from windows.pc_controls import WindowMessages

BG, CARD, TEXT, MUTED, MINT = '#0b1220', '#111d30', '#edf5ff', '#a9bdd6', '#81e2cc'
STAGES = {
    'identity': '正在检查本机身份和保存的配对',
    'tcp': '正在连接电脑 · TCP 47993',
    'tls': '电脑已响应，正在建立 TLS 加密连接',
    'certificate': '正在核对主机证书',
    'hello': '正在核对主机身份与连接协议',
    'pair': '等待对方核对授权',
    'auth': '已核对主机身份，等待对方确认权限',
    'frame': '已连接，正在等待完整首帧',
    'stream': '已显示桌面',
}


def connection_error(error, stage):
    if isinstance(error, PeerError) and not transient(error):
        return message(error)
    if isinstance(error, (OSError, StreamLost)):
        detail = {
            'tcp': 'TCP 47993 未连通，请检查地址、接收状态和网络',
            'tls': 'TCP 已连通，TLS 握手未完成，请核对目标、端口和网络路径',
            'hello': '已收到证书，未完成主机协议核对，请检查接收端版本',
            'pair': '授权未完成，请核对两边的请求和安全码后重新连接',
            'auth': '已核对主机，等待授权结果时连接中断',
            'frame': '已获授权，等待完整首帧时连接中断',
        }.get(stage)
        if detail:
            return detail
    return message(error)


def message(error):
    if isinstance(error, socket.gaierror):
        return '找不到这台电脑，请检查地址或使用 IP'
    if isinstance(error, (TimeoutError, ConnectionError)):
        return '连接超时或被拒绝，请确认远端接收已就绪、网络可达且允许 TCP 47993'
    if isinstance(error, file_transfer.TransferError):
        return '文件不可用，请选择普通文件并检查磁盘空间、文件名和访问权限'
    if isinstance(error, (PeerError, ValueError, OSError)):
        return str(error)[:180]
    return '连接中断，请检查双方版本和网络。错误类型 ' + type(error).__name__


def size_text(size):
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if size < 1024 or unit == 'TiB':
            return f'{size:.1f} {unit}' if unit != 'B' else f'{size} B'
        size /= 1024


def line(parent, text, size=10, color=MUTED, **options):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, anchor='w',
                    justify='left', font=('Segoe UI', size), **options)


def row(parent, pady=0):
    bar = tk.Frame(parent, bg=parent['bg'])
    bar.pack(fill='x', pady=pady)
    return bar


def button(parent, text, command, accent=False, side='left'):
    widget = ttk.Button(parent, text=text, command=command,
                        style='Accent.TButton' if accent else 'TButton')
    widget.pack(side=side, padx=(0, 6))
    return widget


def table(parent, names, headings):
    style = ttk.Style(parent)
    style.configure('Peers.Treeview', fieldbackground=CARD, background=CARD, foreground=TEXT,
                    rowheight=36, borderwidth=0, font=('Segoe UI', 11))
    style.configure('Peers.Treeview.Heading', background='#1a2b42', foreground=MUTED,
                    relief='flat', padding=7, font=('Segoe UI', 10))
    style.map('Peers.Treeview', background=[('selected', '#25495c')], foreground=[('selected', MINT)])
    frame = tk.Frame(parent, bg=CARD)
    frame.pack(fill='both', expand=True, pady=(0, 12))
    listing = ttk.Treeview(frame, columns=names, show='headings', style='Peers.Treeview', height=6)
    scroll = ttk.Scrollbar(frame, command=listing.yview)
    scroll.pack(side='right', fill='y')
    listing.configure(yscrollcommand=scroll.set)
    for index, (name, title) in enumerate(zip(names, headings)):
        listing.heading(name, text=title, anchor='w')
        listing.column(name, width=150 if index else 280, stretch=index == 0, anchor='w')
    listing.pack(fill='both', expand=True)
    return listing


def panel(parent, title):
    window = tk.Toplevel(parent)
    window.configure(bg=BG)
    window.title(title + '  ·  LAN Remote')
    window.geometry('800x550')
    window.minsize(720, 470)
    body = tk.Frame(window, bg=BG, padx=24, pady=20)
    body.pack(fill='both', expand=True)
    return window, body


def launch(task):
    threading.Thread(target=task, daemon=True).start()


class AccessForm:
    """Local approval only. No field is populated from a remote request."""
    def __init__(self, parent, access=None):
        access = access or pc_pairing.Access()
        self.flags = {}
        self.panel = tk.Frame(parent, bg=CARD, padx=14, pady=10)
        self.panel.pack(fill='x', pady=(10, 0))
        self.summary = line(self.panel, '', 11, MINT)
        self.summary.pack(anchor='w', pady=(0, 6))
        for key, label in (
            ('view', '共享主屏幕'),
            ('control', '允许键鼠、文字输入与显示适配'),
            ('files', '允许上传和下载传输文件夹中的文件'),
            ('clipboard', '允许桌面连接期间读写剪贴板（含文件）'),
        ):
            value = self.flags[key] = tk.BooleanVar(parent, getattr(access, key))
            item = tk.Checkbutton(self.panel, text=label, variable=value, command=self.changed,
                                  fg=TEXT, bg=CARD, activeforeground=MINT, activebackground=CARD,
                                  disabledforeground='#8192a7', selectcolor=BG, font=('Microsoft YaHei UI', -14),
                                  anchor='w', padx=0, pady=3, highlightthickness=0)
            item.pack(fill='x')
            if key == 'clipboard':
                self.clipboard = item
        self.changed()

    def changed(self):
        values = self.flags
        enabled = all(values[key].get() for key in ('view', 'control', 'files'))
        if not enabled:
            values['clipboard'].set(False)
        self.clipboard.config(state='normal' if enabled else 'disabled')
        try:
            self.summary.config(text='授权范围    ' + self.access().summary(), fg=MINT)
        except ValueError:
            self.summary.config(text='请选择至少一项权限', fg='#ffbd87')

    def access(self):
        return pc_pairing.Access(**{key: v.get() for key, v in self.flags.items()})


def access_from(record):
    return pc_pairing.Access(**{k: record[k] for k in ('view','control','files','clipboard')})


def trusted_pcs(root, data):
    window, body = panel(root, '已授权的电脑')
    line(body, '允许访问本机的电脑', 18, TEXT).pack(anchor='w')
    line(body, '修改权限或撤销授权会断开该设备的现有连接，其他设备不受影响。').pack(anchor='w', pady=(6,14))
    pairs = pc_pairing.PcPairs(data)
    bar = tk.Frame(body, bg=BG)
    bar.pack(side='bottom', fill='x')
    info = line(bar, '')
    info.pack(side='left')
    listing = table(body, ('name','identity','access'), ('授权时的名称','设备公钥前缀','允许的操作'))
    listing.column('name', width=200)
    listing.column('access', width=240)
    listing.configure(selectmode='browse')

    def refresh():
        try:
            records = pairs.devices()
            listing.delete(*listing.get_children())
            for key, item in records.items():
                listing.insert('', 'end', iid=key, values=(item['name'], key[:12].upper(),
                               access_from(item).summary()))
            info.config(text=f'共 {len(records)} 台电脑')
        except (OSError, ValueError, KeyError) as exc:
            info.config(text=message(exc))

    def revoke():
        selection = listing.selection()
        if not selection:
            info.config(text='请先选择一台电脑')
            return
        key = selection[0]
        if messagebox.askyesno('撤销授权', '断开并撤销 ' + listing.set(key, 'name') + ' 的授权？', parent=window):
            try:
                pairs.remove(key)
                refresh()
            except (OSError, ValueError) as exc:
                info.config(text=message(exc))
    def edit():
        selection = listing.selection()
        if not selection:
            info.config(text='请先选择一台电脑')
            return
        identity = selection[0]
        try:
            record = pairs.devices()[identity]
            original = access_from(record)
        except (OSError, ValueError, KeyError):
            info.config(text='授权记录已变化，请刷新')
            return
        dialog = tk.Toplevel(window, bg=BG, padx=20, pady=18)
        dialog.title('修改权限')
        dialog.transient(window)
        dialog.resizable(False, False)
        line(dialog, record['name'] + '    ·    ' + identity[:12].upper(), 13, TEXT).pack(anchor='w')
        form = AccessForm(dialog, original)
        note = line(dialog, '保存更改后，请在该设备重新连接。')
        note.pack(anchor='w', pady=10)

        def save():
            try:
                pairs.update_access(identity, form.access(), expected=original)
            except (OSError, ValueError) as error:
                note.config(text=str(error) if isinstance(error, ValueError) else '权限已变化或无法写入，请刷新。')
                return
            dialog.destroy()
            refresh()
        actions = row(dialog)
        button(actions, '保存', save, accent=True, side='right')
        button(actions, '取消', dialog.destroy, side='right')
        dialog.bind('<Escape>', lambda _event: dialog.destroy())
        dialog.grab_set()

    button(bar, '修改权限', edit, accent=True, side='right')
    button(bar, '撤销所选电脑', revoke, side='right')
    button(bar, '刷新', refresh, side='right')
    refresh()


@dataclass(frozen=True)
class Reconnect:
    """Never retain input events, clipboard contents, or transfer jobs."""
    address: str
    fingerprint: str
    config: dict
    keyboard: bool
    mac_keys: bool
    attempts: int = 0
    delays = (800, 1800, 4000)


@dataclass(frozen=True)
class Renewal:
    """A one-click offer bound to the rejected desktop, never scheduled."""
    address: str
    fingerprint: str
    public_id: str
    config: dict


class Job:
    """One isolated connection with throttled progress and an explicit cancel action."""
    def __init__(self, peer, operation):
        self.peer = peer
        self.note = '正在连接…'
        self.stop_text = '取消'
        self.fraction = self.last = 0
        self.done = threading.Event()
        self.error = self.result = None
        self.retryable = False
        self.rejected = False
        self.authorization_required = False
        self.changed = None
        self.resume = None

        def run():
            try:
                self.result = operation(self)
            except Exception as exc:
                self.retryable = transient(exc)
                self.rejected = isinstance(exc, RemoteRejection)
                self.authorization_required = isinstance(exc, AuthorizationRequired)
                if isinstance(exc, CertificateChanged):
                    self.changed = (exc.current, exc.previous)
                self.error = connection_error(exc, peer.phase) if getattr(peer, 'on_stage', None) else message(exc)
            finally:
                self.done.set()
        launch(run)

    def report(self, note):
        self.note = note

    def stage(self, name):
        self.report(STAGES[name] + '…')

    def progress(self, name, count, total):
        now = time.monotonic()
        if now - self.last > .08 or count == total:
            self.last = now
            self.fraction = count / total if total else 1
            self.note = f'{name[:36]}    {size_text(count)} / {size_text(total)}    {self.fraction:.0%}'


class Hub:
    def __init__(self, root, data, local, search=True):
        self.data, self.local = Path(data), local
        self.window, body = panel(root, '连接电脑')
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.results = queue.SimpleQueue()
        self.book = self.data / 'pc-peers.json'
        self.nearby = []
        self.job = self.desktop = self.viewer = None
        self.retry_timer = None
        self.renewal = self.changed = None
        self.transfers = {}
        self.searching = self.closed = self.show_search_note = False
        top = row(body)
        line(top, '连接电脑', 19, TEXT).pack(side='left')
        self.scan = button(top, '搜索局域网', self.search, side='right')
        line(body, '选择设备或输入对方 IP。跨网络使用对方的 Tailscale 地址。').pack(anchor='w', pady=(4, 12))
        address = row(body, (0, 14))
        self.address = tk.StringVar(self.window)
        self.entry = ttk.Entry(address, textvariable=self.address)
        self.entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.entry.bind('<Return>', lambda e: self.start('desktop'))
        button(address, '远程桌面', lambda: self.start('desktop'), True)
        button(address, '文件传输', lambda: self.start('files'))
        picture = row(body, (0, 12))
        self.rate = tk.IntVar(self.window, 4096)
        line(picture, '画面上限', 10, TEXT).pack(side='left', padx=(0, 8))
        style = ttk.Style(self.window)
        style.map('PeerRate.TCombobox', fieldbackground=[('readonly', '#0c1628')],
                  foreground=[('disabled', MUTED), ('readonly', TEXT)],
                  selectbackground=[('readonly', '#0c1628')], selectforeground=[('readonly', TEXT)])
        self.rate_box = ttk.Combobox(picture, textvariable=self.rate, values=ALLOWED_RATES,
                                     state='readonly', width=6, style='PeerRate.TCombobox')
        self.rate_box.pack(side='left')
        line(picture, 'kbps', 10).pack(side='left', padx=(6, 0))
        self.adapt = tk.BooleanVar(self.window, False)
        self.adapt_box = ttk.Checkbutton(picture, text='远端临时切到 1080p', variable=self.adapt)
        self.adapt_box.pack(side='right', padx=(12, 6))
        self.note = tk.StringVar(self.window, '首次连接需要对方核对并允许。')
        line(body, '', 11, MINT, textvariable=self.note, wraplength=660).pack(side='bottom', fill='x', pady=(14, 0))
        actions = tk.Frame(body, bg=BG)
        actions.pack(side='bottom', fill='x')
        button(actions, '重新授权', lambda: self.start('renew'))
        button(actions, '移除记录', self.forget)
        self.recover_button = ttk.Button(actions, command=self.recover, style='Accent.TButton')
        self.address.trace_add('write', self._target_changed)
        self.cancel_button = button(actions, '取消连接', self.cancel, side='right')
        self.cancel_button.state(['disabled'])
        self.devices = table(body, ('ip','record','network'), ('电脑地址','本地记录','局域网发现'))
        self.devices.configure(selectmode='browse')
        self.devices.bind('<<TreeviewSelect>>', self.select)
        self.devices.bind('<Double-1>', lambda e: self.start('desktop') if self.devices.identify_row(e.y) else None)
        self.refresh()
        # Keep room for the device list at large Windows text scales.
        body.update_idletasks()
        height = min(body.winfo_reqheight(), self.window.winfo_screenheight() - 90)
        self.window.geometry(f'800x{max(550, height)}')
        self.entry.focus_set()
        if search:
            self.search()
        self.timer = self.window.after(40, self.poll)

    def show(self):
        target = self.viewer.window if self.viewer else self.window
        target.deiconify()
        target.lift()

    def refresh(self):
        try:
            known = pc_pairing.read_map(self.book)
        except (ValueError, OSError) as exc:
            self.note.set(message(exc))
            return
        self.devices.delete(*self.devices.get_children())
        for ip in dict.fromkeys([*known, *self.nearby]):
            self.devices.insert('', 'end', values=(ip, '已保存' if ip in known else '新设备',
                                                   '已发现' if ip in self.nearby else '—'))

    def search(self):
        if self.searching:
            return
        self.searching = True
        self.show_search_note = True
        self.scan.config(text='搜索中…')
        def find():
            try:
                self.results.put(discover(self.local))
            except OSError:
                self.results.put([])
        launch(find)

    def select(self, event):
        items = self.devices.selection()
        if items:
            self.address.set(self.devices.set(items[0], 'ip'))

    def _clear_offer(self):
        self.renewal = self.changed = None
        if hasattr(self, 'recover_button'):
            self.recover_button.pack_forget()

    def _target_changed(self, *_):
        if self.closed:
            return
        try:
            target = address_of(self.address.get())
        except PeerError:
            target = None
        if self.job and self.job.peer.address != target:
            self.cancel()
            self.note.set('已切换目标，原连接已取消')
        elif (self.renewal and self.renewal.address != target) or (self.changed and self.changed[0] != target):
            self._clear_offer()
            self.note.set('已切换目标，请核对地址后连接')

    def _offer(self, job):
        if self.closed or self.viewer or self.job or self.retry_timer is not None:
            return
        try:
            address = address_of(self.address.get())
        except PeerError:
            return
        peer = job.peer
        if address != peer.address:
            return
        if job.changed:
            self.changed = (address, *job.changed)
            self.recover_button.configure(text='核对指纹')
        elif (job.authorization_required and self.mode == 'desktop' and
              peer.phase == 'auth' and peer.fingerprint and peer.public_id and not peer.renewal):
            self.renewal = Renewal(address, peer.fingerprint, peer.public_id, dict(self.config))
            self.recover_button.configure(text='重新授权并连接')
            self.note.set('对方未授权此桌面。请确认已开启共享，点击「重新授权并连接」后在两端核对。')
        else:
            return
        self.recover_button.pack(side='left', padx=(6, 0))

    def recover(self):
        if self.closed or self.job or self.viewer or self.retry_timer is not None:
            return
        if self.changed:
            pc_fingerprint.show(self.window, *self.changed[1:])
        elif self.renewal:
            self.start('desktop', renewal=self.renewal)

    def forget(self):
        if self.job or self.viewer:
            self.note.set('请先结束当前连接')
            return
        try:
            ip = address_of(self.address.get())
            if ip in self.transfers:
                raise PeerError('请先关闭对应的文件窗口')
            if not messagebox.askyesno('移除记录', '移除本机保存的 ' + ip + ' 地址和证书记录？对方的授权仍会保留。', parent=self.window):
                return
            with pc_pairing.LOCK:
                records = pc_pairing.read_map(self.book)
                records.pop(ip, None)
                pc_pairing.write_map(self.book, records)
            self._clear_offer()
            self.refresh()
            self.note.set('已移除本地记录')
        except (PeerError, ValueError, OSError) as exc:
            self.note.set(message(exc))

    def reconnect(self, plan, *, reason=None):
        if self.closed or self.job or self.viewer or self.retry_timer is not None:
            return
        if plan.attempts >= len(plan.delays):
            self.note.set('自动重连未成功，' + (reason or '请检查网络后手动连接'))
            return
        delay = plan.delays[plan.attempts]
        plan = replace(plan, attempts=plan.attempts+1)
        self.note.set(f'连接中断，将在 {delay/1000:g} 秒后重连 {plan.address}  ·  {plan.attempts}/{len(plan.delays)}')
        self.cancel_button.state(['!disabled'])
        def retry():
            self.retry_timer = None
            if self.closed or self.job or self.viewer:
                return
            try:
                current = address_of(self.address.get())
            except PeerError:
                current = None
            if current != plan.address:
                self.note.set('地址已更改，已停止自动重连')
                self.cancel_button.state(['disabled'])
                return
            self.start('desktop', resume=plan)
        self.retry_timer = self.window.after(delay, retry)

    def _display_controls(self, enabled):
        state = ['!disabled'] if enabled else ['disabled']
        self.rate_box.state(state)
        self.adapt_box.state(state)

    def start(self, mode, *, resume=None, renewal=None):
        self.show_search_note = False
        if self.job:
            return
        if self.retry_timer is not None:
            self.cancel()
        if mode == 'desktop' and self.viewer:
            self.show()
            return
        try:
            ip = address_of(self.address.get())
            if ip in self.local:
                raise PeerError('请选择另一台电脑')
        except PeerError as exc:
            self.note.set(str(exc))
            return
        if mode == 'files' and ip in self.transfers:
            self.files(ip)
            return
        if renewal and (mode != 'desktop' or resume or self.renewal is not renewal or renewal.address != ip):
            self._clear_offer()
            self.note.set('目标已变化，请重新连接')
            return
        self._clear_offer()
        peer = Peer(self.data, ip, resume_pin=resume.fingerprint if resume else None)
        if renewal:
            peer.renewal = (ip, renewal.fingerprint, renewal.public_id)
        self.mode = mode
        config = None
        if mode == 'desktop':
            plan = resume or renewal
            config = (dict(plan.config) if plan else
                      configuration(adapt=self.adapt.get(), rate=self.rate.get()))
            if plan:
                self.rate.set(config['rate_kbps'])
                self.adapt.set(config['adapt'])
            self._display_controls(False)
        desk = self.desktop = Desktop(peer, ack_on_paint=True) if mode == 'desktop' else None
        def operation(job):
            peer.on_stage = job.stage
            if not resume:
                peer.prepare(job.report, mode == 'renew' or renewal is not None)
            if mode == 'desktop':
                desk.run(config)
            elif mode == 'files':
                return peer.listing()
        self.config = config
        self.job = Job(peer, operation)
        self.job.resume = resume
        self.cancel_button.state(['!disabled'])

    def files(self, address, listing=None, paths=None):
        dialog = self.transfers.get(address)
        if dialog is None:
            dialog = self.transfers[address] = Transfers(self, address, listing, paths)
        else:
            dialog.window.deiconify()
            dialog.window.lift()
            if paths:
                dialog.drop(paths)

    def cancel(self):
        self._clear_offer()
        if self.retry_timer is not None:
            self.window.after_cancel(self.retry_timer)
            self.retry_timer = None
            self.note.set('已取消自动重连')
            self.cancel_button.state(['disabled'])
        if self.job:
            self.job.peer.cancel()
            self.job = self.desktop = None
            self._display_controls(True)
            self.note.set('已取消连接')
            self.cancel_button.state(['disabled'])

    def poll(self):
        if not self.results.empty():
            self.nearby = self.results.get()
            self.searching = False
            self.scan.config(text='搜索局域网')
            self.refresh()
            if self.show_search_note and not self.job and not self.viewer:
                self.note.set(f'发现 {len(self.nearby)} 台电脑' if self.nearby else '未收到广播响应，可以直接输入 IP 连接。')
        job = self.job
        if job:
            self.note.set(job.note)
            if job.done.is_set():
                self.job = self.desktop = None
                self._display_controls(True)
                self.refresh()
                self.cancel_button.state(['disabled'])
                self.note.set(job.error or '已完成')
                if job.resume and job.retryable:
                    self.reconnect(job.resume, reason=job.error)
                elif job.error and (job.authorization_required or job.changed):
                    self._offer(job)
                if not job.error and self.mode == 'files':
                    self.files(job.peer.address, job.result)
            elif self.desktop and not self.desktop.frames.empty():
                from windows.pc_viewer import Viewer
                self.viewer = Viewer(self, self.desktop, job, self.config)
                self.job = self.desktop = None
                self._display_controls(True)
                self.cancel_button.state(['disabled'])
                self.note.set('已连接到 ' + job.peer.address)
                self.refresh()
                self.window.withdraw()
        if not self.closed:
            self.timer = self.window.after(12 if self.desktop else 40, self.poll)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.window.after_cancel(self.timer)
        self.cancel()
        if self.viewer:
            self.viewer.close()
        for transfer in list(self.transfers.values()):
            transfer.close()
        self.window.destroy()


class Transfers:
    def __init__(self, hub, address, listing=None, paths=None):
        self.hub, self.address = hub, address
        self.window, body = panel(hub.window, '文件传输  ·  ' + address)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.offset = 0
        self.job = None
        self.closed = False
        self.drops = queue.SimpleQueue()
        heading = row(body)
        line(heading, '远端传输文件夹', 18, TEXT).pack(side='left')
        button(heading, '刷新', self.refresh, side='right')
        line(body, address + '    ·    拖入或选择本机文件上传，双击远端文件下载。').pack(anchor='w', pady=(6, 14))
        self.note = tk.StringVar(self.window)
        line(body, '', 10, MINT, textvariable=self.note, wraplength=660).pack(side='bottom', fill='x', pady=(10, 0))
        # Keep the original or confirmed name visible during a read-only refresh.
        self.receipt = tk.StringVar(self.window)
        line(body, '', 10, TEXT, textvariable=self.receipt, wraplength=660).pack(side='bottom', fill='x')
        self.progress = ttk.Progressbar(body, maximum=1)
        self.progress.pack(side='bottom', fill='x', pady=(12, 0))
        bar = tk.Frame(body, bg=BG)
        bar.pack(side='bottom', fill='x')
        button(bar, '上传文件', self.pick, True)
        button(bar, '下载所选', self.download)
        self.stop = button(bar, '取消', self.cancel)
        self.stop.state(['disabled'])
        self.next = button(bar, '下一页', lambda: self.refresh(self.offset + file_transfer.PAGE_SIZE), side='right')
        self.prev = button(bar, '上一页', lambda: self.refresh(max(0, self.offset - file_transfer.PAGE_SIZE)), side='right')
        self.items = table(body, ('name','size'), ('文件名','大小'))
        self.items.bind('<Double-1>', lambda e: self.download() if self.items.identify_row(e.y) else None)
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.drops.put)
        self.timer = self.window.after(60, self.poll)
        if paths:
            self.drops.put(paths)
        elif listing is not None:
            self.display(listing)
        else:
            self.refresh()

    def display(self, listing):
        rows, more = listing
        self.items.delete(*self.items.get_children())
        for name, size in rows:
            self.items.insert('', 'end', values=(name, size_text(size)))
        self.next.state(['!disabled' if more else 'disabled'])
        self.prev.state(['!disabled' if self.offset else 'disabled'])
        self.note.set(f'第 {self.offset // file_transfer.PAGE_SIZE + 1} 页，{len(rows)} 个文件。保存时自动避开同名文件。')

    def run(self, operation, complete):
        if self.closed:
            return
        if self.job:
            self.note.set('请等待当前传输结束')
            return
        self.progress.config(value=0)
        self.stop.config(text='取消')
        self.stop.state(['!disabled'])
        self.complete = complete
        self.job = Job(Peer(self.hub.data, self.address), operation)

    def succeeded(self, job):
        if job.peer.cancelled.is_set() and job.result is None and not job.rejected:
            self.note.set('已取消，已完成的文件会保留')
        elif job.error:
            self.note.set(job.error)
        else:
            return True
        return False

    def refresh(self, offset=0):
        def done(job):
            if self.succeeded(job):
                self.offset = offset
                self.display(job.result)
        self.run(lambda job: job.peer.listing(offset), done)

    def pick(self):
        if not self.job and not self.closed:
            paths = filedialog.askopenfilenames(parent=self.window, title='上传到 ' + self.address)
            if paths and not self.closed:
                self.upload(paths)

    def drop(self, paths):
        if self.closed:
            return
        if isinstance(paths, str):
            self.note.set(paths)
        elif not self.job and messagebox.askyesno('上传文件', f'将 {len(paths)} 个文件上传到 {self.address} 的传输文件夹？', parent=self.window):
            if not self.closed:
                self.upload(paths)
        elif not self.closed and not self.job and not self.items.get_children():
            self.refresh()

    def upload(self, paths):
        if self.closed or self.job or not paths:
            return
        paths = tuple(paths)
        self.receipt.set('')
        saved = []
        unconfirmed = None

        def operation(job):
            nonlocal unconfirmed

            def waiting():
                job.stop_text = '停止等待'
                job.report(f'第 {len(saved) + 1}/{len(paths)} 个文件已发送，正在等待保存回执…')

            for path in paths:
                if job.peer.cancelled.is_set():
                    return
                job.stop_text = '取消上传'
                job.report(f'正在上传第 {len(saved) + 1}/{len(paths)} 个文件…')
                try:
                    saved.append(job.peer.upload(path, job.progress, waiting=waiting))
                except UploadUnconfirmed as exc:
                    unconfirmed = exc.name
                    raise
            # Listing uses a new connection. It cannot undo a valid receipt.
            job.stop_text = '停止刷新'
            job.report(f'已保存 {len(saved)} 个文件，正在刷新列表…')
            if not job.peer.cancelled.is_set():
                return job.peer.listing()

        def done(job):
            if unconfirmed:
                prefix = f'已保存 {len(saved)} 个文件。' if saved else ''
                self.receipt.set(prefix + '待核对原文件名  ' + unconfirmed)
                self.note.set(job.error)
                return
            if saved:
                self.receipt.set(f'已保存 {len(saved)} 个文件    ' + saved[-1])
            if len(saved) == len(paths) and job.result is None:
                self.note.set('已停止刷新，保存结果不受影响。' if job.peer.cancelled.is_set()
                              else '文件已保存，列表刷新失败。请手动刷新。')
            elif self.succeeded(job):
                self.offset = 0
                self.display(job.result)

        self.run(operation, done)

    def download(self):
        if self.job or self.closed:
            return
        names = [self.items.set(item, 'name') for item in self.items.selection()]
        if not names:
            self.note.set('请先选择要下载的文件')
            return
        folder = filedialog.askdirectory(parent=self.window, title='选择下载位置', mustexist=True)
        if folder and not self.closed:
            def done(job):
                if self.succeeded(job):
                    self.note.set(f'已下载并校验 {len(job.result)} 个文件    ' + str(job.result[-1]))
            self.run(lambda job: [job.peer.download(name, folder, job.progress) for name in names], done)

    def poll(self):
        if self.closed:
            return
        job = self.job
        if job:
            self.progress.config(value=job.fraction)
            if job.done.is_set():
                self.job = None
                self.stop.config(text='取消')
                self.stop.state(['disabled'])
                complete, self.complete = self.complete, None
                complete(job)
            elif not job.peer.cancelled.is_set():
                self.note.set(job.note)
                if self.stop['text'] != job.stop_text:
                    self.stop.config(text=job.stop_text)
        elif not self.drops.empty():
            self.drop(self.drops.get())
        if not self.closed:
            self.timer = self.window.after(60, self.poll)

    def cancel(self):
        if self.job and not self.job.done.is_set():
            # Let the worker report whether finish had already been submitted.
            # Keep the dialog busy so a second action cannot overlap this one.
            self.job.peer.cancel()
            self.note.set('正在停止…')
            self.stop.state(['disabled'])

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.cancel()
        self.complete = None
        self.native.close()
        self.window.after_cancel(self.timer)
        self.hub.transfers.pop(self.address, None)
        self.window.destroy()
