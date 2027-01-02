"""One local canvas owns input. Visible titles never identify a transport."""
from collections import Counter
from hashlib import sha256
import tkinter as tk

from windows import pc_notice_ui, visuals as v


def labels(titles):
    """Stable short suffixes are local display hints, never persisted or used to dial."""
    result, anonymous = {}, set()
    for address, value in titles.items():
        name = ' '.join((value or '').split())
        if not name or name == address:
            name = '电脑'
            anonymous.add(address)
        result[address] = name
    counts = Counter(name.casefold() for name in result.values())
    used = {name.casefold() for ip, name in result.items()
            if ip not in anonymous and counts[name.casefold()] == 1}
    for ip in sorted(titles):
        name = result[ip]
        if ip not in anonymous and counts[name.casefold()] == 1:
            continue
        prefix = name + ' · '
        digest = sha256(ip.encode('utf8')).hexdigest().upper()
        length = 4
        while (prefix + digest[:length]).casefold() in used:
            length += 1
            if length > len(digest):
                digest += '0'
        result[ip] = prefix + digest[:length]
        used.add(result[ip].casefold())
    return result


def fit(label, limit):
    if len(label) <= limit:
        return label
    # Keep any disambiguating suffix visible even in the narrowest tabs.
    return label[:max(1, limit - 6)] + '…' + label[-5:]


def fit_title(label, width, measure):
    """Keep distinguishing suffixes and use the measured width for mixed scripts."""
    if measure(label) <= width:
        return label
    name, _, suffix = label.rpartition(' · ')
    tail = '…'
    if name and len(suffix.strip()) >= 4 and all(c in '0123456789ABCDEF' for c in suffix.strip()):
        tail += suffix.strip()
        if measure(tail) > width:
            return suffix.strip() if measure(suffix.strip()) <= width else ''
        label = name
    if measure(tail) > width:
        return ''
    lo, hi = 0, len(label)
    while lo < hi:
        n = (lo+hi+1)//2
        if measure(label[:n] + tail) <= width:
            lo = n
        else:
            hi = n-1
    return label[:lo] + tail


class SessionTabs(tk.Frame):
    """Use a bounded tab row with overflow, not live thumbnail previews."""
    def __init__(self, parent, hub, viewer=None):
        super().__init__(parent, bg=v.BASE, height=hub.t.u(42))
        self.pack_propagate(False)
        self.hub, self.owner = hub, viewer
        self.signature = None
        self.bind('<Configure>', lambda e: self.update_tabs(e.width))
        self.bind('<Map>', lambda _: self.update_tabs())

    def update_tabs(self, width=None):
        if self.hub.closed or not self.winfo_exists():
            return
        t, u = self.hub.t, self.hub.t.u
        width = width if width is not None else self.winfo_width()
        if width < (1 if self.owner is not None else u(125)):
            return
        titles = [(w, self.hub.device_label(ip)) for ip, w in self.hub.viewers.items() if not w.closed]
        titles.extend((notice, '中断 · ' + notice.caption) for notice in self.hub.interruptions.values())
        active = self.owner
        if active is not None:
            self._controller(width, titles)
            return
        count = max(1, (width - u(167)) // max(1, u(132)))
        size = min(u(216), max(u(74), (width - u(116 if len(titles)<=count else 164)) // max(1, min(count, len(titles)))))
        signature = (v.MODE, tuple(titles), size, count)
        if signature == self.signature:
            return
        self.signature = signature
        for child in self.winfo_children():
            child.destroy()
        self.configure(bg=v.BASE)

        def item(parent, text, cmd, *, selected=False, close=False, bg=None):
            bg = bg or (v.TINT if selected else v.SOFT)
            fg = v.ACCENT if selected else v.TEXT
            return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, cursor='hand2',
                             bd=0, highlightthickness=0, relief='flat', takefocus=True,
                             activebackground=v.TINT, activeforeground=v.ACCENT,
                             padx=0, pady=0, font=t.font(17 if close else 13, selected))

        def pack(button, size, side='left'):
            wrap = tk.Frame(self, width=u(size), bg=v.BASE)
            wrap.pack(side=side, fill='y', padx=(0,u(4)), pady=u(4))
            wrap.pack_propagate(False)
            button(wrap).pack(fill='both', expand=True)

        pack(lambda w: item(w, '设备', self.hub.show, selected=active is None), 60)
        pack(lambda w: item(w, '＋', self.hub.add_session, close=True, bg=v.BASE), 36, 'right')
        visible = titles[:count]
        if active is not None and active not in (w for w,_ in visible):
            chosen = next((pair for pair in titles if pair[0] is active), None)
            if chosen:
                visible = visible[:-1] + [chosen]
        if len(titles) > count:
            pack(lambda w: item(w, '•••', self.hub.session_menu, bg=v.BASE), 40, 'right')
        for viewer, name in visible:
            selected = active is viewer
            tab = tk.Frame(self, width=size-u(4), bg=v.TINT if selected else v.SOFT)
            tab.pack(side='left', fill='y', padx=(0,u(4)), pady=u(4))
            tab.pack_propagate(False)
            failed = isinstance(viewer, pc_notice_ui.Interruption)
            close = self.hub.dismiss_interruption if failed else self.hub.end_viewer
            show = self.hub.show_interruption if failed else self.hub.switch
            item(tab, '×', lambda w=viewer, fn=close: fn(w), selected=selected,
                 close=True).pack(side='right', fill='y', padx=(0,u(6)))
            label = fit(name, max(7, (size-u(37)) // max(1,u(13))))
            item(tab, label, lambda w=viewer, fn=show: fn(w),
                 selected=selected).pack(fill='both', expand=True)


    def _controller(self, width, titles):
        """Reserve the left side of a viewer toolbar for navigation only."""
        t, u = self.hub.t, self.hub.t.u
        owner = self.owner
        if not any(view is owner for view, _ in titles):
            titles.insert(0, (owner, owner.display_name))
        self.master.reserve_tabs(len(titles))
        width -= width % max(1, u(4))
        signature = (v.MODE, tuple(titles), width)
        if self.signature == signature:
            return
        self.signature = signature
        for child in self.winfo_children():
            child.destroy()
        self.configure(bg=v.PANEL)
        multiple = len(titles) > 1
        # Save space for a second named session before collapsing to overflow.
        step = u(4)
        overflow = u(32)
        pair = 2*u(127) + 2*step + (overflow if len(titles) > 2 else 0)
        show_label = width >= (pair + u(70) + u(32) if multiple else u(276))
        home_width = u(70 if show_label else 34)
        add_width = u(32) if width >= u(208) else 0
        if multiple and width-home_width >= pair > width-home_width-add_width:
            add_width = 0
        room = width - home_width - add_width - step*2
        count = max(1, room // u(127))
        if count < len(titles):
            room -= overflow
            count = max(1, room // u(127))
        visible = titles[:count]
        if all(view is not owner for view, _ in visible):
            visible[-1] = next(pair for pair in titles if pair[0] is owner)

        def button(parent, text, title, command, icon=None, *, selected=False, symbol=False):
            color = v.ACCENT if selected else v.TEXT
            image = t.icon(('' if symbol else 'tool-')+icon, color, 16) if icon else ''
            control = tk.Button(parent, text=text, command=command, image=image,
                                compound='none' if symbol else 'left', cursor='hand2',
                                bg=v.PANEL, fg=v.INK if selected else v.TEXT, relief='flat',
                                activebackground=v.HOVER, activeforeground=v.ACCENT, takefocus=True,
                                font=t.font(13, selected), bd=0, highlightthickness=1,
                                highlightbackground=v.PANEL, highlightcolor=v.ACCENT, padx=0, pady=0)
            self.master.hint(control, title)
            return control

        def place(control, x, size):
            control.place(x=x, y=u(7), width=max(1, size), height=u(33))

        place(button(self, '设备', '返回设备列表', self.hub.show, 'monitor-smartphone',
                     symbol=not show_label), 0, home_width)
        x = home_width + step
        if room >= u(44):
            size = min(u(192), room//len(visible))
            for view, name in visible:
                selected = view is owner
                failed = isinstance(view, pc_notice_ui.Interruption)
                show = self.hub.show_interruption if failed else self.hub.switch
                end = self.hub.dismiss_interruption if failed else self.hub.end_viewer
                tab = tk.Frame(self, bg=v.PANEL)
                tab.place(x=x, y=0, width=size-step, relheight=1)
                close = u(24) if multiple and size >= u(100) else 0
                if close:
                    place(button(tab, '关闭', '关闭 '+name, lambda w=view, fn=end: fn(w),
                                 'x', symbol=True), size-step-close, close)
                receiver = getattr(getattr(view, 'desktop', None), 'receiver', None)
                icon = 'laptop' if getattr(receiver, 'platform', '') == 'macos' else 'monitor'
                if failed:
                    icon = 'shield-alert'
                font = t.font(13, selected)
                def measure(value):
                    return self.tk.call('font', 'measure', font, value)
                budget = size-step-close-u(5)
                if budget < u(79) or u(22)+measure(name) > budget >= measure(name):
                    icon = None
                label = fit_title(name, budget-(u(22) if icon else 0), measure)
                place(button(tab, label, name, lambda w=view, fn=show: fn(w), icon,
                             selected=selected), 0, size-step-close)
                if selected:
                    tk.Frame(tab, bg=v.ACCENT).place(x=u(4), rely=1, relwidth=1, width=-u(8),
                                                    height=u(2), anchor='sw')
                x += size
        if len(visible) < len(titles) and width-x >= overflow:
            place(button(self, '更多', '查看所有连接', self.hub.session_menu,
                         'ellipsis', symbol=True), x, overflow)
            x += overflow
        if add_width:
            place(button(self, '添加', '连接其他电脑', self.hub.add_session, 'plus', symbol=True),
                  x, add_width)



class SessionNavigation:
    """Embedded Home and viewers share a single foreground owner on the Tk thread."""
    current_viewer = None
    tab_row = None
    _captions = None

    def viewer_tabs(self, parent, viewer):
        return SessionTabs(parent, self, viewer)

    def device_label(self, address):
        if not address:
            return '电脑'
        if self._captions and address in self._captions:
            return self._captions[address]
        return labels({address: self.details(address)[3]})[address]

    def refresh_tabs(self):
        if self.tab_row is None or self.closed:
            return
        if self.viewers or self.interruptions:
            if not self.tab_row.winfo_manager():
                self.tab_row.pack(before=self.directory, fill='x', pady=(0, self.t.u(10)))
            self.tab_row.update_tabs()
        else:
            self.tab_row.pack_forget()
        for viewer in tuple(self.viewers.values()):
            if not viewer.closed:
                if getattr(viewer, 'tab_bar', None) is not None:
                    viewer.tab_bar.update_tabs()
                viewer.refresh_title()

    def leave_canvas(self, *, hide=True):
        old = self.current_viewer
        if old is not None:
            self.current_viewer = None
            if not old.closed and self.viewers.get(old.address) is old:
                self.release_others()
                old.set_foreground(False)
                if hide and not old.closed:
                    old.window.withdraw()
        self.refresh_tabs()

    def viewer_hidden(self, viewer):
        if self.current_viewer is viewer and not viewer.closed:
            self.leave_canvas(hide=False)

    def switch(self, viewer):
        if self.closed or self.viewers.get(viewer.address) is not viewer or viewer.closed:
            return
        if self.current_viewer is not viewer:
            if getattr(self, 'presence', None):
                self.presence.pause()
            self._pending_notice = None
            if self._notice_dialog is not None:
                self._hide_notice()
            if self._owner_job or self.busy_offer:
                self._clear_offer()
            # A foreground choice supersedes a retry still queued on a failed tab.
            for address in tuple(self.retries):
                self.cancel_retry(address)
            if self.job and self.tab_row is not None:
                self.cancel()
            self.leave_canvas()
            self.current_viewer = viewer
            viewer.set_foreground(True)
        if not viewer.closed:
            viewer.window.deiconify()
            viewer.window.lift()
            viewer.canvas.focus_set()
            self.refresh_tabs()

    def end_viewer(self, viewer):
        if not self.closed and self.viewers.get(viewer.address) is viewer and not viewer.closed:
            viewer.close()

    def viewer_closed(self, viewer, reason, plan=None):
        if self.viewers.get(viewer.address) is not viewer:
            return
        active = self.current_viewer is viewer
        if active:
            self.current_viewer = None
        # Never let a dormant session's reconnect job replace a different tab.
        super().viewer_closed(viewer, reason, plan if active else None)
        if active and not self.closed and not plan:
            self.show()

    def add_session(self):
        self.show()
        self.add_address()

    def session_menu(self):
        from windows.devices_ui import menu_at
        active = self.current_viewer
        anchor = active.tab_bar if active else self.tab_row
        options = []
        for ip, entry in self.viewers.items():
            marker = '✓  ' if entry is active else '    '
            options.append((marker + self.device_label(ip), lambda w=entry: self.switch(w)))
        for notice in self.interruptions.values():
            options.append(('中断 · ' + notice.caption, lambda n=notice: self.show_interruption(n)))
        menu_at(anchor, options)
