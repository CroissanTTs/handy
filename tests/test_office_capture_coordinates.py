"""DPI/cursor checks with every OS and capture function replaced by fakes."""
import ctypes
from types import SimpleNamespace

import pytest
from PIL import Image, ImageGrab


class Function:
    def __init__(self, call): self.call = call
    def __call__(self, *args): return self.call(*args)


def fake_capture(monkeypatch, fail=False):
    calls=[]
    state={'dpi':7}
    def dpi(value):
        value=value.value if hasattr(value,'value') else value
        previous=state['dpi']; state['dpi']=value
        calls.append('enter' if value == ctypes.c_void_p(-4).value else 'restore')
        return previous
    def cursor(pointer):
        assert state['dpi']==ctypes.c_void_p(-4).value
        calls.append('cursor')
        pointer._obj.flags=1; pointer._obj.ptScreenPos.x=120; pointer._obj.ptScreenPos.y=80
        return 1
    user=SimpleNamespace(SetThreadDpiAwarenessContext=Function(dpi),GetCursorInfo=Function(cursor))
    monkeypatch.setattr(ctypes,'WinDLL',lambda *a,**k:user)
    monkeypatch.setattr(ctypes,'windll',SimpleNamespace(user32=user))
    def grab(**kwargs):
        assert state['dpi']==ctypes.c_void_p(-4).value
        assert kwargs == dict(all_screens=False, include_layered_windows=True)
        calls.append('capture')
        if fail: raise RuntimeError('fake capture failure')
        return Image.new('RGB',(640,480),'white')
    monkeypatch.setattr(ImageGrab,'grab',grab)
    return calls,state


def test_capture_and_cursor_share_thread_dpi_and_restore_without_real_os_calls(monkeypatch):
    from windows.office_capture import _grab
    calls,state=fake_capture(monkeypatch)
    image,cursor=_grab()
    assert image.size==(640,480) and cursor==(120,80,True)
    assert calls==['enter','capture','cursor','restore'] and state['dpi']==7


def test_thread_dpi_restored_when_fake_capture_fails(monkeypatch):
    from windows.office_capture import _grab
    calls,state=fake_capture(monkeypatch,fail=True)
    with pytest.raises(RuntimeError,match='fake capture failure'): _grab()
    assert calls==['enter','capture','restore'] and state['dpi']==7
