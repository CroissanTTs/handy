"""A-058 local notices and short control animations. No frame or input interpolation.

See docs/collaboration/handy-design-v2.md and handy-design-v2.html#v80-end.
"""
import ctypes
from dataclasses import dataclass
import socket
import time
import tkinter as tk

from windows import pc_client as pc, pc_pairing, visuals as v


def reduced_motion():
    """Respect Windows' Animate controls and elements inside windows preference."""
    enabled = ctypes.c_int()
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    except (AttributeError, OSError):
        return True
    return not (ok and enabled.value)


def animate(widget, duration, paint):
    """One interruptible ease-out. No periodic callback survives the transition."""
    previous = getattr(widget, '_motion_timer', None)
    if previous:
        widget.after_cancel(previous)
        widget._motion_timer = None
    if not duration or reduced_motion() or not widget.winfo_viewable():
        paint(1.)
        return
    if not hasattr(widget, '_motion_bound'):
        def stop(event):
            timer = getattr(widget, '_motion_timer', None)
            if event.widget is widget and timer:
                widget.after_cancel(timer)
                widget._motion_timer = None
        widget.bind('<Destroy>', stop, add='+')
        widget._motion_bound = True
    start = time.monotonic()

    def tick():
        widget._motion_timer = None
        progress = min(1., (time.monotonic() - start) * 1000 / duration)
        if not widget.winfo_viewable():
            progress = 1.
        paint(1 - (1 - progress) ** 3)
        if progress < 1.:
            widget._motion_timer = widget.after(16, tick)
    tick()


def _insets(width, height, progress):
    # The generated border is drawn at 3x. Round there rather than to
    # whole screen pixels: a 40px-high button moves just half a pixel.
    return tuple(round(3 * side * .0125 * progress) for side in (width, height))


def _pressed_skin(theme, base, x, y):
    """Shrink only the nine-slice face. Native focus, label and hit rectangle stay put."""
    from PIL import Image, ImageDraw, ImageTk

    root, style = theme.root, theme.style
    if not hasattr(root, '_handy_press_faces'):
        root._handy_press_faces = {}
    tag = f'Press{v.MODE}{x}x{y}r{theme.u(9)}.{base}'
    if tag in root._handy_press_faces:
        return tag
    radius = theme.u(9)
    side = radius * 2 + 40
    tile = Image.new('RGBA', (side * 3, side * 3))
    color = v.ACTIVE if base == 'Outline.TButton' else v.ACCENT_HOVER
    ImageDraw.Draw(tile).rounded_rectangle(
        (x, y, side * 3 - 1 - x, side * 3 - 1 - y), radius * 3, str(color))
    image = ImageTk.PhotoImage(tile.resize((side, side), Image.Resampling.LANCZOS), master=root)
    element = 'Face.' + tag
    style.element_create(element, 'image', image, width=1, height=1, padding=0,
                         border=radius + (max(x, y) + 2)//3 + 1, sticky='nsew')
    # Only substitute the outer surface, keeping the original native layout.
    style.layout(tag, [(element, style.layout(base)[0][1])])
    root._handy_press_faces[tag] = image
    return tag


def press_feedback(button, theme):
    """Apple 80 primary actions. Leave ttk's command and mouse capture untouched."""
    base = str(button.cget('style'))
    progress = 0.

    def move(down):
        nonlocal progress
        if down and button.instate(['disabled']):
            return
        start, end = progress, float(down)
        width, height = button.winfo_width(), button.winfo_height()
        if (not button.winfo_viewable() or reduced_motion()
                or width > theme.u(512) or height > theme.u(112)):
            end = 0.  # ttk still changes brightness in the pressed state.

        def draw(t):
            nonlocal progress
            progress = start + (end-start)*t
            x, y = _insets(width, height, progress)
            face = _pressed_skin(theme, base, x, y) if x or y else base
            if str(button.cget('style')) != face:
                button.configure(style=face)

        animate(button, 100 if end != start and button.winfo_viewable() else 0, draw)

    def release(_):
        if progress or getattr(button, '_motion_timer', None):
            move(False)

    for event in ('<ButtonPress-1>', '<KeyPress-space>'):
        button.bind(event, lambda _: move(True), add='+')
    for event in ('<ButtonRelease-1>', '<KeyRelease-space>', '<Leave>', '<FocusOut>', '<Unmap>'):
        button.bind(event, release, add='+')


def mix(start, end, amount):
    start, end = str(start), str(end)
    if amount >= 1:
        return end
    def channel(i):
        a, b = int(start[i:i+2], 16), int(end[i:i+2], 16)
        return round(a + (b - a) * amount)
    return '#%02x%02x%02x' % tuple(channel(i) for i in (1, 3, 5))


def status(label, text, color):
    key = text, str(color)
    if getattr(label, '_status_key', None) == key:
        return
    old, background = label.cget('text'), label.cget('bg')
    label._status_key = key
    if old and old != text:
        prior = label.cget('fg')
        def transition(p):
            if p < .4:
                label.configure(fg=mix(prior, background, p / .4))
            else:
                label.configure(text=text, fg=mix(background, color, (p - .4) / .6))
        animate(label, 140, transition)
    else:
        animate(label, 0, lambda _: label.configure(text=text, fg=color))


def foreground(window):
    try:
        focus = window.focus_get()
        return (window.winfo_viewable() and window.grab_current() is None
                and focus is not None and focus.winfo_toplevel() is window)
    except (KeyError, tk.TclError):
        # A native menu or a ttk combobox popdown need not be a Python widget.
        return False


def cause(error):
    """Use typed evidence only. Never copy server strings into a desktop alert."""
    if isinstance(error, pc.DesktopReplaced):
        return 'replaced'
    if isinstance(error, pc.DesktopEnded):
        return 'ended'
    if isinstance(error, pc.IdentityChanged):
        return 'identity'
    if isinstance(error, (pc.AccessRevoked, pc.AuthorizationRequired)):
        return 'permission'
    if isinstance(error, pc.HostLocked):
        return 'locked'
    if isinstance(error, pc.SessionBusy):
        return 'busy'
    if isinstance(error, (TimeoutError, socket.gaierror, ConnectionError)):
        return 'network'
    if isinstance(error, pc.StreamLost):
        # An EOF cannot tell us who ended a connection.
        return 'transport'
    return 'unknown'


def target_label(address, name):
    name = pc_pairing.desktop_owner_name(v.clean(name))
    if not name or name == address or address in name:
        return '这台电脑'
    return f'「{name}」'


@dataclass(frozen=True, repr=False, eq=False)
class Interruption:
    """A failed tab retains only its target, classification and optional pinned plan."""
    address: str
    target: str
    reason: str
    plan: object = None
    exhausted: bool = False

    @property
    def caption(self):
        return self.target.removeprefix('「').removesuffix('」')

    @property
    def retryable(self):
        return self.plan is not None and self.reason in ('network', 'transport', 'unknown')

    @property
    def explanation(self):
        target = self.target
        retry = '，自动重连未成功。' if self.exhausted else '。'
        return {
            'replaced': f'另一台设备已接管{target}的桌面连接。',
            'ended': f'{target}已结束桌面连接。',
            'identity': f'{target}的设备身份或配对记录已变化，请核对后再连接。',
            'permission': f'访问{target}的权限已变化，请联系机主核对授权。',
            'locked': f'{target}的桌面受保护，请稍后再试。',
            'busy': f'{target}正在使用中，请稍后再试。',
            'network': (f'与{target}的网络连接中断' + retry if self.exhausted else f'当前网络无法连接到{target}。'),
            'transport': f'与{target}的连接已断开' + retry,
        }.get(self.reason, f'与{target}的桌面连接已中断，原因未知' + retry)


def occupancy(target, reason, owner=None):
    if reason in ('desktop_active', 'desktop_paused'):
        safe_name = pc_pairing.desktop_owner_name(owner)
        source = f'「{safe_name}」' if safe_name and safe_name != '另一台设备' else '另一台设备'
        action = (f'在后台保留了{target}的桌面连接' if reason == 'desktop_paused'
                  else f'正在控制{target}')
        return source + action + ('。继续将断开它的桌面连接。' if owner else '。请稍后重试。')
    return {
        'controller_active': f'另一台设备正在使用{target}的键盘和鼠标。',
        'approval_pending': f'{target}正在处理另一个连接请求。',
        'temporary_access': f'{target}正在进行临时访问。',
        'transfer_active': f'{target}正在传输文件，请稍后重试。',
        'desktop_transition': f'{target}正在切换连接，请稍后重试。',
        'host_locked': f'{target}的桌面受保护，暂时无法接入。',
    }.get(reason, f'{target}目前正忙，请稍后重新连接。')


class Notice(tk.Toplevel):
    """A local, keyboard-accessible sheet. A background tab never creates one."""

    def __init__(self, parent, theme, title, text, cancel, action=None, confirm=None):
        super().__init__(parent, bg=v.PANEL)
        self.withdraw()
        self.title(title + '  ·  Handy')
        self.transient(parent)
        self.resizable(False, False)
        self.protocol('WM_DELETE_WINDOW', cancel)
        self.bind('<Escape>', lambda _: cancel() or 'break')
        u = theme.u
        width = min(u(396), max(u(250), parent.winfo_width() - u(24)), self.winfo_screenwidth() - 32)
        pad = u(21 if width > u(330) else 13)
        self.configure(padx=pad, pady=u(19))
        theme.label(self, title, 20, v.INK, v.PANEL, True).pack(fill='x')
        self.explanation = theme.label(self, text, 15, v.TEXT, v.PANEL, wraplength=width - 2 * pad)
        self.explanation.pack(fill='x', pady=(u(10), u(21)))
        actions = tk.Frame(self, bg=v.PANEL)
        actions.pack(fill='x')
        self.back = theme.button(actions, '返回', cancel, 'Outline.TButton')
        press_feedback(self.back, theme)
        self.back.pack(side='left', fill='x', expand=True)
        self.back.bind('<Return>', lambda _: self.back.invoke() or 'break')
        self.primary = None
        if action:
            def choose():
                if not self.primary.instate(['disabled']):
                    self.primary.state(['disabled'])
                    confirm()
            self.primary = theme.button(actions, action, choose, 'Primary.TButton')
            press_feedback(self.primary, theme)
            self.primary.pack(side='right', fill='x', expand=True, padx=(u(10), 0))
        self.update_idletasks()
        if not self.winfo_exists() or not parent.winfo_viewable():
            return
        height = self.winfo_reqheight()
        center_x = parent.winfo_rootx() + parent.winfo_width() // 2
        center_y = parent.winfo_rooty() + parent.winfo_height() // 2

        # Shade just the owning window. The video canvas and other tabs stay untouched.
        shade = tk.Toplevel(self, bg='#101114')
        shade.withdraw()
        shade.overrideredirect(True)
        shade.transient(parent)
        shade.geometry(f'{parent.winfo_width()}x{parent.winfo_height()}+{parent.winfo_rootx()}+{parent.winfo_rooty()}')
        shade.attributes('-alpha', 0.)
        shade.bind('<Map>', lambda _: animate(shade, 140, lambda p: shade.attributes('-alpha', .45 * p)))
        shade.deiconify()

        def present(p):
            scale = .97 + .03 * p
            w, h = round(width * scale), round(height * scale)
            self.geometry(f'{w}x{h}+{center_x-w//2}+{center_y-h//2}')
            self.attributes('-alpha', p)

        self.bind('<Map>', lambda e: animate(self, 180, present) if e.widget is self else None, add='+')
        present(1. if reduced_motion() else 0.)
        self.deiconify()
        self.lift(shade)
        self.grab_set()
        self.back.focus_set()
