"""Windows peer picker and transfer windows. Tk updates stay on the owner thread."""
from dataclasses import dataclass, replace
from functools import cached_property
from math import ceil, sqrt
from pathlib import Path
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from windows import file_transfer, pc_fingerprint, pc_pairing, visuals as v
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import (FILE_PERMISSION, AccessRevoked, AuthorizationRequired, CertificateChanged,
                               FilePage, IdentityChanged, Location, Peer, PeerError, RemoteRejection, StreamLost, UploadUnconfirmed,
                               SessionBusy, address_of, discover, transient)
from windows.pc_desktop import Desktop, configuration
from windows.pc_controls import WindowMessages
from windows import pc_notice_ui as notices, pc_presence_ui as status_ui, pc_recovery, window_caption
from windows.host_ui import (TINT, DARK, FONT, INK as BG, LINE, MINT, PANEL as CARD, SOFT as MUTED,
                             WHITE as TEXT, Theme)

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


def dialog_geometry(screen_width, screen_height, scale, *, files=False):
    """Keep dialogs inside the work area, including at 125–150% Windows scale."""
    width = min(round((1020 if files else 944) * scale), screen_width - 24)
    height = min(round((728 if files else 668) * scale), screen_height - 88)
    return (width, height, min(width, round((810 if files else 720) * scale)),
            min(height, round((574 if files else 520) * scale)))


def _theme(widget):
    root = widget._root()
    theme = getattr(root, 'handy_theme', None)
    if theme is None:
        # Small standalone windows do not necessarily have a receiver page.
        scale = min(1.25, max(1, float(root.tk.call('tk', 'scaling')) * .75))
        theme = Theme(root, scale)
    return theme


def line(parent, text, size=10, color=MUTED, **options):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, anchor='w',
                    justify='left', font=(FONT, size, 'bold' if size >= 16 else 'normal'), **options)


def _section(parent, *, side='top', expand=False, gap=0, padding=(17, 13)):
    u = _theme(parent).u
    card = ttk.Frame(parent, style='Panel.TFrame', padding=tuple(u(v) for v in padding))
    card.pack(side=side, fill='both' if expand else 'x', expand=expand, pady=gap)
    area = tk.Frame(card, bg=CARD)
    area.pack(fill='both', expand=True)
    return area


def _title(parent, text, icon, *, major=False):
    t = _theme(parent)
    tk.Label(parent, image=t.icon(icon, MINT, 24 if major else 18), bg=parent['bg'],
             borderwidth=0).pack(side='left', padx=(0, t.u(9)))
    label = t.label(parent, text, 23 if major else 16, bg=parent['bg'], bold=True)
    label.pack(side='left')
    return label


def _note(parent, text, *, color=MINT):
    """Keep the status line readable when the window narrows or text changes."""
    t = _theme(parent)
    label = t.label(parent, '', 14, color, bg=parent['bg'], textvariable=text, wraplength=t.u(625))
    label.pack(side='bottom', fill='x', pady=(t.u(9), 0))
    label.bind('<Configure>', lambda e: label.configure(wraplength=max(1, e.width-2)))
    return label


def row(parent, pady=0):
    bar = tk.Frame(parent, bg=parent['bg'])
    bar.pack(fill='x', pady=pady)
    return bar


def button(parent, text, command, accent=False, side='left', *, style=None):
    widget = ttk.Button(parent, text=text, command=command, cursor='hand2',
                        style=style or ('Accent.TButton' if accent else 'TButton'))
    widget.pack(side=side, padx=(0, 6))
    return widget


def scroll_when_needed(content):
    """Use the same retractable scrollbar for tables and session editors."""
    scroll = ttk.Scrollbar(content.master, orient='vertical', command=content.yview)

    def viewport(first, last):
        scroll.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            if scroll.winfo_manager():
                scroll.pack_forget()
        elif not scroll.winfo_manager() and content.winfo_manager():
            scroll.pack(side='right', fill='y', before=content)

    content.configure(yscrollcommand=viewport)


class _PeerTable(ttk.Treeview):
    """Accumulate partial detents locally, without changing forwarded wheel input."""
    _wheel_delta = 0

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        if self.tk.call('tk', 'windowingsystem') == 'win32':
            self.bind('<MouseWheel>', self.wheel)
            for event in ('<Leave>', '<FocusOut>', '<Unmap>'):
                self.bind(event, self.reset_wheel, add='+')

    def reset_wheel(self, event=None):
        self._wheel_delta = 0

    def delete(self, *items):
        self.reset_wheel()
        return super().delete(*items)

    def wheel(self, event):
        if event.state & 1:  # Preserve the native Shift + wheel binding.
            self.reset_wheel()
            return
        self._wheel_delta += event.delta
        # Tcl's integer division rounds small negative deltas down to -1.
        # Truncate towards zero and carry the signed remainder on both sides.
        rows = int(self._wheel_delta / 120)
        if rows:
            self._wheel_delta -= rows * 120
            self.yview_scroll(-rows, 'units')
        return 'break'


def table(parent, names, headings):
    t = _theme(parent)
    style = t.style
    style.configure('Peers.Treeview', fieldbackground=CARD, background=CARD, foreground=TEXT,
                    rowheight=t.u(39), borderwidth=0, font=t.font(14), bordercolor=CARD,
                    lightcolor=CARD, darkcolor=CARD)
    style.configure('Peers.Treeview.Heading', background=DARK, foreground=MUTED,
                    bordercolor=LINE, relief='flat', padding=(t.u(7), t.u(6)), font=t.font(13))
    style.map('Peers.Treeview.Heading', background=[('active', DARK)])
    style.map('Peers.Treeview', background=[('selected', TINT)], foreground=[('selected', TEXT)])
    frame = tk.Frame(parent, bg=CARD)
    frame.pack(fill='both', expand=True, pady=(0, 12))
    listing = _PeerTable(frame, columns=names, show='headings', style='Peers.Treeview', height=6)
    scroll_when_needed(listing)
    for index, (name, title) in enumerate(zip(names, headings)):
        listing.heading(name, text=title, anchor='w')
        listing.column(name, width=t.u(176 if index else 280), stretch=index == 0, anchor='w')
    listing.pack(fill='both', expand=True)
    return listing


def show_report(window,report):
    summary, destination, rows = report
    box, body = panel(window, '传输结果')
    box.transient(window)
    line(body, summary, 16, TEXT).pack(fill='x')
    path = ttk.Entry(body)
    path.insert(0, destination)
    path.configure(state='readonly')
    path.pack(fill='x', pady=(8, 12))
    path.xview_moveto(1)
    controls = tk.Frame(body, bg=BG)
    controls.pack(side='bottom', fill='x')
    button(controls, '关闭', box.destroy, side='right')
    listing = table(body, ('source', 'name', 'status'), ('来源文件', '实际文件名', '状态'))
    listing.column('status', width=100)
    listing.column('name', width=250)
    for values in rows:
        listing.insert('', 'end', values=values)
    box.bind('<Escape>', lambda _: box.destroy())
    box.grab_set()


def panel(parent, title, layout=None):
    window = tk.Toplevel(parent)
    window.configure(bg=BG)
    window.title(title + '  ·  Handy')
    if layout:
        t = _theme(parent)
        width, height, min_width, min_height = dialog_geometry(
            window.winfo_screenwidth(), window.winfo_screenheight(), t.scale, files=layout == 'files')
        window.geometry(f'{width}x{height}')
        window.minsize(min_width, min_height)
        pad = t.u(24), t.u(18)
    else:
        window.geometry('800x550')
        window.minsize(720, 470)
        pad = 24, 20
    body = tk.Frame(window, bg=BG, padx=pad[0], pady=pad[1])
    body.pack(fill='both', expand=True)
    return window, body


def launch(task):
    threading.Thread(target=task, daemon=True).start()


class AccessForm:
    """Local approval only. No field is populated from a remote request."""
    FILE_MODES = ('write', 'read', 'transfer')
    FILE_LABELS = ('本机磁盘 · 读写', '本机磁盘 · 只读', '仅传输目录')

    def __init__(self, parent, access=None, *, limit=None, first=False, allow_visit=False, grant=None):
        access = access or pc_pairing.Access()
        self.first, self.limit, self.grant = first, limit, grant
        self.allow_visit = first and allow_visit and limit is None
        self.temporary = tk.BooleanVar(parent, False)
        self.confirm = self.description = self.scope = None
        self._saved_files = None
        self.flags = {}
        self.panel = tk.Frame(parent, bg=CARD, padx=14, pady=10)
        self.panel.pack(fill='x', pady=(10, 0))
        self.summary = line(self.panel, '', 11, MINT)
        self.summary.pack(anchor='w', pady=(0, 6))
        for key, label in (
            ('view', '共享主屏幕'),
            ('control', '允许键鼠、文字输入与显示适配'),
            ('files', '文件传输'),
            ('clipboard', '允许读写剪贴板（含文件与纯文字自动同步）' if limit is None
             else '允许桌面连接期间读写剪贴板（含文件）'),
        ):
            value = self.flags[key] = tk.BooleanVar(parent, getattr(access, key))
            row = self.panel
            if first and key == 'files':
                row = tk.Frame(self.panel, bg=CARD)
                row.pack(fill='x', pady=2)
                self.scope = ttk.Combobox(row, values=self.FILE_LABELS, width=18, state='readonly')
                self.scope.current(0)
                self.scope.bind('<<ComboboxSelected>>', lambda _: self.changed())
                self.scope.bind('<MouseWheel>', lambda _: 'break')
            item = tk.Checkbutton(row, text=label, variable=value, command=self.changed,
                                  fg=TEXT, bg=CARD, activeforeground=MINT, activebackground=CARD,
                                  disabledforeground=v.MUTED, selectcolor=BG, font=('Microsoft YaHei UI', -14),
                                  anchor='w', padx=0, pady=3, highlightthickness=0)
            item.pack(fill='x')
            if limit is not None and not getattr(limit, key):
                item.config(state='disabled')
            if key == 'clipboard':
                self.clipboard = item
            if key == 'files':
                self.files = item
            if key == 'control':
                self.control = item
        if self.allow_visit:
            tk.Frame(self.panel, bg=LINE, height=1).pack(fill='x', pady=6)
            tk.Checkbutton(self.panel, text='本次连接不授权文件系统', variable=self.temporary,
                           command=self.changed, fg=TEXT, bg=CARD, activeforeground=MINT,
                           activebackground=CARD, selectcolor=BG, font=(FONT, -14),
                           anchor='w', padx=0, pady=3, highlightthickness=0).pack(fill='x')
        self.changed()

    def file_mode(self):
        if (self.scope is None or self.temporary.get() or
                not all(self.flags[key].get() for key in ('view', 'control', 'files'))):
            return 'transfer'
        choice = self.scope.current()
        if choice not in (0, 1, 2):
            raise ValueError('请选择文件访问范围')
        return self.FILE_MODES[choice]

    def view_only(self):
        if self.limit is None or self.limit.view:
            for key, value in self.flags.items():
                value.set(key == 'view')
            if self.temporary.get():
                self._saved_files = (False, False)
            self.changed()

    def changed(self):
        values = self.flags
        temporary = self.temporary.get()
        if temporary:
            if self._saved_files is None:
                self._saved_files = values['files'].get(), values['clipboard'].get()
            values['files'].set(False)
        elif self._saved_files is not None:
            files, clipboard = self._saved_files
            self._saved_files = None
            values['files'].set(files)
            values['clipboard'].set(clipboard)
        full = self.first and values['view'].get() and values['control'].get()
        file_scope = '仅传输目录'
        if self.grant:
            file_scope = '本机磁盘 · ' + ('读写' if self.grant.writable else '只读')
            if self.grant.deadline is not None:
                file_scope += ' · 限时授权不延长'
        elif not self.first and self.limit is None:
            file_scope = '磁盘范围由「设备与权限」管理'
        self.control.config(text='允许键鼠与文字输入' if temporary else '允许键鼠、文字输入与显示适配')
        if self.scope is not None:
            if full and values['files'].get():
                self.scope.configure(state='readonly')
                self.scope.pack(side='right', before=self.files)
            else:
                self.scope.configure(state='disabled')
                self.scope.pack_forget()
        label = '文件传输' if full else '文件传输（' + file_scope + '）'
        self.files.config(text='文件传输（本次关闭）' if temporary else label,
                          state='disabled' if temporary or (self.limit and not self.limit.files) else 'normal')
        enabled = ((self.limit is None or self.limit.clipboard)
                   and all(values[key].get() for key in ('view', 'control', 'files')))
        if not enabled:
            values['clipboard'].set(False)
        self.clipboard.config(state='normal' if enabled else 'disabled')
        try:
            if self.description is not None:
                note = '记住这台设备，撤销前可按所选权限直接连接。'
                if temporary:
                    note = '不保存配对，不开放文件、剪贴板或第二控制器。最多 15 分钟，断开即结束。'
                elif values['files'].get():
                    note += {
                        'write': '可浏览本机账户可访问的磁盘（含移动盘和隐藏文件），可下载和上传新文件。',
                        'read': '仅可浏览和下载本机账户可访问的文件，含移动盘和隐藏文件。',
                        'transfer': '仅可在快捷传输目录收发文件。',
                    }[self.file_mode()]
                self.description.config(text=note)
            title = '临时访问 · 最多 15 分钟' if temporary else '授权范围'
            self.summary.config(text=title + '    ' + self.access().summary(), fg=MINT)
            valid = True
        except ValueError as error:
            self.summary.config(text=str(error), fg=v.RED)
            valid = False
        if self.confirm is not None:
            self.confirm.state(['!disabled' if valid else 'disabled'])
            if self.allow_visit:
                self.confirm.config(text='仅允许本次' if temporary else '允许连接')

    def access(self):
        if self.temporary.get():
            if not self.allow_visit or not self.flags['view'].get():
                raise ValueError('本次访问需要共享主屏幕')
            return pc_pairing.Access(control=self.flags['control'].get())
        return pc_pairing.Access(**{key: v.get() for key, v in self.flags.items()})


def access_from(record):
    return pc_pairing.Access(**{k: record[k] for k in ('view','control','files','clipboard')})


def trusted_pcs(root, data, *, names_only=False):
    from windows import device_names, name_ui

    window, body = panel(root, '已配对设备' if names_only else '已授权的电脑', 'trusted')
    t = _theme(window)
    head = row(body)
    _title(head, '允许访问本机的电脑', 'shield', major=True)
    hint = ('名称在连接时同步。共享发现需要双方开启，新设备仍需单独配对。' if names_only else
            '修改权限或撤销授权会断开所选设备的现有连接，其他设备不受影响。')
    t.label(body, hint, 14, MUTED, BG).pack(anchor='w', pady=(t.u(6), t.u(16)))
    pairs = pc_pairing.PcPairs(data)
    content = _section(body, expand=True)
    bar = tk.Frame(content, bg=CARD)
    bar.pack(side='bottom', fill='x')
    info = t.label(bar, '', 14, MUTED)
    listing = table(content, ('name','identity','access'), ('设备名称','设备公钥前缀','允许的操作'))
    listing.column('identity', width=t.u(175))
    listing.column('access', width=t.u(216))
    listing.configure(selectmode='browse')

    def refresh():
        try:
            records = pairs.devices()
            prefs = v.Preferences(data)
            labels = device_names.labels(data, ['pc:' + key for key in records])
            previous = listing.selection()
            listing.delete(*listing.get_children())
            for key, item in records.items():
                title = name_ui.caption(prefs, 'pc:' + key, item['name'], labels=labels)
                listing.insert('', 'end', iid=key, values=(title, key[:12].upper(),
                               access_from(item).summary()))
            if previous and previous[0] in records:
                listing.selection_set(previous[0])
            info.config(text=f'共 {len(records)} 台电脑')
        except (OSError, ValueError, KeyError) as exc:
            info.config(text=message(exc))

    def revoke():
        selection = listing.selection()
        if not selection:
            info.config(text='请先选择一台电脑')
            return
        key = selection[0]
        title = listing.set(key, 'name') + '   ·   ' + key[:12].upper()
        if messagebox.askyesno('撤销授权', '断开并撤销 ' + title + ' 的授权？', parent=window):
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
        line(dialog, record['name'] + '    ·    ' + identity[:12].upper(), 13, TEXT,
             wraplength=t.u(510)).pack(anchor='w')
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
        button(actions, '保存', save, side='right', style='Primary.TButton')
        button(actions, '取消', dialog.destroy, side='right', style='Outline.TButton')
        dialog.bind('<Escape>', lambda _event: dialog.destroy())
        dialog.grab_set()

    def configure_name(sharing=False):
        selection = listing.selection()
        if not selection:
            info.config(text='请先选择一台电脑')
            return
        key = selection[0]
        try:
            identity = pairs.devices()[key]['name'] + '   ·   ' + key[:12].upper()
        except (OSError, ValueError, KeyError):
            info.config(text='授权记录已变化，请刷新')
            return
        if sharing:
            name_ui.share(window, t, data, 'pc:' + key, identity, refresh)
        else:
            name_ui.edit(window, t, name_ui.Target(data, 'pc:' + key), lambda _: refresh(), identity=identity)

    if not names_only:
        button(bar, '修改权限', edit, accent=True, side='right')
        button(bar, '撤销所选电脑', revoke, side='right', style='Warning.TButton')
    button(bar, '修改名称', configure_name, side='right')
    button(bar, '共享发现', lambda: configure_name(True), side='right')
    info.pack(side='left', fill='x', expand=True)
    button(head, '刷新', refresh, side='right', style='Outline.TButton')
    refresh()
    name_ui.watch_local(window, data, refresh)
    return window


@dataclass(frozen=True)
class Reconnect:
    """Never retain input events, clipboard contents, or transfer jobs."""
    address: str
    fingerprint: str
    config: dict
    keyboard: bool
    mac_keys: bool
    attempts: int = 0
    geometry: str = ''
    public_id: str = None
    win_shortcuts: bool = True
    cross_keys: bool = True
    full: bool = False
    immersive: bool = False
    maximized: bool = False
    diagnostics: bool = False
    text_detail: bool = None
    keep_local_display: bool = False
    target: str = ''
    auto_retry: bool = True
    task_preview: bool = True
    delays = (800, 1800, 4000)


@dataclass(frozen=True)
class Renewal:
    """A one-click offer bound to the rejected desktop, never scheduled."""
    address: str
    fingerprint: str
    public_id: str
    config: dict


@dataclass
class Retry:
    """One pending attempt. Its identity fences stale Tk timer callbacks."""
    plan: Reconnect
    timer: str = None
    job: object = None
    desktop: Desktop = None
    screen: pc_recovery.Curtain = None


class Job:
    """One isolated connection with throttled progress and an explicit cancel action."""
    def __init__(self, peer, operation):
        self.peer = peer
        self.note = '正在连接…'
        self.stop_text = '取消'
        self.fraction = self.last = 0
        self.batch = 0, 1
        self.done = threading.Event()
        self.error = self.result = None
        self.retryable = False
        self.rejected = False
        self.authorization_required = False
        self.desktop_offer = None
        self.conflict = self.end_reason = None
        self.releasing = False
        self.access_changed = False
        self.changed = None
        self.resume = None

        def run():
            try:
                self.result = operation(self)
            except Exception as exc:
                self.end_reason = notices.cause(exc)
                if self.end_reason in ('locked', 'busy'):
                    self.conflict = ('host_locked' if self.end_reason == 'locked'
                                     else getattr(exc, 'reason', None) or 'unspecified')
                self.retryable = transient(exc)
                self.rejected = isinstance(exc, RemoteRejection)
                self.authorization_required = isinstance(exc, AuthorizationRequired)
                self.access_changed = isinstance(exc, (AccessRevoked, AuthorizationRequired, IdentityChanged))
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
            complete, files = self.batch
            current = count / total if total else 1
            self.fraction = (complete + current) / files
            prefix = f'第 {complete + 1}/{files} 个    ' if files > 1 else ''
            self.note = prefix + f'{name[:36]}    {size_text(count)} / {size_text(total)}    {current:.0%}'


def desktop_options(rate, adapt, control=True):
    config = configuration(rate=rate, adapt=bool(control and adapt))
    if not control:
        config['input'] = False
    return config


class Hub:
    # The OS clipboard is process-external. A cancelled worker must exit before
    # another window may exchange data, including after reopening the picker.
    clipboard_lock = threading.Lock()
    closed = False
    picture_address = None
    busy_offer = busy_dialog = None
    _owner_job = _offer_timer = _owner_confirmed = None
    _visible_notice = _notice_dialog = _pending_notice = None
    _connecting = _opening_preview = None

    @cached_property
    def viewers(self):
        return {}

    @cached_property
    def transfers(self):
        return {}

    @cached_property
    def retries(self):
        return {}

    @cached_property
    def interruptions(self):
        return {}

    @cached_property
    def picture_settings(self):
        return {}

    @cached_property
    def _picture_owners(self):
        # The old connection form retains its draft in this process. A new
        # identity at the same address cannot inherit a checked 1080p switch.
        return {}

    def _check_picture_owner(self, ip):
        try:
            pin = pc_pairing.read_map(self.book).get(ip)
        except (OSError, ValueError, RecursionError):
            pin = None
        if ip in self._picture_owners and self._picture_owners[ip] != pin:
            self.picture_settings.pop(ip, None)
            self.rate.set(4096)
            self.adapt.set(False)
        self._picture_owners[ip] = pin

    embedded = False

    def setup_connections(self, data, local):
        self.data, self.local = Path(data), local
        self.results = queue.SimpleQueue()
        self.book = self.data / 'pc-peers.json'
        self.nearby = []
        self.job = self.desktop = None
        self.renewal = self.changed = None
        self.searching = self.closed = self.show_search_note = False

    def __init__(self, root, data, local, search=True):
        self.setup_connections(data, local)
        self.presence = status_ui.DirectoryPresence(self.data)
        self._status_rows = {}
        self._status_due = 0
        self.window, body = panel(root, '连接电脑', 'hub')
        self.window.protocol('WM_DELETE_WINDOW', self.dismiss)
        t = _theme(self.window)
        u = t.u
        top = row(body, (0, u(14)))
        self.heading = _title(top, '连接电脑', 'monitor', major=True)
        self.tile_button = button(top, '并排显示', self.tile, side='right', style='Outline.TButton')
        self.note = tk.StringVar(self.window, '首次连接需要对方核对并允许。')
        _note(body, self.note, color=MUTED)

        target = _section(body, padding=(19, 15))
        title = row(target)
        _title(title, '电脑地址', 'out')
        t.label(title, '输入对方的 IP 或 Tailscale 地址', 13, MUTED).pack(side='left', padx=u(15))
        address = row(target, (u(11), u(12)))
        self.address = tk.StringVar(self.window)
        t.style.configure('Peer.TEntry', padding=(u(11), u(7)))
        self.entry = ttk.Entry(address, textvariable=self.address, style='Peer.TEntry',
                               font=t.font(19, True, 'Consolas'), width=12)
        self.entry.bind('<Return>', lambda e: self.start('desktop'))
        self.connect_button = button(address, '远程桌面', lambda: self.start('desktop'), True, side='right')
        notices.press_feedback(self.connect_button, t)
        button(address, '文件传输', lambda: self.start('files'), side='right')
        button(address, '临时访问', lambda: self.start('desktop', temporary=True), side='right')
        self.entry.pack(side='left', fill='x', expand=True, padx=(0, u(10)))
        picture = row(target)
        self.rate = tk.IntVar(self.window, 4096)
        t.label(picture, '画面限速', 14, MUTED).pack(side='left', padx=(0, u(10)))
        self.rate_box = ttk.Combobox(picture, textvariable=self.rate, values=ALLOWED_RATES,
                                     state='readonly', width=6, font=t.font(14, False, 'Consolas'))
        self.rate_box.pack(side='left')
        t.label(picture, 'kbps', 13, MUTED).pack(side='left', padx=(u(7), 0))
        self.adapt = tk.BooleanVar(self.window, False)
        self.adapt_box = ttk.Checkbutton(picture, text='远端临时切到 1080p    ', variable=self.adapt,
                                         style='Switch.TCheckbutton', cursor='hand2')
        self.adapt_box.pack(side='right', padx=(u(12), 6))

        peers = _section(body, expand=True, gap=(u(14), 0), padding=(19, 13))
        caption = row(peers, (0, u(9)))
        _title(caption, '设备列表', 'network')
        self.scan = button(caption, '搜索局域网', self.search, side='right')
        button(caption, '刷新状态', lambda: self._table_status(manual=True), side='right')
        t.label(caption, '双击打开桌面，可同时连接多台', 13, MUTED).pack(side='left', padx=u(15))
        actions = tk.Frame(peers, bg=CARD)
        actions.pack(side='bottom', fill='x')
        button(actions, '重新授权', lambda: self.start('renew'))
        button(actions, '移除记录', self.forget, style='Warning.TButton')
        self.recover_button = ttk.Button(actions, command=self.recover, style='Accent.TButton')
        self.address.trace_add('write', self._target_changed)
        self.cancel_button = button(actions, '取消连接', self.cancel, side='right')
        self.cancel_button.state(['disabled'])
        self.devices = table(peers, ('ip','record','network'), ('电脑地址','连接状态','局域网发现'))
        self.devices.configure(selectmode='browse')
        self.devices.tag_configure('active', foreground=MINT)
        self.devices.tag_configure('waiting', foreground=v.ACCENT)
        self.empty_hint = t.label(self.devices, '   还没有设备，可搜索局域网或直接输入地址', 14, MUTED,
                                  image=t.icon('inbox', MUTED, 24), compound='left')
        self.address.trace_add('write', self._clear_stale_row)
        self.devices.bind('<<TreeviewSelect>>', self.select)
        self.devices.bind('<Double-1>', self.open_row)
        self.devices.bind('<Return>', self._open_selected)
        self.refresh()
        self.entry.focus_set()
        if search:
            self.search()
        self.timer = self.window.after(40, self.poll)

    def show(self):
        if not self.closed:
            self.release_others()
            self.window.deiconify()
            self.window.lift()
            self.entry.focus_set()

    def dismiss(self):
        if self.viewers or self.retries or self.transfers:
            if self.job:
                self.cancel()
            if self.busy_offer or self._owner_job:
                self._clear_offer()
            if getattr(self, 'presence', None):
                self.presence.pause()
            self.window.withdraw()
        else:
            self.close()

    def device_label(self, address):
        return address

    def progress_text(self, job):
        return '正在连接…' if self._connecting is not None else job.note

    def _finish_opening(self):
        if self._connecting is not None:
            screen, self._connecting = self._connecting, None
            screen.close()
        elif self._opening_preview is not None and not self.closed:
            # File and renewal requests can show the code without a desktop curtain.
            self.note.set('')
            if self.embedded and self.mode == 'files' and self.home.files.requested_from == 'files':
                self.home.files.detail.config(text='')
        if self.closed or self._opening_preview is None:
            return
        token = self._opening_preview

        def restore():
            # Let Tk redraw the cleared picker. A newer request owns its own protection.
            if not self.closed and self._opening_preview is token:
                self._opening_preview = None
                window_caption.private_preview(self.window, False)

        self.window.after_idle(restore)

    def release_others(self, keep=None):
        for view in tuple(self.viewers.values()):
            if view is not keep and (view.engaged or view.native.enabled or view.clip_job
                                     or getattr(view, '_return_generation', None) is not None):
                view.lost_focus()

    def switch(self, viewer):
        if self.closed or self.viewers.get(viewer.address) is not viewer or viewer.closed:
            return
        self.release_others()
        viewer.window.deiconify()
        viewer.window.lift()
        viewer.canvas.focus_set()

    def tile(self):
        count = len(self.viewers)
        if self.closed or count < 2:
            return
        self.release_others()
        columns = ceil(sqrt(count))
        rows = ceil(count / columns)
        cell_width = self.window.winfo_screenwidth() // columns
        cell_height = (self.window.winfo_screenheight() - 60) // rows
        for index, viewer in enumerate(self.viewers.values()):
            if viewer.full:
                viewer.fullscreen()
            window = viewer.window
            window.state('normal')
            x, y = index % columns * cell_width + 8, index // columns * cell_height + 6
            window.geometry(f'{max(480, cell_width-24)}x{max(270, cell_height-52)}+{x}+{y}')
            window.lift()

    def viewer_closed(self, viewer, reason, plan=None):
        address = viewer.address
        if self.viewers.get(address) is not viewer:
            return
        del self.viewers[address]
        # A stale close is fenced above. Stop only work for this desktop.
        # File windows and jobs on other hosts have independent lifetimes.
        self.cancel_retry(address)
        if (self.job and self.desktop is not None and self.job.peer.address == address):
            self.cancel()
        if getattr(viewer, 'temporary', False) is True:
            plan = None
            reason = '临时访问已结束  ·  ' + reason
            for dialog in tuple(self.transfers.values()):
                if getattr(dialog, 'visit', None) is viewer.job.peer.visit and dialog.visit:
                    dialog.expire_visit()
        if self.closed:
            return
        failure = getattr(viewer, 'interruption', None)
        if isinstance(failure, notices.Interruption) and plan is None:
            self._record_interruption(failure, foreground=viewer.foreground)
        if not self.job and (not self.embedded or getattr(viewer, 'foreground', True)):
            self.note.set(failure.explanation if self.embedded and isinstance(failure, notices.Interruption)
                          else self.device_label(address) + '  ·  ' + reason)
        if plan:
            self.reconnect(plan, detached=True, previous=viewer, failure=failure)
        else:
            self.refresh()
        if not self.viewers and not self.retries and not self.embedded and self.window.state() == 'withdrawn':
            self.show()

    def _record_interruption(self, failure, *, foreground):
        if self.closed or failure.address in self.viewers:
            return
        old = self.interruptions.get(failure.address)
        if old is not None:
            self.dismiss_interruption(old, refresh=False)
        self.interruptions[failure.address] = failure
        if foreground and getattr(self, 'current_viewer', None) is None:
            self._pending_notice = failure

    def _failed_retry(self, plan, reason, *, exhausted=False):
        failure = notices.Interruption(plan.address, plan.target or self._target_label(plan.address),
                                       reason, plan, exhausted)
        self._record_interruption(failure, foreground=True)
        if not self.job:
            self.note.set(failure.explanation)

    def dismiss_interruption(self, failure, *, refresh=True):
        if self.interruptions.get(failure.address) is not failure:
            return
        del self.interruptions[failure.address]
        if self._pending_notice is failure:
            self._pending_notice = None
        if self._visible_notice is failure:
            self._hide_notice()
        if refresh and not self.closed:
            if not self.job and self.note.get() == failure.explanation:
                self.note.set('')
            self.refresh()

    def _hide_notice(self):
        """Keep the failed tab, but release the modal grab before another canvas is shown."""
        self._visible_notice = None
        dialog, self._notice_dialog = self._notice_dialog, None
        if dialog is not None:
            dialog.destroy()

    def show_interruption(self, failure):
        """Called by a tab click or after the *foreground* desktop closes."""
        ip = failure.address
        if (self.closed or self.interruptions.get(ip) is not failure or self.job
                or ip in self.viewers or ip in self.retries or self._notice_dialog is not None
                or self.busy_dialog is not None or self._owner_job):
            return
        self.show()
        if self.selected() != ip:
            self.address.set(ip)
        self._pending_notice = failure

    def _poll_notice(self):
        item = self._pending_notice
        if (item is None or self.closed or self.job or self._owner_job or self.busy_dialog
                or self._notice_dialog or not isinstance(self.window, tk.Misc)
                or getattr(self, 'current_viewer', None) is not None
                or (self.embedded and self.home.current != 'devices')
                or not notices.foreground(self.window)):
            return
        if self.interruptions.get(item.address) is not item:
            self._pending_notice = None
            return
        self._pending_notice = None
        self._visible_notice = item
        if self.selected() != item.address:
            self.address.set(item.address)
        action = None
        if item.retryable and self._still_paired(item):
            action = '重新连接'
        self._notice_dialog = notices.Notice(
            self.window, _theme(self.window), '连接中断', item.explanation,
            lambda: self.dismiss_interruption(item), action,
            lambda: self._retry_interruption(item))

    def _still_paired(self, item):
        plan = item.plan
        return (plan is not None and plan.address == item.address
                and pc_recovery.paired(self.data, item.address, plan.fingerprint, plan.public_id))

    def _retry_interruption(self, item):
        ip = item.address
        if (self.closed or self.interruptions.get(ip) is not item or self._visible_notice is not item
                or self.job or not item.retryable or ip in self.viewers or ip in self.retries):
            return
        if self.selected() != ip:
            self.dismiss_interruption(item)
            return
        if not self._still_paired(item):
            self._failed_retry(item.plan, 'identity')
            self.refresh()
            return
        self.dismiss_interruption(item, refresh=False)
        self.address.set(ip)
        self.start('desktop', resume=replace(item.plan, attempts=0))

    def selected(self):
        try:
            return address_of(self.address.get())
        except PeerError:
            return None

    def _buttons(self):
        address = self.selected()
        self.connect_button.configure(text='切换到桌面' if address in self.viewers else '远程桌面')
        self.cancel_button.state(['!disabled' if self.job or self._owner_job or address in self.retries else 'disabled'])

    def refresh(self):
        try:
            known = pc_pairing.read_map(self.book)
        except (ValueError, OSError) as exc:
            if hasattr(self, 'presence'):
                self.known = {}
                self.presence.pause()
            self.note.set(message(exc))
            return
        self.known = known
        count = len(self.viewers)
        self.heading.configure(text=f'连接电脑  ·  {count} 台在线' if count else '连接电脑')
        self.tile_button.state(['!disabled' if count >= 2 else 'disabled'])
        self._buttons()
        self.devices.delete(*self.devices.get_children())
        self._status_rows = {}
        addresses = dict.fromkeys([*self.viewers, *self.retries, *known, *self.nearby])
        if addresses:
            self.empty_hint.place_forget()
        else:
            self.empty_hint.place(relx=.5, rely=.60, anchor='center')
        for ip in addresses:
            state = '已保存' if ip in known else '新设备'
            if ip in self.viewers:
                view = self.viewers[ip]
                platform = {'macos':'Mac', 'windows':'Windows'}.get(view.desktop.receiver.platform)
                state = ('已连接' if view.interactive else '仅查看') + (' · ' + platform if platform else '')
            elif ip in self.retries:
                plan = self.retries[ip].plan
                state = f'重连中 {plan.attempts}/{len(plan.delays)}'
            tags = ('active',) if ip in self.viewers else ('waiting',) if ip in self.retries else ()
            self._status_rows[ip] = self.devices.insert(
                '', 'end', values=(ip, state, '已发现' if ip in self.nearby else '—'), tags=tags)
        if hasattr(self, 'presence'):
            self._paint_table(addresses)

    def _paint_table(self, changed):
        for ip in changed:
            item = self._status_rows.get(ip)
            if not item:
                continue
            if ip in self.viewers or ip in self.retries:
                state = 'connected' if ip in self.viewers else 'recovering'
            else:
                pin = self.known.get(ip)
                if status_ui.eligible(ip, pin, self.local):
                    state = self.presence.value(ip, pin)
                else:
                    state = 'unpaired' if ip in self.known else 'nearby' if ip in self.nearby else 'new'
                self.devices.set(item, 'record', '●  ' + status_ui.badge(state)[0])
            tag = 'status_' + state
            self.devices.tag_configure(tag, foreground=status_ui.badge(state)[1])
            self.devices.item(item, tags=(tag,))

    def _table_status(self, *, manual=False):
        """The standalone picker has no embedded Devices page or tab navigation."""
        if self.closed or self.embedded or not hasattr(self, 'presence'):
            return
        now = time.monotonic()
        if not manual and now < self._status_due:
            return
        visible = (not self.job and not self._owner_job and not self.busy_dialog
                   and not self._notice_dialog and notices.foreground(self.window))
        changed = self.presence.step(self.known, self._status_rows if visible else None, self.local,
                                     {*self.viewers, *self.retries}, manual=manual)
        self._status_due = now + (.04 if self.presence.running else .2)
        self._paint_table(changed)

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

    def _clear_stale_row(self, *_):
        # Commands use the address field. Never leave a different device
        # highlighted after the user edits the target manually.
        if self.closed:
            return
        items = self.devices.selection()
        if items and self.devices.set(items[0], 'ip') != self.address.get():
            self.devices.selection_remove(*items)

    def _open_selected(self, _event):
        if self.closed:
            return 'break'
        items = self.devices.selection()
        if items and self.devices.set(items[0], 'ip') == self.address.get():
            self.start('desktop')
        return 'break'

    def open_row(self, event):
        item = self.devices.identify_row(event.y)
        if item:
            self.address.set(self.devices.set(item, 'ip'))
            self.start('desktop')

    def _clear_offer(self, *, taking=None):
        self.renewal = self.changed = None
        if self.busy_offer is not None and self.busy_offer is not taking:
            self.busy_offer.discard()
        self.busy_offer = None
        self._owner_confirmed = None
        if self._offer_timer is not None:
            self.window.after_cancel(self._offer_timer)
            self._offer_timer = None
        if self._owner_job is not None:
            self._owner_job.peer.cancel()
            self._owner_job = None
        if self.busy_dialog is not None:
            self.busy_dialog.destroy()
            self.busy_dialog = None
        if hasattr(self, 'recover_button'):
            self.recover_button.pack_forget()

    def _target_changed(self, *_):
        if self.closed:
            return
        target = self.selected()
        if self._pending_notice is not None and self._pending_notice.address != target:
            self._pending_notice = None
        if target != self.picture_address:
            if target in self.picture_settings or self.picture_address in self.picture_settings:
                rate, adapt = self.picture_settings.get(target, (4096, False))
                self.rate.set(rate)
                self.adapt.set(adapt)
            self.picture_address = target
        if self.job and self.job.peer.address != target:
            self.cancel()
            self.note.set('已切换目标，原连接已取消')
        elif ((self.renewal and self.renewal.address != target) or (self.changed and self.changed[0] != target)
              or (self.busy_offer and self.busy_offer.address != target)):
            self._clear_offer()
            self.note.set('已切换目标，请核对地址后连接')
        if hasattr(self, 'connect_button'):
            self._buttons()

    def _target_label(self, address):
        return notices.target_label(address, self.device_label(address))

    def _offer(self, job):
        if self.closed or self.job or job.peer.address in self.viewers or job.peer.address in self.retries:
            return
        try:
            address = address_of(self.address.get())
        except PeerError:
            return
        peer = job.peer
        if address != peer.address:
            return
        if (getattr(peer, 'temporary', False) is True
                and not isinstance(getattr(job, 'conflict', None), str)):
            return
        if job.changed:
            self.changed = (address, *job.changed)
            self.recover_button.configure(text='核对指纹')
        elif (getattr(job, 'desktop_offer', None) is not None and self.mode == 'desktop'
              and not job.resume and not self._has_transfer(address) and not peer.temporary):
            offer = job.desktop_offer
            if offer.address != address or offer.expires <= time.monotonic():
                return
            self.busy_offer = offer
            self.recover_button.configure(text='处理占用')
            self.note.set(job.error or '桌面正在使用，可选择保留或断开原连接')

            def expire():
                if not self.closed and self.busy_offer is offer:
                    self._offer_timer = None
                    self._clear_offer()
                    self.note.set('桌面状态可能已变化，请重新连接')
                    self._buttons()
            self._offer_timer = self.window.after(max(1, ceil((offer.expires - time.monotonic()) * 1000)), expire)
            if isinstance(self.window, tk.Misc):
                self._confirm_release(offer)
                return
        elif (isinstance(getattr(job, 'conflict', None), str) and self.mode == 'desktop'
              and not job.resume and isinstance(self.window, tk.Misc)):
            self.busy_dialog = notices.Notice(
                self.window, _theme(self.window), '设备使用中',
                notices.occupancy(self._target_label(address), job.conflict), self._clear_offer)
            return
        elif (job.authorization_required and self.mode == 'desktop' and
              peer.phase == 'auth' and peer.fingerprint and peer.public_id and not peer.renewal):
            self.renewal = Renewal(address, peer.fingerprint, peer.public_id, dict(self.config))
            self.recover_button.configure(text='重新授权并连接')
            self.note.set('对方未授权此桌面。请确认已开启共享，点击「重新授权并连接」后在两端核对。')
        else:
            return
        if self.embedded:
            self.recover_button.pack(before=self.status,side='right',padx=(6,0))
        else:
            self.recover_button.pack(side='left', padx=(6, 0))

    def recover(self):
        if self.closed or self.job or self.selected() in self.viewers or self.selected() in self.retries:
            return
        if self.changed:
            pc_fingerprint.show(self.window, *self.changed[1:])
        elif self.renewal:
            self.start('desktop', renewal=self.renewal)
        elif self.busy_offer:
            self._confirm_release(self.busy_offer)

    def _confirm_release(self, offer):
        if self.busy_dialog is not None:
            self.busy_dialog.lift()
            return
        if self.busy_offer is not offer or not self._current_offer(offer):
            self._clear_offer()
            self.note.set('桌面状态已变化，请重新连接')
            return
        if self._owner_job is not None:
            return
        self.note.set('正在核对控制设备…')
        peer = Peer(self.data, offer.address, offer.port)
        self._owner_job = Job(peer, lambda _: peer.desktop_owner(offer))
        self.cancel_button.state(['!disabled'])
        if self.embedded:
            self.update_selection()

    def _poll_owner(self):
        job, offer = self._owner_job, self.busy_offer
        if job is None:
            return
        if not offer or not self._current_offer(offer):
            self._clear_offer()
            self.note.set('桌面状态已变化，请重新连接')
            self._buttons()
            return
        if not job.done.is_set():
            return
        if self.embedded and not notices.foreground(self.window):
            return  # Remain cancellable and honor the original, unextended offer deadline.
        self._owner_job = None
        self._buttons()
        if (job.error or job.peer.cancelled.is_set() or not isinstance(job.result, str)
                or not job.result or not pc_recovery.paired(self.data, offer.address,
                                                           offer.fingerprint, offer.public_id)):
            self._clear_offer()
            self.note.set('未能确认当前桌面状态，请重新连接')
            return
        self._owner_confirmed = offer
        self.note.set('设备使用中')
        self._show_release(offer, job.result)

    def _show_release(self, offer, owner):
        if self._owner_confirmed is not offer or not self._current_offer(offer):
            return

        def keep():
            if self.busy_offer is offer:
                self._clear_offer()
                self.note.set('已保留原桌面连接')

        def choose():
            if self.busy_offer is offer and self._owner_confirmed is offer:
                self.start('desktop', release=offer)

        self.busy_dialog = notices.Notice(
            self.window, _theme(self.window), '设备使用中',
            notices.occupancy(self._target_label(offer.address), offer.reason, owner),
            keep, '断开并连接', choose)

    def _has_transfer(self, address):
        # Extra file windows are keyed by window id, not by address.
        return address in self.transfers or any(w.address == address for w in self.transfers.values())

    def _current_offer(self, offer):
        return (not self.closed and not self.job and self.busy_offer is offer
                and offer.reason in ('desktop_active', 'desktop_paused')
                and (not self.embedded or (self.home.current == 'devices' and self.current_viewer is None))
                and self.selected() == offer.address and time.monotonic() < offer.expires
                and offer.address not in self.viewers and offer.address not in self.retries
                and not self._has_transfer(offer.address))

    def forget(self):
        from windows import device_directory, name_ui

        try:
            ip = address_of(self.address.get())
            if self.job or ip in self.viewers or ip in self.retries:
                raise PeerError('请先结束这台电脑的连接')
            # Duplicate windows have independent registry keys but share the device pin.
            if any(window.address == ip for window in self.transfers.values()):
                raise PeerError('请先关闭对应的文件窗口')
            pin = pc_pairing.read_map(self.book).get(ip)
            if not pin or getattr(self, 'known', {ip: pin}).get(ip) != pin:
                raise PeerError('设备记录已变化，请刷新后重新选择。')
            if not messagebox.askyesno('移除记录', '移除本机保存的 ' + ip + ' 地址和证书记录？对方的授权仍会保留。', parent=self.window):
                return
            result = '已移除本地记录'
            with pc_pairing.LOCK:
                records = pc_pairing.read_map(self.book)
                if records.get(ip) != pin:
                    raise PeerError('设备记录已变化，请刷新后重新选择。')
                del records[ip]
                pc_pairing.write_map(self.book, records)
                if hasattr(self, 'names'):
                    self.names.removed(ip, pin)
                key = name_ui.verified_key(pin)
                if key and pin not in records.values():
                    from windows import pc_picture
                    try:
                        pc_picture.forget(self.book.parent, pin)
                    except (ValueError, RecursionError, OSError):
                        result = '已移除地址，但未能清理本地画面设置。'
                    try:
                        device_directory.forget(self.book.parent, key)
                    except (ValueError, OSError):
                        result = '已移除地址，但未能清理设备名称与共享发现设置。'
            self._clear_offer()
            if ip in self.interruptions:
                self.dismiss_interruption(self.interruptions[ip], refresh=False)
            if getattr(self, 'presence', None):
                self.presence.forget(ip)
            self.picture_settings.pop(ip, None)
            self._picture_owners.pop(ip, None)
            if self.picture_address == ip:
                self.rate.set(4096)
                self.adapt.set(False)
            self.refresh()
            self.note.set(result)
        except (PeerError, ValueError, OSError) as exc:
            self.note.set(message(exc))

    def reconnect(self, plan, *, reason=None, detached=False, previous=None, screen=None,
                  failure=None):
        address = plan.address
        if (self.closed or address in self.viewers or address in self.retries
                or (self.job and (not detached or self.job.peer.address == address))):
            if screen is not None:
                screen.close()
            return
        if plan.attempts >= len(plan.delays):
            if screen is not None:
                screen.close()
            if isinstance(failure, notices.Interruption):
                self._failed_retry(plan, failure.reason, exhausted=True)
            elif not self.job:
                self.note.set(self.device_label(address) + ' 自动重连未成功，' + (reason or '请检查网络后手动连接'))
            if detached:
                self.refresh()
            return
        delay = plan.delays[plan.attempts]
        plan = replace(plan, attempts=plan.attempts+1)
        attempt = self.retries[address] = Retry(plan, screen=screen)
        if previous is not None:
            attempt.screen = pc_recovery.reconnecting(self, previous, plan)
        if attempt.screen is not None:
            attempt.screen.restoring(f'连接中断，准备重连  ·  {plan.attempts}/{len(plan.delays)}')
        if not self.job:
            self.note.set(f'连接中断，将在 {delay/1000:g} 秒后重连 {self.device_label(address)}  ·  {plan.attempts}/{len(plan.delays)}')
        if detached:
            self.refresh()
        else:
            self.cancel_button.state(['!disabled'])

        def retry():
            if self.closed or self.retries.get(address) is not attempt or attempt.job:
                return
            attempt.timer = None
            if detached:
                if attempt.screen is not None:
                    if not self._retry_valid(attempt, force=True):
                        return
                    attempt.screen.restoring(f'正在重新连接  ·  {plan.attempts}/{len(plan.delays)}')
                # The closed desktop owns this retry. Never use the picker's
                # current address, display settings or pairing state.
                peer = Peer(self.data, address, resume_pin=plan.fingerprint)
                peer.expected_public_id = plan.public_id
                attempt.desktop = Desktop(peer, ack_on_paint=True, device_hints=True)
                attempt.job = Job(peer, lambda job: attempt.desktop.run(dict(plan.config)))
                attempt.job.resume = plan
                return
            del self.retries[address]
            if self.selected() != address:
                self.note.set('地址已更改，已停止自动重连')
                self.cancel_button.state(['disabled'])
                return
            self.start('desktop', resume=plan)
        attempt.timer = self.window.after(delay, retry)

    def cancel_retry(self, address):
        attempt = self.retries.pop(address, None)
        if not attempt:
            return
        if attempt.timer is not None:
            self.window.after_cancel(attempt.timer)
        if attempt.job:
            if attempt.desktop is not None:
                attempt.desktop.cancel()
            else:
                attempt.job.peer.cancel()
        if attempt.screen is not None:
            attempt.screen.close()

    def _retry_valid(self, attempt, *, force=False, connected=False):
        plan = attempt.plan
        if self.retries.get(plan.address) is not attempt:
            return False
        if attempt.screen is None:
            return True
        valid = attempt.screen.check_retry(self.data, plan, force=force)
        if connected:
            peer = attempt.job.peer
            valid = (valid and not peer.temporary and
                     (peer.address, peer.fingerprint, peer.public_id) ==
                     (plan.address, plan.fingerprint, plan.public_id))
        if not valid:
            self.cancel_retry(plan.address)
            if not self.closed:
                if connected or getattr(attempt.screen, 'identity_changed', False) is True:
                    self._failed_retry(plan, 'identity')
                elif not self.job:
                    self.note.set('恢复窗口或配对状态已变化，自动重连已停止')
                self.refresh()
        return valid

    def poll_retries(self):
        for address, attempt in tuple(self.retries.items()):
            job = attempt.job
            if self.retries.get(address) is not attempt:
                continue
            screen = attempt.screen
            if self.closed or address in self.viewers:
                self.cancel_retry(address)
                continue
            if not self._retry_valid(attempt) or not job:
                continue
            if job.done.is_set():
                del self.retries[address]
                end_reason = getattr(job, 'end_reason', None) or 'unknown'
                if job.retryable and attempt.plan.auto_retry:
                    failure = notices.Interruption(address, self._target_label(address), end_reason, attempt.plan)
                    self.reconnect(attempt.plan, reason=job.error, detached=True, screen=screen, failure=failure)
                else:
                    if screen is not None:
                        screen.close()
                    self._failed_retry(attempt.plan, end_reason)
                self.refresh()
            elif not job.peer.cancelled.is_set() and not attempt.desktop.frames.empty():
                if not self._retry_valid(attempt, force=True, connected=True):
                    continue
                del self.retries[address]
                try:
                    if screen is not None:
                        if screen.still is not None and screen.still.matches(job.peer, attempt.desktop.receiver):
                            job.recovery_picture = screen.still
                        else:
                            screen.discard()
                    self.open_viewer(attempt.desktop, job, attempt.plan.config)
                finally:
                    if screen is not None:
                        job.recovery_picture = None
                        screen.close()

    def open_viewer(self, desktop, job, config):
        from windows.pc_viewer import Viewer
        address = job.peer.address
        if self.closed or address in self.viewers or job.peer.cancelled.is_set():
            job.peer.cancel()
            return
        self.viewers[address] = Viewer(self, desktop, job, config)
        if not self.job:
            self.note.set(('临时访问  ·  断开后失效  ·  ' if getattr(job.peer, 'temporary', False) is True
                           else '已连接到 ') + self.device_label(address))
        self.refresh()

    def _display_controls(self, enabled):
        state = ['!disabled'] if enabled else ['disabled']
        self.rate_box.state(state)
        self.adapt_box.state(state)

    def _interrupted_before_paint(self, job, desktop):
        """The host admitted this desktop but ended it before Tk opened its canvas."""
        peer = job.peer
        plan = None
        if peer.fingerprint and peer.public_id and not peer.temporary:
            config = dict(self.config)
            control = desktop.receiver.supports('input')
            if not control:
                config.update(input=False, adapt=False)
            plan = Reconnect(peer.address, peer.fingerprint, config, control, False,
                             public_id=peer.public_id, auto_retry=False)
        item = notices.Interruption(peer.address, self._target_label(peer.address), job.end_reason, plan)
        self._record_interruption(item, foreground=True)
        self.note.set(item.explanation)
        self.refresh()

    def start(self, mode, *, resume=None, renewal=None, control=True, temporary=False, file_address=None,
              release=None):
        self.show_search_note = False
        if self.closed or self.job or self._owner_job:
            return
        if mode == 'release' and release is None:
            return
        if release is not None:
            if self.busy_offer is not release:
                return
            if (not self._current_offer(release) or mode not in ('desktop', 'release') or temporary
                    or (isinstance(self.window, tk.Misc) and
                        (self._owner_confirmed is not release or mode != 'desktop'))
                    or file_address is not None or resume or renewal or not control):
                self._clear_offer()
                self.note.set('桌面状态已变化，请重新连接')
                return
        try:
            if file_address is not None and mode != 'files':
                raise PeerError('请选择对应的文件目标')
            ip = address_of(file_address if file_address is not None else self.address.get())
            if ip in self.local:
                raise PeerError('请选择另一台电脑')
        except PeerError as exc:
            self.note.set(str(exc))
            return
        viewer = self.viewers.get(ip)
        if temporary and (resume or renewal or mode not in ('desktop', 'files')):
            self.note.set('临时访问需要重新申请')
            return
        if temporary and (viewer or ip in self.transfers):
            self.note.set('请先关闭这台电脑的桌面和文件窗口，再申请临时访问')
            return
        if viewer and mode == 'desktop':
            self.switch(viewer)
            return
        if mode == 'files' and (viewer or ip in self.transfers):
            self.files(ip, expected_pin=viewer.job.peer.fingerprint if viewer else None,
                       expected_public_id=viewer.job.peer.public_id if viewer else None)
            return
        if getattr(self.transfers.get(ip), 'visit', None) is not None:
            self.note.set('请先关闭这台电脑的临时文件浏览，再申请常规连接')
            return
        if viewer or ip in self.retries:
            self.note.set('请先取消这台电脑的重连' if not viewer else '请先断开这台电脑的桌面连接')
            return
        if resume and (mode != 'desktop' or resume.address != ip):
            self.note.set('目标已变化，已停止自动重连')
            return
        if renewal and (mode != 'desktop' or resume or self.renewal is not renewal or renewal.address != ip):
            self._clear_offer()
            self.note.set('目标已变化，请重新连接')
            return
        self._clear_offer(taking=release)
        if getattr(self, 'presence', None):
            self.presence.pause()
        if mode == 'desktop' and ip in self.interruptions:
            self.dismiss_interruption(self.interruptions[ip], refresh=False)
        peer = (Peer(self.data, ip, temporary=True) if temporary else
                Peer(self.data, ip, resume_pin=resume.fingerprint if resume else None))
        if resume:
            peer.expected_public_id = resume.public_id
        if renewal:
            peer.renewal = (ip, renewal.fingerprint, renewal.public_id)
        self.mode = mode
        config = None
        if mode == 'desktop':
            plan = resume or renewal
            if not plan:
                self._check_picture_owner(ip)
            config = (dict(plan.config) if plan else
                      desktop_options(self.rate.get(), self.adapt.get(), control))
            if plan:
                self.rate.set(config['rate_kbps'])
                self.adapt.set(config['adapt'])
            if temporary:
                config['adapt'] = False
            self.picture_address = ip
            self.picture_settings[ip] = config['rate_kbps'], self.adapt.get()
            self._display_controls(False)
        desk = self.desktop = Desktop(peer, ack_on_paint=True, device_hints=True) if mode == 'desktop' else None
        def operation(job):
            peer.on_stage = job.stage
            if release is not None:
                peer.release_desktop(release)
                if mode == 'release':
                    return
                # Acknowledgement permits exactly one normal pinned attempt.
                # Never fall through to pairing or request another release.
                release.validate(peer)
            elif not resume:
                peer.prepare(job.report, mode == 'renew' or renewal is not None)
            if mode == 'desktop':
                if getattr(peer, 'temporary', False) is True:
                    config['adapt'] = False
                try:
                    desk.run(config)
                except SessionBusy as exc:
                    if control and not (release or resume or renewal or temporary):
                        job.desktop_offer = exc.desktop_offer(peer, config)
                    raise
            elif mode == 'files':
                return peer.places()
            elif getattr(peer, 'temporary', False) is True:
                peer.cancel()
                raise PeerError('机主只允许临时访问，请选择临时桌面或文件传输')
        self.config = config
        self.job = Job(peer, operation)
        self.job.resume = resume
        self.job.releasing = release is not None
        self.cancel_button.state(['!disabled'])
        if isinstance(getattr(self, 'window', None), tk.Misc):
            self._opening_preview = object()
        if desk is not None:
            self._connecting = pc_recovery.opening(self, self.job)
        elif self._opening_preview is not None:
            window_caption.private_preview(self.window)

    def file_visit(self, address, visit):
        """Only a live desktop or the file-only window can lend its authority."""
        if visit is not None:
            return visit
        viewer = self.viewers.get(address)
        if getattr(viewer, 'temporary', False) is True:
            return viewer.job.peer.visit
        dialog = self.transfers.get(address)
        return getattr(dialog, 'visit', None)

    def files(self, address, listing=None, paths=None, *, expected_pin=None, expected_public_id=None, visit=None):
        if self.closed:
            return
        if getattr(self.viewers.get(address), 'login', False) is True:
            self.note.set('Windows 登录期间无法传输文件')
            return
        visit = Hub.file_visit(self, address, visit)
        dialog = self.transfers.get(address)
        if dialog is None:
            dialog = self.transfers[address] = Transfers(self, address, listing, paths, expected_pin=expected_pin,
                                                        expected_public_id=expected_public_id, visit=visit)
        else:
            if getattr(dialog, 'visit', None) is not visit:
                self.note.set('请关闭已有文件窗口后再切换授权')
                return
            dialog.window.deiconify()
            dialog.window.lift()
            if ((expected_pin and dialog.expected_pin != expected_pin)
                    or (expected_public_id and dialog.expected_public_id != expected_public_id)):
                dialog.note.set('设备身份已变化，请关闭此窗口并重新连接')
                return
            if paths:
                dialog.drop(paths)
            elif not dialog.job:
                # Reopening shows all current locations. A drop into this
                # window keeps the explicitly selected destination above.
                dialog.reload()

    def cancel(self):
        checking = self._owner_job is not None
        self._clear_offer()
        if checking:
            self.note.set('已保留原桌面连接')
            self._buttons()
        elif self.job:
            releasing = getattr(self.job, 'releasing', False) is True
            if self.desktop is not None:
                self.cancel_retry(self.job.peer.address)
                self.desktop.cancel()
            else:
                self.job.peer.cancel()
            self.job = self.desktop = None
            self._finish_opening()
            self._display_controls(True)
            self.note.set('已停止等待，请重新连接确认原桌面状态' if releasing else '已取消连接')
            self.cancel_button.state(['disabled'])
        elif self.retries and self.selected() in self.retries:
            address = self.selected()
            self.cancel_retry(address)
            self.note.set('已取消自动重连  ·  ' + self.device_label(address))
            self.cancel_button.state(['disabled'])
            if not self.closed and hasattr(self, 'devices'):
                self.refresh()

    def poll(self):
        if self.closed:
            return
        self.poll_retries()
        self._poll_owner()
        self._poll_notice()
        self._table_status()
        if not self.results.empty():
            self.nearby = self.results.get()
            self.searching = False
            self.scan.config(text='搜索局域网')
            self.refresh()
            if self.show_search_note and not self.job:
                self.note.set(f'发现 {len(self.nearby)} 台电脑' if self.nearby else '未收到广播响应，可以直接输入 IP 连接。')
        job = self.job
        if job:
            self.note.set(self.progress_text(job))
            if self._connecting is not None:
                self._connecting.show(*pc_recovery.opening_text(self, job))
            if job.done.is_set():
                self._finish_opening()
                desktop = getattr(self, 'desktop', None)
                self.job = self.desktop = None
                self._display_controls(True)
                self.refresh()
                self.cancel_button.state(['disabled'])
                self.note.set(job.error or ('已断开原桌面' if self.mode == 'release' else '已完成'))
                if job.resume and isinstance(getattr(job, 'end_reason', None), str):
                    if job.retryable and job.resume.auto_retry:
                        failure = notices.Interruption(job.resume.address, self._target_label(job.resume.address),
                                                       job.end_reason, job.resume)
                        self.reconnect(job.resume, reason=job.error, detached=True, failure=failure)
                    else:
                        self._failed_retry(job.resume, job.end_reason)
                        self.refresh()
                elif job.resume and job.retryable:
                    self.reconnect(job.resume, reason=job.error)
                elif (desktop is not None and isinstance(getattr(job, 'end_reason', None), str)
                      and job.peer.phase in ('frame', 'stream')):
                    self._interrupted_before_paint(job, desktop)
                elif job.error and (job.authorization_required or job.changed
                                    or getattr(job, 'desktop_offer', None)
                                    or isinstance(getattr(job, 'conflict', None), str)):
                    self._offer(job)
                guest = getattr(job.peer, 'temporary', False) is True
                if guest and (job.error or self.mode != 'files'):
                    job.peer.cancel()
                if not job.error and self.mode == 'files':
                    extra = {'visit': job.peer.visit} if guest else {}
                    self.files(job.peer.address, job.result, expected_pin=job.peer.fingerprint,
                               expected_public_id=job.peer.public_id, **extra)
                    if guest:
                        self.note.set('临时文件访问  ·  关闭文件浏览后失效')
                    if not guest and job.result is not None and hasattr(self, 'names'):
                        self.names.connected(job.peer.address, job.peer.fingerprint, job.peer.public_id)
            elif self.desktop and not job.peer.cancelled.is_set() and not self.desktop.frames.empty():
                desktop = self.desktop
                self.job = self.desktop = None
                self._display_controls(True)
                try:
                    self.open_viewer(desktop, job, self.config)
                finally:
                    self._finish_opening()
        if not self.closed:
            self.timer = self.window.after(12 if self.desktop else 40, self.poll)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if getattr(self, 'presence', None):
            self.presence.close()
        self.window.after_cancel(self.timer)
        self.cancel()
        for item in tuple(self.interruptions.values()):
            self.dismiss_interruption(item, refresh=False)
        for address in tuple(self.retries):
            self.cancel_retry(address)
        for viewer in tuple(self.viewers.values()):
            viewer.close()
        for transfer in list(self.transfers.values()):
            transfer.close()
        if not self.embedded:
            self.window.destroy()


class Transfers:
    visit = None
    visit_expired = False
    expected_pin = None
    expected_public_id = None
    location = None
    roots = ()
    directories = frozenset()
    writable = True
    has_v2 = False
    page = None
    pending = ()
    report = ()
    previous_offsets = ()

    @cached_property
    def queued(self):
        # Keep exact root ids and components for every item, never a display path.
        return {}

    def initialize(self, hub, address, expected_pin, expected_public_id, offset=0, previous_offsets=(), *, visit=None):
        self.hub, self.address = hub, address
        self.visit = visit
        self.expected_pin = expected_pin
        self.expected_public_id = expected_public_id
        self.registry_key = address
        self.offset = offset
        self.previous_offsets = previous_offsets
        self.writable = False
        self.job = None
        self.closed = False
        self.drops = queue.SimpleQueue()
        self.entries = {}

    def __init__(self, hub, address, listing=None, paths=None, *, expected_pin=None,
                 expected_public_id=None, offset=0, previous_offsets=(), visit=None):
        self.initialize(hub,address,expected_pin,expected_public_id,offset,previous_offsets,visit=visit)
        title = '临时文件访问' if visit else '文件传输'
        self.window, body = panel(hub.window, title + '  ·  ' + hub.device_label(address), 'files')
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        t = _theme(self.window)
        u = t.u
        heading = row(body, (0, u(13)))
        _title(heading, '被控端文件', 'folder', major=True)
        if not visit:
            button(heading, '新窗口', self.duplicate, side='right', style='Outline.TButton')
        button(heading, '刷新位置', self.reload, side='right', style='Outline.TButton')
        t.label(heading, hub.device_label(address), 15, MUTED, BG).pack(side='left', padx=u(16), fill='x', expand=True)
        self.note = tk.StringVar(self.window)
        _note(body, self.note)
        # Keep the original or confirmed name visible during a read-only refresh.
        self.receipt = tk.StringVar(self.window)
        staging = _section(body, side='bottom', gap=(u(12),0), padding=(16, 11))
        send = row(staging)
        button(send, '选择本地文件…', self.pick)
        self.upload_btn = button(send, '上传到此目录…', self.confirm_upload, True, side='right')
        self.clear_btn = button(send, '清空', lambda: self.stage_upload(()), side='right')
        self.source = tk.StringVar(self.window)
        t.label(send, '', 14, MUTED, textvariable=self.source).pack(side='left', fill='x', expand=True, padx=u(6))
        self.stage_upload(())
        status = row(staging, (u(9),0))
        self.stop = button(status, '取消', self.cancel, side='right')
        self.stop.state(['disabled'])
        self.result_btn = button(status, '传输结果…', self.results, side='right')
        self.result_btn.state(['disabled'])
        activity = tk.Frame(status, bg=CARD)
        activity.pack(side='left', fill='x', expand=True, padx=(0, u(12)))
        progress_line = row(activity, (0, u(5)))
        t.label(progress_line, '传输进度', 13, MUTED).pack(side='left', padx=(0, u(12)))
        t.label(progress_line, '', 13, TEXT, textvariable=self.receipt).pack(side='left', fill='x', expand=True)
        t.style.configure('Transfer.Horizontal.TProgressbar', troughcolor=DARK, background=MINT,
                          bordercolor=LINE, lightcolor=MINT, darkcolor=MINT, thickness=u(8))
        self.progress = ttk.Progressbar(activity, maximum=1, style='Transfer.Horizontal.TProgressbar',
                                        takefocus=False)
        self.progress.pack(fill='x')

        browser = _section(body, expand=True, padding=(16, 13))
        nav = row(browser)
        self.volume = ttk.Combobox(nav, state='disabled', width=16, font=t.font(14))
        self.volume.pack(side='left', padx=(0,8))
        self.volume.bind('<<ComboboxSelected>>', self.choose_volume)
        self.up = button(nav, '上一级', self.parent)
        self.up.state(['disabled'])
        button(nav, '刷新', self.refresh, side='right')
        self.path = tk.StringVar(self.window, '读取位置中…')
        self.breadcrumb = ttk.Entry(nav, state='readonly', textvariable=self.path,
                                    font=t.font(14), width=12)
        self.breadcrumb.pack(side='left', fill='x', expand=True, padx=(0,6))
        self.tip = tk.StringVar(self.window)
        t.label(browser, '', 13, MUTED, textvariable=self.tip).pack(fill='x', pady=u(9))
        bar = tk.Frame(browser, bg=CARD)
        bar.pack(side='bottom', fill='x')
        self.download_btn = button(bar, '下载所选…', self.download, True)
        self.all_btn = button(bar, '全选本页', self.select_all)
        self.add_btn = button(bar, '加入清单', self.add_files)
        self.queue_btn = button(bar, '下载清单 (0)', self.review)
        self.next = button(bar, '下一页', self.forward, side='right')
        self.prev = button(bar, '上一页', self.back, side='right')
        self.next.state(['disabled'])
        self.prev.state(['disabled'])
        self.items = table(browser, ('name','size'), ('名称','大小'))
        self.items.configure(selectmode='extended')
        self.items.tag_configure('folder', foreground=MINT)
        self.items.bind('<Return>', lambda e: self.download())
        self.items.bind('<BackSpace>', lambda e: self.parent())
        self.items.bind('<Control-a>', self.select_all)
        self.items.bind('<<TreeviewSelect>>', self.selection_changed)
        self.items.bind('<Double-1>', lambda e: self.download() if self.items.identify_row(e.y) else None)
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.drops.put)
        self.timer = self.window.after(60, self.poll)
        if paths:
            self.drops.put(paths)
        if listing is not None:
            self.display(listing)
        else:
            self.reload()

    def display(self, listing):
        if not isinstance(listing, FilePage):
            # A legacy post-upload refresh returns only the rows and more flag.
            rows, more = listing
            listing = FilePage(self.location, self.roots, rows, more, self.writable or not self.roots)
        self.page = listing
        if not self.offset:
            self.previous_offsets = ()
        self.location, self.roots, self.writable = listing.location, listing.roots, listing.writable
        self.has_v2 = self.has_v2 or bool(self.roots)
        rows, more = listing.rows, listing.more
        places = listing.is_places
        count = sum(r.key != 'transfer' for r in self.roots)
        can_upload = any(r.writable for r in self.roots)
        if hasattr(self, 'volume'):
            self.upload_btn.state(['!disabled' if self.pending and self.writable else 'disabled'])
            self.volume.configure(values=[item.name + ('' if item.writable else ' · 只读') for item in self.roots],
                                  state='readonly' if self.roots else 'disabled')
            self.show_volume()
            self.up.state(['!disabled' if self.location else 'disabled'])
            self.path.set(self.where())
            self.breadcrumb.xview_moveto(1)
            self.items.heading('name', text='被控端位置' if places else '名称')
            self.items.heading('size', text='权限' if places else '大小')
            page = len(self.previous_offsets) + 1 if self.previous_offsets else self.offset // file_transfer.PAGE_SIZE + 1
            if places:
                self.tip.set('双击位置或选中后点「打开位置」。' +
                             ('上传前请选择可写位置和目标文件夹。' if can_upload else '可浏览文件夹并多选文件下载。'))
            else:
                self.tip.set(f'第 {page} 页  ·  {len(rows)} 项'
                             '     双击进入文件夹，Ctrl / Shift 多选文件。跨页或跨目录下载请先加入清单。')
        self.items.delete(*self.items.get_children())
        self.entries = {}
        self.directories = {name for name, size in rows if size is None}
        if places:
            for index, root in enumerate(self.roots):
                kind = '传输目录' if root.key == 'transfer' else root.name
                self.items.insert('', 'end', iid=f'place{index}', values=(
                    kind, '可下载、上传' if root.writable else '只读，可下载'), tags=('folder',))
                self.entries[f'place{index}'] = root
        for index, (name, size) in enumerate(rows):
            self.entries[f'file{index}'] = name, size
            self.items.insert('', 'end', iid=f'file{index}', values=(name, '文件夹' if size is None else size_text(size)),
                              tags=('folder',) if size is None else ())
        self.next.state(['!disabled' if more else 'disabled'])
        self.prev.state(['!disabled' if self.offset else 'disabled'])
        self.selection_changed()
        if not self.roots:
            hint = '兼容模式仅支持传输目录。浏览磁盘需要接收端支持新版文件访问。'
        elif not count:
            mode = '（只读）' if not can_upload else ''
            hint = f'目前仅开放传输目录{mode}。请在被控端为这台电脑开放磁盘，再点「刷新位置」。'
        elif places:
            hint = f'已开放 {count} 个磁盘或位置。' + ('请选择要浏览的位置。' if can_upload else self.read_only_hint())
        elif self.writable:
            hint = '可下载，也可上传到当前目录。同名文件自动编号，保留原件。'
        else:
            hint = self.read_only_hint()
        self.note.set(hint)

    def read_only_hint(self):
        scope = '当前位置' if self.location else '所有位置'
        other = '切换到可写位置，或' if any(r.writable for r in self.roots) else ''
        return f'{scope}只读，可浏览和下载。上传请{other}在被控端调整权限后点「刷新位置」。'

    def show_volume(self):
        if self.location:
            self.volume.current(next(i for i,r in enumerate(self.roots) if r.key == self.location.root))
        else:
            self.volume.set('选择位置…' if self.roots else '传输目录 · 兼容模式')

    def where(self):
        if not self.location:
            return '被控端的磁盘和目录' if self.roots else '传输目录'
        name = next((r.name for r in self.roots if r.key == self.location.root), self.location.root)
        return name.rstrip('/\\') + '/' + '/'.join(self.location.path)

    def duplicate(self):
        if self.closed or self.visit or not self.expected_pin or not self.page:
            return
        other = Transfers(self.hub, self.address, self.page, expected_pin=self.expected_pin,
                          expected_public_id=self.expected_public_id, offset=self.offset,
                          previous_offsets=self.previous_offsets)
        other.registry_key = object()
        self.hub.transfers[other.registry_key] = other

    def parent(self):
        if self.location and self.location.path:
            self.navigate(self.location.parent())
        elif self.location:
            self.reload()

    def choose_volume(self, _=None):
        index = self.volume.current()
        if 0 <= index < len(self.roots):
            selected = self.roots[index].key
            self.show_volume()
            self.navigate(Location(selected))

    def reload(self):
        self.navigate(None, places=True)

    def forward(self):
        if self.page and self.page.more:
            self.refresh(self.page.next_offset or self.offset + file_transfer.PAGE_SIZE)

    def back(self):
        if self.offset:
            self.refresh(self.previous_offsets[-1] if self.previous_offsets else
                         max(0, self.offset - file_transfer.PAGE_SIZE))

    def navigate(self, location, offset=0, *, places=False, refresh=False):
        roots = self.roots
        legacy = not self.has_v2
        flat = location is None and self.page is not None and not roots
        def operation(job):
            if places:
                return job.peer.places(legacy=legacy)
            if flat:
                rows, more = job.peer.listing(offset)
                return FilePage(None, (), rows, more, True, offset + len(rows) if more else None)
            return job.peer.browse(location, offset, roots=roots, refresh=refresh)

        def done(job):
            if job.peer.cancelled.is_set() and not job.rejected:
                self.note.set('已取消读取目录')
            elif self.succeeded(job):
                if not self.expected_pin:
                    self.expected_pin = job.peer.fingerprint
                if not self.expected_public_id:
                    self.expected_public_id = job.peer.public_id
                if offset > self.offset:
                    self.previous_offsets += (self.offset,)
                elif offset < self.offset:
                    self.previous_offsets = self.previous_offsets[:-1]
                self.offset = offset
                self.display(job.result)
            elif self.page is None:
                self.writable = False
                # Keep the same native callback target after a failed probe.
                while True:
                    try:
                        self.drops.get_nowait()
                    except queue.Empty:
                        break
        self.run(operation, done)

    def run(self, operation, complete):
        if self.closed:
            return
        if self.visit_expired:
            self.note.set('临时访问已结束，请关闭文件浏览后重新申请')
            return
        if self.job:
            self.note.set('请等待当前传输结束')
            return
        self.progress.config(value=0)
        self.stop.config(text='取消')
        self.stop.state(['!disabled'])
        self.complete = complete
        peer = self.visit.borrow() if self.visit else Peer(self.hub.data, self.address)
        peer.expected_pin = self.expected_pin
        peer.expected_public_id = self.expected_public_id
        self.job = Job(peer, operation)

    def succeeded(self, job):
        if job.peer.cancelled.is_set() and job.result is None and not job.rejected:
            self.note.set('已取消，已完成的文件会保留')
        elif job.error:
            self.note.set(job.error)
        else:
            return True
        return False

    def refresh(self, offset=0):
        if (self.page and self.page.is_places) or (self.page is None and not self.writable):
            self.reload()
        else:
            self.navigate(self.location, offset, refresh=not offset and self.location is not None)

    def invalidate(self):
        # A removed volume must not remain a selectable destination. Keep
        # confirmed receipts and the queue, but require fresh roots for either direction.
        self.writable = False
        self.page = self.location = None
        self.roots = ()
        self.offset = 0
        self.previous_offsets = ()
        self.entries = {}
        self.directories = frozenset()
        self.items.delete(*self.items.get_children())
        self.next.state(['disabled'])
        self.prev.state(['disabled'])
        if hasattr(self, 'volume'):
            self.volume.configure(values=(), state='disabled')
            self.volume.set('请刷新位置')
            self.up.state(['disabled'])
            self.upload_btn.state(['disabled'])
            self.path.set('请重新读取被控端位置')
            self.tip.set('文件权限或设备身份已变化。请刷新位置，未完成的文件不会自动重传。')
        self.selection_changed()

    def file_caption(self):
        label = getattr(self.hub, 'device_label', None)
        name = label(self.address) if label else None
        return name if isinstance(name, str) and name else self.address

    def binding_active(self):
        return not self.closed

    def pick(self):
        if not self.job and self.binding_active():
            paths = filedialog.askopenfilenames(parent=self.window, title='选择要上传的本地文件（可多选）')
            if paths and self.binding_active():
                self.drop(paths)

    def drop(self, paths):
        if self.closed:
            return
        if isinstance(paths, str):
            self.note.set(paths)
        elif self.job:
            self.drops.put(paths)
        elif paths:
            self.stage_upload(tuple(dict.fromkeys(self.pending + tuple(map(Path, paths)))))
            if self.writable or (not self.location and any(r.writable for r in self.roots)):
                self.note.set('请进入被控端的可写目录，再点「上传到此目录」。')
            elif self.roots:
                self.note.set(self.read_only_hint())
            else:
                self.note.set('请在被控端核对文件访问权限，再点「刷新位置」选择目标目录。')

    def stage_upload(self, paths):
        self.pending = paths
        if hasattr(self, 'source'):
            label = f'已选 {len(paths)} 个本地文件    ' + paths[-1].name if paths else '也可将文件拖到此窗口'
            self.source.set(label)
            self.clear_btn.state(['!disabled' if paths else 'disabled'])
            self.upload_btn.state(['!disabled' if paths and self.writable else 'disabled'])

    def confirm_upload(self):
        if self.closed or self.job or not self.pending or not self.writable:
            return
        paths, page = self.pending, self.page
        if page is None or page.is_places:
            return
        where = self.where()
        preview = '\n'.join(str(path) for path in paths[:4])
        if len(paths) > 4:
            preview += f'\n另有 {len(paths) - 4} 个文件'
        message = (f'将 {len(paths)} 个本地文件上传到以下目录？\n\n被控端    {self.file_caption()}\n'
                   f'目标目录    {where}\n\n{preview}\n\n同名文件会自动编号，已有文件将保留。')
        if (messagebox.askyesno('确认上传目录', message, parent=self.window, default='no')
                and self.binding_active() and not self.job and self.page is page and self.pending is paths):
            self.stage_upload(())
            self.upload(paths)

    def upload(self, paths):
        if self.closed or self.job or not paths:
            return
        if not self.writable or (self.page and self.page.is_places):
            self.note.set('当前目录只读，请在被控端调整权限')
            return
        location, roots = self.location, self.roots
        paths = tuple(paths)
        destination = self.file_caption() + '    ' + self.where()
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
                job.batch = len(saved), len(paths)
                job.report(f'正在上传第 {len(saved) + 1}/{len(paths)} 个文件…')
                try:
                    saved.append(job.peer.upload(path, job.progress, waiting=waiting, location=location))
                except UploadUnconfirmed as exc:
                    unconfirmed = exc.name
                    raise
            # Listing uses a new connection. It cannot undo a valid receipt.
            job.stop_text = '停止刷新'
            job.report(f'已保存 {len(saved)} 个文件，正在刷新列表…')
            if not job.peer.cancelled.is_set():
                return job.peer.browse(location, roots=roots) if location else job.peer.listing()

        def done(job):
            self.record(job, '上传', destination, tuple(map(str, paths)), saved, unconfirmed=unconfirmed)
            if unconfirmed:
                prefix = f'已保存 {len(saved)} 个文件。' if saved else ''
                self.receipt.set(prefix + '待核对原文件名  ' + unconfirmed)
                self.note.set(job.error)
                return
            if saved:
                rest = f'，另有 {len(paths) - len(saved)} 个未完成' if len(saved) < len(paths) else ''
                self.receipt.set(f'已保存 {len(saved)} 个文件{rest}    ' + saved[-1])
            if len(saved) == len(paths) and job.result is None:
                self.note.set('已停止刷新，保存结果不受影响。' if job.peer.cancelled.is_set()
                              else '文件已保存，列表刷新失败。请手动刷新。')
            elif self.succeeded(job):
                self.offset = 0
                self.display(job.result)

        self.run(operation, done)

    def selected_names(self):
        return [self.entries[item][0] if item in getattr(self, 'entries', {}) else self.items.set(item, 'name')
                for item in self.items.selection()]

    def selection_changed(self, event=None):
        if not hasattr(self, 'download_btn'):
            return
        places = self.page and self.page.is_places
        names = [] if places else self.selected_names()
        has_folder = any(name in self.directories for name in names)
        action = ('打开位置' if places else '打开文件夹' if has_folder else
                  f'下载所选 ({len(names)})…' if names else '下载所选…')
        self.download_btn.config(text=action)
        self.download_btn.state(['!disabled' if self.page else 'disabled'])
        self.all_btn.state(['disabled' if not self.page or places else '!disabled'])
        self.add_btn.state(['!disabled' if names and not has_folder else 'disabled'])
        self.queue_btn.config(text=f'下载清单 ({len(self.queued)})')
        self.queue_btn.state(['!disabled' if self.queued else 'disabled'])

    def select_all(self, event=None):
        if self.page and not self.page.is_places:
            rows = [item for item, (_, size) in self.entries.items() if size is not None]
            self.items.selection_set(*rows)
            if not rows:
                self.note.set('本页没有可选的普通文件')
        return 'break'

    def choices(self, names):
        where = self.where().rstrip('/') + '/'
        return {(self.location, name): where + name for name in names}

    def add_files(self):
        if self.job or self.closed or not self.page or self.page.is_places:
            return
        names = self.selected_names()
        if not names or any(name in self.directories for name in names):
            self.note.set('请只选择普通文件加入下载清单')
            return
        self.queued.update(self.choices(names))
        self.selection_changed()
        self.note.set(f'清单已有 {len(self.queued)} 个文件。可继续浏览其他目录，点「下载清单」统一保存。')

    def review(self):
        if self.closed or self.job or not self.queued:
            return
        box, body = panel(self.window, '下载清单')
        box.transient(self.window)
        line(body, '下载清单', 16, TEXT).pack(fill='x')
        line(body, self.file_caption() + '    ·    所有文件将保存到同一个本地目录，重名时自动编号。').pack(
            fill='x', pady=(6, 12))
        controls = tk.Frame(body, bg=BG)
        controls.pack(side='bottom', fill='x')
        files = table(body, ('path',), ('被控端文件',))
        keys = list(self.queued)
        for index, key in enumerate(keys):
            files.insert('', 'end', iid=str(index), values=(self.queued[key],))

        def remove():
            for ident in files.selection():
                self.queued.pop(keys[int(ident)], None)
                files.delete(ident)
            self.selection_changed()
            if not self.queued:
                box.destroy()

        def save():
            box.destroy()
            if self.binding_active():
                self.download_files(dict(self.queued))

        button(controls, '移除所选', remove)
        button(controls, '下载清单全部文件…', save, True, side='right')
        button(controls, '继续选择', box.destroy, side='right')
        box.bind('<Escape>', lambda _: box.destroy())
        box.grab_set()

    def download(self):
        if self.job or self.closed:
            return
        if self.page and self.page.is_places:
            selected = self.items.selection()
            if len(selected) == 1 and selected[0] in self.entries:
                self.navigate(Location(self.entries[selected[0]].key))
            else:
                self.note.set('请先选择一个被控端位置')
            return
        names = self.selected_names()
        if not names:
            self.note.set('请先选择要下载的文件')
            return
        location = self.location
        if any(name in self.directories for name in names):
            if len(names) != 1 or not location:
                self.note.set('请逐个打开文件夹，或只选择普通文件下载')
                return
            try:
                self.navigate(location.child(names[0]))
            except PeerError as error:
                self.note.set(str(error))
            return
        self.download_files(self.choices(names))

    def download_files(self, choices):
        if self.closed or self.job or not choices:
            return
        available = {root.key for root in self.roots}
        if (any(location and location.root not in available for location, _ in choices)
                or (not self.page and not self.writable)):
            self.note.set('清单中有未开放的位置。请在被控端核对权限后点「刷新位置」，或移除对应文件。')
            return
        total = len(choices)
        folder = filedialog.askdirectory(parent=self.window, title=f'选择本地保存目录（{total} 个文件）', mustexist=True)
        if not folder or not self.binding_active() or self.job:
            return
        saved = []

        def operation(job):
            job.stop_text = '取消下载'
            for location, name in choices:
                if job.peer.cancelled.is_set():
                    return
                job.batch = len(saved), total
                job.report(f'正在下载第 {len(saved) + 1}/{total} 个文件…')
                saved.append(job.peer.download(name, folder, job.progress, location=location))
            return saved

        def done(job):
            for key in list(choices)[:len(saved)]:
                self.queued.pop(key, None)
            self.selection_changed()
            self.record(job, '下载', str(folder), tuple(choices.values()), [path.name for path in saved])
            summary = f'已下载并校验 {len(saved)} 个文件'
            if len(saved) == total:
                self.note.set(summary + '    ' + str(saved[0] if total == 1 else folder))
            else:
                reason = '已取消' if job.peer.cancelled.is_set() and not job.rejected else job.error
                self.note.set(f'{summary}，{total - len(saved)} 个未完成。{reason}')

        self.run(operation, done)

    def record(self, job, action, destination, sources, saved, *, unconfirmed=None):
        rows = []
        for index, source in enumerate(sources):
            if index < len(saved):
                rows.append((source, saved[index], '已保存' if action == '上传' else '已校验'))
            elif index > len(saved):
                rows.append((source, '', '未开始'))
            elif unconfirmed:
                rows.append((source, unconfirmed, '待核对'))
            else:
                cancelled = job.peer.cancelled.is_set() and not job.rejected
                rows.append((source, '', '已取消' if cancelled else '失败'))
        self.report = f'{action}完成 {len(saved)} / {len(sources)}', destination, rows
        if hasattr(self, 'result_btn'):
            self.result_btn.state(['!disabled'])
        remember = getattr(getattr(self,'hub',None),'transfer_completed',None)
        if remember and not self.visit:
            remember(self.address,self.report)

    def results(self):
        if self.closed or not self.report:
            return
        show_report(self.window,self.report)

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
                if job.authorization_required:
                    job.error = FILE_PERMISSION
                # A late listing must not restore a revoked location.
                if not self.visit_expired:
                    complete(job)
                    if job.access_changed:
                        self.invalidate()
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

    def expire_visit(self):
        if not self.closed and self.visit:
            self.visit_expired = True
            self.cancel()
            self.invalidate()
            self.note.set('临时访问已结束，请关闭文件浏览后重新申请')

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.cancel()
        if self.visit:
            self.visit.close_files()
        self.complete = None
        self.native.close()
        self.window.after_cancel(self.timer)
        self.hub.transfers.pop(getattr(self, 'registry_key', self.address), None)
        self.window.destroy()
