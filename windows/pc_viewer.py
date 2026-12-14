"""Tk display window. Opened only once a complete frame is available."""
import queue
import time
import tkinter as tk

from PIL import Image, ImageTk

from windows import pc_clipboard
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer
from windows.pc_controls import Controls, WindowMessages, fit, map_point
from windows.pc_desktop import update_box
from windows.pc_ui import BG, CARD, MINT, TEXT, Job, Reconnect, button, line, row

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
    return '\n'.join((speed, totals, f'{frames}    请求上限 {rate} kbps', timing))


def menu(parent, title):
    widget = tk.Menubutton(parent, text=title + ' ▾', bg='#203653', fg=TEXT, activebackground='#304c70',
                           activeforeground=MINT, relief='flat', padx=10, pady=8, font=('Segoe UI', 10))
    widget.pack(side='left', padx=(0, 6))
    dropdown = tk.Menu(widget, tearoff=False, font=('Segoe UI', 10))
    widget.config(menu=dropdown)
    return dropdown


class Viewer:
    def __init__(self, hub, desktop, job, config):
        self.hub, self.desktop, self.job = hub, desktop, job
        self.address, self.config = job.peer.address, dict(config)
        self.window = tk.Toplevel(hub.window)
        self.window.title(self.address + '  ·  LAN Remote')
        self.window.geometry(f'{min(1280, self.window.winfo_screenwidth()-60)}x{min(820, self.window.winfo_screenheight()-100)}')
        self.window.minsize(760, 420)
        self.window.config(bg=BG)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.closed = self.full = False
        features = self.desktop.receiver
        resume = getattr(job, 'resume', None)
        self.reconnect_option = tk.BooleanVar(self.window, resume is not None)
        self.connected_at = time.monotonic()
        self.interactive = features.supports('input')
        self.resume_wait = bool(resume and self.interactive)
        self.frame_wait = False
        self.keyboard = tk.BooleanVar(self.window, self.interactive and (not resume or resume.keyboard))
        self.mac_keys = tk.BooleanVar(self.window, resume.mac_keys if resume else features.platform == 'macos')
        self.diagnostics = tk.BooleanVar(self.window, False)
        self.adapt = tk.BooleanVar(self.window, config['adapt'] and features.supports('display-mode'))
        self.mode = tk.StringVar(self.window, config['strategy'])
        self.rate = tk.IntVar(self.window, config['rate_kbps'])
        self.info = tk.StringVar(self.window)
        self.note = tk.StringVar(self.window, '点击画面控制  ·  Ctrl + Alt + Home 释放键盘')
        if self.resume_wait:
            self.note.set('画面已恢复  ·  点击画面继续控制')
        self.clip_job = None
        self.cross_keys = False
        self.win_next = False
        self.clip_option = tk.BooleanVar(self.window, False)
        self.events = queue.SimpleQueue()
        self.controls = Controls(desktop.send)
        self.controls.set_mac_shortcuts(self.mac_keys.get())
        self.last_status = 0
        self.paint_ack = None
        self.active_until = self.last_move = 0
        self.frame = self.photo = self.rendered = self.pending_move = None
        header = tk.Frame(self.window, bg=CARD, padx=10, pady=8)
        header.pack(fill='x')
        button(header, '断开', self.close, side='right')
        self.full_button = button(header, '全屏', self.fullscreen, side='right')
        picture = menu(header, '画面')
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
        picture.add_checkbutton(label='短暂断线时自动重连（最多 3 次）', variable=self.reconnect_option)
        keys = menu(header, '键盘')
        keys.add_checkbutton(label='将按键发送到远端', variable=self.keyboard, command=self.route)
        keys.add_checkbutton(label='控制 Mac 时将左 Ctrl 映射为 ⌘', variable=self.mac_keys,
                             command=self.change_keys)
        keys.add_command(label='下一组按键附加 Win / ⌘', command=self.arm_win)
        keys.add_separator()
        for platform, shortcuts in (('Windows 快捷键', SHORTCUTS), ('Mac 快捷键', MAC_SHORTCUTS)):
            group = tk.Menu(keys, tearoff=False, font=('Segoe UI', 10))
            keys.add_cascade(label=platform, menu=group)
            for title, codes in shortcuts:
                group.add_command(label=title, command=lambda seq=codes: self.chord(seq))
        text_button = button(header, '输入文字', self.text_box)
        clip = menu(header, '剪贴板')
        clip.add_checkbutton(label='跨机 Ctrl+C / Ctrl+V', variable=self.clip_option, command=self.toggle_clipboard)
        clip.add_separator()
        clip.add_command(label='复制远端选中内容到本机', command=lambda: self.exchange(False, copy=True))
        clip.add_command(label='发送并粘贴到远端', command=lambda: self.exchange(True, True))
        clip.add_command(label='本机复制内容 → 远端剪贴板', command=lambda: self.exchange(True))
        clip.add_command(label='远端复制内容 → 本机剪贴板', command=lambda: self.exchange(False))
        clip.add_separator()
        clip.add_command(label='取消传输', command=self.cancel_clip)
        file_button = button(header, '文件', lambda: self.hub.files(self.address))
        if not self.interactive:
            keys.master.configure(state='disabled')
            text_button.state(['disabled'])
            self.note.set('仅查看  ·  远端尚未允许键鼠控制')
        if not self.interactive or not features.supports('clipboard-v1'):
            clip.master.configure(state='disabled')
        if not features.supports('files-v1'):
            file_button.state(['disabled'])
        footer = tk.Frame(self.window, bg=CARD, padx=12, pady=6)
        footer.pack(side='bottom', fill='x')
        details = line(footer, '', 10, MINT, textvariable=self.info)
        details.pack(side='right')
        notice = line(footer, '', textvariable=self.note)
        notice.pack(side='left', fill='x', expand=True)

        def fit_footer(event):
            # Long performance details must not displace the control state.
            width = max(300, event.width - 34)
            details.configure(wraplength=2 * width // 3)
            notice.configure(wraplength=width // 3)

        footer.bind('<Configure>', fit_footer)
        self.canvas = tk.Canvas(self.window, bg='#030710', highlightthickness=0, takefocus=True)
        self.canvas.pack(fill='both', expand=True)
        self.background = self.canvas.create_image(0, 0, anchor='nw')
        self.marker = self.canvas.create_polygon(0,0,0,0,0,0, fill=MINT, outline=BG, width=2, state='hidden')
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.events.put, self.canvas, self.key)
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
        self.canvas.focus_set()
        self.timer = self.window.after(1, self.poll)

    def fullscreen(self):
        self.release()
        self.native.close()
        self.full = not self.full
        self.window.attributes('-fullscreen', self.full)
        self.window.update_idletasks()
        self.native = WindowMessages(self.window, self.events.put, self.canvas, self.key)
        self.full_button.config(text='退出全屏' if self.full else '全屏')
        self.canvas.focus_set()
        self.route()

    def configure(self):
        if not self.desktop.receiver.supports('reconfigure'):
            self.note.set('对端不支持在连接中修改画面上限，请在下次连接前选择')
            return
        self.release()
        self.config.update(strategy=self.mode.get(), video=self.mode.get() != 'office' and
                           self.desktop.receiver.supports('h264'),
                           adapt=self.adapt.get(), rate_kbps=self.rate.get())
        self.hub.rate.set(self.rate.get())
        self.desktop.send(dict(self.config))
        self.canvas.focus_set()
        self.route()

    def route(self):
        self.release()
        self.focused()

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
            self.note.set('仅查看  ·  远端尚未允许键鼠控制')
            return
        self.native.enabled = (self.keyboard.get() and self.window.focus_get() == self.canvas
                               and self.clip_job is None)
        if self.win_next or self.clip_job:
            return
        mode = '左 Ctrl → ⌘，右 Ctrl → Control' if self.controls.mac_shortcuts else '控制中'
        self.note.set(mode + '  ·  Ctrl + Alt + Home 释放键盘' if self.native.enabled else
                      ('键盘留在本机  ·  可在“键盘”中切换' if not self.keyboard.get() else '点击画面控制'))

    def release(self):
        self.native.enabled = False
        self.pending_move = None
        self.controls.release()
        self.win_next = False

    def wait_for_display(self):
        if self.frame_wait or not self.desktop.waiting_for_frame:
            return
        self.frame_wait = True
        if self.paint_ack is not None:
            self.window.after_cancel(self.paint_ack)
            self.paint_ack = None
        self.lost_focus()
        self.canvas.itemconfigure(self.marker, state='hidden')
        self.focused()

    def lost_focus(self):
        self.release()
        if self.clip_job and (self.paste or self.copy):
            self.cancel_clip()

    def arm_win(self):
        if self.resume_wait or self.desktop.waiting_for_frame:
            return
        self.keyboard.set(True)
        self.canvas.focus_set()
        self.route()
        self.win_next = True
        self.note.set('下一组按键将附加远端 Win / ⌘')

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
        self.note.set('已启用跨机复制粘贴' if self.cross_keys else 'Ctrl+C / Ctrl+V 仅操作远端剪贴板')

    def key(self, vk, params, down):
        # Invoked inside a Windows message dispatch. Defer Tk operations until poll().
        keys = self.controls.keys.values()
        if down and vk == 0x24 and any(k in keys for k in (17,162,163)) and any(k in keys for k in (18,164,165)):
            self.release()
            self.events.put(None)
            return
        if (self.cross_keys and down and vk in (67,86) and keys and
                (not self.controls.mac_shortcuts or 0x5b in self.controls.keys) and
                all(k in (17,162,163) for k in keys) and not self.win_next):
            self.controls.release()
            self.events.put(('clipboard', vk))
            return
        if self.win_next and down:
            self.win_next = False
            if self.controls.wire_code(vk, params) != 0x5b:
                self.controls.keys[0x5b] = 0x5b
                self.desktop.send(dict(type='key', code=0x5b, down=True))
        self.controls.key(vk, params, down)
        if not down and self.controls.keys.get(0x5b) == 0x5b and vk not in (16,17,18, *range(160,166)):
            self.controls.keys.pop(0x5b)
            self.desktop.send(dict(type='key', code=0x5b, down=False))

    def fallback_key(self, event, down):
        if self.native.enabled:
            self.key(event.keycode, 0, down)
            return 'break'

    def chord(self, codes):
        if self.resume_wait or self.desktop.waiting_for_frame:
            return
        self.controls.chord(*codes)
        self.canvas.focus_set()
        self.route()

    def text_box(self):
        if self.resume_wait or self.desktop.waiting_for_frame:
            return
        self.release()
        popup = tk.Toplevel(self.window)
        popup.title('发送文字')
        popup.config(bg=CARD, padx=16, pady=14)
        popup.transient(self.window)
        line(popup, '使用本机输入法编辑，确认后输入到远端当前光标位置。').pack(anchor='w')
        entry = tk.Text(popup, width=52, height=7, bg=BG, fg=TEXT, insertbackground=MINT,
                        font=('Segoe UI', 11), wrap='word', padx=8, pady=8, relief='flat')
        entry.pack(pady=12)
        def submit():
            from windows.office_input import validate_input
            if self.desktop.waiting_for_frame:
                error.config(text='画面正在更新，请稍后再发送')
                return
            try:
                value = validate_input(dict(type='text', text=entry.get('1.0', 'end-1c')))
            except ValueError as exc:
                error.config(text=str(exc))
                return
            self.desktop.send(value)
            popup.destroy()
            self.canvas.focus_set()
        actions = row(popup)
        button(actions, '发送', submit, True, 'right')
        error = line(actions, '', color=MINT)
        error.pack(side='left')
        popup.bind('<Control-Return>', lambda e: submit())
        popup.bind('<Escape>', lambda e: popup.destroy())
        entry.focus_set()

    def exchange(self, push, paste=False, copy=False):
        if self.resume_wait or self.desktop.waiting_for_frame:
            return
        if self.clip_job:
            self.note.set('正在传输剪贴板内容…')
            return
        self.canvas.focus_set()
        self.release()
        self.paste, self.copy = paste, copy
        send = self.desktop.send
        modifier = self.controls.shortcut_modifier
        trigger = (lambda: Controls(send).chord(modifier, 67)) if copy else None
        self.clip_job = Job(Peer(self.hub.data, self.address),
                            lambda job: pc_clipboard.exchange(job.peer, push, job.progress, trigger))

    def cancel_clip(self):
        if self.clip_job:
            self.clip_job.peer.cancel()
            self.clip_job = None
            self.route()
            self.note.set('已取消剪贴板传输')

    def bounds(self):
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def point(self, event):
        if self.interactive and self.frame and not self.desktop.waiting_for_frame:
            return map_point(self.bounds(), self.frame[1].size, event.x, event.y, bool(self.controls.buttons))

    def move(self, event):
        if not self.resume_wait and self.window.focus_get() == self.canvas:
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
        point = self.point(event)
        if point is not None:
            if self.resume_wait:
                if down:
                    # The first click only arms the restored desktop. A previous
                    # drag, key chord or clipboard operation is never replayed.
                    self.resume_wait = False
                    self.canvas.focus_set()
                    self.focused()
                return
            if down:
                self.canvas.focus_set()
                if not self.native.enabled and self.keyboard.get():
                    self.focused()
            self.pending_move = None
            self.controls.button(number, down, point)

    def wheel(self, event):
        point = self.point(event)
        if point is not None and not self.resume_wait and self.window.focus_get() == self.canvas:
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
        self.canvas.coords(self.marker, x,y, x+2,y+19, x+7,y+14, x+11,y+21, x+15,y+19, x+11,y+12, x+18,y+11)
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
        started = time.perf_counter()
        if self.job.done.is_set():
            plan = None
            if (self.reconnect_option.get() and getattr(self.job, 'retryable', False)
                    and self.job.peer.fingerprint):
                prior = self.job.resume
                attempts = prior.attempts if prior and time.monotonic() - self.connected_at < 60 else 0
                plan = Reconnect(self.address, self.job.peer.fingerprint, dict(self.config),
                                 self.keyboard.get(), self.mac_keys.get(), attempts)
            self.close(self.job.error or '连接已结束')
            if plan:
                self.hub.reconnect(plan)
            return
        self.wait_for_display()
        while not self.events.empty():
            item = self.events.get()
            if item is None:
                self.keyboard.set(False)
                self.route()
            elif isinstance(item, tuple):
                if self.window.focus_get() == self.canvas:
                    self.exchange(item[1] == 86, paste=item[1] == 86, copy=item[1] == 67)
            elif isinstance(item, str):
                self.note.set(item)
            elif self.desktop.receiver.supports('files-v1'):
                self.hub.files(self.address, paths=item)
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
            if self.diagnostics.get():
                self.info.set(performance_text(status, stats, self.rate.get()))
            else:
                self.info.set(f"{width} × {height}    {self.desktop.codec.upper()}    显示 {stats['fps']} fps{detail}")
            self.last_status = time.monotonic()
        # On Windows a short multi-ms wait commonly rounds up to 15.6 ms.
        # Poll quickly only during activity; an idle desktop uses a longer wait.
        delay = 1 if started < self.active_until or not self.desktop.frames.empty() else 15
        self.timer = self.window.after(delay, self.poll)

    def close(self, reason='已断开远程桌面'):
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
        self.hub.viewer = None
        if not self.hub.closed:
            self.hub.note.set(reason)
            self.hub.show()
