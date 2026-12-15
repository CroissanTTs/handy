"""Synthetic user32/kernel32 handles only. No desktop access, no COM activation."""
import ctypes as c
from unittest.mock import Mock

import pytest

from windows import mobile_clipboard, mobile_clipboard_uia as uia, mobile_clipboard_win32 as win, mobile_paste


@pytest.fixture
def desktop():
    u, k = Mock(), Mock()
    u.CreateWindowExW.return_value = 777
    u.OpenClipboard.return_value = 1
    u.GetClipboardSequenceNumber.return_value = 0xffffffff
    registered = {}
    u.RegisterClipboardFormatW.side_effect = lambda name: registered.setdefault(name, 49152+len(registered))
    obj = win.Desktop(user=u, kernel=k, probe=Mock(return_value=('other', ())), sleep=Mock())
    return obj, u, k, registered


def test_sequence_is_unsigned_and_busy_retries_stop_on_cancellation(desktop):
    os, u, k, _ = desktop
    assert os.sequence() == 0xffffffff
    u.OpenClipboard.side_effect = [0, 0, 1]
    with os.open(lambda:None, writing=False):
        pass
    assert u.OpenClipboard.call_count == 3 and u.CloseClipboard.call_count == 1
    u.OpenClipboard.side_effect = None
    u.OpenClipboard.return_value = 0
    with pytest.raises(OSError):
        with os.open(lambda:None, writing=True):
            pytest.fail('must not open')
    assert 3 < u.OpenClipboard.call_count < 30
    assert u.CloseClipboard.call_count == 1
    calls = u.OpenClipboard.call_count

    def check():
        if u.OpenClipboard.call_count > calls:
            raise PermissionError()
    with pytest.raises(PermissionError):
        with os.open(check, writing=True):
            pytest.fail('must not open')
    assert u.OpenClipboard.call_count == calls+1
    assert not u.EmptyClipboard.called
    assert u.DestroyWindow.call_count == u.CreateWindowExW.call_count


def test_read_bounds_checked_before_copy_and_unlock(desktop):
    os, u, k, _ = desktop
    data = c.create_string_buffer(b'abc', 3)
    u.GetClipboardData.return_value = 1
    k.GlobalSize.return_value = 3
    k.GlobalLock.return_value = c.addressof(data)
    assert os.read_bytes(13, 2) is None
    assert not k.GlobalLock.called
    assert os.read_bytes(13, 3) == b'abc'
    k.GlobalUnlock.assert_called_once_with(1)


@pytest.mark.parametrize('failure', ['none', 'optional', 'allocate', 'privacy', 'cancel'])
def test_immediate_publish_marks_privacy_and_frees_unpublished_handles(desktop, failure):
    os, u, k, registered = desktop
    memory, published = {}, {}
    data = mobile_paste.prepare(b'one', b'<b>one</b>')

    def allocate(flags, size):
        if failure == 'allocate' and memory:
            return 0
        handle = 20 + len(memory)
        memory[handle] = c.create_string_buffer(size)
        return handle

    def publish(fmt, handle):
        if (failure == 'privacy' and fmt == registered['ExcludeClipboardContentFromMonitorProcessing'] or
                failure == 'optional' and fmt == registered['HTML Format']):
            return 0
        published[fmt] = memory.pop(handle).raw
        return handle

    def check():
        if failure == 'cancel':
            raise PermissionError()
    u.EmptyClipboard.return_value = 1
    u.SetClipboardData.side_effect = publish
    k.GlobalAlloc.side_effect = allocate
    k.GlobalLock.side_effect = lambda handle: c.addressof(memory[handle])
    k.GlobalFree.side_effect = memory.pop
    if failure in ('none', 'optional'):
        assert os.publish(data, check) is (failure == 'none')
        assert published[13] == data.unicode
        assert registered['ExcludeClipboardContentFromMonitorProcessing'] in published
        for name in ('CanIncludeInClipboardHistory','CanUploadToCloudClipboard'):
            assert published[registered[name]] == bytes(4)
        if failure == 'none':
            assert published[registered['HTML Format']] == data.html
    else:
        with pytest.raises(OSError):
            os.publish(data, check)
        assert 13 not in published and registered['HTML Format'] not in published
        assert u.EmptyClipboard.called is (failure == 'privacy')
    assert not memory


def fake_focus(u, name='Edit', *, style=0, caret=True, password=0):
    u.GetForegroundWindow.return_value = 10
    u.GetWindowThreadProcessId.side_effect = lambda hwnd, pid: setattr(pid._obj, 'value', 100) or 20
    def info(tid, pointer):
        data = pointer._obj
        data.hwndActive = 10
        data.hwndFocus = 11
        if caret:
            data.hwndCaret = 11
            data.rcCaret.bottom = 10
        return 1
    u.GetGUIThreadInfo.side_effect = info
    u.GetClassNameW.side_effect = lambda hwnd, buf, count: setattr(buf, 'value', name) or len(name)
    u.IsWindowEnabled.return_value = 1
    u.GetWindowLongW.return_value = style
    u.GetAsyncKeyState.return_value = 0
    u.SendMessageTimeoutW.side_effect = lambda *args: setattr(args[-1]._obj, 'value', password) or 1


@pytest.mark.parametrize('name,style,password,kind', [
    ('Edit', 0, 0, 'edit'), ('RichEditD2DPT', 0, 0, 'edit'),
    ('Edit', 0x20, 0, 'password'), ('Edit', 0, 42, 'password'),
    ('Edit', 0x800, 0, 'other'), ('Button', 0, 0, 'other')])
def test_only_confirmed_edit_controls_and_no_content_queries(desktop, name, style, password, kind):
    os, u, k, _ = desktop
    fake_focus(u, name, style=style, password=password)
    assert os.focus().kind == kind
    assert not u.GetWindowTextW.called
    assert all(call.args[1] in (0xd2,0xd5) for call in u.SendMessageTimeoutW.call_args_list)


def test_browser_requires_focused_editable_automation_identity(desktop):
    os, u, k, _ = desktop
    fake_focus(u, 'Chrome_RenderWidgetHostHWND', caret=False)
    os.probe.return_value = ('uia', ())
    assert os.focus().kind == 'other'
    os.probe.return_value = ('uia', (4, 5, 6))
    assert os.focus().element == (4, 5, 6)
    os.probe.return_value = ('password', ())
    assert os.focus().kind == 'password'
    os.probe.return_value = ('uia', (4, 5, 6))
    u.GetForegroundWindow.side_effect = [10, 101]
    assert os.focus().kind == 'changed'


@pytest.mark.parametrize('updates,expected', [
    ({}, 'uia'), ({30019: True}, 'password'), ({30019: None}, 'other'),
    ({30046: True}, 'other'), ({30046: None}, 'other'), ({30008: False}, 'other'),
    ({30010: False}, 'other'), ({30003: 50000}, 'other'), ({30002: 42}, 'other')])
def test_automation_only_uses_focus_identity_and_editability_metadata(updates, expected):
    props = {30002: 1, 30003: 50004, 30008: True, 30010: True, 30019: False, 30046: False}
    props.update(updates)
    assert uia.automation_kind(1, props.__getitem__) == expected


@pytest.mark.parametrize('change,kind', [
    ({30008:False},'changed'), ({30046:True},'changed'), ({30010:False},'changed'),
    ({30019:True},'password'), ({},'uia')])
def test_automation_rechecks_control_after_slow_identity_lookup(change,kind):
    props = {30002: 1, 30003: 50004, 30008: True, 30010: True, 30019: False, 30046: False}
    def runtime():
        props.update(change)
        return (18, 24)
    assert uia.automation_target(1, props.__getitem__, runtime) == (kind, (18, 24) if kind == 'uia' else ())


@pytest.mark.parametrize('style,capacity,text,html,result',[
    (0, 100, 'one\ntwo', b'', 'copied'),
    (0, 100, 'one\ntwo', b'<b>one</b><br>two', 'copied'),
    (4, 100, 'one\ntwo', b'', 'typed'),
    (0, 100, 'one', b'', 'typed'),
    (4, 4, '123😀', b'', 'copied'),
    (4, 5, '123😀', b'', 'typed')])
def test_native_line_and_utf16_limits_prevent_silent_truncation(desktop,style,capacity,text,html,result):
    os, u, k, _ = desktop
    fake_focus(u,style=style)
    messages = []
    def message(hwnd, code, param, pointer, flags, timeout, output):
        if code in (0xc2,0x302):
            messages.append(code)
        output._obj.value = capacity if code == 0xd5 else 0
        return 1
    u.SendMessageTimeoutW.side_effect = message
    os.publish = Mock(return_value=bool(html))
    value = mobile_paste.prepare(text.encode(), html)
    outcome = mobile_clipboard.Clipboard(os).output(value,authorize=lambda:None,cancelled=lambda:False)
    assert outcome == result
    if result == 'typed':
        assert messages == [0xc2] and not os.publish.called
    else:
        assert not messages and os.publish.call_args.args[0] == value


def test_targeted_message_only_for_specified_edit_handle(desktop):
    os, u, k, _ = desktop
    fake_focus(u)
    target = os.focus()
    sent = []

    def message(hwnd, code, param, pointer, flags, timeout, result):
        sent.append((hwnd, code, c.wstring_at(pointer) if pointer else None))
        return 1
    u.SendMessageTimeoutW.side_effect = message
    os.replace(target, '一行🙂')
    os.paste(target)
    assert sent == [(11, 0xc2, '一行🙂'), (11, 0x302, None)]


def test_automation_late_results_are_discarded(monkeypatch):
    import threading
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def probe(pid):
        started.set()
        release.wait(2)
        finished.set()
        return 'uia', (13, 42)

    monkeypatch.setattr(uia, '_probe', probe)
    try:
        assert uia.focused_element(13) == ('other', ())
        assert started.is_set() and not finished.is_set()
        assert uia.focused_element(13) == ('other', ())
    finally:
        release.set()
        assert finished.wait(2)


@pytest.mark.parametrize('capacity,used,selection,outcome', [
    (4, 2, 0x10001, 'copied'), (5, 2, 0x10001, 'typed'),
    (4, 2, 0x20001, 'typed'), (4, 2, 0xffffffff, 'copied'),
    (4, 2, 0x30000, 'copied'), (4, 2, 0x10002, 'copied')])
def test_remaining_room_respects_utf16_and_selection(desktop,capacity,used,selection,outcome):
    os, u, _, _ = desktop
    fake_focus(u,style=4)
    sent = []

    def message(hwnd, code, param, pointer, flags, timeout, output):
        if code in (0xc2,0x302):
            sent.append(code)
        else:
            assert code in (0xd2,0xd5,0xe,0xb0)
            assert not pointer and not param
        output._obj.value = {0xd5:capacity,0xe:used,0xb0:selection}.get(code,0)
        return 1

    u.SendMessageTimeoutW.side_effect = message
    os.publish = Mock(return_value=False)
    value = mobile_paste.prepare('好🙂'.encode(), b'')
    assert mobile_clipboard.Clipboard(os).output(value,authorize=lambda:None,cancelled=lambda:False)==outcome
    assert not u.GetWindowTextW.called
    if outcome == 'typed':
        assert sent == [0xc2] and not os.publish.called
    else:
        assert not sent and os.publish.call_args.args[0] == value


def test_caret_change_aborts_even_with_equal_capacity(desktop):
    os, u, _, _ = desktop
    fake_focus(u,style=4)
    selection = iter((0x10001,0x20002))

    def message(hwnd, code, param, pointer, flags, timeout, output):
        assert code in (0xd2,0xd5,0xe,0xb0)
        output._obj.value = next(selection) if code == 0xb0 else {0xd5:50,0xe:3}.get(code,0)
        return 1

    u.SendMessageTimeoutW.side_effect = message
    os.publish = Mock()
    value = mobile_paste.prepare(b'a', b'')
    assert mobile_clipboard.Clipboard(os).output(value,authorize=lambda:None,cancelled=lambda:False)=='changed'
    assert not os.publish.called
