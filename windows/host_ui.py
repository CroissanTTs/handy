"""Tk widgets for the Windows receiver. All commands stay on Companion."""

import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from windows import bonjour, visuals as v
from windows.window_caption import native_bar, watch_captions
from windows.visuals import (
    BASE as INK,
    PANEL,
    LINE,
    INK as WHITE,
    TEXT as SOFT,
    MUTED,
    ACCENT as MINT,
    TINT,
    RAIL as DARK,
    RED as WARN,
    symbol as glyph,
)

BUILD = '0.15.0-rc.45'
VERSION = BUILD.replace('-rc.', ' RC ')
FONT = 'Microsoft YaHei UI'


def window_size(screen_width, screen_height, scale):
    return min(round(1200 * scale), screen_width - 24), min(round(760 * scale), screen_height - 88)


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
        self.style = ttk.Style(root)
        self.style.theme_use('clam')
        watch_captions(root)
        self.apply()

    def apply(self):
        root, style = self.root, self.style
        self.skin_pos = 0
        style.configure('.', font=self.font(14), background=PANEL, foreground=WHITE)
        style.configure(
            'TEntry',
            fieldbackground=DARK,
            foreground=WHITE,
            insertcolor=MINT,
            bordercolor=LINE,
            lightcolor=LINE,
            darkcolor=LINE,
            padding=7,
        )
        style.map(
            'TEntry',
            foreground=[('disabled', MUTED)],
            bordercolor=[('focus', MINT), ('active', SOFT)],
            lightcolor=[('focus', MINT)],
            darkcolor=[('focus', MINT)],
        )
        style.configure(
            'TCombobox',
            fieldbackground=DARK,
            foreground=WHITE,
            insertcolor=MINT,
            background=DARK,
            arrowcolor=SOFT,
            bordercolor=LINE,
            lightcolor=DARK,
            darkcolor=DARK,
            padding=7,
        )
        style.map(
            'TCombobox',
            fieldbackground=[('readonly', DARK)],
            foreground=[('disabled', MUTED), ('readonly', WHITE)],
            selectbackground=[('readonly', DARK)],
            selectforeground=[('readonly', WHITE)],
            bordercolor=[('focus', MINT), ('active', SOFT)],
            arrowcolor=[('active', MINT)],
            background=[('active', DARK)],
        )
        style.configure('Address.TCombobox', padding=(self.u(13), self.u(7)), arrowsize=self.u(19))
        root.option_add('*TCombobox*Listbox.background', PANEL)
        root.option_add('*TCombobox*Listbox.foreground', WHITE)
        root.option_add('*TCombobox*Listbox.selectBackground', TINT)
        root.option_add('*TCombobox*Listbox.selectForeground', MINT)
        style.configure(
            'Vertical.TScrollbar',
            troughcolor=INK,
            background=LINE,
            bordercolor=INK,
            lightcolor=LINE,
            darkcolor=LINE,
            arrowcolor=MUTED,
        )
        self.frame_style('Panel', PANEL, LINE, 15)
        self.frame_style('Plain', INK, INK, 9)
        self.frame_style('Hero', v.SOFT, LINE, 15)
        self.frame_style('Selection', v.SOFT, v.SOFT, 9)
        self.frame_style('Rail', DARK, DARK, 9)
        self.frame_style('Tile', v.HOVER, v.HOVER, 11)
        self.frame_style('Code', DARK, LINE, 13)
        self.frame_style('Ready', TINT, TINT, 13)
        self.frame_style('Idle', v.SOFT, v.SOFT, 13)
        self.frame_style('DeviceSearch', v.SOFT, v.THIN, 10)
        self.frame_style('DeviceFocus', v.SOFT, MINT, 10)
        self.frame_style('DeviceRow', v.ACTIVE, v.CONTROL, 11)
        self.frame_style('DeviceHover', v.HOVER, v.HOVER, 11)
        self.frame_style('DeviceField', INK, v.CONTROL, 10)
        self.frame_style('DeviceFieldFocus', INK, MINT, 10)
        for surface in ('DeviceField', 'DeviceFieldFocus'):
            style.configure(surface + '.TFrame', background=PANEL)
        self.rate_style()
        self.switch_style()
        self.button_style('TButton', v.SOFT, v.ACTIVE, WHITE, edge=v.CONTROL)
        self.button_style('Accent.TButton', MINT, v.ACCENT_HOVER, v.ON_ACCENT)
        self.button_style('Primary.TButton', MINT, v.ACCENT_HOVER, v.ON_ACCENT)
        self.button_style('Quiet.TButton', PANEL, v.HOVER, SOFT, compact=True)
        self.button_style('Ghost.TButton', INK, v.HOVER, SOFT, compact=True)
        self.button_style('Outline.TButton', INK, v.HOVER, WHITE, edge=v.CONTROL)
        self.button_style('Warning.TButton', PANEL, v.ACTIVE, WARN, edge=LINE)
        self.button_style('Tab.TButton', DARK, v.HOVER, SOFT, compact=True)
        self.button_style('Selected.TButton', TINT, TINT, MINT, compact=True)
        self.button_style('DeviceRow.TButton', v.ACTIVE, v.HOVER, SOFT, compact=True)
        self.button_style('DeviceHover.TButton', v.HOVER, v.ACTIVE, SOFT, compact=True)
        self.button_style('DeviceSearch.TButton', v.SOFT, v.HOVER, SOFT, compact=True)
        for key, surface in (('DeviceRow', v.ACTIVE), ('DeviceHover', v.HOVER), ('DeviceSearch', v.SOFT)):
            name = key + '.TButton'
            style.configure(name, background=surface, padding=(self.u(7), self.u(7)))
            style.map(name, background=[('active', surface), ('pressed', surface)])
        self.button_style('DeviceAction.TButton', PANEL, v.HOVER, WHITE, edge=v.CONTROL)
        self.button_style('DeviceTool.TButton', PANEL, v.HOVER, SOFT, compact=True)
        self.button_style('ListTool.TButton', INK, v.HOVER, SOFT, compact=True)
        self.button_style('RailTool.TButton', DARK, v.HOVER, SOFT, compact=True)
        style.configure('RailTool.TButton', background=DARK, padding=(self.u(8), self.u(8)))
        style.map('RailTool.TButton', background=[('active', DARK), ('pressed', DARK)])
        for name in ('DeviceTool.TButton', 'ListTool.TButton'):
            style.configure(name, padding=(self.u(7), self.u(7)))
        for nav in ('Tab.TButton', 'Selected.TButton'):
            style.configure(nav, anchor='w', padding=(self.u(14), self.u(11)))
        style.configure(
            'Peers.Treeview',
            fieldbackground=PANEL,
            foreground=WHITE,
            background=PANEL,
            lightcolor=PANEL,
            darkcolor=PANEL,
            bordercolor=PANEL,
        )
        style.configure('Peers.Treeview.Heading', background=DARK, foreground=SOFT, bordercolor=LINE)
        style.map('Peers.Treeview.Heading', background=[('active', DARK)])
        style.map('Peers.Treeview', background=[('selected', TINT)], foreground=[('selected', WHITE)])
        style.configure(
            'Remote.Treeview',
            fieldbackground=INK,
            background=INK,
            foreground=WHITE,
            rowheight=self.u(54),
            borderwidth=0,
            font=self.font(15),
            bordercolor=INK,
            lightcolor=INK,
            darkcolor=INK,
        )
        style.configure(
            'Remote.Treeview.Heading',
            background=INK,
            foreground=MUTED,
            relief='flat',
            bordercolor=LINE,
            padding=(0, self.u(10)),
            font=self.font(13),
        )
        style.map('Remote.Treeview.Heading', background=[('active', v.HOVER)])
        style.map('Remote.Treeview', background=[('selected', TINT)], foreground=[('selected', WHITE)])
        style.configure('Compact.Remote.Treeview', rowheight=self.u(37), font=self.font(14))
        style.configure('TFrame', background=INK)
        style.configure('TLabel', background=INK, foreground=SOFT, font=self.font(14))
        style.configure('TCheckbutton', background=INK, foreground=WHITE)
        style.map('TCheckbutton', background=[('active', v.HOVER)], foreground=[('disabled', MUTED)])
        style.configure(
            'Treeview',
            background=PANEL,
            foreground=WHITE,
            fieldbackground=PANEL,
            bordercolor=LINE,
            rowheight=self.u(29),
        )
        style.map('Treeview', background=[('selected', TINT)], foreground=[('selected', WHITE)])
        style.configure('Treeview.Heading', background=DARK, foreground=SOFT, bordercolor=LINE)
        style.map('Treeview.Heading', background=[('active', v.HOVER)])
        style.map('TEntry', fieldbackground=[('readonly', DARK), ('disabled', v.SOFT)])
        style.configure(
            'Transfer.Horizontal.TProgressbar',
            troughcolor=DARK,
            background=MINT,
            bordercolor=LINE,
            lightcolor=MINT,
            darkcolor=MINT,
        )
        # The picker and receiver share one Tcl interpreter and its named styles.
        root.handy_theme = self

    def change(self, mode):
        """Keep live sessions, dialog state and timers intact while switching themes."""
        if v.MODE == mode:
            return
        previous = v.PALETTES[v.MODE]
        v.set_mode(mode)
        replacement = {}
        for role, color in previous.items():
            if color.startswith('#') and len(color) == 7 and role != 'well':
                # White is both a panel and the label on a primary button.
                replacement.setdefault(color.lower(), v.PALETTES[v.MODE][role])
        self.apply()
        for (name, color, size), photo in self.icons.items():
            photo.paste(glyph(name, color, self.u(size)))

        def recolor(widget):
            if isinstance(widget, (tk.Tk, tk.Toplevel)):
                native_bar(widget)
            if not isinstance(widget, ttk.Widget):
                options = {}
                for key in widget.keys():
                    if key in (
                        'background',
                        'foreground',
                        'activebackground',
                        'activeforeground',
                        'selectcolor',
                        'disabledforeground',
                        'selectbackground',
                        'selectforeground',
                        'highlightbackground',
                        'highlightcolor',
                        'insertbackground',
                    ):
                        old = str(widget.cget(key)).lower()
                        if old in replacement:
                            if 'foreground' in key and old == previous['onAccent'].lower():
                                options[key] = v.ON_ACCENT
                            else:
                                options[key] = replacement[old]
                if options:
                    widget.configure(**options)
                if isinstance(widget, tk.Canvas):
                    widget.event_generate('<<HandyPaletteChanged>>', when='tail')
            for child in widget.winfo_children():
                recolor(child)

        recolor(self.root)

    def photo(self, image):
        if self.skin_pos == len(self.skins):
            self.skins.append(ImageTk.PhotoImage(image, master=self.root))
        else:
            self.skins[self.skin_pos].paste(image)
        self.skin_pos += 1
        return self.skins[self.skin_pos - 1]

    def element(self, name, *args, **kw):
        if name not in self.style.element_names():
            self.style.element_create(name, *args, **kw)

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
        side = radius * 2 + tile_size
        tile = Image.new('RGBA', (side * 3, side * 3))
        ImageDraw.Draw(tile).rounded_rectangle(
            (0, 0, side * 3 - 1, side * 3 - 1), radius * 3, str(fill), str(edge), self.u(stroke) * 3
        )
        return self.photo(tile.resize((side, side), Image.Resampling.BOX))

    def frame_style(self, name, fill, border, radius):
        self.element(
            name,
            'image',
            self.skin(fill, border, radius, tile_size=160),
            width=1,
            height=1,
            border=self.u(radius) + 1,
            sticky='nsew',
        )
        self.style.layout(name + '.TFrame', [(name, dict(sticky='nsew'))])
        self.style.configure(
            name + '.TFrame', background=PANEL if name in ('Tile', 'Code') else INK, padding=0
        )

    def rate_style(self):
        """Keep the combobox's built-in selection and keyboard navigation."""
        self.element('DeviceRate.surface', 'image', self.skin(INK, v.CONTROL, 9),
                     ('focus', self.skin(INK, MINT, 9)), ('active', self.skin(INK, SOFT, 9)),
                     width=1, height=1, border=self.u(10), sticky='nsew')
        self.element('DeviceRate.downarrow', 'image', self.icon('chevron-down', SOFT, 15),
                     ('active', self.icon('chevron-down', MINT, 15)), sticky='')
        self.style.layout('DeviceRate.TCombobox', [
            ('DeviceRate.surface', {'sticky': 'nsew', 'children': [
                ('DeviceRate.downarrow', {'side': 'right', 'sticky': 'ns'}),
                ('Combobox.padding', {'sticky': 'nsew', 'children': [
                    ('Combobox.textarea', {'sticky': 'nsew'})]})]})])
        self.style.configure('DeviceRate.TCombobox', background=PANEL, padding=(self.u(3), 0))
        self.style.map('DeviceRate.TCombobox', background=[('active', PANEL)],
                       fieldbackground=[('readonly', INK)], selectbackground=[('readonly', INK)])

    def switch_style(self):
        def track(on, focus=False, surface=PANEL):
            width, height = self.u(46), self.u(26)
            tile = Image.new('RGBA', (width * 3, height * 3), str(surface))
            draw = ImageDraw.Draw(tile)
            color = MINT if on else v.CONTROL
            draw.rounded_rectangle(
                (0, 0, width * 3 - 1, height * 3 - 1),
                height * 1.5,
                str(color),
                str(WHITE if focus else color),
                5,
            )
            x = (width - height if on else 0) * 3
            pad = self.u(4) * 3
            draw.ellipse(
                (x + pad, pad, x + height * 3 - pad - 1, height * 3 - pad - 1),
                str(v.ON_ACCENT if on else WHITE),
            )
            return self.photo(tile.resize((width, height), Image.Resampling.LANCZOS))

        for name, bg in (('Switch', PANEL), ('PageSwitch', INK)):
            self.element(
                name,
                'image',
                track(False, surface=bg),
                ('selected', 'focus', track(True, True, bg)),
                ('selected', 'active', track(True, True, bg)),
                ('selected', track(True, surface=bg)),
                ('focus', track(False, True, bg)),
                ('active', track(False, True, bg)),
            )
            self.style.layout(
                name + '.TCheckbutton', [(name, dict(side='right')), ('Checkbutton.label', dict(side='left'))]
            )
            self.style.configure(name + '.TCheckbutton', background=bg, foreground=SOFT)
            self.style.map(
                name + '.TCheckbutton', background=[('active', bg)], foreground=[('selected', MINT)]
            )

    def button_style(self, name, fill, hover, fg, *, compact=False, edge=None):
        style = self.style
        element = 'Surface.' + name
        down = v.ACCENT_HOVER if fill == MINT else v.ACTIVE
        self.element(
            element,
            'image',
            self.skin(fill, edge or fill, 9),
            ('disabled', self.skin(v.SOFT, LINE, 9)),
            ('pressed', self.skin(down, down, 9)),
            ('focus', self.skin(fill, WHITE if fill == MINT else MINT, 9, 2)),
            ('active', self.skin(hover, edge or hover, 9)),
            width=1,
            height=1,
            border=self.u(10),
            padding=0,
            sticky='nsew',
        )
        style.layout(
            name,
            [
                (
                    element,
                    dict(
                        sticky='nsew',
                        children=[
                            (
                                'Button.padding',
                                dict(sticky='nsew', children=[('Button.label', dict(sticky='nsew'))]),
                            )
                        ],
                    ),
                )
            ],
        )
        shell = DARK if name in ('Tab.TButton', 'Selected.TButton') else (INK if fill == INK else PANEL)
        style.configure(
            name,
            foreground=fg,
            background=shell,
            width=0,
            anchor='center',
            borderwidth=0,
            font=self.font(14, fill == MINT or name.endswith('Selected.TButton')),
            padding=(self.u(12 if compact else 16), self.u(7 if compact else 9)),
        )
        style.map(
            name,
            foreground=[('disabled', MUTED), ('active', fg)],
            background=[('disabled', shell), ('active', shell), ('pressed', shell)],
        )

    def label(self, parent, text='', size=14, color=WHITE, bg=PANEL, bold=False, **kw):
        return tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=color,
            font=self.font(size, bold),
            anchor='w',
            justify='left',
            padx=0,
            pady=0,
            borderwidth=0,
            **kw,
        )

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
        scale = min(1.5, max(1, round(float(root.tk.call('tk', 'scaling')) * 0.75 * 8) / 8))
        width, height = window_size(root.winfo_screenwidth(), root.winfo_screenheight(), scale)
        root.geometry(f'{width}x{height}')
        root.minsize(min(width, 780), min(height, 540))
        root.configure(bg=INK)
        self.theme = Theme(root, min(scale, max(1, width / 850), max(1, height / 620), 1.25))
        self.compact = False
        self.wheel = 0

    def _brand(self, name):
        t, root = self.theme, self.root
        u = t.u
        header = tk.Frame(root, bg=INK, padx=u(32), pady=u(17))
        header.pack(fill='x')
        logo = t.icon('brand', INK, 38)
        root.iconphoto(True, logo)
        tk.Label(
            header,
            text=' ' + name,
            image=logo,
            compound='left',
            bg=INK,
            fg=WHITE,
            font=t.font(24, True, 'Segoe UI'),
            padx=0,
            pady=0,
            borderwidth=0,
        ).pack(side='left')
        return header

    def _viewport(self):
        root, u = self.root, self.theme.u
        self.scroll = ttk.Scrollbar(root, orient='vertical')
        self.canvas = tk.Canvas(
            root,
            width=1,
            height=1,
            bg=INK,
            highlightthickness=0,
            borderwidth=0,
            yscrollincrement=u(22),
            yscrollcommand=self.scroll.set,
        )
        self.canvas.pack(fill='both', expand=True)
        self.scroll.configure(command=self.canvas.yview)
        self.content = tk.Frame(self.canvas, bg=INK)
        self.content.columnconfigure(0, weight=1)
        self.window = self.canvas.create_window(0, 0, anchor='nw', window=self.content)
        self.resize_timer = None
        self.canvas.bind('<Destroy>', self._cancel_resize)
        self.canvas.bind('<Configure>', self._resize)
        self.content.bind('<Configure>', self._resize)
        root.bind('<MouseWheel>', self._wheel, add='+')
        root.bind('<FocusIn>', self._reveal, add='+')

    def _cancel_resize(self, _event=None):
        if self.resize_timer:
            self.canvas.after_cancel(self.resize_timer)
            self.resize_timer = None

    def _resize_soon(self):
        if self.resize_timer:
            return

        def resize():
            self.resize_timer = None
            self._resize()

        self.resize_timer = self.canvas.after_idle(resize)

    def _resize(self, _event=None):
        canvas = self.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 2 or height < 2:
            return
        compact = self.root.winfo_width() < self.theme.u(760) or height < self.theme.u(510)
        if self.compact != compact:
            self._density(compact)
            self._resize_soon()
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
        if isinstance(event.widget, ttk.Treeview) and event.widget.yview() != (0.0, 1.0):
            return 'break'
        if self.scroll.winfo_manager():
            self.wheel += event.delta / 120
            steps = int(self.wheel)
            if steps:
                self.canvas.yview_scroll(-steps * 3, 'units')
                self.wheel -= steps
        return 'break'

    def _reveal(self, event):
        if not self.scroll.winfo_manager() or not str(event.widget).startswith(str(self.content)):
            return
        y = event.widget.winfo_rooty() - self.canvas.winfo_rooty()
        below = y + event.widget.winfo_height() - self.canvas.winfo_height()
        if y < 0 or below > 0:
            self.canvas.yview_moveto(
                (self.canvas.canvasy(0) + (y - 12 if y < 0 else below + 12)) / self.content.winfo_height()
            )


class Home(ReceiverWindow):
    """Receiver and outgoing sessions in one workspace, with stable tab identifiers."""

    names = ('share', 'access', 'settings', 'devices', 'files', 'combos')
    order = (3, 0, 4, 5, 1, 2)

    def __init__(self, app, addresses):
        from windows import device_profiles
        from windows.devices_ui import Devices
        from windows.workspace_pages import ActionsPage
        from windows.files_ui import FilesPage
        from windows.access_page import AccessPage

        self.prefs = v.Preferences(app.runtime.data)
        v.set_mode(self.prefs.mode)
        device_profiles.warm_up()
        super().__init__(app)
        t, u = self.theme, self.theme.u
        self.qr_size = u(200)
        self.headings, self.rows = [], []
        self.tab = -1
        self.qr_open = False
        self.current = ''
        self._header()
        self._footer()
        self._viewport()
        self.pages = [tk.Frame(self.content, bg=INK, padx=u(34), pady=u(22)) for _ in self.tabs]
        self._receive(self.pages[0], addresses)
        self.access = AccessPage(self, self.pages[1])
        self._settings(self.pages[2])
        self.files = FilesPage(self, self.pages[4])
        self.combos = ActionsPage(self, self.pages[5])
        self.hub = app.pc_hub = Devices(self, self.pages[3], addresses)
        self.select(3)
        # A click in the main window returns control to this workspace.
        # This bind tag is local to the root and excludes the viewer windows.
        self.root.bind('<ButtonPress-1>', lambda _: self.hub.leave_canvas()
                       if self.hub.current_viewer is not None else None, add='+')
        self.sync()
        self.refresh_art()
        self.art_timers = (self.root.after(350, self.refresh_art), self.root.after(3000, self.refresh_art))

    def _density(self, compact):
        self.compact = compact
        t, u = self.theme, self.theme.u
        narrow = self.root.winfo_width() < u(942)
        self.rail.configure(width=u(169 if narrow else 210))
        for page in self.pages:
            if page is self.pages[3]:
                page.configure(padx=u(16 if narrow else 32), pady=u(14 if compact else 26))
            else:
                page.configure(padx=16 if narrow else u(36), pady=12 if compact else u(21))
        for heading in self.headings:
            heading.pack_configure(pady=(0, 10 if compact else u(18)))
        for row in self.rows:
            row.configure(pady=5 if compact else u(8 if narrow else 12))
            if compact and narrow:
                row.note.pack_forget()
            elif not row.note.winfo_manager():
                row.note.pack(fill='x', pady=(u(5), 0))
        self.address_panel.configure(padding=(16, 11) if compact else (u(26), u(17)))
        self.request_panel.configure(padding=(16, 10) if compact else (u(25), u(16)))
        self.qr_size = 166 if compact else u(200)
        self.holder.configure(width=self.qr_size, height=self.qr_size)
        self.app.qr_label.configure(wraplength=self.qr_size - u(30))
        self.request_state()
        if self.app.qr_source is not None:
            self.paint_qr()

    def _resize(self, event=None):
        super()._resize(event)
        if self.canvas.winfo_width() < 5:
            return
        u = self.theme.u
        narrow = self.root.winfo_width() < u(942)
        desired = u(169 if narrow else 210)
        if int(self.rail['width']) != desired:
            self._density(self.compact)
        if self.current == 'access':
            self.access.resize(self.canvas.winfo_width())
        if self.current == 'devices' and hasattr(self, 'hub'):
            self.hub.fit_picture()
        if self.current == 'share':
            self._update_case()

    def refresh_art(self):
        from windows.device_profiles import local_kind
        from windows.look_editor import artwork

        self.detected = local_kind()
        self.local_look = self.prefs.look('local', self.detected)
        u = self.theme.u
        artwork(self.local_image, self.local_look, u(42), u(32), small=True)
        self.refresh_name()
        artwork(self.machine, self.local_look, u(244), u(137))
        self._update_case()

    def refresh_name(self):
        from windows import device_names

        name = device_names.label(self.prefs.path.parent, 'local')
        model = v.model_name(self.local_look[0])
        self.local_name.config(text=name or model.replace('Windows ', ''))
        self.machine_name.config(text=name or model)

    def rename_local(self):
        from windows import name_ui

        def finished(saved):
            if saved:
                self.refresh_name()
                self.hub.names.edited()
                self.app.status.set('本机名称已保存，连接时同步。')

        self.name_editor = name_ui.edit(self.root, self.theme, name_ui.Target(self.prefs.path.parent), finished)

    def edit_local(self):
        from windows.look_editor import edit

        self.local_editor = edit(self.root, self.theme, self.prefs, 'local', self.detected, self.refresh_art)

    def change_mode(self, mode):
        if self.app.closed or self.app.closing:
            return
        try:
            self.prefs.set_mode(mode)
        except OSError:
            self.app.status.set('主题未保存，请检查数据目录的写入权限')
            return
        self.theme.change(mode)
        self._logo()
        self._nav_state()
        self.mode.set('暖白陶橙' if v.MODE == 'light' else '石墨琥珀')
        self.app.pc_hub.refresh()
        self.access.refresh()
        self.refresh_art()

    def empty_qr(self, message):
        self.app.qr_label.configure(image=self.theme.icon('shield', MUTED, 38), bg=DARK, text='\n' + message)
        self.app.qr_label.pack_configure(padx=14, pady=14)

    def paint_qr(self):
        size = self.qr_size
        source = self.app.qr_source.resize((size, size), Image.Resampling.NEAREST)
        mask = Image.new('L', (size, size))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), size // 16, fill=255)
        picture = Image.new('RGB', (size, size), str(PANEL))
        picture.paste(source, mask=mask)
        self.app.qr_image = ImageTk.PhotoImage(picture, master=self.root)
        self.app.qr_label.configure(image=self.app.qr_image, text='', bg=PANEL)
        self.app.qr_label.pack_configure(padx=0, pady=0)

    def _logo(self):
        self.logo = ImageTk.PhotoImage(v.wordmark(self.theme.u(110)), master=self.root)
        self.logo_label.configure(image=self.logo)

    def _header(self):
        from windows.devices_ui import clickable
        from windows.look_editor import tool

        t, root, u = self.theme, self.root, self.theme.u
        root.iconphoto(True, t.icon('brand', MINT, 48))
        rail = self.rail = tk.Frame(root, bg=DARK, width=u(210))
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        tk.Frame(root, bg=LINE, width=1).pack(side='left', fill='y')
        self.logo_label = t.label(rail, bg=DARK)
        self.logo_label.pack(anchor='w', padx=u(24), pady=(u(23), u(32)))
        self._logo()
        self.tabs = [None] * len(self.names)
        titles = ('共享本机', '设备与权限', '设置', '我的电脑', '文件传输', '快捷操作')
        self.nav_icons = ('monitor-up', 'shield-check', 'settings', 'monitor', 'folder', 'command')

        def show_device():
            self.select_page('share')

        local = tk.Frame(rail, bg=DARK, pady=u(16))
        local.pack(side='bottom', fill='x', padx=u(17))
        self.local_image = t.label(local, bg=DARK)
        self.local_image.pack(side='left', padx=(0, u(10)))
        t.label(local, image=t.icon('chevron-right', MUTED, 14), bg=DARK).pack(side='right')
        self.local_name = t.label(local, '本机', 13, WHITE, DARK, True, width=1)
        self.local_name.pack(fill='x', pady=(0, u(3)))
        self.local_status = t.label(local, '准备中', 12, MUTED, DARK)
        self.local_status.pack(fill='x')
        clickable(local, show_device)
        tk.Frame(rail, bg=LINE, height=1).pack(side='bottom', fill='x', padx=u(18))
        self.heading_titles = list(titles)
        bottom = tk.Frame(rail, bg=DARK)
        bottom.pack(side='bottom', fill='x', padx=u(13), pady=u(12))
        self.quick_theme = tool(bottom, t, 'sun-moon', '切换深浅配色',
                                lambda: self.change_mode('light' if v.MODE == 'dark' else 'dark'))
        self.quick_theme.configure(style='RailTool.TButton')
        self.quick_theme.pack(side='right', padx=(u(2), 0))
        for index in self.order:
            if index == 4:
                tk.Frame(rail, bg=v.THIN, height=1).pack(fill='x', padx=u(25), pady=u(12))
            button = t.button(bottom if index == 2 else rail, '', lambda i=index: self.select(i), 'Tab.TButton')
            if index == 2:
                button.pack(side='left', fill='x', expand=True)
            else:
                button.pack(fill='x', padx=u(13), pady=u(3))
            self.tabs[index] = button
            for key, delta in (('Up', -1), ('Left', -1), ('Down', 1), ('Right', 1)):
                button.bind('<' + key + '>', lambda _, i=index, d=delta: self._navigate(i, d))
            root.bind(f'<Control-Key-{index+1}>', lambda _, i=index: self._navigate(i, 0), add='+')
        root.bind('<Control-Tab>', lambda _: self._navigate(self.tab, 1), add='+')
        root.bind('<Control-Shift-Tab>', lambda _: self._navigate(self.tab, -1), add='+')
        root.bind('<Escape>', self._escape, add='+')
        self._nav_state()

    def _escape(self, _):
        if self.qr_open:
            self.toggle_qr()
            return 'break'

    def _nav_state(self):
        self.quick_theme.configure(image=self.theme.icon('sun' if v.MODE == 'dark' else 'moon', SOFT, 18))
        for idx, b in enumerate(self.tabs):
            selected = idx == self.tab
            b.configure(
                style='Selected.TButton' if selected else 'Tab.TButton',
                text='    ' + self.heading_titles[idx],
                image=self.theme.icon(self.nav_icons[idx], MINT if selected else SOFT, 18),
                compound='left',
            )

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
        self.visit = None
        self.viewer_strip = tk.Frame(root, bg=TINT)
        self.app.pc_banner = t.label(self.viewer_strip, size=14, color=MINT, bg=TINT, bold=True)
        self.app.pc_banner.pack(side='left', expand=True, fill='x', ipady=u(7))
        self.end_visit = t.button(self.viewer_strip, '结束临时连接', self._end_visit, 'Outline.TButton')

    def _navigate(self, index, delta):
        chosen = self.order[(self.order.index(index) + delta) % len(self.order)]
        self.select(chosen)
        self.tabs[chosen].focus_set()
        return 'break'

    def select_page(self, name):
        self.select(self.names.index(name))

    def select(self, index):
        if hasattr(self, 'hub'):
            self.hub.leave_canvas()
        if index == self.tab:
            if index == 4:
                self.files.landing()
            return
        if self.tab >= 0:
            if self.tab in (3, 4) and hasattr(self, 'files'):
                self.files.abandon()
            self.pages[self.tab].grid_remove()
            if self.tab == 4:
                self.files.detach()
        if self.qr_open:
            self.toggle_qr()
        self.tab = index
        self.current = self.names[index]
        self._nav_state()
        self.pages[index].grid(row=0, column=0, sticky='nsew')
        if index == 0:
            self.refresh_art()
        elif index == 1:
            self.access.refresh()
        elif index == 3:
            self.app.pc_hub.refresh()
        elif index == 4:
            self.files.landing()
        elif index == 5:
            self.combos.refresh()
        self.canvas.yview_moveto(0)
        self._resize_soon()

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
        from windows.devices_ui import clickable

        heading = self._heading(page, '共享本机')
        self.badge = ttk.Frame(heading, style='Idle.TFrame', padding=(u(10), u(3)))
        self.badge.pack(side='left', padx=u(13))
        self.state = t.label(self.badge, size=13, color=SOFT, bg=v.SOFT)
        self.state.pack()
        self.toggle = t.button(heading, '', self._toggle)
        self.toggle.pack(side='right')
        self.attention = t.button(heading, '', self._manage_notice, 'Selected.TButton')
        self._notice = (None, None)
        from windows.temporary_ui import TemporaryShare

        self.temporary_selected = False
        tabs = tk.Frame(page, bg=INK)
        tabs.pack(fill='x', pady=(0, u(12)))
        self.regular_tab = t.button(tabs, '常规共享', lambda: self.switch_sharing(False), 'Selected.TButton')
        self.regular_tab.pack(side='left')
        self.temporary_tab = t.button(tabs, '临时共享', lambda: self.switch_sharing(True), 'Ghost.TButton')
        self.temporary_tab.pack(side='left', padx=u(8))
        self.signin_button = t.button(tabs, '无人值守', lambda: app.manage_unattended(), 'Quiet.TButton')
        self.publisher = bonjour.BonjourPublisher()
        self.discovery_lease = None
        self.discover_button = t.button(tabs, 'Apple 发现', self.toggle_discovery, 'Quiet.TButton')
        self.temporary = TemporaryShare(self, page, addresses)
        page = self.regular_body = tk.Frame(page, bg=INK)
        page.pack(fill='both', expand=True)
        panel = self.address_panel = ttk.Frame(page, style='Panel.TFrame', padding=(u(26), u(18)))
        panel.pack(fill='both', expand=True)
        self.case = tk.Frame(panel, bg=PANEL)
        self.machine = t.label(self.case, bg=PANEL)
        self.machine.pack()
        self.machine_name = t.label(self.case, '本机外观', 13, SOFT, wraplength=u(218))
        self.machine_name.pack(pady=(u(8), 0))
        clickable(self.machine, self.edit_local)
        clickable(self.machine_name, self.rename_local)
        qr = self.qr_frame = tk.Frame(panel, bg=PANEL)
        holder = self.holder = ttk.Frame(qr, style='Code.TFrame', width=self.qr_size, height=self.qr_size)
        holder.pack()
        holder.pack_propagate(False)
        app.qr_label = t.label(holder, bg=DARK, color=SOFT, wraplength=self.qr_size - u(30))
        app.qr_label.configure(anchor='center', justify='center', compound='top')
        app.qr_label.pack(fill='both', expand=True)
        t.label(qr, '用 Handy 扫码添加', 13, SOFT).pack(pady=(u(6), 0))
        address = self.address_area = tk.Frame(panel, bg=PANEL)
        address.pack(side='left', expand=True, fill='x')
        address_head = tk.Frame(address, bg=PANEL)
        address_head.pack(fill='x')
        t.label(
            address_head, '  电脑地址', 17, WHITE, bold=True, image=t.icon('monitor', MINT, 21), compound='left'
        ).pack(side='left')
        t.button(address_head, '本机名称', self.rename_local, 'Quiet.TButton', 'pencil-line').pack(side='right')
        self.address = ttk.Combobox(
            address,
            width=5,
            textvariable=app.address,
            values=addresses,
            font=t.font(26, True, 'Consolas'),
            style='Address.TCombobox',
        )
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
        self.qr_toggle = t.button(tools, '扫码配对', self.toggle_qr, 'Quiet.TButton', 'qr-code')
        self.qr_toggle.pack(side='left', padx=(u(7), 0))
        self.regenerate = t.button(tools, '更新二维码', app.update_qr, 'Quiet.TButton')
        panel.bind('<Configure>', lambda _: self._update_case())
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
        t.label(self.empty, '新设备请求连接时，请核对名称和地址后再允许。', 13, MUTED).pack(
            anchor='w', pady=(u(4), 0)
        )
        self.review = tk.Frame(box, bg=PANEL)
        t.label(self.review, textvariable=app.request_summary, size=13, color=SOFT).pack(
            anchor='w', pady=(0, u(8))
        )
        app.requests = ttk.Combobox(
            self.review, width=5, textvariable=app.selection, state='readonly', font=t.font(14)
        )
        app.requests.bind('<<ComboboxSelected>>', lambda _: self.request_state())
        app.requests.bind('<MouseWheel>', self._wheel)
        app.requests.pack(side='left', fill='x', expand=True)
        app.reject_button = t.button(self.review, '拒绝连接', app.cancel_pairing, state='disabled')
        app.reject_button.pack(side='right', padx=(u(8), 0))
        app.allow_button = t.button(self.review, '核对并允许', app.pair, 'Accent.TButton', state='disabled')
        app.allow_button.pack(side='right', padx=(u(12), 0))

    def _update_case(self):
        u = self.theme.u
        width = self.address_panel.winfo_width()
        effective = width / self.theme.scale
        wide = effective >= 715
        if getattr(self, 'case_state', None) == (wide, self.qr_open):
            return
        self.case_state = wide, self.qr_open
        self.case.pack_forget()
        self.qr_frame.pack_forget()
        self.address_area.pack_forget()
        if wide:
            (self.qr_frame if self.qr_open else self.case).pack(side='right', padx=(u(24), u(6)))
        self.address_area.pack(side='left' if wide else 'top', expand=True, fill='x')
        if self.qr_open and not wide:
            self.qr_frame.pack(pady=(u(12), 0))

    def toggle_qr(self):
        if not self.qr_open:
            if not self.can_share:
                return
            self.app.update_qr()
        self.qr_open = not self.qr_open
        self.qr_toggle.config(text='  收起二维码' if self.qr_open else '  扫码配对')
        if self.qr_open:
            self.regenerate.pack(side='left', padx=(self.theme.u(4), 0))
        else:
            self.regenerate.pack_forget()
        self._update_case()

    def request_state(self):
        app = self.app
        self.heading_titles[0] = f'共享本机 ({len(app.pending)})' if app.pending else '共享本机'
        self.tabs[0].configure(text='    ' + self.heading_titles[0])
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
        t.label(tile, image=t.icon(icon, WARN if warning else MINT, 22), bg=v.HOVER).pack()
        action = tk.Frame(row, bg=PANEL)
        action.pack(side='right', padx=(u(18), 0))
        body = tk.Frame(row, bg=PANEL)
        body.pack(fill='x', expand=True, side='left')
        row.heading = t.label(body, title, 16, WARN if warning else WHITE, bold=True)
        row.heading.pack(anchor='w')
        row.note = note = t.label(body, description, 13, SOFT)
        note.pack(fill='x', pady=(u(5), 0))
        note.bind('<Configure>', lambda e: note.configure(wraplength=max(1, e.width)))
        return action

    def _settings(self, page):
        t, app = self.theme, self.app
        self._heading(page, '设置')
        appearance = ttk.Frame(page, style='Panel.TFrame', padding=(t.u(24), t.u(6)))
        appearance.pack(fill='x', pady=(0, t.u(12)))
        slot = self._row(appearance, 'sun-moon', '外观', '切换配色不会中断连接。', first=True)
        self.mode = tk.StringVar(self.root, '暖白陶橙' if v.MODE == 'light' else '石墨琥珀')
        mode = ttk.Combobox(
            slot,
            textvariable=self.mode,
            state='readonly',
            width=11,
            font=t.font(14),
            values=('石墨琥珀', '暖白陶橙'),
        )
        mode.pack()
        mode.bind('<<ComboboxSelected>>', lambda _: self.change_mode(('dark', 'light')[mode.current()]))
        mode.bind('<MouseWheel>', self._wheel)
        slot = self._row(appearance, 'monitor-smartphone', '本机名称与外观', '名称在连接时同步，外观仅在本机生效。')
        t.button(slot, '修改名称', self.rename_local).pack(side='left', padx=(0, t.u(7)))
        t.button(slot, '更改外观', self.edit_local).pack(side='left')
        item = getattr(app, 'login_item', None)
        if item is not None:
            startup = self._row(appearance, 'monitor', '登录后自动启动 Handy', '仅当前用户，启动许可由系统管理。')
            declaration = startup.master.heading
            declaration.master.bind('<Configure>', lambda event: declaration.configure(
                text='登录后自动启动 Handy' if event.width >= t.u(177) else '登录后自动启动'
                if event.width >= t.u(118) else '登录启动'))
            enabled = tk.BooleanVar(self.root, False)
            snapshot = None

            def sync(*_):
                nonlocal snapshot
                snapshot = item.snapshot()
                state = snapshot[0]
                enabled.set(state == item.REGISTERED)
                toggle.configure(text={item.OFF: '未登记', item.REGISTERED: '已登记',
                                       item.OTHER_BUILD: '切换版本', item.UNAVAILABLE: '不可用'}[state] + '   ')
                toggle.state(['disabled' if state == item.UNAVAILABLE else '!disabled'])

            def change():
                try:
                    app.edit_login_item(snapshot, enabled.get())
                finally:
                    sync()

            toggle = ttk.Checkbutton(startup, style='Switch.TCheckbutton', variable=enabled,
                                     command=change, cursor='hand2')
            toggle.pack(side='left', padx=(0, t.u(8)))
            t.button(startup, '系统设置', app.startup_settings).pack(side='left')
            startup.bind('<Map>', sync)
            sync()
            receive = self._row(appearance, 'network', '打开 Handy 后自动接收', '')
            auto = tk.BooleanVar(self.root, False)

            def sync_receive(*_):
                auto.set(app.network.auto_receive())
                paused = auto.get() and app.network.paused()
                receive_switch.configure(text='已暂停   ' if paused else '已启用   ' if auto.get() else '已关闭   ')
                receive.master.note.configure(text=('接收已暂停，点「开始接收」后恢复。' if paused else
                    '仅用于常规共享，手动停止后暂停。' if auto.get() else '下次打开时请手动开始接收。'))

            def change_receive():
                app.edit_auto_receive(auto.get())
                sync_receive()

            receive_switch = ttk.Checkbutton(receive, style='Switch.TCheckbutton', variable=auto,
                                             command=change_receive, cursor='hand2')
            receive_switch.pack()
            receive.bind('<Map>', sync_receive)
            sync_receive()
        group = ttk.Frame(page, style='Panel.TFrame', padding=(t.u(24), t.u(8)))
        group.pack(fill='both', expand=True)
        slot = self._row(group, 'monitor', '视频模式空闲省流', '静止时减少重复帧，重启接收生效。', first=True)
        self.saving = ttk.Checkbutton(
            slot,
            style='Switch.TCheckbutton',
            variable=app.desktop_mode,
            command=app.change_stream_mode,
            cursor='hand2',
        )

        def update_switch(*_):
            self.saving.configure(text='已启用   ' if app.desktop_mode.get() else '已关闭   ')

        app.desktop_mode.trace_add('write', update_switch)
        update_switch()
        self.saving.pack()
        if app.network:
            slot = self._row(group, 'network', '专用网络', '停止接收后可检查或撤销授权。')
            self.network = t.button(slot, '网络授权', app.network_options)
            self.network.pack()
        slot = self._row(group, 'log', '连接日志', '查看两端的连接进度和错误。')
        self.logs = t.button(slot, '查看日志', app.open_logs)
        self.logs.pack(side='left', padx=(0, t.u(7)))
        self.folder = t.button(slot, '打开目录', app.open_logs_folder)
        self.folder.pack(side='left')

    def discoverable(self):
        """Only the live, regular Handy PC listener can be advertised."""
        app, temp = self.app, self.temporary
        runtime = app.runtime
        pc = getattr(runtime, 'office', None)
        process = getattr(runtime, 'process', None)
        return bool(not app.closing and not app.transition and not self.temporary_selected
                    and not temp.active and temp.diagnostic is None
                    and getattr(runtime, 'temporary', None) is None
                    and process is not None and process.poll() is None and runtime.client is not None
                    and pc is not None and getattr(pc, 'listening', False) is True
                    and pc.port == bonjour.PORT and pc.host in (None, '0.0.0.0', '::'))

    def stop_discovery(self):
        if self.discovery_lease is not None:
            self.discovery_lease = None
            self.publisher.stop()

    def toggle_discovery(self):
        from tkinter import messagebox
        app = self.app
        if self.discovery_lease is not None:
            self.stop_discovery()
            app.status.set('正在关闭 Apple 局域网发现，已有连接不受影响。')
        elif not self.discoverable():
            app.status.set('请先启动常规共享，确认电脑接收端已就绪。')
        else:
            address = app.address.get().strip()
            receiver = app.runtime.office
            if not bonjour.lan_address(address):
                app.status.set('请选择本机 Wi-Fi 或有线局域网地址。虚拟局域网请手动添加。')
                return
            if not messagebox.askyesno('本次共享允许 Apple 设备发现？',
                    f'同一局域网的设备将能查到 {address} 和接收端口。\n'
                    '连接仍需授权。停止接收、更改地址或切换临时共享会关闭发现。',
                    default='no', parent=self.root):
                return
            if not (self.discoverable() and app.runtime.office is receiver
                    and app.address.get().strip() == address):
                app.status.set('地址或接收状态已变化，请重新核对后开启。')
                return
            self.discovery_lease = receiver, address
            self.publisher.update(enabled=True, receiving=True, address=address, port=receiver.port)
            app.status.set('请在同一局域网的 Mac、iPhone 或 iPad 上打开查找。连接仍需核对授权。')
        self.sync_discovery()

    def sync_discovery(self):
        app = self.app
        eligible = self.discoverable()
        if self.discovery_lease is not None:
            receiver, address = self.discovery_lease
            if not eligible or app.runtime.office is not receiver or address != app.address.get().strip():
                self.stop_discovery()
            elif not self.publisher.pending and not self.publisher.active:
                app.status.set('Apple 局域网发现  ·  ' + self.publisher.status)
                self.stop_discovery()
        shown = self.discovery_lease is not None
        if shown:
            label = '关闭发现' if self.publisher.active else '取消发现'
        else:
            label = 'Apple 发现'
        state = (label, eligible, self.temporary_selected)
        if getattr(self, '_discovery_state', None) == state:
            return
        self._discovery_state = state
        self.discover_button.configure(text=label, style='Selected.TButton' if shown else 'Quiet.TButton')
        self.discover_button.state(['!disabled' if eligible or shown else 'disabled'])
        if self.temporary_selected:
            self.discover_button.pack_forget()
            if hasattr(self, 'signin_button'):
                self.signin_button.pack_forget()
        else:
            if getattr(app, 'unattended', None) is not None:
                self.signin_button.pack(side='right')
            self.discover_button.pack(side='right')

    def switch_sharing(self, temporary):
        if (temporary == self.temporary_selected or self.temporary.active
                or self.temporary.diagnostic is not None or self.app.closing):
            return
        if self.qr_open:
            self.toggle_qr()
        self.temporary_selected = temporary
        if temporary:
            self.regular_body.pack_forget()
            self.temporary.show()
        else:
            self.temporary.hide()
            self.regular_body.pack(fill='both', expand=True)
        self.canvas.yview_moveto(0)
        self.sync()
        self._resize_soon()

    def _toggle(self):
        if self.temporary_selected:
            self.temporary.toggle()
        elif self.can_stop:
            self.app.stop()
        else:
            self.app.start()

    def sync(self):
        app, t = self.app, self.theme
        runtime = app.runtime
        if hasattr(self, 'local_look') and not app.closing:
            from windows import name_ui

            version = name_ui.local_version(self.prefs.path.parent)
            if getattr(self, '_name_version', None) != version and not self.hub.job:
                self._name_version = version
                self.refresh_name()
                self.hub.refresh()
                if self.current == 'access':
                    self.access.refresh()
        process = getattr(runtime, 'process', None)
        live = process is not None and process.poll() is None
        ready = live and runtime.client is not None and not app.transition
        stop = self.can_stop = live or app.transition == 'starting'
        temporary = self.temporary
        temp_tab = self.temporary_selected
        active = temporary.active
        self.sync_discovery()
        state = (live, ready, app.transition, app.closing, temp_tab, active, temporary.diagnostic is not None)
        if getattr(self, '_last_state', None) == state:
            return
        self._last_state = state
        self.regular_tab.configure(style='Ghost.TButton' if temp_tab else 'Selected.TButton')
        self.regular_tab.state(['disabled' if active or temporary.diagnostic is not None else '!disabled'])
        self.temporary_tab.configure(style='Selected.TButton' if temp_tab else 'Ghost.TButton')
        self.can_share = bool(ready and not temp_tab)
        self.local_status.config(text='●  正在接收' if ready else '接收已暂停', fg=v.GREEN if ready else MUTED)
        self.qr_toggle.state(['!disabled' if self.can_share else 'disabled'])
        if not self.can_share and self.qr_open:
            self.toggle_qr()
        label = {'starting': '正在启动', 'stopping': '正在停止'}.get(
            app.transition, '已就绪' if ready else '未就绪' if live else '已停止'
        )
        action = '取消启动' if app.transition == 'starting' else '停止接收' if stop else '开始接收'
        disabled = bool(app.transition == 'stopping' or app.closing)
        if temp_tab:
            stop = active
            ready = bool(active and not app.transition) or ready
            if not app.transition:
                label = '限时共享中' if active else '常规共享中' if live else '未开始'
            action = ('取消启动' if app.transition == 'temporary' else '结束共享') if active else '开始临时共享'
            disabled |= bool(temporary.diagnostic is not None or (app.transition and not active))
            if active:
                label = {'temporary': '准备中', 'stopping': '正在结束'}.get(app.transition, label)
                temporary.show_clock()
        self.badge.configure(style='Ready.TFrame' if ready else 'Idle.TFrame')
        self.state.configure(text='●  ' + label, fg=v.GREEN if ready else SOFT, bg=TINT if ready else v.SOFT)
        self.toggle.configure(
            text='  ' + action,
            style='Outline.TButton' if stop else 'Primary.TButton',
            image=t.icon('stop' if stop else 'play', SOFT if stop else INK, 16),
            compound='left',
        )
        self.toggle.state(['disabled' if disabled else '!disabled'])
        ready = self.can_share
        self.refresh.configure(
            image=t.icon('refresh', SOFT, 17) if ready else '', text='  刷新' if ready else '刷新'
        )
        for action in (self.refresh, self.revoke):
            action.state(['!disabled' if ready else 'disabled'])

    def _end_visit(self):
        if self.visit is not None:
            self.visit.pairs.end_visit(self.visit)
            self.app.status.set('已结束本次临时访问。')

    def show_viewer(self, viewer):
        from windows.pc_pairing import TemporaryDesktop

        address = viewer[2] if viewer else None
        pairs = getattr(self.app.runtime.office, 'pc_pairs', None)
        visit = pairs.visit() if pairs and not self.app.transition else None
        if not isinstance(visit, TemporaryDesktop):
            visit = None
        if address == self.viewer_address and not self.visit and not visit:
            return
        self.viewer_address, self.visit = address, visit
        banner = self.app.pc_banner
        if visit:
            remaining = max(0, int(visit.deadline - time.monotonic()))
            status = address if viewer and viewer[0] == visit.public else '等待接入'
            banner.configure(
                text=f'临时访问    {status}    ·    {visit.access.summary()}    ·    剩余 {remaining//60:02}:{remaining%60:02}',
                anchor='center',
            )
            self.end_visit.pack(side='right', padx=self.theme.u(10), pady=self.theme.u(3))
            self.viewer_strip.pack(before=self.canvas, fill='x')
            return
        self.end_visit.pack_forget()
        if viewer:
            banner.configure(
                text=(f'临时共享中    {address}    ·    可在「共享本机」中结束' if self.temporary.active else
                      f'远程桌面连接中    {address}    ·    可在「设备与权限」中撤销'), anchor='center'
            )
            self.viewer_strip.pack(before=self.canvas, fill='x')
        else:
            self.viewer_strip.pack_forget()

    def approval(self, window, item, respond):
        """Build a local, non-blocking consent dialog. Decline has initial focus."""
        t = self.theme
        u = t.u
        width = u(458)
        body = tk.Frame(window, bg=INK, padx=u(22), pady=u(18))
        body.pack(fill='both', expand=True)
        t.label(
            body,
            '  允许这台设备连接吗？',
            20,
            WHITE,
            INK,
            True,
            image=t.icon('shield', MINT, 23),
            compound='left',
        ).pack(anchor='w')
        t.label(
            body, '请确认是你刚刚发起的连接，再核对设备名称和来源地址。', 13, SOFT, INK, wraplength=width
        ).pack(anchor='w', pady=(u(6), u(14)))
        identity = ttk.Frame(body, style='Panel.TFrame', padding=(u(16), u(12)))
        identity.pack(fill='x')
        from windows.look_editor import artwork

        summary = tk.Frame(identity, bg=PANEL)
        summary.pack(fill='x')
        art = t.label(summary, bg=PANEL)
        art.pack(side='left', padx=(0, u(12)))
        # The reported model is unverified at this point. Show only the pairing family.
        artwork(art, v.normalized('unknown' if item.get('check') else 'android'), u(65), u(45), small=True)
        t.label(
            summary, v.clean(item['name'], 64) or '新设备', 16, WHITE, PANEL, True, wraplength=width - u(112)
        ).pack(anchor='w')
        t.label(summary, item['address'], 14, SOFT, wraplength=width - u(112)).pack(anchor='w', pady=(u(3), 0))
        access = None
        if item.get('check'):
            from windows.pc_ui import AccessForm

            tk.Frame(identity, bg=LINE, height=1).pack(fill='x', pady=u(9))
            code = tk.Frame(identity, bg=PANEL)
            code.pack(fill='x')
            t.label(code, '请核对两端安全码', 13, SOFT).pack(side='left')
            tk.Label(
                code, text=item['check'], bg=PANEL, fg=MINT, font=t.font(22, True, 'Consolas'), padx=0, pady=0
            ).pack(side='right')
            if 'previous_access' not in item:
                note = '请先核对身份和授权范围。'
                access = AccessForm(body)
            elif item['previous_access'] is not None:
                previous = item['previous_access']
                note = '保留已选权限，直至撤销。新增权限请到「设备与权限」修改。'
                access = AccessForm(body, previous, limit=previous, grant=item.get('file_grant'))
            else:
                from windows.pc_pairing import Access, accepts_temporary

                note = ''
                access = AccessForm(body, Access(control=True, files=True, clipboard=True),
                                    first=True, allow_visit=accepts_temporary(item['name']))
        else:
            note = (
                '允许后，对方可以查看和控制这台电脑，并收发传输目录中的文件。'
                '访问本机磁盘还需你在「文件访问」中另行授权。'
            )
        description = t.label(body, note, 13, SOFT, INK, wraplength=width)
        description.pack(anchor='w', pady=u(12))
        buttons = tk.Frame(body, bg=INK)
        buttons.pack(side='bottom', fill='x')
        if access is not None and (access.limit is None or access.limit.view):
            t.button(buttons, '仅显示', access.view_only, 'Ghost.TButton').pack(side='left')
        deny = t.button(buttons, '拒绝', lambda: respond(False), 'Outline.TButton')
        deny.pack(side='right')
        confirm = t.button(buttons, '允许连接', lambda: respond(True), 'Primary.TButton')
        confirm.pack(side='right', padx=u(10))
        if access is not None:
            if access.first:
                access.description = description
                confirm.configure(width=11)
            access.confirm = confirm
            access.changed()
            if access.first:
                # Reserve the initial disk picker and explanation space. Changing
                # scope must never move a different consent button under the mouse.
                window.update_idletasks()
                window.minsize(window.winfo_reqwidth(), window.winfo_reqheight())
        deny.focus_set()
        return access

    def notice(self, clipboard, files):
        if self.current == 'access':
            self.access.refresh()
        if self._notice == (clipboard, files):
            return
        self._notice = clipboard, files
        self.heading_titles[1] = '设备与权限' + ('  •' if clipboard or files else '')
        self.tabs[1].configure(text='    ' + self.heading_titles[1])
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
