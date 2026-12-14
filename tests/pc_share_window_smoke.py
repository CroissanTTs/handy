"""Explicit hidden controls only. No actual connection, firewall, input or host data."""
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from tests.pc_window_smoke import Hidden
from windows import pc_pairing, pc_share


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def main():
    errors = []
    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda _, e, __: errors.append(e)
    with tempfile.TemporaryDirectory() as folder, patch.object(tk, 'Toplevel', Hidden), patch.object(Hidden, 'grab_set'):
        data = Path(folder)
        app = pc_share.Share(root, data, data)
        assert not app.selected and app.scope == pc_pairing.Access()
        assert not app.opt.get() and app.server is app.rule is None
        assert app.compare_btn['state'] == 'disabled'
        app.options()
        assert '仅显示' in app.head['text']
        key = 'a'*64
        pc_pairing.write_map(data/'pc-authorized.json', {key: {'name':'演示设备'}})
        app.options()
        popup, = list(widgets(root, Hidden))
        choice, = list(widgets(popup, ttk.Combobox))
        _, control, files, both = list(widgets(popup, tk.Radiobutton))
        confirm, _, _ = list(widgets(popup, ttk.Button))
        assert choice.current() == -1
        confirm.invoke()
        assert not app.selected
        choice.current(0)
        both.invoke()
        control.invoke()
        confirm.invoke()
        assert app.selected == key and app.scope == pc_pairing.Access(control=True)
        app.stop()
        assert not app.selected and app.scope == pc_pairing.Access()
        app.addresses[0].set('100.64.0.1')
        app.addresses[1].set('100.64.0.2')
        app.connect()
        assert app.hub.address.get() == '100.64.0.2' and not app.hub.job and not app.hub.searching
        # No actual listener creation even if the receiver button is pressed.
        with patch.object(pc_share.ViewReceiver, 'start') as start:
            app.start()
            start.assert_not_called()
        app.hub.close()
        with patch.object(pc_share.ViewReceiver, 'start'), patch.object(pc_share.ViewReceiver, 'stop'):
            app.start()
            app.server._host_hash = '0'*64
            app.compare()
            assert '00:00:00' in ''.join(l['text'] for l in widgets(root, tk.Label))
            app.stop()
        root.update_idletasks()
        assert not app.selected and not app.opt.get() and not errors, errors
        assert not app.server and not app.rule
        root.destroy()
    print('Hidden PC receiver, session scope reset, local certificate and offline picker OK')


if __name__ == '__main__':
    main()
