"""HandyPC outgoing workspace. This window never starts a listener or discovers on open."""

import tkinter as tk

from windows import visuals as v
from windows.devices_ui import Devices
from windows.files_ui import FilesPage
from windows.host_ui import ReceiverWindow, native_bar
from windows.workspace_pages import ActionsPage


class PickerDevices(Devices):
    def close(self):
        if not self.closed:
            super().close()
            self.window.destroy()

    def viewer_closed(self, viewer, reason, plan=None):
        super().viewer_closed(viewer, reason, plan)
        if not self.closed and not self.viewers and self.window.state() == 'withdrawn':
            self.show()


class Picker(ReceiverWindow):
    def __init__(self, app, addresses):
        self.app = app
        self.prefs, self.theme = app.home.prefs, app.home.theme
        t, u = self.theme, self.theme.u
        root = self.root = tk.Toplevel(app.root, bg=v.BASE)
        root.title('Handy PC  ·  连接电脑')
        native_bar(root)
        root.geometry(
            f'{min(u(1040), root.winfo_screenwidth()-24)}x{min(u(784), root.winfo_screenheight()-88)}'
        )
        root.minsize(736, 510)
        self.current = ''
        self.compact = False
        self.wheel = 0
        head = tk.Frame(root, bg=v.RAIL, padx=u(14), pady=u(8))
        head.pack(fill='x')
        tk.Frame(root, bg=v.LINE, height=1).pack(fill='x')
        self._viewport()
        self.buttons, self.pages, self.headings = {}, {}, []
        for key, title, icon in (
            ('devices', '我的电脑', 'monitor'),
            ('files', '文件传输', 'folder'),
            ('combos', '快捷操作', 'command'),
        ):
            self.pages[key] = tk.Frame(self.content, bg=v.BASE, padx=u(28), pady=u(18))
            btn = t.button(head, title, lambda k=key: self.select_page(k), 'Tab.TButton', icon)
            btn.pack(side='left', padx=u(4))
            self.buttons[key] = btn
        self.files = FilesPage(self, self.pages['files'])
        self.combos = ActionsPage(self, self.pages['combos'])
        self.hub = PickerDevices(self, self.pages['devices'], addresses, autoscan=False)
        root.protocol('WM_DELETE_WINDOW', self.dismiss)
        self.select_page('devices')

    def _density(self, compact):
        self.compact = compact
        for page in self.pages.values():
            page.config(padx=14 if compact else self.theme.u(28), pady=10 if compact else self.theme.u(18))

    def _heading(self, page, title):
        t = self.theme
        heading = tk.Frame(page, bg=v.BASE)
        heading.pack(fill='x', pady=(0, t.u(15)))
        t.label(heading, title, 22, v.INK, v.BASE, True).pack(side='left')
        return heading

    def update_target(self, ip, name, model):
        self.files.target(ip, name, model)

    def select_page(self, key):
        if self.current == 'files' and key != 'files':
            self.files.detach()
        for tab, button in self.buttons.items():
            button.config(style='Selected.TButton' if key == tab else 'Tab.TButton')
            if tab != key:
                self.pages[tab].grid_remove()
        self.pages[key].grid(row=0, column=0, sticky='nsew')
        self.current = key
        {'files': self.files, 'devices': self.hub, 'combos': self.combos}[key].refresh()
        self.canvas.yview_moveto(0)
        self.canvas.after_idle(self._resize)

    def dismiss(self):
        if not self.hub.viewers and not self.hub.retries and self.hub.transfers:
            # Embedded browsers must stay reachable. Closing this picker also
            # closes their independent connections and any duplicate windows.
            from tkinter import messagebox

            if not messagebox.askyesno(
                '关闭连接电脑', '同时关闭文件窗口并停止尚未完成的传输？', parent=self.root, default='no'
            ):
                return
            self.hub.close()
        else:
            self.hub.dismiss()
