"""Read-only desktop transition. No frame numbers, ACKs, input, or persisted images."""

import ctypes as c
from dataclasses import dataclass, field
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from windows import pc_notice_ui as notices, pc_pairing, visuals as v, window_caption
from windows.pc_controls import fit


class _MemoryStatus(c.Structure):
    _fields_ = [('length', c.c_uint32), ('load', c.c_uint32),
                ('total', c.c_uint64), ('available', c.c_uint64),
                ('remaining', c.c_uint64 * 5)]


def under_pressure():
    """Discard optional previews before competing with the foreground decoder."""
    try:
        state = _MemoryStatus(c.sizeof(_MemoryStatus))
        return bool(c.windll.kernel32.GlobalMemoryStatusEx(c.byref(state))
                    and (state.load >= 92 or state.available < 256 * 1024**2))
    except (AttributeError, OSError):
        return False  # Non-Windows tests. Allocation failures also fall back to plain progress.


def paired(data, address, fingerprint, public_id):
    """Revalidate both ends without creating an identity or starting any network operation."""
    if not fingerprint or not public_id:
        return False
    with pc_pairing.LOCK:
        try:
            return (pc_pairing.read_map(data / 'pc-peers.json').get(address) == fingerprint
                    and pc_pairing.public_id(pc_pairing.identity(data, create=False)) == public_id)
        except (OSError, ValueError, MemoryError, RecursionError):
            return False


def record_revision(data):
    """Monitor parked tabs cheaply. Never use a file timestamp to authorize a resume."""
    try:
        records = (data / 'pc-peers.json', data / 'credentials' / 'pc-client.key')
        return tuple((s.st_ino, s.st_size, s.st_mtime_ns) for s in (path.stat() for path in records))
    except OSError:
        return None


@dataclass(frozen=True, repr=False)
class Binding:
    """The presentation owner must outlive an optional, evictable still."""
    address: str
    port: int
    fingerprint: str
    public_id: str
    platform: str
    control: bool

    @classmethod
    def current(cls, peer, receiver):
        if (getattr(peer, 'temporary', False) or not getattr(peer, 'fingerprint', None)
                or not getattr(peer, 'public_id', None)
                or receiver.platform not in ('macos', 'windows')):
            return None
        return cls(peer.address, peer.port, peer.fingerprint, peer.public_id,
                   receiver.platform, receiver.supports('input'))

    def matches(self, peer, receiver):
        return (self == self.current(peer, receiver)
                and paired(peer.data, self.address, self.fingerprint, self.public_id))


def can_keep_still(receiver):
    """Decide if the application may retain pixels for a pause or reconnect.

    Current Mac desktops can replace a normal picture with a system lock window
    without any distinct privacy signal. The OS can preview an active window
    independently. That never gives this application permission to save a copy.
    """
    return getattr(receiver, 'platform', None) == 'windows' and not getattr(receiver, 'login', False)


@dataclass(frozen=True, repr=False)
class Still:
    """One completed, previously presented canvas. The decoder uses copy-on-write."""
    binding: Binding
    image: Image.Image = field(compare=False)

    @classmethod
    def remember(cls, viewer):
        image = viewer._last_presented
        if (not isinstance(image, Image.Image) or viewer.temporary or getattr(viewer, 'login', False)
                or not can_keep_still(viewer.desktop.receiver) or under_pressure()):
            return None
        binding = viewer._binding
        if (binding is None or binding.address != viewer.address
                or not binding.matches(viewer.job.peer, viewer.desktop.receiver)):
            return None
        try:
            # Keep at most one 1080p-equivalent canvas per parked desktop.
            if image.width * image.height > 1920 * 1080:
                ratio = ((1920 * 1080) / (image.width * image.height)) ** .5
                image = image.resize((max(1, int(image.width * ratio)),
                                      max(1, int(image.height * ratio))), Image.Resampling.BILINEAR)
        except (MemoryError, OSError):
            return None
        return cls(binding, image)

    def matches(self, peer, receiver):
        return can_keep_still(receiver) and self.binding.matches(peer, receiver)


def opening_text(hub, job):
    """Show the target and code only while the peer is waiting for human approval."""
    from windows.pc_ui import STAGES
    phase = job.peer.phase
    if phase == 'pair':
        name = hub.device_label(job.peer.address)
        target = name if name == job.peer.address else f'{name}  ·  {job.peer.address}'
        return '核对安全码', target + '\n' + job.note
    # The worker can advance phase just before replacing the previous note.
    # Never reuse the approval text in any other stage.
    return '正在连接', STAGES.get(phase, '正在准备远程桌面') + '…'


class Curtain:
    """Local Tk overlay, separate from the image item that receives network frames."""

    def __init__(self, parent, theme, cancel, *, still=None, popup=None):
        self.popup = popup
        self.still = still
        self._next_check = 0
        self._compact = self._restoring = False
        self.identity_changed = False
        self._unit = theme.u
        self.photo = self._text = None
        self._redraw = None
        shell = self.shell = tk.Frame(parent, bg=v.BASE, takefocus=False)
        shell.place(x=0, y=0, relwidth=1, relheight=1)
        shell.lift()
        self.image = tk.Label(shell, bg='#101113', bd=0, highlightthickness=0)
        if still is not None:
            self.image.place(x=0, y=0, relwidth=1, relheight=1)
        shell.bind('<Configure>', self._resize)
        u = theme.u
        card = self.card = tk.Frame(shell, bg=v.PANEL, padx=u(20), pady=u(14),
                                    highlightbackground=v.LINE, highlightthickness=1)
        card.place(relx=.5, rely=.5, anchor='center')
        self.title = theme.label(card, '', 17, v.INK, bold=True)
        self.title.grid(row=0, column=0)
        self.detail = theme.label(card, '', 13, v.TEXT, wraplength=u(310))
        self.detail.configure(justify='center')
        self.detail.grid(row=1, column=0, pady=(u(6), u(10)))
        self.progress = ttk.Progressbar(card, mode='indeterminate', length=u(220),
                                        style='Transfer.Horizontal.TProgressbar')
        self.progress.grid(row=2, column=0)
        if not notices.reduced_motion():
            self.progress.start(50)
        self.stop = theme.button(card, '取消', cancel, 'Outline.TButton')
        self.stop.bind('<Escape>', lambda _: cancel() or 'break')
        self.stop.bind('<Tab>', lambda _: 'break')
        self.stop.grid(row=3, column=0, pady=(u(12), 0))

    def show(self, title, detail):
        if self.shell is not None and (title, detail) != self._text:
            self._text = title, detail
            if not self._compact:
                self.title.configure(text=title)
            self.detail.configure(text=detail)

    def restoring(self, note='正在等待新的画面'):
        if not self._restoring:
            self.card.place_configure(relx=.5, rely=1, y=-self._unit(12), anchor='s')
            if isinstance(self.card, tk.Misc):
                def fade(p):
                    self.title.configure(fg=notices.mix(v.PANEL, v.INK, p))
                    self.detail.configure(fg=notices.mix(v.PANEL, v.TEXT, p))
                if self.card.winfo_viewable():
                    notices.animate(self.card, 140, fade)
                else:
                    self.card.bind('<Map>', lambda _: notices.animate(self.card, 140, fade), add='+')
        self._restoring = True
        if self.still is not None:
            note = '上次画面 · 暂不可操作\n' + note
        self.show('正在恢复桌面', note)

    def check_retry(self, data, plan, *, force=False):
        if self.popup is None or self.popup.state() in ('withdrawn', 'iconic'):
            return False
        now = time.monotonic()
        if force or now >= self._next_check:
            self._next_check = now + 1
            if not paired(data, plan.address, plan.fingerprint, plan.public_id):
                self.identity_changed = True
                return False
            if self.still is not None and under_pressure():
                self.discard()
        return True

    def _resize(self, event):
        # In a narrow viewer the canvas can be much shorter than the window.
        # Keep cancellation accessible even with the diagnostics bar visible.
        u = self._unit
        compact = self._restoring and (event.height < u(200) or event.width < u(364))
        if compact != self._compact:
            self._compact = compact
            if compact:
                self.detail.grid_remove()
                self.progress.stop()
                self.progress.grid_remove()
                self.title.configure(text='恢复中 · 暂不可操作')
                self.stop.grid(row=0, column=1, padx=(u(12), 0), pady=0)
            else:
                self.title.configure(text=self._text[0])
                self.detail.grid()
                self.progress.grid()
                if not notices.reduced_motion():
                    self.progress.start(50)
                self.stop.grid(row=3, column=0, padx=0, pady=(u(12), 0))
        if self.still is not None and self._redraw is None:
            self._redraw = self.shell.after_idle(self._draw)

    def _draw(self):
        self._redraw = None
        if self.still is None or self.shell is None:
            return
        bounds = self.shell.winfo_width(), self.shell.winfo_height()
        if min(bounds) < 2:
            return
        image = self.still.image
        size = fit(image.size, bounds)[2:]
        if self.photo is not None and (self.photo.width(), self.photo.height()) == size:
            return
        try:
            scaled = image if size == image.size else image.resize(size, Image.Resampling.BILINEAR)
            self.photo = ImageTk.PhotoImage(scaled, master=self.image)
            self.image.configure(image=self.photo)
        except (MemoryError, OSError, tk.TclError):
            self.discard()

    def discard(self):
        self.still = self.photo = None
        if self.shell is not None:
            self.image.configure(image='')
            self.image.place_forget()
            self.restoring()

    def close(self):
        if self.shell is None:
            return
        if self._redraw is not None:
            self.shell.after_cancel(self._redraw)
            self._redraw = None
        self.progress.stop()
        self.shell.destroy()
        if self.popup is not None:
            self.popup.destroy()
        self.shell = self.popup = self.still = self.photo = self._text = None


def opening(hub, job):
    """Cover the picker rather than exposing a controller before the first complete frame."""
    parent = getattr(hub, 'window', None)
    if not isinstance(parent, tk.Misc):
        return None  # Non-graphical hub.
    from windows.pc_ui import _theme

    def cancel():
        if hub._connecting is screen and hub.job is job:
            hub.cancel()

    window_caption.private_preview(parent)
    screen = Curtain(parent, _theme(parent), cancel)
    screen.shell.bind('<Unmap>', lambda _: cancel())
    screen.show(*opening_text(hub, job))
    screen.stop.focus_set()
    return screen


def resuming(viewer, still):
    if not isinstance(viewer.canvas, tk.Misc):
        return None

    def cancel():
        if viewer._recovery is screen:
            viewer.close()

    screen = Curtain(viewer.canvas, viewer.toolbar.theme, cancel, still=still)
    screen.restoring()
    return screen


def reconnecting(hub, viewer, plan):
    """An independent popup survives a bounded, pinned retry, never an old input owner."""
    if not isinstance(getattr(viewer, 'window', None), tk.Toplevel) or not viewer.foreground:
        return None

    def cancel():
        active = hub.retries.get(plan.address)
        if active and active.screen is screen:
            hub.cancel_retry(plan.address)
            if not hub.closed:
                if not hub.job:
                    hub.note.set('已取消自动重连')
                hub.refresh()

    popup = tk.Toplevel(hub.window)
    popup.title('正在恢复桌面  ·  Handy')
    popup.configure(bg=v.BASE)
    popup.minsize(360, 220)
    popup.geometry(plan.geometry or viewer.window.geometry())
    if plan.full:
        popup.attributes('-fullscreen', True)
    elif plan.maximized:
        popup.state('zoomed')
    window_caption.private_preview(popup)
    still = viewer._still or Still.remember(viewer)
    if still is not None and not still.matches(viewer.job.peer, viewer.desktop.receiver):
        still = None
    screen = Curtain(popup, viewer.toolbar.theme, cancel, still=still, popup=popup)
    popup.protocol('WM_DELETE_WINDOW', cancel)
    screen.restoring()
    screen.stop.focus_set()
    popup.update_idletasks()
    return screen
