"""Local editor for a controller's physical keys. Nothing is sent while editing."""
import tkinter as tk
from tkinter import ttk

from windows import pc_keymap as km
from windows.pc_ui import BG, CARD, MINT, MUTED, TEXT, _section, _theme, panel, row, table


class KeyboardEditor:
    def __init__(self, viewer):
        self.viewer = viewer
        self.platform = viewer.controls.platform
        self.sources = km.key_names('windows')
        self.targets = km.key_names(self.platform)
        self.initial = viewer.layouts.read(self.platform)
        # Never turn the viewer's session-only Ctrl shortcut into a saved key.
        self.draft = self.initial.copy()
        self.restoring = False
        self.modifiers = {}
        self.window, body = panel(viewer.window, '自定义物理键位', 'keyboard')
        win = self.window
        win.transient(viewer.window)
        win.protocol('WM_DELETE_WINDOW', self.cancel)
        win.bind('<Escape>', lambda _: self.cancel())
        t = _theme(win)
        u = t.u
        name = 'Mac' if self.platform == 'macos' else 'Windows'
        width = min(win.winfo_screenwidth()-24, u(758))
        height = min(win.winfo_screenheight()-84, u(588))
        win.minsize(min(width, u(596)), min(height, u(500)))
        win.geometry(f'{width}x{height}')
        head = row(body)
        t.label(head, '物理键位', 21, TEXT, BG, True).pack(side='left')
        self.side_hint = t.label(head, '左右键可分别设置', 13, MUTED, BG)
        self.side_hint.pack(side='left', padx=u(14))
        t.label(head, '控制 ' + name + '  ·  仅保存在本机', 13, MINT, BG).pack(side='right')
        note = '默认按原键发送。键位只在远端画面获得焦点时生效。'
        if self.platform == 'macos':
            note = '默认　Win → ⌘ Command　 Ctrl → Control　 Alt → ⌥ Option　 Shift → Shift'
            if getattr(viewer, 'legacy_mac_keys', False):
                note += '　·　小键盘兼容输入'
            if viewer.controls.mapping.get(km.LEFT_CTRL) != self.initial.get(km.LEFT_CTRL):
                target = '左 ⌘ Command' if viewer.controls.mac_shortcuts else '左 Control'
                note = f'本次左 Ctrl 临时发送{target}。下方显示已保存的键位。'
        self.note = tk.StringVar(win, note)
        self.hint = t.label(body, '', 13, MUTED, BG, textvariable=self.note)
        self.hint.pack(fill='x', pady=(u(5), u(14)))
        self.hint.bind('<Configure>', lambda e: self.hint.configure(wraplength=max(e.width, 1)))
        foot = tk.Frame(body, bg=BG)
        foot.pack(side='bottom', fill='x', pady=(u(12), 0))
        self.reset_button = t.button(foot, '恢复默认', self.reset, 'Quiet.TButton')
        self.reset_button.pack(side='left')
        self.save_button = t.button(foot, '保存键位', self.save, 'Primary.TButton')
        self.save_button.pack(side='right')
        self.cancel_button = t.button(foot, '取消', self.cancel, 'Outline.TButton')
        self.cancel_button.pack(side='right', padx=u(8))
        self.escape_hint = t.label(foot, 'Ctrl + Alt + Home 释放键盘', 13, MUTED, BG)
        self.escape_hint.pack(side='left', padx=u(14))

        card = _section(body, padding=(16, 10))
        card.grid_columnconfigure(1, weight=1, uniform='key')
        card.grid_columnconfigure(3, weight=1, uniform='key')
        for index, source in enumerate(km.MODIFIERS):
            r, col = index//2, 2*(index % 2)
            t.label(card, self.sources[source], 14, MUTED).grid(
                row=r, column=col, sticky='w', padx=(u(22) if col else 0, u(12)))
            field = self.modifiers[source] = self._field(card, self.targets)
            field.grid(row=r, column=col+1, sticky='ew', pady=u(3))

        other = _section(body, expand=True, padding=(16, 10), gap=(u(12), 0))
        line = row(other)
        ordinary = {code: text for code, text in self.sources.items() if code not in km.MODIFIERS}
        t.label(line, '普通键', 14, TEXT, bold=True).pack(side='left', padx=(0, u(12)))
        self.source = self._field(line, ordinary)
        self.source.pack(side='left', expand=True, fill='x')
        self.source.set('A')
        self.source.bind('<<ComboboxSelected>>', self._source_changed)
        t.label(line, '→', 15, MUTED).pack(side='left', padx=u(9))
        self.target = self._field(line, self.targets)
        self.target.pack(side='left', expand=True, fill='x')
        self.add_button = t.button(line, '添加 / 更新', self.add)
        self.add_button.pack(side='left', padx=(u(10), 0))
        self.drop_button = t.button(line, '移除', self.remove, 'Quiet.TButton')
        self.drop_button.pack(side='left', padx=(u(5), 0))
        tk.Frame(other, bg=CARD, height=u(9)).pack()
        self.table = table(other, ('source', 'target'), ('本机按键', '发送到 ' + name))
        self.table.configure(selectmode='browse', height=3)
        for key in ('source', 'target'):
            self.table.column(key, width=u(160), minwidth=u(80))
        self.table.bind('<<TreeviewSelect>>', self.select)
        self._load()
        self.modifiers[km.LEFT_CTRL].focus_set()

    def _field(self, parent, names):
        return ttk.Combobox(parent, values=tuple(names.values()), width=8, state='readonly',
                            font=_theme(parent).font(14), height=13)

    def _load(self):
        for source, field in self.modifiers.items():
            field.set(self.targets[self.draft.get(source, source)])
        self._refresh()
        self._source_changed()

    @staticmethod
    def _code(field, names):
        return next(code for code, label in names.items() if label == field.get())

    def _source_changed(self, *_):
        source = self._code(self.source, self.sources)
        self.target.set(self.targets.get(self.draft.get(source, source), ''))

    def _refresh(self):
        self.table.delete(*self.table.get_children())
        for source in self.sources:
            if source in self.draft and source not in km.MODIFIERS:
                self.table.insert('', 'end', iid=str(source), values=(
                    self.sources[source], self.targets[self.draft[source]]))
        if not self.table.get_children():
            self.table.insert('', 'end', iid='default', values=('未单独设置', '按原键发送'))
        self.drop_button.state(['disabled'])

    def select(self, *_):
        selected = self.table.selection()
        if not selected or selected[0] == 'default':
            self.drop_button.state(['disabled'])
            return
        self.source.set(self.sources[int(selected[0])])
        self._source_changed()
        self.drop_button.state(['!disabled'])

    def add(self):
        if not self.target.get():
            self.note.set('请选择目标电脑能识别的按键。')
            return
        source = self._code(self.source, self.sources)
        dest = self._code(self.target, self.targets)
        if source == dest:
            self.draft.pop(source, None)
        else:
            self.draft[source] = dest
        self._refresh()
        if source in self.draft:
            self.table.selection_set(str(source))
            self.table.see(str(source))
        self.note.set('保存后应用。系统已拦截的组合键可以从查看器的「键盘」菜单发送。')

    def remove(self):
        selected = self.table.selection()
        if selected and selected[0] != 'default':
            self.draft.pop(int(selected[0]), None)
            self._refresh()
            self._source_changed()

    def reset(self):
        self.restoring = True
        self.draft = {}
        self._load()
        self.note.set('已选默认布局。点击「保存键位」生效，取消可保留当前设置。')

    def cancel(self):
        self.viewer.key_editor = None
        self.window.destroy()

    def save(self):
        if not self.viewer.current():
            self.cancel()
            return
        edits = self.draft.copy()
        for source, field in self.modifiers.items():
            edits[source] = self._code(field, self.targets)
        try:
            if self.initial != self.viewer.layouts.read(self.platform):
                self.note.set('另一窗口已修改同一平台的键位。请取消并重新打开。')
                return
            self.viewer.save_layout(edits)
        except (OSError, ValueError):
            self.note.set('键位未保存，请检查本机设置目录是否可写。')
            return
        if self.restoring and self.platform == 'macos':
            # Clear this window's temporary override only after a saved reset.
            enabled = edits[km.LEFT_CTRL] == km.LEFT_WIN
            self.viewer.controls.set_mac_shortcuts(enabled)
            self.viewer.mac_keys.set(enabled)
        self.cancel()
