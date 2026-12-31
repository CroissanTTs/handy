"""Clickable keys for named, outgoing shortcuts. Never reads the system keyboard."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import font as tkfont, ttk

from windows import pc_combo, pc_keymap as km, visuals as v
from windows.pc_ui import _theme, scroll_when_needed


HEIGHT = 6.18


@dataclass(frozen=True)
class Key:
    code: int
    label: str
    x: float
    y: float
    w: float = 1
    h: float = 1


def toggle(selected, code):
    """Modifier picks latch in either order. Selecting a new main key replaces it."""
    if code in selected:
        return tuple(k for k in selected if k != code)
    mods = [k for k in selected if k in km.MODIFIERS]
    main = [k for k in selected if k not in km.MODIFIERS]
    if code in km.MODIFIERS:
        mods.append(code)
    else:
        main = [code]
    if len(mods) + len(main) > 5:
        raise ValueError('组合最多包含 5 个键，请先取消一个已选键')
    return tuple(mods + main)


def width(platform):
    return 22.7


def geometry(platform):
    """Full 104 positions. Mac uses its own modifier order and key names."""
    caps = []
    mac = platform == 'macos'
    names = {v: k for k, v in km.key_names(platform).items()}

    def key(code, label, x, y, w=1, h=1):
        if isinstance(code, str):
            code = names[code]
        caps.append(Key(code, label, x, y + (.18 if y else 0), w, h))

    def row(text, x, y):
        for i, label in enumerate(text):
            key(label, label, x+i, y)

    key('Esc', 'Esc', 0, 0)
    for i in range(12):
        name = f'F{i+1}'
        key(name, name, 2 + i + (i // 4) * .5, 0)
    row('`1234567890-=', 0, 1)
    key('Backspace', 'Delete' if mac else 'Backspace', 13, 1, 2)
    key('Tab', 'Tab', 0, 2, 1.5)
    row('QWERTYUIOP[]', 1.5, 2)
    key('\\', '\\', 13.5, 2, 1.5)
    key('Caps Lock', 'Caps', 0, 3, 1.75)
    row("ASDFGHJKL;'", 1.75, 3)
    key('Enter', 'Return' if mac else 'Enter', 12.75, 3, 2.25)
    key(km.LEFT_SHIFT, 'Shift', 0, 4, 2.25)
    row('ZXCVBNM,./', 2.25, 4)
    key(km.RIGHT_SHIFT, 'Shift', 12.25, 4, 2.75)
    if mac:
        key(km.LEFT_CTRL, 'Control', 0, 5, 1.25)
        key(km.LEFT_ALT, 'Option', 1.25, 5, 1.5)
        key(km.LEFT_WIN, '⌘ Cmd', 2.75, 5, 1.5)
        key('空格', '空格', 4.25, 5, 5.25)
        key(km.RIGHT_WIN, '⌘ Cmd', 9.5, 5, 1.5)
        key(km.RIGHT_ALT, 'Option', 11, 5, 1.5)
        key('菜单键', '菜单', 12.5, 5, 1.25)
        key(km.RIGHT_CTRL, 'Control', 13.75, 5, 1.25)
    else:
        key(km.LEFT_CTRL, 'Ctrl', 0, 5, 1.5)
        key(km.LEFT_WIN, 'Win', 1.5, 5, 1.25)
        key(km.LEFT_ALT, 'Alt', 2.75, 5, 1.25)
        key('空格', '空格', 4, 5, 6)
        key(km.RIGHT_ALT, 'Alt', 10, 5, 1.25)
        key(km.RIGHT_WIN, 'Win', 11.25, 5, 1.25)
        key('菜单键', '菜单', 12.5, 5, 1.25)
        key(km.RIGHT_CTRL, 'Ctrl', 13.75, 5, 1.25)
    x = 15.35
    if mac:
        for i in range(3):
            key(f'F{13+i}', f'F{13+i}', x+i, 0)
        key('Help', 'Help', x, 1)
    else:
        key('Print Screen', 'PrtSc', x, 0)
        key('Scroll Lock', 'ScrLk', x+1, 0)
        key('Pause', 'Pause', x+2, 0)
        key('Insert', 'Ins', x, 1)
    key('Home', 'Home', x+1, 1)
    key('Page Up', 'PgUp', x+2, 1)
    key('Delete', 'Del', x, 2)
    key('End', 'End', x+1, 2)
    key('Page Down', 'PgDn', x+2, 2)
    key('↑', '↑', x+1, 4)
    row('←↓→', x, 5)
    x = 18.7
    key(0x1c5, 'Clear' if mac else 'Num', x, 1)
    for i, char in enumerate('/*-'):
        key('数字键盘 '+char, char, x+1+i, 1)
    for i, char in enumerate('789456123'):
        key('数字键盘 '+char, char, x + (i % 3), 2 + (i // 3))
    key('数字键盘 +', '+', x+3, 2, 1, 2)
    key('数字键盘 Enter', 'Enter', x+3, 4, 1, 2)
    key('数字键盘 0', '0', x, 5, 2)
    key('数字键盘 .', '.', x+2, 5)
    return tuple(caps)


def display_names(positions, platform):
    names = km.key_names(platform)
    if platform == 'macos':
        names.update({km.LEFT_WIN: '左 Cmd', km.RIGHT_WIN: '右 Cmd',
                      km.LEFT_ALT: '左 Option', km.RIGHT_ALT: '右 Option',
                      0x10e: 'Delete', 0x1d3: '向前删除', 0x11c: 'Return'})
    return tuple(names[code] for code in positions)


def format_positions(positions, platform):
    labels = display_names(positions, platform)
    symbols = {'左 Cmd': '⌘', '右 Cmd': '右 ⌘'}
    return '+'.join(symbols.get(label, label.removeprefix('左 ')) for label in labels)


def format_key(argument, platform, map_ctrl=True):
    return format_positions(pc_combo.key_positions(argument, platform, map_ctrl), platform)


def shortcut_labels(entries, key, platform, map_ctrl=True):
    """Keep the optional user name distinct from the displayed target keys."""
    argument = pc_combo.single_key(entries[key])
    name = entries.label(key)
    try:
        caption = format_key(argument, platform, map_ctrl)
    except ValueError:
        # An old shared entry may only be usable on the other keyboard.
        return name or format_key(argument, suggested_platform(argument)), '当前布局不支持'
    return name or caption, caption if name and name != caption else ''


def suggested_platform(argument):
    tokens = set((argument or '').upper().split('+'))
    if tokens.intersection(pc_combo.MAC_ONLY):
        return 'macos'
    # A legacy INSERT recipe has always previewed on the PC layout.
    if 'INSERT' in tokens and not {'CONTROL', 'CTRL'} <= tokens:
        return 'windows'
    if tokens.intersection(('CMD', 'RCMD', 'COMMAND', 'OPTION', 'ROPTION')) or {'CONTROL', 'CTRL'} <= tokens:
        # Old recipes may use CMD for a Windows key, or explicitly combine
        # CTRL and CMD. Avoid a duplicate key in the automatic Mac layout.
        try:
            pc_combo.chord(argument, mac=True)
        except ValueError:
            return 'windows'
        return 'macos'
    return 'windows'


def _surface(canvas, rect, radius, fill, edge, **kw):
    x, y, r, b = rect
    d = min(radius, (r-x)/2, (b-y)/2)
    return canvas.create_polygon(
        x+d, y, r-d, y, r, y, r, y+d, r, b-d, r, b, r-d, b, x+d, b,
        x, b, x, b-d, x, y+d, x, y, smooth=True, splinesteps=10,
        fill=fill, outline=edge, **kw)


class Keyboard(tk.Canvas):
    """One focus stop. Pointer clicks or arrows and Space operate the drawn keys."""
    def __init__(self, parent, choose, describe):
        self.theme = _theme(parent)
        super().__init__(parent, width=1, height=1, bg=v.RAIL, highlightthickness=0,
                         borderwidth=0, takefocus=True)
        self.choose = choose
        self.describe = describe
        self.bounds, self.items, self.fonts = {}, {}, {}
        self.hover = self.focused = self.pressed = None
        self.keycaps, self.selected = (), ()
        self.bind('<Configure>', self.draw)
        self.bind('<<HandyPaletteChanged>>', self.draw)
        self.bind('<Motion>', lambda e: self._hover(self.at(e.x, e.y)))
        self.bind('<Leave>', lambda _: self._hover(None))
        self.bind('<ButtonPress-1>', self.press)
        self.bind('<ButtonRelease-1>', self.click)
        self.bind('<FocusIn>', lambda _: self._focus(self.hover or (self.keycaps[0].code if self.keycaps else None)))
        self.bind('<FocusOut>', lambda _: self._focus(None))
        for key, direction in [('Left', (-1, 0)), ('Right', (1, 0)), ('Up', (0, -1)), ('Down', (0, 1))]:
            self.bind('<'+key+'>', lambda _, step=direction: self.navigate(*step))
        for key in ('space', 'Return'):
            self.bind('<'+key+'>', self.pick_focused)

    def show(self, platform, selected):
        self.platform = platform
        self.keycaps = geometry(platform)
        self.selected = selected
        self.hover = self.focused = self.pressed = None
        self.draw()

    def set_selection(self, selected):
        changed = set(self.selected).symmetric_difference(selected)
        self.selected = selected
        for code in changed:
            self.color(code)

    def _font(self, label, size, limit):
        for pixels in range(size, 6, -1):
            if pixels not in self.fonts:
                self.fonts[pixels] = tkfont.Font(self, family='Microsoft YaHei UI', size=-pixels)
            f = self.fonts[pixels]
            if f.measure(label) <= limit:
                return f
        return self.fonts[7]

    def draw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        if not self.keycaps or min(w, h) <= 20:
            return
        self.delete('all')
        self.bounds.clear()
        self.items.clear()
        self.fonts.clear()
        self.configure(bg=v.RAIL)
        u = self.theme.u
        pad = min(u(10), max(4, w//90))
        dx, dy = (w-2*pad)/width(self.platform), (h-2*pad)/HEIGHT
        gap = max(1, min(u(3), round(min(dx,dy)*.056)))
        size = max(9, min(u(14), round(dx*.36), round(dy*.45)))
        for key in self.keycaps:
            x, y = pad+round(key.x*dx)+gap, pad+round(key.y*dy)+gap
            r, b = pad+round((key.x+key.w)*dx)-gap, pad+round((key.y+key.h)*dy)-gap
            self.bounds[key.code] = rect = (x, y, r, b)
            label = key.label
            if r-x < self.theme.u(74) and label == 'Backspace':
                label = 'Back'
            shape = _surface(self, rect, u(6), v.PANEL, v.LINE)
            cap = self.create_text((x+r)//2, (y+b)//2, text=label, fill=v.INK,
                                   font=self._font(label, size, max(6, r-x-5)))
            self.items[key.code] = (shape, cap)
            self.color(key.code)

    def color(self, code):
        if code not in self.items:
            return
        selected, hot = code in self.selected, code == self.hover
        focused = code == self.focused
        fill = (v.ACCENT_HOVER if hot else v.ACCENT) if selected else (v.ACTIVE if hot else v.PANEL)
        edge = (v.INK if selected else v.ACCENT) if focused else (fill if selected else v.CONTROL)
        shape, cap = self.items[code]
        self.itemconfigure(shape, fill=fill, outline=edge, width=2 if focused else 1)
        self.itemconfigure(cap, fill=v.ON_ACCENT if selected else v.INK)

    def at(self, x, y):
        return next((k for k, (l, t, r, b) in self.bounds.items() if l <= x <= r and t <= y <= b), None)

    def _hover(self, code):
        if self.hover == code:
            return
        old, self.hover = self.hover, code
        self.configure(cursor='hand2' if code is not None else '')
        self.color(old)
        self.color(code)
        self.describe(code or self.focused)

    def _focus(self, code):
        old, self.focused = self.focused, code
        self.color(old)
        self.color(code)
        self.describe(code or self.hover)

    def press(self, event):
        self.pressed = self.at(event.x, event.y)
        if self.pressed is not None:
            self.focus_set()
            self._focus(self.pressed)

    def click(self, event):
        code, self.pressed = self.pressed, None
        if code is not None and self.at(event.x, event.y) == code:
            self.choose(code)

    def pick_focused(self, _):
        if self.focused is not None:
            self.choose(self.focused)
        return 'break'

    def navigate(self, dx, dy):
        if self.focused not in self.bounds:
            return 'break'
        def center(rect):
            l, t, r, b = rect
            return (l+r)/2, (t+b)/2
        x, y = center(self.bounds[self.focused])
        choices = []
        for code, rect in self.bounds.items():
            a, b = center(rect)
            forward = (a-x)*dx + (b-y)*dy
            if forward > 0:
                choices.append((forward + 2*abs((a-x)*dy - (b-y)*dx), code))
        if choices:
            self._focus(min(choices)[1])
        return 'break'


class _LocalDialog:
    def mapped(self, event):
        # A tab switch or minimize can hide the owner and its transient editor.
        # Never take input away from another visible dialog.
        w = self.window
        if event.widget is w and w.grab_current() in (None, self.previous_grab):
            w.grab_set()

    def unmapped(self, event):
        w = self.window
        if event.widget is w and w.winfo_exists() and w.grab_current() is w:
            w.grab_release()

    def cancel(self):
        if not self.window.winfo_exists():
            return
        self.window.destroy()
        if (self.previous_grab is not None and self.previous_grab.winfo_exists() and
                self.previous_grab.winfo_viewable() and self.previous_grab.grab_current() is None):
            self.previous_grab.grab_set()
        if self.parent.winfo_exists() and self.parent.winfo_viewable():
            self.parent.focus_set()


class ShortcutOrder(_LocalDialog):
    """Reorder the local draft. This window has no send or playback callback."""
    def __init__(self, parent, book, entries, saved, *, map_ctrl=True):
        self.parent, self.previous_grab = parent, parent.grab_current()
        self.book, self.previous, self.saved = book, entries.copy(), saved
        self.keys, self.dragging = entries.shortcuts(), None
        t = _theme(parent)
        u = t.u
        self.window = w = tk.Toplevel(parent)
        w.withdraw()
        w.transient(parent.winfo_toplevel())
        title = ('Mac' if book.platform == 'macos' else 'Windows') + ' 快捷键排序'
        w.title(title + '  ·  Handy')
        w.configure(bg=v.BASE, padx=u(18), pady=u(16))
        w.protocol('WM_DELETE_WINDOW', self.cancel)
        w.bind('<Escape>', lambda _: self.cancel())
        w.bind('<Map>', self.mapped, add='+')
        w.bind('<Unmap>', self.unmapped, add='+')
        width = min(u(608), w.winfo_screenwidth()-24)
        height = min(u(520), w.winfo_screenheight()-90)
        w.minsize(min(width, u(464)), min(height, u(304)))
        w.geometry(f'{width}x{height}')
        header = tk.Frame(w, bg=v.BASE)
        header.pack(fill='x')
        t.label(header, title, 18, v.INK, v.BASE, True).pack(side='left')
        self.save_button = t.button(header, '保存', self.save, 'Primary.TButton')
        self.save_button.pack(side='right')
        t.button(header, '取消', self.cancel, 'Outline.TButton').pack(side='right', padx=u(8))
        self.note = t.label(w, '上下拖动整行，或选中后点「上移」「下移」。保存后生效。', 13, v.MUTED, v.BASE)
        self.note.pack(fill='x', pady=u(12))
        footer = tk.Frame(w, bg=v.BASE)
        footer.pack(side='bottom', fill='x', pady=(u(12), 0))
        self.up = t.button(footer, '上移', lambda: self.move(-1), 'Outline.TButton')
        self.up.pack(side='left')
        self.down = t.button(footer, '下移', lambda: self.move(1), 'Outline.TButton')
        self.down.pack(side='left', padx=u(8))
        self.position = t.label(footer, '', 13, v.MUTED, v.BASE)
        self.position.pack(side='right')
        self.rows = rows = ttk.Treeview(w, columns=('drag', 'keys'), show='', selectmode='browse',
                                        style='Compact.Remote.Treeview', cursor='size_ns')
        rows.column('drag', width=u(64), anchor='center', stretch=False)
        rows.column('keys', width=u(320), anchor='w')
        scroll_when_needed(rows)
        rows.pack(fill='both', expand=True)
        for index, key in enumerate(self.keys):
            title, caption = shortcut_labels(entries, key, book.platform, map_ctrl)
            text = title + ('    ·    ' + caption if caption else '')
            rows.insert('', 'end', iid=str(index), values=('拖动', text))
        rows.bind('<<TreeviewSelect>>', self.update_buttons)
        rows.bind('<ButtonPress-1>', self.start_drag)
        rows.bind('<B1-Motion>', self.drag)
        rows.bind('<ButtonRelease-1>', self.end_drag)
        rows.bind('<Alt-Up>', lambda _: self.move(-1))
        rows.bind('<Alt-Down>', lambda _: self.move(1))
        if self.keys:
            rows.selection_set('0')
            rows.focus('0')
        self.update_buttons()
        w.deiconify()
        rows.focus_set()

    def order(self):
        return [self.keys[int(row)] for row in self.rows.get_children()]

    def update_buttons(self, _=None):
        selected = self.rows.selection()
        index = self.rows.index(selected[0]) if selected else -1
        self.up.state(['!disabled' if index > 0 else 'disabled'])
        self.down.state(['!disabled' if 0 <= index < len(self.keys)-1 else 'disabled'])
        self.save_button.state(['!disabled' if self.order() != self.keys else 'disabled'])
        self.position.configure(text=f'{index+1} / {len(self.keys)}')

    def move(self, offset):
        selected = self.rows.selection()
        if selected:
            row = selected[0]
            index = self.rows.index(row) + offset
            if 0 <= index < len(self.keys):
                self.rows.move(row, '', index)
                self.rows.see(row)
                self.update_buttons()
        return 'break'

    def start_drag(self, event):
        self.dragging = self.rows.identify_row(event.y)
        if self.dragging:
            self.rows.selection_set(self.dragging)
            self.rows.focus(self.dragging)
            self.rows.focus_set()
        return 'break'

    def drag(self, event):
        if self.dragging:
            height = self.rows.winfo_height()
            if event.y < 0 or event.y >= height:
                self.rows.yview_scroll(-1 if event.y < 0 else 1, 'units')
            target = self.rows.identify_row(max(2, min(height-3, event.y)))
            if not target and event.y > 0:
                target = self.rows.get_children()[-1]
            if target and target != self.dragging:
                self.rows.move(self.dragging, '', self.rows.index(target))
                self.update_buttons()
        return 'break'

    def end_drag(self, _):
        self.dragging = None
        return 'break'

    def save(self):
        try:
            entries = self.book.reorder(self.previous, self.order())
        except ValueError as exc:
            self.note.configure(text=str(exc), fg=v.RED)
            return
        except (OSError, RecursionError):
            self.note.configure(text='无法保存排序，请检查本机数据目录。', fg=v.RED)
            return
        self.cancel()
        self.saved(entries)


class ShortcutDialog(_LocalDialog):
    """Edit a local button or insert one step. No session sender is available here."""
    def __init__(self, parent, platform, commit, *, name='', argument=None, switchable=False,
                 step=False, map_ctrl=True):
        self.platform, self.commit, self.step = platform, commit, step
        self.saved_argument = argument
        self.selected = pc_combo.key_positions(argument, platform, map_ctrl) if argument else ()
        self.parent = parent
        self.previous_grab = parent.grab_current()
        t = self.theme = _theme(parent)
        u = t.u
        self.window = w = tk.Toplevel(parent)
        w.withdraw()
        title = '选择按键' if step else ('编辑快捷键' if argument else '新建快捷键')
        w.title(title + '  ·  Handy')
        w.transient(parent.winfo_toplevel())
        w.configure(bg=v.BASE)
        w.protocol('WM_DELETE_WINDOW', self.cancel)
        w.bind('<Escape>', lambda _: self.cancel())
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        dw, dh = min(u(1052), sw-24), min(u(558 if not step else 516), sh-90)
        w.minsize(min(dw, u(764)), min(dh, u(446 if not step else 404)))
        w.geometry(f'{dw}x{dh}')
        body = tk.Frame(w, bg=v.BASE, padx=u(23), pady=u(17))
        body.pack(fill='both', expand=True)
        top = tk.Frame(body, bg=v.BASE)
        top.pack(fill='x')
        t.label(top, title, 20, v.INK, v.BASE, True).pack(side='left')
        self.switches = {}
        if switchable:
            for key, text in [('macos', 'Mac'), ('windows', 'Windows')]:
                button = t.button(top, text, lambda p=key: self.switch(p), 'Tab.TButton')
                button.pack(side='right', padx=(u(4), 0))
                self.switches[key] = button
        else:
            text = 'Mac 键盘' if platform == 'macos' else 'Windows 键盘'
            t.label(top, text, 14, v.TEXT, v.BASE).pack(side='right')

        self.name = None
        if not step:
            line = tk.Frame(body, bg=v.BASE)
            line.pack(fill='x', pady=(u(13), 0))
            t.label(line, '名称（可选）', 14, v.TEXT, v.BASE).pack(side='left', padx=(0, u(16)))
            self.name = ttk.Entry(line, width=16, font=t.font(15))
            self.name.pack(side='left', fill='x', expand=True)
            self.name.insert(0, name)
            self.name.bind('<Return>', lambda _: self.save())
            self.auto_name = t.label(line, '', 13, v.MUTED, v.BASE)
            self.auto_name.pack(side='left', padx=(u(12), 0))

        line = tk.Frame(body, bg=v.BASE)
        line.pack(fill='x', pady=(u(12), u(10)))
        t.label(line, '已选按键', 14, v.TEXT, v.BASE).pack(side='left', padx=(0, u(16)))
        self.clear_button = t.button(line, '清空', self.clear, 'Ghost.TButton')
        self.clear_button.pack(side='right')
        self.preview = tk.Canvas(line, bg=v.BASE, borderwidth=0, highlightthickness=0,
                                 width=1, height=u(38))
        self.preview.pack(side='left', fill='x', expand=True)
        self.preview.bind('<Configure>', self.draw_preview)
        self.preview.bind('<<HandyPaletteChanged>>', self.draw_preview)
        self.preview.bind('<Button-1>', self.drop_chip)
        self.preview.bind('<Motion>', self.hover_chip)

        footer = tk.Frame(body, bg=v.BASE)
        footer.pack(side='bottom', fill='x', pady=(u(14), 0))
        self.save_button = t.button(footer, '添加一步' if step else '保存快捷键',
                                    self.save, 'Primary.TButton')
        self.save_button.pack(side='right')
        t.button(footer, '取消', self.cancel, 'Outline.TButton').pack(side='right', padx=u(8))
        self.note = tk.StringVar(w)
        self.status = t.label(footer, '', 13, v.MUTED, v.BASE, textvariable=self.note, width=1)
        self.status.pack(side='left', fill='x', expand=True)
        self.status.bind('<Configure>', lambda e: self.status.configure(wraplength=max(20, e.width-2)))
        self.keyboard = Keyboard(body, self.choose, self.describe)
        self.keyboard.pack(fill='both', expand=True)
        self.switch(platform)
        w.bind('<Map>', self.mapped, add='+')
        w.bind('<Unmap>', self.unmapped, add='+')
        w.deiconify()
        (self.name if self.name is not None else self.keyboard).focus_set()

    def switch(self, platform):
        if any(k not in km.key_names(platform) for k in self.selected):
            self.message('这个布局没有部分已选键，请先取消这些按键', True)
            return
        if self.platform != platform:
            self.saved_argument = None
        self.platform = platform
        for key, button in self.switches.items():
            button.configure(style='Selected.TButton' if key == platform else 'Tab.TButton')
        self.keyboard.show(platform, self.selected)
        self.update_choice()

    def message(self, text, error=False):
        self.error = error
        self.status.configure(fg=v.RED if error else v.MUTED)
        self.note.set(text)

    def describe(self, code):
        if getattr(self, 'error', False):
            return
        if code is not None:
            label = km.key_names(self.platform)[code]
            hint = '再次点击取消' if code in self.selected else '点击选择'
            self.note.set(f'{label}   ·   {hint}')
        else:
            self.note.set('再次点击取消，最多 5 个键。编辑时不会发送按键。')

    def update_choice(self):
        self.keyboard.set_selection(self.selected)
        self.draw_preview()
        if not self.step:
            title = format_positions(self.selected, self.platform) if self.selected else '按键名称'
            self.auto_name.configure(text='留空使用 ' + title)
        for button in (self.save_button, self.clear_button):
            button.state(['!disabled' if self.selected else 'disabled'])
        self.message('')
        self.describe(None)

    def choose(self, code):
        try:
            self.selected = toggle(self.selected, code)
        except ValueError as exc:
            self.message(str(exc), True)
            return
        self.saved_argument = None
        self.update_choice()

    def clear(self):
        self.selected, self.saved_argument = (), None
        self.update_choice()

    def draw_preview(self, _=None):
        c, u = self.preview, self.theme.u
        c.delete('all')
        c.configure(bg=v.BASE)
        self.chips = []
        w, h = c.winfo_width(), c.winfo_height()
        if not self.selected:
            c.create_text(u(2), h//2, text='在下方键盘上选择单键或组合键',
                          font=self.theme.font(14), fill=v.MUTED, anchor='w')
            return
        labels = display_names(self.selected, self.platform)
        for size in range(u(14), 7, -1):
            self.chip_font = font = tkfont.Font(c, family='Microsoft YaHei UI', size=-size, weight='bold')
            widths = [font.measure(text)+round(size*1.7) for text in labels]
            if sum(widths) + (len(labels)-1)*u(23) < w:
                break
        x = 1
        for index, (code, label, span) in enumerate(zip(self.selected, labels, widths)):
            if index:
                c.create_text(x+u(11), h//2, text='+', font=self.theme.font(15), fill=v.MUTED)
                x += u(23)
            _surface(c, (x, 2, x+span, h-2), u(7), v.TINT, v.PALETTES[v.MODE]['accentLine'])
            c.create_text(x+span//2, h//2, text=label, font=font, fill=v.ACCENT)
            self.chips.append((x, x+span, code))
            x += span

    def chip(self, event):
        return next((code for l, r, code in self.chips if l <= event.x < r), None)

    def drop_chip(self, event):
        code = self.chip(event)
        if code is not None:
            self.choose(code)

    def hover_chip(self, event):
        self.preview.configure(cursor='hand2' if self.chip(event) is not None else '')

    def save(self):
        if not self.selected:
            self.message('请在键盘上选择按键', True)
            return
        try:
            name = self.name.get().strip() if self.name is not None else ''
            argument = self.saved_argument or pc_combo.key_argument(self.selected, self.platform)
            self.commit(name, argument)
        except ValueError as exc:
            self.message(str(exc), True)
            return
        except (OSError, RecursionError):
            self.message('本机保存失败，请检查设置目录', True)
            return
        self.cancel()


def edit_button(parent, book, previous, saved, *, original=None, platform=None, map_ctrl=True):
    """Use one editor for the home page and an active desktop."""
    argument = pc_combo.single_key(previous[original]) if original is not None else None
    def commit(name, keys):
        target, before = book, previous
        if dialog.platform != book.platform:
            target = pc_combo.Favorites(book.path.parent, dialog.platform)
            before = target.read()
        entries = target.bind_shortcut(before, original, name, keys)
        saved(entries, entries.saved_key)

    dialog = ShortcutDialog(parent, platform or book.platform, commit, name=previous.label(original) or '',
                            argument=argument, switchable=platform is None and not argument, map_ctrl=map_ctrl)
    return dialog


def insert_step(parent, field, *, platform=None, preflight=None):
    def commit(_, keys):
        before = field.get('1.0', 'end-1c')
        addition = ('\n' if before and not before.endswith('\n') else '') + '按键 ' + keys
        if preflight is not None:
            preflight(before+addition)
        field.edit_separator()
        field.insert('end', addition)
        field.edit_separator()
        field.see('end')
    return ShortcutDialog(parent, platform or 'windows', commit, switchable=platform is None, step=True)
