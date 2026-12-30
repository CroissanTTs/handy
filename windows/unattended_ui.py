"""Owner-only setup and a visible, cancellable restart on the signed-in desktop."""
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
import webbrowser

from windows import login_system as system, login_setup as setup, visuals as v
from windows.unattended import Restart, reboot_windows


class Controller:
    def __init__(self, app, *, enrollment=None, execute=reboot_windows, clock=time.monotonic):
        self.app = app
        self.enrollment = enrollment or setup.Enrollment(app.runtime.data,app.network,app.login_item)
        self.clock = clock
        self.next_check = 0
        self.ready = self.closed = False
        self.timer = self.countdown = None
        self.restart = app.runtime.restart = Restart(self._available,execute,clock=clock)

    def _available(self):
        # Also runs on the TLS thread. Never use Tk or mutate the enrollment here.
        runtime = self.app.runtime
        return (self.ready and not self.closed and not self.app.closing and not self.app.closed
                and runtime.temporary is None and runtime.office is not None and runtime.office.listening
                and not runtime.file_grants.reviewing.is_set() and self.enrollment.active())

    def refresh(self):
        self.next_check = self.clock()+2
        old = self.ready
        try:
            ready = self.enrollment.refresh()
        except (setup.SetupError,OSError,ValueError,RuntimeError):
            ready = False
            if old:
                self.app.status.set('无人值守暂不可用。请在「共享本机」检查服务和授权。')
        self.ready = ready
        button = getattr(getattr(self.app,'home',None),'signin_button',None)
        if button is not None:
            button.configure(text='无人值守 · 已开' if self.ready else '无人值守',
                             style='Selected.TButton' if self.ready else 'Quiet.TButton')

    def poll(self):
        if self.closed or self.app.closed:
            return
        try:
            if self.clock() >= self.next_check:
                self.refresh()
            if self.restart.pending:
                value = self.restart.tick()
                self.render(value)
        except Exception:
            # If the countdown cannot be presented, the operation must not execute.
            self.restart.cancel()
            self.dismiss()
            self.app.status.set('重启已取消，请检查本机状态。')
        finally:
            if not self.closed and not self.app.closed:
                self.timer = self.app.root.after(250 if self.restart.pending else 500,self.poll)

    def cancel(self):
        self.restart.cancel()
        self.dismiss()
        self.app.status.set('本次重启已取消。')

    def dismiss(self):
        if self.countdown is not None:
            top,self.countdown = self.countdown,None
            try:
                top.destroy()
            except tk.TclError:
                pass

    def render(self, value):
        if not isinstance(value,int):
            self.dismiss()
            self.app.status.set({'sent':'已向 Windows 提交重启。如有未保存内容，请先处理系统提示。',
                                 'failed':'Windows 未接受重启请求，请检查系统权限。'
                                 }.get(value,'连接或权限已变化，已取消重启。'))
            return
        if self.countdown is None:
            t=self.app.home.theme
            u=t.u
            w=self.countdown=tk.Toplevel(self.app.root,bg=v.PANEL)
            w.title('Handy · 远程重启')
            w.resizable(False,False)
            w.attributes('-topmost',True)
            w.protocol('WM_DELETE_WINDOW',self.cancel)
            w.bind('<Escape>',lambda _:self.cancel())
            self.seconds=t.label(w,'',22,v.INK,v.PANEL,True)
            self.seconds.pack(anchor='w',padx=u(24),pady=(u(22),u(8)))
            t.label(w,'已授权设备请求重启这台电脑。请保存工作。断开连接或撤回授权会取消本次请求。',
                    14,v.TEXT,v.PANEL,wraplength=u(365)).pack(anchor='w',padx=u(24))
            t.button(w,'取消重启',self.cancel,'Accent.TButton').pack(fill='x',padx=u(24),pady=u(22))
        self.seconds.configure(text=f'Windows 将在 {value} 秒后重启')

    def pause(self):
        self.restart.cancel()
        self.dismiss()
        self.ready = False
        if os.path.lexists(self.app.runtime.data/system.MARK):
            try:
                self.enrollment.disable()
            except setup.SetupError as error:
                self.app.status.set(str(error))
                return False
        return True

    def close(self):
        self.closed = True
        self.ready = False
        self.restart.cancel()
        self.dismiss()
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)

    def open(self):
        app = self.app
        if app.closing or app.working or app.runtime.temporary is not None:
            app.status.set('请等待当前操作完成或结束临时共享。')
            return
        if self.restart.pending:
            self.cancel()
        app._local_dialog('signin_window',lambda: Settings(self).top)


def _guide(parent, theme, installer):
    t,u=theme,theme.u
    box=tk.Toplevel(parent,bg=v.BASE)
    box.title('Handy · 本机控制台')
    box.transient(parent)
    def dismiss():
        box.destroy()
        parent.grab_set()
    box.protocol('WM_DELETE_WINDOW',dismiss)
    box.bind('<Escape>',lambda _:dismiss())
    box.grab_set()
    for title,body in (
            ('1    从官网获取 TightVNC 2.8.91 x64',
             '下载后点「选择安装包」。已安装服务可直接核对以下设置。\n'
             '保留服务模式，取消防火墙例外和模拟 Ctrl+Alt+Del。'),
            ('2    仅允许本机访问',
             '在 Access Control 勾选允许回环和仅回环。主端口保留 5900。\n'
             '关闭网页访问、文件传输和额外端口。保留本机和远程键鼠。'),
            ('3    分别设置连接密钥和管理密钥',
             '两项认证都要开启。连接密钥用 8 位可见英文字符、数字或符号。\n'
             '两项密钥应不同。不要复用 Windows 密码。'),
            ('4    启动并检查',
             '将服务设为自动启动。确认正在运行后，返回点「重新检查」。\n'
             '安装 Handy 服务时只填连接密钥。'),
            ('通过 Tailscale 连接',
             '在被控电脑启用 Tailscale 无人值守运行。\n'
             '校园网登录和开机前的磁盘解锁需要另外处理。')):
        t.label(box,title,15,v.INK,v.BASE,True).pack(anchor='w',padx=u(20),pady=(u(13),u(4)))
        t.label(box,body,13,v.TEXT,v.BASE,wraplength=u(522)).pack(anchor='w',padx=u(20))
    actions=tk.Frame(box,bg=v.BASE)
    actions.pack(fill='x',padx=u(20),pady=u(16))
    for title,url in (('TightVNC 官网','https://www.tightvnc.com/download.php'),
                      ('Tailscale 说明','https://tailscale.com/docs/how-to/run-unattended')):
        t.button(actions,title,lambda url=url:webbrowser.open(url),'Ghost.TButton').pack(side='left',padx=(0,u(6)))
    def choose():
        name=filedialog.askopenfilename(parent=box,title='选择 TightVNC 2.8.91 官方 x64 安装包',
                                        filetypes=(('Windows 安装包','*.msi'),))
        if not name or not messagebox.askyesno(
                '在本机打开 TightVNC 安装向导？',
                '会先核对官方 x64 安装包的 SHA-256，然后带着仅本机、不开防火墙例外和关闭文件传输的设置打开向导。'
                '请自行确认发布者和选项。安装将添加本机服务，不会自动重启。',
                parent=box,default='no'):
            return
        dismiss()
        installer(Path(name))
    t.button(actions,'返回',dismiss,'Ghost.TButton').pack(side='right')
    t.button(actions,'选择安装包',choose,'Accent.TButton').pack(side='right',padx=u(6))


class Settings:
    def __init__(self, controller):
        self.manager,self.app,self.owner=controller,controller.app,controller.enrollment
        self.busy=False
        t=self.app.home.theme
        u=t.u
        w=self.top=tk.Toplevel(self.app.root,bg=v.BASE)
        w.title('Handy · 无人值守')
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda _:self.close())
        heading=tk.Frame(w,bg=v.BASE)
        heading.pack(fill='x',padx=u(22),pady=(u(20),u(10)))
        t.label(heading,'重启后连接 Windows',21,v.INK,v.BASE,True).pack(side='left')
        self.reload=t.button(heading,'重新检查',self.inspect,'Ghost.TButton')
        self.reload.pack(side='right')
        t.label(w,'只有长期授权且可控制本机的设备可以请求重启、查看登录画面。\n登录时仍需你本人输入 Windows 密码或 PIN。',
                14,v.TEXT,v.BASE,wraplength=u(535)).pack(anchor='w',padx=u(22),pady=(0,u(12)))

        def row(title, label, action):
            body=tk.Frame(w,bg=v.PANEL)
            body.pack(fill='x',padx=u(20),pady=(0,u(4)))
            button=t.button(body,label,action,'Ghost.TButton')
            button.pack(side='right',padx=u(14),pady=u(10))
            t.label(body,title,15,v.INK,v.PANEL,True).pack(anchor='w',padx=u(14),pady=(u(12),u(4)))
            desc=t.label(body,'',13,v.TEXT,v.PANEL,wraplength=u(391))
            desc.pack(anchor='w',padx=u(14),pady=(0,u(12)))
            return desc,button

        self.local,self.guide=row('01   本机控制台','配置说明',lambda:_guide(w,t,self.provider))
        self.service,self.setup=row('02   Handy 登录组件','安装组件',self.configure)
        self.scope,self.switch=row('03   远程重启与登录','启用',self.toggle)
        self.note=t.label(w,'',13,v.TEXT,v.BASE,wraplength=u(535))
        self.note.pack(anchor='w',padx=u(22),pady=(u(10),u(4)))
        self.done=t.button(w,'完成',self.close)
        self.done.pack(anchor='e',padx=u(20),pady=(u(8),u(16)))
        self.inspect()

    def close(self):
        if not self.busy:
            self.top.destroy()

    def inspect(self, message=''):
        self.manager.refresh()
        self.cfg=None
        self.enabled=os.path.lexists(self.owner.data/system.MARK)
        ok=known=False
        try:
            setup.local_console()
            self.local.configure(text='已检测到本机回环端口。安装时将核对服务配置。')
            ok=True
        except setup.SetupError as error:
            self.local.configure(text=str(error))
        try:
            self.cfg=self.owner.record()
            known=True
            desc=('已安装  ·  '+self.cfg.version if self.cfg else '未安装。需要本机管理员确认。')
        except setup.SetupError as error:
            desc=str(error)
        self.service.configure(text=desc)
        self.setup.configure(text='移除组件' if self.cfg else '安装组件')
        office=self.app.runtime.office
        normal=office is not None and office.listening and self.app.runtime.temporary is None
        can_install=known and ((ok and normal) if not self.cfg else self.cfg.version==system.INSTALL)
        self.setup.state(['!disabled' if can_install else 'disabled'])
        try:
            self.owner.check()
            ready=normal
            self.local.configure(text='TightVNC 服务在运行，已确认仅限本机访问。')
            if self.manager.ready:
                info='已启用，暂停将撤回登录访问。'
            elif self.enabled:
                info='启用记录未通过检查。请先暂停，再重新启用。'
            else:
                info='已就绪，启用后登录时将自动打开 Handy。'
        except setup.SetupError as error:
            info=str(error)
            ready=False
        self.scope.configure(text=info if normal else '请先在常规共享中开始接收。')
        self.switch.configure(text='暂停' if self.enabled else '启用',
                              style='Outline.TButton' if self.enabled else 'Accent.TButton')
        self.switch.state(['!disabled' if self.enabled or ready else 'disabled'])
        self.note.configure(text=message or '使用 Tailscale 时需在本机启用无人值守运行。\n开机登录前不提供文件、剪贴板和语音。')

    def toggle(self):
        if self.busy:
            return
        try:
            if self.enabled:
                self.owner.disable()
                self.inspect('已关闭登录访问与远程重启。登录启动项和常规共享设置保留。')
                return
            previous=self.owner.login.snapshot()
            msg=('当前和以后所有长期配对且有控制权限的设备，均可请求重启并在开机后访问真实登录界面。'
                 '请先在「设备与权限」撤回不再信任的设备。\n\n'
                 '同时启用当前版本的登录启动和自动接收。允许服务只读主机证书、密钥和授权记录。'
                 '登录成功后会断开，请重新连接桌面。')
            if previous[0]==self.owner.login.OTHER_BUILD:
                msg+='\n\n将替换另一位置的 Handy 启动项。'
            if not messagebox.askyesno('允许无人值守访问？',msg,parent=self.top,default='no'):
                return
            handler=self.app.runtime.office
            if not handler or not handler.listening or self.app.runtime.temporary is not None:
                raise setup.SetupError('请先开始常规共享。')
            self.owner.enable(previous)
            self.inspect('已启用。请确认 Windows 启动应用已允许 Handy，并在设备旁先做一次重启验证。')
        except setup.SetupError as error:
            self.inspect(str(error))
        except (OSError,RuntimeError,ValueError):
            self.inspect('设置未完成，请检查本机服务与启用状态。')

    def provider(self, path):
        self._launch(lambda:setup.provider_wizard(path))

    def configure(self):
        if self.busy:
            return
        action='uninstall' if self.cfg else 'install'
        try:
            if self.cfg and self.enabled:
                if not messagebox.askyesno('先暂停无人值守？','暂停后将请求管理员确认移除。即使取消移除，登录访问也会保持关闭。',
                                          parent=self.top,default='no'):
                    return
                self.owner.disable()
        except setup.SetupError as error:
            self.inspect(str(error))
            return
        self._launch(lambda:setup.invoke(self.owner.data,action))

    def _launch(self, work):
        if self.busy:
            return
        self.busy=True
        buttons=(self.guide,self.reload,self.setup,self.switch,self.done)
        for button in buttons:
            button.state(['disabled'])
        self.note.configure(text='请在本机核对 Windows 管理员提示和安装窗口。')
        result=queue.SimpleQueue()

        def worker():
            try:
                result.put(work())
            except setup.SetupError as error:
                result.put(str(error))
            except Exception:
                result.put('组件操作失败，请重新检查。')

        def finish():
            try:
                status=result.get_nowait()
            except queue.Empty:
                self.top.after(150,finish)
                return
            self.busy=False
            for button in buttons:
                button.state(['!disabled'])
            self.inspect(status)

        threading.Thread(target=worker,daemon=True).start()
        self.top.after(150,finish)
