"""Handy device workspace backed by the same asynchronous PC connection owner."""

from datetime import datetime
import time
import tkinter as tk
from tkinter import ttk

from windows import device_names, device_profiles, look_editor, name_ui, pc_pairing, session_tabs, visuals as v
from windows import pc_notice_ui as notices, pc_presence_ui as status_ui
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
        self.presence = status_ui.DirectoryPresence(self.data)
        self._sample_due = 0
        self._detail_open = False
        self._directory_width = 0
        self._row_spec = None
        self._form = None
        self._filter_empty = False
        self._picture_slot = None
        self.labels = {}
        self.names = name_ui.NameSync(self)
        self.ip_filter = '全部'
        self.compact = None
        self.look_dialog = None
        self.directory = tk.Frame(page, bg=v.BASE)
        self._header(page)
        self.tab_row = session_tabs.SessionTabs(page, self)
        self.directory.pack(fill='both', expand=True)
        self.list_panel = tk.Frame(self.directory, bg=v.BASE)
        self._hero(self.directory)
        self._list(self.list_panel)
        self.directory.bind('<Configure>', lambda e: self.resize(e.width))
        self.list_panel.bind('<Unmap>', lambda _: self.presence.pause())
        self.list_panel.bind('<Map>', lambda _: self._presence_changed())
        self.page.bind('<Unmap>', self._page_hidden, add='+')
        self._focus_tag = f'HandyDeviceList{id(self)}'
        self.window.bindtags((*self.window.bindtags(), self._focus_tag))
        self._blur = self.window.bind_class(self._focus_tag, '<FocusOut>', lambda _: self.presence.pause())
        self._focus = self.window.bind_class(self._focus_tag, '<FocusIn>', lambda _: self._presence_changed())
        self._address_trace = self.address.trace_add('write', self._target_changed)
        self._query_trace = self.query.trace_add('write', lambda *_: self.render_list())
        self.refresh()
        self.timer = self.window.after(40, self.poll)
        self.auto_discover = self.window.after(650, self.discover_once) if autoscan else None

    def _presence_changed(self):
        self._sample_due = 0

    def _list_visible(self):
        if (self.closed or self.job or self._owner_job or self.busy_dialog or self._notice_dialog
                or self.current_viewer is not None or self.home.current != 'devices'
                or not self.list_panel.winfo_viewable()):
            return False
        if isinstance(self.home.canvas, tk.Canvas):
            top = self.list_panel.winfo_rooty() - self.home.canvas.winfo_rooty()
            if top >= self.home.canvas.winfo_height() or top + self.list_panel.winfo_height() <= 0:
                return False
        return notices.foreground(self.window)

    def _page_hidden(self, event):
        if not self.closed and event.widget is self.page:
            self.presence.pause()
            if self._owner_job or self.busy_offer:
                self._clear_offer()
                self.note.set('已停止核对控制设备')
                self.update_selection()

    def _check_status(self, *, manual=False):
        if self.closed:
            return
        now = time.monotonic()
        visible = self.rows if self._list_visible() else None
        changed = self.presence.step(self.known, visible, self.local, {*self.viewers, *self.retries},
                                     manual=manual)
        self._sample_due = (now + .04 if self.presence.running else
                            self.presence.next_probe if self.presence.next_probe > now else now + .5)
        if changed:
            self._paint_status(changed)

    def refresh_status(self):
        self.refresh()
        self._check_status(manual=True)

    def poll(self):
        super().poll()
        if not self.closed and time.monotonic() >= self._sample_due:
            self._check_status()

    def discover_once(self):
        self.auto_discover = None
        if not (self.closed or self.searching or self.job):
            self.search()
            self.show_search_note = False

    def _header(self, page):
        t, u = self.t, self.t.u
        row = self.heading = tk.Frame(page, bg=v.BASE)
        row.pack(fill='x', pady=(0, u(24)))
        t.label(row, '我的电脑', 25, v.INK, v.BASE, True).pack(side='left')
        self.add = t.button(row, '添加电脑', self.add_address, 'Outline.TButton', 'plus', v.INK)
        self.add.pack(side='right')
        self.discovered = t.button(row, '共享发现', self.discovery, 'Ghost.TButton', 'network')
        self.discovered.pack(side='right', padx=(u(4), u(12)))
        self.scan = t.button(row, '搜索局域网', self.search, 'Ghost.TButton', 'wifi')
        self.scan.pack(side='right')
        self._icon_hint(self.scan, '搜索局域网')
        self._icon_hint(self.discovered, '共享发现')
        self._address_page()
        self.feedback = ttk.Frame(page, style='DeviceSearch.TFrame', padding=(u(12), u(6), u(7), u(6)))
        t.label(self.feedback, image=t.icon('info', v.MUTED, 16), bg=v.SOFT).pack(side='left', padx=(0, u(9)))
        self.cancel_button = t.button(self.feedback, '取消连接', self.cancel, 'Outline.TButton')
        self.cancel_button.pack(side='right')
        self.cancel_button.state(['disabled'])
        self.recover_button = t.button(self.feedback, '核对指纹', self.recover, 'Accent.TButton')
        self.dismiss_feedback = tool(self.feedback, t, 'x', '关闭提示', self._dismiss_note)
        self.dismiss_feedback.configure(style='DeviceSearch.TButton')
        self.status = t.label(self.feedback, '', 13, v.TEXT, v.SOFT, textvariable=self.note, width=1)
        self.status.pack(side='left', fill='x', expand=True, padx=(0, u(8)))
        self.status.bind('<Configure>', lambda e: self.status.configure(wraplength=max(20, e.width)))
        self._note_trace = self.note.trace_add('write', lambda *_: self.feedback_state())

    def _icon_hint(self, button, title):
        def reveal(_event):
            if not button.cget('text'):
                look_editor._hint(button, title, self.t)
        for event in ('<Enter>', '<FocusIn>'):
            button.bind(event, reveal, add='+')

    def _field(self, parent, variable, *, search=False):
        """A real entry retains selection, IME, caret and keyboard accessibility."""
        t, u = self.t, self.t.u
        normal, focus, bg = (('DeviceSearch', 'DeviceFocus', v.SOFT) if search else
                             ('DeviceField', 'DeviceFieldFocus', v.BASE))
        field = ttk.Frame(parent, style=normal + '.TFrame', padding=(u(13), u(1), u(5), u(1)))
        field.pack(fill='x')
        field.columnconfigure(1, weight=1)
        field.rowconfigure(0, minsize=u(38 if search else 42))
        icon = t.label(field, image=t.icon('search' if search else 'monitor', v.MUTED, 16), bg=bg)
        icon.grid(row=0, column=0, padx=(0, u(9)))
        inner = tk.Frame(field, bg=bg)
        inner.grid(row=0, column=1, sticky='ew')
        entry = tk.Entry(inner, textvariable=variable, width=1, bg=bg, fg=v.INK,
                         disabledbackground=bg, disabledforeground=v.MUTED,
                         selectbackground=v.ACCENT, selectforeground=v.ON_ACCENT,
                         font=t.font(14 if search else 16), insertbackground=v.ACCENT,
                         bd=0, highlightthickness=0, relief='flat')
        entry.pack(fill='x')
        hint = t.label(inner, '搜索名称或地址' if search else '输入电脑的 IP 地址或主机名',
                       13 if search else 14, v.MUTED, bg)
        clear = tool(field, t, 'x', '清空', lambda: (variable.set(''), entry.focus_set()))
        clear.configure(style='DeviceSearch.TButton' if search else 'ListTool.TButton')
        clear.grid(row=0, column=2, padx=(u(2), 0))
        for widget in (icon, hint, field):
            widget.bind('<Button-1>', lambda _: entry.focus_set())
        def draw(*_):
            active = str(self.window.tk.call('focus')) == str(entry)
            field.configure(style=(focus if active else normal) + '.TFrame')
            if variable.get():
                clear.grid()
            else:
                clear.grid_remove()
            if active or variable.get():
                hint.place_forget()
            else:
                hint.place(x=0, rely=.5, anchor='w', relwidth=1)
        entry.bind('<FocusIn>', draw)
        entry.bind('<FocusOut>', draw)
        entry.field_trace = variable.trace_add('write', draw)
        draw()
        return entry

    def _address_page(self):
        t, u = self.t, self.t.u
        pane = self.options = ttk.Frame(self.directory, style='Panel.TFrame', padding=u(24))
        top = tk.Frame(pane, bg=v.PANEL)
        top.pack(fill='x')
        self.form_title = t.label(top, '添加电脑', 20, v.INK, v.PANEL, True)
        self.form_title.pack(side='left')
        back = tool(top, t, 'x', '关闭连接选项', self.collapse, panel=True)
        back.configure(style='DeviceTool.TButton')
        back.pack(side='right')
        label = t.label(pane, '电脑地址', 14, v.TEXT)
        label.pack(anchor='w')
        self.entry = self._field(pane, self.address)
        self.entry.bind('<Return>', lambda _: self.start('desktop'))
        self.entry.bind('<Escape>', lambda _: self.collapse())
        caption = t.label(pane, '优先直连，不更改系统代理。使用虚拟局域网时请保持连接。', 13, v.MUTED, width=1)
        caption.pack(fill='x')
        caption.bind('<Configure>', lambda e: caption.configure(wraplength=max(30, e.width)))
        tk.Frame(pane, height=1, bg=v.LINE).pack(fill='x')
        settings = self.settings = tk.Frame(pane, bg=v.PANEL)
        settings.pack(fill='x')
        t.label(settings, '画面限速', 14, v.INK).pack(side='left')
        t.label(settings, 'kbps', 13, v.MUTED).pack(side='right', padx=(u(8), 0))
        self.rate_box = ttk.Combobox(settings, textvariable=self.rate, values=ALLOWED_RATES,
                                     state='readonly', style='DeviceRate.TCombobox', cursor='hand2',
                                     width=7, font=t.font(14))
        self.rate_box.pack(side='right')
        self.rate_box.bind('<MouseWheel>', self.home._wheel)
        fit = tk.Frame(pane, bg=v.PANEL)
        fit.pack(fill='x')
        self.adapt_box = ttk.Checkbutton(fit, variable=self.adapt, style='Switch.TCheckbutton', cursor='hand2')
        self.adapt_box.pack(side='right')
        fit_label = t.label(fit, '临时适配 1080p', 14, v.INK, cursor='hand2')
        fit_label.pack(side='left')
        fit_label.bind('<Button-1>', lambda _: self.adapt_box.invoke())
        restore = t.label(pane, '断开后恢复电脑原有分辨率', 12, v.MUTED)
        restore.pack(anchor='w')
        tk.Frame(pane, height=1, bg=v.LINE).pack(fill='x')
        bar = self.location = tk.Frame(pane, bg=v.PANEL)
        bar.pack(fill='x')
        # Only the white space changes. Entry, switch and button hit areas stay full-size.
        self._short_form = None
        self._form_spacing = ((label, (22, 9), (12, 7)), (caption, (9, 19), (6, 10)),
                              (settings, (16, 16), (10, 9)), (restore, (5, 23), (4, 13)),
                              (bar, (19, 0), (12, 0)))
        self.direct = t.button(bar, '连接桌面', lambda: self.start('desktop'), 'Primary.TButton',
                               'monitor', v.ON_ACCENT)
        notices.press_feedback(self.direct, t)
        self.direct.pack(side='right')
        self.guest_button = t.button(bar, '临时访问', self.guest_menu, 'DeviceAction.TButton')
        self.guest_button.pack(side='right', padx=(0, u(10)))

    def _dismissible(self):
        return self.note.get() and not (
            self.job or self._owner_job or self.renewal or self.changed or self.busy_offer
            or self.selected() in self.retries or self.recover_button.winfo_manager())

    def _dismiss_note(self):
        if self._dismissible():
            self.note.set('')

    def feedback_state(self):
        if not self.note.get() and not (self.job or self._owner_job or self.recover_button.winfo_manager()):
            self.feedback.pack_forget()
        elif not self.feedback.winfo_manager():
            self.feedback.pack(before=self.directory, fill='x', pady=(0, self.t.u(14)))
        if self._dismissible():
            if not self.dismiss_feedback.winfo_manager():
                self.dismiss_feedback.pack(side='right', before=self.status)
        else:
            self.dismiss_feedback.pack_forget()

    def _hero(self, page):
        t, u = self.t, self.t.u
        self.no_result = tk.Frame(page, bg=v.BASE)
        t.label(self.no_result, bg=v.BASE, image=t.icon('search', v.MUTED, 32)).pack(pady=(u(92), u(14)))
        t.label(self.no_result, '没有匹配的电脑', 17, v.INK, v.BASE, True).pack()
        t.label(self.no_result, '试试其他名称、地址或筛选条件', 13, v.MUTED, v.BASE).pack(pady=(u(7), u(16)))
        self.reset_search = t.button(self.no_result, '清除筛选', self.reset_filter, 'Outline.TButton')
        self.reset_search.pack()
        self.hero = ttk.Frame(page, style='Panel.TFrame', padding=(u(25), u(23)))
        self.hero_text = head = tk.Frame(self.hero, bg=v.PANEL)
        head.pack(fill='x')
        line = tk.Frame(head, bg=v.PANEL)
        line.pack(fill='x')
        self.back = tool(line, t, 'chevron-left', '返回设备列表', self._back_to_list, panel=True)
        self.back.configure(style='DeviceTool.TButton')
        self.more_button = tool(line, t, 'ellipsis', '更多操作', self.more, panel=True)
        self.more_button.configure(style='DeviceTool.TButton')
        self.more_button.pack(side='right')
        self.rename_button = tool(line, t, 'pencil-line', '修改设备名称', self.rename, panel=True)
        self.rename_button.configure(style='DeviceTool.TButton')
        self.title = t.label(line, '', 23, v.INK, v.PANEL, True, width=1)
        self.title.pack(side='left', fill='x', expand=True)
        meta = tk.Frame(head, bg=v.PANEL)
        meta.pack(fill='x', pady=(u(7), 0))
        self.state = t.label(meta, '', 13, v.MUTED)
        self.state.pack(side='left')
        self.subtitle = t.label(meta, '', 13, v.MUTED, width=1)
        self.subtitle.pack(side='left', fill='x', expand=True, padx=(u(12), 0))
        self.art = tk.Frame(self.hero, bg=v.PANEL, width=1, height=u(256))
        self.art.pack_propagate(False)
        self.art.pack(fill='x', pady=(u(22), u(23)))
        self.image = t.label(self.art, bg=v.PANEL)
        self.image.configure(anchor='center')
        self.image.pack(fill='both', expand=True)
        clickable(self.art, self.edit_look)
        tk.Frame(self.hero, bg=v.LINE, height=1).pack(fill='x')
        bar = self.actions = tk.Frame(self.hero, bg=v.PANEL)
        bar.pack(fill='x', pady=(u(19), 0))
        self.connect_button = t.button(bar, '连接桌面', lambda: self.start('desktop'),
                                      'Primary.TButton', 'monitor', v.ON_ACCENT)
        notices.press_feedback(self.connect_button, t)
        self.connect_button.pack(side='right')
        self.files_button = t.button(bar, '文件传输', lambda: self.start('files'),
                                    'DeviceAction.TButton', 'folder', v.INK)
        self.options_button = t.button(bar, '连接选项', lambda: self.add_address(existing=True),
                                       'DeviceTool.TButton', 'sliders-horizontal')
        self._icon_hint(self.options_button, '连接选项')
        self.find_nearby = t.button(bar, '搜索局域网', self.search, 'DeviceAction.TButton', 'wifi', v.INK)
        self.hero.bind('<Configure>', lambda e: self._resize_art(e.width))

    def _list(self, page):
        t, u = self.t, self.t.u
        self.find = self._field(page, self.query, search=True)
        self.find.bind('<Escape>', lambda _: self.query.set(''))
        bar = self.list_head = tk.Frame(page, bg=v.BASE)
        bar.pack(fill='x', pady=(u(14), u(7)))
        self.count = t.label(bar, '', 13, v.TEXT, v.BASE, True)
        self.count.pack(side='left', padx=u(6))
        self.filter_button = tool(bar, t, 'list-filter', '筛选设备', self.filter)
        self.filter_button.configure(style='ListTool.TButton')
        self.filter_button.pack(side='right')
        self.check = tool(bar, t, 'refresh-cw', '刷新设备状态', self.refresh_status)
        self.check.configure(style='ListTool.TButton')
        self.check.pack(side='right', padx=u(3))
        self.listing = tk.Frame(page, bg=v.BASE)
        self.listing.pack(fill='both', expand=True)

    def resize(self, width):
        u = self.t.u
        if width <= 1:
            return
        self._directory_width = width
        # Minimum list, gutter and detail widths. The latter still has room for
        # both full-size actions and the icon-only connection settings button.
        self.compact = width < u(244) + u(26) + u(378)
        self.discovered.configure(text='' if width < u(504) else '  共享发现')
        self._scan_state()
        self.directory.columnconfigure(0, weight=int(self.compact),
                                       minsize=0 if self.compact else min(u(358), max(u(244), round(width * .32))))
        self.directory.columnconfigure(1, weight=int(not self.compact))
        form = self._form is not None
        if not self.compact or not (self._detail_open or form):
            self.list_panel.grid(row=0, column=0, sticky='new')
        else:
            self.list_panel.grid_remove()
        if self._filter_empty and not self.compact and not form:
            self.listing.pack_forget()
        elif not self.listing.winfo_manager():
            self.listing.pack(fill='both', expand=True)
        visible = self.options if form else self.no_result if self._filter_empty else self.hero
        for panel in (self.hero, self.options, self.no_result):
            if panel is visible and (not self.compact or self._detail_open or form):
                panel.grid(row=0, column=int(not self.compact), sticky='new',
                           padx=(0 if self.compact else u(26), 0))
            else:
                panel.grid_remove()
        if self.compact and self._detail_open and not form:
            self.back.pack(side='left', before=self.title, padx=(0, u(6)))
        else:
            self.back.pack_forget()
        for row in self.rows.values():
            if self.compact:
                row.quick.grid()
            else:
                row.quick.grid_remove()
        self.fit_picture()

    def _scan_state(self):
        icon_only = 0 < self._directory_width < self.t.u(504)
        label = '  搜索中…' if self.searching else '  搜索局域网'
        self.scan.configure(text='' if icon_only else label)
        self.find_nearby.configure(text=label)
        for button in (self.scan, self.find_nearby):
            button.state(['disabled' if self.searching else '!disabled'])

    def fit_picture(self):
        if self.options.winfo_manager():
            height = self.home.canvas.winfo_height()
            u = self.t.u
            short = isinstance(height, int) and height < u(568)
            if self._short_form != short:
                self._short_form = short
                self.options.configure(padding=(u(22 if short else 24), u(16 if short else 24)))
                for widget, regular, compact in self._form_spacing:
                    above, below = compact if short else regular
                    widget.pack_configure(pady=(u(above), u(below)))
        if self.hero.winfo_manager():
            self._resize_art(self.hero.winfo_width())

    def _resize_art(self, width):
        if width < 2 or not hasattr(self, 'selected_look'):
            return
        u = self.t.u
        # Fit the art to the viewport, independent of the number of saved computers.
        height = self.home.canvas.winfo_height()
        extra = sum(part.winfo_reqheight() + u(10) for part in (self.feedback, self.tab_row)
                    if part.winfo_manager())
        room = height - u(328) - extra if isinstance(height, int) else u(275)
        h = max(u(118), min(u(356), round(width * .51), room))
        w = max(u(100), min(u(454), width - u(94)))
        spec = (self.selected_look, w, h, width < u(452))
        if self._picture_slot == spec:
            return
        self._picture_slot = spec
        self.options_button.configure(text='' if spec[-1] else '  连接选项')
        self.art.configure(height=h)
        artwork(self.image, self.selected_look, w, h-u(22))

    def _back_to_list(self):
        self._detail_open = False
        self.resize(self._directory_width)
        self.home.canvas.yview_moveto(0)

    def add_address(self, *, existing=False):
        if self.job or self._owner_job:
            self.note.set('请先取消正在进行的连接')
            return
        if self._form is not None:
            self.entry.focus_set()
            return
        self._form = (self.address.get(), self._detail_open, self.rate.get(), self.adapt.get())
        self.form_title.configure(text='连接选项' if existing else '添加电脑')
        if not existing:
            self.address.set('')
        self.resize(self._directory_width)
        self.entry.focus_set()
        self.entry.selection_range(0, 'end')
        self.home.canvas.yview_moveto(0)

    def collapse(self, *, keep=False):
        previous, self._form = self._form, None
        if previous is None:
            return
        if not keep:
            address, self._detail_open, rate, adapt = previous
            if self.address.get() != address:
                self.address.set(address)
            self.rate.set(rate)
            self.adapt.set(adapt)
            if self.query.get().strip() or self.ip_filter != '全部':
                self.render_list()
        self.resize(self._directory_width)
        self.add.focus_set()

    def show(self):
        self.leave_canvas()
        self.home.select_page('devices')
        self.window.deiconify()
        self.window.lift()

    def choose(self, ip, *, detail=True):
        if self.job and self.job.peer.address != ip:
            self.note.set('请先取消正在进行的连接')
            return
        if self._form is not None:
            self.collapse()
        if self.address.get() != ip:
            self.address.set(ip)
        if detail:
            self._detail_open = True
        if detail and self.compact:
            self.resize(self._directory_width)
            self.home.canvas.yview_moveto(0)
        self.update_selection()

    def details(self, ip):
        pin = verified_key(self.known.get(ip))
        viewer = self.viewers.get(ip)
        fallback = 'unknown'
        if viewer:
            fallback = {'macos': 'mac', 'windows': 'pc'}.get(viewer.desktop.receiver.platform, 'unknown')
        state, _ = self.badge(ip)
        detected = device_profiles.kind_for(self.data, pin, fallback)
        look = self.prefs.look(pin, detected)
        fallback = v.model_name(look[0]) if look[0] != 'unknown' else ip
        caption = name_ui.caption(self.prefs, pin, fallback, labels=self.labels)
        return pin, detected, look, caption, state

    def badge(self, ip):
        viewer = self.viewers.get(ip)
        pin = self.known.get(ip)
        if viewer:
            state = 'connected' if viewer.interactive else 'viewing'
            if getattr(viewer, 'temporary', False) is True:
                state = 'guest' if viewer.interactive else 'guest_view'
            if getattr(viewer, 'foreground', True) is False:
                state = 'paused' if viewer.pause_supported else 'legacy'
        elif ip in self.retries:
            state = 'recovering'
        elif not verified_key(pin):
            state = 'unpaired' if ip in self.known else 'nearby' if ip in self.nearby else 'new'
        elif not status_ui.eligible(ip, pin, self.local):
            state = 'unknown'
        elif any(peer.job.peer.fingerprint == pin for peer in self.viewers.values() if not peer.temporary):
            state = 'controlled'
        elif any(retry.plan.fingerprint == pin for retry in self.retries.values()):
            state = 'recovering'
        else:
            state = self.presence.value(ip, pin)
        return status_ui.badge(state)

    def _paint_status(self, changed):
        selected = self.selected()
        for ip in changed:
            label, color = self.badge(ip)
            if ip in self.rows:
                notices.status(self.rows[ip].status, '●  ' + label, color)
            if ip == selected:
                notices.status(self.state, '●  ' + label, color)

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
            self.choose(ip, detail=False)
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
            ('连接选项', lambda: self.add_address(existing=True)),
            ('画面', self.edit_picture if verified_key(pin) else None),
            ('修改设备名称', self.rename if verified_key(pin) else None),
            ('本地备注与外观', self.edit_look if verified_key(pin) else None),
            ('共享发现设置', self.share_settings if verified_key(pin) else None),
            ('刷新设备状态', self.refresh_status),
            (None, None),
            ('重新授权', None if active else lambda: self.start('renew')),
            ('移除记录', self.forget if ip in self.known and not active else None),
        ]
        if active and not self.viewers[ip].interactive:
            options.insert(1, ('当前仅查看，需断开后重新连接才能控制', None))
        menu_at(anchor or self.more_button, [(name, guarded(action)) for name, action in options])

    def reset_filter(self):
        self.ip_filter = '全部'
        self.filter_button.configure(style='ListTool.TButton')
        self.query.set('')
        self.find.focus_set()

    def filter(self):
        def set_filter(name):
            self.ip_filter = name
            self.filter_button.configure(style='ListTool.TButton' if name == '全部' else 'Selected.TButton')
            self.render_list()

        menu_at(
            self.filter_button,
            [
                (('✓  ' if self.ip_filter == name else '    ') + ('已配对' if name == '已保存' else name),
                 lambda n=name: set_filter(n))
                for name in ('全部', '已保存', '已发现', '已连接')
            ],
        )

    def _buttons(self):
        self.update_selection()

    def update_selection(self):
        ip = self.selected()
        self.feedback_state()
        key, detected, self.selected_look, caption, state = self.details(ip)
        has = bool(ip)
        if has:
            self._paint_status((ip,))
        else:
            notices.status(self.state, '', v.MUTED)
        self.title.config(text=self.device_label(ip) if has else '连接另一台电脑')
        if key:
            self.rename_button.pack(side='right', padx=(0, self.t.u(4)))
            self.rename_button.state(['disabled' if self.job else '!disabled'])
        else:
            self.rename_button.pack_forget()
        model = v.model_name(self.selected_look[0])
        note = self.prefs.label(key)
        seen = self.prefs.devices.get(key, {}).get('seen', '') if key else ''
        details = dict.fromkeys(s for s in (model, note, '上次连接 ' + seen if seen else '') if s and s != caption)
        self.subtitle.config(text='   ·   '.join(details) if has else '在对方电脑上打开「共享本机」，再搜索或输入地址')
        self.subtitle.pack_configure(padx=(self.t.u(12) if has else 0, 0))
        self.image.configure(cursor='hand2' if key else 'arrow')
        self.connect_button.config(
            text='  ' + ('切换到桌面' if ip in self.viewers else '连接桌面' if has else '输入地址'),
            image=self.t.icon('monitor' if has else 'plus', v.ON_ACCENT, 17),
        )
        if has:
            self.find_nearby.pack_forget()
            if not self.more_button.winfo_manager():
                self.more_button.pack(side='right', before=self.title)
            if not self.files_button.winfo_manager():
                self.files_button.pack(side='right', padx=(0, self.t.u(10)))
                self.options_button.pack(side='left')
        else:
            self.more_button.pack_forget()
            self.files_button.pack_forget()
            self.options_button.pack_forget()
            self.find_nearby.pack(side='right', padx=(0, self.t.u(10)))
        for control in (self.more_button, self.files_button, self.options_button):
            control.state(['!disabled' if has and not self.job and not self._owner_job else 'disabled'])
        self.connect_button.state(['disabled' if self.job or self._owner_job else '!disabled'])
        self.cancel_button.state(['!disabled' if self.job or self._owner_job or ip in self.retries else 'disabled'])
        if self.job or self._owner_job or ip in self.retries:
            if not self.cancel_button.winfo_manager():
                self.cancel_button.pack(side='right')
        else:
            self.cancel_button.pack_forget()
        self._resize_art(self.hero.winfo_width())
        for address, row in self.rows.items():
            row.quick.state(['disabled' if self.job or self._owner_job else '!disabled'])
            row.quick.configure(text='切换' if address in self.viewers else '连接')
            selected = ip == address
            if row.selected == selected:
                continue
            row.selected = selected
            self._row_style(row)

    @staticmethod
    def _row_style(row, hover=False):
        if row.selected:
            style, bg, cmd = 'DeviceRow.TFrame', v.ACTIVE, 'DeviceRow.TButton'
        elif hover:
            style, bg, cmd = 'DeviceHover.TFrame', v.HOVER, 'DeviceHover.TButton'
        else:
            style, bg, cmd = 'Plain.TFrame', v.BASE, 'ListTool.TButton'
        row.configure(style=style)
        row.option.configure(style=cmd)
        row.quick.configure(style=cmd)
        for child in row.winfo_children():
            if isinstance(child, tk.Label):
                child.configure(bg=bg)

    def start(self, mode, **kw):
        if (self._form is None and not kw.get('file_address') and not self.selected()
                and not self.address.get().strip()):
            self.add_address()
            return
        if self.closed or self.job:
            return
        if mode == 'files':
            self.home.files.requested_from = 'files' if kw.get('file_address') else 'devices'
        super().start(mode, **kw)
        if self.job:
            self.collapse(keep=True)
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
        # Older Tkinter unbind(sequence, funcid) drops unrelated bindings too.
        self.window.bindtags(tuple(tag for tag in self.window.bindtags() if tag != self._focus_tag))
        for sequence, command in (('<FocusOut>', self._blur), ('<FocusIn>', self._focus)):
            self.window.unbind_class(self._focus_tag, sequence)
            self.window.deletecommand(command)
        self.names.close()
        self.address.trace_remove('write', self._address_trace)
        self.query.trace_remove('write', self._query_trace)
        self.query.trace_remove('write', self.find.field_trace)
        self.address.trace_remove('write', self.entry.field_trace)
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
        for ip, pin in self.known.items():
            if ip == job.peer.address or pin == job.peer.fingerprint:
                self.presence.forget(ip)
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
        self._scan_state()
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
        return list(dict.fromkeys([*self.known, *self.nearby, *self.viewers, *self.retries, *self.interruptions]))

    def render_list(self):
        """Keep rows alive on selection, status, and unchanged manual refreshes."""
        if not hasattr(self, 'listing'):
            return
        t, u = self.t, self.t.u
        needle = self.query.get().strip().casefold()
        ip = self.selected()
        addresses = self.addresses()
        items = []
        for address in addresses:
            if (self.ip_filter != '全部' and address not in
                    {'已保存': self.known, '已发现': self.nearby, '已连接': self.viewers}[self.ip_filter]):
                continue
            pin, _, look, name, _ = self.details(address)
            if needle not in ' '.join((address, v.model_name(look[0]), name, self.prefs.label(pin))).casefold():
                continue
            items.append((address, look, self.device_label(address)))
        caption = '全部设备' if self.ip_filter == '全部' else '已配对' if self.ip_filter == '已保存' else self.ip_filter
        self.count.config(text=f'{caption}  {len(items)}')
        # Never offer a primary action for a computer hidden by a search. Editing
        # and pending connections must retain their original target.
        if (items and (needle or self.ip_filter != '全部') and self._form is None
                and not (self.job or self._owner_job or self.renewal or self.changed or self.busy_offer)
                and not any(item[0] == ip for item in items)):
            ip = items[0][0]
            self.address.set(ip)
        empty = bool(addresses and not items)
        if self._filter_empty != empty:
            self._filter_empty = empty
            if empty:
                self._detail_open = False
            self.resize(self._directory_width)
        self._presence_changed()
        spec = v.MODE, items, bool(addresses)
        if self._row_spec == spec:
            self._paint_status(self.rows)
            return
        self._row_spec = spec
        for child in self.listing.winfo_children():
            child.destroy()
        self.rows = {}
        for address, look, name in items:
            selected = ip == address
            bg = v.ACTIVE if selected else v.BASE
            frame = ttk.Frame(self.listing, style='DeviceRow.TFrame' if selected else 'Plain.TFrame',
                              height=u(75), width=1)
            frame.pack(fill='x', pady=u(2))
            frame.grid_propagate(False)
            frame.columnconfigure(2, weight=1)
            frame.rowconfigure((0, 1), weight=1)
            frame.selected = selected
            self.rows[address] = frame
            art = t.label(frame, bg=bg)
            art.configure(anchor='center')
            artwork(art, look, u(50), u(39), small=True)
            art.grid(row=0, column=1, rowspan=2, padx=u(11), sticky='ew')
            t.label(frame, name, 15, v.INK, bg, True, width=1).grid(
                row=0, column=2, sticky='sew', pady=(u(11), u(2)))
            frame.status = t.label(frame, '', 13, v.MUTED, bg, width=1)
            frame.status.grid(row=1, column=2, sticky='new', pady=(u(2), u(11)))
            frame.quick = t.button(frame, '切换' if address in self.viewers else '连接',
                                   lambda a=address: self._open_address(a), 'ListTool.TButton')
            frame.quick.grid(row=0, column=3, rowspan=2, padx=(0, u(7)))
            if not self.compact:
                frame.quick.grid_remove()
            option = frame.option = tool(frame, t, 'ellipsis', '设备操作', lambda: None)
            option.configure(command=lambda b=option, a=address: self.more(b, a))
            self._row_style(frame)
            frame.bind('<Enter>', lambda e, r=frame: self._row_style(r, True))
            frame.bind('<Leave>', lambda e, r=frame: self._row_style(r))
            option.grid(row=0, column=4, rowspan=2, padx=(0, u(6)))
            clickable(frame, lambda a=address: self.choose(a), lambda a=address: self._open_address(a))
            frame.bind('<Return>', lambda _, a=address: self._open_address(a))
        self._paint_status(self.rows)
        if not self.rows:
            empty = t.label(self.listing, '没有匹配的电脑' if addresses else '还没有已保存的电脑',
                            15, v.TEXT, v.BASE)
            empty.pack(pady=(u(26), u(10)))
            if addresses:
                t.button(self.listing, '清除筛选', self.reset_filter, 'Outline.TButton', 'x').pack()
            else:
                t.label(self.listing, '配对后就能从这里快速连接',
                        13, v.MUTED, v.BASE, wraplength=u(235)).pack()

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
            self._scan_state()
