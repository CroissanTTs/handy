"""Local device policy, available even when the Windows receiver is stopped."""
import tkinter as tk
from tkinter import ttk

from windows.file_grants import authorize_device, enable_file_channel, identity, paired_devices
from windows.pc_ui import panel, row, button, line, table, TEXT, MINT


def manage(root, runtime):
    window, body = panel(root, '文件访问')
    window.transient(root)
    window.geometry('844x548')
    window.minsize(740, 510)
    book = runtime.file_grants
    selected = {}
    devices = {}
    build = 0

    head = row(body)
    line(head, '文件访问', 18, TEXT).pack(side='left')
    button(head, '刷新设备', lambda: refresh(), side='right')
    for text in ('仅向下方授权的设备开放本机账户可访问的本地磁盘，包括移动盘和隐藏文件。',
                 '长期授权在重启后仍有效。收回后仅保留原有文件传输权限。设置期间远程键鼠暂停。'):
        note = line(body, text)
        note.pack(fill='x', pady=(4,0))
        note.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width-6)))

    footer = tk.Frame(body, bg=body['bg'])
    footer.pack(side='bottom', fill='x')
    info = line(footer, '', 10, MINT)
    info.pack(fill='x', pady=(3,8))
    info.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width-6)))
    choices = row(footer, 4)
    line(choices, '本机磁盘', 11, TEXT).pack(side='left', padx=(0,10))
    mode = ttk.Combobox(choices, state='readonly',
                        values=['只读 · 浏览和下载','读写 · 另可上传新文件'], width=1)
    mode.pack(side='left', fill='x', expand=True)
    duration = ttk.Combobox(choices, state='readonly',
                            values=['长期记住','15 分钟','30 分钟','60 分钟'], width=14)
    duration.pack(side='left', padx=10)
    save = button(choices, '保存授权', lambda: apply(), True, side='right')
    actions = row(footer, 5)
    remove = button(actions, '收回所选', lambda: revoke())
    clear = button(actions, '全部收回', lambda: revoke(all_devices=True))
    button(actions, '完成', window.destroy, side='right')
    line(body, '', 1).pack(pady=3)
    listing = table(body, ('device','mode','remaining'), ('已配对设备  /  身份摘要','访问范围','有效期'))
    listing.configure(selectmode='browse', height=4)
    listing.column('mode', width=128)
    listing.column('remaining', width=100)

    def chosen():
        ids = listing.selection()
        return ids[0] if len(ids) == 1 and ids[0] in devices else None

    def update_buttons():
        ident = chosen()
        blocked = ident and not devices[ident].files
        warn = book.pending_revoke() or book.unavailable
        save.configure(text='开启文件传输' if blocked else '保存授权',
                       state='normal' if ident and not warn else 'disabled')
        for selector in (mode, duration):
            selector.configure(state='disabled' if blocked or warn else 'readonly')
        remove.configure(state='normal' if ident and selected.get(ident) is not None else 'disabled')
        clear.configure(text='重试全部收回' if warn else '全部收回',
                        state='normal' if warn or any(selected.values()) else 'disabled')

    def selection_changed(event=None):
        ident = chosen()
        grant = selected.get(ident)
        mode.current(1 if grant and grant.writable else 0)
        duration.current(0 if not grant or grant.deadline is None else 1)
        if ident and not (book.pending_revoke() or book.unavailable):
            if devices[ident].files:
                info.config(text='核对设备身份，选择权限后点「保存授权」。上传只新建文件。')
            else:
                info.config(text='开启后可收发传输目录中的文件，并断开该设备的现有连接。若要浏览磁盘，请再保存授权。')
        update_buttons()

    def render():
        entries = {key:(item, time) for key, item, time in book.entries()}
        prior = chosen()
        for ident, device in devices.items():
            item, remaining = entries.get(identity(device.cert), (None, None))
            old = selected.get(ident)
            if old is not item and prior == ident:
                listing.selection_remove(ident)
            selected[ident] = item
            scope = ('文件传输已关闭' if not device.files else '仅传输目录' if not item else
                     '可上传新文件' if item.writable else '只读')
            term = ('—' if not item else '长期记住' if remaining is None else
                    f'{remaining//60:02}:{remaining%60:02}')
            listing.item(ident, values=(device.label,scope,term))
        if book.pending_revoke():
            info.config(text='收回未保存，磁盘访问已暂停。请检查写入权限，并在退出前重试全部收回。')
        elif book.unavailable:
            info.config(text='授权记录无法读取，已暂停长期授权。请核对本机记录或全部收回。')
        update_buttons()

    def refresh():
        nonlocal build
        build += 1
        devices.clear()
        selected.clear()
        listing.delete(*listing.get_children())
        try:
            items = paired_devices(runtime, include_disabled=True)
        except (ValueError, OSError, TypeError, AttributeError, KeyError, RecursionError):
            info.config(text='暂时无法读取配对记录。请刷新设备。')
        else:
            for index, device in enumerate(items):
                ident = f'{build}-{index}'
                devices[ident] = device
                listing.insert('', 'end', iid=ident, values=(device.label,'',''))
            info.config(text='请选择一台已配对的设备。' if items else '暂无设备。请先配对，再点「刷新设备」。')
        selection_changed()
        render()

    def apply():
        ident = chosen()
        if not ident or book.pending_revoke() or book.unavailable:
            return
        device = devices[ident]
        if not device.files:
            try:
                devices[ident] = enable_file_channel(runtime, device)
                selection_changed()
                info.config(text='文件传输已开启。若还需浏览磁盘，请选择权限和有效期，再点「保存授权」。')
            except (ValueError, OSError, AttributeError, TypeError, KeyError, RecursionError):
                info.config(text='无法开启文件传输。请先刷新设备并核对配对身份。')
            render()
            return
        term = duration.current()
        if not 0 <= term <= 3 or mode.current() not in (0,1):
            return
        if term == 0 and not device.anchor:
            info.config(text='这台设备没有唯一配对标识。请选择限时授权或重新配对。')
            return
        try:
            if (device not in paired_devices(runtime) or
                    book.current(identity(device.cert), refresh=True) is not selected[ident]):
                raise PermissionError()
            authorize_device(runtime, device, writable=mode.current() == 1,
                             seconds=(None,900,1800,3600)[term])
            # Keep a successful local edit selected. External edits must clear it.
            selected[ident] = book.current(identity(device.cert))
            info.config(text='已保存。设备下次打开文件传输会自动显示磁盘，已打开时点「刷新」即可。')
        except (ValueError, OSError, AttributeError, TypeError, KeyError, RecursionError):
            info.config(text='授权未保存。请检查配对身份和本机写入权限，再刷新设备。')
        render()

    def revoke(all_devices=False):
        ident = chosen()
        try:
            if all_devices:
                book.revoke()
                info.config(text='已收回全部磁盘授权。')
            elif ident and book.revoke_if_current(identity(devices[ident].cert), selected[ident]):
                info.config(text='已收回所选设备的磁盘授权。')
            else:
                info.config(text='权限已变化，请重新选择。')
        except (OSError, ValueError):
            info.config(text='未能保存收回操作。请重试。')
        render()

    def poll():
        render()
        window.after(1000, poll)

    def closed(event):
        if event.widget is window:
            book.reviewing.clear()

    listing.bind('<<TreeviewSelect>>', selection_changed)
    window.bind('<Escape>', lambda _: window.destroy())
    window.bind('<Destroy>', closed, add=True)
    # Block and release in-flight input before the controls become visible.
    book.reviewing.set()
    try:
        if runtime.office is not None:
            runtime.office.begin_file_review()
        refresh()
        window.grab_set()
        window.after(1000, poll)
    except Exception:
        window.destroy()
        raise
    return window
