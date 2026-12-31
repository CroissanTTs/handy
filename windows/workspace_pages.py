"""Shortcut entry points shared with active viewer windows."""

import tkinter as tk
from tkinter import messagebox, ttk

from windows import pc_combo, pc_keyboard, visuals as v
from windows.look_editor import tool


def preview(macro):
    """Match the LF-delimited compiler and never show literal text in the list."""
    try:
        pc_combo.Favorites.check('组合', macro)
    except ValueError:
        return '无效组合'
    steps = []
    for line in macro.replace('\r\n', '\n').split('\n'):
        if not line.strip():
            continue
        cmd, _, arg = line.partition(' ')
        if cmd.lower() in ('key', '按键'):
            steps.append(arg)
        elif cmd.lower() in ('wait', '等待'):
            steps.append('等待 ' + arg + ' ms')
        else:
            steps.append('文字')
        if len(steps) > 5:
            break
    return '   →   '.join(steps[:5]) + ('  …' if len(steps) > 5 else '')


class ActionsPage:
    """Edit the same validated favorites as the in-session command palette."""

    def __init__(self, home, page):
        self.home, self.page = home, page
        t, u = home.theme, home.theme.u
        self.book = pc_combo.Favorites(home.prefs.path.parent)
        self.items = pc_combo.Entries(self.book.platform)
        header = home._heading(page, '快捷操作')
        self.add_key = t.button(header, '新建快捷键', self.edit_key, 'Primary.TButton', 'plus', v.ON_ACCENT)
        self.add_key.pack(side='right')
        self.add_recipe = t.button(header, '新建组合', self.edit, 'Outline.TButton')
        self.add_recipe.pack(side='right', padx=u(8))
        layouts = tk.Frame(page, bg=v.BASE)
        layouts.pack(fill='x', pady=(0, u(10)))
        self.switches = {}
        for platform, text in (('windows', 'Windows'), ('macos', 'Mac')):
            button = t.button(layouts, text, lambda p=platform: self.switch(p), 'Tab.TButton')
            button.pack(side='left', padx=(0, u(4)))
            self.switches[platform] = button
        self.sort_button = t.button(layouts, '拖动排序', self.sort_keys, 'Outline.TButton')
        self.sort_button.pack(side='right')
        self.instructions = '快捷键按目标系统分别保存，组合操作共用。连接后可从「快捷操作」或「键盘」菜单发送。'
        self.hint = t.label(
            page, self.instructions, 14, v.TEXT, v.BASE
        )
        self.hint.pack(fill='x', pady=(0, u(19)))
        self.hint.bind('<Configure>', lambda e: self.hint.configure(wraplength=max(30, e.width)))
        self.list = tk.Frame(page, bg=v.BASE)
        self.list.pack(fill='both', expand=True)
        self.revision = self.book.revision
        home.root.bind('<FocusIn>', self.sync, add='+')

    def sync(self, _):
        if self.list.winfo_ismapped() and self.revision != self.book.revision:
            self.refresh()

    def switch(self, platform):
        self.book = pc_combo.Favorites(self.book.path.parent, platform)
        self.hint.configure(text=self.instructions)
        self.refresh()

    def sort_keys(self):
        def saved(_):
            self.refresh()
            self.hint.configure(text='已保存快捷键顺序。')
        return pc_keyboard.ShortcutOrder(self.home.root, self.book, self.items, saved)

    def labels(self, name):
        macro = self.items[name]
        if pc_combo.single_key(macro):
            return pc_keyboard.shortcut_labels(self.items, name, self.book.platform)
        return name, preview(macro)

    def refresh(self):
        t, u = self.home.theme, self.home.theme.u
        self.revision = self.book.revision
        for child in self.list.winfo_children():
            child.destroy()
        for platform, button in self.switches.items():
            button.configure(style='Selected.TButton' if platform == self.book.platform else 'Tab.TButton')
        try:
            self.items = self.book.read()
        except (OSError, ValueError, RecursionError):
            self.items = pc_combo.Entries(self.book.platform)
            for button in (self.sort_button, self.add_key, self.add_recipe):
                button.state(['disabled'])
            self.hint.config(text='组合记录无法读取，请检查本机数据目录。')
            return
        for button in (self.add_key, self.add_recipe):
            button.state(['!disabled' if len(self.items) < 48 else 'disabled'])
        keys = self.items.shortcuts()
        self.sort_button.state(['!disabled' if len(keys) > 1 else 'disabled'])
        if not keys:
            t.label(self.list, '还没有快捷键。点击「新建快捷键」添加。', 14, v.MUTED, v.BASE).pack(fill='x')
        for name in self.items:
            line = tk.Frame(self.list, bg=v.BASE, pady=u(10))
            line.pack(fill='x')
            t.label(line, '', image=t.icon('command', v.ACCENT, 19), bg=v.BASE).pack(
                side='left', padx=(u(8), u(19))
            )
            tool(line, t, 'trash-2', '删除组合', lambda pick=name: self.remove(pick)).pack(side='right')
            t.button(line, '编辑', lambda pick=name: self.edit(pick), 'Outline.TButton').pack(
                side='right', padx=u(8)
            )
            title, caption = self.labels(name)
            title_label = t.label(line, title, 15, v.INK, v.BASE, True, width=1, cursor='hand2')
            title_label.pack(fill='both', expand=True)
            title_label.bind('<Button-1>', lambda _, pick=name: self.edit(pick))
            if caption:
                detail = t.label(line, caption, 13, v.MUTED, v.BASE, width=1, cursor='hand2')
                detail.pack(fill='x', pady=(u(2), 0))
                detail.bind('<Button-1>', lambda _, pick=name: self.edit(pick))
            tk.Frame(self.list, height=1, bg=v.THIN).pack(fill='x')

    def remove(self, name):
        if not messagebox.askyesno(
            '删除组合', '确定删除「' + self.labels(name)[0] + '」？', parent=self.home.root, default='no'
        ):
            return
        try:
            self.book.change(self.items, name, None)
        except (ValueError, OSError, RecursionError) as exc:
            self.hint.config(text=str(exc))
        self.refresh()

    def edit_key(self, selected=None):
        def saved(entries, name):
            self.switch(entries.platform)
            title, _ = pc_keyboard.shortcut_labels(entries, name, entries.platform)
            self.hint.configure(text=f'已保存「{title}」。在远程桌面上方的「快捷操作」中点击即可发送。')

        try:
            return pc_keyboard.edit_button(self.home.root, self.book, self.items.copy(), saved, original=selected)
        except ValueError as exc:
            self.hint.configure(text=str(exc))

    def edit(self, selected=None):
        if selected is not None and pc_combo.single_key(self.items[selected]):
            return self.edit_key(selected)
        t, u = self.home.theme, self.home.theme.u
        original = self.items.copy()
        w = tk.Toplevel(self.home.root)
        w.title('编辑组合' if selected else '新建组合')
        w.transient(self.home.root)
        w.config(bg=v.BASE, padx=u(20), pady=u(18))
        t.label(w, '组合名称', 15, v.INK, v.BASE, True).pack(anchor='w')
        name = ttk.Entry(w, font=t.font(14))
        name.pack(fill='x', pady=(u(7), u(12)))
        if selected:
            name.insert(0, selected)
            name.configure(state='readonly')
        t.label(w, '每行一步。可从键盘添加按键，也可输入「等待 100」或「文字 你好」。', 13, v.TEXT, v.BASE).pack(anchor='w')
        text = tk.Text(
            w,
            width=50,
            height=9,
            undo=True,
            bg=v.PANEL,
            fg=v.INK,
            insertbackground=v.ACCENT,
            font=t.font(15),
            padx=10,
            pady=10,
            relief='flat',
            highlightthickness=1,
            highlightbackground=v.LINE,
            highlightcolor=v.ACCENT,
        )
        text.pack(fill='both', expand=True, pady=(u(8), u(5)))
        text.insert('1.0', original.get(selected, ''))
        note = t.label(w, '', 13, v.RED, v.BASE, wraplength=u(480))
        note.pack(fill='x', pady=(0, u(8)))

        def save():
            label = name.get().strip()
            if not selected and label in original:
                note.config(text='名称已存在，请换一个名称。')
                return
            try:
                source = text.get('1.0', 'end-1c')
                argument = pc_combo.single_key(source)
                if argument:
                    pc_combo.compile_steps(source, mac=original.platform == 'macos')
                if argument and not label:
                    self.book.bind_shortcut(original, None, '', argument)
                else:
                    self.book.change(original, label, source)
            except (ValueError, OSError, RecursionError) as exc:
                note.config(text=str(exc))
                return
            w.destroy()
            self.refresh()

        bar = tk.Frame(w, bg=v.BASE)
        bar.pack(fill='x')
        t.button(bar, '从键盘添加', lambda: pc_keyboard.insert_step(w, text), 'Outline.TButton').pack(side='left')
        t.button(bar, '保存', save, 'Primary.TButton').pack(side='right')
        t.button(bar, '取消', w.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
        w.bind('<Escape>', lambda _: w.destroy())
        w.grab_set()
        (text if selected else name).focus_set()
