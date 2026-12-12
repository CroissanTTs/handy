"""Opt-in desktop test: real Tk/tray, dummy receiver; never starts Sunshine/GPU."""

import pathlib
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from windows.host import Companion


class DummyRuntime:
    def __init__(self, data):
        self.data, self.client, self.stops = pathlib.Path(data), None, 0
        self.connection_timeout_ms = 10000
    def reserve_start(self): return 1
    def start(self, token): self.client = object()
    def request_stop(self): pass
    def stop(self): self.stops += 1; self.client = None
    def approval_requests(self): return []


with tempfile.TemporaryDirectory(prefix='lanremote-ui-') as data:
    runtime = DummyRuntime(data)
    root = tk.Tk()
    root.withdraw()
    app = Companion(root, runtime)
    errors = []
    deadline = time.monotonic() + 8

    def verify():
        if not app.tray.is_ready() and time.monotonic() < deadline:
            root.after(100, verify)
            return
        try:
            assert app.tray.is_ready(), 'Tray did not start'
            root.tk.call(root.protocol('WM_DELETE_WINDOW'))
            assert root.state() == 'withdrawn' and runtime.stops == 0
            app.update_requests([{'id': 'a'*32, 'name': 'Test Android',
                                  'address': '127.0.0.1', 'expires': time.time() + 120}])
            assert app.approval_window.winfo_exists() and app.approval_prompt
            app.tray_actions.put('exit')
        except Exception as error:
            errors.append(repr(error))
            app.close()

    def timeout():
        errors.append('Tray exit did not complete')
        app.close()

    root.after(700, verify)
    root.after(10000, timeout)
    root.mainloop()
    assert not errors, errors
    assert runtime.stops == 1 and app.closed and not app.tray.is_ready()
    assert app.approval_window is None
    print('Native Tk/tray exit works with an open approval prompt; dummy runtime, no Sunshine/GPU')
