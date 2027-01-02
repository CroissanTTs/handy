"""Tk display window. Opened only once a complete frame is available."""
from dataclasses import replace
import queue
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from windows import pc_clipboard, pc_keymap, pc_pairing, pc_picture, pc_sync_link
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import Peer, PeerError
from windows.pc_controls import Controls, WindowMessages, fallback_key_data, fit, map_point
from windows.pc_desktop import scale_canvas, update_box
from windows.pc_ime import CaretAnchor
from windows.host_ui import FONT, LINE, SOFT, TINT
from windows.pc_ui import BG, CARD, MINT, TEXT, Job, Reconnect, _theme
from windows import visuals as v
from windows import pc_login_view, pc_notice_ui as notices, pc_recovery, window_caption
from windows.viewer_bar import SessionBar

EXIT_IMMERSIVE = object()

# Explicit host choices shared with Apple 69. Window/responsive UI changes
# never become a display request. A host may accept another supported size.
DISPLAY_PRESETS = pc_picture.PRESETS
DISPLAY_REASONS = {'nearest_mode': '就近匹配', 'user_changed': '电脑已本地调整',
                   'exact_rejected': '未支持所选分辨率', 'no_matching_mode': '无匹配分辨率',
                   'display_failed': '分辨率切换失败', 'display_unavailable': '电脑无法切换分辨率'}


def resolution_status(config, result, frame_size):
    if result and result[:2] == frame_size:
        reason = DISPLAY_REASONS.get(result[2])
        if reason:
            return '  ·  ' + reason
    if config.get('adapt') and frame_size != (config.get('width'), config.get('height')):
        return '  ·  未切到所选分辨率'
    return ''


def clipboard_default(features, resume=None):
    # Older receivers may assume v3 support without advertising a grant.
    return (features.features is not None and features.supports('input')
            and features.supports('clipboard-v1') and getattr(resume, 'cross_keys', True))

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
    ('当前应用设置    ⌘ ,', (91, 0x133)),
    ('左侧桌面    Control + ←', (17, 37)), ('右侧桌面    Control + →', (17, 39)),
    ('关闭窗口    ⌘ W', (91, 87)), ('切换全屏    Control ⌘ F', (17, 91, 70)),
)


def traffic_size(value):
    """Decimal application bytes, consistent with the Apple clients."""
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1000 or unit == 'TB':
            number = f'{value:.2f}'.rstrip('0').rstrip('.')
            return f'{number} {unit}'
        value /= 1000


def session_summary(size, codec, stats, detail=''):
    width, height = size
    rates = stats.get('rates')
    speed = ''
    if rates:
        speed = f"    下行 {traffic_size(rates['down'])}/s    上行 {traffic_size(rates['up'])}/s"
    return f"{width} × {height}    {codec.upper()}    {stats['fps']} fps{speed}{detail}"


def performance_text(status, stats, rate):
    received, sent = stats['received_bytes'], stats['sent_bytes']
    totals = (f'本次合计 {traffic_size(received + sent)}    收 {traffic_size(received)}    '
              f'发 {traffic_size(sent)}    画面 {traffic_size(stats["media_bytes"])}')
    if stats.get('pause_inflight_bytes'):
        totals += (f'\n暂停确认前丢弃 {stats["pause_inflight_frames"]} 帧'
                   f'    {traffic_size(stats["pause_inflight_bytes"])}')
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
    stages = stats.get('video_stages')
    if stages:
        timing += (f'\nH.264  {stages["samples"]} 帧    平均解码 {stages["decode_ms"]:.2f} ms'
                   f'    平均转色 {stages["rgb_ms"]:.2f} ms')
        if stages["waits"]:
            timing += (f'\n界面队列    等刷新完成 {stages["waits"]} 帧'
                       f'    最长 {stages["max_wait_ms"]:.1f} ms    被替换 {stages["replaced"]} 帧')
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


class Viewer:
    foreground = True
    interruption = None
    tab_bar = legacy_prompt = None
    immersive = chrome_visible = False
    chrome_height = 0
    focus_tip = focus_timer = None
    win_option = None
    resolution = None
    paint_clock = picture_selection = pending_resolution = None
    _minimized = False
    _epoch = 0
    _surface_revision = 0
    _return_generation = _return_clipboard = None
    _clipboard_sequence = _sync_link = None
    _sync_warning = _paste_warning = None
    _mic = _mic_badge = _mic_label = None
    _mic_retry = False
    _clear_paste_warning = False
    ime_anchor = None
    _binding = _last_presented = _still = _recovery = None
    _next_preview_check = 0
    _preview_revision = None
    _live_preview = False
    _task_preview = True
    _presented_epoch = None
    _preview_redraw = None
    _windowed = ''
    _maximized = False
    _restart_prompt = _restart_pending = None

    @property
    def login(self):
        receiver = getattr(getattr(self, 'desktop', None), 'receiver', None)
        return getattr(receiver, 'login', False) is True

    @property
    def pause_supported(self):
        return self.desktop.pause_supported

    @property
    def display_name(self):
        label = getattr(self.hub, 'device_label', None)
        return label(self.address) if callable(label) else self.address

    def refresh_title(self):
        platform = {'macos': 'Mac', 'windows': 'Windows'}.get(self.desktop.receiver.platform, '远程桌面')
        if self.login:
            platform = 'Windows 登录'
        prefix = '临时访问  ·  ' if self.temporary else ''
        self.window.title(f'{prefix}{self.display_name}  ·  {platform}  ·  Handy')
        panel = getattr(self, 'actions_panel', None)
        if panel is not None and not panel.closed:
            panel.refresh_title()

    @property
    def temporary(self):
        return getattr(self.job.peer, 'temporary', False) is True

    def prepare_window(self, resume):
        """Size only the local viewer. A retry without a first paint has no saved placement."""
        window = self.window
        saved = getattr(resume, 'geometry', '')
        width = max(480, min(1280, window.winfo_screenwidth() - 60))
        height = max(270, min(820, window.winfo_screenheight() - 100))
        self._windowed = saved or f'{width}x{height}'
        window.geometry(self._windowed)
        window.minsize(480, 270)
        self._maximized = not saved or bool(getattr(resume, 'maximized', False))
        # Set the native state before the first map. Do not open a withdrawn surface.
        if self._maximized and window.state() != 'withdrawn':
            window.state('zoomed')
        window.bind('<Configure>', self.remember_window, add='+')

    def remember_window(self, event=None):
        if ((event is not None and event.widget is not self.window)
                or self.full or self.closed or not self.foreground):
            return
        state = self.window.state()
        if state == 'normal':
            self._windowed = self.window.geometry()
            self._maximized = False
        elif state == 'zoomed':
            self._maximized = True

    def __init__(self, hub, desktop, job, config):
        self.hub, self.desktop, self.job = hub, desktop, job
        self.address, self.config = job.peer.address, dict(config)
        self.window = tk.Toplevel(hub.window)
        window_caption.private_preview(self.window)
        self.refresh_title()
        self.window.config(bg=BG)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.closed = self.full = False
        features = self.desktop.receiver
        resume = getattr(job, 'resume', None)
        self.prepare_window(resume)
        self.reconnect_option = tk.BooleanVar(self.window, resume is not None and getattr(resume, 'auto_retry', True))
        self.connected_at = time.monotonic()
        self.interactive = features.supports('input')
        self._binding = pc_recovery.Binding.current(job.peer, features)
        self.resume_wait = bool(resume and self.interactive)
        self.frame_wait = False
        self.engaged = False
        self.keyboard = tk.BooleanVar(self.window, self.interactive and (not resume or resume.keyboard))
        self.layouts = pc_keymap.Layouts(hub.data)
        target = 'macos' if features.platform == 'macos' else 'windows'
        self.controls = Controls(desktop.send, platform=target, mapping={} if self.login else self.layouts.read(target))
        self.legacy_mac_keys = pc_keymap.legacy_mac(features)
        self.key_editor = None
        if resume and not self.login and self.interactive and resume.mac_keys != self.controls.mac_shortcuts:
            self.controls.set_mac_shortcuts(resume.mac_keys)
        self.mac_keys = tk.BooleanVar(self.window, self.controls.mac_shortcuts)
        if target == 'macos' and self.interactive:
            self.win_option = tk.BooleanVar(self.window, getattr(resume, 'win_shortcuts', True))
        self.diagnostics = tk.BooleanVar(self.window, getattr(resume, 'diagnostics', False))
        detail = getattr(resume, 'text_detail', None)
        self.text_detail = tk.BooleanVar(self.window, features.platform == 'macos' if detail is None else detail)
        self.desktop.set_text_detail(self.text_detail.get())
        self.adapt = tk.BooleanVar(self.window, config['adapt'] and features.supports('display-mode'))
        self.initial_adapt = self.adapt.get()
        self.mode = tk.StringVar(self.window, config['strategy'])
        self.picture_setup()
        self.preview_option = tk.BooleanVar(self.window, self._task_preview)
        self.rate = tk.IntVar(self.window, config['rate_kbps'])
        self.info = tk.StringVar(self.window)
        self.note = tk.StringVar(self.window, '点击画面控制  ·  Ctrl + Alt + Home 释放键盘')
        if self.resume_wait:
            self.note.set('画面已恢复  ·  点击画面继续控制')
        self.clip_job = self.pending_clipboard = None
        self.cross_keys = clipboard_default(features, resume)
        self.win_next = False
        self.clip_option = tk.BooleanVar(self.window, self.cross_keys)
        self.events = queue.SimpleQueue()
        self.last_status = 0
        self.paint_ack = None
        self.active_until = self.last_move = 0
        self.frame = self.photo = self.rendered = self.pending_move = None
        self.toolbar = header = SessionBar(self.window, self.close, self.fullscreen)
        make_tabs = getattr(hub, 'viewer_tabs', None)
        if callable(make_tabs):
            self.tab_bar = make_tabs(header, self)
        header.pack(fill='x')
        self.full_button = header.full
        picture = self.picture_menu = header.menu('画面')
        picture.add_command(label='等待画面', state='disabled')
        self.resolution_entry = None
        picture.configure(postcommand=self.refresh_picture_menu)
        picture.add_checkbutton(label='文字增强（仅本机缩小时）', variable=self.text_detail, command=self.change_detail)
        if self.can_preview_window():
            picture.add_checkbutton(label='在 Alt+Tab 中显示远程画面', variable=self.preview_option,
                                    command=self.change_task_preview)
        picture.add_command(label='专注全屏（移到顶部显示标签）', command=lambda: self.fullscreen(immersive=True))
        picture.add_separator()
        if features.supports('reconfigure'):
            for title, value in (('自动平衡', 'auto'), ('办公清晰', 'office'), ('视频优先', 'video')):
                if value != 'video' or features.supports('h264'):
                    picture.add_radiobutton(label=title, variable=self.mode, value=value, command=self.configure)
            picture.add_separator()
            for rate in ALLOWED_RATES:
                picture.add_radiobutton(label=f'{rate} kbps', value=rate, variable=self.rate, command=self.configure)
            picture.add_separator()
            if features.viewport_modes and self.interactive and not self.temporary:
                modes = self.size_menu = tk.Menu(picture, tearoff=False, font=(FONT, 10),
                                                bg=v.MENU, fg=TEXT, activebackground=v.TINT,
                                                activeforeground=MINT, disabledforeground=v.MUTED)
                picture.add_cascade(label='调整分辨率', menu=modes)
                self.resolution_entry = picture.index('end')
                modes.add_command(label='等待电脑确认', state='disabled')
                modes.add_separator()
                self.resolution = tk.IntVar(self.window, 4 if self.adapt.get() else 0)
                for i, (label, _) in enumerate(DISPLAY_PRESETS):
                    modes.add_radiobutton(label=label, value=i, variable=self.resolution,
                                          command=self.choose_resolution)
                modes.add_separator()
                modes.add_command(label='断开后恢复，保留电脑本地改动', state='disabled')
                modes.add_command(label='本次临时调整', state='disabled')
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
        if self.login:
            keys.add_command(label='Windows 登录期间仅支持键盘和鼠标', state='disabled')
            self.note.set('Windows 登录  ·  点击画面后使用实体键盘')
            if not self.interactive:
                keys.master.configure(state='disabled')
                self.note.set(self.view_only_note())
        else:
            self.desktop_tools(header, keys, target, features)
        self.computers = header.menu('电脑')
        self.computers.configure(postcommand=self.computer_menu)
        self.footer = footer = header.attach(self)
        footer.pack(side='bottom', fill='x')
        self.canvas = tk.Canvas(self.window, bg='#101113', highlightthickness=0, takefocus=True)
        self.canvas.pack(fill='both', expand=True)
        if self.tab_bar is not None and not self.pause_supported:
            self.legacy_prompt = prompt = tk.Frame(self.canvas, bg=CARD, padx=16, pady=12)
            header.theme.label(prompt, '兼容模式  ·  这台设备不支持暂停画面', 14, TEXT).pack()
            if self.temporary or not self.job.peer.fingerprint:
                header.theme.label(prompt, '请断开后重新申请访问', 13, SOFT).pack(pady=(8, 0))
            else:
                header.theme.button(prompt, '重新连接', self.reconnect_legacy, 'Primary.TButton').pack(pady=(8, 0))
        # Details sit over the picture. Text reflow must not resize the desktop
        # or change the mapping between local and remote pointer coordinates.
        self.metrics = header.details(self)
        self.diagnostics.trace_add('write', self.show_metrics)
        self.background = self.canvas.create_image(0, 0, anchor='nw')
        pointer, self.tip = pointer_image(header.theme.scale)
        self.pointer = ImageTk.PhotoImage(pointer, master=self.canvas)
        self.marker = self.canvas.create_image(0, 0, image=self.pointer, anchor='nw', state='hidden')
        if resume and desktop.waiting_for_frame:
            # The first idle flush maps the HWND. Cover its canvas before that
            # flush, even when restoring a full-screen or maximized layout.
            self.frame_wait = True
            self._still = getattr(job, 'recovery_picture', None) if pc_recovery.can_keep_still(features) else None
            self.note.set('正在更新画面，显示新画面后恢复控制' if self.interactive else '正在更新画面')
            self._show_recovery()
        self.window.update_idletasks()
        self.install_native()
        self.window.bind('<Escape>', self.escape_immersive, add='+')
        if features.supports(pc_pairing.MICROPHONE):
            self.window.bind('<FocusOut>', self.mic_focus_out, add='+')
            self.window.bind('<Unmap>', self.mic_focus_out, add='+')
        if features.supports('restart-v1'):
            self.window.bind('<FocusOut>', self.restart_focus_out, add='+')
        if self.tab_bar is not None or self.pause_supported:
            self.window.bind('<Unmap>', self.unmapped, add='+')
            self.window.bind('<Map>', self.mapped, add='+')
        self.canvas.bind('<FocusIn>', lambda e: self.canvas_focus_in())
        self.canvas.bind('<FocusOut>', lambda e: self.canvas_focus_out())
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
        elif getattr(resume, 'full', False):
            self.fullscreen(immersive=resume.immersive)
        if self.frame_wait:
            self.focused()
        self.timer = self.window.after(1, self.poll)

    def desktop_tools(self, header, keys, target, features):
        """Create shortcuts, text, voice, clipboard and file tools only on regular desktops."""
        from windows import pc_keyboard
        if self.win_option is not None:
            keys.add_checkbutton(label='将 Win 组合键发送到 Mac', variable=self.win_option,
                                 command=self.change_win_shortcuts)
        keys.add_command(label='自定义物理键位（左 / 右）…', command=self.edit_keys)
        if target == 'macos':
            keys.add_checkbutton(label='本次将左 Ctrl 映射为 ⌘', variable=self.mac_keys,
                                 command=self.change_keys)
        keys.add_command(label='下一组按键附加 Win / ⌘', command=self.arm_win)
        keys.add_separator()
        if self.interactive:
            self.shortcut_ctrl = tk.BooleanVar(self.window, target == 'macos')
            custom = tk.Menu(keys, tearoff=False, font=(FONT, 10), bg=v.MENU, fg=TEXT,
                             activebackground=v.TINT, activeforeground=MINT, disabledforeground=v.MUTED)
            custom.configure(postcommand=lambda: self.shortcut_menu(custom))
            keys.add_cascade(label='我的快捷键', menu=custom)
        for platform, shortcuts in (('Windows 快捷键', SHORTCUTS), ('Mac 快捷键', MAC_SHORTCUTS)):
            group = tk.Menu(keys, tearoff=False, font=('Segoe UI', 10))
            keys.add_cascade(label=platform, menu=group)
            send = self.mac_shortcut if shortcuts is MAC_SHORTCUTS else self.chord
            layout = 'macos' if shortcuts is MAC_SHORTCUTS else 'windows'
            for title, codes in shortcuts:
                caption = pc_keyboard.format_positions(tuple(map(pc_keymap.canonical, codes)), layout)
                label = title.partition('    ')[0]
                group.add_command(label=label, accelerator=caption if label != caption else '',
                                  command=lambda seq=codes, action=send: action(seq))
        clip = header.menu('剪贴板')
        self.clip_keys = '⌘C / ⌘V' if target == 'macos' else 'Ctrl+C / Ctrl+V'
        if target == 'macos' and not features.supports('clipboard-copy-v1'):
            self.clip_keys = '⌘V'
        label = ('自动双向同步纯文字（本次桌面）' if features.supports(pc_pairing.CLIPBOARD_SYNC) and not self.temporary
                 else '跨机文字 ' + self.clip_keys)
        clip.add_checkbutton(label=label, variable=self.clip_option, command=self.toggle_clipboard)
        clip.add_separator()
        if target != 'macos' or features.supports('clipboard-copy-v1'):
            clip.add_command(label='复制远端选中内容到本机', command=lambda: self.exchange(False, copy=True))
        if features.features is not None and features.supports('clipboard-v1') and not self.temporary:
            clip.add_command(label='粘贴本机文字', command=self.paste_local_text)
        clip.add_command(label='远端粘贴', command=lambda: self.chord((self.controls.shortcut_modifier, 86)))
        clip.add_command(label='发送并粘贴到远端（含文件）', command=lambda: self.exchange(True, True))
        clip.add_command(label='本机复制内容 → 远端剪贴板', command=lambda: self.exchange(True))
        clip.add_command(label='远端复制内容 → 本机剪贴板', command=lambda: self.exchange(False))
        clip.add_separator()
        clip.add_command(label='取消传输', command=self.cancel_clip)
        if self.interactive:
            header.button('快捷操作', self.open_actions, short='操作', needs_frame=True)
        file_button = header.button('文件传输', self.open_files, short='文件', needs_frame=True)
        if not self.interactive:
            keys.master.configure(state='disabled')
            self.note.set(self.view_only_note())
            clip.master.configure(state='disabled')
        elif not features.supports('clipboard-v1'):
            clip.delete(0, 'end')
            clip.add_command(label='远端粘贴', command=lambda: self.chord((self.controls.shortcut_modifier, 86)))
            clip.add_command(label='对端未开放剪贴板', state='disabled')
            clip.add_command(label='请在被控端允许后重新连接', state='disabled')
        if not (features.supports('files-v1') or features.supports('files-v2')):
            file_button.configure(state='disabled')

    def shortcut_menu(self, menu):
        """Read the active keyboard on each open, never the other platform or text recipes."""
        from windows import pc_combo, pc_keyboard
        menu.delete(0, 'end')
        if self.login or not self.interactive or not self.foreground or not self.current():
            return
        receiver = self.desktop.receiver
        target = receiver.platform
        platform = 'macos' if target == 'macos' else 'windows'
        book = pc_combo.Favorites(self.hub.data, platform)
        try:
            entries = book.read()
        except (OSError, ValueError, RecursionError):
            menu.add_command(label='无法读取本机快捷键', state='disabled')
            return
        mapped = self.shortcut_ctrl.get()
        generation, epoch = self.desktop.input_generation, self._epoch

        def run(key, source):
            # Native menus can still own Tk's grab in their command callback.
            if (self.login or not self.interactive or not self.foreground or not self.current()
                    or self.desktop.receiver is not receiver or receiver.platform != target or self._epoch != epoch
                    or self.desktop.input_generation != generation or self.resume_wait or self.frame_wait
                    or not self.frame or self.desktop.waiting_for_frame or self._recovery is not None
                    or self.clip_job or not self.keyboard.get() or self.shortcut_ctrl.get() != mapped
                    or not notices.foreground(self.window)):
                return
            try:
                if book.read().get(key) != source:
                    self.note.set('快捷键已更改，请重新打开菜单')
                    return
                (step,) = pc_combo.compile_target(source, receiver, mapped)
            except (OSError, ValueError, RecursionError):
                self.note.set('快捷键不可用，未发送')
                return
            self.cancel_pending_paste()
            self.hub.release_others(self)
            self.controls.release()
            if not self.desktop.send_actions(step.events, generation=generation):
                self.note.set('目标电脑暂时无法接收，未发送')

        shortcuts = entries.shortcuts()
        if not shortcuts:
            menu.add_command(label='暂无快捷键', state='disabled')
        for key in shortcuts:
            title, caption = pc_keyboard.shortcut_labels(entries, key, platform, mapped)
            try:
                pc_combo.compile_target(entries[key], receiver, mapped)
            except ValueError:
                menu.add_command(label=title, accelerator='当前布局不支持', state='disabled')
            else:
                menu.add_command(label=title, accelerator=caption,
                                 command=lambda k=key, s=entries[key]: self.window.after_idle(run, k, s))
        menu.add_separator()
        menu.add_command(label='编辑与排序…', command=self.open_actions)

    def install_native(self):
        # A queued callback from a withdrawn HWND must stay invalid even if
        # the same viewer is already back and accepting new input.
        token = self._native_token = object()

        def current(callback):
            def dispatch(*args):
                if self.foreground and not self.closed and self._native_token is token:
                    return callback(*args)
            return dispatch

        drop = (lambda _: None) if self.login else current(self.events.put)
        self.native = WindowMessages(self.window, drop, self.canvas, current(self.key),
                                     None if self.login else current(self.commit))
        if self.login:
            pc_login_view.restrict_native(self.native)
        self.native.release_keys = current(self.release)
        self.native.alt_escape = self.interactive
        if self.win_option is not None:
            self.native.win_shortcuts = self.win_option.get()
        self.native.can_forward = current(
            lambda: self.interactive and self.engaged and not self.resume_wait and self.frame is not None
            and self.clip_job is None and not self.job.done.is_set() and not self.job.peer.cancelled.is_set()
            and not self.desktop.legacy_wait and not self.desktop.waiting_for_frame)

    def unmapped(self, event):
        if (event.widget is not self.window or self.closed or not self.foreground
                or self._minimized or self.window.state() != 'iconic'):
            return
        hidden = getattr(self.hub, 'viewer_hidden', None)
        if self.hub.viewers.get(self.address) is self and (callable(hidden) or self.pause_supported):
            self._minimized = True
            if callable(hidden):
                hidden(self)
            else:
                self.set_foreground(False)

    def mapped(self, event):
        if event.widget is self.window and self._minimized and not self.closed:
            self._minimized = False
            if self.hub.viewers.get(self.address) is self:
                if self.tab_bar is not None or callable(getattr(self.hub, 'viewer_hidden', None)):
                    self.hub.switch(self)
                else:
                    self.set_foreground(True)

    def can_preview_window(self):
        # DWM composes the live Tk window. Keep this independent of whether we
        # can hold on to any image after the stream stops or changes sources.
        return (not self.login and not self.temporary
                and self.desktop.receiver.platform in ('windows', 'macos'))

    def change_task_preview(self):
        if not self.current() or not self.foreground or not self.can_preview_window():
            self._set_preview()
            return
        self._task_preview = self.preview_option.get()
        # Closing a preview must not wait for disk access. Enabling it on an
        # idle desktop needs no new network frame, but requires an accepted one.
        self._set_preview(True)
        selection = self.picture_selection
        if selection and self.job.peer.fingerprint == selection.pin and self.address == selection.address:
            value = replace(selection.value, task_preview=self._task_preview)
            if pc_picture.save(self.hub.data, selection, value):
                self.picture_selection = replace(selection, value=value)
                if not self._task_preview:
                    self.note.set('这台电脑的 Alt+Tab 预览已改为只显示图标')
                elif self.desktop.receiver.platform == 'macos':
                    self.note.set('Alt+Tab 显示当前画面，Mac 锁屏时也可能显示锁屏画面')
                else:
                    self.note.set('Alt+Tab 显示这台电脑的当前画面')
                return
        self.note.set('本次预览设置已生效，未能保存到设备。请重新打开画面设置。')

    def _set_preview(self, live=False, *, remap=False):
        """Only a confirmed, current desktop can appear in Alt+Tab. Focus controls input separately."""
        live = bool(live and self._task_preview and self.foreground and not self._minimized and self.frame
                    and self._presented_epoch == self._epoch
                    and self._preview_redraw != self._epoch
                    and not self.frame_wait and self._recovery is None and not self.desktop.waiting_for_frame
                    and self._surface_revision == self.desktop.surface_revision
                    and getattr(self, 'job', None) is not None and self.can_preview_window()
                    and self.current())
        if remap or self._live_preview != live:
            self._live_preview = live
            window_caption.private_preview(self.window, not live)

    def _after_recovery_redraw(self, epoch):
        if not self.closed and self._preview_redraw == epoch == self._epoch:
            self._preview_redraw = None
            self._set_preview(True)

    def _show_recovery(self):
        self._set_preview()
        if not pc_recovery.can_keep_still(self.desktop.receiver):
            self._still = self._last_presented = None
        self.hide_focus_tip()
        self._recovery = pc_recovery.resuming(self, self._still)
        if self._recovery is not None:
            self.toolbar.recovering(True)
        self._next_preview_check = time.monotonic() + 1

    def _hide_recovery(self):
        if self._recovery is not None:
            self._recovery.close()
            self._recovery = None
            self.toolbar.recovering(False)

    def clear_recovery(self):
        """Called only after an actual frame was painted and accepted by this desktop."""
        if self.frame and getattr(self, 'job', None) is not None and not self.temporary and not self.login:
            if self._binding is None:
                self._binding = pc_recovery.Binding.current(self.job.peer, self.desktop.receiver)
            # Keep identity and input revalidation even when preview pixels are forbidden.
            if self._binding is not None and pc_recovery.can_keep_still(self.desktop.receiver):
                self._last_presented = self.frame[1]
            else:
                self._last_presented = None
        self._still = None
        if self._recovery is not None:
            self._hide_recovery()
            # The ACK confirms the frame behind the curtain. Tk still needs
            # to repaint the pixels uncovered when the curtain was destroyed.
            self._preview_redraw = self._epoch
            self.window.after_idle(self._after_recovery_redraw, self._epoch)
            if self.diagnostics.get():
                self.show_metrics()
            if self.immersive:
                self.show_focus_tip()

    def _revalidate_recovery(self):
        if self._binding is None:
            return True
        if self._binding.matches(self.job.peer, self.desktop.receiver) and self.address == self._binding.address:
            return True
        self.interruption = notices.Interruption(
            self.address, notices.target_label(self.address, self.display_name), 'identity')
        self.close('本地设备或授权记录已变化，请重新连接')
        return False

    def _check_preview(self):
        """A parked picture is optional. A changed pairing is terminal."""
        now = time.monotonic()
        if now < self._next_preview_check:
            return
        self._next_preview_check = now + 1
        revision = pc_recovery.record_revision(self.job.peer.data)
        if revision is None or revision != self._preview_revision:
            if not self._revalidate_recovery():
                return
            self._preview_revision = revision
        if pc_recovery.under_pressure():
            self._still = None
            if self._recovery is not None:
                self._recovery.discard()

    def set_foreground(self, active):
        if self.closed or self.foreground == active:
            return
        if active and (self.job.done.is_set() or self.job.peer.cancelled.is_set()):
            # poll() still owns teardown. Selecting a dead tab in the meantime
            # must not turn a failure in the background into a reconnect.
            return
        if active and not self._revalidate_recovery():
            return
        if not active:
            self.stop_mic()
            self.remember_window()
        self.foreground = active
        if not active:
            self._set_preview()
            self.ime_anchor = None
            self._epoch += 1
            self.lost_focus()
            self.hide_focus_tip()
            self.hide_chrome()
            if hasattr(self, '_native_token'):
                self._native_token = None
                self.native.close()
            self.canvas.grab_release()
            panel = getattr(self, 'actions_panel', None)
            if panel is not None:
                panel.stop()
                panel.window.withdraw()
            while not self.events.empty():
                self.events.get()
            if self.paint_ack is not None:
                self.window.after_cancel(self.paint_ack)
                self.paint_ack = None
            self.frame_wait = True
            self.desktop.set_foreground(False)
            if (self.desktop.surface_revision != self._surface_revision
                    or not pc_recovery.can_keep_still(self.desktop.receiver)):
                # The state may have arrived between two Tk polls.
                self._still = self._last_presented = None
            if self.pause_supported and self._still is None:
                self._still = pc_recovery.Still.remember(self)
            self._last_presented = None
            self._hide_recovery()
            self.canvas.itemconfigure(self.marker, state='hidden')
            self.canvas.itemconfigure(self.background, image='')
            self.frame = self.rendered = self.photo = None
            return
        self._minimized = False
        self.desktop.set_foreground(True)
        if hasattr(self, '_native_token'):
            self.install_native()
        self.last_status = 0
        self.info.set('')
        self.window.after_cancel(self.timer)
        self.timer = self.window.after(1, self.poll)
        self.focused()
        if self.pause_supported and self.desktop.waiting_for_frame:
            self._show_recovery()
        elif self.immersive:
            self.show_focus_tip()
        if self.desktop.legacy_wait and self.legacy_prompt is not None:
            self.legacy_prompt.place(relx=.5, rely=.5, anchor='center')
        # Tk forgets the zoom state on withdraw/deiconify. Remap only after
        # clearing the previous frame and preparing the recovery cover.
        if self._maximized and not self.full and self.window.state() == 'withdrawn':
            self.window.state('zoomed')

    def reconnect_plan(self, attempts=0):
        config = dict(self.config)
        # A new session negotiates its own features before an explicit choice.
        if config.pop('display_target', None) is not None:
            config.update(width=1920, height=1080, adapt=False)
        if not self.interactive:
            config.update(input=False, adapt=False)
        self.remember_window()
        return Reconnect(self.address, self.job.peer.fingerprint, config,
                         self.keyboard.get(), self.mac_keys.get(), attempts,
                         self._windowed or self.window.geometry(), self.job.peer.public_id,
                         win_shortcuts=self.win_option is None or self.win_option.get(),
                         cross_keys=self.cross_keys, full=self.full, immersive=self.immersive,
                         maximized=self._maximized,
                         diagnostics=bool(getattr(self, 'diagnostics', None) and self.diagnostics.get()),
                         text_detail=self.desktop.text_detail,
                         task_preview=self._task_preview,
                         keep_local_display=self.desktop.local_display_override,
                         target=notices.target_label(self.address, self.display_name),
                         auto_retry=self.reconnect_option.get() if hasattr(self, 'reconnect_option') else True)

    def reconnect_legacy(self):
        if (self.foreground and self.current() and self.desktop.legacy_wait
                and not self.temporary and self.job.peer.fingerprint):
            self.close('兼容模式，正在重新连接', plan=self.reconnect_plan())

    def show_metrics(self, *_):
        if not self.diagnostics.get():
            self.metrics.place_forget()
            return
        self.metrics.show(performance_text(self.desktop.status, self.desktop.metrics(), self.rate.get()))

    def computer_menu(self):
        menu = self.computers
        menu.delete(0, 'end')
        if self._mic is not None or self.can_use_mic():
            title = ('静音' if self._mic.live.is_set() else '取消开启麦克风') if self._mic else (
                '重试麦克风' if self._mic_retry else '开启麦克风')
            menu.add_command(label=title, command=self.toggle_mic)
            menu.add_separator()
        menu.add_command(label='连接其他电脑…', command=self.hub.show)
        if self.tab_bar is None:
            menu.add_command(label='并排显示', command=self.hub.tile,
                             state='normal' if len(self.hub.viewers) > 1 else 'disabled')
        menu.add_separator()
        for address, viewer in self.hub.viewers.items():
            here = viewer is self
            menu.add_command(label=viewer.display_name + ('  ·  当前' if here else ''),
                             command=lambda v=viewer: self.hub.switch(v),
                             state='disabled' if here else 'normal')
        pc_login_view.add_restart(self, menu)

    def can_use_mic(self):
        return (self.desktop.receiver.supports(pc_pairing.MICROPHONE) is True and not self.login
                and not self.temporary and self.foreground and self.interactive and self.current()
                and not self.frame_wait and not self.resume_wait and self._recovery is None
                and self.desktop.mic_session(self.desktop.input_generation) is not None)

    def mic_focus_out(self, event):
        if event.widget is self.window:
            self.stop_mic()

    def stop_mic(self):
        sender, self._mic = self._mic, None
        if sender is not None:
            sender.stop()
        if self._mic_badge is not None and self._mic_label is not None:
            self._mic_badge.place_forget()
            self._mic_label = None

    def toggle_mic(self):
        from windows import pc_mic
        if self._mic is not None:
            self.stop_mic()
            self.note.set('麦克风已静音')
            return
        if not self.can_use_mic():
            return
        try:
            sender = pc_mic.Sender(self.desktop, pc_mic.foreground_check(self.window))
            sender.start()
        except (OSError, ValueError, RuntimeError, PeerError) as exc:
            self.note.set(str(exc) if isinstance(exc, ValueError) else '无法开启麦克风，请重新连接后再试')
            self._mic_retry = True
            return
        self._mic, self._mic_retry = sender, False
        self.hide_focus_tip()
        self.poll_mic()

    def poll_mic(self):
        sender = self._mic
        if sender is None:
            return
        if sender.done.is_set() or not self.can_use_mic():
            self.stop_mic()
            self._mic_retry = bool(sender.error)
            if self._mic_retry:
                self.note.set(sender.error)
            return
        label = sender.live.is_set(), self.display_name, self.chrome_height if self.chrome_visible else 0
        if self._mic_label == label:
            return
        live, target, dy = self._mic_label = label
        if len(target) > 18:
            target = target[:9] + '…' + target[-7:]
        theme = self.toolbar.theme
        if self._mic_badge is None:
            self._mic_badge = theme.button(self.canvas, '', self.toggle_mic, 'Primary.TButton',
                                           'mic', v.ON_ACCENT, takefocus=False)
        self._mic_badge.configure(text='  ' + target + ('  ·  静音' if live else '  ·  正在开启，取消'))
        self._mic_badge.place(relx=.5, y=dy+theme.u(12), anchor='n')
        self._mic_badge.lift()

    def restart_focus_out(self, event):
        if event.widget is self.window:
            self._restart_pending = None

    def current(self):
        return (not self.closed and not self.hub.closed and self.hub.viewers.get(self.address) is self
                and not self.job.done.is_set() and not self.job.peer.cancelled.is_set())

    def open_files(self, paths=None):
        if (self.foreground and self.current() and self._recovery is None
                and (self.desktop.receiver.supports('files-v1') or self.desktop.receiver.supports('files-v2'))):
            self.lost_focus()
            self.hub.files(self.address, paths=paths, expected_pin=self.job.peer.fingerprint,
                           expected_public_id=self.job.peer.public_id)

    def open_actions(self):
        if self.login or not self.foreground or not self.current() or not self.interactive or self.desktop.waiting_for_frame:
            return
        from windows.pc_actions import open_actions
        self.hub.release_others()
        open_actions(self)

    def action_ready(self, dialog):
        """Only the focused local tool of this exact live window may submit."""
        if (self.login or not self.foreground or not self.current() or not self.interactive or self.engaged or self.native.enabled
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

    def change_detail(self):
        if self.closed or not self.foreground:
            return
        self.desktop.set_text_detail(self.text_detail.get())
        self.rendered = None
        self.paint()  # Redrawing the current source does not generate a new ACK.

    def show_focus_tip(self):
        self.hide_focus_tip()
        if self._recovery is not None or self._mic is not None:
            return
        if self.focus_tip is None:
            self.focus_tip = self.toolbar.theme.label(
                self.canvas, '移到顶部显示标签和工具栏  ·  按 Esc 退出专注全屏',
                14, TEXT, CARD)
            self.focus_tip.configure(padx=14, pady=8)
        self.focus_tip.place(relx=.5, y=14, anchor='n')
        self.focus_timer = self.window.after(3000, self.hide_focus_tip)

    def hide_focus_tip(self):
        if self.focus_timer is not None:
            self.window.after_cancel(self.focus_timer)
            self.focus_timer = None
        if self.focus_tip is not None:
            self.focus_tip.place_forget()

    def show_chrome(self):
        if not self.immersive or self.chrome_visible or self.controls.buttons:
            return
        # Temporarily cover the picture. Never resize or remap the desktop
        # as the mouse enters or leaves this local control strip.
        self.lost_focus()
        self.hide_focus_tip()
        self.chrome_height = 0
        self.toolbar.place(x=0, y=0, relwidth=1)
        self.toolbar.lift()
        self.chrome_height = self.toolbar.winfo_reqheight()
        self.chrome_visible = True

    def hide_chrome(self):
        if self.chrome_visible:
            self.toolbar.place_forget()
            self.chrome_visible = False

    def over_chrome(self, event):
        if not self.immersive or not self.foreground or self.controls.buttons:
            return False
        if event.y <= 2:
            self.show_chrome()
            return True
        if self.chrome_visible:
            if event.y < self.chrome_height:
                return True
            self.hide_chrome()
        return False

    def escape_immersive(self, event=None):
        if self.immersive and self.foreground and not self.closed:
            if event is not None and (getattr(event, 'state', 0) & 0x2000d or self.controls.modified_escape()):
                return 'break'  # Tk fallback, including Windows' Alt state bit.
            self.fullscreen()
            return 'break'

    def fullscreen(self, *, immersive=False):
        if not self.foreground or self.closed:
            return
        self.remember_window()
        if self.immersive or immersive:
            self.lost_focus()
        else:
            self.release()
        self.native.close()
        if self.immersive:
            self.hide_focus_tip()
            self.hide_chrome()
        if immersive:
            self.toolbar.pack_forget()
            self.footer.pack_forget()
        elif self.immersive:
            self.toolbar.pack(fill='x', before=self.canvas)
            self.footer.pack(side='bottom', fill='x', before=self.canvas)
        self.immersive = immersive
        entering = immersive or not self.full
        # Leaving Tk fullscreen while zoomed otherwise overwrites Windows'
        # normal restore bounds with the dimensions of the whole monitor.
        if not entering and self._maximized:
            self.window.state('normal')
        self.window.attributes('-fullscreen', entering)
        if not entering and self._maximized:
            self.window.geometry(self._windowed)
            self.window.state('zoomed')
        self.full = entering
        self.window.update_idletasks()
        self._set_preview(self._live_preview, remap=True)
        self.install_native()
        self.toolbar.toggle_full(self.full)
        self.canvas.focus_set()
        self.route()
        if self.immersive:
            self.show_focus_tip()

    def picture_setup(self):
        self.picture_selection = getattr(self.desktop, 'picture', None)
        value = self.picture_selection.value if self.picture_selection else pc_picture.Preference()
        # An unreadable profile may contain a prior opt-out. A retry cannot
        # override either a local opt-out or a newer choice on disk.
        readable = self.picture_selection is not None or not self.desktop.device_hints
        self._task_preview = (readable and value.task_preview
                              and getattr(getattr(self.job, 'resume', None), 'task_preview', True))
        self.paint_clock = pc_picture.PictureClock(value.refresh)
        if self.picture_selection and not getattr(self.job.peer, 'resume_pin', None) and value.strategy:
            self.mode.set(value.strategy)
            self.config.update(strategy=value.strategy, video=value.strategy != 'office')
        # Manual choices in the connection form only affect this visit.
        explicit = getattr(self.desktop, 'explicit_resolution', None)
        if explicit:
            self.adapt.set(False)
            self.config.update(adapt=False, width=1920, height=1080)
            self.config.pop('display_target', None)
        if getattr(getattr(self.job, 'resume', None), 'keep_local_display', False):
            # A short outage is still the same user visit. Do not undo a
            # resolution the owner chose while we were connected.
            self.desktop.local_display_override = True
        if self.picture_selection and not self.desktop.local_display_override:
            self.pending_resolution = explicit or value.resolution

    def refresh_picture_menu(self):
        size = self.frame[1].size if self.frame and not self.desktop.waiting_for_frame else None
        summary = f'接收画面    {size[0]} × {size[1]}' if size else '等待新画面'
        value = self.picture_selection.value if self.picture_selection else None
        if value and value.refresh:
            summary += f'    本机上限 {value.refresh} 帧/秒'
        self.picture_menu.entryconfigure(0, label=summary)
        if self.resolution_entry is None:
            return
        local = self.desktop.local_display_override
        self.picture_menu.entryconfigure(self.resolution_entry,
            label='电脑已在本地调整' if local else '调整分辨率',
            state='normal' if size and self.can_resize() else 'disabled')
        request = (f"已请求 {self.config['width']} × {self.config['height']}"
                   if self.config['adapt'] else '原始分辨率')
        actual = self.desktop.display_result
        if actual:
            request += f'    桌面 {actual[0]} × {actual[1]}'
            if reason := DISPLAY_REASONS.get(actual[2]):
                request += '  ·  ' + reason
        self.size_menu.entryconfigure(0, label=request)
        self.size_menu.entryconfigure('end', label=('本机记住选择，选原始可清除'
                                      if value and value.resolution else '本次临时调整'))

    def can_resize(self):
        return (self.foreground and self.current() and not self.desktop.waiting_for_frame
                and not self.temporary and self.interactive and self.desktop.receiver.viewport_modes
                and not self.desktop.local_display_override)

    def apply_saved_resolution(self):
        if not self.pending_resolution or self.desktop.waiting_for_frame:
            return
        size, self.pending_resolution = self.pending_resolution, None
        selection = self.picture_selection
        if self.resolution is None or not self.can_resize() or not selection:
            return
        if (self.job.peer.fingerprint != selection.pin
                or pc_picture.select(self.hub.data, self.address, selection.pin) != selection):
            return
        index = next((i for i, (_, s) in enumerate(DISPLAY_PRESETS) if size == s), None)
        if index is not None:
            self.resolution.set(index)
            self.choose_resolution(user_choice=False)

    def choose_resolution(self, *, user_choice=True):
        index = self.resolution.get()
        if not self.can_resize() or not 0 <= index < len(DISPLAY_PRESETS):
            previous = (self.config['width'], self.config['height']) if self.config['adapt'] else None
            self.resolution.set(next((i for i, (_, size) in enumerate(DISPLAY_PRESETS) if size == previous), 0))
            return
        size = DISPLAY_PRESETS[index][1]
        self.pending_resolution = None
        self.adapt.set(size is not None)
        self.config['width'], self.config['height'] = size or (1920, 1080)
        if size is not None:
            self.config['display_target'] = 'viewport'
        else:
            self.config.pop('display_target', None)
        self.cancel_clip()
        self.configure(return_focus=user_choice)
        selection = self.picture_selection
        if user_choice and selection and selection.value.resolution:
            new = replace(selection.value, resolution=size)
            if (self.job.peer.fingerprint == selection.pin
                    and pc_picture.save(self.hub.data, selection, new)):
                self.picture_selection = replace(selection, value=new)
            else:
                self.note.set('已请求本次调整。本地记录已变化，未覆盖设备设置。')

    def configure(self, *, return_focus=True):
        if not self.foreground or not self.current() or self.desktop.waiting_for_frame:
            return
        if not self.desktop.receiver.supports('reconfigure'):
            self.note.set('对端不支持在连接中修改画面上限，请在下次连接前选择')
            return
        if self.desktop.local_display_override:
            self.adapt.set(False)
            self.config.update(width=1920, height=1080)
            self.config.pop('display_target', None)
        self.release()
        self.config.update(strategy=self.mode.get(), video=self.mode.get() != 'office' and
                           self.desktop.receiver.supports('h264'),
                           adapt=self.adapt.get(), rate_kbps=self.rate.get())
        # Do not turn a temporary 4:3 selection into the old 1080p preference.
        default_adapt = self.adapt.get() if self.resolution is None else getattr(self, 'initial_adapt', False)
        self.hub.picture_settings[self.address] = self.rate.get(), default_adapt
        if self.hub.selected() == self.address and not self.hub.job:
            self.hub.rate.set(self.rate.get())
            self.hub.adapt.set(default_adapt)
        self.desktop.send(dict(self.config))
        # A delayed first frame may arrive while the user is typing in a
        # different window. Only the menu action should return to the canvas.
        if return_focus:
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
        if not self.foreground:
            self.native.enabled = False
            return
        if self.desktop.legacy_wait:
            self.native.enabled = False
            self.note.set('兼容模式  ·  画面已停止，请重连' if not self.temporary else '兼容模式  ·  重连需重新申请')
            return
        if self.desktop.waiting_for_frame:
            self.native.enabled = False
            self.note.set('画面已恢复  ·  正在确认输入通道' if self.desktop.waiting_for_fence
                          else '正在更新画面，显示新画面后恢复控制' if self.interactive else '正在更新画面')
            return
        if self.resume_wait:
            self.native.enabled = False
            self.note.set('画面已恢复  ·  点击画面继续控制')
            return
        if not self.interactive:
            self.native.enabled = False
            self.note.set(self.view_only_note())
            return
        self.native.win_shortcuts = self.win_option is not None and self.win_option.get()
        self.native.enabled = (self.engaged and self.keyboard.get() and self.frame is not None
                               and self.window.focus_get() == self.canvas and self.clip_job is None)
        if self.native.enabled:
            self.position_ime()
        if self.login:
            self.note.set('Windows 登录  ·  仅发送按键和鼠标  ·  Ctrl + Alt + Home 释放键盘' if self.native.enabled
                          else 'Windows 登录  ·  点击画面后使用实体键盘' if self.keyboard.get()
                          else 'Windows 登录  ·  键盘留在本机')
            return
        if self.win_next or self.clip_job:
            return
        mode = '已启用自定义键位' if self.controls.mapping else '控制中'
        if self.native.enabled and self.native.win_shortcuts:
            if not self.native.shortcut_gate or not self.native.shortcut_gate.active:
                self.note.set('Win 组合键未接管，可用「键盘 → Mac 快捷键」')
                return
            mode = 'Win 组合键发往 Mac'
        self.note.set(mode + '  ·  Ctrl + Alt + Home 释放键盘' if self.native.enabled else
                      ('键盘留在本机  ·  可在“键盘”中切换' if not self.keyboard.get() else '点击画面直接打字'))

    def release(self):
        self.native.enabled = False
        self.pending_move = self.pending_clipboard = None
        self.controls.release()
        self.win_next = False

    def wait_for_display(self):
        revision = self.desktop.surface_revision
        replaced = revision != self._surface_revision
        if replaced or self.desktop.waiting_for_frame:
            self._set_preview()
        if replaced:
            # Retire all references to the old Mac surface, including the
            # optional switch preview. A lock transition can be the same size.
            self._surface_revision = revision
            self._epoch += 1
            self._last_presented = self._still = None
            if self._recovery is not None:
                self._recovery.discard()
            self.canvas.itemconfigure(self.background, image='')
            self.photo = self.rendered = self.frame = None
            panel = getattr(self, 'actions_panel', None)
            if panel is not None:
                panel.stop()
        if (self.frame_wait and not replaced) or not self.desktop.waiting_for_frame:
            return
        self.frame_wait = True
        if getattr(self, 'diagnostics', None) and self.diagnostics.get():
            self.show_metrics()
        self.ime_anchor = None
        if self.paint_ack is not None:
            self.window.after_cancel(self.paint_ack)
            self.paint_ack = None
        self.lost_focus(keep_canvas=True)
        self.canvas.itemconfigure(self.marker, state='hidden')
        self.focused()

    def canvas_focus_out(self):
        if self._restart_prompt is not None:
            return  # Already disarmed before handing focus to the confirmation dialog.
        # WM_KILLFOCUS may already have disabled the native filter. Remember only
        # the previously armed canvas when another application takes focus.
        restore = (self.engaged and self.foreground and self.cross_keys and self.keyboard.get()
                   and not self.clip_job and not self.resume_wait and not self.controls.buttons
                   and self.window.focus_get() is None)
        bookmark = self._sync_link.bookmark() if restore and self._sync_link is not None else None
        self.lost_focus()
        if restore:
            self._return_generation = self.desktop.input_generation
            self._return_clipboard = bookmark

    def canvas_focus_in(self):
        generation, self._return_generation = self._return_generation, None
        if (generation is not None and self.current() and self.foreground and self.interactive
                and self.keyboard.get() and self.cross_keys and self.frame and not self.resume_wait
                and not self.clip_job and not self.desktop.legacy_wait and not self.desktop.waiting_for_frame
                and self.window.focus_get() == self.canvas and generation == self.desktop.input_generation):
            self.hub.release_others(self)
            self.engaged = True
        else:
            self._return_clipboard = None
        self.focused()
        # A physical paste can arrive before the first timer tick on return.
        if self._return_clipboard is not None:
            self.poll_sync()

    def lost_focus(self, *, keep_canvas=False):
        self._restart_pending = None
        if self._restart_prompt is not None:
            self._restart_prompt.cancel()
        self.stop_sync()
        self._return_generation = None
        if not keep_canvas:
            self.engaged = False
        self.release()
        if self.clip_job:
            self.cancel_clip()
        elif self.foreground and not self.closed and not keep_canvas and self.interactive and not self.desktop.legacy_wait:
            self.note.set('Windows 登录  ·  点击画面继续控制' if self.login else '点击画面继续控制')

    def arm_win(self):
        if (self.login or not self.foreground or not self.current() or not self.interactive
                or self.resume_wait or self.desktop.waiting_for_frame):
            return
        self.hub.release_others(self)
        self.keyboard.set(True)
        self.engaged = True
        self.canvas.focus_set()
        self.route()
        self.win_next = True
        self.note.set('下一组按键将附加远端 Win / ⌘')

    def edit_keys(self):
        if (self.login or not self.foreground or not self.current() or not self.interactive
                or self.resume_wait or self.desktop.waiting_for_frame):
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
            if viewer.closed or viewer.controls.platform != target or not viewer.interactive or viewer.login:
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

    def dispatch_win_shortcuts(self):
        if self.win_option is None and getattr(self.native, 'alt_escape', False) is not True:
            return
        if self.native.shortcut_gate is None:
            return
        gate = self.native.shortcut_gate
        if gate.pending:
            try:
                on_canvas = self.window.focus_get() == self.canvas
            except (KeyError, tk.TclError):
                on_canvas = False
            if not on_canvas:
                self.lost_focus()
                return
            gate.dispatch()
        if gate.failed:
            self.lost_focus()
            self.note.set('已释放键盘，点击画面继续控制')

    def change_win_shortcuts(self):
        if self.closed or not self.foreground:
            return
        self.canvas.focus_set()
        self.route()

    def cancel_pending_paste(self):
        self.pending_clipboard = None
        if self._sync_link is not None:
            self._sync_link.cancel_paste()
            self.desktop.cancel_paste()

    def stop_sync(self):
        self._return_clipboard = None
        self.cancel_pending_paste()
        link, self._sync_link = self._sync_link, None
        self._sync_warning = None
        if link is not None:
            link.close()

    def _sync_paste(self, link):
        # Never enter Tk from a native key dispatch. Retire any old warning
        # in the ordinary UI loop, without swallowing a more recent status.
        self._clear_paste_warning = True
        return link.paste()

    def poll_sync(self):
        if self._clear_paste_warning:
            self._clear_paste_warning = False
            if self._paste_warning and self.note.get() == self._paste_warning:
                self.note.set('')
            self._paste_warning = None
        if (not self.cross_keys or not self.desktop.receiver.supports(pc_pairing.CLIPBOARD_SYNC)
                or self.temporary or not self.current() or not self.foreground or not self.interactive
                or not self.engaged or self.clip_job or not self.native.enabled or self.resume_wait
                or self.window.focus_get() != self.canvas):
            if self._sync_link is not None:
                self.stop_sync()
            return
        generation = self.desktop.input_generation
        session = self.desktop.sync_session(generation)
        link = self._sync_link
        if link and (link.generation != generation or link.session != session):
            self.stop_sync()
            link = None
        if not session:
            self._return_clipboard = None
            return
        if link is None:
            mark, self._return_clipboard = self._return_clipboard, None
            last = mark[2] if mark and mark[:2] == (generation, session) else None
            self._sync_link = pc_sync_link.Link(self.desktop, self.hub.clipboard_lock, generation, session,
                                                last_active=last)
            return
        if link.failed.is_set():
            warning = ('未确认剪贴板内容，已停止粘贴' if link.unconfirmed else
                       '自动同步已暂停  ·  仍可用远端剪贴板或手动传输')
            if self._sync_warning != warning:
                self._sync_warning = warning
                self.note.set(warning)
            replacement = link.replacement()
            if replacement is not None:
                self.desktop.cancel_paste()
                self._sync_link = replacement
            return
        if self._sync_warning and link.ready.is_set():
            if self.note.get() == self._sync_warning:
                self.note.set('自动同步已恢复  ·  仅同步新复制的纯文字')
            self._sync_warning = None
        if link.ready.is_set() and link.model.refused.is_set():
            reason = link.model.take_refusal()
            if reason:
                self._paste_warning = {
                    'local': '本机内容无法同步  ·  请复制纯文字，或选择「剪贴板 → 远端粘贴」',
                    'conflict': '远端剪贴板已变化  ·  本次未粘贴，请确认后再按粘贴',
                    'failed': '远端写入失败  ·  本次未粘贴，请重新复制后再试',
                }[reason]
                self.note.set(self._paste_warning)
        guard = link.take_paste()
        if guard is not None:
            # This belongs to one explicit press waiting on the matching change.
            # A copy notification or unsolicited receipt can never queue keys.
            modifier = self.controls.shortcut_modifier
            held = self.controls.keys
            target = pc_keymap.SYSTEM if modifier == 91 else pc_keymap.CONTROL
            if any(pc_keymap.canonical(code) not in target for code in held):
                return
            events = []
            Controls(events.append).chord(*((86,) if held else (modifier, 86)))
            if not self.desktop.send_actions(events, generation=generation, paste_guard=guard):
                self.note.set('输入目标已变化或忙，未粘贴')

    def toggle_clipboard(self):
        if self.login:
            self.cross_keys = False
            self.clip_option.set(False)
            return
        self.cross_keys = self.clip_option.get()
        if not self.cross_keys:
            self.stop_sync()
            self.cancel_clip()
        self.canvas.focus_set()
        self.route()
        if self.desktop.receiver.supports(pc_pairing.CLIPBOARD_SYNC) and not self.temporary:
            self.note.set('自动同步已开启  ·  仅同步激活后新复制的纯文字' if self.cross_keys
                          else '自动同步已关闭  ·  快捷键仅操作远端剪贴板')
        else:
            self.note.set('已启用跨机文字 ' + self.clip_keys if self.cross_keys else self.clip_keys + ' 仅操作远端剪贴板')

    def key(self, vk, params, down):
        # Invoked inside a Windows message dispatch. Defer Tk operations until poll().
        if not self.foreground or (hasattr(self, 'native') and not self.native.enabled):
            return
        if vk in pc_keymap.SYSTEM and self.win_option is not None and not self.native.win_shortcuts:
            return
        if self.immersive and vk == 27 and down and not self.win_next and not self.controls.modified_escape():
            # A missed Alt down (e.g. focus was changing) must never turn
            # WM_SYSKEYDOWN / an auto-repeat into a standalone local Escape.
            if not params & ((1 << 29) | (1 << 30)):
                self.release()
                self.engaged = False
                self.events.put(EXIT_IMMERSIVE)
            return
        if not self.controls.accepts(vk):
            return
        if down and vk == 0x24 and self.controls.exit_held():
            self.release()
            self.events.put(None)
            return
        if down and self.login and pc_login_view.paste_shortcut(self.controls, vk, params):
            return
        action = (self.controls.clipboard_action(vk, params)
                  if self.cross_keys and down and not self.win_next and not self.login else None)
        if down and action != 86 and pc_keymap.canonical(self.controls.wire_code(vk, params)) not in pc_keymap.MODIFIERS:
            self.cancel_pending_paste()
        if action is not None:
            if self.desktop.receiver.supports(pc_pairing.CLIPBOARD_SYNC) and not self.temporary:
                # Preserve physical modifier ownership across repeated C/V.
                # Consume only V awaiting its write. Its unpaired up is ignored.
                if action == 86 and self._sync_link and not self._sync_paste(self._sync_link):
                    return
            else:
                revision = pc_clipboard.sequence()
                if action == 86 and revision and revision == self._clipboard_sequence:
                    # The physical modifier stays down until its own release.
                    events = []
                    Controls(events.append).chord(86)
                    self.desktop.send_actions(events, generation=self.desktop.input_generation)
                    return
                self.pending_clipboard = ('clipboard', action, self.desktop.input_generation, revision)
                self.events.put(self.pending_clipboard)
                return
        if (down and not params & (1 << 30) and getattr(self, 'legacy_mac_keys', False)
                and pc_keymap.canonical(self.controls.wire_code(vk, params)) in pc_keymap.LEGACY_UNAVAILABLE):
            self.events.put('当前 Mac 只支持小键盘数字和运算符兼容输入，此键需更新 Mac 端或自定义映射')
            self.win_next = False
            return
        attach = self.win_next and down and not params & (1 << 30)
        if attach:
            self.win_next = False
        self.controls.key(vk, params, down, with_system=attach)
        if down and self.ime_anchor and (vk in (8, 9, 13, 46) or 32 <= vk <= 40 or 48 <= vk <= 90 or vk in pc_keymap.PAD_VIRTUAL):
            self.ime_anchor.edited(time.monotonic())

    def fallback_key(self, event, down):
        if self.native.enabled:
            self.key(*fallback_key_data(event), down)
            return 'break'

    def mac_shortcut(self, codes):
        if self.cross_keys and self.controls.platform == 'macos' and codes in ((91, 67), (91, 86)):
            self.clipboard_shortcut(codes[1])
        else:
            self.chord(codes)

    def paste_local_text(self):
        # An explicit transfer is independent of the automatic shortcut setting.
        features = self.desktop.receiver
        if (self.temporary or features.features is None or not features.supports('clipboard-v1')
                or not self.foreground or not self.current() or not self.interactive
                or self.resume_wait or self.desktop.waiting_for_frame or self.clip_job):
            return
        self.exchange(True, paste=True, text_sequence=pc_clipboard.sequence())

    def clipboard_shortcut(self, action, *, expected=None):
        if (not self.cross_keys or not self.foreground or not self.current() or not self.interactive
                or self.resume_wait or self.desktop.waiting_for_frame or self.clip_job
                or not self.desktop.receiver.supports('clipboard-v1')):
            return
        if self.desktop.receiver.supports(pc_pairing.CLIPBOARD_SYNC) and not self.temporary:
            # Sync is independent of key presses, including copies from menus.
            link = self._sync_link
            if action == 67 or link is None or self._sync_paste(link):
                self.chord((self.controls.shortcut_modifier, action))
            return
        revision = pc_clipboard.sequence()
        if expected is not None and expected != revision:
            self.note.set('剪贴板已变化，请重新按下快捷键')
            return
        native_copy = (action == 67 and self.controls.platform == 'macos'
                       and not self.desktop.receiver.supports('clipboard-copy-v1'))
        if not revision or native_copy or (action == 86 and revision == self._clipboard_sequence):
            # An application menu may have updated the target clipboard since
            # our last exchange. Repeating Paste must not replace that content.
            if native_copy:
                self._clipboard_sequence = revision
            self.chord((self.controls.shortcut_modifier, action))
            return
        self.exchange(action == 86, paste=action == 86, copy=action == 67, text_sequence=revision)

    def chord(self, codes):
        if (self.login or not self.foreground or not self.current() or not self.interactive or self.clip_job
                or self.resume_wait or self.desktop.waiting_for_frame):
            return
        self.cancel_pending_paste()
        self.hub.release_others(self)
        self.controls.chord(*codes)
        self.canvas.focus_set()
        self.route()

    def commit(self, event):
        # A Windows IME callback can re-enter the window procedure. Recheck
        # session boundaries without making nested calls into Tk.
        if (self.login or not self.foreground or self.closed or not self.engaged or not self.interactive or not self.native.enabled
                or not self.frame or self.resume_wait or self.desktop.waiting_for_frame
                or self.clip_job is not None):
            return
        self.cancel_pending_paste()
        self.desktop.send(event)
        if self.ime_anchor:
            self.ime_anchor.edited(time.monotonic())

    def exchange(self, push, paste=False, copy=False, *, text_sequence=None):
        if (not self.foreground or not self.current() or not self.interactive or not self.job.peer.fingerprint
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
        self.stop_sync()
        self.canvas.focus_set()
        self.release()
        self.paste, self.copy = paste, copy
        desktop = self.desktop
        self.clip_generation = generation = desktop.input_generation
        modifier = self.controls.shortcut_modifier

        def trigger():
            events = []
            Controls(events.append).chord(modifier, 67)
            if peer.cancelled.is_set() or not desktop.send_actions(events, generation=generation):
                raise ValueError('输入目标已变化，未发送复制指令')

        def exchange(job):
            try:
                return pc_clipboard.exchange(peer, push, job.progress, trigger if copy else None,
                                             text_sequence=text_sequence)
            finally:
                lock.release()

        try:
            primary = self.job.peer
            peer = primary.visit.borrow() if self.temporary else Peer(self.hub.data, self.address, primary.port)
            peer.expected_pin = primary.fingerprint
            peer.expected_public_id = primary.public_id
            self.clip_job = Job(peer, exchange)
        except Exception:
            lock.release()
            self.route()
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
        if self.foreground and self.interactive and self.frame and not self.desktop.waiting_for_frame:
            return map_point(self.bounds(), self.frame[1].size, event.x, event.y, bool(self.controls.buttons))

    def move(self, event):
        if self.over_chrome(event):
            return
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

    def position_ime(self):
        if (self.login or not self.foreground or not self.interactive or not self.engaged or not self.native.enabled
                or not self.frame or self.resume_wait or self.clip_job or self.desktop.waiting_for_frame):
            return
        _, image, (x, y, visible) = self.frame
        if self.ime_anchor is None:
            point = (x, y) if visible else (image.width // 2, image.height // 2)
            anchor = CaretAnchor(point, image.size)
        else:
            anchor = self.ime_anchor
        self.native.position_ime(anchor.location(fit(image.size, self.bounds())))

    def click(self, event, number, down):
        if not self.foreground or not self.current() or self.over_chrome(event):
            return
        point = self.point(event)
        if point is not None:
            if down:
                self.cancel_pending_paste()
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
            # FocusIn can arrive after both edges. Record the intended position
            # now, but only update the OS caret once the canvas actually owns input.
            if (number == 1 and self.engaged and self.keyboard.get() and not self.login
                    and (down or number in self.controls.buttons)):
                self.ime_anchor = CaretAnchor(point, self.frame[1].size, sequence=self.frame[0],
                                              previous_hint=self.desktop.ime_hint)
                self.position_ime()
            self.pending_move = None
            self.dispatch_win_shortcuts()
            self.controls.button(number, down, point)

    def wheel(self, event):
        if self.over_chrome(event):
            return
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

    def next_picture(self, now):
        clock = self.paint_clock
        if clock and clock.period:
            generation = self.desktop.input_generation
            if not clock.due(now, generation):
                return None
        try:
            frame = self.desktop.frames.get_nowait()
        except queue.Empty:
            return None
        if clock and clock.period:
            earliest = clock.earliest if generation == clock.generation else None
            queued = self.desktop.frame_slot(frame[0], earliest, generation)
            clock.deliver(now, generation, queued)
        return frame

    def paint(self):
        if not self.foreground:
            return
        incoming = self.next_picture(time.perf_counter())
        self.wait_for_display()
        if (incoming is not None and self._surface_revision
                and not self.desktop.pending_picture(incoming[0])):
            return
        new = incoming is not None
        if new:
            self.frame = incoming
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
                scaled = scale_canvas(image, (width, height), self.desktop.text_detail)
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
            if (received and self.ime_anchor and self.ime_anchor.until and self.native.enabled
                    and not self.controls.buttons and not self.desktop.waiting_for_frame):
                self.ime_anchor.observe(self.rendered, image, update_box(image, self.rendered, image.size),
                                        time.monotonic())
            self.rendered, self.render_bounds = image, bounds
            new = True
        if new:
            self.cursor()
        if self.ime_anchor and self.native.enabled and not self.desktop.waiting_for_frame:
            # Metadata may arrive just after the associated frame. A late or
            # malformed hint has no effect on input, focus or the video stream.
            updated = (not self.controls.buttons
                       and self.ime_anchor.feedback(self.desktop.ime_hint, sequence, image.size))
            if new or updated:
                self.position_ime()
        if received:
            self.active_until = time.perf_counter() + .08
            # Tk can combine several updates into one redraw. Only the newest
            # confirmed sequence is then visible; its ACK covers older ones.
            if self.paint_ack is not None:
                self.window.after_cancel(self.paint_ack)
            self.paint_ack = self.window.after_idle(self.confirm_paint, sequence, self._epoch)

    def confirm_paint(self, sequence, epoch=None):
        if (not self.foreground or (epoch is not None and
                (epoch != self._epoch or not self.frame or self.frame[0] != sequence))):
            return
        self.paint_ack = None
        if not self.closed and (self._still is not None or self._recovery is not None):
            if not self._revalidate_recovery():
                return
        if not self.closed and self.desktop.presented(sequence):
            if self.frame and self.frame[0] == sequence:
                self._presented_epoch = self._epoch
            self.clear_recovery()
            self.apply_saved_resolution()
            if self.frame_wait:
                self.frame_wait = self.desktop.waiting_for_frame
                self.focused()
                self.cursor()
            self._set_preview(self.frame is not None and self.frame[0] == sequence)

    def poll(self):
        if self.closed:
            return
        started = time.perf_counter()
        if self.job.done.is_set():
            plan = None
            end = getattr(self.job, 'end_reason', None) or 'unknown'
            if (self.foreground and not self.desktop.legacy_wait and not self.temporary
                    and self.reconnect_option.get() and getattr(self.job, 'retryable', False)
                    and end in ('transport', 'network', 'unknown')
                    and self.job.peer.fingerprint):
                prior = self.job.resume
                attempts = prior.attempts if prior and time.monotonic() - self.connected_at < 60 else 0
                plan = self.reconnect_plan(attempts)
            manual = plan
            if (manual is None and self._binding is not None and not self.temporary
                    and end in ('transport', 'network', 'unknown')):
                manual = self.reconnect_plan()
            self.interruption = notices.Interruption(
                self.address, notices.target_label(self.address, self.display_name), end, manual)
            reason = self.job.error or '连接已结束'
            if self.desktop.legacy_wait:
                reason = '兼容模式  ·  ' + reason + '，请手动重连'
            self.close(reason, plan=plan)
            return
        if self._still is not None:
            self._check_preview()
            if self.closed:
                return
        if not self.foreground:
            self.timer = self.window.after(150, self.poll)
            return
        if self._live_preview and not self.current():
            self._set_preview()
        if self.frame_wait and not self.desktop.waiting_for_frame and self.frame:
            self.frame_wait = False
            self.apply_saved_resolution()
            self.focused()
            self.cursor()
            self._set_preview(True)  # A split-input fence can clear after the frame ACK.
        self.wait_for_display()
        if self._mic is not None:
            self.poll_mic()
        self.poll_sync()
        self.dispatch_win_shortcuts()
        while not self.events.empty():
            item = self.events.get()
            if item is EXIT_IMMERSIVE:
                self.escape_immersive()
            elif item is None:
                self.keyboard.set(False)
                self.route()
            elif isinstance(item, tuple):
                if (item is self.pending_clipboard and self.engaged and self.cross_keys
                        and self.native.enabled and self.window.focus_get() == self.canvas):
                    self.pending_clipboard = None
                    if len(item) == 4 and item[2] == self.desktop.input_generation:
                        self.clipboard_shortcut(item[1], expected=item[3])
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
                cancelled = job.peer.cancelled.is_set()
                note = job.error or ('已取消剪贴板传输' if cancelled else '剪贴板已同步')
                if not job.error and not cancelled and type(job.result) is int and job.result:
                    self._clipboard_sequence = job.result
                if self.paste and not job.error and not cancelled:
                    # Only the same live input generation may paste a confirmed
                    # write. Queue all four edges together, never recurse through
                    # the user-facing shortcut or replay a partial chord.
                    events = []
                    Controls(events.append).chord(self.controls.shortcut_modifier, 86)
                    if (not self.current() or self.window.focus_get() != self.canvas or self.resume_wait
                            or (job.result and pc_clipboard.sequence() != job.result)
                            or not self.interactive or not self.desktop.receiver.supports('clipboard-v1')
                            or not self.desktop.send_actions(events, generation=self.clip_generation)):
                        note = '剪贴板已发送，目标已变化或忙，未粘贴'
                self.route()
                self.note.set(note)
        if self.frame and time.monotonic() - self.last_status > .5:
            status = self.desktop.status
            width, height = self.frame[1].size
            detail = resolution_status(self.config, self.desktop.display_result, (width, height))
            if self.tab_bar is not None and not self.pause_supported:
                detail += '  ·  兼容模式，切换后需重连'
            limit = self.desktop.receiver.fps_limit
            if limit and limit < 30:
                detail += f'  ·  对端上限 {limit} fps'
            stats = self.desktop.metrics()
            self.info.set(session_summary((width, height), self.desktop.codec, stats, detail))
            if self.diagnostics.get():
                self.metrics.show(performance_text(status, stats, self.rate.get()))
            self.last_status = time.monotonic()
        # On Windows a short multi-ms wait commonly rounds up to 15.6 ms.
        # Poll quickly only during activity; an idle desktop uses a longer wait.
        # A wheel notch or key chord can start a new burst without mouse motion.
        active = max(self.active_until, self.desktop.input_active_until)
        delay = 1 if started < active or not self.desktop.frames.empty() else 15
        self.timer = self.window.after(delay, self.poll)

    def close(self, reason='已断开远程桌面', *, plan=None):
        if self.closed:
            return
        self.closed = True
        self.stop_mic()
        self._set_preview()
        self._restart_pending = None
        if self._restart_prompt is not None:
            self._restart_prompt.cancel()
        self.stop_sync()
        self.hide_focus_tip()
        self.window.after_cancel(self.timer)
        if self.paint_ack is not None:
            self.window.after_cancel(self.paint_ack)
        self.cancel_clip()
        self.release()
        self.native.close()
        self.desktop.cancel()
        if self.desktop.surface_revision != self._surface_revision:
            self._still = self._last_presented = None
        self._hide_recovery()
        try:
            # Install a pinned retry's read-only window before removing this
            # canvas so a brief link failure never flashes the device form.
            if hasattr(self.hub, 'viewer_closed'):
                self.hub.viewer_closed(self, reason, plan)
        finally:
            self._binding = self._still = self._last_presented = self.frame = self.rendered = self.photo = None
            self.window.destroy()
