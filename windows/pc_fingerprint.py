"""Local, read-only certificate comparison. No persistence or trust decisions."""
import re
import tkinter as tk
from tkinter import ttk
from windows import visuals as v


def groups(value):
    if type(value) is not str or not re.fullmatch('[0-9a-fA-F]{64}', value):
        raise ValueError('无效的 SHA-256 指纹')
    raw = bytes.fromhex(value)
    return '\n'.join(raw[i:i+16].hex(':').upper() for i in (0,16))


def show(parent, current, previous=None):
    rows = [('本次收到的证书' if previous else '这台电脑正在使用的证书', groups(current))]
    if previous:
        rows.append(('上次保存的证书', groups(previous)))
    box = tk.Toplevel(parent, bg=v.BASE, padx=22, pady=18)
    box.title('核对证书指纹')
    box.transient(parent)
    box.resizable(False, False)

    def line(text, size, color=v.INK, face='Microsoft YaHei UI'):
        tk.Label(box, text=text, fg=color, bg=v.BASE, anchor='w', justify='left',
                 font=(face, -size)).pack(fill='x', pady=5)

    line('证书指纹  /  SHA-256', 19)
    for name, value in rows:
        line(name, 14, v.TEXT)
        line(value, 18, v.ACCENT, 'Consolas')
    line('请当面核对两行共 32 组字符。不同或来源不明时，请停止连接。', 14, v.RED)
    line('这里只用于核对，不会保存、更改或移除任何配对。', 13, v.MUTED)
    ttk.Button(box, text='关闭', command=box.destroy).pack(anchor='e', pady=(8,0))
    box.bind('<Escape>', lambda _: box.destroy())
    return box
