"""Isolated file-window and recipe regressions. No Tk, network, or device I/O."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from windows import file_transfer, pc_client, pc_combo, pc_pairing, pc_ui
from windows.pc_actions import Actions


@pytest.mark.parametrize('legacy', [False, True])
def test_duplicate_transfer_retains_page_and_pin_without_sharing_jobs(tmp_path, monkeypatch, legacy):
    for name in ('tk', 'ttk', 'WindowMessages', 'line', 'row', 'table'):
        monkeypatch.setattr(pc_ui, name, MagicMock())
    panel = Mock(side_effect=lambda *args: (MagicMock(), MagicMock()))
    monkeypatch.setattr(pc_ui, 'panel', panel)
    monkeypatch.setattr(pc_ui, 'button', lambda parent, label, invoke, *a, **kw: Mock(invoke=invoke))
    hub = SimpleNamespace(data=tmp_path, window=Mock(), transfers={}, device_label=lambda address: '资料电脑')
    location = None if legacy else pc_client.Location('V', ('资料',))
    roots = () if legacy else (pc_client.FileRoot('V', '模拟卷', False),)
    first = pc_client.FilePage(location, roots, [('first', 1)], True, legacy)
    win = pc_ui.Transfers(hub, '192.0.2.1', first, expected_pin='a'*64)
    hub.transfers[win.address] = win
    step = file_transfer.PAGE_SIZE
    win.offset = step
    second = [('second', 2)]
    win.display((second, True) if legacy else pc_client.FilePage(location, roots, second, True, False))
    win.job = Mock()
    win.duplicate()
    clone, = (item for item in hub.transfers.values() if item is not win)
    assert [call.args[1] for call in panel.call_args_list] == ['文件传输  ·  资料电脑'] * 2
    assert clone.page.rows == second and clone.offset == step
    assert clone.location == location and clone.writable == legacy
    assert clone.expected_pin == win.expected_pin and clone.address == win.address
    assert clone.job is None and win.job is not None and win.drops is not clone.drops
    clone.prev.state.assert_called_with(['!disabled'])
    clone.refresh = Mock()
    clone.prev.invoke()
    clone.refresh.assert_called_once_with(0)
    clone.next.invoke()
    clone.refresh.assert_called_with(step*2)
    clone.close()
    assert hub.transfers == {win.address: win}
    win.job.peer.cancel.assert_not_called()


def test_favorites_preserve_control_and_mapped_command_with_target_preflight(tmp_path):
    source = '文字 before\n按键 CTRL+CONTROL+S'
    tools = Actions.__new__(Actions)
    tools.viewer = SimpleNamespace(desktop=SimpleNamespace(receiver=SimpleNamespace(platform='macos')))
    tools.shortcut = Mock()
    tools.shortcut.get.return_value = True
    tools.title = Mock()
    tools.title.get.return_value = '组合'
    tools.source = Mock()
    tools.source.get.return_value = source
    tools.favorites = pc_combo.Favorites(tmp_path)
    tools.presets = tools.favorites.read()
    tools.list_presets = Mock()
    tools.note = Mock()
    tools.player = Mock()
    tools.ready = lambda: True
    tools.save()
    saved = tools.favorites.read()
    assert saved['组合'] == source
    tools.play()
    tools.player.play.assert_called_once()
    steps = tools.player.play.call_args.args[0]
    assert [e['code'] for e in steps[-1].events] == [91, 17, 83, 83, 17, 91]
    tools.player.play.reset_mock()
    for platform, shortcut in [('windows', False), ('macos', False)]:
        tools.viewer.desktop.receiver.platform = platform
        tools.shortcut.get.return_value = shortcut
        tools.play()
        tools.player.play.assert_not_called()
        assert '重复' in tools.note.set.call_args.args[0]
    assert tools.favorites.read() == saved


@pytest.mark.parametrize('invalid', ['key CTRL+CTRL+S', 'key CTRL+CONTROL+S\nkey INSERT',
                                     'key CTRL+CONTROL+S\nkey CTRL+CMD+X'])
def test_no_favorite_may_mix_incompatible_mappings(tmp_path, invalid):
    favorites = pc_combo.Favorites(tmp_path)
    previous = favorites.read()
    with pytest.raises(ValueError):
        favorites.change(previous, '冲突', invalid)
    assert favorites.read() == previous


def test_forget_waits_for_last_file_window_of_that_device_only(tmp_path, monkeypatch):
    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.window, hub.note, hub.address = Mock(), Mock(), Mock()
    hub.job, hub.viewers, hub.retries = None, {}, {}
    hub.refresh, hub._clear_offer, hub.picture_settings = Mock(), Mock(), {}
    original, other = '192.0.2.1', '192.0.2.2'
    # The original address-keyed window is closed. The remaining copy has its own registry key.
    clone = SimpleNamespace(address=original, closed=False, job=Mock())
    hub.transfers = {object(): clone}
    hub.book = tmp_path/'pc-peers.json'
    records = {original: 'a'*64, other: 'b'*64}
    pc_pairing.write_map(hub.book, records)
    prompt = Mock(return_value=True)
    monkeypatch.setattr(pc_ui.messagebox, 'askyesno', prompt)
    hub.address.get.return_value = original
    hub.forget()
    prompt.assert_not_called()
    assert pc_pairing.read_map(hub.book) == records
    hub.address.get.return_value = other
    hub.forget()
    prompt.assert_called_once()
    assert pc_pairing.read_map(hub.book) == {original: records[original]}
    clone.job.peer.cancel.assert_not_called()
