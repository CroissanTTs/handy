"""Handy device workspace backed by the same asynchronous PC connection owner."""

from datetime import datetime
import tkinter as tk
from tkinter import ttk

from windows import device_names, device_profiles, look_editor, name_ui, pc_pairing, session_tabs, visuals as v
from windows.look_editor import artwork, tool
from windows.name_ui import verified_key
from windows.pc_ui import Hub, ALLOWED_RATES, message


def clickable(frame, callback, double=None):
    def activate(event):
        callback()
        return 'break'

    def bind(widget):
        if not isinstance(widget, ttk.Button):
            widget.configure(cursor='hand2')
            widget.bind('<ButtonRelease-1>', activate)
            if double:
                widget.bind('<Double-Button-1>', lambda _: double())
            for child in widget.winfo_children():
                bind(child)

    bind(frame)
    frame.configure(takefocus=True)
    frame.bind('<Return>', activate)
    frame.bind('<space>', activate)


def menu_at(widget, actions):
    menu = tk.Menu(
        widget,
        tearoff=False,
        bg=v.MENU,
        fg=v.INK,
        activebackground=v.TINT,
        activeforeground=v.ACCENT,
        bd=0,
        font=('Microsoft YaHei UI', -14),
    )
    for label, command in actions:
        if label is None:
            menu.add_separator()
        else:
            menu.add_command(label=label, command=command, state='normal' if command else 'disabled')
    try:
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())
    finally:
        menu.grab_release()
        menu.destroy()


class Devices(session_tabs.SessionNavigation, Hub):
    """The root owns this hub. Closing a viewer never destroys or reopens the root."""

    embedded = True

    def __init__(self, home, page, local, *, autoscan=True):
        self.home, self.page = home, page
        self.window = home.root
        self.setup_connections(home.prefs.path.parent, local)
        self.t, self.prefs = home.theme, home.prefs
        self.query = tk.StringVar(self.window)
        self.address = tk.StringVar(self.window)
        self.note = tk.StringVar(self.window)
        self.adapt = tk.BooleanVar(self.window, False)
        self.rate = tk.IntVar(self.window, 4096)
        self.known, self.rows = {}, {}
        self.labels = {}
        self.names = name_ui.NameSync(self)
        self.ip_filter = '全部'
        self.compact = None
        self.look_dialog = None
        self._header(page)
        self.tab_row = session_tabs.SessionTabs(page, self)
        self._hero(page)
        self._list(page)
        self._address_trace = self.address.trace_add('write', self._target_changed)
        self._query_trace = self.query.trace_add('write', lambda *_: self.render_list())
        self.refresh()
        self.timer = self.window.after(40, self.poll)
        self.auto_discover = self.window.after(650, self.discover_once) if autoscan else None

    def discover_once(self):
        self.auto_discover = None
        if not (self.closed or self.searching or self.job):
            self.search()
            self.show_search_note = False

    def _header(self, page):
        t, u = self.t, self.t.u
        row = tk.Frame(page, bg=v.BASE)
        row.pack(fill='x', pady=(0, u(15)))
        t.label(row, '我的电脑', 22, v.INK, v.BASE, True).pack(side='left')
        self.add = t.button(row, '添加电脑', self.add_address, 'Outline.TButton', 'plus')
        self.add.pack(side='right')
        self.discovered = t.button(row, '共享发现', self.discovery, 'Ghost.TButton', 'network')
        self.discovered.pack(side='right', padx=u(6))
        self.options = tk.Frame(page, bg=v.BASE)
        self.location = tk.Frame(self.options, bg=v.BASE)
        self.location.pack(fill='x')
        self.entry = ttk.Entry(
            self.location, textvariable=self.address, width=14, font=t.font(16, False, 'Consolas')
        )
        self.entry.pack(side='left', fill='x', expand=True)
        self.entry.bind('<Return>', lambda _: self.start('desktop'))
        self.entry.bind('<Escape>', lambda _: self.collapse())
        t.button(self.location, '连接桌面', lambda: self.start('desktop'), 'Primary.TButton').pack(
            side='left', padx=u(8)
        )
        self.guest_button = t.button(self.location, '临时访问', self.guest_menu, 'Outline.TButton')
        self.guest_button.pack(side='left', padx=(0, u(5)))
        t.button(self.location, '收起', self.collapse, 'Ghost.TButton').pack(side='right')
        self.settings = tk.Frame(self.options, bg=v.BASE)
        self.settings.pack(fill='x', pady=(u(7), 0))
        t.label(self.settings, '画面限速', 13, v.MUTED, v.BASE).pack(side='left', padx=(0, u(8)))
        self.rate_box = ttk.Combobox(
            self.settings,
            textvariable=self.rate,
            values=ALLOWED_RATES,
            state='readonly',
            width=6,
            font=t.font(13, False, 'Consolas'),
        )
        self.rate_box.pack(side='left')
        self.rate_box.bind('<MouseWheel>', self.home._wheel)
        t.label(self.settings, 'kbps', 13, v.MUTED, v.BASE).pack(side='left', padx=u(6))
        self.adapt_box = ttk.Checkbutton(
            self.settings,
            text='临时适配 1080p    ',
            variable=self.adapt,
            style='PageSwitch.TCheckbutton',
            cursor='hand2',
        )
        self.adapt_box.pack(side='right')
        self.feedback = tk.Frame(page, bg=v.BASE)
        self.cancel_button = t.button(self.feedback, '取消连接', self.cancel, 'Outline.TButton')
        self.cancel_button.pack(side='right')
        self.cancel_button.state(['disabled'])
        self.recover_button = t.button(self.feedback, '核对指纹', self.recover, 'Accent.TButton')
        self.status = t.label(self.feedback, '', 13, v.TEXT, v.BASE, textvariable=self.note, width=1)
        self.status.pack(side='left', fill='x', expand=True, padx=(0, u(8)))
        self.status.bind('<Configure>', lambda e: self.status.configure(wraplength=max(20, e.width)))
        self._note_trace = self.note.trace_add('write', lambda *_: self.feedback_state())

    def feedback_state(self):
        if not self.note.get() and not self.job:
            self.feedback.pack_forget()
        elif not self.feedback.winfo_manager():
            self.feedback.pack(before=self.hero, fill='x', pady=(0, self.t.u(9)))

    def _hero(self, page):
        t, u = self.t, self.t.u
        self.hero = ttk.Frame(page, style='Hero.TFrame', padding=(u(26), u(19)))
        self.hero.pack(fill='x')
        self.art = tk.Frame(self.hero, bg=v.SOFT, width=u(348), height=u(222))
        self.art.pack_propagate(False)
        self.image = t.label(self.art, bg=v.SOFT)
        self.image.configure(anchor='center')
        self.image.pack(fill='both', expand=True)
        clickable(self.art, self.edit_look)
        self.hero_text = tk.Frame(self.hero, bg=v.SOFT)
        self.hero_text.pack(side='left', fill='x', expand=True)
        self.state = t.label(self.hero_text, '', 13, v.MUTED, v.SOFT, True)
        self.state.pack(fill='x')
        line = tk.Frame(self.hero_text, bg=v.SOFT)
        line.pack(fill='x', pady=(u(11), u(7)))
        self.rename_button = t.button(line, '改名', self.rename, 'Quiet.TButton', 'pencil-line', v.TEXT)
        self.title = t.label(line, '', 30, v.INK, v.SOFT, True, width=1)
        self.title.pack(side='left', fill='x', expand=True)
        self.subtitle = t.label(self.hero_text, '', 14, v.TEXT, v.SOFT, width=1)
        self.subtitle.pack(fill='x')
        bar = self.actions = tk.Frame(self.hero_text, bg=v.SOFT)
        bar.pack(fill='x', pady=(u(25), 0))
        self.connect_button = t.button(
            bar, '连接桌面', lambda: self.start('desktop'), 'Primary.TButton', 'monitor', v.ON_ACCENT
        )
        self.connect_button.pack(side='left')
        self.more_button = t.button(
            bar, '', self.more, 'Outline.TButton', image=t.icon('chevron-down', v.INK, 17)
        )
        self.more_button.pack(side='left', padx=(u(3), u(11)))
        self.files_button = t.button(bar, '文件传输', lambda: self.start('files'), 'TButton', 'folder', v.INK)
        self.files_button.pack(side='left')
        self.find_nearby = t.button(bar, '搜索局域网', self.search, 'TButton', 'refresh-cw', v.INK)
        self.hero.bind('<Configure>', lambda e: self.resize(e.width))

    def _list(self, page):
        t, u = self.t, self.t.u
        bar = self.list_head = tk.Frame(page, bg=v.BASE)
        bar.pack(fill='x', pady=(u(26), u(11)))
        t.label(bar, '设备列表', 17, v.INK, v.BASE, True).pack(side='left')
        self.count = t.label(bar, '', 14, v.MUTED, v.BASE)
        self.count.pack(side='left', padx=u(10))
        self.filter_button = tool(bar, t, 'list-filter', '筛选设备', self.filter)
        self.filter_button.pack(side='right')
        self.scan = t.button(bar, '搜索局域网', self.search, 'Ghost.TButton', 'refresh')
        self.scan.pack(side='right', padx=u(5))
        self.find = ttk.Entry(bar, textvariable=self.query, width=18, font=t.font(13))
        self.find.pack(side='right')
        self.find.bind('<Escape>', lambda _: self.query.set(''))
        self.prompt = t.label(bar, '搜索', 13, v.MUTED, v.BASE)
        self.prompt.pack(side='right', padx=u(7))
        self.listing = tk.Frame(page, bg=v.BASE)
        self.listing.pack(fill='both', expand=True)

    def resize(self, width):
        t, u = self.t, self.t.u
        if width <= 1:
            return
        band = 0 if width < u(600) else 1 if width < u(800) else 2
        if band != self.compact:
            self.compact = band
            self.hero.config(padding=(u(17 if band == 0 else 28), u(15 if band == 0 else 22)))
            self.title.config(font=t.font([22, 25, 31][band], True))
            self.list_head.pack_configure(pady=(u(13 if band == 0 else 26), u(10)))
            self.actions.pack_configure(pady=(u(13 if band == 0 else 23), 0))
            self.find.configure(width=10 if not band else 18)
            if not band:
                self.prompt.pack_forget()
            elif not self.prompt.winfo_manager():
                self.prompt.pack(side='right', padx=u(7))
            self.render_list()
        show = width > u(526)
        if show:
            if not self.art.winfo_manager():
                self.art.pack(before=self.hero_text, side='right')
            w = min(u(375), int(width * 0.43), max(u(90), width - u(445)))
            h = max(u(130), round(w * 0.59))
            self.art.config(width=w, height=h)
            artwork(self.image, self.selected_look, w, h)
        else:
            self.art.pack_forget()

    def add_address(self):
        if self.job:
            self.note.set('请先取消正在进行的连接')
            return
        self.options.pack(before=self.hero, fill='x', pady=(0, self.t.u(14)))
        self.entry.focus_set()
        self.entry.selection_range(0, 'end')
        self.home.canvas.yview_moveto(0)

    def collapse(self):
        self.options.pack_forget()
        self.add.focus_set()

    def show(self):
        self.leave_canvas()
        self.home.select_page('devices')
        self.window.deiconify()
        self.window.lift()

    def choose(self, ip):
        if self.job and self.job.peer.address != ip:
            self.note.set('请先取消正在进行的连接')
            return
        if self.address.get() != ip:
            self.address.set(ip)
        self.update_selection()

    def details(self, ip):
        pin = verified_key(self.known.get(ip))
        viewer = self.viewers.get(ip)
        fallback = 'unknown'
        state = '已保存' if pin else '尚未配对'
        if viewer:
            fallback = {'macos': 'mac', 'windows': 'pc'}.get(viewer.desktop.receiver.platform, 'unknown')
            state = '已连接' if viewer.interactive else '仅查看'
            if getattr(viewer, 'temporary', False) is True:
                state = '临时控制' if viewer.interactive else '临时查看'
            if getattr(viewer, 'foreground', True) is False:
                state = '后台会话' if viewer.pause_supported else '兼容模式'
        elif ip in self.retries:
            state = '正在重连'
        elif ip in self.nearby:
            state = '已发现'
        detected = device_profiles.kind_for(self.data, pin, fallback)
        look = self.prefs.look(pin, detected)
        fallback = v.model_name(look[0]) if look[0] != 'unknown' else ip
        caption = name_ui.caption(self.prefs, pin, fallback, labels=self.labels)
        return pin, detected, look, caption, state

    def _same_host(self, ip, key):
        if self.closed or not key or verified_key(self.known.get(ip)) != key:
            return False
        try:
            return verified_key(pc_pairing.read_map(self.book).get(ip)) == key
        except (ValueError, OSError):
            return False

    def rename(self):
        ip = self.selected()
        key = verified_key(self.known.get(ip))
        if not key or self.closed or self.job:
            return

        def valid():
            return self._same_host(ip, key)

        def finished(saved):
            if not saved or not valid():
                return
            self.refresh()
            if valid():
                self.names.edited(key)
                self.note.set('名称已保存，连接时同步。')

        self.name_editor = name_ui.edit(
            self.window, self.t, name_ui.Target(self.data, key), finished, identity=ip, valid=valid
        )

    def discovery(self):
        if self.closed:
            return
        if hasattr(self.home.app, '_local_dialog'):
            self.home.app._local_dialog('shared_directory', lambda: name_ui.directory(self))
        else:
            name_ui.directory(self)

    def share_settings(self):
        ip = self.selected()
        key, _, _, name, _ = self.details(ip)
        if not key or self.closed or self.job:
            return

        def finished():
            if not self.closed:
                self.names.edited(key)
                self.note.set('共享发现设置已保存，双方开启后连接时更新。')

        identity = name + '   ·   ' + ip if name != ip else ip

        def build():
            self.name_editor = name_ui.share(
                self.window, self.t, self.data, key, identity, finished, valid=lambda: self._same_host(ip, key)
            )
            return self.name_editor

        if hasattr(self.home.app, '_local_dialog'):
            self.home.app._local_dialog('sharing_settings', build)
        else:
            build()

    def edit_look(self, ip=None):
        ip = ip or self.selected()
        pin, detected, *_ = self.details(ip)
        if not pin:
            self.note.set('配对完成后，可以给这台电脑设置备注和外观。')
            return
        self.look_dialog = look_editor.edit(self.window, self.t, self.prefs, pin, detected, self.refresh)

    def guest_menu(self, anchor=None):
        if self.closed or self.job:
            return
        ip = self.selected()

        def request(mode, control):
            if self.selected() == ip and ip:
                self.start(mode, temporary=True, control=control)
            else:
                self.note.set('请先填写并核对电脑地址')

        menu_at(anchor or self.guest_button, [
            ('对方需开启临时共享，结束后不保存设备', None),
            ('临时显示与控制', lambda: request('desktop', True)),
            ('临时仅显示', lambda: request('desktop', False)),
            ('临时文件传输', lambda: request('files', False)),
        ])

    def edit_picture(self):
        from windows import pc_picture
        from windows.picture_editor import PictureEditor

        ip = self.selected()
        if self.closed or self.job or not ip:
            return
        snapshot = pc_picture.select(self.data, ip, self.known.get(ip))
        if snapshot is None:
            self.note.set('未能读取此电脑的画面设置，请刷新设备列表。')
            return
        PictureEditor(self.window, self.t, self.data, snapshot, self.details(ip)[3],
                      lambda: self.note.set('画面设置已保存，下次连接这台电脑时生效。'))

    def more(self, anchor=None, ip=None):
        if ip:
            self.choose(ip)
        if self.job:
            return
        ip = self.selected()
        if not ip:
            self.add_address()
            return
        active = ip in self.viewers
        pin = self.known.get(ip)

        def guarded(action):
            def invoke():
                if self.closed or self.job or self.selected() != ip or self.known.get(ip) != pin:
                    self.note.set('当前目标已变化，请重新选择设备。')
                    return
                action()

            return invoke if action else None

        options = [
            ('地址    ' + ip, None),
            ('文件传输', lambda: self.start('files')),
            ('切换到现有桌面' if active else '显示与控制', lambda: self.start('desktop')),
            ('仅显示', None if active else lambda: self.start('desktop', control=False)),
            ('临时访问…', None if active else lambda: self.guest_menu(anchor or self.more_button)),
            ('连接选项', self.add_address),
            ('画面', self.edit_picture if verified_key(pin) else None),
            ('修改设备名称', self.rename if verified_key(pin) else None),
            ('本地备注与外观', self.edit_look if verified_key(pin) else None),
            ('共享发现设置', self.share_settings if verified_key(pin) else None),
            ('刷新本地列表', self.refresh),
            (None, None),
            ('重新授权', None if active else lambda: self.start('renew')),
            ('移除记录', self.forget if ip in self.known and not active else None),
        ]
        if active and not self.viewers[ip].interactive:
            options.insert(1, ('当前仅查看，需断开后重新连接才能控制', None))
        menu_at(anchor or self.more_button, [(name, guarded(action)) for name, action in options])

    def filter(self):
        def set_filter(name):
            self.ip_filter = name
            self.filter_button.configure(style='Ghost.TButton' if name == '全部' else 'Selected.TButton')
            self.render_list()

        menu_at(
            self.filter_button,
            [
                (('✓  ' if self.ip_filter == name else '    ') + name, lambda n=name: set_filter(n))
                for name in ('全部', '已保存', '已发现', '已连接')
            ],
        )

    def _buttons(self):
        self.update_selection()

    def update_selection(self):
        ip = self.selected()
        key, detected, self.selected_look, caption, state = self.details(ip)
        has = bool(ip)
        found = ip in self.nearby
        self.state.config(
            text=('●  ' + state + ('   ·   局域网' if found else '')) if has else '从这里开始',
            fg=v.GREEN if found or ip in self.viewers else v.MUTED,
        )
        self.title.config(text=self.device_label(ip) if has else '连接另一台电脑')
        if key:
            self.rename_button.pack(side='right')
            self.rename_button.state(['disabled' if self.job else '!disabled'])
        else:
            self.rename_button.pack_forget()
        model = v.model_name(self.selected_look[0])
        note = self.prefs.label(key)
        details = dict.fromkeys(s for s in (model, note) if s and s != caption)
        self.subtitle.config(text='    ·    '.join(details) if has else '搜索局域网，或输入电脑的 IP 地址。')
        self.connect_button.config(
            text='  ' + ('切换到桌面' if ip in self.viewers else '连接桌面' if has else '输入地址'),
            image=self.t.icon('monitor' if has else 'plus', v.ON_ACCENT, 17),
        )
        if has:
            self.find_nearby.pack_forget()
            if not self.more_button.winfo_manager():
                self.more_button.pack(side='left', padx=(self.t.u(3), self.t.u(11)))
                self.files_button.pack(side='left')
        else:
            self.more_button.pack_forget()
            self.files_button.pack_forget()
            self.find_nearby.pack(side='left', padx=self.t.u(9))
        for control in (self.more_button, self.files_button):
            control.state(['!disabled' if has and not self.job else 'disabled'])
        self.connect_button.state(['disabled' if self.job else '!disabled'])
        self.cancel_button.state(['!disabled' if self.job or ip in self.retries else 'disabled'])
        if self.job or ip in self.retries:
            if not self.cancel_button.winfo_manager():
                self.cancel_button.pack(side='right')
        else:
            self.cancel_button.pack_forget()
        self.resize(self.hero.winfo_width())
        for address, row in self.rows.items():
            bg = v.SOFT if ip == address else v.BASE
            row.configure(style='Selection.TFrame' if ip == address else 'Plain.TFrame')
            for child in row.winfo_children():
                if isinstance(child, tk.Label):
                    child.configure(bg=bg)
                elif isinstance(child, ttk.Button):
                    child.configure(style='Quiet.TButton' if ip == address else 'Ghost.TButton')

    def start(self, mode, **kw):
        if not kw.get('file_address') and not self.selected() and not self.address.get().strip():
            self.add_address()
            return
        if self.closed or self.job:
            return
        if mode == 'files':
            self.home.files.requested_from = 'files' if kw.get('file_address') else 'devices'
        super().start(mode, **kw)
        if self.job:
            self.collapse()
            self.note.set(self.progress_text(self.job))
            if self._connecting is not None:
                self._connecting.stop.focus_set()
            if mode == 'files':
                self.home.files.wait_for(self.job)
        elif mode == 'files':
            self.home.files.requested_from = None
        self.update_selection()

    def files(self, address, listing=None, paths=None, *, expected_pin=None, expected_public_id=None, visit=None):
        if not self.closed:
            visit = self.file_visit(address, visit)
            options = {'visit': visit} if visit else {}
            self.home.files.attach(address, listing, paths, expected_pin, expected_public_id, **options)

    def transfer_completed(self, address, report):
        self.home.files.remember(address, report)

    def cancel(self):
        super().cancel()
        if not self.closed:
            self.refresh()

    def close(self):
        if self.closed:
            return
        self.names.close()
        self.address.trace_remove('write', self._address_trace)
        self.query.trace_remove('write', self._query_trace)
        self.note.trace_remove('write', self._note_trace)
        if self.auto_discover:
            self.window.after_cancel(self.auto_discover)
            self.auto_discover = None
        super().close()

    def open_viewer(self, desktop, job, config):
        if self.tab_row is not None and self.current_viewer is not None:
            # A different session was selected while this handshake finished.
            job.peer.cancel()
            return
        if getattr(job.peer, 'temporary', False) is True:
            super().open_viewer(desktop, job, config)
            self._present(job)
            return
        key = verified_key(job.peer.fingerprint)
        if key:
            try:
                self.prefs.update(key, seen=datetime.now().strftime('%m-%d %H:%M'))
            except OSError:
                pass
        super().open_viewer(desktop, job, config)
        self._present(job)
        viewer = self.viewers.get(job.peer.address)
        if viewer and viewer.job is job:
            self.names.connected(job.peer.address, job.peer.fingerprint, job.peer.public_id, viewer=viewer)
        # Profile persistence runs asynchronously. Pick it up without
        # interrupting either the first frame or an in-progress connection.
        self.window.after(700, self._refresh_profiles)

    def _present(self, job):
        viewer = self.viewers.get(job.peer.address)
        if self.tab_row is not None and viewer and viewer.job is job:
            self.switch(viewer)

    def progress_text(self, job):
        if self._connecting is not None:
            return '正在连接…'  # The approval code is confined to the transient overlay.
        return self.device_label(job.peer.address) + '  ·  ' + job.note

    def _refresh_profiles(self):
        if not self.closed and not self.job:
            self.refresh()

    def refresh(self):
        try:
            self.known = pc_pairing.read_map(self.book)
        except (ValueError, OSError) as exc:
            self.known = {}
            self.note.set(message(exc))
        self.labels = device_names.labels(self.data, {verified_key(pin) for pin in self.known.values()})
        items = self.addresses()
        self._captions = session_tabs.labels({ip: self.details(ip)[3] for ip in items})
        self.refresh_tabs()
        if self.home.current == 'files' and hasattr(self.home, 'hub'):
            self.home.files.update_labels()
        if not self.address.get().strip() and items and not self.options.winfo_manager():
            self.address.set(items[0])
        self.render_list()
        self.update_selection()

    def addresses(self):
        return list(dict.fromkeys([*self.viewers, *self.retries, *self.known, *self.nearby]))

    def render_list(self):
        if not hasattr(self, 'listing'):
            return
        for child in self.listing.winfo_children():
            child.destroy()
        self.rows = {}
        t, u = self.t, self.t.u
        needle = self.query.get().strip().casefold()
        narrow = self.compact == 0
        ip = self.selected()
        for address in self.addresses():
            if (
                self.ip_filter != '全部'
                and address
                not in {'已保存': self.known, '已发现': self.nearby, '已连接': self.viewers}[self.ip_filter]
            ):
                continue
            pin, _, look, name, state = self.details(address)
            model = v.model_name(look[0])
            note = self.prefs.label(pin)
            if needle not in ' '.join((address, model, name, note)).casefold():
                continue
            selected = ip == address
            bg = v.SOFT if selected else v.BASE
            if not self.rows:
                head = tk.Frame(self.listing, bg=v.BASE)
                head.pack(fill='x', pady=(0, u(6)))
                self._columns(head, narrow)
                for j, label in [(0, '电脑名称'), (2, '设备类型'), (3, '状态'), (4, '上次连接')]:
                    if narrow and j in (2, 4):
                        continue
                    t.label(head, label, 12, v.MUTED, v.BASE).grid(
                        row=0,
                        column=j,
                        columnspan=2 if not j else 1,
                        sticky='w',
                        padx=(u(18) if not j else 0, 0),
                    )
            frame = ttk.Frame(self.listing, style='Selection.TFrame' if selected else 'Plain.TFrame')
            frame.pack(fill='x')
            self._columns(frame, narrow)
            self.rows[address] = frame
            art = t.label(frame, bg=bg)
            art.configure(anchor='center')
            artwork(art, look, u(51), u(38), small=True)
            art.grid(row=0, column=0, rowspan=2, sticky='nsew', pady=u(7))
            t.label(frame, self.device_label(address), 14, v.INK, bg, True, width=1).grid(
                row=0, column=1, sticky='ew', pady=(u(9), 0)
            )
            subtitle = model if narrow else ('已配对' if pin else '待配对')
            if note and note != name:
                subtitle = (subtitle + '   ·   ' if narrow else '') + note
            t.label(frame, subtitle, 12, v.MUTED, bg, width=1).grid(
                row=1, column=1, sticky='ew', pady=(u(2), u(10))
            )
            if not narrow:
                t.label(frame, model, 13, v.TEXT, bg, width=1).grid(row=0, column=2, rowspan=2, sticky='ew')
                seen = self.prefs.devices.get(pin, {}).get('seen', '') or '—'
                t.label(frame, seen, 12, v.MUTED, bg).grid(row=0, column=4, rowspan=2, sticky='w')
            online = address in self.viewers or address in self.nearby
            t.label(frame, '●  ' + state, 13, v.GREEN if online else v.MUTED, bg).grid(
                row=0, column=3, rowspan=2, sticky='w'
            )
            option = tool(frame, t, 'ellipsis', '设备操作', lambda: None)
            option.configure(command=lambda b=option, a=address: self.more(b, a))
            option.grid(row=0, column=5, rowspan=2)
            clickable(frame, lambda a=address: self.choose(a), lambda a=address: self._open_address(a))
            frame.bind('<Return>', lambda _, a=address: self._open_address(a))
            tk.Frame(self.listing, height=1, bg=v.THIN).pack(fill='x', padx=u(11))
        self.count.config(text=str(len(self.rows)))
        if not self.rows:
            empty = t.label(
                self.listing,
                '没有匹配的电脑' if self.addresses() else '还没有已保存的电脑',
                15,
                v.TEXT,
                v.BASE,
            )
            empty.pack(pady=(u(26), u(10)))
            if self.addresses():

                def reset():
                    self.ip_filter = '全部'
                    self.filter_button.configure(style='Ghost.TButton')
                    self.query.set('')

                t.button(self.listing, '清除筛选', reset, 'Outline.TButton', 'x').pack()
            else:
                t.label(
                    self.listing, '在另一台电脑打开「共享本机」，连接成功后会显示在这里。', 13, v.MUTED, v.BASE
                ).pack()

    def _columns(self, frame, narrow):
        u = self.t.u
        for col, (span, weight) in enumerate(
            (
                (73, 0),
                (90, 3),
                (0, 0) if narrow else (135, 2),
                (80 if narrow else 106, 0),
                (0, 0) if narrow else (106, 0),
                (50, 0),
            )
        ):
            frame.columnconfigure(col, minsize=u(span), weight=weight)

    def _open_address(self, ip):
        self.choose(ip)
        if self.selected() == ip:
            self.start('desktop')
        return 'break'

    def search(self):
        if not self.closed:
            if self.auto_discover:
                self.window.after_cancel(self.auto_discover)
                self.auto_discover = None
            super().search()
