"""Hidden, synthetic smoke test for the real ttk settings. Does not launch the host."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import tempfile
import tkinter as tk
from tkinter import ttk

from windows import host_ui, unattended_ui as ui, visuals


def children(widget):
    for node in widget.winfo_children():
        yield node
        yield from children(node)


def check(root, folder, scale):
    theme = host_ui.Theme(root, scale)
    office = SimpleNamespace(listening=True, desktop_in_use=True)
    runtime = SimpleNamespace(office=office, data=Path(folder), temporary=None)
    app = SimpleNamespace(root=root, home=SimpleNamespace(theme=theme), runtime=runtime,
                          working=False, closing=False, closed=False, _local_dialog=Mock())
    owner = Mock(data=runtime.data)
    owner.active.return_value = owner.refresh.return_value = False
    owner.login.snapshot.return_value = (0, None)
    owner.network.paused.return_value = False
    cfg = owner.record.return_value = SimpleNamespace(version=ui.system.INSTALL)
    c = ui.Controller(app, enrollment=owner, execute=lambda: 1/0)
    c.open()
    panel = c.summary
    root.update_idletasks()
    assert panel.grab_current() is None and not app._local_dialog.called
    assert not panel.winfo_viewable()
    buttons = [n for n in children(panel) if isinstance(n, ttk.Button)]
    assert '尚未启用' in str(c.summary_state.cget('text'))
    assert len(buttons) == 1 and str(buttons[0].cget('text')) == '关闭'
    assert panel.winfo_reqwidth() <= 580*scale and panel.winfo_reqheight() <= 410*scale
    c.ready = owner.active.return_value = True
    with patch.object(panel, 'deiconify'):
        c.open()
    assert c.summary is panel and str(c.summary_state.cget('text')) == '已启用'
    buttons[0].invoke()
    assert not panel.winfo_exists() and not c.summary and not app._local_dialog.called
    assert not any(e[0] in ('enable', 'disable', 'refresh') for e in owner.mock_calls)
    office.desktop_in_use = c.ready = owner.active.return_value = False
    owner.record.return_value = None
    owner.check.side_effect = ui.setup.SetupError('未安装')
    with patch.object(ui.setup, 'provider_present', return_value=False):
        dlg = ui.Settings(c)
        dlg.top.withdraw()
        root.update_idletasks()
        assert not dlg.setup.winfo_manager()
        owner.record.return_value = cfg
        owner.check.side_effect = None
        dlg.inspect()
        assert dlg.setup.winfo_manager() and '尚未启用' in str(dlg.scope.cget('text'))
        assert str(dlg.switch.cget('text')) == '启用无人值守'
        assert not owner.enable.called and not owner.disable.called
        assert not dlg.top.winfo_viewable()
        print(visuals.MODE, scale, 'owner and remote status OK')
        dlg.close()
    c.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        for mode in ('dark', 'light'):
            for scale in (1., 1.5, 2.):
                visuals.set_mode(mode)
                root = tk.Tk()
                root.withdraw()
                try:
                    check(root, folder, scale)
                finally:
                    root.destroy()


if __name__ == '__main__':
    main()
