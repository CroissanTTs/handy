"""Native session controls. No remote input or device permissions are owned here."""
import tkinter as tk
from tkinter import font as tkfont, ttk

from windows import visuals as v
from windows.host_ui import FONT
from windows.pc_ui import _theme


ICONS = {
    '画面': 'monitor', '键盘': 'keyboard', '剪贴板': 'clipboard',
    '快捷操作': 'command', '文件传输': 'folder', '电脑': 'columns-2',
    '全屏': 'expand', '退出全屏': 'shrink', '断开': 'unlink',
}
HELP = {
    '画面': '画面设置、清晰度与专注全屏',
    '键盘': '键盘映射与系统快捷键',
    '剪贴板': '剪贴板同步与粘贴',
    '快捷操作': '快捷操作、文字与语音输入',
    '文件传输': '浏览文件、上传与下载',
    '电脑': '切换电脑与会话选项',
    '全屏': '全屏显示，保留工具栏',
    '退出全屏': '退出全屏，返回窗口',
    '断开': '断开当前连接',
}


def summary_labels(line):
    """The details already list rates and frame times. Prioritize display notices when narrow."""
    stream, divider, warning = line.partition('  ·  ')
    fields = stream.split('    ')
    suffix = divider + warning
    title = '    '.join(fields[:2]) + suffix
    compact = fields[0] + '    ' + fields[2] + suffix if len(fields) >= 3 else line
    choices = [line, compact]
    if warning:
        choices.append(warning)
        if divider in warning:
            choices.append(warning.partition(divider)[0] + '…')
    return title, choices + ['连接详情']


class SessionBar(tk.Frame):
    """Keep native menus and commands alive while switching to icon-only controls."""

    def __init__(self, window, close, fullscreen):
        self.theme = t = _theme(window)
        super().__init__(window, bg=v.PANEL, height=t.u(48), takefocus=False)
        self.pack_propagate(False)
        self.buttons = []
        self.frame_actions = {}
        self.suspended = set()
        self.tabs = self.status = None
        self.session_count = 1
        self.density = self.layout = None
        self.separator = tk.Frame(self, bg=v.LINE)
        self.edge = tk.Frame(self, bg=v.THIN)
        self.edge.place(relwidth=1, rely=1, height=1, anchor='sw')
        self.end = self.button('断开', close, style='Warning.TButton')
        self.full = self.button('全屏', fullscreen)
        self.bind('<Configure>', self._fit)

    def hint(self, widget, message):
        """Use the status line for hints without replacing a session message."""
        def set_hint(show):
            if self.status is not None:
                if show:
                    self.status.hint(widget, message() if callable(message) else message, True)
                elif self.status.owner is widget:
                    self.status.hint(widget, '', False)
        widget.bind('<Enter>', lambda _: set_hint(True), add='+')
        widget.bind('<Leave>', lambda _: set_hint(False), add='+')
        widget.bind('<FocusIn>', lambda _: set_hint(True), add='+')
        widget.bind('<FocusOut>', lambda _: set_hint(False), add='+')
        widget.bind('<Destroy>', lambda _: set_hint(False), add='+')

    def menu(self, title):
        widget = ttk.Menubutton(self, text=title, style='Quiet.TButton', takefocus=True, cursor='hand2')
        self.buttons.append((widget, title, None, None))
        self.hint(widget, lambda: self._button_hint(widget, title))
        dropdown = tk.Menu(widget, tearoff=False, font=(FONT, 10), bg=v.MENU, fg=v.INK,
                           activebackground=v.TINT, activeforeground=v.ACCENT, disabledforeground=v.MUTED)
        widget.configure(menu=dropdown)
        return dropdown

    def button(self, title, command, *, short=None, style='Quiet.TButton', needs_frame=False):
        widget = self.theme.button(self, title, command, style)
        self.buttons.append((widget, title, short, style))
        if needs_frame:
            self.frame_actions[widget] = title
        self.hint(widget, lambda: self._button_hint(widget, title))
        return widget

    def _button_hint(self, widget, title):
        if widget in self.suspended:
            return '画面恢复后可使用' + title
        if widget.instate(['disabled']):
            return '当前连接未开放' + title
        return HELP.get(str(widget['text']), HELP[title])

    def recovering(self, active):
        # Only undo our own temporary changes. Never enable a tool that
        # was disabled because of a permission or a missing capability.
        for item, title in self.frame_actions.items():
            if active and not item.instate(['disabled']):
                self.suspended.add(item)
                item.state(['disabled'])
            elif not active and item in self.suspended:
                self.suspended.remove(item)
                item.state(['!disabled'])
            if self.status is not None and self.status.owner is item:
                self.status.hint(item, self._button_hint(item, title), True)

    def attach(self, viewer):
        self.tabs = viewer.tab_bar
        self.status = SessionStatus(viewer, self.theme)
        self.layout = None
        return self.status

    def details(self, viewer):
        return ConnectionDetails(viewer, self.theme)

    def reserve_tabs(self, count):
        if self.session_count != count:
            self.session_count = count
            self._fit()

    def toggle_full(self, full):
        self.full.configure(text='退出全屏' if full else '全屏')
        self.density = self.layout = None
        self._fit()

    def _sizes(self, density):
        if self.density == density:
            return self.sizes
        self.density = density
        t, u = self.theme, self.theme.u
        compact = density == 0
        labels = density >= 2
        edge = (3, 6, 7, 10)[density]
        icon_size = 16 if compact else 17
        sizes = []
        for widget, title, short, style in self.buttons:
            if widget is self.full:
                title = str(self.full['text'])
            tint = v.RED if widget is self.end else v.TEXT
            name = ('tool-' if labels else '') + ICONS[title]
            compound = 'left' if labels else 'none'
            icon = t.icon(name, tint, icon_size)
            label = short if short and density < 3 else title
            if style is None and labels:
                label += '  ▾'
            widget.configure(text=label, image=(icon, 'disabled', t.icon(name, v.MUTED, icon_size)),
                             compound=compound, padding=(u(edge), 0))
            sizes.append(max(widget.winfo_reqwidth(), u(30 if compact else 36)))
        self.sizes = sizes
        return sizes

    def _fit(self, event=None):
        width = event.width if event else self.winfo_width()
        if width < 320:
            return
        u = self.theme.u
        peak = 3 if width >= u(1100) else 2 if width >= u(878) else 1 if width >= u(605) else 0
        layout = width, peak, self.tabs, self.session_count
        if layout == self.layout:
            return
        self.layout = layout
        for density in range(peak, -1, -1):
            pad = u((6, 9, 12, 16)[density])
            gap = u((1, 2, 3, 5)[density])
            sizes = self._sizes(density)
            end_gap = max(9, u(10))
            right = width - pad - sizes[0] - end_gap - sizes[1]
            group = sum(sizes[2:]) + gap * (len(sizes)-3)
            available = right - group - pad * 3
            required = (0, 179, 195, 256)[density]
            if self.session_count > 1 and density >= 2:
                required = 302
            if self.tabs is None or available >= u(required):
                break
        h = u(34)
        y = (u(48)-h)//2
        if self.tabs is not None:
            # Allocate unused command space to sessions before hiding a tab.
            wanted = 110 + 148 * min(6, self.session_count)
            tab_width = max(1, min(available, max(u(wanted), (width-group)//2)))
            self.tabs.place(x=pad, y=0, width=tab_width, height=u(47))
            x = tab_width + 2*pad
            self.separator.place(x=x-pad//2, y=u(14), height=u(20), width=1)
        else:
            x = pad
            self.separator.place_forget()
        self.end.place(x=width-pad-sizes[0], y=y, width=sizes[0], height=h)
        self.full.place(x=right, y=y, width=sizes[1], height=h)
        for (widget, *_), size in zip(self.buttons[2:], sizes[2:]):
            widget.place(x=x, y=y, width=size, height=h)
            x += size + gap


class SessionStatus(tk.Frame):
    """Stable height, including view-only warnings and rapidly changing counters."""

    def __init__(self, viewer, theme):
        self.theme = theme
        u = theme.u
        super().__init__(viewer.window, bg=v.BASE, height=u(28), takefocus=False)
        self.pack_propagate(False)
        self.note, self.info, self.details = viewer.note, viewer.info, viewer.diagnostics
        self.owner = self.message = None
        self._width = 0
        self.font = tkfont.Font(self, font=theme.font(12))
        self._last = None
        icon = 'lock-keyhole' if viewer.login else 'eye' if not viewer.interactive else 'mouse'
        self.notice = tk.Button(self, anchor='w', bd=0, highlightthickness=1, relief='flat',
                                bg=v.BASE, fg=v.TEXT, activebackground=v.HOVER, activeforeground=v.INK,
                                highlightbackground=v.BASE, highlightcolor=v.ACCENT, padx=0, pady=0,
                                image=theme.icon('tool-'+icon, v.MUTED, 14), compound='left',
                                cursor='hand2', font=self.font, command=self.toggle)
        self.summary = tk.Checkbutton(self, variable=self.details, indicatoron=False,
                                      highlightcolor=v.ACCENT, highlightbackground=v.BASE, highlightthickness=1,
                                      relief='flat', offrelief='flat', borderwidth=0, fg=v.TEXT, bg=v.BASE,
                                      cursor='hand2', activebackground=v.HOVER, activeforeground=v.ACCENT,
                                      selectcolor=v.TINT, padx=0, pady=0, compound='left', font=self.font,
                                      image=theme.icon('tool-network', v.ACCENT, 15))
        tk.Frame(self, bg=v.THIN).place(x=0, y=0, relwidth=1, height=1)
        self.bind('<Configure>', self._resize)
        self.traces = [(var, var.trace_add('write', self.refresh)) for var in (self.note, self.info)]
        self.bind('<Destroy>', self._destroy, add='+')

    def _destroy(self, event):
        if event.widget is self:
            self._width = 0
            self.owner = self.message = None
            for var, trace in self.traces:
                var.trace_remove('write', trace)

    def toggle(self):
        self.details.set(not self.details.get())

    def hint(self, widget, text, visible):
        if visible:
            self.owner, self.message = widget, text
        elif self.owner is widget:
            self.owner = self.message = None
        self.refresh()

    def _resize(self, event):
        self._width = event.width
        self.refresh()

    def refresh(self, *_):
        if self._width < 120:
            return
        info = self.info.get()
        note = self.message or self.note.get()
        key = self._width, note, info
        if key == self._last:
            return
        self._last = key
        u = self.theme.u
        pad = u(10)
        # Keep the full diagnostic line available in the popover. The right
        # button is the only part of the bar whose text changes every sample.
        _, choices = summary_labels(info)
        maximum = min(self._width // 2, u(470))
        for label in choices:
            if label and self.font.measure(label) + u(34) <= maximum:
                break
        size = self.font.measure(label)+u(34)
        left = self._width-size-3*pad
        if self.font.measure(note) > left-u(26):
            low, high = 0, len(note)
            while low < high:
                mid = (low+high+1)//2
                if self.font.measure(note[:mid] + '…') <= left-u(26):
                    low = mid
                else:
                    high = mid-1
            note = note[:low]+'…'
        self.notice.configure(text=note)
        self.summary.configure(text=label)
        self.notice.place(x=pad, y=1, width=left, relheight=1, height=-2)
        self.summary.place(relx=1, x=-pad, y=1, width=size, relheight=1, height=-2, anchor='ne')


class ConnectionDetails(tk.Frame):
    """Local, scrollable telemetry overlay. Opening it never changes the viewport."""
    def __init__(self, viewer, t):
        super().__init__(viewer.canvas, bg=v.PANEL, highlightbackground=v.CONTROL, highlightthickness=1)
        self.t = t
        self.info, self.note, self.visible = viewer.info, viewer.note, viewer.diagnostics
        self.original = ''
        self._last = self._size = None
        title = tk.Frame(self, bg=v.PANEL)
        title.pack(fill='x', padx=t.u(10), pady=(t.u(4), 0))
        t.label(title, '连接详情', 14, v.INK, bold=True).pack(side='left', padx=t.u(4))
        self.close = t.button(title, '', lambda: self.visible.set(False), 'Quiet.TButton',
                              image=t.icon('x', v.TEXT, 15), padding=t.u(7))
        self.close.pack(side='right')
        tk.Frame(self, bg=v.LINE, height=1).pack(fill='x', padx=t.u(13), pady=t.u(4))
        parent = tk.Frame(self, bg=v.PANEL)
        parent.pack(fill='both', expand=True, padx=(t.u(13), t.u(5)), pady=(0, t.u(9)))
        self.body = tk.Text(parent, bg=v.PANEL, fg=v.TEXT, relief='flat', highlightthickness=0,
                            bd=0, height=1, width=1, padx=0, pady=0, wrap='char', cursor='arrow',
                            state='disabled', exportselection=False, takefocus=False,
                            spacing3=t.u(5), font=t.font(12))
        self.body.tag_configure('emphasis', font=t.font(13, True), foreground=v.ACCENT)
        self.body.tag_configure('info', font=t.font(12, True))
        self.scroll = ttk.Scrollbar(parent, orient='vertical', command=self.body.yview)
        self.body.configure(yscrollcommand=self._scroll)
        self.body.pack(side='left', fill='both', expand=True)
        self.body.bind('<Button-1>', lambda _: 'break')
        self.master.bind('<<HandyPaletteChanged>>', self._recolor, add='+')
        self.master.bind('<Configure>', self._place, add='+')
        self._trace = self.note.trace_add('write', self._write)
        self.bind('<Destroy>', self._destroy, add='+')

    def _recolor(self, *_):
        self.body.tag_configure('emphasis', foreground=v.ACCENT)

    def _destroy(self, event):
        if event.widget is self:
            self.note.trace_remove('write', self._trace)

    def _scroll(self, low, high):
        self.scroll.set(low, high)
        if float(low) <= 0 and float(high) >= 1:
            self.scroll.pack_forget()
        elif not self.scroll.winfo_manager():
            self.scroll.pack(side='right', fill='y')

    def _write(self, *_):
        if not self.visible.get():
            return
        header, _ = summary_labels(self.info.get())
        lines = header, self.note.get(), self.original
        if lines == self._last:
            return
        self._last = lines
        ratio = self.body.yview()[0]
        self.body.configure(state='normal')
        self.body.delete('1.0', 'end')
        for value, tag in zip(lines, ('emphasis','info','')):
            if value:
                if self.body.index('end-1c') != '1.0':
                    self.body.insert('end','\n')
                self.body.insert('end',value,tag)
        self.body.configure(state='disabled')
        self.body.yview_moveto(ratio)
        self._recolor()

    def _place(self, event=None):
        if not self.visible.get():
            return
        u = self.t.u
        w = min(u(484), self.master.winfo_width()-16)
        h = min(u(234), self.master.winfo_height()-16)
        if min(w,h) > 0 and (self._size != (w,h) or not self.winfo_manager()):
            self._size = w,h
            self.place(relx=1, rely=1, x=-8, y=-8, anchor='se', width=w, height=h)

    def show(self, text):
        self.original = text
        self._write()
        self._place()
