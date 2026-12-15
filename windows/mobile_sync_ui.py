"""Windows local settings. Labels and permission states only, no clipboard reads."""
import tkinter as tk
from tkinter import ttk

from windows.pc_ui import panel, line, TEXT, MINT, MUTED


def summary(gate, *, online=True):
    if gate and gate.pending_revoke():
        return '手机剪贴板 · 待收回', True
    ticket = gate.current() if gate and online else None
    if ticket and not ticket.denied.is_set():
        if ticket.allowed.is_set():
            return '手机剪贴板 · 同步中', True
        return '手机剪贴板 · 待允许', True
    granted = gate and (gate.granted() if online else gate.remembered())
    return ('手机剪贴板 · 已授权' if granted else '手机剪贴板'), False


def manage(root, runtime):
    window, body = panel(root, '手机剪贴板')
    window.transient(root)
    window.minsize(480, 400)
    window.geometry('760x530')
    gate = runtime.clipboard_grants
    receiver = target = None

    # Keep actions reachable while large type or a narrow window wraps the details.
    actions = tk.Frame(body, bg=body['bg'])
    actions.pack(side='bottom', fill='x', pady=(10, 0))
    scroll = ttk.Scrollbar(body, orient='vertical')
    scroll.pack(side='right', fill='y')
    canvas = tk.Canvas(body, bg=body['bg'], highlightthickness=0, width=1, height=1,
                       yscrollcommand=scroll.set)
    canvas.pack(fill='both', expand=True)
    scroll.configure(command=canvas.yview)
    content = tk.Frame(canvas, bg=body['bg'])
    page = canvas.create_window(0, 0, anchor='nw', window=content)
    content.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox(page)))
    window.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, 'units'))
    window.bind('<Prior>', lambda e: canvas.yview_scroll(-1, 'pages'))
    window.bind('<Next>', lambda e: canvas.yview_scroll(1, 'pages'))

    def paragraph(text, color=MUTED, size=11):
        item = line(content, text, size, color, wraplength=650)
        item.pack(fill='x', pady=4)
        return item

    def resized(event):
        canvas.itemconfigure(page, width=event.width)
        for item in content.winfo_children():
            item.configure(wraplength=max(1, event.width-8))

    canvas.bind('<Configure>', resized)
    paragraph('双向同步文字', TEXT, 20)
    current = paragraph('', MINT, 13)
    status = paragraph('', TEXT)
    notice = paragraph('', MINT)
    paragraph('在手机的远程桌面中开启「剪贴板」。请核对当前设备再允许。')
    paragraph('连接期间，新复制的文字（含部分格式）会替换另一端的系统剪贴板。'
              '口令等敏感内容也可能被复制，请只在可信设备之间启用。'
              '不传图片、文件或开启前的记录。')
    paragraph('「本次允许」到停止接收时失效。「允许并记住」保存一台配对手机的授权，下次连接可自动同步。')

    def refresh():
        nonlocal receiver, target
        new = runtime.clipboard_receiver
        pending = gate.current() if new is not None else None
        if receiver is not new or target is not pending:
            notice.config(text='')
            canvas.yview_moveto(0)
        receiver, target = new, pending
        online = receiver is not None
        live = bool(target and not target.denied.is_set())
        approved = live and target.allowed.is_set()
        retry = gate.pending_revoke()
        current.config(text=target.label if live else '暂无手机请求' if online else '接收端未运行')
        if retry:
            detail = '清除授权文件失败。请检查目录写入权限并在退出 Handy 前重试，否则下次启动可能恢复原授权。'
        elif live:
            detail = '本次连接正在同步' if approved else '等待你允许这台手机'
        elif gate.remembered():
            detail = '已记住一台手机，等待重新连接' if online else '已记住一台手机。接收端停止时也可收回授权。'
        elif not online:
            detail = '没有已保存的授权。启动接收端后可允许新手机。'
        else:
            detail = '已临时授权，等待重新连接' if gate.granted() else '未授权，不读取剪贴板内容'
        status.config(text=detail)
        can_allow = live and not approved and not retry
        once.config(state='normal' if can_allow else 'disabled',
                    style='Accent.TButton' if can_allow else 'TButton')
        remember.config(state='normal' if live and not retry and not gate.remembered(target) else 'disabled')
        deny.config(text='停止同步' if approved else '拒绝', state='normal' if live else 'disabled')
        clear.config(text='重试收回' if retry else '收回所有授权',
                     style='Accent.TButton' if retry else 'TButton',
                     state='normal' if retry or gate.granted() else 'disabled')

    def show(text):
        refresh()
        notice.config(text=text)
        canvas.yview_moveto(0)

    def decide(allow, save=False):
        if (receiver is None or receiver is not runtime.clipboard_receiver or not target
                or (allow and gate.pending_revoke())):
            show('连接已变化，请核对当前手机。')
            return
        try:
            if not gate.decide(target, allow=allow, remember=save):
                show('连接已变化，请核对当前手机。')
            else:
                show('已记住这台手机' if save else '已允许，停止接收后失效' if allow else '已停止同步')
        except OSError:
            show('无法更新授权文件，请检查目录写入权限。')

    def revoke():
        try:
            gate.revoke()
        except OSError:
            show('当前已停用，保存的授权尚未清除。')
            return
        show('已收回手机剪贴板权限')

    def button(text, command, accent=False):
        return ttk.Button(actions, text=text, command=command, width=0,
                          style='Accent.TButton' if accent else 'TButton')

    once = button('本次允许', lambda: decide(True), True)
    remember = button('允许并记住', lambda: decide(True, True))
    deny = button('拒绝', lambda: decide(False))
    clear = button('收回所有授权', revoke)
    done = button('完成', window.destroy)
    for i in range(6):
        actions.columnconfigure(i, weight=1, uniform='controls')

    def layout(width):
        rows = ((once, remember, deny), (clear, done)) if width >= 660 else (
            (once, remember), (deny, clear), (done,))
        for i, controls in enumerate(rows):
            span = 6 // len(controls)
            for j, control in enumerate(controls):
                control.grid(row=i, column=j*span, columnspan=span, sticky='ew', padx=3, pady=3)

    layout(712)
    actions.bind('<Configure>', lambda e: layout(e.width))

    def poll():
        refresh()
        window.after(600, poll)

    poll()
    return window
