"""Offline IME routing. No Windows input, clipboard, focus change or real IME."""
import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows.pc_ime import (CanvasComposition, CompositionReader, GCS_RESULTSTR, GCS_COMPSTR,
                            WM_IME_STARTCOMPOSITION, WM_IME_COMPOSITION, WM_IME_ENDCOMPOSITION)
from windows.pc_viewer import Viewer


class FakeImm:
    def __init__(self, raw, size=None, short=False):
        self.raw, self.size, self.short = raw, size, short
        self.released, self.reads = [], []

    def ImmGetContext(self, hwnd):
        return 21 if hwnd == 11 else None

    def ImmReleaseContext(self, hwnd, context):
        self.released.append((hwnd, context))
        return 1

    def ImmGetCompositionStringW(self, context, code, buffer, size):
        assert context == 21 and code == GCS_RESULTSTR
        self.reads.append(size)
        if not size:
            assert buffer is None
            return len(self.raw) if self.size is None else self.size
        assert size == len(self.raw)
        ctypes.memmove(buffer, self.raw, size)
        return size - int(self.short)


def test_inline_composition_does_not_read_pinyin_or_repeat_commit():
    value = 'Handy 中文🙂'
    api = FakeImm(value.encode('utf-16-le'))
    received, messages = [], []
    ime = CanvasComposition(CompositionReader(api), received.append, messages.append)
    assert not ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    assert not ime.process(11, WM_IME_COMPOSITION, GCS_COMPSTR)
    assert ime.process(12, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and not api.reads
    assert ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not ime.process(11, WM_IME_ENDCOMPOSITION, 0)
    assert api.reads == [0, len(api.raw)] and api.released == [(11,21)]
    assert received == [dict(type='text', text=value)] and not messages
    assert all(value not in str(v) for v in vars(ime).values())


@pytest.mark.parametrize('args', [(b'',-1), (b'',32770), (b'0',1), (b'\x00\xd8',),
                                   (b'A\0',2,True), (b'\x00\x00',), ('字'.encode('utf-16-le')*5500,)])
def test_ime_invalid_size_short_read_invalid_utf16_control_and_oversize(args):
    api = FakeImm(*args)
    received, messages = [], []
    ime = CanvasComposition(CompositionReader(api), received.append, messages.append)
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and len(messages) == 1 and '未发送' in messages[0]
    assert api.released == [(11,21)]


def test_no_late_commit_after_focus_loss_or_during_context_read():
    received = []
    ime = CanvasComposition(Mock(return_value='甲'), received.append, Mock())
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.reset()
    assert ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and not ime.read.called
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.read.side_effect = lambda _: ime.reset() or '乙'
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received
    ime.read.side_effect = None
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert received == [dict(type='text', text='甲')]


def test_no_missing_context_read_or_unrequested_raw_input():
    api = FakeImm(b'')
    with pytest.raises(OSError):
        CompositionReader(api)(12)
    assert not api.reads and not api.released
    assert CompositionReader(api)(11) == ''
    assert api.reads == [0] and api.released == [(11,21)]


@pytest.mark.parametrize('blocked', ['closed', 'no_arm', 'view', 'unfocused', 'no_frame', 'reconnect',
                                     'resize', 'clipboard', None])
def test_window_rechecks_input_authority_at_commit_time(blocked):
    v = Viewer.__new__(Viewer)
    v.desktop = SimpleNamespace(send=Mock(), waiting_for_frame=blocked=='resize')
    v.closed, v.engaged, v.interactive = blocked=='closed', blocked!='no_arm', blocked!='view'
    v.native = SimpleNamespace(enabled=blocked!='unfocused')
    v.frame, v.resume_wait = blocked!='no_frame', blocked=='reconnect'
    v.clip_job = object() if blocked=='clipboard' else None
    value = dict(type='text', text='中文')
    v.commit(value)
    if blocked:
        v.desktop.send.assert_not_called()
    else:
        v.desktop.send.assert_called_once_with(value)
