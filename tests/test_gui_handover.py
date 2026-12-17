"""Exercise both production startup paths without touching a desktop or real tray."""
from contextlib import contextmanager
import sys
from unittest.mock import Mock

import pytest

from windows import host, instance, pc_share


@pytest.fixture
def launches(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(host, 'HostRuntime', Mock())
    monkeypatch.setattr(host, 'Companion', Mock())
    monkeypatch.setattr(pc_share, 'Share', Mock())
    monkeypatch.setattr(host.tk, 'Tk', Mock())
    monkeypatch.setattr(host.messagebox, 'showerror', Mock())
    return []


@pytest.mark.parametrize('module,edition,exe', [
    (host, 'full', 'LANRemote.exe'), (pc_share, 'pc', 'HandyPC.exe')])
@pytest.mark.parametrize('acquired', [False, True, 'timeout'])
def test_only_the_owner_starts_a_gui(launches, monkeypatch, tmp_path, module, edition, exe, acquired):
    monkeypatch.setattr(sys, 'argv', [exe])
    monkeypatch.setattr(sys, 'executable', str(tmp_path/exe))
    owner = Mock()
    @contextmanager
    def handover(product, data, version, *, legacy):
        assert product == edition and data == tmp_path/'LANRemote' and version == host.VERSION and legacy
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
    module.main()
    if acquired is True:
        assert launches == ['enter', 'loop', 'exit']
        app = (host.Companion if module is host else pc_share.Share).return_value
        assert owner.watch.call_args.args[:2] == (root, app.close)
        app.closing = False
        owner.watch.call_args.args[2]()
        root.deiconify.assert_called()
        root.lift.assert_called()
    else:
        assert launches == (['enter', 'exit'] if not acquired else ['enter'])
        host.tk.Tk.assert_not_called()
        host.HostRuntime.assert_not_called()
        if acquired == 'timeout':
            host.messagebox.showerror.assert_called_once()


def test_private_data_dir_disables_legacy_and_smoke_never_retires(launches, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['LANRemote.exe', '--data-dir', str(tmp_path/'isolated')])
    @contextmanager
    def custom(edition, data, version, *, legacy):
        launches.append(data)
        assert not legacy
        yield None
    monkeypatch.setattr(instance, 'handover', custom)
    host.main()
    assert launches == [tmp_path/'isolated']
    monkeypatch.setattr(sys, 'argv', ['LANRemote.exe', '--headless-smoke'])
    host.HostRuntime.return_value.pending.return_value = []
    host.main()
    host.HostRuntime.return_value.stop.assert_called_once()
    assert launches == [tmp_path/'isolated']
