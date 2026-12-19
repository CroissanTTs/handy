"""Opt-in test of the real Tk decision loop with disposable settings and no input.

Run with python -m tests.instance_prompt_smoke on Windows. No activation,
tray, desktop capture, profile read, service or remote connection is needed.
"""
from pathlib import Path
import tempfile
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch

from tests.host_home_smoke import invisible
from windows import instance, visuals
from windows.host_ui import VERSION


def verify(data, mode, scale, action):
    # Capture the callbacks bound by the real dialog. Do not generate OS keys
    # or give any window keyboard focus on a desktop running an active session.
    keys, results = {}, []

    class HiddenRoot(tk.Tk):
        def readprofile(self, *args):
            pass

        def __init__(self):
            super().__init__()
            invisible(self)
            self.tk.call('tk', 'scaling', scale / .75)
            self.tk.call('proc', '::tk::PlaceWindow', 'args', '')
            self.lift = self.deiconify = lambda: None

        def bind(self, sequence=None, func=None, add=None):
            if func and sequence in ('<Escape>', '<Return>'):
                keys[sequence] = func
            return super().bind(sequence, func, add)

    build = instance._switch_dialog

    def check(root, version, decide):
        assert root.state() == 'withdrawn'
        assert visuals.MODE == mode
        switch, keep = build(root, version, decide)
        root.wm_deiconify()
        root.update()
        assert root.attributes('-alpha') == 0 and root.winfo_rootx() >= 25000
        assert switch['text'] == '关闭旧版并打开新版' and str(switch['default']) == 'active'
        assert keep['text'] == '保留旧版'
        assert keep.winfo_x() + keep.winfo_width() < switch.winfo_x()
        for button in (keep, switch):
            assert button.winfo_reqwidth() <= button.winfo_width()
        handlers = {
            'keep': keep.invoke, 'switch': switch.invoke,
            'close': lambda: root.tk.call(root.protocol('WM_DELETE_WINDOW')),
            'escape': lambda: keys['<Escape>'](SimpleNamespace(widget=switch)),
            'default': lambda: keys['<Return>'](SimpleNamespace(widget=switch)),
            'tab-return': lambda: keys['<Return>'](SimpleNamespace(widget=keep)),
        }

        def choose():
            handlers[action]()
            root.after_cancel(timeout)
            results.append(action)

        root.after(5, choose)
        timeout = root.after(2000, root.quit)
        return switch, keep

    before = visuals.MODE
    (data / 'handy-ui.json').write_text('{"mode":"' + mode + '"}', encoding='utf-8')
    with patch.object(tk, 'Tk', HiddenRoot), patch.object(instance, '_switch_dialog', check):
        answer = instance.confirm_switch(data, VERSION)
    assert results == [action] and answer == (action in ('switch', 'default'))
    assert visuals.MODE == before
    assert tk._default_root is None


def main():
    with tempfile.TemporaryDirectory() as folder:
        for mode, scale in (('dark', 1.), ('light', 1.25), ('dark', 1.5)):
            for action in ('keep', 'switch', 'close', 'escape', 'default', 'tab-return'):
                verify(Path(folder), mode, scale, action)
    print('Validated 18 private startup decisions and cleanup')


if __name__ == '__main__':
    main()
