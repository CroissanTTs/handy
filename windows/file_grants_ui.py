"""Local-only control for extending the paired device's files channel."""
from tkinter import ttk
import tkinter as tk

from windows.file_grants import authorize_device, paired_devices
from windows.pc_ui import panel, row, button, line, TEXT, MINT, MUTED


def manage(root, runtime):
    window, body = panel(root, '文件访问')
    window.transient(root)
    line(body, '文件访问', 18, TEXT).pack(fill='x')
    line(body, '默认仅共享传输目录。临时开放本机磁盘后，所选设备可以浏览和下载个人文件。').pack(fill='x', pady=4)
    line(body, '本机账户的权限仍然有效。停止接收、到期或手动收回后，设备恢复原有权限。').pack(fill='x')
    line(body, '设备    ·    请比对名称和身份前缀', 11, MINT).pack(fill='x', pady=(18,6))
    picker = ttk.Combobox(body, state='readonly')
    picker.pack(fill='x')
    options = row(body, 10)
    mode = ttk.Combobox(options, values=['本机磁盘 · 只读', '本机磁盘 · 可上传新文件'], state='readonly', width=28)
    mode.pack(side='left')
    mode.current(0)
    duration = ttk.Combobox(options, values=['15 分钟','30 分钟','60 分钟'], state='readonly', width=14)
    duration.pack(side='left', padx=10)
    duration.current(0)
    info = line(body, '', 10, MINT)
    info.pack(fill='x', pady=(0,8))
    line(body, '本次已开放', 11, TEXT).pack(fill='x')
    active = tk.Listbox(body, height=4, bg='#111d30', fg=MUTED, selectbackground='#25495c',
                        borderwidth=0, font=('Microsoft YaHei UI', 10))
    active.pack(fill='both', expand=True, pady=(4,10))
    devices, receiver = (), None

    def refresh():
        nonlocal devices, receiver
        receiver, devices = runtime.office, ()
        picker.set('')
        mode.current(0)
        if receiver is not None:
            try:
                devices = paired_devices(receiver)
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                info.config(text='读取配对记录失败。可以先收回所有临时权限。')
            else:
                info.config(text='请主动选择已核对的设备' if devices else
                            '暂无可选设备。请先配对，为 Handy 设备勾选「文件传输」。')
        else:
            info.config(text='请先启动接收端')
        picker.configure(values=[device.label for device in devices])

    def edit(grant):
        if receiver is None or receiver is not runtime.office:
            refresh()
            return
        index = picker.current()
        if not 0 <= index < len(devices):
            info.config(text='请选择一台已核对身份的设备')
            return
        item = devices[index]
        if grant:
            try:
                if item not in paired_devices(receiver):
                    raise PermissionError()
                seconds = (900,1800,3600)[max(0,duration.current())]
                authorize_device(receiver, item, writable=mode.current() == 1, seconds=seconds)
            except (ValueError, OSError, AttributeError, KeyError, TypeError):
                info.config(text='设备身份或权限已变化，请刷新设备')
                return
            info.config(text='已开放，请在控制端刷新文件位置。不会覆盖现有文件。')
        else:
            receiver.file_grants.revoke(item.cert)
            info.config(text='已收回所选设备的临时权限')
        render()

    def clear():
        if runtime.office:
            runtime.office.file_grants.revoke()
        info.config(text='已收回所有临时权限')
        render()

    def render():
        active.delete(0, 'end')
        pending = runtime.office.file_grants.summary() if runtime.office else []
        for label, write, secs in pending:
            active.insert('end', f'  {label}    ·    {"可上传" if write else "只读"}    ·    {secs//60:02}:{secs%60:02}')
        if not pending:
            active.insert('end','  当前没有开放本机磁盘')

    def poll():
        if receiver is not runtime.office:
            refresh()
        render()
        window.after(1000, poll)

    bar = row(body)
    button(bar, '临时开放', lambda: edit(True), True)
    button(bar, '收回所选设备', lambda: edit(False))
    button(bar, '全部收回', clear)
    button(bar, '刷新设备', refresh)
    button(bar, '完成', window.destroy, side='right')
    refresh()
    poll()
    return window
