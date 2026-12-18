"""Embedded workspace over the existing independent, pinned file connections."""

from collections import deque
import tkinter as tk
from tkinter import ttk, messagebox

from windows import pc_ui as pc, visuals as v
from windows.devices_ui import menu_at
from windows.look_editor import artwork, tool


class FilesPage:
    active = None

    def __init__(self, home, page):
        self.home, self.page, self.t = home, page, home.theme
        t, u = self.t, self.t.u
        head = home._heading(page, '文件传输')
        if hasattr(home.app, 'open_transfers'):
            tool(head, t, 'folder-open', '打开本机传输目录', home.app.open_transfers).pack(side='right')
        self.choose = t.button(head, '选择电脑', self.select, 'Ghost.TButton', 'chevron-down')
        self.choose.pack(side='right', padx=u(6))
        strip = tk.Frame(page, bg=v.BASE)
        strip.pack(fill='x', pady=(0, u(14)))
        self.remote = t.button(strip, '远程文件', self.refresh, 'Selected.TButton')
        self.remote.pack(side='left')
        self.log = t.button(strip, '传输记录', self.history, 'Ghost.TButton')
        self.log.pack(side='left', padx=u(5))
        self.tools = tk.Frame(strip, bg=v.BASE)
        self.upload = t.button(
            self.tools, '上传', lambda: self.active.pick(), 'Primary.TButton', 'upload', v.ON_ACCENT
        )
        self.upload.pack(side='right')
        tool(self.tools, t, 'ellipsis', '文件操作', self.more).pack(side='right', padx=u(6))
        self.stage = tk.Frame(page, bg=v.BASE)
        self.stage.pack(fill='both', expand=True)
        self.intro = tk.Frame(self.stage, bg=v.BASE)
        self.art = t.label(self.intro, bg=v.BASE)
        self.art.pack(pady=(u(40), u(14)))
        self.name = t.label(self.intro, '', 20, v.INK, v.BASE, True)
        self.name.pack()
        self.detail = t.label(self.intro, '', 14, v.TEXT, v.BASE)
        self.detail.pack(pady=(u(5), u(15)))
        self.open = t.button(self.intro, '浏览文件', self.browse, 'Primary.TButton', 'folder', v.ON_ACCENT)
        self.open.pack()
        t.label(
            self.intro, '仅访问对方已授权的位置。文件传输可独立于远程桌面运行。', 13, v.MUTED, v.BASE
        ).pack(pady=u(21))
        self.reports = tk.Frame(self.stage, bg=v.BASE)
        self.visible = None
        self.history_rows = deque(maxlen=40)

    @property
    def hub(self):
        return self.home.hub

    def target(self, ip, name, model):
        self.choose.config(text='  ' + (name[:18] if ip else '选择电脑'))
        self.name.config(text=name[:28] if ip else '选择要访问的电脑')
        self.detail.config(text=model + '    ·    ' + ip if ip else '先添加一台电脑，再浏览已授权的文件。')
        self.open.config(text='  浏览文件' if ip else '  添加电脑')

    def browse(self):
        if self.hub.selected():
            self.hub.start('files')
            if self.hub.job or (self.hub.note.get() and not self.active):
                self.home.select_page('devices')
        else:
            self.add()

    def select(self):
        def pick(ip):
            self.hub.choose(ip)
            self.refresh()

        items = [
            (self.hub.details(ip)[3] + '   ·   ' + ip, lambda a=ip: pick(a)) for ip in self.hub.addresses()
        ]
        menu_at(self.choose, items + [('添加电脑…', self.add)])

    def more(self):
        b = self.active
        if b:
            menu_at(
                self.upload,
                [
                    ('刷新位置', b.reload),
                    ('在新窗口打开', b.duplicate if b.page else None),
                    (None, None),
                    ('关闭文件浏览', b.close),
                ],
            )

    def add(self):
        self.home.select_page('devices')
        self.hub.add_address()

    def attach(self, address, listing, paths, pin, public, *, visit=None):
        hub = self.hub
        if hub.job and hub.job.peer.address != address:
            hub.note.set('请先结束当前连接请求，再打开目标设备的文件。')
            return
        b = hub.transfers.get(address)
        if b is None:
            b = InlineTransfers(self, address, listing, paths, pin, public, visit=visit)
            hub.transfers[address] = b
        elif (getattr(b, 'visit', None) is not visit or (pin and pin != b.expected_pin)
              or (public and public != b.expected_public_id)):
            b.note.set('设备身份已变化，请关闭文件浏览并重新连接')
        elif paths:
            b.drop(paths)
        elif not b.job and not b.page:
            b.reload()
        hub.choose(address)
        if self.home.current in ('devices', 'files') or listing is None:
            if self.home.current == 'files':
                self.refresh()
            else:
                self.home.select_page('files')
            if listing is None:
                # User action in a viewer, including a deliberate file drop.
                hub.window.deiconify()
                hub.window.lift()

    def detach(self):
        if self.active:
            self.active.detach()
        self.active = None

    def _show(self, frame, log):
        if self.visible is not None and self.visible.winfo_exists():
            self.visible.pack_forget()
        self.visible = frame
        frame.pack(fill='both', expand=True)
        self.remote.config(style='Ghost.TButton' if log else 'Selected.TButton')
        self.log.config(style='Selected.TButton' if log else 'Ghost.TButton')
        self.tools.pack_forget()

    def refresh(self):
        self.detach()
        ip = self.hub.selected()
        _, _, look, caption, _ = self.hub.details(ip)
        self.target(ip, caption, v.model_name(look[0]))
        panel = self.hub.transfers.get(ip)
        if not panel or panel.closed:
            self._show(self.intro, False)
            u = self.t.u
            artwork(self.art, look, u(232), u(133))
            return
        self.active = panel
        self._show(panel.body, False)
        self.tools.pack(side='right')
        panel.activate()

    def remember(self, address, report):
        self.history_rows.appendleft((address, report))
        if self.visible is self.reports:
            self.history()

    def history(self):
        self.detach()
        self._show(self.reports, True)
        t, u = self.t, self.t.u
        for child in self.reports.winfo_children():
            child.destroy()
        t.label(self.reports, '仅保留本次运行的最近 40 批传输结果。', 13, v.MUTED, v.BASE).pack(
            anchor='w', pady=(0, u(13))
        )
        transfers = list(self.hub.transfers.values())
        for b in transfers:
            line = tk.Frame(self.reports, bg=v.BASE, pady=u(8))
            line.pack(fill='x')

            def focus(item=b):
                if item.closed:
                    self.history()
                elif isinstance(item, InlineTransfers):
                    self.hub.choose(item.address)
                    self.refresh()
                else:
                    item.window.deiconify()
                    item.window.lift()

            t.button(line, '打开', focus, 'Outline.TButton').pack(side='right')
            t.label(line, b.address, 14, v.INK, v.BASE, True).pack(anchor='w')
            t.label(line, '', 13, v.MUTED, v.BASE, textvariable=b.note, width=1).pack(fill='x')
        if not self.history_rows:
            t.label(self.reports, '还没有传输记录', 14, v.MUTED, v.BASE).pack(pady=u(28))
        for addr, report in self.history_rows:
            summary, destination, _ = report
            tk.Frame(self.reports, height=1, bg=v.THIN).pack(fill='x')
            line = tk.Frame(self.reports, bg=v.BASE, pady=u(11))
            line.pack(fill='x')
            t.button(
                line, '查看结果', lambda r=report: pc.show_report(self.home.root, r), 'Ghost.TButton'
            ).pack(side='right')
            t.label(line, summary + '    ·    ' + addr, 14, v.INK, v.BASE, True).pack(anchor='w')
            t.label(line, destination, 13, v.MUTED, v.BASE, width=1).pack(fill='x')


class InlineTransfers(pc.Transfers):
    """The root owns the frame. A single mapped browser accepts dropped files."""

    native = None

    def __init__(self, owner, address, listing, paths, pin, public, *, visit=None):
        self.owner = owner
        self.initialize(owner.hub, address, pin, public, visit=visit)
        self.window = owner.home.root
        self.body = tk.Frame(owner.stage, bg=v.BASE)
        self.t = owner.t
        t, u = self.t, self.t.u
        self.note, self.receipt, self.source, self.tip, self.path = [
            tk.StringVar(self.window) for _ in range(5)
        ]
        nav = tk.Frame(self.body, bg=v.BASE)
        nav.pack(fill='x', pady=(0, u(10)))
        self.up = tool(nav, t, 'arrow-up', '返回上一级', self.parent)
        self.up.pack(side='left')
        self.up.state(['disabled'])
        self.volume = ttk.Combobox(nav, state='disabled', width=12, font=t.font(14))
        self.volume.pack(side='left', padx=(u(5), u(9)))
        self.volume.bind('<<ComboboxSelected>>', self.choose_volume)
        self.volume.bind('<MouseWheel>', owner.home._wheel)
        tool(nav, t, 'refresh-cw', '刷新目录', self.refresh).pack(side='right')
        self.scope = t.label(nav, '', 13, v.GREEN, v.BASE)
        self.scope.pack(side='right', padx=u(8))
        self.breadcrumb = ttk.Entry(nav, state='readonly', textvariable=self.path, font=t.font(14), width=8)
        self.breadcrumb.pack(side='left', fill='x', expand=True)
        self.path.set('正在读取位置…')
        self.staging = tk.Frame(self.body, bg=v.BASE)
        self.tip_label = t.label(self.body, '', 12, v.MUTED, v.BASE, textvariable=self.tip, width=1)
        self.tip_label.pack(fill='x', pady=(0, u(5)))
        self.tip_label.bind('<Configure>', lambda e: self.tip_label.config(wraplength=max(e.width, 30)))
        self.upload_btn = t.button(self.staging, '上传到此目录', self.confirm_upload, 'Primary.TButton')
        self.upload_btn.pack(side='right')
        self.clear_btn = t.button(self.staging, '清空', lambda: self.stage_upload(()), 'Ghost.TButton')
        self.clear_btn.pack(side='right', padx=u(6))
        t.label(self.staging, '', 14, v.TEXT, v.BASE, width=1, textvariable=self.source).pack(
            side='left', expand=True, fill='x'
        )
        self.stage_upload(())
        self.status = tk.Frame(self.body, bg=v.BASE)
        self.status.pack(side='bottom', fill='x', pady=(u(9), 0))
        self.stop = t.button(self.status, '取消', self.cancel, 'Outline.TButton')
        self.stop.state(['disabled'])
        self.result_btn = t.button(self.status, '传输结果', self.results, 'Ghost.TButton')
        self.result_btn.state(['disabled'])
        self.progress = ttk.Progressbar(
            self.status, maximum=1, style='Transfer.Horizontal.TProgressbar', takefocus=False
        )
        self.summary = t.label(self.status, '', 13, v.TEXT, v.BASE, textvariable=self.note, width=1)
        self.summary.pack(fill='x', expand=True, side='left')
        self.summary.bind('<Configure>', lambda e: self.summary.config(wraplength=max(e.width, 35)))
        self.receipt_label = t.label(self.body, '', 13, v.ACCENT, v.BASE, textvariable=self.receipt, width=1)
        self._receipt_trace = self.receipt.trace_add('write', self._receipt)
        bar = tk.Frame(self.body, bg=v.BASE)
        bar.pack(side='bottom', fill='x', pady=(u(10), 0))
        self.download_btn = t.button(bar, '下载', self.download, 'Primary.TButton')
        self.download_btn.pack(side='right')
        self.all_btn = t.button(bar, '全选', self.toggle_all, 'Ghost.TButton')
        self.all_btn.pack(side='left')
        self.add_btn = t.button(bar, '加入清单', self.add_files, 'Ghost.TButton')
        self.add_btn.pack(side='left')
        self.queue_btn = t.button(bar, '下载清单', self.review, 'Ghost.TButton')
        self.queue_btn.pack(side='left')
        self.extra = tool(bar, t, 'ellipsis', '清单与分页', self._extra_menu)
        self.next = tool(bar, t, 'chevron-right', '下一页', self.forward)
        self.prev = tool(bar, t, 'chevron-left', '上一页', self.back)
        for b in (self.next, self.prev):
            b.pack(side='right')
            b.state(['disabled'])
        self.items = pc.table(self.body, ('name', 'size'), ('名称', '大小'))
        self.items.configure(
            selectmode='extended', show=('tree', 'headings'), height=4, style='Remote.Treeview'
        )
        self.items.column('#0', width=u(70), minwidth=u(55), stretch=False)
        self.items.column('name', width=u(185), minwidth=u(110))
        self.items.column('size', width=u(155), minwidth=u(108))
        self.items.heading('#0', text='□', anchor='center', command=self.toggle_all)
        self.items.bind('<Return>', lambda _: self.download())
        self.items.bind('<BackSpace>', lambda _: self.parent())
        self.items.bind('<Control-a>', self.select_all)
        self.items.bind('<<TreeviewSelect>>', self.selection_changed)
        self.items.bind('<Button-1>', self.check_row)
        self.items.bind('<Double-1>', self.open_row)
        self.small = None
        self.body.bind('<Configure>', self._fit)
        self.body.bind('<Unmap>', lambda _: self.detach())
        self.body.bind('<Map>', lambda _: self.activate())
        self.timer = self.window.after(60, self.poll)
        if paths:
            self.drops.put(paths)
        if listing is not None:
            self.display(listing)
        else:
            self.selection_changed()
            self.reload()

    def _receipt(self, *_):
        if self.receipt.get():
            self.receipt_label.pack(before=self.status, side='bottom', fill='x')
        else:
            self.receipt_label.pack_forget()

    def _extra_menu(self):
        options = [
            (str(b['text']), None if b.instate(['disabled']) else b.invoke)
            for b in (self.add_btn, self.queue_btn)
        ]
        options.extend(
            [
                (None, None),
                ('上一页', self.back if not self.prev.instate(['disabled']) else None),
                ('下一页', self.forward if not self.next.instate(['disabled']) else None),
            ]
        )
        menu_at(self.extra, options)

    def _fit(self, event):
        small = event.width < self.t.u(635)
        if self.small == small:
            return
        self.small = small
        self.items.config(
            height=1 if small else 4, style='Compact.Remote.Treeview' if small else 'Remote.Treeview'
        )
        self.volume.config(width=9 if small else 12)
        for button in (self.add_btn, self.queue_btn, self.prev, self.next, self.extra):
            button.pack_forget()
        if small:
            self.extra.pack(side='left')
        else:
            for b in (self.add_btn, self.queue_btn):
                b.pack(side='left')
            for b in (self.next, self.prev):
                b.pack(side='right')

    def activate(self):
        if self.owner.active is self and not self.closed:
            self.indicator()
            if self.native is None and self.body.winfo_ismapped():
                self.native = pc.WindowMessages(self.window, self.drops.put)

    def detach(self):
        if self.native is not None:
            self.native.close()
            self.native = None

    def check_row(self, event):
        i = self.items.identify_row(event.y)
        if i and self.items.identify_column(event.x) == '#0':
            self.items.selection_toggle(i)
            self.items.focus(i)
            return 'break'

    def open_row(self, event):
        if self.items.identify_row(event.y) and self.items.identify_column(event.x) != '#0':
            self.download()
        return 'break'

    def toggle_all(self):
        if self.items.selection():
            self.items.selection_remove(*self.items.selection())
        else:
            self.select_all()

    def selection_changed(self, event=None):
        super().selection_changed(event)
        selected = set(self.items.selection())
        self.all_btn.config(text='取消选择' if selected else '全选本页')
        self.items.heading('#0', text='✓' if selected else '□')
        for item in selected.symmetric_difference(getattr(self, 'marked', set())):
            if item in self.entries:
                self.icon(item, item in selected)
        self.marked = selected

    def icon(self, i, checked=False):
        folder = 'folder' in self.items.item(i, 'tags')
        name = 'check' if checked else 'folder' if folder else 'file-text'
        self.items.item(i, image=self.t.icon(name, v.ACCENT if folder or checked else v.MUTED, 19))

    def stage_upload(self, paths):
        super().stage_upload(paths)
        if paths:
            self.staging.pack(before=self.status, fill='x', pady=(0, self.t.u(12)))
        else:
            self.staging.pack_forget()

    def display(self, listing):
        super().display(listing)
        for i in self.entries:
            self.icon(i)
        self.indicator()

    def indicator(self):
        places = self.page and self.page.is_places
        self.scope.config(
            text=('临时 · ' if self.visit and self.page else '') + (
                '可上传' if self.writable else '请选择位置' if places else '只读' if self.page else ''),
            fg=v.GREEN if self.writable else v.MUTED,
        )
        if self.owner.active is self:
            self.owner.upload.state(['!disabled' if self.writable and not self.job else 'disabled'])

    def invalidate(self):
        super().invalidate()
        self.indicator()

    def expire_visit(self):
        super().expire_visit()
        if not self.closed and self.visit_expired:
            self.stop.pack_forget()
            self.progress.pack_forget()

    def run(self, operation, complete):
        def done(job):
            self.stop.pack_forget()
            self.progress.pack_forget()
            complete(job)
            self.indicator()

        super().run(operation, done)
        if self.job and not self.visit_expired:
            self.stop.pack(before=self.summary, side='right')
            self.progress.pack(before=self.summary, side='right', padx=self.t.u(8))
        self.indicator()

    def record(self, *args, **kwargs):
        super().record(*args, **kwargs)
        self.result_btn.pack(before=self.summary, side='right')

    def close(self):
        if self.closed:
            return
        if not self.hub.closed and (self.job or self.queued or self.pending):
            if not messagebox.askyesno(
                '关闭文件浏览', '取消当前任务并清空这台电脑的待传文件？', parent=self.window, default='no'
            ):
                return
        self.closed = True
        self.receipt.trace_remove('write', self._receipt_trace)
        self.cancel()
        if self.visit:
            self.visit.close_files()
        self.complete = None
        self.detach()
        self.window.after_cancel(self.timer)
        self.hub.transfers.pop(self.registry_key, None)
        self.body.destroy()
        if not self.hub.closed and self.owner.home.current == 'files':
            self.owner.refresh()
