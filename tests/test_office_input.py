import importlib.util

import pytest


class Sink:
    def __init__(self): self.events = []; self.fail = None
    def key(self, code, down):
        if (code, down) == self.fail: raise OSError('blocked')
        self.events.append(('key', code, down))
    def button(self, code, down): self.events.append(('button', code, down))
    def move(self, dx, dy): self.events.append(('move', dx, dy))
    def wheel(self, vertical, horizontal): self.events.append(('wheel', vertical, horizontal))
    def text(self, value): self.events.append(('text', value))


def make(sink=None):
    assert importlib.util.find_spec('windows.office_input') is not None, 'Office input owner is missing'
    from windows.office_input import OfficeInput
    sink = sink or Sink()
    return OfficeInput(sink), sink


def test_inputs_are_ordered_and_disconnect_releases_only_owned_states():
    control, sink = make()
    for cmd in ({'type':'move','dx':7,'dy':-3}, {'type':'button','button':1,'down':True},
                {'type':'key','code':0x8011,'down':True}, {'type':'key','code':0x8053,'down':True},
                {'type':'key','code':0x8053,'down':False}, {'type':'wheel','vertical':120,'horizontal':-6},
                {'type':'text','text':'你好 😀𠮷\n'}):
        control.apply(cmd)
    assert sink.events[:4] == [('move',7,-3),('button',1,True),('key',17,True),('key',83,True)]
    assert control.release_all()
    assert sink.events[-2:] == [('key',17,False),('button',1,False)]
    count = len(sink.events)
    control.release_all()
    control.apply({'type':'key','code':0x8010,'down':False})
    assert len(sink.events) == count


def test_repeated_down_does_not_duplicate_ownership_and_failed_release_can_retry():
    control, sink = make()
    cmd = {'type':'key','code':0x8011,'down':True}
    control.apply(cmd); control.apply(cmd)
    control.apply({'type':'key','code':0x8012,'down':True})
    sink.fail = (17,False)
    assert not control.release_all()
    assert ('key',18,False) in sink.events
    sink.fail = None
    assert control.release_all()
    assert sink.events.count(('key',17,False)) == 1


@pytest.mark.parametrize('cmd', [
    {'type':'shell','command':'anything'}, {'type':'move','dx':True,'dy':0},
    {'type':'move','dx':32768,'dy':0}, {'type':'button','button':4,'down':True},
    {'type':'button','button':1,'down':1}, {'type':'key','code':0,'down':True},
    {'type':'key','code':0x80ff,'down':True}, {'type':'key','code':65536,'down':True},
    {'type':'key','code':0x8011,'down':True,'extra':'ignored?'},
    {'type':'text','text':'界'*6000}, {'type':'text','text':'\ud800'},
    {'type':'text','text':'a\x00b'}, {'type':'text','text':'a\x01b'}, {'type':'text','text':'a\x7fb'},
    {'type':'wheel','vertical':0,'horizontal':-32769}, [], {'type':'stop','extra':1},
])
def test_invalid_commands_never_call_os_input(cmd):
    control, sink = make()
    with pytest.raises(ValueError): control.apply(cmd)
    assert sink.events == []


def test_native_bridge_builds_windows_packets_without_calling_sendinput():
    assert importlib.util.find_spec('windows.office_input') is not None, 'Office native bridge is missing'
    from windows.office_input import NativeInput, INPUT
    import ctypes
    batches = []
    def fake_send(count, packets, size):
        assert size == ctypes.sizeof(INPUT) == 40
        batches.append([bytes(packets[i]) for i in range(count)])
        return count
    native = NativeInput(fake_send)
    native.move(3,-4); native.key(0x25,True); native.button(3,False); native.wheel(120,-24); native.text('A😀')
    assert len(batches) == 6
    assert sum(len(batch) for batch in batches) == 11
    def fail_send(count, packets, size): return 0
    with pytest.raises(OSError): NativeInput(fail_send).key(17,True)


def test_native_text_stops_between_batches_and_new_inputs_stop_after_cancel():
    from windows.office_input import NativeInput
    batches = []
    def fake_send(count, packets, size):
        batches.append(count)
        return count
    native = NativeInput(fake_send, cancelled=lambda: bool(batches))
    native.text('A'*500)
    assert batches == [128]
    control, sink = make()
    control.apply({'type':'key','code':0x8011,'down':True})
    control.request_stop()
    control.apply({'type':'text','text':'must not be typed'})
    assert control.release_all()
    assert sink.events == [('key',17,True),('key',17,False)]
