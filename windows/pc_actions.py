"""Session-local action palette and explicit, private dictation preview."""
import queue
import tkinter as tk
from tkinter import messagebox, ttk

from windows import pc_combo, pc_keyboard, voice_input, visuals as v
from windows.look_editor import tool
from windows.host_ui import DARK, LINE, TINT
from windows.pc_ui import (BG, CARD, MINT, MUTED, TEXT, _section, _theme, button,
                           dialog_geometry, panel, row, scroll_when_needed)


def open_actions(viewer):
    existing = getattr(viewer, 'actions_panel', None)
    if existing and not existing.closed:
        if existing.page == 2:
            existing.reload_keys()
        existing.window.deiconify()
        existing.window.lift()
        existing.window.focus_set()
        return existing
    viewer.lost_focus()
    viewer.actions_panel = Actions(viewer)
    return viewer.actions_panel


def editor(parent):
    """Give the draft the remaining space, never the space for Run or Stop."""
    theme = _theme(parent)
    area = tk.Frame(parent, bg=DARK, highlightthickness=1, highlightbackground=LINE)
    area.pack(fill='both', expand=True, pady=(theme.u(8), theme.u(10)))
    field = tk.Text(area, width=1, height=1, bg=DARK, fg=TEXT, insertbackground=MINT,
                    selectbackground=TINT, selectforeground=TEXT, relief='flat', font=theme.font(15),
                    padx=theme.u(14), pady=theme.u(10), wrap='char', undo=True, maxundo=40,
                    spacing1=theme.u(2), spacing3=theme.u(2),
                    highlightthickness=1, highlightbackground=DARK, highlightcolor=MINT)
    scroll_when_needed(field)
    field.pack(fill='both', expand=True)
    return field


class Actions:
    page = None

    def __init__(self, viewer):
        self.viewer = viewer
        self.target_receiver = viewer.desktop.receiver
        self.closed = False
        self._timers = {}
        self.recorder = None
        self.window, box = panel(viewer.window, '快捷操作  ·  ' + viewer.display_name, layout='actions')
        theme = self.theme = _theme(self.window)
        self.full_size = dialog_geometry(self.window.winfo_screenwidth(), self.window.winfo_screenheight(),
                                         theme.scale)
        self.window.transient(viewer.window)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.bind('<Escape>', self.escape)
        self.window.bind('<Destroy>', self.destroyed, add='+')
        self.window.bind('<FocusOut>', self.focus_out, add='+')
        header = row(box)
        self.tabs = [None]*3
        for i, label in ((2, '快捷键'), (0, '组合操作'), (1, '文字与语音')):
            self.tabs[i] = button(header, label, lambda n=i: self.select_tab(n))
        self.target = theme.label(header, '当前电脑   ' + viewer.display_name, 13, MINT, BG,
                                  wraplength=theme.u(288))
        self.target.pack(side='right')
        self.note = tk.StringVar(self.window)
        status = row(box, (theme.u(12), 0))
        status.pack_configure(side='bottom')
        button(status, '完成', self.close, side='right', style='Outline.TButton')
        theme.label(status, color=MUTED, bg=BG, size=13, textvariable=self.note,
                    wraplength=theme.u(500)).pack(side='left')
        self.pages = [tk.Frame(box, bg=BG) for _ in self.tabs]
        self.favorites = pc_combo.Favorites(viewer.hub.data, self.key_platform)
        self.presets = {}
        self.player = pc_combo.Player(self.schedule_step, self.ready, self.send, self.note.set)
        self.combo_page(self.pages[0])
        self.voice_page(self.pages[1])
        self.quick_page(self.pages[2])
        self.reload()
        self.select_tab(2)
        self.window.focus_set()
        self._timers['poll'] = self.window.after(80, self.poll)

    def cancel_timers(self, *names):
        for name in names or tuple(self._timers):
            timer = self._timers.pop(name, None)
            if timer is not None:
                self.window.after_cancel(timer)

    def schedule_step(self, delay, step):
        self._timers['step'] = self.window.after(delay, step)

    def refresh_title(self):
        name = self.viewer.display_name
        self.window.title(f'快捷操作  ·  {name}  ·  Handy')
        self.target.configure(text='当前电脑   ' + name)

    @property
    def key_platform(self):
        return 'macos' if self.viewer.desktop.receiver.platform == 'macos' else 'windows'

    def quick_page(self, parent):
        t, u = self.theme, self.theme.u
        head = row(parent)
        t.label(head, '我的快捷键', 18, TEXT, BG, True).pack(side='left')
        self.add_key = button(head, '新建快捷键', self.edit_key, side='right', style='Primary.TButton')
        self.sort_button = button(head, '拖动排序', self.sort_keys, side='right', style='Outline.TButton')
        button(head, '刷新', self.reload_keys, side='right', style='Outline.TButton')
        self.tiles = tk.Frame(parent, bg=BG)
        self.tiles.pack(fill='both', expand=True, pady=(u(10), 0))
        self.buttons, self.key_presets, self.start = {}, {}, 0
        for column in range(3):
            self.tiles.grid_columnconfigure(column, weight=1, uniform='key')
        self.paging = tk.Frame(parent, bg=BG)
        self.page_number = t.label(self.paging, '', 13, MUTED, BG)
        self.page_number.pack(side='left')
        self.next_group = button(self.paging, '下一页', lambda: self.group(9), side='right')
        self.prev_group = button(self.paging, '上一页', lambda: self.group(-9), side='right')

    def group(self, offset):
        self.start = max(0, self.start+offset)
        self.render_keys()

    def reload_keys(self):
        self.keys_revision = self.favorites.revision
        try:
            self.key_presets = self.favorites.read()
        except (ValueError, OSError, RecursionError):
            self.note.set('无法读取本机快捷键，未更改收藏')
            self.key_presets = {}
            self.add_key.state(['disabled'])
        else:
            self.add_key.state(['!disabled' if len(self.key_presets) < 48 else 'disabled'])
            self.refresh_recipes(self.key_presets)
        self.render_keys()

    def selected_key(self):
        selected = self.saved.curselection()
        return list(self.presets)[selected[0]] if selected else None

    def labels(self, entries, name):
        if pc_combo.single_key(entries[name]):
            return pc_keyboard.shortcut_labels(entries, name, self.key_platform, self.shortcut.get())
        return name, ''

    def refresh_recipes(self, entries):
        """Show edits in both tabs without overwriting an unsaved multi-step draft."""
        if list(entries.items()) == list(self.presets.items()):
            return
        name = self.selected_key()
        title, source = self.title.get(), self.source.get('1.0','end-1c')
        if name is not None and title == self.presets.label(name) and self.presets.get(name) == source:
            self.list_presets(entries, name)
        elif not title and not source and not self.presets:
            self.list_presets(entries)

    def render_keys(self):
        t, u = self.theme, self.theme.u
        for child in self.tiles.winfo_children():
            child.destroy()
        self.buttons.clear()
        self.paging.pack_forget()
        rows = [(name, src) for name, src in self.key_presets.items() if pc_combo.single_key(src)]
        self.sort_button.state(['!disabled' if len(rows) > 1 else 'disabled'])
        self.start = min(self.start, max(0, (len(rows)-1)//9 * 9))
        if self.page == 2:
            # Give a short keypad just enough room, keeping the remote
            # desktop visible. The multi-step editor still has its full size.
            count = min(3, max(1, (len(rows)+2)//3))
            width = min(self.full_size[0], u(799))
            height = min(self.full_size[1], u(218 + 82*count + 48*(len(rows) > 9)))
            self.window.minsize(min(width, u(684)), height)
            self.window.geometry(f'{width}x{height}')
        if not rows:
            t.label(self.tiles, '还没有快捷键，点击右上角添加。', 14, MUTED, BG).grid(
                row=0, column=0, columnspan=3, pady=u(30))
        if len(rows) > 9:
            self.paging.pack(fill='x')
            self.page_number.configure(text=f'第 {self.start//9+1} / {(len(rows)+8)//9} 页')
            self.prev_group.state(['!disabled' if self.start else 'disabled'])
            self.next_group.state(['!disabled' if self.start+9 < len(rows) else 'disabled'])
        for i, (name, source) in enumerate(rows[self.start:self.start+9]):
            title, caption = self.labels(self.key_presets, name)
            supported = True
            try:
                self.compile_recipe(source)
            except ValueError:
                caption, supported = '当前布局不支持', False
            card = ttk.Frame(self.tiles, style='Panel.TFrame', padding=(u(8), u(6)))
            card.grid(row=i//3, column=i%3, sticky='ew', padx=u(4), pady=u(4))
            body = tk.Frame(card, bg=CARD)
            body.pack(fill='both', expand=True)
            edit = tool(body, t, 'pencil-line', '编辑快捷键', lambda n=name: self.edit_key(n), panel=True)
            edit.pack(side='right')
            text = title + ('\n' + caption if caption else '')
            cap = tk.Button(body, text=text, height=2, bg=CARD, fg=TEXT,
                            font=t.font(14), cursor='hand2', relief='flat', anchor='w', justify='left',
                            activeforeground=MINT, activebackground=v.HOVER, disabledforeground=v.MUTED,
                            width=1, padx=u(8), pady=u(5), bd=0, highlightthickness=1,
                            highlightbackground=CARD, highlightcolor=MINT,
                            command=lambda n=name, s=source: self.run_key(n, s))
            cap.pack(side='left', fill='both', expand=True)
            if not supported:
                cap.configure(state='disabled', cursor='')
            details = title + ('   ·   ' + caption if caption else '')
            cap.bind('<Enter>', lambda _, hint=details: self.note.set(hint))
            cap.bind('<FocusIn>', lambda _, hint=details: self.note.set(hint))
            self.buttons[name] = cap

    def sort_keys(self):
        self.stop()
        def saved(_):
            self.start = 0
            self.reload_keys()
            self.note.set('已保存快捷键顺序')
        return pc_keyboard.ShortcutOrder(self.window, self.favorites, self.key_presets, saved,
                                         map_ctrl=self.shortcut.get())

    def edit_key(self, name=None):
        self.stop()
        def saved(entries, label):
            self.start = entries.shortcuts().index(label)//9*9
            self.reload_keys()
            self.note.set('已保存到本机，点击按钮可发送')
        try:
            return pc_keyboard.edit_button(
                self.window, self.favorites, self.key_presets.copy(), saved, original=name,
                platform=self.key_platform, map_ctrl=self.shortcut.get())
        except ValueError as exc:
            self.note.set(str(exc)+'，可在首页「快捷操作」编辑')

    def choose_step(self):
        self.stop()
        return pc_keyboard.insert_step(self.window, self.source, platform=self.key_platform,
                                       preflight=self.compile_recipe)

    def combo_page(self, parent):
        t = self.theme
        left = _section(parent, side='left', padding=(14, 14))
        left.master.pack_configure(fill='y')
        head = row(left)
        t.label(head, '本机收藏', 15, bold=True).pack(side='left')
        button(head, '刷新', self.reload, side='right', style='Quiet.TButton')
        self.saved = tk.Listbox(left, bg=CARD, fg=TEXT, selectbackground=TINT, selectforeground=MINT,
                                activestyle='none', exportselection=False, width=16, height=1,
                                borderwidth=0, highlightthickness=0, font=t.font(15))
        self.saved.pack(fill='both', expand=True, pady=t.u(12))
        self.saved.bind('<<ListboxSelect>>', lambda e: self.load())
        self.saved.bind('<Double-Button-1>', lambda e: self.run_selected(e))
        edit = row(left)
        button(edit, '新建', self.new)
        button(edit, '删除', self.remove, side='right', style='Warning.TButton')
        right = tk.Frame(parent, bg=BG)
        right.pack(side='left', fill='both', expand=True, padx=(t.u(16), 0))
        head = row(right)
        t.label(head, '名称', 14, MUTED, BG).pack(side='left', padx=(0, t.u(10)))
        self.title = ttk.Entry(head, width=8)
        self.title.pack(side='left', fill='x', expand=True, padx=(0, 6))
        button(head, '保存到本机', self.save, style='Outline.TButton')
        if not hasattr(self.viewer, 'shortcut_ctrl'):
            self.viewer.shortcut_ctrl = tk.BooleanVar(self.viewer.window, self.key_platform == 'macos')
        self.shortcut = self.viewer.shortcut_ctrl
        if self.viewer.desktop.receiver.platform == 'macos':
            tk.Checkbutton(right, text='将 CTRL 映射为 ⌘    CONTROL 和 CMD 保持原键',
                           variable=self.shortcut, command=self.refresh_labels,
                           selectcolor=BG, bg=BG, fg=TEXT, font=t.font(13),
                           activebackground=BG, activeforeground=MINT).pack(anchor='w', pady=(t.u(8), 0))
        embed = row(right, (t.u(8), 0))
        button(embed, '从键盘添加', self.choose_step, style='Outline.TButton')
        t.label(embed, '每行一步，也可添加文字和等待。', 13, MUTED, BG).pack(side='left')
        self.source = editor(right)
        tools = row(right)
        self.kind = ttk.Combobox(tools, values=['按键', '文字', '等待'], state='readonly', width=6)
        self.kind.pack(side='left', padx=(0, 6))
        self.kind.current(0)
        self.argument = ttk.Entry(tools, width=8)
        self.argument.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.argument.insert(0, 'CTRL+S')
        self.kind.bind('<<ComboboxSelected>>', lambda e: self.suggest())
        button(tools, '添加一步', self.append, style='Outline.TButton')
        run = row(right, (t.u(12), 0))
        button(run, '运行组合', self.play, style='Primary.TButton')
        button(run, '停止', self.stop, style='Warning.TButton')
        t.label(run, '等待单位为毫秒，切换窗口会停止。', 13, MUTED, BG).pack(side='left')

    def voice_page(self, parent):
        t = self.theme
        t.label(parent, '先编辑，再发送', 19, TEXT, BG, True).pack(fill='x')
        t.label(parent, '直接输入文字，或使用本机中英文听写。每段录音最长 25 秒。',
                14, MUTED, BG).pack(fill='x', pady=(t.u(4), t.u(12)))
        actions = row(parent)
        self.listen_button = button(actions, '开始录音', self.listen, style='Outline.TButton')
        self.finish_button = button(actions, '结束并识别', self.finish)
        self.finish_button.state(['disabled'])
        button(actions, '取消录音', self.stop, style='Outline.TButton')
        self.voice_label = t.label(actions, '  麦克风未开启', 13, MINT, BG)
        self.voice_label.pack(side='left')
        if not voice_input.available():
            self.listen_button.state(['disabled'])
            self.voice_label.config(text='  缺少本机语音组件，仍可手动输入')
        self.draft = editor(parent)
        footer = row(parent)
        button(footer, '确认发送文字', self.confirm, style='Primary.TButton')
        button(footer, '清空', self.discard, style='Outline.TButton')
        t.label(footer, '录音和转写结果不会自动发送或保存。', 13, MUTED, BG).pack(side='left')

    def ready(self):
        receiver = getattr(self, 'target_receiver', None)
        return (not self.closed and (receiver is None or
                (receiver is self.viewer.desktop.receiver and self.key_platform == self.favorites.platform))
                and self.viewer.action_ready(self.window))

    def send(self, events):
        return self.viewer.send_actions(self.window, events)

    def select_tab(self,index):
        self.stop()
        if self.page == 2 and index != 2:
            width, height, min_w, min_h = self.full_size
            self.window.minsize(min_w, min_h)
            self.window.geometry(f'{width}x{height}')
        self.page = index
        for i,page in enumerate(self.pages):
            page.pack_forget()
            self.tabs[i].configure(style='Selected.TButton' if i==index else 'Tab.TButton')
        self.pages[index].pack(fill='both',expand=True,pady=(18,0))
        self.note.set(('双击收藏可运行。请勿保存密码等敏感文字。',
                       '离开本窗口将取消尚未完成的录音及识别。',
                       '单击按钮发送一次，铅笔图标用于编辑。')[index])
        if index == 2:
            self.reload_keys()

    def reload(self):
        try:
            self.list_presets(self.favorites.read())
        except (ValueError,OSError,RecursionError):
            self.note.set('无法读取收藏，原有文件将保留')

    def list_presets(self,entries, name=None):
        self.presets = entries if isinstance(entries, pc_combo.Entries) else pc_combo.Entries(self.key_platform, entries)
        self.refresh_labels()
        if entries:
            self.saved.selection_clear(0, 'end')
            selected=list(entries).index(name) if name in entries else 0
            self.saved.selection_set(selected)
            self.saved.see(selected)
            self.load()
        else:
            self.new()

    def refresh_labels(self):
        selected = self.saved.curselection()
        self.saved.delete(0, 'end')
        for key in self.presets:
            self.saved.insert('end', self.labels(self.presets, key)[0])
        if selected and selected[0] < len(self.presets):
            self.saved.selection_set(selected[0])
            self.saved.see(selected[0])

    def new(self):
        self.stop()
        self.saved.selection_clear(0,'end')
        self.title.delete(0,'end')
        self.source.delete('1.0','end')
        self.title.focus_set()

    def load(self):
        if not self.saved.curselection():
            return
        name = self.selected_key()
        self.title.delete(0,'end')
        self.title.insert(0,self.presets.label(name))
        self.source.delete('1.0','end')
        self.source.insert('1.0',self.presets[name])

    def save(self):
        name = self.title.get().strip()
        try:
            source = self.source.get('1.0','end-1c')
            self.compile_recipe(source)
            argument = pc_combo.single_key(source)
            selected = self.selected_key() if argument else None
            if argument and (not name or selected in self.presets.automatic):
                original = selected if selected is not None and pc_combo.single_key(self.presets[selected]) else None
                updated = self.favorites.bind_shortcut(self.presets, original, name, argument)
                name = updated.saved_key
            else:
                updated = self.favorites.change(self.presets, name, source)
            self.list_presets(updated,name)
            self.note.set('已保存到本机')
        except ValueError as exc:
            self.note.set(str(exc))
        except (OSError,RecursionError):
            self.note.set('保存失败，请检查本机数据目录')

    def remove(self):
        if not self.saved.curselection():
            return
        name = self.selected_key()
        title, _ = self.labels(self.presets, name)
        if not messagebox.askyesno('删除组合',f'删除本机收藏「{title}」？',parent=self.window) or self.closed:
            return
        try:
            self.list_presets(self.favorites.change(self.presets,name,None))
            self.note.set('已从本机移除')
        except (OSError,ValueError,RecursionError):
            self.note.set('收藏已变化，请刷新后重试')

    def suggest(self):
        self.argument.delete(0,'end')
        self.argument.insert(0,('CTRL+S','','200')[self.kind.current()])
        self.argument.focus_set()
        self.argument.selection_range(0,'end')

    def compile_recipe(self, source):
        return pc_combo.compile_target(source, self.viewer.desktop.receiver, self.shortcut.get())

    def append(self):
        before=self.source.get('1.0','end-1c')
        line=self.kind.get()+' '+self.argument.get()
        addition=('\n' if before and not before.endswith('\n') else '')+line
        try:
            self.compile_recipe(before+addition)
        except ValueError as exc:
            self.note.set(str(exc))
            return
        self.source.insert('end',addition)
        self.source.see('end')

    def run_key(self, name, source):
        # A displayed button is bound to that exact recipe and that viewer.
        # Recheck after another editor could have replaced its contents.
        if self.page != 2 or not self.ready():
            self.note.set('请先确认当前画面已就绪，并开启远端键盘')
            return
        try:
            entries = self.favorites.read()
            if not pc_combo.single_key(source) or entries.get(name) != source:
                self.note.set('快捷键已更改，请刷新后再试')
                return
            (step,) = self.compile_recipe(source)
        except ValueError as exc:
            self.note.set(str(exc))
            return
        except (OSError, RecursionError):
            self.note.set('无法读取快捷键，未发送')
            return
        if self.send(step.events):
            self.note.set('已发送「' + self.labels(entries, name)[0] + '」')
        else:
            self.note.set('目标电脑暂时无法接收，未发送')

    def run_selected(self, event):
        index = self.saved.nearest(event.y)
        if index >= 0 and self.saved.size() and self.saved.bbox(index):
            _,y,_,h = self.saved.bbox(index)
            if y<=event.y<y+h:
                self.saved.selection_clear(0,'end')
                self.saved.selection_set(index)
                self.load()
                self.play()

    def play(self):
        if not self.ready():
            self.note.set('请先确认画面已就绪并开启远端键盘')
            return
        try:
            steps=self.compile_recipe(self.source.get('1.0','end-1c'))
        except ValueError as exc:
            self.note.set(str(exc))
            return
        self.player.play(steps)

    def listen(self):
        if self.recorder or not self.ready():
            self.note.set('请确认远端键盘已开启且本窗口在前台')
            return
        self.stop()
        try:
            recorder=voice_input.Dictation()
            recorder.start()
        except (RuntimeError,ValueError):
            self.note.set('其他窗口正在处理录音，请稍后重试')
            return
        self.recorder=recorder
        self.listen_button.state(['disabled'])
        self.voice_label.config(text='  正在打开麦克风…')

    def finish(self):
        if self.recorder:
            self.recorder.stop()
            self.finish_button.state(['disabled'])

    def stop(self):
        self.cancel_timers('step')
        self.player.cancel()
        if self.recorder:
            self.recorder.cancel()
            self.recorder=None
            self.voice_label.config(text='  麦克风已关闭')
            self.listen_button.state(['!disabled'])
            self.finish_button.state(['disabled'])

    def poll(self):
        self._timers.pop('poll', None)
        if self.closed:
            return
        if not self.viewer.current():
            self.close()
            return
        if self.page == 2 and self.favorites.revision != self.keys_revision:
            self.reload_keys()
        if self.recorder:
            if not self.ready():
                self.stop()
            while self.recorder:
                try:
                    state,value=self.recorder.events.get_nowait()
                except queue.Empty:
                    break
                if state=='recording':
                    self.voice_label.config(text='  录音中    最长 25 秒')
                    self.finish_button.state(['!disabled'])
                elif state=='recognizing':
                    self.finish_button.state(['disabled'])
                    self.voice_label.config(text='  正在本机识别…')
                else:
                    self.stop()
                    if state=='draft':
                        self.draft.insert('end',value)
                        self.draft.focus_set()
                        self.note.set('请校对文字，再确认发送')
                    else:
                        self.note.set(value)
        self._timers['poll'] = self.window.after(80, self.poll)

    def discard(self):
        self.stop()
        self.draft.delete('1.0','end')
        self.draft.edit_reset()

    def confirm(self):
        value=self.draft.get('1.0','end-1c')
        if self.recorder or not value.strip():
            self.note.set('请先结束录音并检查文字' if self.recorder else '请先输入文字或使用听写')
            return
        try:
            command = pc_combo.text_event(value)
        except ValueError as exc:
            self.note.set(str(exc))
            return
        if self.send([command]):
            self.discard()
            self.note.set('文字已发送到 ' + getattr(self.viewer, 'display_name', '当前设备'))
        else:
            self.note.set('当前设备暂时不能接收文字，草稿已保留')

    def focus_out(self, _):
        if not self.closed:
            self.cancel_timers('focus')
            self._timers['focus'] = self.window.after_idle(self.check_focus)

    def check_focus(self):
        self._timers.pop('focus', None)
        if not self.closed and not self.ready():
            self.stop()

    def escape(self, _):
        if self.recorder or self.player.run:
            self.stop()
        else:
            self.close()

    def destroyed(self,event):
        if event.widget is self.window and not self.closed:
            self.cancel_timers()
            if self.recorder:
                self.recorder.cancel()
            self.closed = True
            self.player.run = None
            self.recorder = None
            self.viewer.actions_panel = None

    def close(self):
        if not self.closed:
            self.stop()
            self.closed = True
            self.cancel_timers()
            self.viewer.actions_panel = None
            self.window.destroy()
