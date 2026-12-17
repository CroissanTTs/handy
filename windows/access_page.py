"""Per-device settings. Artwork and labels never participate in authorization."""

from dataclasses import dataclass, replace
from contextlib import contextmanager
import tkinter as tk
from tkinter import ttk, messagebox

from windows import device_names, device_profiles, file_grants as grants, look_editor, name_ui, pc_pairing, visuals as v
from windows.devices_ui import clickable, menu_at
from windows.look_editor import artwork, tool

SCOPE = {'off': '未开启', 'folder': '传输目录 · 读写', 'read': '全部文件 · 只读', 'write': '全部文件 · 读写'}
ERRORS = (ValueError, OSError, KeyError, AttributeError, RecursionError, TypeError)


@dataclass(frozen=True)
class Record:
    device: grants.Device
    grant: grants.Grant | None

    @property
    def key(self):
        group, raw = grants.identity(self.device.cert)
        return group + ':' + raw.hex()

    @property
    def access(self):
        return self.device.lease.access if self.device.lease else None

    @property
    def scope(self):
        if not self.device.files:
            return 'off'
        if self.grant:
            return 'write' if self.grant.writable else 'read'
        return 'folder'

    @property
    def name(self):
        return v.clean(self.device.name, 28) or '已配对设备'


def records(runtime):
    with pc_pairing.LOCK:
        devices = grants.paired_devices(runtime, include_disabled=True)
        active = {key: g for key, g, _ in runtime.file_grants.entries()}
        rows = [Record(d, active.get(grants.identity(d.cert))) for d in devices]
        return sorted(rows, key=lambda r: (r.name.casefold(), r.key))


def _check(runtime, record):
    device, book = record.device, runtime.file_grants
    if device.lease:
        if device.lease.pairs.path != runtime.pc_pairs.path:
            raise PermissionError()
        device.lease.check(refresh=True)
    if device not in grants.paired_devices(runtime, include_disabled=True):
        raise PermissionError()
    key = grants.identity(device.cert)
    if book.current(key, refresh=True) is not record.grant:
        raise PermissionError()
    return key


def change_scope(runtime, record, scope):
    with pc_pairing.LOCK:
        book = runtime.file_grants
        key = _check(runtime, record)
        if not record.device.files or book.unavailable or book.pending_revoke():
            raise PermissionError()
        if scope == 'folder':
            if record.grant and not book.revoke_if_current(key, record.grant):
                raise PermissionError()
        elif scope in ('read', 'write'):
            grants.authorize_device(runtime, record.device, writable=scope == 'write', seconds=None)
        else:
            raise ValueError('无效的文件范围')


def change_access(runtime, record, flag, value):
    with pc_pairing.LOCK:
        _check(runtime, record)
        previous = record.access
        if not previous or flag not in ('view', 'control', 'files', 'clipboard') or type(value) is not bool:
            raise ValueError('此设备不支持该权限')
        changes = {flag: value}
        if not value:
            changes['clipboard'] = False
        runtime.pc_pairs.update_access(
            record.device.cert.hex(), replace(previous, **changes), expected=previous
        )


def remove_device(runtime, record):
    with pc_pairing.LOCK:
        _check(runtime, record)
        if not record.access:
            raise PermissionError()
        runtime.pc_pairs.remove(record.device.cert.hex())


@contextmanager
def local_review(runtime):
    # Use the existing receiver interlock before opening any permission prompt.
    review = runtime.file_grants.reviewing
    if review.is_set():
        raise PermissionError()
    review.set()
    try:
        if runtime.office is not None:
            runtime.office.begin_file_review()
        yield
    finally:
        review.clear()


class AccessPage:
    def __init__(self, home, page):
        self.home, self.runtime, self.t = home, home.app.runtime, home.theme
        self.selection, self.signature, self.narrow = '', None, False
        self.offset, self.busy = 0, False
        t, u, app = self.t, self.t.u, home.app
        head = home._heading(page, '设备与权限')
        tool(head, t, 'refresh-cw', '刷新授权记录', self.reload).pack(side='right')
        self.hint = t.label(page, '', 14, v.TEXT, v.BASE, width=1)
        self.hint.pack(fill='x', pady=(0, u(18)))
        self.actions = tk.Frame(page, bg=v.BASE)
        self.actions.pack(side='bottom', fill='x', pady=(u(14), 0))
        home.revoke = t.button(self.actions, '撤销全部', app.revoke, 'Warning.TButton')
        home.revoke.pack(side='right')
        app.grant_button = t.button(self.actions, '文件访问', app.manage_files)
        app.clipboard_button = t.button(self.actions, '剪贴板', app.manage_clipboard)
        home.trusted = t.button(self.actions, '电脑授权', app.trusted_pcs, 'Ghost.TButton')
        home.transfers = tool(self.actions, t, 'folder-open', '打开快捷传输目录', app.open_transfers)
        for b in (app.grant_button, app.clipboard_button, home.trusted, home.transfers):
            b.pack(side='left', padx=(0, u(8)))
        self.body = tk.Frame(page, bg=v.BASE)
        self.body.pack(fill='both', expand=True)
        self.body.columnconfigure(2, weight=1)
        self.listing = tk.Frame(self.body, bg=v.BASE)
        self.line = tk.Frame(self.body, bg=v.THIN, width=1)
        self.detail = tk.Frame(self.body, bg=v.BASE)
        self.items = {}

    def resize(self, width):
        narrow = width < self.t.u(785)
        if narrow != self.narrow:
            self.narrow = narrow
            self.reload()

    def reload(self):
        self.signature = None
        self.refresh()

    def refresh(self):
        if self.busy:
            return
        runtime = self.runtime
        try:
            rows = records(runtime) if hasattr(runtime, 'pc_pairs') else []
            err = runtime.file_grants.unavailable or runtime.file_grants.pending_revoke()
            note = (
                '磁盘权限需复核，请打开「文件访问」。'
                if err
                else '按设备保存权限。文件访问仅限当前系统用户可访问的位置。'
            )
        except ERRORS:
            rows, note = [], '暂时无法读取配对记录。请检查本机授权文件后刷新。'
        items = {}
        for r in rows:
            detected = device_profiles.kind_for(runtime.data, r.key, 'unknown' if r.access else 'android')
            items[r.key] = (r, detected, self.home.prefs.look(r.key, detected))
        labels = device_names.labels(runtime.data, items)
        titles = {key: name_ui.caption(self.home.prefs, key, r.name, labels=labels)
                  for key, (r, _, _) in items.items()}
        signature = (
            note,
            tuple(
                (key, r.device.name, r.device.anchor, r.access, id(r.grant), detected, look, titles[key])
                for key, (r, detected, look) in items.items()
            ),
        )
        if self.signature == signature:
            return
        self.titles = titles
        self.items, self.signature = items, signature
        self.hint.configure(text=note, fg=v.TEXT)
        self.choose(self.selection if self.selection in items else next(iter(items), ''))

    def choose(self, key):
        self.selection = key
        t, u = self.t, self.t.u
        for parent in (self.detail, self.listing):
            for w in parent.winfo_children():
                w.destroy()
        if not key:
            self.listing.grid_remove()
            self.line.grid_remove()
            self.detail.grid(row=0, column=0, columnspan=3, sticky='nsew', pady=u(48))
            t.label(self.detail, '', bg=v.BASE, image=t.icon('shield-check', v.MUTED, 36)).pack()
            t.label(self.detail, '还没有已授权的设备', 18, v.INK, v.BASE, True).pack(pady=u(12))
            t.button(
                self.detail,
                '共享本机',
                lambda: self.home.select_page('share'),
                'Outline.TButton',
                'monitor-up',
            ).pack()
            return
        self.listing.grid(row=0, column=0, sticky='nw')
        self.line.grid(row=0, column=1, sticky='ns', padx=u(10 if self.narrow else 21))
        self.detail.grid(row=0, column=2, columnspan=1, sticky='new', pady=0)
        keys = list(self.items)
        limit = 6
        self.offset = keys.index(key) // limit * limit
        for item in keys[self.offset : self.offset + limit]:
            self._entry(item)
        if len(keys) > limit:
            strip = tk.Frame(self.listing, bg=v.BASE)
            strip.pack(fill='x')
            for side, delta, icon, title in [
                ('left', -limit, 'chevron-left', '上一页'),
                ('right', limit, 'chevron-right', '下一页'),
            ]:
                n = self.offset + delta
                b = tool(strip, t, icon, title, lambda i=n: self.choose(keys[i]))
                b.pack(side=side)
                if not 0 <= n < len(keys):
                    b.state(['disabled'])
            t.label(strip, f'{self.offset//limit+1} / {(len(keys)+limit-1)//limit}', 13, v.MUTED, v.BASE).pack(
                pady=u(8)
            )
        self._details(*self.items[key])

    def _entry(self, key):
        r, _, look = self.items[key]
        t, u, active = self.t, self.t.u, key == self.selection
        bg = v.SOFT if active else v.BASE
        tile = ttk.Frame(
            self.listing,
            style='Hero.TFrame' if active else 'Plain.TFrame',
            width=u(156 if self.narrow else 258),
            height=u(60 if self.narrow else 72),
            padding=u(7),
        )
        tile.pack(pady=(0, u(5)))
        tile.pack_propagate(False)
        holder = tk.Frame(tile, bg=bg, width=u(36 if self.narrow else 52))
        holder.pack(side='left', fill='y', padx=(0, u(7)))
        art = t.label(holder, bg=bg)
        art.place(relx=0.5, rely=0.5, anchor='center')
        artwork(art, look, u(34 if self.narrow else 48), u(41), small=True)
        if not self.narrow:
            t.label(tile, bg=bg, image=t.icon('chevron-right', v.MUTED, 15)).pack(side='right')
        text = tk.Frame(tile, bg=bg)
        text.pack(side='left', fill='x', expand=True)
        t.label(text, self.titles[key], 14, v.INK, bg, True, width=1).pack(fill='x')
        note = self.home.prefs.label(key)
        second = note if note and note != self.titles[key] else v.model_name(look[0])
        t.label(text, second, 12, v.MUTED, bg, width=1).pack(fill='x', pady=(u(4), 0))
        clickable(tile, lambda: self.choose(key))

    def _name(self, r, *, sharing=False):
        # A controller is known by its authenticated credential. Never use an incoming
        # address to create a new outgoing connection or reuse an unrelated host key.
        root, data = self.home.root, self.runtime.data
        identity = r.name + '   ·   ' + r.key.split(':')[1][:12].upper()
        if sharing:
            self.home.app._local_dialog(
                'sharing_settings', lambda: name_ui.share(root, self.t, data, r.key, identity, self.reload)
            )
        else:
            self.editor = name_ui.edit(
                root, self.t, name_ui.Target(data, r.key), lambda _: self.reload(), identity=identity,
                valid=lambda: r.key in self.items and self.items[r.key][0].device.anchor == r.device.anchor,
            )

    def _details(self, r, detected, look):
        t, u = self.t, self.t.u
        head = tk.Frame(self.detail, bg=v.BASE)
        head.pack(fill='x', pady=(u(5), u(14)))
        art = t.label(head, bg=v.BASE)
        art.pack(side='left', padx=(0, u(11)))
        artwork(art, look, u(66 if self.narrow else 116), u(59 if self.narrow else 79))

        def edit():
            self.editor = look_editor.edit(
                self.home.root, t, self.home.prefs, r.key, detected, self.reload, incoming=True
            )

        clickable(art, edit)
        if self.narrow:
            def more():
                menu_at(settings, [('本地备注与外观', edit), ('共享发现设置', lambda: self._name(r, sharing=True))])

            settings = tool(head, t, 'ellipsis', '更多设备设置', more)
            settings.pack(side='right')
        else:
            tool(head, t, 'network', '共享发现设置', lambda: self._name(r, sharing=True)).pack(side='right')
            tool(head, t, 'monitor-smartphone', '本地备注与外观', edit).pack(side='right')
        tool(head, t, 'pencil-line', '修改设备名称', lambda: self._name(r)).pack(side='right')
        info = tk.Frame(head, bg=v.BASE)
        info.pack(side='left', fill='x', expand=True)
        t.label(info, self.titles[r.key], 17 if self.narrow else 19, v.INK, v.BASE, True, width=1).pack(fill='x')
        code = r.key.split(':')[1][:12].upper()
        t.label(
            info,
            code + ('   ·   ' + (r.name if r.name != self.titles[r.key] else v.model_name(look[0]))
                    if not self.narrow else ''),
            12 if self.narrow else 13,
            v.MUTED,
            v.BASE,
            width=1,
        ).pack(fill='x', pady=(u(5), 0))
        access = r.access
        for flag, title, sub in [
            ('view', '允许查看画面', '允许此设备接收桌面画面'),
            ('control', '键盘与鼠标', '允许向本机发送操作指令'),
            ('files', '文件访问', '可单独调整文件范围'),
            ('clipboard', '剪贴板', '需同时开放画面、键鼠和文件'),
        ]:
            tk.Frame(self.detail, bg=v.THIN, height=1).pack(fill='x')
            row = tk.Frame(self.detail, bg=v.BASE, pady=u(11 if self.narrow else 15))
            row.pack(fill='x')
            if flag == 'files':
                self.scope = t.button(
                    row, SCOPE[r.scope], lambda: self._scope_menu(r), 'Ghost.TButton', 'chevron-down', v.ACCENT
                )
                if r.device.files:
                    self.scope.pack(side='right', padx=(u(4), 0))
                    sub = (
                        '磁盘访问仅限本次授权时段'
                        if r.grant and r.grant.deadline is not None
                        else '已记住，下次连接无需再授权' if r.grant else '仅限快捷传输目录'
                    )
            if access:
                enabled = tk.BooleanVar(row, getattr(access, flag))
                b = ttk.Checkbutton(
                    row,
                    style='PageSwitch.TCheckbutton',
                    variable=enabled,
                    cursor='hand2',
                    command=lambda f=flag, txt=title, var=enabled: self._toggle(r, f, txt, var),
                )
                b.pack(side='right', before=self.scope if flag == 'files' and r.device.files else None)
                if flag == 'files' and not access.files:
                    sub = '开启后仅限快捷传输目录'
            elif flag in ('view', 'control'):
                sub = '由安卓配对管理'
                t.label(row, bg=v.BASE, image=t.icon('check', v.GREEN, 20)).pack(side='right')
            elif flag == 'clipboard':
                sub = '在手机发起同步后核对设备'
                t.button(row, '管理同步', self.home.app.manage_clipboard, 'Ghost.TButton').pack(side='right')
            t.label(row, title, 14, v.INK, v.BASE, True, width=1).pack(fill='x')
            if not self.narrow:
                t.label(row, sub, 13, v.MUTED, v.BASE, width=1).pack(fill='x', pady=(u(5), 0))
        tk.Frame(self.detail, bg=v.THIN, height=1).pack(fill='x')
        if access:
            t.button(
                self.detail,
                '撤销设备授权',
                lambda: self._confirm(
                    r, '撤销这台设备的授权并断开会话', lambda: remove_device(self.runtime, r)
                ),
                'Warning.TButton',
                'unlink',
                v.RED,
            ).pack(anchor='w', pady=(u(12), 0))

    def _toggle(self, r, flag, title, var):
        value = var.get()
        var.set(not value)
        note = ('允许' if value else '关闭') + title.removeprefix('允许')
        if flag == 'files':
            note += '，可读写快捷传输目录' if value else '并移除磁盘访问'
        if not value and flag != 'clipboard' and r.access.clipboard:
            note += '，同时关闭剪贴板'
        if value and flag == 'clipboard':
            note += '，可传送文本和文件'
        self._confirm(
            r, note + '。更改会断开这台设备的现有连接', lambda: change_access(self.runtime, r, flag, value)
        )

    def _scope_menu(self, r):
        options = []
        for key in ('folder', 'read', 'write'):

            def execute(scope=key):
                self._confirm(
                    r,
                    '将文件访问设为「' + SCOPE[scope] + '」并记住此设置',
                    lambda: change_scope(self.runtime, r, scope),
                )

            if r.device.anchor or key == 'folder':
                current = key == r.scope and not (r.grant and r.grant.deadline is not None)
                options.append((('✓   ' if current else '     ') + SCOPE[key], None if current else execute))
        menu_at(self.scope, options + [(None, None), ('限时授权与管理…', self.home.app.manage_files)])

    def _confirm(self, r, note, action):
        if self.busy:
            return
        self.busy = True
        try:
            with local_review(self.runtime):
                if not messagebox.askyesno(
                    '更改设备权限',
                    r.name + '   ·   ' + r.key.split(':')[1][:12].upper() + '\n\n' + note + '。确认更改？',
                    parent=self.home.root,
                    default='no',
                ):
                    return
                action()
        except ERRORS as error:
            text = (
                str(error)
                if isinstance(error, ValueError) and str(error).startswith(('请至少', '剪贴板可', '当前配对'))
                else '未更改权限。请重新核对配对状态和当前授权。'
            )
            messagebox.showwarning('设备与权限', text, parent=self.home.root)
        finally:
            self.busy = False
            self.reload()
