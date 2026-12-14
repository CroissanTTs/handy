"""Session-local action palette and explicit, private dictation preview."""
import queue
import tkinter as tk
from tkinter import messagebox, ttk

from windows import pc_combo, voice_input
from windows.pc_ui import BG, CARD, MINT, MUTED, TEXT, button, line, panel, row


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


def editor(parent, rows=6):
    field = tk.Text(parent, height=rows, bg='#101e31', fg=TEXT, insertbackground=MINT,
                    selectbackground='#22545f', relief='flat', font=('Microsoft YaHei UI',11),
                    padx=12, pady=9, wrap='word', undo=True, maxundo=40, highlightthickness=1,
                    highlightbackground='#273852', highlightcolor=MINT)
    field.pack(fill='both',expand=True,pady=(6,9))
    return field


class Actions:
    def __init__(self, viewer):
        self.viewer = viewer
        self.closed = False
        self.recorder = None
        self.window, box = panel(viewer.window, '组合与语音   ·   ' + viewer.address)
        self.window.title('组合与语音   ·   ' + viewer.address + '   ·   Handy')
        self.window.transient(viewer.window)
        self.window.geometry('850x560')
        self.window.minsize(775,510)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.bind('<Escape>', self.escape)
        self.window.bind('<Destroy>', self.destroyed, add='+')
        self.window.bind('<FocusOut>', self.focus_out, add='+')
        header = row(box)
        self.tabs = [button(header, label, lambda n=i:self.select_tab(n)) for i,label in
                     enumerate(('组合操作','语音输入'))]
        line(header, '当前设备    ' + viewer.address, 10, MINT).pack(side='right')
        self.note = tk.StringVar(self.window)
        status = row(box, (8,0))
        status.pack_configure(side='bottom')
        button(status,'完成',self.close,side='right')
        line(status,'',10,MINT,textvariable=self.note,wraplength=615).pack(side='left')
        self.pages = [tk.Frame(box, bg=BG) for _ in self.tabs]
        self.favorites = pc_combo.Favorites(viewer.hub.data)
        self.presets = {}
        self.player = pc_combo.Player(self.window.after, self.ready, self.send, self.note.set)
        self.combo_page(self.pages[0])
        self.voice_page(self.pages[1])
        self.select_tab(0)
        self.reload()
        self.window.focus_set()
        self.window.after(80,self.poll)

    def combo_page(self, parent):
        left = tk.Frame(parent,bg=CARD,padx=10,pady=10)
        left.pack(side='left',fill='y',padx=(0,14))
        head = row(left)
        line(head,'本机收藏',11,MINT).pack(side='left')
        button(head,'刷新',self.reload,side='right')
        self.saved = tk.Listbox(left, bg=CARD,fg=TEXT,selectbackground='#285064',selectforeground=MINT,
                               activestyle='none',exportselection=False,width=18,height=7,
                               borderwidth=0,highlightthickness=0,font=('Microsoft YaHei UI',12))
        self.saved.pack(fill='both',expand=True,pady=10)
        self.saved.bind('<<ListboxSelect>>',lambda e:self.load())
        self.saved.bind('<Double-Button-1>',lambda e:self.run_selected(e))
        edit = row(left)
        button(edit,'新建',self.new)
        button(edit,'删除',self.remove)
        right=tk.Frame(parent,bg=BG)
        right.pack(side='left',fill='both',expand=True)
        head=row(right)
        self.title=ttk.Entry(head)
        self.title.pack(side='left',fill='x',expand=True,padx=(0,6))
        button(head,'保存到本机',self.save)
        self.shortcut = tk.BooleanVar(parent, bool(self.viewer.controls.mac_shortcuts))
        if self.viewer.desktop.receiver.platform == 'macos':
            tk.Checkbutton(right,text='将 CTRL 映射为 ⌘。CONTROL 始终发送 Control，CMD 始终发送 ⌘',variable=self.shortcut,
                           selectcolor=BG, bg=BG, fg=TEXT, activebackground=BG, activeforeground=MINT).pack(anchor='w')
        line(right,'每行一个步骤。可直接编辑，或从下方插入按键、文字和等待。').pack(fill='x',pady=(8,0))
        self.source = editor(right)
        tools=row(right)
        self.kind = ttk.Combobox(tools,values=['按键','文字','等待'],state='readonly',width=6)
        self.kind.pack(side='left',padx=(0,6))
        self.kind.current(0)
        self.argument=ttk.Entry(tools)
        self.argument.pack(side='left',fill='x',expand=True,padx=(0,6))
        self.argument.insert(0,'CTRL+S')
        self.kind.bind('<<ComboboxSelected>>', lambda e:self.suggest())
        button(tools,'添加一步',self.append)
        run=row(right,(10,0))
        button(run,'运行组合',self.play,True)
        button(run,'停止',self.stop)
        line(run,'等待按毫秒填写，切换窗口会停止。').pack(side='left')

    def voice_page(self,parent):
        line(parent,'离线听写',16,TEXT).pack(fill='x')
        line(parent,'在本机识别中英文，每段最长 25 秒。检查文字后再发到当前电脑。').pack(fill='x',pady=(4,12))
        actions=row(parent)
        self.listen_button=button(actions,'开始录音',self.listen,True)
        self.finish_button=button(actions,'结束并识别',self.finish)
        self.finish_button.state(['disabled'])
        button(actions,'取消',self.stop)
        self.voice_label=line(actions,'  麦克风未开启',10,MINT)
        self.voice_label.pack(side='left')
        if not voice_input.available():
            self.listen_button.state(['disabled'])
            self.voice_label.config(text='未安装本机语音组件，请使用语音版')
        self.draft = editor(parent,7)
        footer=row(parent)
        button(footer,'确认发送文字',self.confirm,True)
        button(footer,'清空',self.discard)
        line(footer,'录音与识别结果不会自动发送或保存。').pack(side='left')

    def ready(self):
        return not self.closed and self.viewer.action_ready(self.window)

    def send(self, events):
        return self.viewer.send_actions(self.window, events)

    def select_tab(self,index):
        self.stop()
        for i,page in enumerate(self.pages):
            page.pack_forget()
            self.tabs[i].configure(style='Accent.TButton' if i==index else 'TButton')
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
        self.player.cancel()
        if self.recorder:
            self.recorder.cancel()
            self.recorder=None
            self.voice_label.config(text='  麦克风已关闭')
            self.listen_button.state(['!disabled'])
            self.finish_button.state(['disabled'])

    def poll(self):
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
        self.window.after(80,self.poll)

    def discard(self):
        self.stop()
        self.draft.delete('1.0','end')
        self.draft.edit_reset()

    def confirm(self):
        value=self.draft.get('1.0','end-1c')
        if self.recorder or not value.strip():
            self.note.set('请先结束录音并检查文字')
            return
        try:
            command = pc_combo.text_event(value)
        except ValueError as exc:
            self.note.set(str(exc))
            return
        if self.send([command]):
            self.discard()
            self.note.set('文字已发送到 ' + self.viewer.address)
        else:
            self.note.set('当前设备暂时不能接收文字，草稿已保留')

    def focus_out(self, _):
        if not self.closed:
            self.window.after_idle(self.check_focus)

    def check_focus(self):
        if not self.closed and not self.ready():
            self.stop()

    def escape(self, _):
        if self.recorder or self.player.run:
            self.stop()
        else:
            self.close()

    def destroyed(self,event):
        if event.widget is self.window and not self.closed:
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
            self.viewer.actions_panel = None
            self.window.destroy()
