"""Windows peer picker and transfer windows. Tk updates stay on the owner thread."""
from dataclasses import dataclass, replace
from pathlib import Path
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from windows import file_transfer, pc_pairing
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer, PeerError, address_of, discover, transient
from windows.pc_desktop import Desktop, configuration
from windows.pc_controls import WindowMessages

BG, CARD, TEXT, MUTED, MINT = '#0b1220', '#111d30', '#edf5ff', '#a9bdd6', '#81e2cc'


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


def trusted_pcs(root, data):
    window, body = panel(root, '已授权的电脑')
    line(body, '允许访问本机的电脑', 18, TEXT).pack(anchor='w')
    line(body, '撤销后，该电脑的现有连接会断开。下次访问需要重新授权。').pack(anchor='w', pady=(6,14))
    pairs = pc_pairing.PcPairs(data)
    bar = tk.Frame(body, bg=BG)
    bar.pack(side='bottom', fill='x')
    info = line(bar, '')
    info.pack(side='left')
    listing = table(body, ('name','identity','clipboard'), ('授权时的名称','设备公钥前缀','剪贴板读写'))
    listing.configure(selectmode='browse')

    def refresh():
        try:
            records = pairs.devices()
            listing.delete(*listing.get_children())
            for key, item in records.items():
                listing.insert('', 'end', iid=key, values=(item['name'], key[:12].upper(),
                               '已允许' if item.get('clipboard') else '关闭'))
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


class Job:
    """One isolated connection with throttled progress and an explicit cancel action."""
    def __init__(self, peer, operation):
        self.peer = peer
        self.note = '正在连接…'
        self.fraction = self.last = 0
        self.done = threading.Event()
        self.error = self.result = None
        self.retryable = False
        self.resume = None

        def run():
            try:
                self.result = operation(self)
            except Exception as exc:
                self.retryable = transient(exc)
                self.error = message(exc)
            finally:
                self.done.set()
        launch(run)

    def report(self, note):
        self.note = note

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
            self.refresh()
            self.note.set('已移除本地记录')
        except (PeerError, ValueError, OSError) as exc:
            self.note.set(message(exc))

    def reconnect(self, plan):
        if self.closed or self.job or self.viewer or self.retry_timer is not None:
            return
        if plan.attempts >= len(plan.delays):
            self.note.set('自动重连未成功，请检查网络后手动连接')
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

    def start(self, mode, *, resume=None):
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
        peer = Peer(self.data, ip, resume_pin=resume.fingerprint if resume else None)
        self.mode = mode
        config = None
        if mode == 'desktop':
            config = (dict(resume.config) if resume else
                      configuration(adapt=self.adapt.get(), rate=self.rate.get()))
            if resume:
                self.rate.set(config['rate_kbps'])
                self.adapt.set(config['adapt'])
            self._display_controls(False)
        desk = self.desktop = Desktop(peer, ack_on_paint=True) if mode == 'desktop' else None
        def operation(job):
            if not resume:
                peer.prepare(job.report, mode == 'renew')
            if mode == 'desktop':
                job.report('正在重新连接，等待新画面…' if resume else '正在接收首帧，画面就绪后将自动打开…')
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
                    self.reconnect(job.resume)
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
        self.drops = queue.SimpleQueue()
        heading = row(body)
        line(heading, '远端传输文件夹', 18, TEXT).pack(side='left')
        button(heading, '刷新', self.refresh, side='right')
        line(body, address + '    ·    拖入或选择本机文件上传，双击远端文件下载。').pack(anchor='w', pady=(6, 14))
        self.note = tk.StringVar(self.window)
        line(body, '', 10, MINT, textvariable=self.note, wraplength=660).pack(side='bottom', fill='x', pady=(10, 0))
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
        if self.job:
            self.note.set('请等待当前传输结束')
            return
        self.progress.config(value=0)
        self.stop.state(['!disabled'])
        self.complete = complete
        self.job = Job(Peer(self.hub.data, self.address), operation)

    def refresh(self, offset=0):
        def done(listing):
            self.offset = offset
            self.display(listing)
        self.run(lambda job: job.peer.listing(offset), done)

    def pick(self):
        if not self.job:
            paths = filedialog.askopenfilenames(parent=self.window, title='上传到 ' + self.address)
            if paths:
                self.upload(paths)

    def drop(self, paths):
        if isinstance(paths, str):
            self.note.set(paths)
        elif not self.job and messagebox.askyesno('上传文件', f'将 {len(paths)} 个文件上传到 {self.address} 的传输文件夹？', parent=self.window):
            self.upload(paths)
        elif not self.job and not self.items.get_children():
            self.refresh()

    def upload(self, paths):
        def operation(job):
            names = [job.peer.upload(path, job.progress) for path in paths]
            return names, job.peer.listing()
        def done(result):
            names, listing = result
            self.offset = 0
            self.display(listing)
            self.note.set(f'已上传并校验 {len(names)} 个文件    ' + names[-1])
        self.run(operation, done)

    def download(self):
        if self.job:
            return
        names = [self.items.set(item, 'name') for item in self.items.selection()]
        if not names:
            self.note.set('请先选择要下载的文件')
            return
        folder = filedialog.askdirectory(parent=self.window, title='选择下载位置', mustexist=True)
        if folder:
            self.run(lambda job: [job.peer.download(name, folder, job.progress) for name in names],
                     lambda paths: self.note.set(f'已下载并校验 {len(paths)} 个文件    ' + str(paths[-1])))

    def poll(self):
        job = self.job
        if job:
            self.note.set(job.note)
            self.progress.config(value=job.fraction)
            if job.done.is_set():
                self.job = None
                self.stop.state(['disabled'])
                if job.error:
                    self.note.set(job.error)
                else:
                    self.complete(job.result)
        elif not self.drops.empty():
            self.drop(self.drops.get())
        self.timer = self.window.after(60, self.poll)

    def cancel(self):
        if self.job:
            self.job.peer.cancel()
            self.job = None
            self.note.set('已取消，已完成的文件会保留')
            self.stop.state(['disabled'])

    def close(self):
        self.cancel()
        self.native.close()
        self.window.after_cancel(self.timer)
        self.hub.transfers.pop(self.address, None)
        self.window.destroy()
