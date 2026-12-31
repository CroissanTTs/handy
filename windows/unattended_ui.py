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
        self.epoch = 0
        self.timer = self.countdown = None
        self.summary = None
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
        self.epoch += 1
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
        self.epoch += 1
        self.closed = True
        self.ready = False
        self.restart.cancel()
        self.dismiss()
        self.dismiss_status()
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)

    def status_text(self):
        # Do not run refresh() here. It can modify enrollment and file access.
        try:
            if self.enrollment.active():
                return '已启用' if self.ready else '等待本机检查'
            if os.path.lexists(self.app.runtime.data/system.MARK):
                return '启用记录需要本机检查'
            return '组件已安装，尚未启用' if self.enrollment.record() else '尚未启用'
        except (setup.SetupError,OSError,RuntimeError,ValueError):
            return '需要本机检查'

    def dismiss_status(self):
        w,self.summary=self.summary,None
        if w is not None:
            try:
                w.destroy()
            except tk.TclError:
                pass

    def show_status(self):
        # A remote click must never enter owner review or cancel a reboot.
        # This window stays read-only even if the last client disconnects.
        if self.summary is not None and self.summary.winfo_exists():
            self.summary.deiconify()
            self.summary.lift()
            self.summary_state.configure(text=self.status_text())
            return
        t=self.app.home.theme
        u=t.u
        w=self.summary=tk.Toplevel(self.app.root,bg=v.BASE)
        w.title('Handy · 无人值守状态')
        w.protocol('WM_DELETE_WINDOW',self.dismiss_status)
        w.bind('<Escape>',lambda _:self.dismiss_status())
        w.transient(self.app.root)
        t.label(w,'无人值守',21,v.INK,v.BASE,True).pack(anchor='w',padx=u(22),pady=(u(20),u(12)))
        panel=tk.Frame(w,bg=v.PANEL)
        panel.pack(fill='x',padx=u(20))
        self.summary_state=t.label(panel,self.status_text(),16,v.INK,v.PANEL,True)
        self.summary_state.pack(anchor='w',padx=u(16),pady=(u(14),u(5)))
        t.label(panel,'远程连接期间只能查看状态。要修改设置，请先断开远程桌面和鼠标连接，'
                '保留常规接收，再到这台电脑上重新打开「无人值守」。',
                14,v.TEXT,v.PANEL,wraplength=u(390)).pack(
                    anchor='w',padx=u(16),pady=(0,u(14)))
        t.button(w,'关闭',self.dismiss_status,'Accent.TButton').pack(
            anchor='e',padx=u(20),pady=(u(14),u(18)))

    def open(self):
        app = self.app
        if app.closing or app.working or app.runtime.temporary is not None:
            app.status.set('请等待当前操作完成或结束临时共享。')
            return
        if getattr(app.runtime.office,'desktop_in_use',False):
            self.show_status()
            return
        self.dismiss_status()
        if self.restart.pending:
            self.cancel()
        app._local_dialog('signin_window',lambda: Settings(self).top)


def _guide(parent, theme, installer):
    t,u=theme,theme.u
    box=tk.Toplevel(parent,bg=v.BASE)
    box.title('Handy · 已有服务与手动安装')
    box.transient(parent)
    def dismiss():
        box.destroy()
        parent.grab_set()
    box.protocol('WM_DELETE_WINDOW',dismiss)
    box.bind('<Escape>',lambda _:dismiss())
    box.grab_set()
    for title,body in (
            ('首次使用只需返回并点「启用无人值守」',
             '这里仅用于已有服务或手动配置。若需手动安装，请选官方 2.8.91 x64。\n'
             '保留服务模式，不添加防火墙例外，不开启模拟 Ctrl+Alt+Del。'),
            ('仅允许本机访问',
             '在 Access Control 勾选允许回环和仅回环。主端口保留 5900。\n'
             '关闭网页访问、文件传输和额外端口。保留本机和远程键鼠。'),
            ('分别设置连接密钥和管理密钥',
             '两项认证都要开启。连接密钥用 8 位可见英文字符、数字或符号。\n'
             '两项密钥应不同。不要复用 Windows 密码。'),
            ('启动并检查',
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
    t.button(actions,'返回',dismiss,'Accent.TButton').pack(side='right')
    t.button(actions,'选择安装包',choose,'Ghost.TButton').pack(side='right',padx=u(6))


class Settings:
    def __init__(self, controller):
        self.manager,self.app,self.owner=controller,controller.app,controller.enrollment
        self.busy=False
        t=self.app.home.theme
        u=t.u
        w=self.top=tk.Toplevel(self.app.root,bg=v.BASE)
        w.title('Handy · 无人值守 · 仅限本机设置')
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda _:self.close())
        heading=tk.Frame(w,bg=v.BASE)
        heading.pack(fill='x',padx=u(22),pady=(u(20),u(10)))
        t.label(heading,'重启后连接 Windows',21,v.INK,v.BASE,True).pack(side='left')
        self.reload=t.button(heading,'重新检查',self.inspect,'Ghost.TButton')
        self.reload.pack(side='right')
        t.label(w,'已获得「显示与控制」权限的长期配对设备均可重启本机、查看首次登录画面。'
                '包括今后授权的设备。仍需你输入 Windows 密码或 PIN。',
                14,v.TEXT,v.BASE,wraplength=u(535)).pack(anchor='w',padx=u(22),pady=(0,u(12)))

        def row(title, label, action):
            body=tk.Frame(w,bg=v.PANEL)
            body.pack(fill='x',padx=u(20),pady=(0,u(4)))
            button=t.button(body,label,action,'Ghost.TButton')
            button.pack(side='right',padx=u(14),pady=u(10))
            t.label(body,title,15,v.INK,v.PANEL,True).pack(anchor='w',padx=u(14),pady=(u(12),u(4)))
            desc=t.label(body,'',13,v.TEXT,v.PANEL,wraplength=u(363))
            desc.pack(anchor='w',padx=u(14),pady=(0,u(12)))
            return desc,button

        self.local,self.guide=row('本机组件','高级设置',lambda:_guide(w,t,self.provider))
        self.service,self.setup=row('启动与授权','移除组件',self.configure)
        self.setup_pack=self.setup.pack_info()
        self.setup_pack['before']=self.setup.master.winfo_children()[1]
        self.scope,self.switch=row('无人值守','启用无人值守',self.toggle)
        self.note=t.label(w,'',13,v.TEXT,v.BASE,wraplength=u(535))
        self.note.pack(anchor='w',padx=u(22),pady=(u(10),u(4)))
        self.done=t.button(w,'完成',self.close)
        self.done.pack(anchor='e',padx=u(20),pady=(u(8),u(16)))
        self.inspect()

    def close(self):
        if not self.busy:
            self.top.destroy()

    def _normal(self):
        app=self.app
        office=app.runtime.office
        return bool(office is not None and office.listening and app.runtime.temporary is None
                    and not (app.closing or app.closed or getattr(app,'working',False)
                             or getattr(self.manager,'closed',False)))

    def inspect(self, message=''):
        if getattr(self,'busy',False):
            return
        self.manager.refresh()
        self.cfg=None
        self.external=False
        self.enabled=os.path.lexists(self.owner.data/system.MARK)
        normal=self._normal()
        ok=ready=known=False
        try:
            self.cfg=self.owner.record()
            known=True
        except setup.SetupError as error:
            local=str(error)
        if known:
            try:
                self.owner.check()
                ok=ready=True
                local='TightVNC 仅供本机访问，登录服务已验证。'
                info='组件已就绪，尚未启用。请在本机点击「启用无人值守」。'
            except setup.SetupError as error:
                info=str(error)
                local='已安装登录组件，请检查本机服务。'
                if not self.cfg:
                    try:
                        self.external=setup.provider_present()
                        if self.external:
                            local='已有 TightVNC，保留原配置。启用时需验证已有连接密钥。'
                            setup.local_console()
                        else:
                            local='安装内置 TightVNC 和两项 Handy 服务。仅向局域网和 Tailscale 开放 Handy 登录连接，VNC 限本机使用。'
                        ok=True
                        info=('启用时请核对已有服务及管理员提示。' if self.external
                              else '点击后只需确认 Windows 管理员提示。')
                    except (setup.SetupError,OSError,ValueError) as exc:
                        info=str(exc) if isinstance(exc,setup.SetupError) else '无法核对已有服务，请检查高级设置。'
        else:
            info='安装记录无法确认。'
        startup='登录后自动启动 Handy 并接收连接。服务可只读本机的 Handy 证书、密钥和授权记录。'
        if self.cfg:
            startup='版本 '+self.cfg.version+'  ·  '+startup
            if not self.setup.winfo_manager():
                self.setup.pack(**self.setup_pack)
            self.setup.state(['!disabled' if self.cfg.version==system.INSTALL else 'disabled'])
        else:
            self.setup.pack_forget()
        if known and ok:
            state=self.owner.login.snapshot()[0]
            if state == self.owner.login.UNAVAILABLE:
                ok=False
                info='启动项不可用，请检查 Windows 启动应用。'
            if state == self.owner.login.OTHER_BUILD:
                startup='将把 Handy 登录启动切换至本版本并自动接收。服务只读主机身份和授权。'
        if self.enabled:
            info=('已启用。暂停将撤回登录访问。' if ready and self.manager.ready
                  else '启用记录未通过检查。请先暂停，再重新启用。')
        elif not normal or self.owner.network.paused():
            ok=False
            info='请先在常规共享中开始接收。'
        self.local.configure(text=local)
        self.service.configure(text=startup)
        self.scope.configure(text=info)
        self.switch.configure(text='暂停' if self.enabled else '启用无人值守',
                              style='Outline.TButton' if self.enabled else 'Accent.TButton')
        self.switch.state(['!disabled' if self.enabled or ok else 'disabled'])
        self.note.configure(text=message or '此页仅限本机操作。关闭后恢复远程键鼠。首次登录前请确认网络可用。')

    def toggle(self):
        if self.busy:
            return
        try:
            if self.enabled:
                self.owner.disable()
                self.inspect('已关闭登录访问与远程重启。登录启动项和常规共享设置保留。')
                return
            if not self._normal() or self.owner.network.paused():
                raise setup.SetupError('请先开始常规共享。')
            office=self.app.runtime.office
            previous=self.owner.login.snapshot()
            if previous[0]==self.owner.login.UNAVAILABLE:
                raise setup.SetupError('登录启动不可用，请检查启动项。')
            if self.owner.record()!=self.cfg or os.path.lexists(self.owner.data/system.MARK):
                raise setup.SetupError('安装记录有变动。请重新核对。')
            epoch=self.manager.epoch
            pin=setup.fingerprint(self.owner.data)
            def complete():
                try:
                    if (not self._normal() or self.app.runtime.office is not office
                            or self.manager.epoch!=epoch or self.owner.network.paused()
                            or self.owner.login.snapshot()!=previous
                            or setup.fingerprint(self.owner.data)!=pin
                            or os.path.lexists(self.owner.data/system.MARK)):
                        raise setup.SetupError('本机状态已改变，未启用无人值守。请核对后再试。')
                    self.owner.enable(previous)
                    self.inspect('已启用。首次试用请在电脑旁验证，登录后重新连接桌面。')
                except setup.SetupError as error:
                    self.inspect(str(error))
                except (OSError,RuntimeError,ValueError):
                    self.inspect('未能启用，请检查本机身份与启动项。')
            if self.cfg:
                complete()
            else:
                if setup.provider_present()!=self.external:
                    raise setup.SetupError('本机组件有变动，请重新检查。')
                action='install' if self.external else 'integrate'
                self._launch(lambda:setup.invoke(self.owner.data,action,expected_pin=pin),complete)
        except setup.SetupError as error:
            self.inspect(str(error))
        except (OSError,RuntimeError,ValueError):
            self.inspect('设置未完成，请检查本机服务与启用状态。')

    def provider(self, path):
        self._launch(lambda:setup.provider_wizard(path))

    def configure(self):
        if self.busy or not self.cfg:
            return
        try:
            if self.enabled:
                if not messagebox.askyesno('先暂停无人值守？','暂停后将请求管理员确认移除。即使取消移除，登录访问也会保持关闭。',
                                          parent=self.top,default='no'):
                    return
                self.owner.disable()
        except setup.SetupError as error:
            self.inspect(str(error))
            return
        self._launch(lambda:setup.invoke(self.owner.data,'uninstall'),
                     lambda:self.inspect('已移除 Handy 登录组件和专用规则。已有配对保留。'))

    def _launch(self, work, success=None):
        if self.busy:
            return
        self.busy=True
        buttons=(self.guide,self.reload,self.setup,self.switch,self.done)
        for button in buttons:
            button.state(['disabled'])
        self.note.configure(text='请确认本机管理员提示。正在核验组件，完成前不会开放登录访问。')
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
            if self.app.closing or self.app.closed or self.manager.closed:
                return
            for button in buttons:
                button.state(['!disabled'])
            if status is True and success is not None:
                success()
            elif status is False:
                self.inspect('本次操作已取消。')
            else:
                self.inspect(status if isinstance(status,str) else '未能确认安装结果，请重新检查。')

        threading.Thread(target=worker,daemon=True).start()
        self.top.after(150,finish)
