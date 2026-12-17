"""Dedicated PC-only entry point for the production receiver. Idle until Start."""
from collections import Counter
import ctypes
from ctypes.wintypes import RECT
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import ttk

from windows import device_names, pc_fingerprint, visuals as v
from windows.host_ui import (INK as BG, LINE, MINT as ACCENT, MUTED, PANEL, SOFT, TINT, VERSION as BUILD,
                             WHITE as TEXT, WARN, ReceiverWindow, native_bar)
from windows.office_server import OfficeReceiver, ProtocolError
from windows.pc_pairing import Access, PcPairs
from windows.pc_input_status import InputTotals, ObservedInput
from windows.pc_share_rule import TemporaryRule

NETWORK = ipaddress.IPv4Network('100.64.0.0/10')
DURATION = 420


def pad_bounds(widget):
    """The test widget's own physical rectangle on the primary capture."""
    if os.name != 'nt' or not widget.winfo_ismapped():
        return None
    try:
        hwnd = widget.winfo_id()
        user = ctypes.WinDLL('user32')
        rect = RECT()
        get = user.GetWindowRect
        get.argtypes, get.restype = [ctypes.c_void_p,ctypes.POINTER(RECT)], ctypes.c_int
        dpi = getattr(user, 'SetThreadDpiAwarenessContext', None)
        previous = None
        if dpi:
            dpi.argtypes, dpi.restype = [ctypes.c_void_p], ctypes.c_void_p
            previous = dpi(ctypes.c_void_p(-4))
        try:
            if get(hwnd, ctypes.byref(rect)) and rect.right > rect.left and rect.bottom > rect.top:
                return rect.left, rect.top, rect.right, rect.bottom
        finally:
            if previous and dpi:
                dpi(ctypes.c_void_p(previous))
    except (AttributeError, OSError, tk.TclError):
        pass
    return None


def endpoints(bind, peer):
    values = tuple(ipaddress.IPv4Address(value.strip()) for value in (bind, peer))
    if values[0] == values[1] or not all(ip in NETWORK for ip in values):
        raise ValueError()
    return tuple(map(str, values))


def defaults(folder):
    try:
        with (folder/'targets.json').open('rb') as stream:
            obj = json.loads(stream.read(1025).decode('utf-8-sig'))
        if type(obj) is dict and set(obj) == {'bind','peer'} and all(type(v) is str for v in obj.values()):
            return endpoints(obj['bind'], obj['peer'])
    except (OSError, ValueError, RecursionError):
        pass
    return '', ''


class ViewPairs(PcPairs):
    def decide(self, token, allow, clipboard=False, *, access=None):
        return super().decide(token, allow, access=Access())

    def lease(self, public):
        lease = super().lease(public)
        if not lease.access.view:
            raise PermissionError('未授权显示')
        return lease


class ViewReceiver(OfficeReceiver):
    """Keep the regular signing key and authorized peer store. Cap each session locally."""
    allow_remote_resize = False
    scope = Access()

    def __init__(self, data, bind, peer, **options):
        super().__init__(data, host=bind, **options)
        self.pc_pairs = ViewPairs(data)
        self.peer = peer
        self.counts = Counter()
        self.stage = ''
        self.done = False

    async def _connection(self, raw):
        try:
            if self.done or raw.getpeername()[0] != self.peer:
                raw.close()
                return
        except OSError:
            raw.close()
            return
        self.counts['tcp'] += 1
        await super()._connection(raw)

    def _session_access(self, lease):
        return self.scope

    async def _read(self, reader):
        value = await super()._read(reader)
        if (value.get('type') == 'pc_auth' and value.get('codec') == device_names.CODEC
                and not hasattr(reader, '_handy_channel')):
            # The base receiver also checks ALPN, proof, selected peer, the
            # live session and its permission ceiling before reading any names.
            reader._handy_channel = 'names'
            return value
        if not hasattr(reader, '_handy_channel'):
            reader._handy_channel = 'ordinary'
        if reader._handy_channel == 'names':
            if value.get('type') not in ('name_hello', 'name_sync', 'name_confirm'):
                raise ProtocolError('Outside device name exchange')
            return value
        if not self.allows(value, reader=reader):
            raise ProtocolError('Outside local sharing scope')
        return value

    def allows(self, value, *, reader=None):
        kind = value.get('type')
        if kind == 'pc_auth':
            return value.get('codec') in ('pair','adaptive-v3','adaptive-v4')
        if kind == 'config':
            return value.get('role') == 'display' and value.get('display') is True
        return kind in ('ack','pong','stop','video_error')

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        result = await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ == b'J' and value.get('type') in ('hello','paired','ready','denied'):
            self.counts[value['type']] += 1
        return result

    def _log(self, event):
        if event.startswith('startup_first_render '):
            self.counts['shown'] += 1
        if event == 'session_closed':
            self.done = True
        if event.startswith(('session_failed ', 'session_rejected ')):
            self.stage = event.split(' stage=')[-1].split(' ')[0]
        super()._log(event)


class SelectedPairs(ViewPairs):
    """One previously paired, locally selected identity. Never change the stored grant."""
    def __init__(self, data, selected):
        super().__init__(data)
        if type(selected) is not str or len(selected) != 64:
            raise ValueError('请先选择已配对的设备')
        self.selected = super().lease(bytes.fromhex(selected))

    async def request(self, auth, address, reader):
        return False

    def lease(self, public):
        if public != self.selected.public:
            raise PermissionError('本次未选择该设备')
        self.selected.check(refresh=True)
        return self.selected


class OneSessionReceiver(ViewReceiver):
    """An explicit local grant for one host-selected peer, discarded on Stop."""
    def __init__(self, data, bind, peer, *, selected, scope, file_scope='transfer', **options):
        if not isinstance(scope, Access) or not scope.view or scope.clipboard:
            raise ValueError('无效的单次权限')
        super().__init__(data, bind, peer, **options)
        self.pc_pairs = SelectedPairs(data, selected)
        self.scope = scope
        self._pausable_display = None
        if file_scope != 'transfer':
            if not scope.files or file_scope not in ('read','write'):
                raise ValueError('未选择文件权限')
            self.file_grants.allow(bytes.fromhex(selected), writable=file_scope == 'write',
                                   seconds=DURATION, lease=self.pc_pairs.selected)
        if scope.control:
            self.pc_input_totals = InputTotals()
            driver = self.input_factory
            self.input_factory = lambda: ObservedInput(driver(), self.pc_input_totals)

    async def _inputs(self, reader, worker, ready, last_seen, encoder=None, view=None, *, side=False):
        # A primary viewer can pause for Files or switch to a granted mouse /
        # keyboard without authorizing an independent controller or new files.
        controls = (self.scope.control and worker is not None and view is not None
                    and view.split_control is not False)
        if ((self.scope.files or controls) and not side and view is not None and view.pc_lease is self.pc_pairs.selected
                and view.claim is not None and view.claim is self._viewer and view.config['role'] == 'display'):
            self._pausable_display = reader, ready
        try:
            await super()._inputs(reader, worker, ready, last_seen, encoder, view, side=side)
        finally:
            if self._pausable_display is not None and self._pausable_display[0] is reader:
                self._pausable_display = None

    def allows(self, value, *, reader=None):
        kind = value.get('type')
        if kind == 'config' and value.get('display') is False:
            return (self._pausable_display is not None and self._pausable_display[0] is reader
                    and self._pausable_display[1].is_set() and value.get('role') == 'display'
                    and value.get('adapt') is False)
        if kind == 'pc_auth':
            return value.get('codec') in ('adaptive-v3','adaptive-v4') or (
                self.scope.control and value.get('codec') == 'input-v1') or (
                self.scope.files and value.get('codec') in ('files-v1','files-v2'))
        if kind in ('move', 'move_abs', 'key', 'button', 'wheel', 'pointer_button', 'pointer_wheel', 'text'):
            return self.scope.control
        if kind in ('roots', 'list', 'upload', 'download', 'finish'):
            return self.scope.files
        return super().allows(value, reader=reader)

    def stop(self):
        self.pc_pairs.selected.cancelled.set()
        super().stop()


class ShareHome(ReceiverWindow):
    """PC-only session controls. Nothing here requests access or starts a server."""
    def __init__(self, app):
        from windows import device_profiles
        self.prefs = v.Preferences(app.data)
        v.set_mode(self.prefs.mode)
        device_profiles.warm_up()
        super().__init__(app)
        t, root = self.theme, self.root
        u = t.u
        native_bar(root)
        self._shown = None
        header = self._brand('Handy PC')
        app.outbound = t.button(header, '连接其他电脑', app.connect, 'Primary.TButton', 'out', v.ON_ACCENT)
        app.outbound.pack(side='right')
        app.check_btn = t.button(header, '本机鼠标自检', app.mouse_check, 'Outline.TButton')
        app.check_btn.pack(side='right', padx=(0, u(10)))
        self.appearance=t.button(header,'',self.change_theme,'Ghost.TButton',image=t.icon('sun-moon',SOFT))
        self.appearance.pack(side='right',padx=(0,u(8)))
        self.rename = t.button(header, '本机名称', self.rename_local, 'Ghost.TButton', 'pencil-line')
        self.rename.pack(side='right', padx=(0, u(5)))
        tk.Frame(root, bg=LINE, height=1).pack(fill='x')

        # Keep the time limit and Stop above the scrolling region.
        bar = self.bar = tk.Frame(root, bg=BG, padx=u(32))
        bar.pack(fill='x', pady=(u(18), u(16)))
        t.label(bar, '共享主屏幕', 25, TEXT, BG, True).pack(side='left')
        self.badge = ttk.Frame(bar, style='Idle.TFrame', padding=(u(10), u(3)))
        self.badge.pack(side='left', padx=u(12))
        self.state = t.label(self.badge, '●  未接收', 13, SOFT, v.SOFT)
        self.state.pack()
        app.start_btn = t.button(bar, '开始接收  ·  7 分钟', app.start, 'Primary.TButton')
        app.stop_btn = t.button(bar, '停止共享', app.stop, 'Outline.TButton', 'stop', WARN)
        app.compare_btn = t.button(bar, '核对指纹', app.compare, 'Outline.TButton')
        app.timer = t.label(bar, '', 18, ACCENT, BG, True)

        footer = tk.Frame(root, bg=BG, padx=u(32), pady=u(12))
        footer.pack(side='bottom', fill='x')
        tk.Frame(root, bg=LINE, height=1).pack(side='bottom', fill='x')
        t.label(footer, 'Windows   /   ' + BUILD, 12, MUTED, BG).pack(side='right', padx=(u(10), 0))
        t.label(footer, image=t.icon('info', MUTED, 16), bg=BG).pack(side='left', padx=(0, u(8)))
        app.summary = self._line(footer, '首次连接请核对安全码。可在完整版「设备与权限」中撤销配对。', bg=BG)

        self._viewport()
        self.page = tk.Frame(self.content, bg=BG, padx=u(32))
        self.page.grid(row=0, column=0, sticky='nsew', pady=(0, u(20)))
        self._setup()
        self._session()

    def change_theme(self):
        mode = 'light' if v.MODE=='dark' else 'dark'
        try:
            self.prefs.set_mode(mode)
        except OSError:
            self.app.summary.config(text='配色未保存，请检查偏好设置目录。')
            return
        self.theme.change(mode)
        native_bar(self.root)
        if self.app.hub and not self.app.hub.closed:
            native_bar(self.app.hub.window)

    def _line(self, parent, text, size=13, color=SOFT, bg=PANEL, bold=False, gap=0):
        label = self.theme.label(parent, text, size, color, bg, bold)
        label.pack(fill='x', pady=(gap, 0))
        label.bind('<Configure>', lambda event: label.configure(wraplength=max(1, event.width)))
        return label

    def rename_local(self):
        from windows import name_ui

        def finished(saved):
            if saved:
                self.sync()
                if self.app.hub and not self.app.hub.closed:
                    self.app.hub.names.edited()

        self.name_editor = name_ui.edit(self.root, self.theme, name_ui.Target(self.app.data), finished)

    def edit_controllers(self):
        from windows.pc_ui import trusted_pcs

        if self.app.server or self.app.preparing or self.app.closing:
            return
        if not hasattr(self, 'controllers') or not self.controllers.winfo_exists():
            self.controllers = trusted_pcs(self.root, self.app.data, names_only=True)
            self.controllers.transient(self.root)
            self.controllers.grab_set()
        self.controllers.deiconify()
        self.controllers.lift()

    def _setup(self):
        app, t = self.app, self.theme
        u = t.u
        panel = self.setup = ttk.Frame(self.page, style='Panel.TFrame', padding=(u(24), u(18)))
        panel.pack(fill='both', expand=True)
        top = tk.Frame(panel, bg=PANEL)
        top.pack(fill='x', expand=True)
        self.address_title = t.label(top, '  Tailscale IPv4 地址', 17, TEXT, bold=True,
                                     image=t.icon('network', ACCENT, 21), compound='left', wraplength=u(536))
        self.address_title.pack(anchor='w')
        fields = self.fields = tk.Frame(top, bg=PANEL)
        fields.pack(fill='x', pady=(u(10), 0))
        app.inputs = []
        for col, (title, var) in enumerate(zip(('本机 Windows 地址，填到控制端', '对方设备地址，只接收此设备'), app.addresses)):
            fields.columnconfigure(col, weight=1, uniform='ip')
            field = tk.Frame(fields, bg=PANEL)
            field.grid(row=0, column=col, sticky='ew', padx=(u(10), 0) if col else (0, u(10)))
            t.label(field, title, 13, SOFT).pack(anchor='w')
            entry = ttk.Entry(field, width=12, textvariable=var, font=t.font(21, True, 'Consolas'))
            entry.pack(fill='x', pady=(u(7), 0))
            app.inputs.append(entry)

        self.separators = []
        def section():
            line = tk.Frame(panel, height=1, bg=LINE)
            line.pack(fill='x', pady=u(15))
            self.separators.append(line)
            bar = tk.Frame(panel, bg=PANEL)
            bar.pack(fill='x', expand=True)
            return bar

        permissions = section()
        app.scope_btn = t.button(permissions, '本次权限', app.options)
        app.scope_btn.pack(side='right', padx=(u(12), 0))
        self.paired = t.button(permissions, '设备名称', self.edit_controllers, 'Quiet.TButton')
        self.paired.pack(side='right')
        app.scope_info = self._line(permissions, '仅显示    ·    新设备先核对安全码', 15, ACCENT, bold=True)
        app.action_hint = self._line(permissions, '可在「本次权限」里为已配对的设备开放键鼠或文件。', gap=u(4))
        rule = section()
        app.check = ttk.Checkbutton(rule, style='Switch.TCheckbutton', variable=app.opt, cursor='hand2')
        app.check.pack(side='right', padx=(u(12), 0))
        def changed(*_):
            app.check.config(text='已开启   ' if app.opt.get() else '已关闭   ')
        app.opt.trace_add('write', changed)
        changed()
        self.rule_title = t.label(rule, '仅本次放行此设备', 15, TEXT, bold=True)
        self.rule_title.pack(anchor='w')
        app.rule_info = self._line(rule, '可选。需管理员确认临时防火墙规则，不更改系统代理。', gap=u(4))

    def _session(self):
        app, t = self.app, self.theme
        u = t.u
        panel = self.session = ttk.Frame(self.page, style='Panel.TFrame', padding=(u(24), u(16)))
        panel.pack(fill='both', expand=True, pady=(u(16), 0))
        body = tk.Frame(panel, bg=PANEL)
        body.pack(fill='x', expand=True)
        app.head = self._line(body, '接收前请关闭敏感窗口', 17, TEXT, bold=True)
        app.hint = self._line(body, '对方将看到你的真实桌面。请在控制端选择「仅显示」后连接。', 14, SOFT, gap=u(6))
        app.totals = self._line(body, '键鼠、文件、剪贴板和分辨率切换均已关闭。', 13, MUTED, gap=u(5))
        bottom = tk.Frame(panel, bg=PANEL)
        bottom.pack(fill='x')
        app.code = t.label(bottom, size=22, color=ACCENT, bold=True)
        app.review_area = tk.Frame(bottom, bg=PANEL)
        app.review_area.pack(side='right')
        app.review_area.bind('<Configure>', self._show_review)
        app.yes = t.button(app.review_area, '安全码一致，允许仅显示', lambda: app.decide(True), 'Accent.TButton')
        app.no = t.button(app.review_area, '拒绝', lambda: app.decide(False))
        app.test_pad = tk.Label(bottom, bg=ACCENT, fg=BG, justify='center', font=t.font(14, True),
                                cursor='hand2', relief='flat', borderwidth=0, height=3, takefocus=False)

    def _density(self, compact):
        self.compact = compact
        u = self.theme.u
        self.bar.configure(padx=22 if compact else u(32))
        self.bar.pack_configure(pady=(10, 10) if compact else (u(18), u(16)))
        self.page.configure(padx=22 if compact else u(32))
        self.page.grid_configure(pady=(0, 12 if compact else u(20)))
        self.setup.configure(padding=(18, 12) if compact else (u(24), u(18)))
        self.session.configure(padding=(18, 10) if compact else (u(24), u(16)))
        self.session.pack_configure(pady=(12 if compact else u(16), 0))
        for line in self.separators:
            line.pack_configure(pady=8 if compact else u(15))
        self._fit_addresses()

    def _fit_addresses(self):
        # Keep both IPs and all consent controls on screen in the compact view.
        if self.compact and (self.app.review or self.app.test_pad.winfo_manager()):
            self.address_title.pack_forget()
            self.fields.pack_configure(pady=0)
        else:
            self.address_title.pack(before=self.fields, anchor='w')
            self.fields.pack_configure(pady=(self.theme.u(10), 0))

    def sync(self):
        from windows import device_names, name_ui

        app, t = self.app, self.theme
        version = name_ui.local_version(app.data)
        if getattr(self, '_name_version', None) != version:
            self._name_version = version
            name = device_names.label(app.data, 'local')
            self.address_title.config(text='  Tailscale IPv4 地址' + ('   ·   ' + name if name else ''))
            if app.hub and not app.hub.closed and not app.hub.job:
                app.hub.refresh()
        active = app.server is not None
        review = bool(active and app.review)
        idle = not app.outbound.instate(['disabled'])
        self.paired.state(['!disabled' if idle else 'disabled'])
        state = active, review, app.preparing, app.rule is not None, idle
        if self._shown == state:
            return
        self._shown = state
        self._fit_addresses()
        app.outbound.config(text='  连接其他电脑' if idle else '连接其他电脑',
                            image=t.icon('out', BG, 17) if idle else '')
        self.rule_title.config(text='临时网络授权' if active or app.rule else '仅本次放行此设备')
        label = ('正在准备' if app.preparing else '接收中' if active else
                 '正在清理' if app.rule is not None else '未接收')
        self.badge.configure(style='Ready.TFrame' if active else 'Idle.TFrame')
        self.state.configure(text='●  ' + label, bg=TINT if active else v.SOFT, fg=ACCENT if active else SOFT)
        if active:
            app.start_btn.pack_forget()
            app.stop_btn.pack(side='right')
            app.compare_btn.pack(side='right', padx=t.u(10))
            app.timer.pack(side='right', padx=(0, t.u(8)))
            app.check.pack_forget()
        else:
            for widget in (app.stop_btn, app.compare_btn, app.timer):
                widget.pack_forget()
            app.start_btn.pack(side='right')
            if not app.check.winfo_manager():
                app.check.pack(side='right', before=self.rule_title, padx=(t.u(12), 0))
        if review:
            app.action_hint.pack_forget()
            app.code.pack(side='left', pady=(8, 0))
            app.yes.pack(side='left', pady=(8, 0))
            app.no.pack(side='left', padx=(t.u(10), 0), pady=(8, 0))
        else:
            app.action_hint.pack(fill='x', pady=(t.u(4), 0))
            for widget in (app.code, app.yes, app.no):
                widget.pack_forget()

    def _show_review(self, _event):
        if self.app.review:
            self.canvas.yview_moveto(1)


class Share:
    def __init__(self, root, folder, data):
        self.root, self.data = root, data
        self.server = self.rule = self.review = None
        self.preparing = False
        self.selected, self.scope, self.file_scope = None, Access(), 'transfer'
        self.hub = None
        self.diagnostic = None
        self.pad_keys = 0
        self.closing = False
        self.deadline = 0
        self.addresses = [tk.StringVar(root, value=v) for v in defaults(folder)]
        self.opt = tk.BooleanVar(root, False)
        root.title(f'Handy PC {BUILD}  /  仅显示  ·  未启动')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.home = ShareHome(self)
        for number in (1,3):
            for action,down in (('ButtonPress',True),('ButtonRelease',False)):
                self.test_pad.bind(f'<{action}-{number}>',
                                   lambda _, b=number, d=down: self.pad_event(b,d))
        self.test_pad.bind('<KeyPress>',lambda _: self.pad_key())
        self.controls()
        root.after(200, self.tick)

    def mouse_check(self):
        """Separate local action, available only before sharing or connecting."""
        if self.server or self.rule or self.closing or self.diagnostic is not None:
            return
        if self.hub is not None and not self.hub.closed:
            self.head.config(text='请先关闭「连接电脑」窗口')
            return
        from windows.pc_mouse_check import MouseCheck
        box = tk.Toplevel(self.root)
        box.withdraw()
        try:
            self.diagnostic = MouseCheck(box)
        except (OSError,AttributeError,tk.TclError):
            box.destroy()
            self.head.config(text='此环境暂不支持本机鼠标自检')
            return
        box.protocol('WM_DELETE_WINDOW',self.close_check)
        box.update_idletasks()
        x = max(0,(box.winfo_screenwidth()-box.winfo_reqwidth())//2)
        y = max(0,(box.winfo_screenheight()-box.winfo_reqheight())//2)
        box.geometry(f'+{x}+{y}')
        self.controls()
        box.deiconify()

    def close_check(self):
        if self.diagnostic is not None:
            self.diagnostic.close()
            self.diagnostic = None
            self.controls()

    def pad_key(self):
        # Only the focused test label gets these events. Do not inspect the key.
        if (self.server and self.server.pc_input_totals is not None and self.server.counts['shown']
                and self.root.focus_get() is self.test_pad):
            self.pad_keys += 1
            self.render_counts(self.server)
        return 'break'

    def pad_event(self, button, down):
        if self.server and self.server.pc_input_totals is not None and self.server.counts['shown']:
            meter = self.server.pc_input_totals
            meter.received(button, down)
            if down:
                self.test_pad.focus_set()
            self.test_pad.config(bg='#f7d57d' if down else ACCENT)
            self.render_counts(self.server)
        return 'break'

    def pad_visible(self, visible):
        if visible:
            if not self.test_pad.winfo_manager():
                self.code.pack_forget()
                self.review_area.pack_forget()
                self.test_pad.pack(fill='x', pady=4, ipady=6)
                self.home._fit_addresses()
        elif self.test_pad.winfo_manager():
            self.test_pad.pack_forget()
            self.review_area.pack(side='right')
            self.home._fit_addresses()

    def controls(self):
        idle = not self.server and not self.rule and not self.closing and self.diagnostic is None
        for widget in [self.start_btn, self.check, self.scope_btn, self.check_btn, self.outbound, *self.inputs]:
            widget.configure(state='normal' if idle else 'disabled')
        self.stop_btn.configure(state='normal' if self.server else 'disabled')
        self.compare_btn.configure(state='normal' if self.server else 'disabled')
        self.yes.configure(state='disabled')
        self.no.configure(state='disabled')
        self.home.sync()

    def compare(self):
        if self.server:
            pc_fingerprint.show(self.root, self.server._host_hash)

    def connect(self):
        if self.server or self.rule or self.closing or self.diagnostic is not None:
            return
        if self.hub is not None and not self.hub.closed:
            self.hub.show()
            return
        from windows.pc_picker import Picker
        self.hub = Picker(self, [self.addresses[0].get()]).hub
        self.hub.address.set(self.addresses[1].get())

    def set_scope(self, key=None, scope=None, file_scope='transfer'):
        self.selected, self.scope = key, scope or Access()
        self.file_scope = file_scope if self.scope.files else 'transfer'
        self.wait_for_pad()
        if not key:
            self.scope_info.config(text='仅显示    ·    新设备先核对安全码')
        else:
            detail = {'read':'  ·  本机磁盘只读','write':'  ·  本机磁盘可上传',
                      'transfer':'  ·  仅传输目录'}.get(self.file_scope,'') if self.scope.files else ''
            self.scope_info.config(text=f'仅本轮    ·    {key[:12].upper()}    ·    {self.scope.summary()}{detail}')
        self.start_btn.config(text='开始接收  ·  7 分钟' if not self.selected else
                             ('允许键鼠和文件  ·  7 分钟' if self.scope.files and self.scope.control else
                              '允许键鼠  ·  7 分钟' if self.scope.control else
                              '允许文件  ·  7 分钟' if self.scope.files else '仅显示  ·  7 分钟'))
        self.totals.config(text=('键鼠已选' if self.scope.control else '键鼠关闭') +
                           ('    ·    文件已选' if self.scope.files else '    ·    文件关闭') + '    ·    剪贴板关闭')
        self.action_hint.config(text='已选本机磁盘。接收后请在控制端的文件页选择磁盘和文件夹。'
                                if self.file_scope in ('read', 'write') else
                                '浏览各盘文件时，请在「本次权限」中选择文件传输，再选择「本机磁盘」。')

    def wait_for_pad(self):
        self.pad_visible(bool(self.selected and self.scope.control))
        if self.selected and self.scope.control:
            self.test_pad.config(bg=ACCENT, text='远程点击测试区    ·    等待连接\n连上后，在控制端的远程画面里点击此处，分别检查左右键。')

    def options(self):
        if self.server or self.rule or self.closing or self.diagnostic is not None:
            return
        try:
            devices = PcPairs(self.data).devices()
        except (OSError, ValueError):
            self.head.config(text='无法读取配对记录，已保持仅显示')
            self.set_scope()
            return
        from windows import device_names, name_ui
        labels = device_names.labels(self.data, ['pc:' + key for key in devices])
        choices = [(key, name_ui.caption(self.home.prefs, 'pc:' + key, record['name'], labels=labels))
                   for key, record in devices.items() if record['view']]
        if not choices:
            self.head.config(text='请先完成一次仅显示配对')
            self.hint.config(text='停止共享后，再打开「本次权限」选择已核对的设备。')
            self.set_scope()
            return
        box = tk.Toplevel(self.root, bg=PANEL, padx=22, pady=16)
        box.title('本次权限')
        box.transient(self.root)
        box.resizable(False, False)

        def text(value, color=TEXT, size=14):
            tk.Label(box, text=value, fg=color, bg=PANEL, anchor='w', justify='left',
                     font=('Microsoft YaHei UI', -size, 'bold' if size > 16 else 'normal')).pack(fill='x', pady=3)

        text('选择一台已核对的设备', TEXT, 20)
        text('授权仅限本次接收和所选公钥。停止后恢复原权限。', SOFT)
        picker = ttk.Combobox(box, state='readonly', width=45, font=('Microsoft YaHei UI', -14),
                              values=[f'{name[:22]}    ·    {key[:12].upper()}' for key, name in choices])
        picker.set('选择已配对的设备…')
        picker.pack(fill='x', pady=(8, 6))
        permission = tk.StringVar(box, 'view')
        for choice, name in (('view','仅显示'), ('control','显示与控制    ·    文件关闭'),
                             ('files','显示与文件传输    ·    键鼠关闭'), ('both','显示、控制与文件传输')):
            tk.Radiobutton(box, text=name, variable=permission, value=choice,
                           font=('Microsoft YaHei UI', -15), fg=TEXT, bg=PANEL, selectcolor=BG,
                           activebackground=PANEL, activeforeground=ACCENT).pack(anchor='w', pady=1)
        text('键鼠可操作真实桌面，包括打开其他程序。只允许你信任的设备。', WARN)
        text('文件范围    ·    浏览各盘文件需选择「本机磁盘」', ACCENT)
        files = ttk.Combobox(box, state='disabled', font=('Microsoft YaHei UI', -14), values=[
            '仅传输目录    ·    可上传和下载', '本机磁盘    ·    只读，可浏览和下载',
            '本机磁盘    ·    可浏览、下载并上传到可写目录'])
        files.current(0)
        files.pack(fill='x', pady=(2,5))
        def toggle_files(*_):
            enabled = permission.get() in ('files','both')
            files.configure(state='readonly' if enabled else 'disabled')
            if not enabled:
                files.current(0)
        permission.trace_add('write', toggle_files)
        text('包含本机及可移动磁盘上的私人文件，受 Windows 权限限制。停止接收即收回。', WARN, 13)
        text('控制时仅统计操作次数，无键值、文字和坐标。不写入日志。', MUTED, 13)
        note = tk.Label(box, text='请核对设备名称和公钥前缀。', fg=ACCENT, bg=PANEL,
                        font=('Microsoft YaHei UI', -14))
        note.pack(anchor='w', pady=(4, 8))
        def apply():
            index = picker.current()
            if not 0 <= index < len(choices):
                note.config(text='请先选择已配对的设备。')
                return
            mode = permission.get()
            self.set_scope(choices[index][0], Access(control=mode in ('control','both'), files=mode in ('files','both')),
                           {1:'read',2:'write'}.get(files.current(),'transfer'))
            box.destroy()
        def clear():
            self.set_scope()
            box.destroy()
        buttons = tk.Frame(box, bg=PANEL)
        buttons.pack(fill='x')
        for label, action in [('仅本次使用所选权限', apply), ('恢复仅显示', clear), ('取消', box.destroy)]:
            style = 'Accent.TButton' if action is apply else 'TButton'
            self.home.theme.button(buttons, label, action, style).pack(side='left', padx=(0,8))
        box.bind('<Escape>', lambda _: box.destroy())
        box.grab_set()

    def start(self):
        if self.server or self.rule or self.closing or self.diagnostic is not None:
            return
        if self.hub is not None and not self.hub.closed:
            self.head.config(text='请先关闭「连接电脑」窗口')
            self.hint.config(text='避免把自己的远程控制画面再次共享。')
            return
        try:
            bind, peer = endpoints(*(v.get() for v in self.addresses))
        except ValueError:
            self.head.config(text='请核对两个不同的 Tailscale IPv4 地址')
            return
        grant = self.opt.get()
        self.opt.set(False)
        try:
            if self.selected is None:
                server = ViewReceiver(self.data, bind, peer)
            else:
                server = OneSessionReceiver(self.data, bind, peer, selected=self.selected, scope=self.scope,
                                            file_scope=self.file_scope)
            if grant:
                server.reserve_endpoint()
            else:
                server.start()
        except Exception as error:
            self.set_scope()
            busy = getattr(error, 'winerror', None) in (10048,10013)
            self.head.config(text='未启动，端口已占用' if busy else '未启动，请检查地址、证书或端口')
            self.hint.config(text='需要已有 Handy Windows 设备身份。请勿与其他接收端同时使用。')
            return
        self.pad_keys = 0
        self.wait_for_pad()
        self.server = server
        self.summary.config(text='正在准备接收…')
        if self.scope.control:
            self.totals.config(text='输入统计    收到次数 / 提交次数')
            self.code.config(text='等待连接')
        self.deadline = time.monotonic() + DURATION
        self.rule_info.config(text='本次未更改防火墙。')
        if grant:
            try:
                self.preparing = True
                self.rule = TemporaryRule(bind, peer)
                self.head.config(text='请确认本次网络授权')
                self.hint.config(text='端口已保留，确认放行前不会接收连接。')
                self.rule_info.config(text='仅本次、仅所选设备。取消管理员确认将停止共享。')
            except (OSError, ValueError, AttributeError):
                self.stop('未能请求临时放行')
                self.rule_info.config(text='接收未启动，请检查程序完整性和网络设置。')
        self.controls()

    def decide(self, allow):
        if not self.server or not self.review or time.monotonic() >= self.deadline:
            return
        if allow and time.monotonic() < self.delay:
            return
        try:
            self.server.pc_pairs.decide(self.review, allow)
        except (OSError, ValueError):
            self.stop('无法保存授权')
        self.review = None
        self.code.config(text='等待本机核对')
        self.controls()

    def stop(self, reason='已停止共享'):
        self.preparing = False
        last = self.server
        if self.server:
            self.server.stop()
            self.server = None
        self.review = None
        self.set_scope()
        self.head.configure(text=reason)
        self.hint.config(text='接收已停止，关闭窗口即可退出。')
        self.code.config(text='—')
        self.timer.config(text='')
        self.root.title(f'Handy PC {BUILD}  /  仅显示  ·  已停止')
        if last and last.pc_input_totals:
            self.render_counts(last, ended=True)
        self.controls()

    def render_counts(self, server, ended=False):
        counts = server.counts
        summary = '    ·    '.join(f'{k} {counts[n]}' for k,n in (
            ('TCP','tcp'),('TLS','hello'),('配对','paired'),('就绪','ready'),('画面确认','shown')))
        self.summary.config(text=summary)
        mode = server.scope.summary() if isinstance(server, OneSessionReceiver) else '仅显示'
        status = '已停止  ·  ' if ended else ''
        title = f'Handy PC {BUILD}  /  ' + mode + '  ·  ' + status + summary
        meter = server.pc_input_totals
        if meter:
            counters = meter.summary()
            title += '  ·  ' + counters
            if counts['shown']:
                self.pad_visible(True)
                bounds = None if ended else pad_bounds(self.test_pad)
                meter.pad(bounds)
                caption = ('本次测试已结束' if ended else '请在控制端的远程画面里点击此处    ·    左键和右键各一次')
                if not ended and bounds is None:
                    caption = '等待此区域显示在主屏幕上'
                status = caption + '\n' + meter.pad_result() + f'       按键响应  {self.pad_keys}'
                timing = meter.timing_label()
                self.test_pad.config(text=status + ('\n' + timing if timing else ''))
                if ended:
                    self.test_pad.config(bg='#b4d4db')
                title += '  ·  ' + meter.pad_label()
            self.totals.config(text=counters)
            self.action_hint.config(text=meter.hint())
        self.root.title(title)

    def close(self):
        self.closing = True
        self.close_check()
        if self.hub is not None and not self.hub.closed:
            self.hub.close()
        self.stop()
        if self.rule is None:
            self.root.destroy()

    def tick(self):
        now = time.monotonic()
        if self.server and (self.server.done or now >= self.deadline):
            self.stop('会话已结束' if self.server.done else '本轮时间已到')
        if self.rule:
            done, text = self.rule.poll(self.server is not None)
            self.rule_info.config(text=text)
            if done:
                self.rule = None
                if self.server:
                    self.stop('授权未完成' if self.preparing else '临时授权已结束')
                self.controls()
            elif self.server and self.preparing and self.rule.enforced:
                try:
                    self.server.start()
                    self.preparing = False
                except Exception:
                    self.stop('接收启动失败')
        if self.closing and not self.rule:
            self.root.destroy()
            return
        if self.server:
            seconds = int(self.deadline - now + .99)
            self.timer.config(text=f'  {seconds//60}:{seconds%60:02d}')
            items = self.server.pc_pairs.reviews()
            row = items[0] if items else None
            key = row['id'] if row else None
            if key != self.review:
                self.review, self.delay = key, now + .8
            can = key and now >= self.delay
            self.yes.config(state='normal' if can else 'disabled')
            self.no.config(state='normal' if key else 'disabled')
            self.code.config(text=row['check'] if row else
                             ('输入统计   收到 / 已提交' if self.scope.control else '—'))
            counts = self.server.counts
            self.render_counts(self.server)
            mode = self.scope.summary() if self.selected else '仅显示'
            if key:
                title, hint = '请核对两端安全码', '确认是本人发起的请求且安全码一致，再允许此设备查看桌面。'
            elif counts['shown']:
                title, hint = '正在共享真实桌面', '控制端已确认画面。当前允许 ' + mode + '。点「停止共享」可结束。'
            elif counts['ready']:
                title, hint = '等待画面确认', '请查看控制端的画面和解码提示。'
            elif counts['paired']:
                title, hint = '已允许仅显示', '请在对方设备完成确认并连接。'
            elif self.preparing:
                title, hint = '正在核实临时放行', '请确认一次管理员提示。放行前不会接收连接。'
            elif self.rule and not self.rule.enforced:
                title, hint = '正在核实临时放行', '正在核对本次规则是否仍有效。'
            elif self.selected:
                title, hint = '仅等待所选设备', '请在已配对的设备上连接。本轮不接受新的配对。'
            else:
                title, hint = '正在监听', '在控制端填写本机地址，选择「仅显示」后连接。'
            self.head.config(text=title)
            self.hint.config(text=hint)
        self.home.sync()
        self.root.after(200, self.tick)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--synthetic-codec-check':
        from windows.codec_check import synthetic_check
        synthetic_check(Path(sys.argv[2]))
        return
    if sys.argv[1:] == ['--synthetic-voice-check']:
        from windows.voice_input import synthetic_check
        synthetic_check()
        return
    from windows import instance
    check = sys.argv[1:] == ['--self-test']
    if sys.argv[1:] and not check:
        raise SystemExit(2)
    folder = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd()
    data = Path(os.environ['LOCALAPPDATA']) / 'LANRemote'

    def open_window(owner):
        root = tk.Tk()
        root.withdraw()
        app = Share(root, folder, data)
        if check:
            root.update_idletasks()
            if app.server or app.rule or app.opt.get() or str(app.yes['state']) != 'disabled':
                raise RuntimeError('Unexpected start')
            root.destroy()
            return
        instance.watch(owner, root, app)
        root.deiconify()
        root.mainloop()

    if check:
        return open_window(None)
    instance.launch('pc', data, BUILD, open_window)


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
