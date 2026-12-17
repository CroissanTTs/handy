"""One-time sharing page in the Windows workspace. No listeners on page entry."""
import ipaddress
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk

from windows import device_directory, device_names, name_ui, pc_fingerprint, pc_share, visuals as v
from windows.access_page import local_review
from windows.device_name_wire import shareable_ip

MODES = ('仅显示', '显示与控制', '仅文件')
FILES = ('关闭', '传输目录 · 只读', '传输目录 · 读写', '本机磁盘 · 只读', '本机磁盘 · 读写')
REASONS = {'expired': '临时共享已到期', 'disconnected': '对方已断开，临时共享已结束',
           'revoked': '设备授权已变更，临时共享已结束', 'rule': '临时放行失效，已停止共享',
           'stopped': '临时共享已结束'}


def description(config):
    rights = config.scope.summary()
    if config.scope.files:
        rights = rights.replace('文件', FILES[pc_share.FILES.index(config.file_scope)])
    return rights


class TemporaryShare:
    def __init__(self, home, page, addresses):
        self.home, self.app, self.root = home, home.app, home.root
        self.runtime, self.theme = self.app.runtime, home.theme
        self.active = False
        self.diagnostic = self.server = self.review = self.timer = self.plan = None
        self.delay = 0
        self.pad_keys = 0
        self.suggested = self.form_error = ''
        self.known = [None]
        self.page = page
        self.setup = tk.Frame(page, bg=v.BASE)
        self.running = tk.Frame(page, bg=v.BASE)
        self._editor(addresses)
        self._session()

    def _panel(self, parent):
        u = self.theme.u
        panel = ttk.Frame(parent, style='Panel.TFrame', padding=(u(22), u(16)))
        panel.pack(fill='x', pady=(0, u(12)))
        return panel

    def _field(self, parent, row, column, label, values=None, *, editable=False):
        t, u = self.theme, self.theme.u
        column_options = dict(column=column, sticky='ew', padx=(u(10), 0) if column else (0, u(10)))
        parent.columnconfigure(column, weight=1, uniform='field')
        t.label(parent, label, 13, v.TEXT).grid(row=row*2, pady=(u(10), u(5)), **column_options)
        if values is None:
            box = ttk.Entry(parent, width=1, font=t.font(15))
        else:
            box = ttk.Combobox(parent, width=1, values=values, font=t.font(15),
                               state='normal' if editable else 'readonly')
            if values:
                box.current(0)
            box.bind('<MouseWheel>', self.home._wheel)
            box.bind('<<ComboboxSelected>>', self.changed)
        box.grid(row=row*2+1, **column_options)
        return box

    def _note(self, parent, text='', *, bg=v.PANEL, color=v.TEXT):
        note = self.theme.label(parent, text, 13, color, bg, wraplength=360)
        note.pack(fill='x')
        note.bind('<Configure>', lambda e: note.configure(wraplength=max(1, e.width)))
        return note

    def _editor(self, addresses):
        t, u = self.theme, self.theme.u
        targets = self._panel(self.setup)
        header = tk.Frame(targets, bg=v.PANEL)
        header.pack(fill='x')
        t.label(header, '连接设备', 17, bold=True).pack(side='left')
        self.check = t.button(header, '本机鼠标自检', self.mouse_check, 'Quiet.TButton')
        self.check.pack(side='right')
        self.previous = t.button(header, '上次诊断', self.last_result, 'Quiet.TButton')
        self.receipt = self._note(targets)
        self.receipt.pack_forget()
        self.form = form = tk.Frame(targets, bg=v.PANEL)
        form.pack(fill='x')
        allowed = [ip for ip in addresses if shareable_ip(ip)]
        self.bind = self._field(form, 0, 0, '本机地址', allowed, editable=True)
        self.peer = self._field(form, 0, 1, '对方地址', None)
        self.devices = self._field(form, 1, 0, '验证方式', ['本次核对安全码'])
        self.devices.bind('<<ComboboxSelected>>', self.prefill)
        self.minutes = self._field(form, 1, 1, '共享时长（1–1440 分钟）',
                                   [str(pc_share.DURATION // 60), '15', '30', '60', '120'], editable=True)
        self.opt, self.clipboard = tk.BooleanVar(self.root), tk.BooleanVar(self.root)
        self.firewall = ttk.Checkbutton(targets, variable=self.opt, style='Switch.TCheckbutton',
                                        text='仅本次放行指定的 Tailscale 设备    ')
        self.firewall.pack(anchor='w', pady=(u(14), 0))
        secondary = self._panel(self.setup)
        t.label(secondary, '本次权限', 17, bold=True).pack(anchor='w')
        grants = tk.Frame(secondary, bg=v.PANEL)
        grants.pack(fill='x')
        self.mode = self._field(grants, 0, 0, '桌面', MODES)
        self.files = self._field(grants, 0, 1, '文件传输', FILES)
        self.clip = ttk.Checkbutton(secondary, variable=self.clipboard, style='Switch.TCheckbutton',
                                    text='剪贴板（含文件）    ', command=self.changed)
        self.clip.pack(anchor='w', pady=(u(14), u(7)))
        self.note = self._note(secondary)
        self.guide = self._note(self.setup, '使用电脑端连接。安卓请选择「添加 Mac / Handy PC」。',
                                bg=v.BASE, color=v.MUTED)
        folder = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd()
        local, peer = pc_share.defaults(folder)
        if local in allowed:
            self.bind.set(local)
            self.peer.insert(0, peer)
        elif self.app.address.get() in allowed:
            self.bind.set(self.app.address.get())
        for field in (self.bind, self.peer, self.minutes):
            field.bind('<KeyRelease>', self.changed)
            field.bind('<FocusOut>', self.changed)

    def _session(self):
        t, u = self.theme, self.theme.u
        surface = self._panel(self.running)
        line = tk.Frame(surface, bg=v.PANEL)
        line.pack(fill='x')
        self.clock = t.label(line, '—', 30, v.ACCENT, bold=True)
        self.clock.pack(side='right')
        self.heading = t.label(line, size=19, bold=True)
        self.heading.pack(side='left')
        self.destination = self._note(surface)
        self.permissions = self._note(surface, color=v.INK)
        tk.Frame(surface, height=1, bg=v.LINE).pack(fill='x', pady=u(12))
        self.approval = tk.Frame(surface, bg=v.PANEL)
        self.code = t.label(self.approval, size=21, color=v.ACCENT, bold=True)
        self.code.pack(side='left')
        self.yes = t.button(self.approval, '允许本次', lambda: self.decide(True), 'Primary.TButton')
        self.yes.pack(side='right')
        self.no = t.button(self.approval, '拒绝', lambda: self.decide(False))
        self.no.pack(side='right', padx=u(8))
        self.hint = self._note(surface)
        self.test_pad = t.label(surface, size=14, color=v.ACCENT, bg=v.TINT, bold=True)
        self.test_pad.configure(anchor='center', justify='center', cursor='hand2')
        self.test_pad.bind('<Configure>', lambda e: self.test_pad.configure(wraplength=max(1, e.width)))
        for button in (1, 3):
            for action, down in (('ButtonPress', True), ('ButtonRelease', False)):
                self.test_pad.bind(f'<{action}-{button}>', lambda _, b=button, d=down: self.pad_event(b, d))
        self.test_pad.bind('<KeyPress>', lambda _: self.pad_key())
        info = self._panel(self.running)
        row = tk.Frame(info, bg=v.PANEL)
        row.pack(fill='x')
        t.label(row, '连接诊断', 16, bold=True).pack(side='left')
        self.compare = t.button(row, '核对证书', self.fingerprint, 'Quiet.TButton')
        self.compare.pack(side='right')
        self.summary = self._note(info)
        self.events = self._note(info)
        self.rule = self._note(info, color=v.MUTED)

    def show(self):
        self.reset()
        self.setup.pack(fill='both', expand=True)

    def hide(self):
        self.setup.pack_forget()
        self.opt.set(False)
        self.clipboard.set(False)

    def reset(self):
        """A new visit or a finished session must not inherit one-time permissions."""
        self.known = [None]
        choices = ['本次核对安全码']
        try:
            records = pc_share.PcPairs(self.runtime.data).devices()
            labels = device_names.labels(self.runtime.data, ['pc:' + k for k in records])
            for key, record in records.items():
                name = name_ui.caption(self.home.prefs, 'pc:' + key, record['name'], labels=labels)
                choices.append(f'{name[:16]}  ·  {key[:12].upper()}')
                self.known.append(key)
        except (OSError, ValueError):
            self.app.status.set('未能读取已配对的设备，可用安全码进行本次核对。')
        self.receipt.pack_forget()
        self.devices.configure(values=choices)
        if self.suggested and self.peer.get() == self.suggested:
            self.peer.delete(0, 'end')
        self.suggested = ''
        self.devices.current(0)
        self.mode.current(0)
        self.files.current(0)
        self.opt.set(False)
        self.clipboard.set(False)
        self.changed()

    def last_result(self):
        if self.receipt.winfo_manager():
            self.receipt.pack_forget()
        else:
            self.receipt.pack(fill='x', before=self.form, pady=(self.theme.u(8), 0))

    def prefill(self, *_):
        index = self.devices.current()
        key = self.known[index] if index > 0 else None
        ip = device_directory.last_controller_address(self.runtime.data, key) if key else ''
        if self.suggested and self.peer.get() == self.suggested:
            self.peer.delete(0, 'end')
        self.suggested = ''
        if ip and not self.peer.get().strip():
            self.suggested = ip
            self.peer.insert(0, ip)
            use_vpn = ipaddress.IPv4Address(ip) in pc_share.NETWORK
            candidates = [addr for addr in self.bind['values'] if shareable_ip(addr)
                          and (ipaddress.IPv4Address(addr) in pc_share.NETWORK) == use_vpn and addr != ip]
            if candidates and self.bind.get() not in candidates:
                self.bind.set(candidates[0])
            self.app.status.set('已填入近期直接连接的地址，请核对后再开始共享。')
        self.changed()

    def changed(self, *_):
        if self.form_error and self.app.status.get() == self.form_error:
            self.app.status.set('请核对本次设备、时长和权限。')
        self.form_error = ''
        mode, files = self.mode.current(), self.files.current()
        if mode == 2 and files == 0:
            self.files.current(1)
            files = 1
        clipboard = mode == 1 and files == 4
        self.clip.state(['!disabled' if clipboard else 'disabled'])
        if not clipboard:
            self.clipboard.set(False)
        try:
            ips = pc_share.endpoints(self.bind.get(), self.peer.get())
            tailscale = ipaddress.IPv4Address(ips[0]) in pc_share.NETWORK
        except ValueError:
            tailscale = False
        self.firewall.state(['!disabled' if tailscale else 'disabled'])
        if not tailscale:
            self.opt.set(False)
        if clipboard:
            message = '允许键鼠和磁盘读写。开启剪贴板后，对方也能读取本机复制的文字和文件。'
        elif mode == 1:
            message = '对方可操作本机程序。剪贴板可传文件，需同时允许键鼠和本机磁盘读写。'
        elif mode == 2:
            message = '对方只能使用文件传输，看不到桌面。剪贴板保持关闭。'
        else:
            message = '对方只能查看桌面' + ('和使用所选文件权限' if files else '') + '。剪贴板和键鼠保持关闭。'
        self.note.config(text=message)

    def config(self):
        choice = self.devices.current()
        if choice < 0 or self.mode.current() < 0 or self.files.current() < 0:
            raise ValueError('请重新选择本次的设备和权限')
        return pc_share.plan(self.bind.get(), self.peer.get(), self.minutes.get(),
                             mode=pc_share.MODES[self.mode.current()], files=pc_share.FILES[self.files.current()],
                             selected=self.known[choice], clipboard=self.clipboard.get(), firewall=self.opt.get())

    def toggle(self):
        if self.app.closing or self.diagnostic is not None:
            return
        if self.active:
            self.stop()
            return
        app = self.app
        if (app.working or app.transition or app.approval_prompt or self.runtime.file_grants.reviewing.is_set()):
            app.status.set('请先完成当前操作或授权核对。')
            return
        try:
            plan = self.config()
        except ValueError as error:
            self.form_error = str(error)
            app.status.set(self.form_error)
            return
        live = self.runtime.office is not None or self.runtime.client is not None or (
            self.runtime.process is not None and self.runtime.process.poll() is None)
        if live or plan.selected or plan.firewall or plan.scope.control or plan.scope.files:
            text = (f'{self.devices.get()}    ·    {plan.peer}\n'
                    f'{description(plan)}    ·    {plan.seconds // 60} 分钟\n\n')
            if live:
                text += '将停止常规共享并断开现有接收连接。\n'
            if plan.firewall:
                text += '将申请仅限该 Tailscale 地址的临时防火墙放行。\n'
            if plan.scope.control:
                text += '对方可以用键鼠操作本机程序，请确认设备可信。\n'
            text += '到期或结束后不会自动开启常规共享。'
            with local_review(self.runtime):
                if not messagebox.askyesno('开始临时共享？', text, parent=self.root, default='no'):
                    return
        if app.working or app.closing or app.closed or app.transition:
            return
        self.begin(plan)

    def begin(self, plan):
        app = self.app
        self.plan, self.active = plan, True
        self.opt.set(False)
        self.setup.pack_forget()
        self.running.pack(fill='both', expand=True)
        self.approval.pack_forget()
        self.test_pad.pack_forget()
        self.pad_keys = 0
        self.test_pad.config(bg=v.TINT, fg=v.ACCENT)
        self.summary.config(text='等待建立连接')
        self.compare.state(['disabled'])
        self.events.config(text='')
        self.rule.config(text='')
        self.destination.config(text=f'{plan.bind}   ←   {plan.peer}    ·    {self.devices.get()}')
        self.permissions.config(text=f'{plan.seconds // 60} 分钟    ·    {description(plan)}')
        self.heading.config(text='准备临时共享')
        self.hint.config(text='启动完成后开始计时。结束后不会自动开启常规共享。')
        self.home.canvas.yview_moveto(0)
        self.home.show_viewer(None)
        app.dismiss_approval_prompt()
        app.update_requests([])
        app.transition = 'temporary'
        app.status.set('正在准备临时共享…')
        self.home.sync()
        token = self.runtime.reserve_start()
        pause = app.network.pause if app.network else None

        def start():
            try:
                return self.runtime.prepare_temporary(token, plan, pause=pause), ''
            except PermissionError:
                return None, '无法核对所选设备或访问本机凭证，请检查授权后重试。'
            except OSError as error:
                if getattr(error, 'winerror', None) == 10049:
                    return None, '本机地址不可用，请选择当前网卡地址或检查 Tailscale。'
                if getattr(error, 'winerror', None) in (10048, 10013):
                    return None, '端口 47993 不可用，请先退出占用此端口的接收程序。'
                return None, '临时共享未启动，请核对本机地址、证书和网络设置。'
            except Exception as error:
                return None, str(error) or '临时共享未启动，请检查本机配置。'

        def started(result):
            self.server, error = result
            if self.server is None:
                self.reset_page(error)
                return
            app.transition = ''
            app.status.set('临时共享已开启。关闭窗口后仍会在托盘计时。')
            self.compare.state(['!disabled'])
            self.tick()

        app.background(start, started)
        self.tick()

    def stop(self):
        app = self.app
        if not self.active or app.transition == 'stopping' or app.closing:
            return
        server = self.server or self.runtime.temporary
        app.transition = 'stopping'
        self.runtime.request_stop()
        self.review = None
        if server and server.counts:
            meter = server.pc_input_totals
            result = [self.diagnosis(server)]
            if meter:
                result.extend([meter.summary(), meter.pad_label(), meter.timing_label(), f'按键响应  {self.pad_keys}'])
            self.receipt.config(text='\n'.join(x for x in result if x))
            self.previous.pack(side='right', padx=(0, self.theme.u(8)))
        self.code.config(text='')
        self.approval.pack_forget()
        self.test_pad.pack_forget()
        self.compare.state(['disabled'])
        self.heading.config(text='正在结束共享')
        self.hint.config(text='正在关闭连接并回收临时权限。')
        app.status.set('正在结束临时共享…')
        self.home.show_viewer(None)
        self.home.sync()

        def stopped(_):
            reason = server.reason if server else 'stopped'
            message = REASONS.get(reason, '临时共享已结束')
            if self.runtime.client is None:
                message += ' · 常规共享已暂停'
            if server and server.rule_info:
                message += ' · ' + server.rule_info
            self.reset_page(message)

        app.background(self.runtime.stop, stopped, force=True)

    def reset_page(self, status):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.active, self.review, self.server, self.plan = False, None, None, None
        self.app.transition = ''
        self.running.pack_forget()
        self.show()
        self.app.status.set(status)
        self.home.sync()
        self.home.canvas.yview_moveto(0)

    def show_clock(self):
        server = self.server
        clock = pc_share.remaining(server.deadline - time.monotonic()) if server and server.deadline else '—'
        self.clock.config(text=clock)
        self.home.local_status.config(text='临时 · ' + clock if server else '准备临时共享',
                                      fg=v.ACCENT)

    def tick(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if not self.active or self.app.closing or self.app.closed:
            return
        self.timer = self.root.after(250, self.tick)
        server = self.server
        if self.app.transition == 'stopping':
            self.clock.config(text='—')
            current = self.runtime.temporary
            if current and current.rule_info:
                self.rule.config(text=current.rule_info)
            self.home.local_status.config(text='正在结束共享')
            return
        self.show_clock()
        if not server:
            pending = self.runtime.temporary
            if pending and pending.rule_info:
                self.rule.config(text=pending.rule_info)
                self.hint.config(text='请核对管理员提示。确认放行后开始计时。')
            return
        if server.done or time.monotonic() >= server.deadline:
            server.finish('expired')
            self.stop()
            return
        reviews = server.pc_pairs.reviews()
        item = reviews[0] if reviews else None
        token = item['id'] if item else None
        if token != self.review:
            self.review = token
            if item:
                self.delay = time.monotonic() + 1
                self.code.config(text=item['check'])
                self.approval.pack(fill='x', before=self.hint, pady=(0,self.theme.u(8)))
                self.app.on_tray_action('open')
                self.home.select_page('share')
                self.home.canvas.yview_moveto(0)
            else:
                self.code.config(text='')
                self.approval.pack_forget()
        counts = server.counts
        if item:
            title = '请核对安全码'
            hint = f'请在「{item["name"][:32]}」上核对。安全码相同才允许本次连接。'
            self.yes.state(['!disabled' if time.monotonic() >= self.delay else 'disabled'])
        elif counts['shown']:
            title = '正在共享桌面'
            hint = '断开桌面或计时结束后，本次授权自动失效。'
        elif counts['ready']:
            title, hint = '等待画面确认', '请在对方设备上检查远程画面。'
        elif counts['files']:
            title, hint = '已建立文件连接', '文件请求可以重复发起。到期或结束共享后停止传输。'
        elif counts['paired'] or self.plan.selected:
            title = '等待指定设备连接'
            hint = '请在对方设备打开文件传输。' if not server.scope.view else '请在对方设备连接桌面。'
        else:
            title = '等待对方连接'
            hint = '在对方设备输入本机地址。已保存此地址的设备可选择「重新授权」。'
        self.heading.config(text=title)
        self.hint.config(text=hint)
        self.rule.config(text=server.rule_info or '沿用现有网络设置，未添加临时防火墙规则。')
        self.summary.config(text=self.diagnosis(server))
        meter = server.pc_input_totals
        if meter and counts['shown']:
            self.events.config(text=meter.summary() + '\n' + meter.pad_label() + '\n' + meter.hint())
            if not self.test_pad.winfo_manager():
                self.test_pad.pack(fill='x', ipady=self.theme.u(10), pady=(self.theme.u(10), 0))
            meter.pad(pc_share.pad_bounds(self.test_pad))
            self.show_test(meter)

    @staticmethod
    def diagnosis(server):
        return '   ·   '.join(f'{label} {server.counts[key]}' for label, key in (
            ('TCP', 'tcp'), ('TLS', 'hello'), ('配对', 'paired'), ('就绪', 'ready'),
            ('画面确认', 'shown'), ('文件', 'files')))

    def decide(self, allow):
        server = self.server
        if (not server or server.done or not self.review or time.monotonic() >= server.deadline
                or (allow and time.monotonic() < self.delay)):
            return
        if server.pc_pairs.decide(self.review, allow):
            self.review = None
            self.approval.pack_forget()
            self.code.config(text='')
            self.yes.state(['disabled'])

    def fingerprint(self):
        if self.server and not self.server.done:
            pc_fingerprint.show(self.root, self.server._host_hash)

    def show_test(self, meter):
        info = f'远程点击测试区    ·    {meter.pad_result()}    按键响应  {self.pad_keys}'
        latency = meter.timing_label()
        self.test_pad.config(text=info + ('\n' + latency if latency else ''))

    def pad_key(self):
        if (self.server and self.server.pc_input_totals is not None and self.server.counts['shown']
                and self.root.focus_get() is self.test_pad):
            self.pad_keys += 1
            self.show_test(self.server.pc_input_totals)
        return 'break'

    def pad_event(self, button, down):
        if self.server and self.server.pc_input_totals is not None and self.server.counts['shown']:
            meter = self.server.pc_input_totals
            meter.received(button, down)
            if down:
                self.test_pad.focus_set()
            self.test_pad.config(bg=v.ACCENT if down else v.TINT, fg=v.ON_ACCENT if down else v.ACCENT)
            self.show_test(meter)
        return 'break'

    def mouse_check(self):
        if self.active or self.diagnostic is not None or self.app.closing:
            return
        if self.runtime.office or self.runtime.process or self.home.hub.viewers or self.app.working:
            self.app.status.set('本机鼠标自检需要独立运行，请先停止接收并关闭远程窗口。')
            return
        from windows.pc_mouse_check import MouseCheck
        box = tk.Toplevel(self.root)
        box.withdraw()
        try:
            self.diagnostic = MouseCheck(box)
        except (OSError, AttributeError, tk.TclError):
            box.destroy()
            self.app.status.set('此环境暂不支持本机鼠标自检。')
            return
        box.protocol('WM_DELETE_WINDOW', self.close_check)
        box.update_idletasks()
        x = max(0, (box.winfo_screenwidth()-box.winfo_reqwidth())//2)
        y = max(0, (box.winfo_screenheight()-box.winfo_reqheight())//2)
        box.geometry(f'+{x}+{y}')
        self.home.sync()
        box.deiconify()

    def close_check(self):
        if self.diagnostic is not None:
            self.diagnostic.close()
            self.diagnostic = None
            self.home.sync()
