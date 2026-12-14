"""Local-only control for extending the paired device's files channel."""
from tkinter import ttk
import tkinter as tk

from windows.file_grants import authorize_device, paired_devices
from windows.pc_ui import panel, row, button, line, table, TEXT, MINT


def manage(root, runtime):
    window, body = panel(root, '文件访问')
    window.transient(root)
    line(body, '文件访问', 18, TEXT).pack(fill='x')
    for text in ('本次仅向所选设备开放符合条件的全部本地盘（含可移动盘）。',
                 '可下载本机账户有权读取的个人文件。到期、收回或停止接收后恢复原有权限。'):
        note = line(body, text)
        note.pack(fill='x', pady=2)
        note.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width-6)))

    devices, receiver = (), None
    records = {}

    def refresh():
        nonlocal devices, receiver
        receiver, devices = runtime.office, ()
        picker.set('')
        mode.current(0)
        duration.current(0)
        if receiver is not None:
            try:
                devices = paired_devices(receiver)
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                info.config(text='读取配对记录失败。可以先收回所有临时权限。')
            else:
                info.config(text='默认仅共享传输目录。临时开放前请核对设备名称和身份前缀。' if devices else
                            '暂无可选设备。请先配对，为 Handy 设备勾选「文件传输」。')
        else:
            info.config(text='请先启动接收端')
        picker.configure(values=[device.label for device in devices])
        allow_button.configure(state='normal' if devices else 'disabled')
        render()

    def connected():
        if receiver is not None and receiver is runtime.office:
            return True
        refresh()
        return False

    def allow():
        if not connected():
            return
        index = picker.current()
        if not 0 <= index < len(devices):
            info.config(text='请选择一台已核对身份的设备')
            return
        item = devices[index]
        try:
            if item not in paired_devices(receiver):
                raise PermissionError()
            seconds = (900,1800,3600)[max(0,duration.current())]
            authorize_device(receiver, item, writable=mode.current() == 1, seconds=seconds)
        except (ValueError, OSError, AttributeError, KeyError, TypeError):
            info.config(text='设备身份或权限已变化，请刷新设备')
            return
        info.config(text='已开放，请在控制端刷新文件位置。不会覆盖现有文件。')
        render()

    def selected():
        selection = active.selection()
        return records.get(selection[0]) if len(selection) == 1 else None

    def selection_changed(event=None):
        revoke_button.configure(state='normal' if selected() else 'disabled')

    def revoke():
        if not connected():
            return
        record = selected()
        if record and receiver.file_grants.revoke_if_current(*record):
            info.config(text='已收回所选设备的临时权限')
        else:
            info.config(text='原授权已失效或更改，请重新选择')
        render()

    def clear():
        if not connected():
            return
        receiver.file_grants.revoke()
        info.config(text='已收回所有临时权限')
        render()

    def render():
        nonlocal records
        pending = {}
        for key, grant, seconds in receiver.file_grants.entries() if receiver else ():
            # Keep the object alive while its row exists. A replacement grant
            # gets a fresh row even if the same device and deadline are shown.
            ident = str(id(grant))
            pending[ident] = key, grant
            remaining = f'{seconds//60:02}:{seconds%60:02}'
            if ident in records:
                active.set(ident, 'remaining', remaining)
            else:
                active.insert('', 'end', iid=ident, values=(grant.label,
                              '可上传新文件' if grant.writable else '只读', remaining))
        for ident in records.keys() - pending.keys():
            active.delete(ident)
        records = pending
        active.heading('device', text='当前授权设备' if records else '当前未开放本机磁盘')
        clear_button.configure(state='normal' if records else 'disabled')
        selection_changed()

    def poll():
        if receiver is not runtime.office:
            refresh()
        else:
            render()
        window.after(1000, poll)

    target = row(body, 6)
    line(target, '设备', 11, TEXT).pack(side='left', padx=(0,10))
    button(target, '刷新设备', refresh, side='right')
    picker = ttk.Combobox(target, state='readonly', width=1)
    picker.pack(side='left', fill='x', expand=True, padx=(0,10))
    options = row(body, 2)
    line(options, '权限', 11, TEXT).pack(side='left', padx=(0,10))
    allow_button = button(options, '临时开放', allow, True, side='right')
    duration = ttk.Combobox(options, values=['15 分钟','30 分钟','60 分钟'], state='readonly', width=12)
    duration.pack(side='right', padx=10)
    mode = ttk.Combobox(options, values=['本机磁盘 · 只读', '本机磁盘 · 可上传新文件'], state='readonly', width=1)
    mode.pack(side='left', fill='x', expand=True)
    info = line(body, '', 10, MINT)
    info.pack(fill='x', pady=(6,10))
    bar = tk.Frame(body, bg=body['bg'])
    bar.pack(side='bottom', fill='x')
    revoke_button = button(bar, '收回所选', revoke)
    clear_button = button(bar, '全部收回', clear)
    button(bar, '完成', window.destroy, side='right')
    active = table(body, ('device', 'mode', 'remaining'), ('当前授权设备', '权限', '剩余时间'))
    active.configure(selectmode='browse', height=3)
    active.column('mode', width=128)
    active.column('remaining', width=98)
    active.bind('<<TreeviewSelect>>', selection_changed)
    refresh()
    window.after(1000, poll)
    return window
