"""Session-local action palette and explicit, private dictation preview."""
import queue
import tkinter as tk
from tkinter import messagebox, ttk

from windows import pc_combo, voice_input
from windows.host_ui import DARK, LINE, TINT
from windows.pc_ui import BG, CARD, MINT, MUTED, TEXT, _section, _theme, button, panel, row, scroll_when_needed


def open_actions(viewer):
    existing = getattr(viewer, 'actions_panel', None)
    if existing and not existing.closed:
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
    def __init__(self, viewer):
        self.viewer = viewer
        self.closed = False
        self._timers = {}
        self.recorder = None
        self.window, box = panel(viewer.window, '组合与语音  ·  ' + viewer.display_name, layout='actions')
        theme = self.theme = _theme(self.window)
        self.window.transient(viewer.window)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.bind('<Escape>', self.escape)
        self.window.bind('<Destroy>', self.destroyed, add='+')
        self.window.bind('<FocusOut>', self.focus_out, add='+')
        header = row(box)
        self.tabs = [button(header, label, lambda n=i: self.select_tab(n)) for i, label in
                     enumerate(('组合操作', '批量输出与语音'))]
        self.target = theme.label(header, '当前电脑   ' + viewer.display_name, 13, MINT, BG,
                                  wraplength=theme.u(350))
        self.target.pack(side='right')
        self.note = tk.StringVar(self.window)
        status = row(box, (theme.u(12), 0))
        status.pack_configure(side='bottom')
        button(status, '完成', self.close, side='right', style='Outline.TButton')
        theme.label(status, color=MUTED, bg=BG, size=13, textvariable=self.note,
                    wraplength=theme.u(500)).pack(side='left')
        self.pages = [tk.Frame(box, bg=BG) for _ in self.tabs]
        self.favorites = pc_combo.Favorites(viewer.hub.data)
        self.presets = {}
        self.player = pc_combo.Player(self.schedule_step, self.ready, self.send, self.note.set)
        self.combo_page(self.pages[0])
        self.voice_page(self.pages[1])
        self.select_tab(0)
        self.reload()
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
        self.window.title(f'组合与语音  ·  {name}  ·  Handy')
        self.target.configure(text='当前电脑   ' + name)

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
        self.shortcut = tk.BooleanVar(parent, self.viewer.desktop.receiver.platform == 'macos')
        if self.viewer.desktop.receiver.platform == 'macos':
            tk.Checkbutton(right, text='将 CTRL 映射为 ⌘    CONTROL 和 CMD 保持原键',
                           variable=self.shortcut, selectcolor=BG, bg=BG, fg=TEXT, font=t.font(13),
                           activebackground=BG, activeforeground=MINT).pack(anchor='w', pady=(t.u(8), 0))
        t.label(right, '每行一步。可直接编辑，也可在下方添加按键、文字和等待。',
                13, MUTED, BG).pack(fill='x', pady=(t.u(8), 0))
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
        return not self.closed and self.viewer.action_ready(self.window)

    def send(self, events):
        return self.viewer.send_actions(self.window, events)

    def select_tab(self,index):
        self.stop()
        for i,page in enumerate(self.pages):
            page.pack_forget()
            self.tabs[i].configure(style='Selected.TButton' if i==index else 'Tab.TButton')
        self.pages[index].pack(fill='both',expand=True,pady=(18,0))
        self.note.set('双击收藏可运行。请勿保存密码等敏感文字。' if index==0 else '离开本窗口将取消尚未完成的录音及识别。')

    def reload(self):
        try:
            self.list_presets(self.favorites.read())
        except (ValueError,OSError,RecursionError):
            self.note.set('无法读取收藏，原有文件将保留')

    def list_presets(self,entries, name=None):
        self.presets=entries
        self.saved.delete(0,'end')
        for title in entries:
            self.saved.insert('end',title)
        if entries:
            selected=list(entries).index(name) if name in entries else 0
            self.saved.selection_set(selected)
            self.saved.see(selected)
            self.load()
        else:
            self.new()

    def new(self):
        self.stop()
        self.saved.selection_clear(0,'end')
        self.title.delete(0,'end')
        self.source.delete('1.0','end')
        self.title.focus_set()

    def load(self):
        if not self.saved.curselection():
            return
        name = self.saved.get(self.saved.curselection()[0])
        self.title.delete(0,'end')
        self.title.insert(0,name)
        self.source.delete('1.0','end')
        self.source.insert('1.0',self.presets[name])

    def save(self):
        name = self.title.get().strip()
        try:
            source = self.source.get('1.0','end-1c')
            self.compile_recipe(source)
            updated = self.favorites.change(self.presets,name,source)
            self.list_presets(updated,name)
            self.note.set('已保存到本机')
        except ValueError as exc:
            self.note.set(str(exc))
        except (OSError,RecursionError):
            self.note.set('保存失败，请检查本机数据目录')

    def remove(self):
        if not self.saved.curselection():
            return
        name=self.saved.get(self.saved.curselection()[0])
        if not messagebox.askyesno('删除组合',f'删除本机收藏「{name}」？',parent=self.window) or self.closed:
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
        return pc_combo.compile_steps(source, mac=self.viewer.desktop.receiver.platform == 'macos',
                                      map_ctrl=self.shortcut.get())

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
