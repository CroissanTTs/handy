"""Absolute pointer validation and native bridge use fakes only."""
import pytest
from windows.office_input import OfficeInput, NativeInput, validate_input


@pytest.mark.parametrize('command', [
    {'type':'move_abs','x':-1,'y':0}, {'type':'move_abs','x':4096,'y':0},
    {'type':'move_abs','x':0,'y':True}, {'type':'move_abs','x':0,'y':0,'extra':1},
])
def test_absolute_pointer_rejects_unsafe_coordinates(command):
    with pytest.raises(ValueError): validate_input(command)


def test_absolute_location_precedes_click_on_same_owned_input():
    class Fake:
        def __init__(self): self.events=[]
        def move_abs(self,x,y): self.events.append(('absolute',x,y))
        def button(self,button,down): self.events.append(('button',button,down))
    native=Fake(); control=OfficeInput(native)
    control.apply({'type':'move_abs','x':2047,'y':1079})
    control.apply({'type':'button','button':1,'down':True})
    control.apply({'type':'button','button':1,'down':False})
    assert native.events==[('absolute',2047,1079),('button',1,True),('button',1,False)]


def test_absolute_bridge_clips_against_current_screen_and_never_sends_relative_input():
    positions=[]
    def send(*args): raise AssertionError('No relative SendInput in this test')
    def locate(x,y): positions.append((x,y)); return True
    native=NativeInput(send, absolute_move=locate, screen_size=lambda:(1920,1080))
    native.move_abs(4095,4095)
    native.move_abs(0,0)
    assert positions==[(1919,1079),(0,0)]
    with pytest.raises(OSError):
        NativeInput(send, absolute_move=lambda x,y:False, screen_size=lambda:(1920,1080)).move_abs(10,20)


def test_injected_relative_bridge_cannot_fall_through_to_real_windows_absolute_api():
    native=NativeInput(lambda *args:0)
    with pytest.raises(OSError): native.move_abs(1,1)


def test_portrait_desktop_keeps_pixel_budget_with_long_axis_on_height():
    from PIL import Image
    from windows.office_delta import TileEncoder
    from tests.test_office_delta import Decoder
    image=Image.new('RGB',(64,2560),'#123456')
    restored=Decoder().apply(TileEncoder().encode(image))
    assert restored.size==image.size and restored.tobytes()==image.tobytes()
