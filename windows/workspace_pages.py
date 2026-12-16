"""Shortcut entry points shared with active viewer windows."""

import tkinter as tk
from tkinter import messagebox, ttk

from windows import pc_combo, visuals as v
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
        self.items = {}
        header = home._heading(page, '快捷操作')
        t.button(header, '新建组合', self.edit, 'Primary.TButton', 'plus', v.ON_ACCENT).pack(side='right')
        self.hint = t.label(
            page, '按顺序组合按键、文字和等待。进入远程桌面后，在「组合与语音」里执行。', 14, v.TEXT, v.BASE
        )
        self.hint.pack(fill='x', pady=(0, u(19)))
        self.hint.bind('<Configure>', lambda e: self.hint.configure(wraplength=max(30, e.width)))
        self.list = tk.Frame(page, bg=v.BASE)
        self.list.pack(fill='both', expand=True)

    def refresh(self):
        t, u = self.home.theme, self.home.theme.u
        for child in self.list.winfo_children():
            child.destroy()
        try:
            self.items = self.book.read()
        except (OSError, ValueError):
            self.hint.config(text='组合记录无法读取，请检查本机数据目录。')
            return
        for name, macro in self.items.items():
            line = tk.Frame(self.list, bg=v.BASE, pady=u(10))
            line.pack(fill='x')
            t.label(line, '', image=t.icon('command', v.ACCENT, 19), bg=v.BASE).pack(
                side='left', padx=(u(8), u(19))
            )
            tool(line, t, 'trash-2', '删除组合', lambda pick=name: self.remove(pick)).pack(side='right')
            t.button(line, '编辑', lambda pick=name: self.edit(pick), 'Outline.TButton').pack(
                side='right', padx=u(8)
            )
            t.label(line, name, 15, v.INK, v.BASE, True, width=1).pack(fill='x')
            t.label(line, preview(macro), 13, v.MUTED, v.BASE, width=1).pack(fill='x', pady=(u(2), 0))
            tk.Frame(self.list, height=1, bg=v.THIN).pack(fill='x')

    def remove(self, name):
        if not messagebox.askyesno(
            '删除组合', '确定删除「' + name + '」？', parent=self.home.root, default='no'
        ):
            return
        try:
            self.book.change(self.items, name, None)
        except (ValueError, OSError) as exc:
            self.hint.config(text=str(exc))
        self.refresh()

    def edit(self, selected=None):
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
        t.label(w, '每行一步，例如 key CTRL+S、wait 100 或 text 你好。', 13, v.TEXT, v.BASE).pack(anchor='w')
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
                self.book.change(original, label, text.get('1.0', 'end-1c'))
            except (ValueError, OSError) as exc:
                note.config(text=str(exc))
                return
            w.destroy()
            self.refresh()

        bar = tk.Frame(w, bg=v.BASE)
        bar.pack(fill='x')
        t.button(bar, '保存', save, 'Primary.TButton').pack(side='right')
        t.button(bar, '取消', w.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
        w.bind('<Escape>', lambda _: w.destroy())
        w.grab_set()
        (text if selected else name).focus_set()
