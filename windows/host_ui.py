"""Tk widgets for the Windows receiver. All commands stay on Companion."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

BUILD = '0.14.0-rc.1'
VERSION = BUILD.replace('-rc.', ' RC ')
INK, PANEL, LINE = '#101820', '#172631', '#2b414c'
WHITE, SOFT, MUTED, MINT = '#f1f7fa', '#b3c6d2', '#94abbc', '#63dfc1'
TINT, DARK, WARN = '#1b3b3b', '#0f1d26', '#ffad9e'
FONT = 'Microsoft YaHei UI'


def window_size(screen_width, screen_height, scale):
    return min(round(960 * scale), screen_width - 24), min(round(710 * scale), screen_height - 88)


def glyph(name, color, size):
    """Small line icons on a 24-unit grid, supersampled for Windows."""
    image = Image.new('RGBA', (96, 96))
    d = ImageDraw.Draw(image)

    def line(*points, width=1.8):
        d.line(tuple(round(v*4) for v in points), color, round(width*4), joint='curve')

    def box(x, y, w, h, radius=2, fill=None, width=1.8):
        d.rounded_rectangle(tuple(round(v*4) for v in (x, y, x+w, y+h)),
                            radius*4, fill=fill, outline=color, width=round(width*4))

    if name == 'brand':
        d.rounded_rectangle((0, 0, 95, 95), 25, MINT)
        box(3.6, 4.8, 16.8, 12, 2.3, width=1.65)
        line(8, 19.6, 16, 19.6, width=1.65)
        line(12, 16.2, 12, 19.3)
        line(9.2, 8, 9.2, 13.6)
        line(14.8, 8, 14.8, 13.6)
        line(9.2, 10.8, 14.8, 10.8)
    elif name == 'monitor':
        box(1.8, 3.5, 20.4, 14, 2.6)
        line(7, 21, 17, 21)
        line(12, 17.5, 12, 21)
    elif name == 'out':
        line(4.5, 19.5, 18.7, 5.3, width=2.3)
        line(5.8, 5, 19, 5, 19, 18.2, width=2.3)
    elif name == 'copy':
        box(8, 8, 13, 14, 2.8)
        line(5, 16, 4, 16, 3, 15, 3, 4, 4.5, 2.5, 14.5, 2.5, 16, 4, 16, 5)
    elif name == 'refresh':
        d.arc((15, 15, 81, 81), 0, 303, fill=color, width=8)
        line(20, 2, 20, 8, 14, 8, width=2)
    elif name == 'inbox':
        line(2.5, 12, 6.2, 5, 17.8, 5, 21.5, 12, 21.5, 18, 20, 19.5,
             4, 19.5, 2.5, 18, 2.5, 12, 8, 12, 10, 15, 14, 15, 16, 12, 21.5, 12)
    elif name == 'shield':
        line(12, 2, 20, 5.2, 20, 12, 19, 15.5, 16.6, 18.6, 12, 22,
             7.4, 18.6, 5, 15.5, 4, 12, 4, 5.2, 12, 2)
        line(8, 11, 11, 14, 16, 9)
    elif name == 'stop':
        box(5, 5, 14, 14, 3, color)
    elif name == 'play':
        d.polygon([22, 14, 81, 48, 22, 82], color)
    elif name == 'folder':
        line(2, 18, 2, 5, 3, 4, 9, 4, 12, 7, 21, 7, 22, 8, 22, 18, 20, 20, 4, 20, 2, 18)
        line(2, 10, 22, 10)
    elif name == 'phone':
        box(5, 1.5, 14, 21, 3)
        line(10, 18.5, 14, 18.5)
    elif name == 'network':
        for r in (6, 10, 14):
            d.arc(((12-r)*4, (19-r)*4, (12+r)*4, (19+r)*4), 224, 316, fill=color, width=7)
        d.ellipse((42, 69, 54, 81), fill=color)
    elif name == 'log':
        box(4, 2, 16, 20)
        for y in (8, 12, 16):
            line(8, y, 16 if y < 16 else 13, y)
    elif name == 'transfer':
        line(2, 7, 20, 7, 15, 2)
        line(22, 17, 4, 17, 9, 22)
    elif name == 'info':
        d.ellipse((8, 8, 88, 88), outline=color, width=7)
        line(12, 11, 12, 17, width=2)
        d.ellipse((43, 25, 53, 35), fill=color)
    return image.resize((size, size), Image.Resampling.LANCZOS)


class Button(ttk.Button):
    # Some Tcl versions return a Tcl_Obj for -state. Preserve tk.Button's
    # string interface used by the standalone receiver and its startup check.
    def __getitem__(self, option):
        value = super().__getitem__(option)
        return str(value) if option == 'state' else value


class Theme:
    """Use ttk's native button bindings with scalable, rounded image borders."""
    def __init__(self, root, scale):
        self.root = root
        self.scale = scale
        self.icons = {}
        self.skins = []
        style = self.style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=self.font(14), background=PANEL, foreground=WHITE)
        style.configure('TEntry', fieldbackground=DARK, foreground=WHITE, insertcolor=MINT,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=7)
        style.map('TEntry', foreground=[('disabled', MUTED)],
                  bordercolor=[('focus', MINT), ('active', SOFT)],
                  lightcolor=[('focus', MINT)], darkcolor=[('focus', MINT)])
        style.configure('TCombobox', fieldbackground=DARK, foreground=WHITE, insertcolor=MINT,
                        background=DARK, arrowcolor=SOFT, bordercolor=LINE,
                        lightcolor=DARK, darkcolor=DARK, padding=7)
        style.map('TCombobox', fieldbackground=[('readonly', DARK)], foreground=[('disabled', MUTED), ('readonly', WHITE)],
                  selectbackground=[('readonly', DARK)], selectforeground=[('readonly', WHITE)],
                  bordercolor=[('focus', MINT), ('active', SOFT)],
                  arrowcolor=[('active', MINT)], background=[('active', DARK)])
        style.configure('Address.TCombobox', padding=(self.u(13), self.u(7)), arrowsize=self.u(19))
        root.option_add('*TCombobox*Listbox.background', PANEL)
        root.option_add('*TCombobox*Listbox.foreground', WHITE)
        root.option_add('*TCombobox*Listbox.selectBackground', TINT)
        root.option_add('*TCombobox*Listbox.selectForeground', MINT)
        style.configure('Vertical.TScrollbar', troughcolor=INK, background=LINE, bordercolor=INK,
                        lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED)
        self.frame_style('Panel', PANEL, LINE, 15)
        self.frame_style('Tile', '#213a44', '#213a44', 11)
        self.frame_style('Code', DARK, LINE, 13)
        self.frame_style('Ready', TINT, TINT, 13)
        self.frame_style('Idle', '#24343f', '#24343f', 13)
        self.switch_style()
        self.button_style('TButton', '#253c4b', '#315062', WHITE)
        self.button_style('Accent.TButton', MINT, '#86efd5', INK)
        self.button_style('Primary.TButton', MINT, '#86efd5', INK)
        self.button_style('Quiet.TButton', PANEL, '#233e4a', SOFT, compact=True)
        self.button_style('Outline.TButton', INK, '#22343f', SOFT, edge='#3b525e')
        self.button_style('Warning.TButton', '#352c31', '#533639', WARN)
        self.button_style('Tab.TButton', INK, '#1b2b37', SOFT, compact=True)
        self.button_style('Selected.TButton', TINT, '#244747', MINT, compact=True)
        # The picker and receiver share one Tcl interpreter and its named styles.
        root.handy_theme = self

    def u(self, pixels):
        return round(pixels * self.scale)

    def font(self, size, bold=False, family=FONT):
        return family, -self.u(size), 'bold' if bold else 'normal'

    def icon(self, name, color, size=18):
        key = name, color, size
        if key not in self.icons:
            self.icons[key] = ImageTk.PhotoImage(glyph(name, color, self.u(size)), master=self.root)
        return self.icons[key]

    def skin(self, fill, edge, radius, stroke=1, tile_size=40):
        radius = self.u(radius)
        # Tk tiles the middle region. A narrow strip can require tens of
        # thousands of native image draws for one resizable card.
        side = radius*2 + tile_size
        tile = Image.new('RGBA', (side*3, side*3))
        ImageDraw.Draw(tile).rounded_rectangle((0, 0, side*3-1, side*3-1), radius*3, fill,
                                               edge, self.u(stroke)*3)
        photo = ImageTk.PhotoImage(tile.resize((side, side), Image.Resampling.LANCZOS), master=self.root)
        self.skins.append(photo)
        return photo

    def frame_style(self, name, fill, border, radius):
        self.style.element_create(name, 'image', self.skin(fill, border, radius, tile_size=160),
                                  width=1, height=1, border=self.u(radius)+1, sticky='nsew')
        self.style.layout(name + '.TFrame', [(name, dict(sticky='nsew'))])
        self.style.configure(name + '.TFrame', background=PANEL if name in ('Tile', 'Code') else INK, padding=0)

    def switch_style(self):
        def track(on, focus=False):
            width, height = self.u(46), self.u(26)
            tile = Image.new('RGBA', (width*3, height*3), PANEL)
            draw = ImageDraw.Draw(tile)
            color = MINT if on else '#48616e'
            draw.rounded_rectangle((0, 0, width*3-1, height*3-1), height*1.5, color,
                                   WHITE if focus else color, 5)
            x = (width-height if on else 0)*3
            pad = self.u(4)*3
            draw.ellipse((x+pad, pad, x+height*3-pad-1, height*3-pad-1), INK if on else WHITE)
            photo = ImageTk.PhotoImage(tile.resize((width, height), Image.Resampling.LANCZOS), master=self.root)
            self.skins.append(photo)
            return photo
        self.style.element_create('Switch', 'image', track(False),
                                  ('selected', 'focus', track(True, True)),
                                  ('selected', 'active', track(True, True)),
                                  ('selected', track(True)), ('focus', track(False, True)),
                                  ('active', track(False, True)))
        self.style.layout('Switch.TCheckbutton', [
            ('Switch', dict(side='right')), ('Checkbutton.label', dict(side='left'))])
        self.style.configure('Switch.TCheckbutton', background=PANEL, foreground=SOFT)
        self.style.map('Switch.TCheckbutton', background=[('active', PANEL)], foreground=[('selected', MINT)])

    def button_style(self, name, fill, hover, fg, *, compact=False, edge=None):
        style = self.style
        element = 'Surface.' + name
        down = '#48b99f' if fill == MINT else '#1d313d'
        style.element_create(element, 'image', self.skin(fill, edge or fill, 9),
                             ('disabled', self.skin('#21313b', '#293a43', 9)),
                             ('pressed', self.skin(down, down, 9)),
                             ('focus', self.skin(fill, WHITE if fill == MINT else MINT, 9, 2)),
                             ('active', self.skin(hover, edge or hover, 9)),
                             width=1, height=1, border=self.u(10), padding=0, sticky='nsew')
        style.layout(name, [(element, dict(sticky='nsew', children=[
            ('Button.padding', dict(sticky='nsew', children=[('Button.label', dict(sticky='nsew'))]))]))])
        shell = INK if fill in (INK, TINT) or name == 'Primary.TButton' else PANEL
        style.configure(name, foreground=fg, background=shell,
                        width=0, anchor='center', borderwidth=0,
                        font=self.font(14, fill == MINT or name.endswith('Selected.TButton')),
                        padding=(self.u(12 if compact else 16), self.u(7 if compact else 9)))
        style.map(name, foreground=[('disabled', '#849aa8'), ('active', fg)],
                  background=[('disabled', shell), ('active', shell), ('pressed', shell)])

    def label(self, parent, text='', size=14, color=WHITE, bg=PANEL, bold=False, **kw):
        return tk.Label(parent, text=text, bg=bg, fg=color, font=self.font(size, bold),
                        anchor='w', justify='left', padx=0, pady=0, borderwidth=0, **kw)

    def button(self, parent, text, command, style='TButton', icon=None, color=SOFT, **kw):
        if icon:
            kw.update(image=self.icon(icon, color, 17), compound='left')
            text = '  ' + text
        return Button(parent, text=text, command=command, style=style, cursor='hand2', **kw)


class ReceiverWindow:
    """Shared responsive window and keyboard-accessible scrolling content."""
    def __init__(self, app):
        self.app = app
        root = self.root = app.root
        scale = min(1.5, max(1, round(float(root.tk.call('tk', 'scaling')) * .75 * 8) / 8))
        width, height = window_size(root.winfo_screenwidth(), root.winfo_screenheight(), scale)
        root.geometry(f'{width}x{height}')
        root.minsize(min(width, 780), min(height, 540))
        root.configure(bg=INK)
        self.theme = Theme(root, min(scale, max(1, width/850), max(1, height/620), 1.25))
        self.compact = False
        self.wheel = 0

    def _brand(self, name):
        t, root = self.theme, self.root
        u = t.u
        header = tk.Frame(root, bg=INK, padx=u(32), pady=u(17))
        header.pack(fill='x')
        logo = t.icon('brand', INK, 38)
        root.iconphoto(True, logo)
        tk.Label(header, text=' ' + name, image=logo, compound='left', bg=INK, fg=WHITE,
                 font=t.font(24, True, 'Segoe UI'), padx=0, pady=0, borderwidth=0).pack(side='left')
        return header

    def _viewport(self):
        root, u = self.root, self.theme.u
        self.scroll = ttk.Scrollbar(root, orient='vertical')
        self.canvas = tk.Canvas(root, width=1, height=1, bg=INK, highlightthickness=0, borderwidth=0,
                                yscrollincrement=u(22), yscrollcommand=self.scroll.set)
        self.canvas.pack(fill='both', expand=True)
        self.scroll.configure(command=self.canvas.yview)
        self.content = tk.Frame(self.canvas, bg=INK)
        self.content.columnconfigure(0, weight=1)
        self.window = self.canvas.create_window(0, 0, anchor='nw', window=self.content)
        self.canvas.bind('<Configure>', self._resize)
        self.content.bind('<Configure>', self._resize)
        root.bind('<MouseWheel>', self._wheel, add='+')
        root.bind('<FocusIn>', self._reveal, add='+')

    def _resize(self, _event=None):
        canvas = self.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 2 or height < 2:
            return
        compact = self.root.winfo_width() < self.theme.u(760) or height < self.theme.u(510)
        if self.compact != compact:
            self._density(compact)
            self.canvas.after_idle(self._resize)
        # A minimum row height fills spare space while letting Tk propagate
        # new natural heights (wrapped text, pending requests) to the canvas.
        self.content.rowconfigure(0, minsize=height)
        required = self.content.winfo_reqheight()
        canvas.itemconfigure(self.window, width=width)
        canvas.configure(scrollregion=(0, 0, width, max(required, height)))
        if required > height and not self.scroll.winfo_manager():
            self.scroll.pack(before=canvas, side='right', fill='y')
        elif required <= height and self.scroll.winfo_manager():
            self.scroll.pack_forget()
            canvas.yview_moveto(0)

    def _wheel(self, event):
        if self.scroll.winfo_manager():
            self.wheel += event.delta / 120
            steps = int(self.wheel)
            if steps:
                self.canvas.yview_scroll(-steps*3, 'units')
                self.wheel -= steps
        return 'break'

    def _reveal(self, event):
        if not self.scroll.winfo_manager() or not str(event.widget).startswith(str(self.content)):
            return
        y = event.widget.winfo_rooty() - self.canvas.winfo_rooty()
        below = y + event.widget.winfo_height() - self.canvas.winfo_height()
        if y < 0 or below > 0:
            self.canvas.yview_moveto((self.canvas.canvasy(0) + (y - 12 if y < 0 else below + 12))
                                      / self.content.winfo_height())


class Home(ReceiverWindow):
    def __init__(self, app, addresses):
        super().__init__(app)
        u = self.theme.u
        self.qr_size = u(200)
        self.headings = []
        self.rows = []
        self.tab = -1
        self._header()
        self._footer()
        self._viewport()
        self.pages = [tk.Frame(self.content, bg=INK, padx=u(32), pady=u(22)) for _ in self.tabs]
        self._receive(self.pages[0], addresses)
        self._permissions(self.pages[1])
        self._settings(self.pages[2])
        self.select(0)
        self.sync()

    def _density(self, compact):
        # Keep the font readable at 125/150%. Reallocate spacing and the QR
        # area on a small screen without recreating controls or losing focus.
        self.compact = compact
        u = self.theme.u
        for page in self.pages:
            page.configure(padx=22 if compact else u(32), pady=12 if compact else u(22))
        for heading in self.headings:
            heading.pack_configure(pady=(0, 10 if compact else u(18)))
        for row in self.rows:
            row.configure(pady=10 if compact else u(13))
        self.address_panel.configure(padding=(18, 12) if compact else (u(26), u(18)))
        self.request_panel.configure(padding=(18, 12) if compact else (u(26), u(17)))
        self.request_panel.pack_configure(pady=(12 if compact else u(16), 0))
        self.address.pack_configure(pady=(10, 8) if compact else (u(15), u(11)))
        self.address_tools.pack_configure(pady=(12 if compact else u(18), 0))
        self.qr_size = 186 if compact else u(200)
        self.holder.configure(width=self.qr_size, height=self.qr_size)
        self.app.qr_label.configure(wraplength=self.qr_size - u(30))
        self.request_state()
        if self.app.qr_source is not None:
            self.paint_qr()

    def empty_qr(self, message):
        self.app.qr_label.configure(image=self.theme.icon('shield', MUTED, 38), bg=DARK,
                                    text='\n' + message)
        self.app.qr_label.pack_configure(padx=14, pady=14)

    def paint_qr(self):
        size = self.qr_size
        source = self.app.qr_source.resize((size, size), Image.Resampling.NEAREST)
        mask = Image.new('L', (size, size))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size-1, size-1), size//16, fill=255)
        picture = Image.new('RGB', (size, size), PANEL)
        picture.paste(source, mask=mask)
        self.app.qr_image = ImageTk.PhotoImage(picture, master=self.root)
        self.app.qr_label.configure(image=self.app.qr_image, text='', bg=PANEL)
        self.app.qr_label.pack_configure(padx=0, pady=0)

    def _header(self):
        t, root = self.theme, self.root
        u = t.u
        header = self._brand('Handy')
        self.connect = t.button(header, '连接电脑', self.app.connect_pc, 'Primary.TButton', 'out', INK)
        self.connect.pack(side='right')
        nav = tk.Frame(header, bg=INK)
        nav.pack(expand=True)
        self.tabs = []
        for i, title in enumerate(('连接', '设备与权限', '设置与诊断')):
            button = t.button(nav, title, lambda idx=i: self.select(idx), 'Tab.TButton')
            button.pack(side='left', padx=u(3))
            self.tabs.append(button)
            button.bind('<Left>', lambda _, idx=i: self._navigate(idx-1))
            button.bind('<Right>', lambda _, idx=i: self._navigate(idx+1))
            root.bind(f'<Control-Key-{i+1}>', lambda _, idx=i: self._navigate(idx), add='+')
        root.bind('<Control-Tab>', lambda _: self._navigate(self.tab+1), add='+')
        root.bind('<Control-Shift-Tab>', lambda _: self._navigate(self.tab-1), add='+')
        tk.Frame(root, bg=LINE, height=1).pack(fill='x')

    def _footer(self):
        t, root = self.theme, self.root
        u = t.u
        footer = tk.Frame(root, bg=INK, padx=u(32), pady=u(12))
        footer.pack(side='bottom', fill='x')
        tk.Frame(root, bg=LINE, height=1).pack(side='bottom', fill='x')
        t.label(footer, 'Windows   /   ' + VERSION, 12, MUTED, INK).pack(side='right', padx=(u(12), 0))
        t.label(footer, image=t.icon('info', MUTED, 16), bg=INK).pack(side='left', padx=(0, u(8)))
        status = t.label(footer, size=13, color=SOFT, bg=INK, textvariable=self.app.status)
        status.pack(side='left', fill='x', expand=True)
        status.bind('<Configure>', lambda e: status.configure(wraplength=max(1, e.width)))
        self.viewer_address = None
        self.app.pc_banner = t.label(root, size=14, color=MINT, bg=TINT, bold=True)

    def _navigate(self, index):
        self.select(index % len(self.tabs))
        self.tabs[self.tab].focus_set()
        return 'break'

    def select(self, index):
        if index == self.tab:
            return
        if self.tab >= 0:
            self.pages[self.tab].grid_remove()
            self.tabs[self.tab].configure(style='Tab.TButton')
        self.tab = index
        self.tabs[index].configure(style='Selected.TButton')
        self.pages[index].grid(row=0, column=0, sticky='nsew')
        self.canvas.yview_moveto(0)
        self.canvas.after_idle(self._resize)

    def _heading(self, page, title):
        t = self.theme
        row = tk.Frame(page, bg=INK)
        self.headings.append(row)
        row.pack(fill='x', pady=(0, t.u(18)))
        t.label(row, title, 25, WHITE, INK, True).pack(side='left')
        return row

    def _receive(self, page, addresses):
        t, app = self.theme, self.app
        u = t.u
        heading = self._heading(page, '本机接收')
        self.badge = ttk.Frame(heading, style='Idle.TFrame', padding=(u(10), u(3)))
        self.badge.pack(side='left', padx=u(13))
        self.state = t.label(self.badge, size=13, color=SOFT, bg='#24343f')
        self.state.pack()
        self.toggle = t.button(heading, '', self._toggle)
        self.toggle.pack(side='right')
        self.attention = t.button(heading, '', self._manage_notice, 'Selected.TButton')
        self._notice = (None, None)
        panel = self.address_panel = ttk.Frame(page, style='Panel.TFrame', padding=(u(26), u(18)))
        panel.pack(fill='both', expand=True)
        qr = tk.Frame(panel, bg=PANEL)
        qr.pack(side='right', padx=(u(25), u(20)))
        holder = self.holder = ttk.Frame(qr, style='Code.TFrame', width=self.qr_size, height=self.qr_size)
        holder.pack()
        holder.pack_propagate(False)
        app.qr_label = t.label(holder, bg=DARK, color=SOFT, wraplength=self.qr_size-u(30))
        app.qr_label.configure(anchor='center', justify='center', compound='top')
        app.qr_label.pack(fill='both', expand=True)
        t.label(qr, '用 Handy 扫码添加', 14, SOFT).pack(pady=(u(10), 0))
        tk.Frame(panel, bg=LINE, width=1).pack(side='right', fill='y', padx=(u(34), u(10)), pady=u(8))
        address = tk.Frame(panel, bg=PANEL)
        address.pack(side='left', expand=True, fill='x')
        t.label(address, '  电脑地址', 17, WHITE, bold=True, image=t.icon('monitor', MINT, 21),
                compound='left').pack(anchor='w')
        self.address = ttk.Combobox(address, width=5, textvariable=app.address, values=addresses,
                                    font=t.font(26, True, 'Consolas'), style='Address.TCombobox')
        self.address.pack(fill='x', pady=(u(15), u(11)))
        self.address.bind('<<ComboboxSelected>>', lambda _: app.update_qr())
        self.address.bind('<Return>', lambda _: app.update_qr())
        self.address.bind('<MouseWheel>', self._wheel)
        app.address.trace_add('write', app.address_edited)
        note = t.label(address, '在另一台设备输入此地址，或用手机、平板扫码。', 14, SOFT)
        note.pack(fill='x')
        note.bind('<Configure>', lambda e: note.configure(wraplength=max(1, e.width)))
        tools = self.address_tools = tk.Frame(address, bg=PANEL)
        tools.pack(anchor='w', pady=(u(18), 0))
        self.copy = t.button(tools, '复制地址', app.copy_address, 'TButton', 'copy', WHITE)
        self.copy.pack(side='left')
        self.regenerate = t.button(tools, '更新二维码', app.update_qr, 'Quiet.TButton')
        self.regenerate.pack(side='left', padx=(u(8), 0))
        box = self.request_panel = ttk.Frame(page, style='Panel.TFrame', padding=(u(26), u(17)))
        box.pack(fill='both', expand=True, pady=(u(16), 0))
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill='x')
        t.label(row, '连接请求', 17, WHITE, bold=True).pack(side='left')
        self.refresh = t.button(row, '刷新', app.refresh, 'Quiet.TButton', 'refresh')
        self.refresh.pack(side='right')
        self.empty = tk.Frame(box, bg=PANEL)
        self.empty.pack(expand=True, pady=(u(10), u(12)))
        t.label(self.empty, image=t.icon('inbox', MUTED, 44)).pack(side='left', padx=(0, u(16)))
        t.label(self.empty, textvariable=app.request_summary, size=15, color=WHITE).pack(anchor='w')
        t.label(self.empty, '新设备请求连接时，请核对名称和地址后再允许。', 13, MUTED).pack(anchor='w', pady=(u(4), 0))
        self.review = tk.Frame(box, bg=PANEL)
        t.label(self.review, textvariable=app.request_summary, size=13, color=SOFT).pack(anchor='w', pady=(0, u(8)))
        app.requests = ttk.Combobox(self.review, width=5, textvariable=app.selection,
                                    state='readonly', font=t.font(14))
        app.requests.bind('<<ComboboxSelected>>', lambda _: self.request_state())
        app.requests.bind('<MouseWheel>', self._wheel)
        app.requests.pack(side='left', fill='x', expand=True)
        app.reject_button = t.button(self.review, '拒绝连接', app.cancel_pairing, state='disabled')
        app.reject_button.pack(side='right', padx=(u(8), 0))
        app.allow_button = t.button(self.review, '核对并允许', app.pair, 'Accent.TButton', state='disabled')
        app.allow_button.pack(side='right', padx=(u(12), 0))

    def request_state(self):
        app = self.app
        self.tabs[0].configure(text=f'连接 ({len(app.pending)})' if app.pending else '连接')
        if app.pending:
            self.empty.pack_forget()
            self.review.pack(fill='x', expand=True, pady=(self.theme.u(6), self.theme.u(8)))
            index = app.requests.current()
            valid = 0 <= index < len(app.pending) and not app.pending[index].get('legacy')
            app.allow_button.state(['!disabled' if valid else 'disabled'])
        else:
            self.review.pack_forget()
            self.empty.pack(expand=True, pady=(6, 8) if self.compact else (self.theme.u(10), self.theme.u(12)))

    def _row(self, group, icon, title, description, first=False, warning=False):
        t = self.theme
        u = t.u
        if not first:
            tk.Frame(group, bg=LINE, height=1).pack(fill='x')
        row = tk.Frame(group, bg=PANEL, pady=u(13))
        row.pack(fill='both', expand=True)
        self.rows.append(row)
        tile = ttk.Frame(row, style='Tile.TFrame', padding=u(10))
        tile.pack(side='left', padx=(0, u(16)))
        t.label(tile, image=t.icon(icon, WARN if warning else MINT, 22), bg='#213a44').pack()
        action = tk.Frame(row, bg=PANEL)
        action.pack(side='right', padx=(u(18), 0))
        body = tk.Frame(row, bg=PANEL)
        body.pack(fill='x', expand=True, side='left')
        t.label(body, title, 16, WARN if warning else WHITE, bold=True).pack(anchor='w')
        note = t.label(body, description, 13, SOFT)
        note.pack(fill='x', pady=(u(5), 0))
        note.bind('<Configure>', lambda e: note.configure(wraplength=max(1, e.width)))
        return action

    def _permissions(self, page):
        t, app = self.theme, self.app
        self._heading(page, '设备与权限')
        group = ttk.Frame(page, style='Panel.TFrame', padding=(t.u(24), t.u(6)))
        group.pack(fill='both', expand=True)
        slot = self._row(group, 'monitor', '已授权的电脑', '逐台查看、更改或撤销已授予的权限。', first=True)
        self.trusted = t.button(slot, '管理电脑', app.trusted_pcs)
        self.trusted.pack()
        slot = self._row(group, 'folder', '本机磁盘', '为指定设备开放磁盘，选择只读或允许上传。')
        app.grant_button = t.button(slot, '文件访问', app.manage_files)
        app.grant_button.pack()
        slot = self._row(group, 'phone', '手机与电脑同步', '核对手机请求，允许或停止双向同步剪贴板文字。')
        app.clipboard_button = t.button(slot, '手机剪贴板', app.manage_clipboard)
        app.clipboard_button.pack()
        slot = self._row(group, 'transfer', '快捷传输目录', '查看其他设备上传到传输目录的文件。')
        self.transfers = t.button(slot, '打开目录', app.open_transfers)
        self.transfers.pack()
        slot = self._row(group, 'shield', '清除全部授权', '接收端运行时可撤销所有配对，并断开当前会话。', warning=True)
        self.revoke = t.button(slot, '撤销全部设备', app.revoke, 'Warning.TButton')
        self.revoke.pack()

    def _settings(self, page):
        t, app = self.theme, self.app
        self._heading(page, '设置与诊断')
        group = ttk.Frame(page, style='Panel.TFrame', padding=(t.u(24), t.u(8)))
        group.pack(fill='both', expand=True)
        slot = self._row(group, 'monitor', '视频模式空闲省流',
                         '画面静止时减少重复帧，不改变画质。下次启动接收端生效。', first=True)
        self.saving = ttk.Checkbutton(slot, style='Switch.TCheckbutton', variable=app.desktop_mode,
                                      command=app.change_stream_mode, cursor='hand2')
        def update_switch(*_):
            self.saving.configure(text='已启用   ' if app.desktop_mode.get() else '已关闭   ')
        app.desktop_mode.trace_add('write', update_switch)
        update_switch()
        self.saving.pack()
        if app.network:
            slot = self._row(group, 'network', '专用网络', '停止接收后可检查授权、使用已有规则或撤销本目录规则。')
            self.network = t.button(slot, '网络授权', app.network_options)
            self.network.pack()
        slot = self._row(group, 'log', '连接日志', '查看连接进度、接收端错误和手机同步的诊断信息。')
        self.logs = t.button(slot, '查看日志', app.open_logs)
        self.logs.pack()
        slot = self._row(group, 'folder', '本机日志目录', '在资源管理器中查看本机保存的日志文件。')
        self.folder = t.button(slot, '打开日志目录', app.open_logs_folder)
        self.folder.pack()

    def _toggle(self):
        if self.can_stop:
            self.app.stop()
        else:
            self.app.start()

    def sync(self):
        app, t = self.app, self.theme
        runtime = app.runtime
        process = getattr(runtime, 'process', None)
        live = process is not None and process.poll() is None
        ready = live and runtime.client is not None and not app.transition
        stop = self.can_stop = live or app.transition == 'starting'
        state = live, ready, app.transition, app.closing
        if getattr(self, '_last_state', None) == state:
            return
        self._last_state = state
        label = {'starting': '正在启动', 'stopping': '正在停止'}.get(app.transition,
                '已就绪' if ready else '未就绪' if live else '已停止')
        self.badge.configure(style='Ready.TFrame' if ready else 'Idle.TFrame')
        self.state.configure(text='●  ' + label, fg=MINT if ready else SOFT, bg=TINT if ready else '#24343f')
        self.toggle.configure(text='  ' + ('取消启动' if app.transition == 'starting' else
                                           '停止接收' if stop else '开始接收'),
                              style='Outline.TButton' if stop else 'Primary.TButton',
                              image=t.icon('stop' if stop else 'play', SOFT if stop else INK, 16), compound='left')
        self.toggle.state(['disabled' if app.transition == 'stopping' or app.closing else '!disabled'])
        self.refresh.configure(image=t.icon('refresh', SOFT, 17) if ready else '',
                               text='  刷新' if ready else '刷新')
        for action in (self.refresh, self.revoke):
            action.state(['!disabled' if ready else 'disabled'])

    def show_viewer(self, viewer):
        address = viewer[2] if viewer else None
        if address == self.viewer_address:
            return
        self.viewer_address = address
        banner = self.app.pc_banner
        if viewer:
            banner.configure(text=f'远程桌面连接中    {address}    ·    可在「设备与权限」中撤销', anchor='center')
            banner.pack(before=self.canvas, fill='x', ipady=self.theme.u(7))
        else:
            banner.pack_forget()

    def approval(self, window, item, respond):
        """Build a local, non-blocking consent dialog. Decline has initial focus."""
        t = self.theme
        u = t.u
        width = u(458)
        body = tk.Frame(window, bg=INK, padx=u(22), pady=u(18))
        body.pack(fill='both', expand=True)
        t.label(body, '  允许这台设备连接吗？', 20, WHITE, INK, True, image=t.icon('shield', MINT, 23),
                compound='left').pack(anchor='w')
        t.label(body, '请确认是你刚刚发起的连接，再核对设备名称和来源地址。', 13, SOFT, INK,
                wraplength=width).pack(anchor='w', pady=(u(6), u(14)))
        identity = ttk.Frame(body, style='Panel.TFrame', padding=(u(16), u(12)))
        identity.pack(fill='x')
        t.label(identity, item['name'], 16, WHITE, PANEL, True, wraplength=width-u(32)).pack(anchor='w')
        t.label(identity, item['address'], 14, SOFT, wraplength=width-u(32)).pack(anchor='w', pady=(u(3), 0))
        access = None
        if item.get('check'):
            from windows.pc_ui import AccessForm
            tk.Frame(identity, bg=LINE, height=1).pack(fill='x', pady=u(9))
            code = tk.Frame(identity, bg=PANEL)
            code.pack(fill='x')
            t.label(code, '请核对两端安全码', 13, SOFT).pack(side='left')
            tk.Label(code, text=item['check'], bg=PANEL, fg=MINT,
                     font=t.font(22, True, 'Consolas'), padx=0, pady=0).pack(side='right')
            note = '默认仅显示。可在「设备与权限」中更改已授权电脑的权限。'
            access = AccessForm(body)
        else:
            note = ('允许后，对方可以查看和控制这台电脑，并收发传输目录中的文件。'
                    '访问本机磁盘还需你在「文件访问」中另行授权。')
        t.label(body, note, 13, SOFT, INK, wraplength=width).pack(anchor='w', pady=u(12))
        buttons = tk.Frame(body, bg=INK)
        buttons.pack(fill='x')
        deny = t.button(buttons, '拒绝', lambda: respond(False), 'Outline.TButton')
        deny.pack(side='right')
        t.button(buttons, '允许连接', lambda: respond(True), 'Primary.TButton').pack(side='right', padx=u(10))
        deny.focus_set()
        return access

    def notice(self, clipboard, files):
        if self._notice == (clipboard, files):
            return
        self._notice = clipboard, files
        self.tabs[1].configure(text='设备与权限' + ('  •' if clipboard or files else ''))
        if clipboard or files:
            self.attention.configure(text=clipboard or files)
            self.attention.pack(side='right', padx=(0, self.theme.u(10)))
        else:
            self.attention.pack_forget()

    def _manage_notice(self):
        clipboard, files = self._notice
        if clipboard:
            self.app.manage_clipboard()
        elif files:
            self.app.manage_files()
