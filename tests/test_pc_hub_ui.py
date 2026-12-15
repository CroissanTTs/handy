"""Peer picker presentation tests. No native UI, peer discovery or account data."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import host_ui, pc_ui


def test_peer_windows_share_receiver_palette():
    assert (pc_ui.BG, pc_ui.CARD, pc_ui.TEXT, pc_ui.MINT) == (
        host_ui.INK, host_ui.PANEL, host_ui.WHITE, host_ui.MINT)


@pytest.mark.parametrize("scale", [1., 1.25, 1.5])
@pytest.mark.parametrize("screen", [(800, 650), (1280, 720), (1536, 864), (1920, 1080)])
def test_client_and_transfer_windows_fit_small_screens(scale, screen):
    bounds = pc_ui.dialog_geometry(*screen, scale)
    files = pc_ui.dialog_geometry(*screen, scale, files=True)
    for width, height, min_width, min_height in (bounds, files):
        assert 720 <= min_width <= width <= screen[0] - 24
        assert 470 <= min_height <= height <= screen[1] - 88
    assert files[0] >= bounds[0] and files[1] >= bounds[1]


def test_hub_rows_and_empty_state_preserve_target_and_platform(monkeypatch):
    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.nearby = []
    hub.book = object()
    hub.job = None
    hub.heading, hub.tile_button, hub.devices, hub.empty_hint = Mock(), Mock(), Mock(), Mock()
    hub.address, hub.connect_button, hub.cancel_button = Mock(), Mock(), Mock()
    hub.address.get.return_value = '192.0.2.35'
    hub.devices.get_children.return_value = ()
    saved = {}
    monkeypatch.setattr(pc_ui.pc_pairing, 'read_map', lambda _: saved)
    hub.refresh()
    assert hub.empty_hint.place.called
    hub.tile_button.state.assert_called_once_with(['disabled'])
    hub.address.set.assert_not_called()

    def desktop(platform, control):
        return SimpleNamespace(interactive=control,
                               desktop=SimpleNamespace(receiver=SimpleNamespace(platform=platform)))
    hub.viewers.update({'192.0.2.35': desktop('windows', True), '192.0.2.11': desktop('macos', False)})
    hub.nearby = ['192.0.2.11', '192.0.2.17']
    saved['192.0.2.17'] = {}
    hub.refresh()
    hub.empty_hint.place_forget.assert_called()
    hub.tile_button.state.assert_called_with(['!disabled'])
    hub.connect_button.configure.assert_called_with(text='切换到桌面')
    hub.address.set.assert_not_called()
    assert [args.kwargs['values'] for args in hub.devices.insert.call_args_list] == [
        ('192.0.2.35', '已连接 · Windows', '—'),
        ('192.0.2.11', '仅查看 · Mac', '已发现'),
        ('192.0.2.17', '已保存', '已发现')]
    assert not hub.job


def test_keyboard_opens_only_the_explicitly_selected_row():
    hub = pc_ui.Hub.__new__(pc_ui.Hub)
    hub.devices, hub.address, hub.start = Mock(), Mock(), Mock()
    hub.devices.selection.return_value = ('desk',)
    hub.devices.set.return_value = '192.0.2.17'
    hub.address.get.return_value = '192.0.2.17'
    hub._clear_stale_row()
    hub.devices.selection_remove.assert_not_called()
    assert hub._open_selected(None) == 'break'
    hub.start.assert_called_once_with('desktop')
    hub.start.reset_mock()
    hub.address.get.return_value = '192.0.2.18'
    hub._clear_stale_row()
    hub.devices.selection_remove.assert_called_once_with('desk')
    hub._open_selected(None)
    hub.devices.selection.return_value = ()
    hub._open_selected(None)
    hub.start.assert_not_called()
    hub.address.set.assert_not_called()
    hub.closed = True
    hub.devices.selection.side_effect = AssertionError('destroyed tree')
    hub._clear_stale_row()
    hub._open_selected(None)


@pytest.mark.parametrize('scale', [1., 1.125, 1.25, 1.5])
def test_session_pointer_keeps_tip_and_contrasts_both_desktops(scale):
    from windows.pc_viewer import pointer_image
    image, origin = pointer_image(scale)
    assert image.mode == 'RGBA'
    assert image.getpixel((origin, origin))[3] >= 224
    assert image.getpixel((0, 0))[3] <= 5
    assert image.getpixel((image.width-1, image.height-1))[3] <= 5
    rect = image.getchannel('A').point(lambda a: 255 if a>150 else 0).getbbox()
    assert rect[0] > 0 and rect[1] > 0 and rect[2] < image.width and rect[3] < image.height
    pixels = [image.getpixel((x, y)) for y in range(image.height) for x in range(image.width)]
    assert sum(a > 220 and r > 240 for r, g, b, a in pixels) >= 100 * scale ** 2
    assert sum(a > 220 and r < 50 for r, g, b, a in pixels) >= 30 * scale ** 2
    assert any(0 < a < 220 for r, g, b, a in pixels)
