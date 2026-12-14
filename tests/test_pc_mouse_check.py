"""Local mouse check safety boundaries. Never issue OS input or touch a real cursor."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import pc_mouse_check as check


@pytest.mark.parametrize('positioned', [False,True])
def test_both_paths_build_exactly_one_balanced_pair_per_button(positioned):
    packets = check.prepare((127, 60),(800,600),positioned)
    assert len(packets) == 4
    for record,flags in zip(packets,(2,4,8,16)):
        assert record.type == 0
        assert record.mi.dwFlags == (flags | (0x8001 if positioned else 0))
        assert (record.mi.dx*800//65536, record.mi.dy*600//65536) == (
            (127,60) if positioned else (0,0))


def fixture():
    surface = check.LocalSurface.__new__(check.LocalSurface)
    surface.top_widget,surface.hwnd = 44,43
    surface.busy = surface.captured = False
    surface.received = []
    user = surface.user = Mock()
    user.GetAncestor.return_value = 42
    user.GetForegroundWindow.return_value = 42
    user.WindowFromPoint.return_value = 43
    user.GetCapture.return_value = None
    user.GetAsyncKeyState.return_value = 0
    user.GetSystemMetrics.side_effect = lambda number: (1920,1080)[number]
    def rect(window,p):
        p._obj.left,p._obj.top,p._obj.right,p._obj.bottom = 20,20,800,200
        return True
    def pos(p):
        p._obj.x,p._obj.y = 300,80
        return True
    user.GetWindowRect.side_effect = rect
    user.GetCursorPos.side_effect = pos
    user.SetCapture.side_effect = lambda value:setattr(user.GetCapture,'return_value',value)
    surface.physical = nullcontext
    return surface


@pytest.mark.parametrize('change', ['inactive','covered','other_capture','down','moved','edge','secondary','not_owned','size',
                                    'detached','absent','lost_focus','lost_parent'])
def test_never_submit_if_test_surface_is_not_exclusively_ready(monkeypatch, change):
    surface = fixture()
    user = surface.user
    native = Mock()
    monkeypatch.setattr(check, 'NativeInput', lambda: native)
    monkeypatch.setattr(check, 'prepare', lambda *args: ())
    if change == 'inactive':
        user.GetForegroundWindow.return_value = 77
    if change == 'detached':
        user.GetAncestor.side_effect = [42,72]
    if change == 'absent':
        user.GetAncestor.return_value = None
        user.GetForegroundWindow.return_value = None
    if change == 'lost_parent':
        user.GetAncestor.side_effect = [42,42,42,72]
    if change == 'lost_focus':
        user.GetForegroundWindow.side_effect = [42,73]
    if change == 'covered':
        user.WindowFromPoint.return_value = 81
    if change == 'other_capture':
        user.GetCapture.return_value = 61
    if change == 'down':
        user.GetAsyncKeyState.side_effect = lambda key: 0x8000 if key==17 else 0
    if change in ('edge','secondary','moved'):
        points = iter([30,-10] if change=='edge' else [-10,10] if change=='secondary' else [325,330])
        def pos(p):
            p._obj.x,p._obj.y = next(points),70
            return True
        user.GetCursorPos.side_effect = pos
    if change == 'not_owned':
        user.SetCapture.side_effect = None
    if change == 'size':
        user.GetSystemMetrics.side_effect = None
        user.GetSystemMetrics.return_value = 0
    assert surface.run_phase(True) is None
    assert surface.reason
    native._send.assert_not_called()
    native.button.assert_not_called()
    assert not surface.busy and not surface.captured
    if change in ('moved','lost_parent','lost_focus'):
        user.ReleaseCapture.assert_called_once()
    else:
        user.ReleaseCapture.assert_not_called()


@pytest.mark.parametrize('count', [0,1,2,3,4])
def test_partial_submission_releases_only_an_unmatched_down_without_retries(monkeypatch,count):
    surface = fixture()
    records = check.prepare((300,80),(1920,1080),True)
    native = Mock()
    native._send.return_value = count
    monkeypatch.setattr(check, 'prepare', lambda *args: records)
    monkeypatch.setattr(check, 'NativeInput', lambda: native)
    assert surface.run_phase(True)==count
    native._send.assert_called_once()
    if count in (1,3):
        native.button.assert_called_once_with(count,False)
    else:
        native.button.assert_not_called()
    surface.finish()
    surface.finish()
    surface.user.ReleaseCapture.assert_called_once()
    assert not surface.busy and not surface.captured


def test_user_must_click_the_surface_and_can_cancel_before_the_first_check():
    app = check.MouseCheck.__new__(check.MouseCheck)
    app.root,app.pad,app.detail,app.note,app.surface = (Mock() for _ in range(5))
    app.armed = app.active = False
    app.show = Mock()
    app.pad.winfo_width.return_value = 600
    app.pad.winfo_height.return_value = 160
    event = SimpleNamespace(widget=app.pad,x=300,y=80)
    app.request(event)
    app.root.after.assert_not_called()
    app.press(event)
    app.request(event)
    assert app.active
    app.root.after.assert_called_once()
    app.cancel()
    app.begin()
    assert not app.active
    app.surface.run_phase.assert_not_called()
    app.surface.local_check.assert_not_called()


def test_outcomes_do_not_treat_submit_success_as_window_delivery():
    assert '没有收到完整' in check.verdict([(4,4),(4,0),(4,0)])
    assert '只有原位' in check.verdict([(4,4),(4,4),(4,0)])
    assert '只有带坐标' in check.verdict([(4,4),(4,0),(4,4)])
    assert '两种本机' in check.verdict([(4,4),(4,4),(4,4)])
    assert '窗口检查未通过' in check.verdict([(4,2),(0,0),(0,0)])


def test_resolve_the_current_wrapper_after_tk_layout():
    surface = fixture()
    assert surface.root == 42
    surface.user.GetAncestor.return_value = 68
    surface.user.GetForegroundWindow.return_value = 68
    assert surface.guard(False) == ((300,80),(1920,1080))
    surface.user.GetAncestor.assert_any_call(43,2)
    surface.user.GetAncestor.assert_any_call(44,2)
    surface.user.GetForegroundWindow.return_value = 42
    assert surface.guard(False) is None
    assert '最前面' in surface.reason


@pytest.mark.parametrize('records, hits, expected', [
    (check.EXPECTED,4,'左键通过     右键通过'),
    (check.EXPECTED[:2],2,'左键通过     右键未收到'),
    (check.EXPECTED[2:],2,'左键未收到     右键通过'),
    (check.EXPECTED[1:],3,'左键不完整     右键通过'),
    ((),0,'左键未收到     右键未收到'),
    (check.EXPECTED[2:]+check.EXPECTED[:2],0,'顺序异常'),
    (check.EXPECTED+check.EXPECTED[:1],0,'重复事件'),
])
def test_report_both_buttons_without_treating_missing_events_as_completed(records,hits,expected):
    surface = fixture()
    surface.received = list(records)
    assert surface.matched() == hits
    assert expected in check.button_result(surface.received)


@pytest.mark.parametrize('cancelled', [False, True])
def test_user_sees_delivery_or_reason_and_no_false_failures(cancelled):
    app = check.MouseCheck.__new__(check.MouseCheck)
    app.root,app.pad,app.detail,app.note,app.surface = (Mock() for _ in range(5))
    app.meters = [Mock() for _ in range(3)]
    app.armed = app.active = False
    app.pad.winfo_width.return_value = 600
    app.pad.winfo_height.return_value = 160
    app.surface.local_check.return_value = (4,4)
    app.surface.reason = '测试窗口不在最前面。'
    app.surface.run_phase.return_value = None if cancelled else 4
    app.surface.matched.return_value = 4
    app.surface.received = list(check.EXPECTED)
    event = SimpleNamespace(widget=app.pad,x=300,y=80)
    app.press(event)
    app.request(event)
    app.begin()
    if cancelled:
        assert not app.active
        assert '最前面' in app.detail.config.call_args.kwargs['text']
        assert '尚未执行' in app.meters[1].config.call_args.kwargs['text']
        assert '尚未执行' in app.meters[2].config.call_args.kwargs['text']
        app.surface.run_phase.assert_called_once_with(False)
        assert '已取消  ·  4/4  0/0  0/0' in app.root.title.call_args.args[0]
    else:
        app.collect(1)
        app.phase(2)
        app.collect(2)
        assert not app.active
        assert '通过' in app.meters[2].config.call_args.kwargs['text']
        assert '完成  ·  4/4  4/4  4/4' in app.root.title.call_args.args[0]
