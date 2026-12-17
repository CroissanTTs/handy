"""Handy device names. A label is never a pairing identity or an address."""

from pathlib import Path
from queue import SimpleQueue
import re
from threading import Event, Thread
import tkinter as tk
from tkinter import ttk

from windows import device_names, pc_client, pc_pairing, visuals as v


def local_version(data):
    """Cheap local change detection for names received by another process."""
    try:
        return (Path(data) / device_names.FILE).stat().st_mtime_ns
    except OSError:
        return 0


def watch_local(window, data, refresh):
    """Refresh an already open secondary window after local writes only."""
    previous = local_version(data)

    def poll():
        nonlocal previous, timer
        version = local_version(data)
        if version != previous and window.winfo_viewable() and refresh() is not False:
            previous = version
        timer = window.after(1500, poll)

    def stop(event):
        if event.widget is window:
            window.after_cancel(timer)

    timer = window.after(1500, poll)
    window.bind('<Destroy>', stop, add='+')


def caption(prefs, key, fallback, *, labels=None):
    """An authenticated name takes priority. The private note stays on this computer."""
    if not key:
        return fallback
    shared = device_names.label(prefs.path.parent, key) if labels is None else labels.get(key, '')
    return shared or prefs.label(key) or fallback


def verified_key(pin):
    return 'host:' + pin if isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin) else ''


def launch(operation):
    Thread(target=operation, daemon=True, name='Handy name').start()


class NameSync:
    """One exchange after an authenticated session. Listing cached devices never connects."""

    def __init__(self, hub):
        self.hub = hub
        self.running = {}
        self.waiting = {}
        self.ready = SimpleQueue()
        self.timer = None
        self.dirty = self.closed = False

    def close(self):
        self.closed = True
        if self.timer:
            self.hub.window.after_cancel(self.timer)
        for peer in self.running.values():
            peer.cancel()
        self.running.clear()
        self.waiting.clear()

    def removed(self, address, pin):
        if pin in self.waiting and self.waiting[pin][0] == address:
            del self.waiting[pin]
        peer = self.running.get(pin)
        if peer is not None and peer.address == address:
            peer.cancel()

    def connected(self, address, pin, public_id, *, viewer=None, edited=False):
        """Called only by first-frame / successful listing handlers, or a live session edit."""
        if (self.closed or self.hub.closed or self.hub.known.get(address) != pin
                or not verified_key(pin) or not verified_key(public_id)):
            return
        if pin not in self.running or edited:
            self.waiting[pin] = address, public_id, viewer
            self._start_next()

    def edited(self, key='local'):
        for address, viewer in self.hub.viewers.items():
            peer = viewer.job.peer
            if not viewer.closed and key in ('local', verified_key(peer.fingerprint)):
                self.connected(address, peer.fingerprint, peer.public_id, viewer=viewer, edited=True)

    def _start_next(self):
        for pin in tuple(self.waiting):
            if len(self.running) >= 2:
                break
            if pin in self.running:
                continue
            address, public_id, viewer = self.waiting.pop(pin)
            if self.hub.known.get(address) != pin:
                continue
            if viewer is not None:
                if (self.hub.viewers.get(address) is not viewer or viewer.closed
                        or viewer.job.done.is_set() or viewer.job.peer.fingerprint != pin
                        or viewer.job.peer.public_id != public_id):
                    continue
            peer = self.running[pin] = pc_client.Peer(self.hub.data, address)
            peer.expected_public_id = public_id
            ready = self.ready

            def fetch(peer=peer, pin=pin):
                try:
                    profile = peer.device_name(pin)
                    ready.put((peer, pin, profile))
                except Exception:
                    # Name exchange is optional on older peers. Keep local edits for next time.
                    ready.put((peer, pin, False))

            launch(fetch)
        if self.timer is None and (self.running or self.dirty):
            self.timer = self.hub.window.after(150, self.poll)

    def poll(self):
        self.timer = None
        hub = self.hub
        if self.closed or hub.closed:
            return
        while not self.ready.empty():
            peer, pin, result = self.ready.get()
            if self.running.pop(pin, None) is peer and hub.known.get(peer.address) == pin and result:
                self.dirty = True
                if result.status == 'denied':
                    hub.note.set('对方未接受改名，已恢复对方确认的名称。')
        if self.dirty and not hub.job:
            self.dirty = False
            hub.refresh()  # Reload every saved address for the same pinned host.
        self._start_next()


class Target:
    """Store edits on this computer. No new connection is needed to edit a name."""

    def __init__(self, data, key='local'):
        self.data, self.key, self.profile = data, key, None
        self.cancelled = Event()

    def cancel(self):
        self.cancelled.set()

    def read(self):
        self.profile = None
        if self.key == 'local':
            self.profile = device_names.local(self.data)
        else:
            self.profile = device_names.Profile(device_names.label(self.data, self.key), 0)
        return self.profile

    def save(self, value):
        if (self.cancelled.is_set() or self.profile is None or not self.profile.writable
                or self.profile.status == 'denied'):
            raise pc_client.PeerError()
        name = device_names.normalize(value)
        if self.key == 'local':
            self.profile = device_names.rename_local(self.data, name, self.profile.revision)
        else:
            current = device_names.label(self.data, self.key)
            if current != self.profile.name:
                self.profile = device_names.Profile(current, 0, status='conflict')
            else:
                self.profile = device_names.rename_peer(self.data, self.key, name)
        return self.profile


def edit(root, theme, target, finished, *, identity='', valid=lambda: True):
    """Read first and retain the draft for explicit review after a conflict or failed save."""
    from windows.host_ui import native_bar

    t, u = theme, theme.u
    remote = target.key != 'local'
    title = '修改设备名称' if remote else '本机名称'
    window = tk.Toplevel(root)
    window.title('Handy  ·  ' + title)
    window.transient(root)
    window.configure(bg=v.BASE)
    page = tk.Frame(window, bg=v.BASE, padx=u(24), pady=u(19))
    page.pack(fill='both', expand=True)
    t.label(page, title, 20, v.INK, v.BASE, True).pack(anchor='w')
    if identity:
        t.label(page, identity, 13, v.TEXT, v.BASE, wraplength=u(396)).pack(anchor='w', pady=(u(5), 0))
    t.label(page, '名称先保存在本机，与支持此功能的设备连接时同步。系统主机名保持不变。',
            13, v.MUTED, v.BASE, wraplength=u(396)).pack(anchor='w', pady=(u(8), u(15)))
    draft = tk.StringVar(window)
    entry = ttk.Entry(page, textvariable=draft, font=t.font(15), width=36)
    entry.pack(fill='x')
    feedback = t.label(page, '', 13, v.MUTED, v.BASE, wraplength=u(396))
    feedback.pack(anchor='w', pady=(u(8), u(18)))
    bar = tk.Frame(page, bg=v.BASE)
    bar.pack(fill='x')
    ready = SimpleQueue()
    busy = saved = False
    timer = None

    def stop(event):
        if event.widget is window:
            if timer:
                window.after_cancel(timer)
            target.cancel()

    def close():
        window.destroy()
        finished(saved)

    def run(value=None):
        nonlocal busy, timer
        if busy:
            return
        if not valid():
            feedback.config(text='配对记录已变化，请关闭后重新选择设备。', fg=v.RED)
            entry.state(['disabled'])
            submit.state(['disabled'])
            return
        busy = True
        entry.state(['disabled'])
        submit.state(['disabled'])
        feedback.config(text='正在读取名称…' if value is None else '正在保存…', fg=v.MUTED)

        def work():
            try:
                result = target.read() if value is None else target.save(value)
                ready.put((result, None))
            except Exception as error:
                ready.put((None, error))

        launch(work)
        timer = window.after(45, poll, value)

    def poll(value):
        nonlocal busy, timer, saved
        if ready.empty():
            timer = window.after(45, poll, value)
            return
        busy, timer = False, None
        profile, error = ready.get()
        if not valid():
            feedback.config(text='配对记录已变化，请关闭后重新选择设备。', fg=v.RED)
            return
        submit.state(['!disabled'])
        if error:
            feedback.config(text='暂时无法保存或读取名称，请检查配对记录后重试。' if remote else
                            '暂时无法访问本机名称，请稍后重试。', fg=v.RED)
            submit.config(text='重新读取', command=run)
        elif not profile.writable or profile.status == 'denied':
            draft.set(profile.name)
            feedback.config(text='这台设备只允许查看名称。可在对方设备上修改。', fg=v.MUTED)
            submit.state(['disabled'])
        elif value is not None and profile.status == 'ok':
            saved = True
            close()
        else:
            entry.state(['!disabled'])
            submit.config(text='保存', command=save)
            if profile.status == 'conflict' or (draft.get() and draft.get() != profile.name):
                feedback.config(text=f'当前名称为「{profile.name}」。请核对后再保存。', fg=v.ACCENT)
            else:
                draft.set(profile.name)
                feedback.config(text='可使用 1 至 32 个字符。', fg=v.MUTED)
            entry.focus_set()
            entry.selection_range(0, 'end')

    def save():
        if busy or entry.instate(['disabled']):
            return
        try:
            value = device_names.normalize(draft.get())
        except ValueError as error:
            feedback.config(text=str(error), fg=v.RED)
            return
        run(value)

    submit = t.button(bar, '保存', save, 'Primary.TButton')
    submit.pack(side='right')
    t.button(bar, '取消', close, 'Outline.TButton').pack(side='right', padx=u(8))
    entry.bind('<Return>', lambda _: save())
    window.bind('<Escape>', lambda _: close())
    window.bind('<Destroy>', stop, add='+')
    window.protocol('WM_DELETE_WINDOW', close)
    window.grab_set()
    native_bar(window)
    run()
    return window


def share(root, theme, data, key, identity, finished, *, valid=lambda: True):
    """Pair-specific opt-in. This dialog never requests or expands connection rights."""
    from windows import device_directory
    from windows.host_ui import native_bar

    t, u = theme, theme.u
    window = tk.Toplevel(root, bg=v.BASE)
    window.title('Handy  ·  共享发现')
    window.transient(root)
    page = tk.Frame(window, bg=v.BASE, padx=u(24), pady=u(20))
    page.pack(fill='both', expand=True)
    t.label(page, '共享发现', 20, v.INK, v.BASE, True).pack(anchor='w')
    t.label(page, identity, 14, v.TEXT, v.BASE, wraplength=u(395)).pack(anchor='w', pady=(u(8), u(18)))
    enabled = tk.BooleanVar(window)
    control = ttk.Checkbutton(page, variable=enabled, style='Switch.TCheckbutton', cursor='hand2')
    control.pack(anchor='w')
    enabled.trace_add('write', lambda *_: control.config(text='开启   ' if enabled.get() else '关闭   '))
    t.label(page, '双方都支持并开启后，连接时会交换同意被发现的设备代号和地址。'
            '新设备需要单独配对，不会获得控制或文件权限。',
            13, v.MUTED, v.BASE, wraplength=u(395)).pack(anchor='w', pady=(u(12), u(4)))
    error = t.label(page, '', 13, v.RED, v.BASE, wraplength=u(395))
    error.pack(anchor='w', pady=(0, u(8)))
    bar = tk.Frame(page, bg=v.BASE)
    bar.pack(fill='x')

    def save():
        if not valid():
            error.config(text='配对记录已变化，请关闭后重新选择设备。')
            submit.state(['disabled'])
            return
        try:
            device_directory.set_sharing(data, key, enabled.get())
        except (OSError, ValueError):
            error.config(text='未能保存，请检查设备的配对记录。')
            return
        window.destroy()
        finished()

    submit = t.button(bar, '保存', save, 'Primary.TButton')
    submit.pack(side='right')
    t.button(bar, '取消', window.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
    try:
        enabled.set(device_directory.sharing(data, key))
    except (OSError, ValueError):
        error.config(text='未能读取共享发现设置，请稍后重试。')
        submit.state(['disabled'])
        control.state(['disabled'])
    window.bind('<Escape>', lambda _: window.destroy())
    window.grab_set()
    native_bar(window)
    return window


def candidates(hub):
    """Keep shared discovery separate from saved addresses, LAN scans and active sessions."""
    from windows import device_directory

    excluded = {*hub.local, *hub.known, *hub.viewers, *hub.retries, *pc_pairing.read_map(hub.book)}
    return [item for item in device_directory.discovered(hub.data)
            if device_directory.shareable_ip(item.ip) and item.ip not in excluded]


def directory(hub):
    """The list is local. Only the dedicated Pair button can leave this computer."""
    from windows import device_directory
    from windows.host_ui import native_bar
    from windows.pc_ui import panel, table

    t, u = hub.t, hub.t.u
    window, page = panel(hub.window, '共享发现  ·  未授权', 'trusted')
    window.transient(hub.window)
    header = tk.Frame(page, bg=v.BASE)
    header.pack(fill='x')
    t.label(header, '共享发现  ·  未授权', 21, v.INK, v.BASE, True).pack(side='left')
    t.label(page, '双方在设备设置中开启共享发现后，正式连接时更新列表。'
            '这里的设备未经直接验证，配对前请核对地址和两端安全码。',
            13, v.MUTED, v.BASE, wraplength=u(648)).pack(anchor='w', pady=(u(9), u(18)))
    foot = tk.Frame(page, bg=v.BASE)
    foot.pack(side='bottom', fill='x')
    listing = table(page, ('name', 'address', 'kind'), ('设备代号', '地址', '设备角色'))
    listing.column('address', width=u(216))
    listing.column('kind', width=u(145))
    listing.configure(selectmode='browse')
    items = {}
    field = tk.Frame(foot, bg=v.BASE)
    field.pack(fill='x')
    t.label(field, '本地代号', 14, v.TEXT, v.BASE).pack(side='left', padx=(0, u(10)))
    alias = tk.StringVar(window)
    original = ''
    entry = ttk.Entry(field, font=t.font(14), textvariable=alias)
    entry.pack(side='left', fill='x', expand=True)
    note = t.label(foot, '', 13, v.MUTED, v.BASE, wraplength=u(650))
    note.pack(anchor='w', pady=(u(9), u(15)))
    bar = tk.Frame(foot, bg=v.BASE)
    bar.pack(fill='x')

    def current():
        selection = listing.selection()
        return items.get(selection[0]) if selection else None

    def selected(_event=None):
        nonlocal original
        item = current()
        try:
            original = device_directory.alias(hub.data, item.node) if item else ''
            alias.set(original)
        except (OSError, ValueError):
            item = None
        entry.state(['!disabled' if item else 'disabled'])
        save_button.state(['!disabled' if item else 'disabled'])
        pair_button.state(['!disabled' if item and item.host and not hub.job else 'disabled'])
        if item:
            note.config(text='代号仅在本机显示，清空后保存可恢复原代号。' if item.host else
                        '这台设备仅用作控制端，可以修改本地代号。', fg=v.MUTED)

    def refresh():
        last = current()
        items.clear()
        listing.delete(*listing.get_children())
        note.config(text='暂无共享设备。可在已配对的电脑或「设备与权限」中开启共享发现。', fg=v.MUTED)
        try:
            for item in candidates(hub):
                label = device_directory.alias(hub.data, item.node) or item.name or v.model_name(item.kind)
                row = listing.insert('', 'end', values=(label, item.ip or '—', '可接收连接' if item.host else '仅控制端'))
                items[row] = item
                if last and last.node == item.node:
                    listing.selection_set(row)
            if items and not current():
                listing.selection_set(next(iter(items)))
        except (OSError, ValueError):
            items.clear()
            listing.delete(*listing.get_children())
            note.config(text='暂时无法读取共享发现记录，请稍后刷新。', fg=v.RED)
        selected()

    def refresh_if_idle():
        # A live exchange should not discard the user's unsaved private alias.
        if alias.get() != original or window.focus_get() is entry:
            return False
        refresh()

    def save():
        item = current()
        if item:
            try:
                device_directory.set_alias(hub.data, item.node, alias.get())
                refresh()
            except (OSError, ValueError):
                note.config(text='代号未保存，请检查输入和发现记录。', fg=v.RED)

    def pair():
        item = current()
        if not item or not item.host or hub.closed or hub.job:
            return
        try:
            if not any(other.node == item.node and other.ip == item.ip and other.host for other in candidates(hub)):
                raise ValueError()
        except (OSError, ValueError):
            refresh()
            note.config(text='设备或配对记录已变化，请重新选择。', fg=v.RED)
            return
        window.destroy()
        hub.choose(item.ip)
        hub.start('pair')

    save_button = t.button(field, '保存代号', save)
    save_button.pack(side='right', padx=(u(8), 0))
    pair_button = t.button(bar, '单独配对', pair, 'Primary.TButton')
    pair_button.pack(side='right')
    t.button(bar, '关闭', window.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
    t.button(header, '刷新本地列表', refresh, 'Ghost.TButton', 'refresh-cw').pack(side='right')
    listing.bind('<<TreeviewSelect>>', selected)
    window.bind('<Escape>', lambda _: window.destroy())
    window.grab_set()
    native_bar(window)
    refresh()
    watch_local(window, hub.data, refresh_if_idle)
    return window
