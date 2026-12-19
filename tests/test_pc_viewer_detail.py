"""Receiver-only local detail enhancement. No connection, user desktop or input."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops
import pytest

from tests.pc_viewer_detail_probe import BOUNDS, SOURCE, edge_rms, scene, step_chart
from tests.test_pc_multi_windows import pair_of_windows, Value
from windows import pc_desktop
from windows.pc_controls import fit, map_point
from windows.pc_desktop import Decoder, update_box
from windows.office_delta import TileEncoder


@pytest.mark.parametrize('bounds', BOUNDS[:2])
def test_scaled_text_improves_edge_contrast_without_step_overshoot(bounds):
    image = scene()
    before = image.tobytes()
    size = fit(SOURCE, bounds)[2:]
    original = pc_desktop.scale_canvas(image, size, False)
    detailed = pc_desktop.scale_canvas(image, size, True)
    assert original.tobytes() == image.resize(size, Image.Resampling.BILINEAR).tobytes()
    assert edge_rms(detailed) > edge_rms(original) * 1.12
    assert detailed.size == original.size == size
    assert detailed.tobytes() == image.resize(size, Image.Resampling.HAMMING).tobytes()
    assert pc_desktop.scale_canvas(step_chart(), size, True).getextrema()[0] == (64, 192)
    assert image.tobytes() == before


def test_one_to_one_bypasses_all_filters_and_upscaling_is_unchanged():
    image = Image.new('RGB', SOURCE, 'navy')
    assert fit(SOURCE, (1920, 1080)) == (129, 0, *SOURCE)
    with patch.object(image, 'resize', side_effect=AssertionError('resampling original pixels')):
        for enabled in (True, False):
            assert pc_desktop.scale_canvas(image, SOURCE, enabled) is image
    image = image.crop((0, 0, 8, 12))
    image.putpixel((3, 4), (123, 145, 167))
    enlarged = pc_desktop.scale_canvas(image, (32, 48), True)
    assert enlarged.tobytes() == image.resize((32, 48), Image.Resampling.BILINEAR).tobytes()


@pytest.mark.parametrize('size', [(442, 252), (333, 178), (87, 44)])
def test_enhanced_delta_damage_exactly_matches_a_full_resample(size):
    tiles, decoder = TileEncoder(), Decoder()
    image = Image.new('RGB', (513, 287), 'navy')
    first, = tiles.encode(image)
    previous = decoder.decode(b'F', first)[1]
    display = decoder.preview(size, text_detail=True)
    for x, y in ((0, 0), (64, 1), (188, 256), (512, 286)):
        image.paste('orange', (x, y, min(513, x+14), min(287, y+7)))
        raw, = tiles.encode(image)
        current = decoder.decode(b'F', raw)[1]
        full = decoder.preview(size, text_detail=True)
        box = update_box(current, previous, size)
        assert box is not None
        display.paste(full.crop(box), box)
        expected = current.resize(size, Image.Resampling.HAMMING)
        assert not ImageChops.difference(display, expected).getbbox()
        previous = current


def test_toggle_repaints_same_pixels_without_any_control_or_new_ack(tmp_path):
    _, viewer, _ = pair_of_windows(tmp_path)
    desk = viewer.desktop
    before = dict(viewer.config)
    source = scene()
    bounds = BOUNDS[1]
    viewer.bounds = lambda: bounds
    viewer.frame = (8, source, (0, 0, False))
    viewer.rendered, viewer.render_bounds = source, bounds
    viewer.background, viewer.photo = 1, None
    viewer.cursor = Mock()
    viewer.text_detail = Value(True)
    desk.preview = (source, Image.new('RGB', fit(SOURCE, bounds)[2:], 'black'))
    output = []
    with patch('windows.pc_viewer.ImageTk.PhotoImage', side_effect=lambda img, **kw: output.append(img)):
        for enabled in (True, False):
            viewer.text_detail.set(enabled)
            viewer.change_detail()
            assert desk.text_detail is enabled
            assert output[-1].tobytes() == pc_desktop.scale_canvas(source, fit(SOURCE, bounds)[2:], enabled).tobytes()
            assert viewer.paint_ack is None and not desk._take_commands()
            assert viewer.config == before and desk.input_generation == 0
            for x, y in ((0, 0), (239, 1), (960, 550), (1550, 950)):
                assert viewer.point(SimpleNamespace(x=x, y=y)) == map_point(bounds, SOURCE, x, y)


def test_focus_mode_escape_is_local_and_top_edge_does_not_move_remote_pointer(tmp_path):
    _, view, _ = pair_of_windows(tmp_path)
    view.last_move = 0
    view.immersive = view.full = True
    view.engaged = view.native.enabled = True
    view.show_chrome = Mock()
    view.move(SimpleNamespace(x=13, y=0))
    assert view.show_chrome.called and not view.desktop._take_commands()
    view.fullscreen = Mock()
    view.paint = Mock()
    view.last_status, view.active_until = float('inf'), 0
    view.key(27, 0, True)
    view.key(27, 0, False)
    view.poll()
    assert view.fullscreen.called and not view.desktop._take_commands()


def test_focus_overlay_preserves_drag_until_release_and_blocks_canvas_under_toolbar(tmp_path):
    _, view, _ = pair_of_windows(tmp_path)
    view.last_move = 0
    view.immersive = view.full = True
    view.show_chrome = Mock()
    view.click(SimpleNamespace(x=12, y=18), 1, True)
    view.move(SimpleNamespace(x=13, y=0))
    view.click(SimpleNamespace(x=13, y=0), 1, False)
    assert not view.show_chrome.called
    assert [e['down'] for e in view.desktop._take_commands() if 'down' in e] == [True, False]
    view.chrome_visible = True
    view.chrome_height = 50
    view.click(SimpleNamespace(x=13, y=12), 1, True)
    assert not view.desktop._take_commands()


def test_immersive_tk_escape_binding_only_exits_for_unmodified_escape(tmp_path):
    _, view, _ = pair_of_windows(tmp_path)
    view.immersive = view.full = True
    view.fullscreen = Mock()
    for state in (0x20000, 0x8, 0x1, 0x4, 0x20004):
        assert view.escape_immersive(SimpleNamespace(state=state)) == 'break'
    view.fullscreen.assert_not_called()
    assert view.escape_immersive(SimpleNamespace(state=0)) == 'break'
    view.fullscreen.assert_called_once()


def test_native_avc_preview_stays_on_fast_path_when_detail_is_enabled():
    from contextlib import closing
    from windows.office_adaptive import VIDEO_HEADER
    from windows.office_video import H264Encoder
    with closing(H264Encoder(80, 64)) as encoder:
        data = encoder.encode(Image.new('RGB', (80, 64), 'orange'))
    decoder = Decoder(source_platform='macos')
    packet = VIDEO_HEADER.pack(1, 3, 1, 80, 64, 0, 0, 0, len(data)) + data
    _, source, _ = decoder.decode(b'H', packet)
    with patch.object(source, 'resize', side_effect=AssertionError('extra RGB scaling pass')):
        original = decoder.preview((68, 54))
        enhanced = decoder.preview((68, 54), text_detail=True)
    assert original.tobytes() == enhanced.tobytes()


def test_focus_mode_hints_leave_no_timer_after_switch(tmp_path):
    from windows.host_ui import Theme
    _, view, _ = pair_of_windows(tmp_path)
    theme = Theme.__new__(Theme)
    theme.font = Mock()
    view.toolbar = SimpleNamespace(theme=theme)
    mocked = Mock()
    with patch('windows.host_ui.tk.Label', return_value=mocked):
        view.show_focus_tip()
    assert view.focus_timer is not None
    view.hide_focus_tip()
    assert view.focus_timer is None and mocked.place_forget.called
