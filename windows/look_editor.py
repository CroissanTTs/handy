"""Model picker and artwork used by both the controller and receiver."""

import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

from windows import visuals as v


def artwork(label, look, width, height, *, small=False):
    """Fit without clipping the case or stretching a portrait screen."""
    spec = (*look, width, height, small)
    if getattr(label, '_art_spec', None) == spec:
        return
    image = v.device_image(*look, small=small)
    bounds = image.getchannel('A').getbbox()
    image = image.crop(bounds)
    ratio = min(width / image.width, height / image.height)
    image = image.resize(
        (max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), Image.Resampling.LANCZOS
    )
    label.picture = ImageTk.PhotoImage(image, master=label)
    label.configure(image=label.picture)
    label._art_spec = spec


def tool(parent, theme, name, title, callback, *, panel=False):
    button = theme.button(
        parent, '', callback, 'Quiet.TButton' if panel else 'Ghost.TButton', image=theme.icon(name, v.TEXT, 18)
    )
    button.configure(takefocus=True)
    button.bind('<Enter>', lambda e: _hint(button, title, theme))
    button.bind('<FocusIn>', lambda e: _hint(button, title, theme))
    return button


def _hint(button, title, theme):
    # Inline keyboard and hover cue, with no extra top-level grabbing input.
    if hasattr(button, '_tip'):
        return
    surface = button.winfo_toplevel()

    def hide(event=None):
        if hasattr(button, '_tip'):
            tip = button._tip
            del button._tip
            if tip.winfo_exists():
                tip.destroy()

    label = button._tip = theme.label(surface, title, 12, v.INK, v.MENU)
    label.configure(padx=9, pady=5, borderwidth=1, relief='solid')
    left = button.winfo_rootx() - surface.winfo_rootx()
    top = button.winfo_rooty() - surface.winfo_rooty() + button.winfo_height() + 3
    if top + label.winfo_reqheight() > surface.winfo_height():
        top -= label.winfo_reqheight() + button.winfo_height() + 5
    label.place(x=max(0, min(left, surface.winfo_width() - label.winfo_reqwidth() - 6)), y=top)
    if not getattr(button, '_tip_bound', False):
        for event in ('<Leave>', '<Unmap>', '<FocusOut>', '<ButtonPress-1>', '<Destroy>'):
            button.bind(event, hide, add='+')
        button._tip_bound = True


def edit(root, theme, prefs, identity, detected, callback, *, incoming=False):
    t, u = theme, theme.u
    w = tk.Toplevel(root)
    w.title('Handy  ·  本机外观' if identity == 'local' else 'Handy  ·  设备外观')
    w.transient(root)
    w.configure(bg=v.BASE)
    page = tk.Frame(w, bg=v.BASE, padx=u(22), pady=u(17))
    page.pack(fill='both', expand=True)
    t.label(page, '本机外观' if identity == 'local' else '设备外观', 20, v.INK, v.BASE, True).pack(anchor='w')
    hint = ('仅更改本机上的显示。' if identity == 'local' else
            '设备名称优先显示。备注和外观只保存在本机。')
    t.label(page, hint, 13, v.MUTED, v.BASE).pack(
        anchor='w', pady=(4, u(14))
    )
    alias = tk.StringVar(w, prefs.label(identity))
    if identity.startswith('host:') or incoming:
        top = tk.Frame(page, bg=v.BASE)
        top.pack(fill='x', pady=(0, u(12)))
        t.label(top, '本地备注', 14, v.TEXT, v.BASE).pack(side='left', padx=(0, u(13)))
        ttk.Entry(top, textvariable=alias, font=t.font(14)).pack(fill='x', expand=True)
    core = tk.Frame(page, bg=v.BASE)
    core.pack(fill='both', expand=True)
    sample = ttk.Frame(core, style='Hero.TFrame', padding=u(15))
    sample.pack(side='left', fill='y', padx=(0, u(16)))
    stage = tk.Frame(sample, bg=v.SOFT, width=u(218), height=u(139))
    stage.pack(fill='both', expand=True)
    preview = t.label(stage, bg=v.SOFT)
    preview.configure(anchor='center')
    preview.place(relx=0.5, rely=0.5, anchor='center')
    title = t.label(sample, '', 16, v.INK, v.SOFT, True)
    title.pack(pady=(u(12), u(5)))
    colors = tk.Frame(sample, bg=v.SOFT)
    colors.pack()
    paint = t.label(sample, '', 13, v.MUTED, v.SOFT)
    paint.pack(pady=(u(2), u(9)))
    error = t.label(page, '', 12, v.RED, v.BASE)
    error.pack(anchor='w')
    options = tk.Frame(core, bg=v.BASE)
    options.pack(side='left', fill='both', expand=True)
    record = prefs.devices.get(identity, {})
    selected = tk.StringVar(w, record.get('kind', ''))
    finish = tk.StringVar(w, record.get('finish', ''))
    if identity == 'local':
        groups = ('win',)
    elif identity.startswith('mobile:'):
        groups = ('phone', 'tablet')
    elif incoming:
        groups = ('win', 'mac', 'phone', 'tablet')
    else:
        groups = ('win', 'mac')
    current = selected.get() or detected
    group = v.MODELS[v.normalized(current)[0]]['group']
    active = tk.StringVar(w, group if group in groups else groups[0])
    strip = tk.Frame(options, bg=v.BASE)
    strip.pack(fill='x')
    tabs = {}
    tiles = tk.Frame(options, bg=v.BASE)
    tiles.pack(fill='both', expand=True, pady=(u(10), 0))
    choices = {}

    def update():
        kind, color = v.normalized(selected.get() or detected, finish.get())
        title.configure(text=v.model_name(kind))
        paint.configure(text=v.DB['finishes'][color][0])
        artwork(preview, (kind, color), u(218), u(139))
        for child in colors.winfo_children():
            child.destroy()

        def choose(pick):
            if not selected.get():
                selected.set(kind)
            finish.set(pick)
            update()

        for name in v.MODELS[kind]['finishes']:
            text, hue = v.DB['finishes'][name]
            swatch = tk.Button(
                colors,
                text='✓' if name == color else ' ',
                width=2,
                height=1,
                relief='flat',
                cursor='hand2',
                bd=0,
                highlightthickness=0,
                fg='#191919' if int(hue[1:3], 16) > 134 else '#ffffff',
                bg=hue,
                activebackground=hue,
                font=t.font(13, True),
                command=lambda p=name: choose(p),
            )
            swatch.pack(side='left', padx=2)
            swatch.bind('<Enter>', lambda _, s=text: paint.config(text=s))
            swatch.bind('<Leave>', lambda _: paint.config(text=v.DB['finishes'][color][0]))
        for name, item in choices.items():
            item.configure(style='Selected.TButton' if selected.get() == name else 'Outline.TButton')

    def pick(key):
        selected.set(key)
        finish.set('')
        update()

    def redraw(group):
        active.set(group)
        for key, btn in tabs.items():
            btn.configure(style='Selected.TButton' if key == group else 'Ghost.TButton')
        choices.clear()
        for child in tiles.winfo_children():
            child.destroy()
        kinds = [key for key, item in v.MODELS.items() if item['group'] == group]
        auto = t.button(tiles, '跟随识别  ·  ' + v.model_name(detected), lambda: pick(''))
        auto.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 4))
        choices[''] = auto
        for i, key in enumerate(kinds):
            btn = t.button(tiles, v.model_name(key), lambda k=key: pick(k))
            btn.grid(row=i // 2 + 1, column=i % 2, padx=2, pady=2, sticky='ew')
            choices[key] = btn
        for col in range(2):
            tiles.columnconfigure(col, weight=1, uniform='cases', minsize=u(166))
        update()

    for g in groups:
        tabs[g] = t.button(strip, v.DB['groups'][g], lambda k=g: redraw(k), 'Ghost.TButton')
        tabs[g].pack(side='left', padx=(0, 3))
    redraw(active.get())

    def save():
        try:
            prefs.update(identity, label=alias.get(), kind=selected.get(), finish=finish.get())
        except (ValueError, OSError):
            error.config(text='外观未能保存，请检查数据目录或重新选择设备。')
            return
        w.destroy()
        callback()

    foot = tk.Frame(page, bg=v.BASE)
    foot.pack(fill='x')
    t.button(foot, '保存', save, 'Primary.TButton').pack(side='right')
    t.button(foot, '取消', w.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
    w.bind('<Escape>', lambda _: w.destroy())
    w.grab_set()
    return w
