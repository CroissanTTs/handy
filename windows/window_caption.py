"""Match Tk's native Windows title bars without replacing the system frame."""

import ctypes as c
from functools import lru_cache
import tkinter as tk

from windows import visuals


_GA_ROOT = 2
_SPI_GETHIGHCONTRAST = 0x0042
_HCF_HIGHCONTRASTON = 1
_DWMWA_FORCE_ICONIC_REPRESENTATION = 7
_DWMWA_DISALLOW_PEEK = 11
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_DWMWA_COLOR_DEFAULT = 0xffffffff


class _HighContrast(c.Structure):
    _fields_ = [('cbSize', c.c_uint32), ('dwFlags', c.c_uint32), ('lpszDefaultScheme', c.c_void_p)]


@lru_cache(maxsize=1)
def _functions():
    user = c.WinDLL('user32')
    ancestor = user.GetAncestor
    ancestor.argtypes, ancestor.restype = [c.c_void_p, c.c_uint], c.c_void_p
    attribute = c.WinDLL('dwmapi').DwmSetWindowAttribute
    attribute.argtypes, attribute.restype = [c.c_void_p, c.c_uint32, c.c_void_p, c.c_uint32], c.c_long
    parameters = user.SystemParametersInfoW
    parameters.argtypes, parameters.restype = [c.c_uint, c.c_uint, c.c_void_p, c.c_uint], c.c_int
    return ancestor, attribute, parameters


def _colorref(color):
    # Windows COLORREF packs the red channel in the least significant byte.
    return int.from_bytes(bytes.fromhex(str(color)[1:]), 'little')


def _wrapper(window, ancestor):
    client = window.winfo_id()
    if not isinstance(client, int) or not client:
        return None
    frame = ancestor(client, _GA_ROOT)
    return frame if frame != client else None  # Tk can create the wrapper later, at Map.


def _preview(attribute, frame, enabled):
    # FALSE lets DWM compose its usual thumbnail and Peek from the window itself.
    for key in (_DWMWA_FORCE_ICONIC_REPRESENTATION, _DWMWA_DISALLOW_PEEK):
        attribute(frame, key, c.byref(c.c_uint32(int(enabled))), 4)


def private_preview(window, enabled=True):
    """Choose between an icon for sensitive content and the native Windows preview."""
    window._handy_private_preview = enabled
    try:
        ancestor, attribute, _ = _functions()
        frame = _wrapper(window, ancestor)
        if frame:
            _preview(attribute, frame, enabled)
    except (AttributeError, OSError, tk.TclError):
        pass  # Tk still removes all pixels from a hidden canvas.


def native_bar(window):
    try:
        ancestor, attribute, parameters = _functions()
        frame = _wrapper(window, ancestor)
        if not frame:
            return
        # Restore either explicit choice on a new HWND. Leave other dialogs alone.
        private = getattr(window, '_handy_private_preview', None)
        if isinstance(private, bool):
            _preview(attribute, frame, private)
        settings = _HighContrast(c.sizeof(_HighContrast))
        if not parameters(_SPI_GETHIGHCONTRAST, settings.cbSize, c.byref(settings), 0):
            return
        contrast = settings.dwFlags & _HCF_HIGHCONTRASTON
        # Dark-mode preference alone can leave a white bar on a light system.
        # Unsupported color attributes on older Windows leave the native bar intact.
        for key, value in (
            (_DWMWA_USE_IMMERSIVE_DARK_MODE, int(not contrast and visuals.MODE == 'dark')),
            (_DWMWA_CAPTION_COLOR, _DWMWA_COLOR_DEFAULT if contrast else _colorref(visuals.BASE)),
            (_DWMWA_TEXT_COLOR, _DWMWA_COLOR_DEFAULT if contrast else _colorref(visuals.INK)),
        ):
            attribute(frame, key, c.byref(c.c_uint32(value)), 4)
    except (AttributeError, OSError, tk.TclError):
        pass


def watch_captions(root):
    """Bind once per interpreter. A dialog or restored window can get a new HWND."""
    if getattr(root, '_handy_caption_bound', False):
        return
    root._handy_caption_bound = True
    for tag in (root.winfo_class(), 'Toplevel'):
        root.bind_class(tag, '<Map>', lambda event: native_bar(event.widget), add='+')
    native_bar(root)
