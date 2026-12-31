"""Per-computer picture settings for the controller, without opening a connection."""
import tkinter as tk
from tkinter import ttk

from windows import pc_picture as picture, visuals as v


class PictureEditor:
    def __init__(self, parent, theme, data, selection, caption, finished):
        self.data, self.selection, self.finished = data, selection, finished
        self.theme = t = theme
        self.window = w = tk.Toplevel(parent)
        w.title('画面设置  ·  Handy')
        w.transient(parent)
        w.configure(bg=v.BASE)
        w.resizable(False, False)
        u = t.u
        card = tk.Frame(w, bg=v.BASE, padx=u(22), pady=u(18))
        card.pack(fill='both', expand=True)
        header = tk.Frame(card, bg=v.BASE)
        header.pack(fill='x')
        t.label(header, bg=v.BASE, image=t.icon('monitor', v.ACCENT, 23)).pack(side='left', padx=(0, u(10)))
        name = caption if len(caption) <= 23 else caption[:22] + '…'
        t.label(header, name, 18, v.INK, v.BASE, True).pack(side='left')
        t.label(card, '设置只保存在本机，下次连接这台电脑时生效。', 13, v.MUTED, v.BASE).pack(
            anchor='w', pady=(u(6), u(16)))
        body = tk.Frame(card, bg=v.PANEL, padx=u(16), pady=u(13))
        body.pack(fill='x')

        def picker(title, choices, selected):
            row = tk.Frame(body, bg=v.PANEL)
            row.pack(fill='x')
            t.label(row, title, 14, v.INK, bold=True).pack(side='left', padx=(0, u(28)))
            box = ttk.Combobox(row, values=[text for text, _ in choices], state='readonly',
                               font=t.font(14), width=20)
            box.current(next(i for i, (_, value) in enumerate(choices) if value == selected))
            box.bind('<MouseWheel>', lambda _: 'break')
            box.pack(side='right')
            return box

        def divider():
            tk.Frame(body, bg=v.THIN, height=1).pack(fill='x', pady=u(11))

        value = selection.value
        self.mode = picker('画面策略', picture.STRATEGIES, value.strategy)
        self.size = None
        if selection.windows:
            divider()
            self.size = picker('桌面分辨率', picture.PRESETS, value.resolution)
            t.label(body, '临时调整 Windows 桌面，断开后恢复。\n选「原始分辨率」可取消记忆。', 13, v.MUTED).pack(
                anchor='w', pady=(u(7), 0))
        divider()
        self.preview = picker('Alt+Tab 预览', (('显示当前画面', True), ('只显示图标', False)), value.task_preview)
        if not selection.windows:
            t.label(body, 'Mac 锁屏时，预览也可能显示锁屏画面。', 13, v.MUTED).pack(
                anchor='w', pady=(u(7), 0))
        divider()
        self.more = t.button(body, '更多设置  ▸', self.toggle_more, 'Ghost.TButton')
        self.more.pack(anchor='w')
        self.extra = tk.Frame(body, bg=v.PANEL)
        t.label(self.extra, '远程画面刷新率', 14, v.INK, bold=True).pack(anchor='w', pady=(u(8), u(10)))
        choices = tk.Frame(self.extra, bg=v.PANEL)
        choices.pack(fill='x')
        self.options = []
        for i, rate in enumerate(picture.LIMITS):
            option = t.button(choices, f'{rate} 帧/秒' if rate else '自动', lambda f=rate: self.set_refresh(f))
            option.grid(column=i, row=0, sticky='ew', padx=u(2))
            choices.grid_columnconfigure(i, weight=1, uniform='rate')
            self.options.append(option)
        self.set_refresh(value.refresh)
        t.label(self.extra, '仅限制本机显示帧数，不改变串流码率或电脑刷新率。', 13, v.MUTED).pack(
            anchor='w', pady=(u(10), u(2)))
        self.error = t.label(card, '', 13, v.RED, v.BASE, wraplength=u(370))
        footer = tk.Frame(card, bg=v.BASE)
        footer.pack(side='bottom', fill='x', pady=(u(15), 0))
        self.save_button = t.button(footer, '保存', self.save, 'Primary.TButton')
        self.save_button.pack(side='right')
        t.button(footer, '取消', w.destroy, 'Outline.TButton').pack(side='right', padx=u(8))
        w.bind('<Escape>', lambda _: w.destroy())
        w.grab_set()

    def toggle_more(self):
        if self.extra.winfo_manager():
            self.extra.pack_forget()
            self.more.configure(text='更多设置  ▸')
        else:
            self.extra.pack(fill='x')
            self.more.configure(text='更多设置  ▾')

    def set_refresh(self, limit):
        self.refresh = limit
        for frequency, option in zip(picture.LIMITS, self.options):
            option.configure(style='Selected.TButton' if frequency == limit else 'Outline.TButton')

    def save(self):
        strategy = picture.STRATEGIES[self.mode.current()][1]
        size = picture.PRESETS[self.size.current()][1] if self.size else self.selection.value.resolution
        choice = picture.Preference(strategy, size, self.refresh, self.preview.current() == 0)
        if not picture.save(self.data, self.selection, choice):
            self.error.configure(text='设备记录或画面设置已变化，或无法保存。请重新打开画面设置。')
            self.error.pack(anchor='w', pady=(self.theme.u(8), 0))
            return
        self.window.destroy()
        self.finished()
