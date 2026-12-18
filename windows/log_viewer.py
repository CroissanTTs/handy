"""Read-only view of verified phone reports and the host's bounded log tail."""

import tkinter as tk
from tkinter import ttk
from windows import visuals as v


def _pc_summary(runtime):
    receiver = runtime.office
    status = getattr(receiver, 'pc_input_status', None)
    if status is None or receiver is getattr(runtime, 'temporary', None):
        return ''
    return status.summary(paused=receiver.reviewing_files())


def show_logs(parent, runtime):
    from windows.diagnostics import read_diagnostics

    window = tk.Toplevel(parent)
    window.title('Handy  ·  连接日志')
    window.geometry(f'{min(960,window.winfo_screenwidth()-24)}x{min(640,window.winfo_screenheight()-80)}')
    window.minsize(640, 400)
    frame = ttk.Frame(window, padding=20)
    frame.pack(fill='both', expand=True)
    state = tk.StringVar()
    ttk.Label(frame,text='连接日志',font=('Microsoft YaHei UI',-21,'bold'),foreground=v.INK).pack(anchor='w')
    summary=ttk.Label(frame,textvariable=state,wraplength=900)
    summary.pack(fill='x', pady=(9,14))
    summary.bind('<Configure>',lambda e:summary.configure(wraplength=max(50,e.width)))
    pc = ttk.Label(frame, wraplength=900, foreground=v.INK)
    pc.bind('<Configure>', lambda e: pc.configure(wraplength=max(50, e.width)))
    content = ttk.Frame(frame)
    content.pack(fill='both', expand=True)
    text = tk.Text(content, wrap='word', state='disabled', font=('Consolas',-14),
                   bg=v.PANEL,fg=v.INK,selectbackground=v.TINT,selectforeground=v.INK,
                   relief='flat',highlightthickness=1,highlightbackground=v.LINE,highlightcolor=v.ACCENT,
                   padx=12,pady=12,spacing3=3)
    scroll = ttk.Scrollbar(content, orient='vertical', command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    text.pack(side='left', fill='both', expand=True)
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=(10, 0))

    def refresh():
        if runtime.diagnostics is not None:
            status = '手机报告接收已启动；断网期间保留在手机，下次连接时补传。'
        elif runtime.diagnostics_error:
            status = '手机报告接收暂不可用：' + runtime.diagnostics_error
        else:
            status = '手机报告接收未启动；已保存的日志仍可查看。'
        if runtime.office is not None:
            status += '\n办公模式接收已启动。'
        elif runtime.office_error:
            status += '\n办公模式暂不可用：' + runtime.office_error
        else:
            status += '\n办公模式接收未启动。'
        state.set(status + '\n仅新版本手机支持错误回传；主机断开记录不等同于手机的具体错误。')
        try:
            value = read_diagnostics(runtime.data)
        except (OSError, ValueError) as error:
            value = '无法读取日志：' + str(error)
        previous = text.yview()
        text.configure(state='normal')
        text.delete('1.0', 'end')
        text.insert('1.0', value)
        text.configure(state='disabled')
        text.yview_moveto(previous[0])

    def copy():
        window.clipboard_clear()
        window.clipboard_append(text.get('1.0', 'end-1c'))

    # Update only the in-memory status. Log reads and clipboard copies stay manual.
    timer = None

    def update_pc():
        nonlocal timer
        value = _pc_summary(runtime)
        if value != pc['text']:
            pc.configure(text=value)
            if value:
                pc.pack(before=content, fill='x', pady=(0, 12))
            else:
                pc.pack_forget()
        timer = window.after(750, update_pc)

    def stop(event):
        if event.widget is window and timer is not None:
            window.after_cancel(timer)

    ttk.Button(buttons, text='刷新', command=refresh).pack(side='left')
    ttk.Button(buttons, text='复制当前日志', command=copy).pack(side='left', padx=8)
    ttk.Label(buttons, text='记录含设备与网络信息，分享前请核对。').pack(side='right')
    refresh()
    window.bind('<Destroy>', stop, add='+')
    update_pc()
    return window
