"""Exercise full receiver startup without touching a desktop or real tray."""
from contextlib import contextmanager
import sys
from unittest.mock import Mock

import pytest

from windows import host, instance


@pytest.fixture
def launches(monkeypatch, tmp_path):
    # Keep host-path handling local to the platform running the test.
    from types import SimpleNamespace
    monkeypatch.setattr(instance, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(host, 'HostRuntime', Mock())
    monkeypatch.setattr(host, 'Companion', Mock())
    monkeypatch.setattr(host.tk, 'Tk', Mock())
    monkeypatch.setattr(host.messagebox, 'showerror', Mock())
    return []


@pytest.mark.parametrize('acquired', [False, True, 'timeout'])
def test_only_the_owner_starts_a_gui(launches, monkeypatch, tmp_path, acquired):
    exe = 'Handy.exe'
    monkeypatch.setattr(sys, 'argv', [exe])
    monkeypatch.setattr(sys, 'executable', str(tmp_path/exe))
    owner = Mock()
    @contextmanager
    def handover(product, data, version, *, legacy, include_pc, confirm):
        assert include_pc and callable(confirm)
        assert product == 'full' and data == tmp_path/'LANRemote' and version == host.VERSION and legacy
        host.HostRuntime.assert_not_called()
        host.tk.Tk.assert_not_called()
        launches.append('enter')
        if acquired == 'timeout':
            raise OSError('请先退出旧版')
        try:
            yield owner if acquired else None
        finally:
            launches.append('exit')
    monkeypatch.setattr(instance, 'handover', handover)
    root = host.tk.Tk.return_value
    root.mainloop.side_effect = lambda: launches.append('loop')
    host.main()
    if acquired is True:
        assert launches == ['enter', 'loop', 'exit']
        app = host.Companion.return_value
        window, retire, restore = owner.watch.call_args.args
        assert window is root
        app.closing = app.closed = False
        assert restore()
        assert retire() is False
        app.close.assert_called_once_with()
        app.closing = True
        assert not restore()
        assert retire() is False
        app.close.assert_called_once_with()
        root.deiconify.assert_called()
        root.lift.assert_called()
    else:
        assert launches == (['enter', 'exit'] if not acquired else ['enter'])
        host.tk.Tk.assert_not_called()
        host.HostRuntime.assert_not_called()
        if acquired == 'timeout':
            host.messagebox.showerror.assert_called_once()


def test_private_data_dir_disables_legacy_and_smoke_never_retires(launches, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['Handy.exe', '--data-dir', str(tmp_path/'isolated')])
    @contextmanager
    def custom(edition, data, version, *, legacy, include_pc, confirm):
        assert not include_pc and callable(confirm)
        launches.append(data)
        assert not legacy
        yield None
    monkeypatch.setattr(instance, 'handover', custom)
    host.main()
    assert launches == [tmp_path/'isolated']
    monkeypatch.setattr(sys, 'argv', ['Handy.exe', '--headless-smoke'])
    host.HostRuntime.return_value.pending.return_value = []
    host.main()
    host.HostRuntime.return_value.stop.assert_called_once()
    assert launches == [tmp_path/'isolated']
