"""Tk display window. Opened only once a complete frame is available."""
import queue
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from windows import pc_clipboard, pc_keymap
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer
from windows.pc_controls import Controls, WindowMessages, fit, map_point
from windows.pc_desktop import update_box
from windows.host_ui import FONT, LINE, SOFT, TINT
from windows.pc_ui import BG, CARD, MINT, TEXT, Job, Reconnect, _theme
from windows import visuals as v

SHORTCUTS = (
    ('开始菜单', (0x5b,)), ('切换窗口    Alt + Tab', (0x12, 9)),
    ('显示桌面    Win + D', (0x5b, 68)), ('资源管理器    Win + E', (0x5b, 69)),
    ('运行    Win + R', (0x5b, 82)), ('设置    Win + I', (0x5b, 73)),
    ('输入法    Win + Space', (0x5b, 32)), ('剪贴板历史    Win + V', (0x5b, 86)),
    ('截图    Win + Shift + S', (0x5b, 16, 83)), ('任务管理器    Ctrl + Shift + Esc', (17, 16, 27)),
    ('关闭远端窗口    Alt + F4', (18, 115)), ('菜单键', (93,)), ('Print Screen', (44,)),
)

MAC_SHORTCUTS = (
    ('全选    ⌘ A', (91, 65)), ('复制    ⌘ C', (91, 67)),
    ('粘贴    ⌘ V', (91, 86)), ('撤销    ⌘ Z', (91, 90)),
    ('保存    ⌘ S', (91, 83)), ('切换应用    ⌘ Tab', (91, 9)),
    ('聚焦搜索    ⌘ 空格', (91, 32)), ('切换输入法    Control 空格', (17, 32)),
    ('关闭窗口    ⌘ W', (91, 87)), ('切换全屏    Control ⌘ F', (17, 91, 70)),
)


def traffic_size(value):
    """Decimal application bytes, consistent with the Apple clients."""
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1000 or unit == 'TB':
            number = f'{value:.2f}'.rstrip('0').rstrip('.')
            return f'{number} {unit}'
        value /= 1000


def performance_text(status, stats, rate):
    received, sent = stats['received_bytes'], stats['sent_bytes']
    totals = (f'本次合计 {traffic_size(received + sent)}    收 {traffic_size(received)}    '
              f'发 {traffic_size(sent)}    画面 {traffic_size(stats["media_bytes"])}')
    fps = status.get('fps')
    if type(fps) is not int or not 0 <= fps <= 240:
        fps = '—'
    rates = stats['rates']
    if rates is None:
        speed = '速率采样中…'
        frames = f'发送 {fps}    绘制 {stats["fps"]} 帧/秒'
    else:
        speed = (f'下行 {traffic_size(rates["down"])}/s（画面 {traffic_size(rates["media"])}/s）'
                 f'    上行 {traffic_size(rates["up"])}/s')
        frames = (f'发送 {fps}    解码 {round(rates["decoded"], 1):g}    '
                  f'绘制 {round(rates["presented"], 1):g} 帧/秒')
    pending = f'待发 {stats["pending_commands"]} 条'
    if stats['pending_bytes']:
        pending += f'，待写 {traffic_size(stats["pending_bytes"])}'
    timing = (f'解码 {stats["decode_ms"]} ms    收齐到绘制 {stats["local_ms"]} ms    '
              f'{pending}    待解码 {stats["pending_packets"]} 包    待确认 {stats["pending_paints"]} 帧')
    channel = '    独立输入通道' if stats.get('split_input') else ''
    return '\n'.join((speed, totals, f'{frames}    请求上限 {rate} kbps{channel}', timing))


def pointer_image(scale):
    """Same outline as OfficeDesktopView, rendered once per viewer, hotspot at (0,0)."""
    origin = round(4 * scale)
    size = (round(25 * scale), round(29 * scale))
    texture = Image.new('RGBA', tuple(v*4 for v in size))
    points = []

    def point(x, y):
        points.append((round((origin+x*scale)*4), round((origin+y*scale)*4)))

    def curve(x, y, a, b, end_x, end_y):
        for i in range(13):
            t = i / 12
            u = 1 - t
            point(u*u*x + 2*u*t*a + t*t*end_x, u*u*y + 2*u*t*b + t*t*end_y)

    curve(0, 0, 1.2, -1, 3.2, .6)
    curve(15.2, 10.4, 18.8, 13.5, 14.3, 14.3)
    curve(10.3, 15, 8.9, 15.2, 8, 16.2)
    curve(5, 19.2, 1.1, 23, .6, 17.9)
    curve(-.8, 2.9, -1, .8, 0, 0)
    pen = ImageDraw.Draw(texture)
    pen.line(points, '#0c1924', width=round(3.2*scale*4), joint='curve')
    pen.polygon(points, fill='white')
    return texture.resize(size, Image.Resampling.LANCZOS), origin


class SessionBar(tk.Frame):
    """Keep the commands, their keyboard bindings and menu state across resizes."""
    def __init__(self, window, close, fullscreen):
        super().__init__(window, bg=CARD, padx=6, pady=5)
        self.theme = theme = _theme(window)
        self.buttons = []
        self.density = None
        for style in ('Warning.TButton', 'TButton', 'Quiet.TButton'):
            theme.style.configure('Dense.' + style, font=(FONT, -14))
        self.button('断开', close, style='Warning.TButton', side='right', gap=10)
        self.full = self.button('全屏', fullscreen, style='TButton', side='right')
        self.bind('<Configure>', self._fit)

    def menu(self, title):
        widget = tk.Menubutton(self, text=title + ' ▾', bg=CARD, fg=TEXT, activebackground=LINE,
                               activeforeground=MINT, disabledforeground=v.MUTED, borderwidth=0,
                               relief='flat', cursor='hand2', takefocus=True, highlightthickness=1,
                               highlightbackground=CARD, highlightcolor=MINT, pady=6)
        widget.pack(side='left', padx=1)
        self.buttons.append((widget, title, '', None))
        dropdown = tk.Menu(widget, tearoff=False, font=(FONT, 10),bg=v.MENU,fg=TEXT,
                           activebackground=v.TINT,activeforeground=MINT,disabledforeground=v.MUTED)
        widget.configure(menu=dropdown)
        return dropdown

    def button(self, title, command, *, short=None, style='Quiet.TButton', side='left', gap=1):
        widget = self.theme.button(self, title, command, style)
        widget.pack(side=side, padx=(gap, 1))
        self.buttons.append((widget, title, short, style))
        return widget

    def _fit(self, event):
        # 480 px windows still fit all actions, even when the desktop UI is at 125%.
        size = 2 if event.width >= self.theme.u(750) else int(event.width >= self.theme.u(595))
        if size == self.density:
            return
        self.density = size
        font = self.theme.font(14) if size else (FONT, -14)
        pad = (4, self.theme.u(6), self.theme.u(10))[size]
        for widget, title, short, style in self.buttons:
            if style is None:
                widget.configure(padx=pad, font=font, text=title + (' ▾' if size else '▾'))
            else:
                widget.configure(style=style if size else 'Dense.'+style, padding=(pad+1, 6))
                if short:
                    widget.configure(text=title if size == 2 else short)


class Viewer:
    @property
    def temporary(self):
        return getattr(self.job.peer, 'temporary', False) is True

    def __init__(self, hub, desktop, job, config):
        self.hub, self.desktop, self.job = hub, desktop, job
        self.address, self.config = job.peer.address, dict(config)
        self.window = tk.Toplevel(hub.window)
        platform = {'macos':'Mac', 'windows':'Windows'}.get(desktop.receiver.platform, '远程桌面')
        prefix = '临时访问  ·  ' if self.temporary else ''
        self.window.title(f'{prefix}{platform}  ·  {self.address}  ·  Handy')
        self.window.geometry(f'{min(1280, self.window.winfo_screenwidth()-60)}x{min(820, self.window.winfo_screenheight()-100)}')
        self.window.minsize(480, 270)
        self.window.config(bg=BG)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.closed = self.full = False
        features = self.desktop.receiver
        resume = getattr(job, 'resume', None)
        if resume and resume.geometry:
            self.window.geometry(resume.geometry)
        self.reconnect_option = tk.BooleanVar(self.window, resume is not None)
        self.connected_at = time.monotonic()
        self.interactive = features.supports('input')
        self.resume_wait = bool(resume and self.interactive)
        self.frame_wait = False
        self.engaged = False
        self.keyboard = tk.BooleanVar(self.window, self.interactive and (not resume or resume.keyboard))
        self.layouts = pc_keymap.Layouts(hub.data)
        target = 'macos' if features.platform == 'macos' else 'windows'
        self.controls = Controls(desktop.send, platform=target, mapping=self.layouts.read(target))
        self.key_editor = None
        if resume and self.interactive and resume.mac_keys != self.controls.mac_shortcuts:
            self.controls.set_mac_shortcuts(resume.mac_keys)
        self.mac_keys = tk.BooleanVar(self.window, self.controls.mac_shortcuts)
        self.diagnostics = tk.BooleanVar(self.window, False)
        self.adapt = tk.BooleanVar(self.window, config['adapt'] and features.supports('display-mode'))
        self.mode = tk.StringVar(self.window, config['strategy'])
        self.rate = tk.IntVar(self.window, config['rate_kbps'])
        self.info = tk.StringVar(self.window)
        self.note = tk.StringVar(self.window, '点击画面控制  ·  Ctrl + Alt + Home 释放键盘')
        if self.resume_wait:
            self.note.set('画面已恢复  ·  点击画面继续控制')
        self.clip_job = self.pending_clipboard = None
        self.cross_keys = False
        self.win_next = False
        self.clip_option = tk.BooleanVar(self.window, False)
        self.events = queue.SimpleQueue()
        self.last_status = 0
        self.paint_ack = None
        self.active_until = self.last_move = 0
        self.frame = self.photo = self.rendered = self.pending_move = None
        self.toolbar = header = SessionBar(self.window, self.close, self.fullscreen)
        header.pack(fill='x')
        self.full_button = header.full
        picture = header.menu('画面')
        if features.supports('reconfigure'):
            for title, value in (('自动平衡', 'auto'), ('办公清晰', 'office'), ('视频优先', 'video')):
                if value != 'video' or features.supports('h264'):
                    picture.add_radiobutton(label=title, variable=self.mode, value=value, command=self.configure)
            picture.add_separator()
            for rate in ALLOWED_RATES:
                picture.add_radiobutton(label=f'{rate} kbps', value=rate, variable=self.rate, command=self.configure)
            picture.add_separator()
            if features.supports('display-mode'):
                picture.add_checkbutton(label='远端临时切到 1920 × 1080', variable=self.adapt, command=self.configure)
        else:
            picture.add_command(label=f'已请求 {self.rate.get()} kbps，修改需重新连接', state='disabled')
            picture.add_separator()
        picture.add_checkbutton(label='显示流量与性能详情', variable=self.diagnostics)
        if self.temporary:
            picture.add_command(label='临时访问，断开后需重新申请', state='disabled')
        else:
            picture.add_checkbutton(label='短暂断线时自动重连（最多 3 次）', variable=self.reconnect_option)
        keys = header.menu('键盘')
        keys.add_checkbutton(label='将按键发送到远端', variable=self.keyboard, command=self.route)
        keys.add_command(label='自定义物理键位…', command=self.edit_keys)
        if target == 'macos':
            keys.add_checkbutton(label='本次将左 Ctrl 映射为 ⌘', variable=self.mac_keys,
                                 command=self.change_keys)
        keys.add_command(label='下一组按键附加 Win / ⌘', command=self.arm_win)
        keys.add_separator()
        for platform, shortcuts in (('Windows 快捷键', SHORTCUTS), ('Mac 快捷键', MAC_SHORTCUTS)):
            group = tk.Menu(keys, tearoff=False, font=('Segoe UI', 10))
            keys.add_cascade(label=platform, menu=group)
            for title, codes in shortcuts:
                group.add_command(label=title, command=lambda seq=codes: self.chord(seq))
        clip = header.menu('剪贴板')
        self.clip_keys = '⌘C / ⌘V' if target == 'macos' else 'Ctrl+C / Ctrl+V'
        clip.add_checkbutton(label='跨机 ' + self.clip_keys, variable=self.clip_option, command=self.toggle_clipboard)
        clip.add_separator()
        clip.add_command(label='复制远端选中内容到本机', command=lambda: self.exchange(False, copy=True))
        clip.add_command(label='发送并粘贴到远端', command=lambda: self.exchange(True, True))
        clip.add_command(label='本机复制内容 → 远端剪贴板', command=lambda: self.exchange(True))
        clip.add_command(label='远端复制内容 → 本机剪贴板', command=lambda: self.exchange(False))
        clip.add_separator()
        clip.add_command(label='取消传输', command=self.cancel_clip)
        if self.interactive:
            header.button('组合与语音', self.open_actions, short='操作')
        file_button = header.button('文件传输', self.open_files, short='文件')
        self.computers = header.menu('电脑')
        self.computers.configure(postcommand=self.computer_menu)
        if not self.interactive:
            keys.master.configure(state='disabled')
            self.note.set(self.view_only_note())
        if not self.interactive or not features.supports('clipboard-v1'):
            clip.master.configure(state='disabled')
        if not (features.supports('files-v1') or features.supports('files-v2')):
            file_button.configure(state='disabled')
        footer = tk.Frame(self.window, bg=CARD, padx=10, pady=5)
        footer.pack(side='bottom', fill='x')
        summary = tk.Checkbutton(footer, textvariable=self.info, variable=self.diagnostics, indicatoron=False,
                                 highlightcolor=MINT, highlightbackground=CARD, highlightthickness=1,
                                 relief='flat', offrelief='flat', borderwidth=0, fg=MINT, bg=CARD, cursor='hand2',
                                 activebackground=LINE, activeforeground=MINT, selectcolor=TINT, padx=6, pady=3)
        summary.pack(side='right')
        notice = header.theme.label(footer, color=SOFT, textvariable=self.note)
        notice.pack(side='left', fill='x', expand=True)
        self.canvas = tk.Canvas(self.window, bg='#101113', highlightthickness=0, takefocus=True)
        self.canvas.pack(fill='both', expand=True)
        # Details sit over the picture. Text reflow must not resize the desktop
        # or change the mapping between local and remote pointer coordinates.
        self.metrics = tk.Label(self.canvas, bg=CARD, fg=TEXT, justify='left', anchor='w', padx=12, pady=8,
                                highlightbackground=LINE, highlightthickness=1, cursor='hand2')
        self.metrics.bind('<Button-1>', lambda event: self.diagnostics.set(False))

        def fit_footer(event):
            width = max(300, event.width - 40)
            font = header.theme.font(13) if width >= header.theme.u(600) else (FONT, -12)
            summary.configure(wraplength=width // 2, font=font)
            notice.configure(wraplength=width // 2, font=font)
            self.metrics.configure(wraplength=min(header.theme.u(640), width-18), font=font)

        footer.bind('<Configure>', fit_footer)
        self.diagnostics.trace_add('write', self.show_metrics)
        self.background = self.canvas.create_image(0, 0, anchor='nw')
        pointer, self.tip = pointer_image(header.theme.scale)
        self.pointer = ImageTk.PhotoImage(pointer, master=self.canvas)
        self.marker = self.canvas.create_image(0, 0, image=self.pointer, anchor='nw', state='hidden')
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.events.put, self.canvas, self.key, self.commit)
        self.canvas.bind('<FocusIn>', lambda e: self.focused())
        self.canvas.bind('<FocusOut>', lambda e: self.lost_focus())
        self.canvas.bind('<KeyPress>', lambda e: self.fallback_key(e, True))
        self.canvas.bind('<KeyRelease>', lambda e: self.fallback_key(e, False))
        self.canvas.bind('<Motion>', self.move)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Leave>', lambda e: self.cursor())
        self.canvas.bind('<Enter>', lambda e: self.cursor())
        for number in (1, 2, 3):
            self.canvas.bind(f'<ButtonPress-{number}>', lambda e, n=number: self.click(e, n, True))
            self.canvas.bind(f'<ButtonRelease-{number}>', lambda e, n=number: self.click(e, n, False))
        if not resume:
            self.canvas.focus_set()
        self.timer = self.window.after(1, self.poll)

    def show_metrics(self, *_):
        if not self.diagnostics.get():
            self.metrics.place_forget()
            return
        self.metrics.configure(text=performance_text(self.desktop.status, self.desktop.metrics(), self.rate.get()))
        self.metrics.place(relx=1, rely=1, x=-8, y=-8, anchor='se')

    def computer_menu(self):
        menu = self.computers
        menu.delete(0, 'end')
        menu.add_command(label='连接其他电脑…', command=self.hub.show)
        menu.add_command(label='并排显示', command=self.hub.tile,
                         state='normal' if len(self.hub.viewers) > 1 else 'disabled')
        menu.add_separator()
        for address, viewer in self.hub.viewers.items():
            here = viewer is self
            menu.add_command(label=address + ('  ·  当前' if here else ''),
                             command=lambda v=viewer: self.hub.switch(v),
                             state='disabled' if here else 'normal')

    def current(self):
        return (not self.closed and not self.hub.closed and self.hub.viewers.get(self.address) is self
                and not self.job.done.is_set() and not self.job.peer.cancelled.is_set())

    def open_files(self, paths=None):
        if self.current() and (self.desktop.receiver.supports('files-v1') or self.desktop.receiver.supports('files-v2')):
            self.lost_focus()
            self.hub.files(self.address, paths=paths, expected_pin=self.job.peer.fingerprint,
                           expected_public_id=self.job.peer.public_id)

    def open_actions(self):
        if not self.current() or not self.interactive:
            return
        from windows.pc_actions import open_actions
        self.hub.release_others()
        open_actions(self)

    def action_ready(self, dialog):
        """Only the focused local tool of this exact live window may submit."""
        if (not self.current() or not self.interactive or self.engaged or self.native.enabled
                or self.resume_wait or not self.keyboard.get() or self.clip_job is not None
                or not self.frame or self.desktop.waiting_for_frame or self.frame_wait
                or getattr(dialog, 'master', None) is not self.window):
            return False
        try:
            field = self.window.focus_get()
            return field is not None and field.winfo_toplevel() is dialog
        except (tk.TclError, KeyError):
            return False

    def send_actions(self, dialog, events):
        return self.action_ready(dialog) and self.desktop.send_actions(events)

    def fullscreen(self):
        self.release()
        self.native.close()
        self.full = not self.full
        self.window.attributes('-fullscreen', self.full)
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.events.put, self.canvas, self.key, self.commit)
        self.full_button.config(text='退出全屏' if self.full else '全屏')
        self.canvas.focus_set()
        self.route()

    def configure(self):
        if not self.current():
            return
        if not self.desktop.receiver.supports('reconfigure'):
            self.note.set('对端不支持在连接中修改画面上限，请在下次连接前选择')
            return
        self.release()
        self.config.update(strategy=self.mode.get(), video=self.mode.get() != 'office' and
                           self.desktop.receiver.supports('h264'),
                           adapt=self.adapt.get(), rate_kbps=self.rate.get())
        self.hub.picture_settings[self.address] = self.rate.get(), self.adapt.get()
        if self.hub.selected() == self.address and not self.hub.job:
            self.hub.rate.set(self.rate.get())
            self.hub.adapt.set(self.adapt.get())
        self.desktop.send(dict(self.config))
        self.canvas.focus_set()
        self.route()

    def route(self):
        self.release()
        self.focused()

    def view_only_note(self):
        if not self.config.get('input', True):
            return '仅查看  ·  本次选择了仅显示，需要控制请重新连接'
        return '仅查看  ·  远端未授权键鼠，请在对端的设备权限中开启后重连'

    def focused(self):
        # A click can deliver ButtonPress before FocusIn. Keep that drag held.
        if self.desktop.waiting_for_frame:
            self.native.enabled = False
            self.note.set('正在更新画面，显示新画面后恢复控制')
            return
        if self.resume_wait:
            self.native.enabled = False
            self.note.set('画面已恢复  ·  点击画面继续控制')
            return
        if not self.interactive:
            self.native.enabled = False
            self.note.set(self.view_only_note())
            return
        self.native.enabled = (self.engaged and self.keyboard.get() and self.frame is not None
                               and self.window.focus_get() == self.canvas and self.clip_job is None)
        if self.win_next or self.clip_job:
            return
        mode = '已启用自定义键位' if self.controls.mapping else '控制中'
        self.note.set(mode + '  ·  Ctrl + Alt + Home 释放键盘' if self.native.enabled else
                      ('键盘留在本机  ·  可在“键盘”中切换' if not self.keyboard.get() else '点击画面直接打字'))

    def release(self):
        self.native.enabled = False
        self.pending_move = self.pending_clipboard = None
        self.controls.release()
        self.win_next = False

    def wait_for_display(self):
        if self.frame_wait or not self.desktop.waiting_for_frame:
            return
        self.frame_wait = True
        if self.paint_ack is not None:
            self.window.after_cancel(self.paint_ack)
            self.paint_ack = None
        self.lost_focus(keep_canvas=True)
        self.canvas.itemconfigure(self.marker, state='hidden')
        self.focused()

    def lost_focus(self, *, keep_canvas=False):
        if not keep_canvas:
            self.engaged = False
        self.release()
        if self.clip_job:
            self.cancel_clip()
        elif not self.closed and not keep_canvas and self.interactive:
            self.note.set('点击画面继续控制')

    def arm_win(self):
        if not self.current() or not self.interactive or self.resume_wait or self.desktop.waiting_for_frame:
            return
        self.hub.release_others(self)
        self.keyboard.set(True)
        self.engaged = True
        self.canvas.focus_set()
        self.route()
        self.win_next = True
        self.note.set('下一组按键将附加远端 Win / ⌘')

    def edit_keys(self):
        if not self.current() or not self.interactive or self.resume_wait or self.desktop.waiting_for_frame:
            return
        if self.clip_job:
            self.note.set('请在剪贴板传输结束后切换键位')
            return
        from windows.pc_keymap_ui import KeyboardEditor
        self.lost_focus()
        if self.key_editor is None:
            self.key_editor = KeyboardEditor(self)
        else:
            self.key_editor.window.lift()
            self.key_editor.window.focus_set()

    def save_layout(self, edits):
        target = self.controls.platform
        layout = self.layouts.save(target, edits)
        for viewer in tuple(self.hub.viewers.values()):
            if (viewer.closed or viewer.controls.platform != target or not viewer.interactive):
                continue
            viewer.release()
            viewer.controls.set_mapping(layout)
            viewer.mac_keys.set(viewer.controls.mac_shortcuts)
            viewer.engaged = False
            viewer.note.set('键位已保存  ·  点击画面继续控制')

    def change_keys(self):
        if self.clip_job:
            self.mac_keys.set(self.controls.mac_shortcuts)
            self.note.set('请在剪贴板传输结束后切换键位')
            return
        self.release()
        self.controls.set_mac_shortcuts(self.mac_keys.get())
        self.canvas.focus_set()
        self.focused()

    def toggle_clipboard(self):
        self.cross_keys = self.clip_option.get()
        self.canvas.focus_set()
        self.route()
        self.note.set('已启用跨机复制粘贴' if self.cross_keys else self.clip_keys + ' 仅操作远端剪贴板')

    def key(self, vk, params, down):
        # Invoked inside a Windows message dispatch. Defer Tk operations until poll().
        if hasattr(self, 'native') and not self.native.enabled:
            return
        if not self.controls.accepts(vk):
            return
        if down and vk == 0x24 and self.controls.exit_held():
            self.release()
            self.events.put(None)
            return
        if self.cross_keys and down and not self.win_next:
            action = self.controls.clipboard_action(vk, params)
            if action is not None:
                self.controls.release()
                self.pending_clipboard = ('clipboard', action)
                self.events.put(self.pending_clipboard)
                return
        attach = self.win_next and down and not params & (1 << 30)
        if attach:
            self.win_next = False
        self.controls.key(vk, params, down, with_system=attach)

    def fallback_key(self, event, down):
        if self.native.enabled:
            self.key(event.keycode, 0, down)
            return 'break'

    def chord(self, codes):
        if (not self.current() or not self.interactive or self.clip_job
                or self.resume_wait or self.desktop.waiting_for_frame):
            return
        self.hub.release_others(self)
        self.controls.chord(*codes)
        self.canvas.focus_set()
        self.route()

    def commit(self, event):
        # A Windows IME callback can re-enter the window procedure. Recheck
        # session boundaries without making nested calls into Tk.
        if (self.closed or not self.engaged or not self.interactive or not self.native.enabled
                or not self.frame or self.resume_wait or self.desktop.waiting_for_frame
                or self.clip_job is not None):
            return
        self.desktop.send(event)

    def exchange(self, push, paste=False, copy=False):
        if (not self.current() or not self.interactive or not self.job.peer.fingerprint
                or not self.desktop.receiver.supports('clipboard-v1')
                or self.resume_wait or self.desktop.waiting_for_frame):
            return
        if self.clip_job:
            self.note.set('正在传输剪贴板内容…')
            return
        lock = self.hub.clipboard_lock
        if not lock.acquire(blocking=False):
            self.note.set('上一次剪贴板操作尚未结束，请稍后再试')
            return
        self.canvas.focus_set()
        self.release()
        self.paste, self.copy = paste, copy
        desktop = self.desktop
        modifier = self.controls.shortcut_modifier
        peer = self.job.peer.visit.borrow() if self.temporary else Peer(self.hub.data, self.address)
        peer.expected_pin = self.job.peer.fingerprint
        peer.expected_public_id = self.job.peer.public_id

        def trigger():
            if not peer.cancelled.is_set():
                events = []
                Controls(events.append).chord(modifier, 67)
                desktop.send_actions(events)

        def exchange(job):
            try:
                return pc_clipboard.exchange(peer, push, job.progress, trigger if copy else None)
            finally:
                lock.release()

        try:
            self.clip_job = Job(peer, exchange)
        except Exception:
            lock.release()
            raise

    def cancel_clip(self):
        if self.clip_job:
            self.clip_job.peer.cancel()
            self.clip_job = None
            if not self.closed:
                self.route()
                self.note.set('已取消剪贴板传输')

    def bounds(self):
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def point(self, event):
        if self.interactive and self.frame and not self.desktop.waiting_for_frame:
            return map_point(self.bounds(), self.frame[1].size, event.x, event.y, bool(self.controls.buttons))

    def move(self, event):
        if self.engaged and not self.clip_job and not self.resume_wait and self.window.focus_get() == self.canvas:
            self.pending_move = self.point(event)
            now = time.perf_counter()
            self.active_until = now + .08
            if now - self.last_move >= .004:
                self.flush_move()

    def flush_move(self):
        if self.pending_move is not None:
            x, y = self.pending_move
            self.pending_move = None
            self.last_move = time.perf_counter()
            self.desktop.send(dict(type='move_abs', x=x, y=y))

    def click(self, event, number, down):
        if not self.current():
            return
        point = self.point(event)
        if point is not None:
            if down:
                self.hub.release_others(self)
                if self.clip_job:
                    self.cancel_clip()
            if self.resume_wait:
                if down:
                    # The first click only arms the restored desktop. A previous
                    # drag, key chord or clipboard operation is never replayed.
                    self.resume_wait = False
                    self.engaged = True
                    self.canvas.focus_set()
                    self.focused()
                return
            if down:
                self.engaged = True
                self.canvas.focus_set()
                if not self.native.enabled and self.keyboard.get():
                    self.focused()
            self.pending_move = None
            self.controls.button(number, down, point)

    def wheel(self, event):
        point = self.point(event)
        if (point is not None and self.engaged and not self.clip_job and not self.resume_wait
                and self.window.focus_get() == self.canvas):
            self.pending_move = None
            shift = event.state & 1
            self.desktop.send(dict(type='pointer_wheel', x=point[0], y=point[1],
                                   vertical=0 if shift else event.delta, horizontal=event.delta if shift else 0))

    def cursor(self):
        if not self.frame or self.desktop.waiting_for_frame:
            return
        _, image, (x, y, visible) = self.frame
        # A native menu outside our canvas may not have a Python widget name.
        px, py = self.canvas.winfo_pointerxy()
        inside = (0 <= px - self.canvas.winfo_rootx() < self.canvas.winfo_width()
                  and 0 <= py - self.canvas.winfo_rooty() < self.canvas.winfo_height())
        if not visible or (self.interactive and not self.resume_wait and inside and not self.desktop.status.get('remote_cursor')):
            self.canvas.itemconfigure(self.marker, state='hidden')
            return
        left, top, w, h = fit(image.size, self.bounds())
        x, y = left + x*w/image.width, top + y*h/image.height
        self.canvas.coords(self.marker, x - self.tip, y - self.tip)
        self.canvas.itemconfigure(self.marker, state='normal')

    def paint(self):
        new = False
        try:
            self.frame = self.desktop.frames.get_nowait()
            new = True
        except queue.Empty:
            pass
        self.wait_for_display()
        if not self.frame:
            return
        sequence, image, _ = self.frame
        received = new
        bounds = self.bounds()
        self.desktop.viewport = bounds
        if self.rendered is not image or bounds != self.render_bounds:
            left, top, width, height = fit(image.size, bounds)
            source, scaled = self.desktop.preview
            if image.size == (width, height):
                scaled = image
            elif source is not image or scaled.size != (width, height):
                # First paint or a resize that crossed an in-flight decode.
                scaled = image.resize((width, height), Image.Resampling.BILINEAR)
            if self.photo and (self.photo.width(), self.photo.height()) == scaled.size:
                patch = update_box(image, self.rendered, scaled.size) if bounds == self.render_bounds else None
                if patch is None:
                    self.photo.paste(scaled)
                else:
                    # Replace only the pixels that actually changed. A full
                    # PhotoImage.paste blocks both Tk input and frame ACKs.
                    part = ImageTk.PhotoImage(scaled.crop(patch), master=self.canvas)
                    self.canvas.tk.call(str(self.photo), 'copy', str(part),
                                        '-to', patch[0], patch[1], '-compositingrule', 'set')
            else:
                self.photo = ImageTk.PhotoImage(scaled, master=self.canvas)
                self.canvas.itemconfigure(self.background, image=self.photo)
            if self.rendered is None or self.render_bounds != bounds or self.rendered.size != image.size:
                self.canvas.coords(self.background, left, top)
            self.rendered, self.render_bounds = image, bounds
            new = True
        if new:
            self.cursor()
        if received:
            self.active_until = time.perf_counter() + .08
            # Tk can combine several updates into one redraw. Only the newest
            # confirmed sequence is then visible; its ACK covers older ones.
            if self.paint_ack is not None:
                self.window.after_cancel(self.paint_ack)
            self.paint_ack = self.window.after_idle(self.confirm_paint, sequence)

    def confirm_paint(self, sequence):
        self.paint_ack = None
        if not self.closed and self.desktop.presented(sequence) and self.frame_wait:
            self.frame_wait = False
            self.focused()
            self.cursor()

    def poll(self):
        if self.closed:
            return
        started = time.perf_counter()
        if self.job.done.is_set():
            plan = None
            if (not self.temporary and self.reconnect_option.get() and getattr(self.job, 'retryable', False)
                    and self.job.peer.fingerprint):
                prior = self.job.resume
                attempts = prior.attempts if prior and time.monotonic() - self.connected_at < 60 else 0
                plan = Reconnect(self.address, self.job.peer.fingerprint, dict(self.config),
                                 self.keyboard.get(), self.mac_keys.get(), attempts,
                                 '' if self.full else self.window.geometry(), self.job.peer.public_id)
            self.close(self.job.error or '连接已结束', plan=plan)
            return
        self.wait_for_display()
        while not self.events.empty():
            item = self.events.get()
            if item is None:
                self.keyboard.set(False)
                self.route()
            elif isinstance(item, tuple):
                if (item is self.pending_clipboard and self.engaged and self.cross_keys
                        and self.native.enabled and self.window.focus_get() == self.canvas):
                    self.pending_clipboard = None
                    self.exchange(item[1] == 86, paste=item[1] == 86, copy=item[1] == 67)
            elif isinstance(item, str):
                self.note.set(item)
            elif self.desktop.receiver.supports('files-v1') or self.desktop.receiver.supports('files-v2'):
                self.open_files(paths=item)
            else:
                self.note.set('接收端暂不支持文件传输')
        self.flush_move()
        self.paint()
        job = self.clip_job
        if job:
            self.note.set(job.note)
            if job.done.is_set():
                self.clip_job = None
                if self.paste and not job.error and self.window.focus_get() == self.canvas:
                    self.chord((self.controls.shortcut_modifier,86))
                else:
                    self.route()
                self.note.set(job.error or '剪贴板已同步')
        if self.frame and time.monotonic() - self.last_status > .5:
            status = self.desktop.status
            width, height = self.frame[1].size
            detail = '  ·  未切到 1080p' if self.adapt.get() and (width,height) != (1920,1080) else ''
            limit = self.desktop.receiver.fps_limit
            if limit and limit < 30:
                detail += f'  ·  对端上限 {limit} fps'
            stats = self.desktop.metrics()
            self.info.set(f"{width} × {height}    {self.desktop.codec.upper()}    显示 {stats['fps']} fps{detail}  ▴")
            if self.diagnostics.get():
                self.metrics.configure(text=performance_text(status, stats, self.rate.get()))
            self.last_status = time.monotonic()
        # On Windows a short multi-ms wait commonly rounds up to 15.6 ms.
        # Poll quickly only during activity; an idle desktop uses a longer wait.
        delay = 1 if started < self.active_until or not self.desktop.frames.empty() else 15
        self.timer = self.window.after(delay, self.poll)

    def close(self, reason='已断开远程桌面', *, plan=None):
        if self.closed:
            return
        self.closed = True
        self.window.after_cancel(self.timer)
        if self.paint_ack is not None:
            self.window.after_cancel(self.paint_ack)
        self.cancel_clip()
        self.release()
        self.native.close()
        self.job.peer.cancel()
        self.window.destroy()
        if hasattr(self.hub, 'viewer_closed'):
            self.hub.viewer_closed(self, reason, plan)
