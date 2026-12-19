"""Native title-bar contract. These tests do not open any windows."""
import ctypes as c
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import visuals, window_caption


@pytest.fixture
def api(monkeypatch):
    outer = 0x1_0000_0001
    writes = []

    def set_attribute(hwnd, number, value, size):
        assert size == 4
        writes.append((hwnd, number, c.cast(value, c.POINTER(c.c_uint32))[0]))
        return 0

    def parameters(action, size, value, flags):
        assert action == 0x42 and size == c.sizeof(window_caption._HighContrast) and flags == 0
        config = c.cast(value, c.POINTER(window_caption._HighContrast)).contents
        assert config.cbSize == size
        config.dwFlags = 1 if functions.contrast else 0
        return 1

    functions = SimpleNamespace(
        outer=outer, ancestor=Mock(return_value=outer), set_attribute=Mock(side_effect=set_attribute),
        parameters=Mock(side_effect=parameters), contrast=False, writes=writes,
    )
    monkeypatch.setattr(window_caption, '_functions', lambda: (
        functions.ancestor, functions.set_attribute, functions.parameters))
    return functions


@pytest.mark.parametrize(('mode', 'background', 'text'), [
    ('dark', 0x1e1c1b, 0xedf0f1),
    ('light', 0xf8fbfc, 0x212322),
])
def test_palette_applies_to_the_native_wrapper_in_colorref_order(api, monkeypatch, mode, background, text):
    monkeypatch.setattr(visuals, 'MODE', mode)
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.native_bar(window)
    api.ancestor.assert_called_once_with(123, 2)
    assert api.writes == [
        (api.outer, 20, int(mode == 'dark')), (api.outer, 35, background), (api.outer, 36, text),
    ]


def test_high_contrast_restores_windows_defaults(api, monkeypatch):
    monkeypatch.setattr(visuals, 'MODE', 'dark')
    api.contrast = True
    window_caption.native_bar(SimpleNamespace(winfo_id=lambda: 123))
    assert api.writes == [(api.outer, 20, 0), (api.outer, 35, 0xffffffff), (api.outer, 36, 0xffffffff)]


def test_desktop_and_pairing_surfaces_use_only_an_icon_in_taskbar_previews(api):
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.private_preview(window)
    assert api.writes == [(api.outer, 7, 1), (api.outer, 11, 1)]
    api.ancestor.return_value = 456
    window_caption.native_bar(window)
    assert api.writes[2:4] == [(456, 7, 1), (456, 11, 1)]
    window_caption.private_preview(window, False)
    assert api.writes[-2:] == [(456, 7, 0), (456, 11, 0)]


def test_live_theme_change_updates_open_dialogs_and_main_window(api, monkeypatch):
    from windows import host_ui

    monkeypatch.setattr(visuals, 'MODE', 'dark')
    root = Mock(spec=host_ui.tk.Tk)
    dialog = Mock(spec=host_ui.tk.Toplevel)
    for client, widget in enumerate((root, dialog), 1):
        widget.winfo_id.return_value = client
        widget.keys.return_value = []
    root.winfo_children.return_value = [dialog]
    dialog.winfo_children.return_value = []
    api.ancestor.side_effect = lambda handle, _: handle + 10
    theme = host_ui.Theme.__new__(host_ui.Theme)
    theme.root, theme.icons, theme.apply = root, {}, Mock()
    theme.change('light')
    theme.change('dark')
    assert [(hwnd, color) for hwnd, attr, color in api.writes if attr == 35] == [
        (11, 0xf8fbfc), (12, 0xf8fbfc), (11, 0x1e1c1b), (12, 0x1e1c1b),
    ]


def test_map_restore_and_transient_windows_resolve_the_current_handle(api):
    bindings = {}
    root = SimpleNamespace(winfo_class=lambda: 'Tk', winfo_id=lambda: 1)

    def bind(tag, event, callback, add):
        assert add == '+' and (tag, event) not in bindings
        bindings[tag, event] = callback

    root.bind_class = bind
    api.ancestor.return_value = 1  # No wrapper until the first map.
    window_caption.watch_captions(root)
    window_caption.watch_captions(root)
    assert not api.writes
    for tag, window, handle in (
        ('Tk', root, 11),
        ('Tk', root, 12),
        ('Toplevel', SimpleNamespace(winfo_id=lambda: 2), 13),
    ):
        api.ancestor.return_value = handle
        bindings[tag, '<Map>'](SimpleNamespace(widget=window))
    assert [hwnd for hwnd, attr, _ in api.writes if attr == 35] == [11, 12, 13]


def test_unsupported_color_attributes_or_no_dwm_do_not_prevent_startup(api, monkeypatch):
    api.set_attribute.side_effect = None
    api.set_attribute.return_value = -2147024809  # E_INVALIDARG on older DWM versions.
    window = SimpleNamespace(winfo_id=lambda: 123)
    window_caption.native_bar(window)
    monkeypatch.setattr(window_caption, '_functions', Mock(side_effect=OSError))
    window_caption.native_bar(window)
