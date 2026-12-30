"""Windows-only sign-in controls and the local confirmation for a single restart."""
import ctypes as c
import time
import tkinter as tk
import weakref

from windows import pc_keymap, pc_notice_ui as notices


def restrict_native(native):
    """Keep file drops and local IME composition off this sign-in window's own HWNDs."""
    native.shortcut_gate = None  # Use only focused window messages, never the shell shortcut hook.
    if not native.handles:
        return
    if native.root in native.handles:
        native.shell.DragAcceptFiles(native.root, False)
    try:
        associate = c.WinDLL('imm32').ImmAssociateContext
        associate.argtypes, associate.restype = [c.c_void_p, c.c_void_p], c.c_void_p
        for hwnd in native.handles:
            associate(hwnd, None)
    except (AttributeError, OSError):
        pass  # No composition reader or text event handler is installed for this window.


def paste_shortcut(controls, vk, params):
    """Suppress physical paste/history gestures without consulting either clipboard."""
    key = pc_keymap.canonical(controls.wire_code(vk, params))
    if key not in (pc_keymap.canonical(86), pc_keymap.canonical(45)):
        return False
    held = {pc_keymap.canonical(code) for code in controls.keys}
    if not held.isdisjoint((pc_keymap.LEFT_ALT, pc_keymap.RIGHT_ALT)):
        return False  # Keep AltGr combinations available for ordinary typing.
    if key == pc_keymap.canonical(45):
        return not held.isdisjoint((pc_keymap.LEFT_SHIFT, pc_keymap.RIGHT_SHIFT))
    return not held.isdisjoint(pc_keymap.CONTROL + pc_keymap.SYSTEM)


def _focused(dialog):
    try:
        field = dialog.focus_get()
        return (field is not None and field.winfo_toplevel() is dialog
                and dialog.winfo_viewable() and dialog.grab_current() is dialog)
    except (tk.TclError, KeyError):
        return False


def add_restart(viewer, menu):
    if not viewer.desktop.receiver.supports('restart-v1') or viewer._restart_prompt is not None:
        return
    offer = _Restart(viewer)
    if offer.current():
        menu.add_separator()
        menu.add_command(label='重启 Windows…', command=offer.show)


class _Restart:
    """Bind a menu entry to one viewer and one acknowledged presentation generation."""
    def __init__(self, viewer):
        self.viewer = weakref.ref(viewer)
        self.job, self.peer = viewer.job, viewer.job.peer
        self.desktop, self.receiver = viewer.desktop, viewer.desktop.receiver
        self.binding = viewer._binding
        self.generation, self.epoch = self.desktop.input_generation, viewer._epoch
        self.expires = time.monotonic() + 60
        self.dialog = self.timer = None
        self.used = False

    def current(self):
        # The TLS queue also checks this predicate. Never call Tk from here.
        view = self.viewer()
        return (view is not None and view.foreground and not view._minimized and view.current()
                and view.job is self.job and self.job.peer is self.peer and self.desktop.peer is self.peer
                and view.desktop is self.desktop and self.desktop.receiver is self.receiver
                and view._epoch == self.epoch and view.frame is not None and not view.frame_wait
                and not view.resume_wait and view._recovery is None and view.clip_job is None
                and view.interactive and view.config.get('input', True) is True
                and view.config.get('role') == 'display' and view.config.get('display') is True
                and self.desktop.can_restart(self.generation) and self.binding is not None
                and view._binding is self.binding and view.address == self.binding.address
                and self.binding.matches(self.peer, self.receiver) and time.monotonic() < self.expires)

    def show(self):
        if self.used:
            return
        self.used = True
        view = self.viewer()
        if view is not None and not view.closed:
            # A native menu can still own the grab while invoking its command.
            view.window.after_idle(self._open)

    def _open(self):
        view = self.viewer()
        if not self.current() or view._restart_prompt is not None or not notices.foreground(view.window):
            return
        view.lost_focus()
        target = notices.target_label(view.address, view.display_name)
        detail = (f'{target}（{view.address}）上未保存的内容可能丢失。\n\n'
                  '远端会显示 30 秒倒计时，可点击「取消重启」。取消后如需再试，请先重新连接。'
                  '重启会断开连接。电脑上线后，请重新连接 Handy，在 Windows 登录界面自行登录。')
        self.dialog = dialog = notices.Notice(view.window, view.toolbar.theme, '重启远端 Windows？',
                                              detail, self.cancel, '确认重启', self.confirm)
        view._restart_prompt = self
        dialog.back.configure(text='取消')
        dialog.bind('<FocusOut>', self.focus_out, add='+')
        self.timer = dialog.after(max(1, int((self.expires - time.monotonic()) * 1000)), self.cancel)

    def focus_out(self, _):
        # Moving between controls inside the sheet is still the same local confirmation.
        if self.dialog is not None and not _focused(self.dialog):
            self.cancel()

    def cancel(self):
        dialog, self.dialog = self.dialog, None
        view = self.viewer()
        if view is not None and view._restart_prompt is self:
            view._restart_prompt = None
        if dialog is not None:
            if self.timer is not None:
                dialog.after_cancel(self.timer)
            dialog.destroy()

    def confirm(self):
        view = self.viewer()
        if not self.dialog or view is None or view._restart_prompt is not self:
            return
        accepted = _focused(self.dialog) and self.current()
        self.cancel()
        if not accepted:
            return
        view._restart_pending = token = object()

        def still_current():
            owner = self.viewer()
            return self.current() and owner is not None and owner._restart_pending is token

        if self.desktop.request_restart(self.generation, still_current):
            view.note.set('请查看远端重启倒计时  ·  可在画面中点击「取消」')
        else:
            view._restart_pending = None
            view.note.set('连接状态已变化或输入通道忙，未请求重启')
