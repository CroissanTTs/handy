"""Only synthetic clipboard handles, key sinks and loopback TLS are used here."""
import ctypes
import re
import struct
import time

import pytest

from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import setup, configured
from windows import mobile_paste, pc_clipboard
from windows.office_input import NativeInput


def fragment(html):
    start, end, first, last = map(int, re.findall(rb':(\d{10})\r\n', html))
    assert html[start:].startswith(b'<html>') and html[end:] == b'\0'
    assert html[:first].endswith(b'<!--StartFragment-->')
    assert html[last:].startswith(b'<!--EndFragment-->')
    return html[first:last].decode('utf8')


def test_cf_html_byte_offsets_styles_lists_tables_and_plain_text():
    text = '剪贴板🖋\r\n  代码\t😀\n尾\r完'
    markup = ('<html><head><title>ignored</title></head><body><h2>剪贴板🖋</h2>'
              '<ol start="2"><li><span style="font-weight: bold; color: #123456; font-size: 18px">'
              '你好 &amp; 再见</span></li></ol><pre>  代码\t😀</pre>'
              '<table><tr><td colspan="2"><a href="https://example.org/?a=1&amp;b=2">链接</a>'
              '</td></tr></table></body></html>')
    data = mobile_paste.prepare(text.encode(), markup.encode())
    assert data.unicode.decode('utf-16-le') == '剪贴板🖋\r\n  代码\t😀\r\n尾\r\n完\0'
    html = fragment(data.html)
    assert html.startswith('<h2>剪贴板🖋</h2><ol start="2"><li>')
    assert 'style="font-weight:bold;color:#123456;font-size:18px"' in html
    assert '<pre>  代码\t😀</pre>' in html and '<td colspan="2">' in html
    assert 'href="https://example.org/?a=1&amp;b=2"' in html
    assert '你好 &amp; 再见' in html and 'ignored' not in html


def test_resources_and_control_markup_removed_even_when_encoded():
    markup = (b'<script>alert(42)</script><img src="file:///x"><!--EndFragment-->'
              b'<style>p{background:url(//host)}</style><iframe src="x">hidden</iframe>'
              b'<a href="java&#x73;cript:alert(1)" onclick="evil">a</a>'
              b'<a href="file:///secret">b</a><b style="color:red;background:url(//x)">c</b>')
    assert fragment(mobile_paste.prepare(b'abc', markup).html) == '<a>a</a><a>b</a><b style="color:red">c</b>'
    for raw in (b'', b'\xff', b'<img src="x">', b'<b>'*200, b'\x00'):
        assert mobile_paste.prepare(b'plain', raw).html is None


@pytest.mark.parametrize('text,rich', [(b'',b''),(b'a\0b',b''),(b'\xff',b''),(b'\x1b',b''),
                                       (b'a'*65537,b''),(b'a',b'x'*262145)],
                         ids=['empty','nul','utf8','control','long-text','long-html'])
def test_reject_invalid_payloads(text, rich):
    with pytest.raises(ValueError):
        mobile_paste.prepare(text, rich)


def test_immediate_formats_preferred_order_and_allocation_cleanup():
    class Memory:
        def __init__(self):
            self.allocations = {}
            self.writes = {}
            self.fail_html = self.fail_alloc = False
        def GlobalAlloc(self, mode, size):
            if self.fail_alloc and self.allocations:
                return 0
            handle = len(self.allocations)+1
            self.allocations[handle] = ctypes.create_string_buffer(size)
            return handle
        def GlobalLock(self, handle):
            return ctypes.addressof(self.allocations[handle])
        def GlobalUnlock(self, handle):
            pass
        def GlobalFree(self, handle):
            del self.allocations[handle]
        def EmptyClipboard(self):
            self.writes.clear()
            return True
        def SetClipboardData(self, fmt, handle):
            if fmt == 49152 and self.fail_html:
                return 0
            self.writes[fmt] = self.allocations.pop(handle).raw
            return handle
    m = Memory()
    data = mobile_paste.prepare(b'one', b'<b>one</b>')
    values = [(49152, data.html), (13, data.unicode)]
    assert pc_clipboard._publish(m, m, values)
    assert list(m.writes.items()) == values and not m.allocations
    m.fail_alloc = True
    with pytest.raises(OSError):
        pc_clipboard._publish(m, m, values)
    assert list(m.writes.items()) == values and not m.allocations
    m.fail_alloc, m.fail_html = False, True
    assert not pc_clipboard._publish(m, m, values)
    assert list(m.writes.items()) == values[1:] and not m.allocations


def test_native_paste_chord_sent_together_or_released_on_partial():
    calls = []
    def inject(count, packets, size):
        calls.append([(p.ki.wVk, p.ki.dwFlags) for p in packets])
        return 2 if len(calls) == 2 else count
    native = NativeInput(send_input=inject)
    native.paste_shortcut()
    assert calls == [[(17,0), (86,0), (86,2), (17,2)]]
    with pytest.raises(OSError):
        native.paste_shortcut()
    assert calls[-1] == [(86,2), (17,2)]


def test_no_shortcut_after_focus_or_clipboard_changes(monkeypatch):
    from unittest.mock import Mock
    shortcuts = []
    native = NativeInput(send_input=lambda n, *a: shortcuts.append(n) or n)
    fake = native._user32 = Mock()
    fake.GetAsyncKeyState.return_value = 0
    fake.GetForegroundWindow.side_effect = [40,40,41]
    value = mobile_paste.prepare(b'a', b'<i>a</i>')
    monkeypatch.setattr(pc_clipboard, 'clipboard', lambda value: (True, 77))
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 78)
    assert native.paste(value, lambda:False) == 'changed'
    fake.GetForegroundWindow.side_effect = None
    fake.GetForegroundWindow.return_value = 41
    assert native.paste(value, lambda:False) == 'changed'
    assert not shortcuts
    monkeypatch.setattr(pc_clipboard, 'sequence', lambda: 77)
    assert native.paste(value, lambda:False) == 'rich'
    assert shortcuts == [4]


def active(service, role='display'):
    receiver, connect, auth, _, inputs, _, _ = service
    setup(receiver)
    sock = connect()
    auth(sock, {'codec':'adaptive-v3'})
    send(sock, configured(role=role, display=role=='display'))
    until(sock, 'status')
    nonce, = receiver._mobile_sessions
    def paste(content, cancelled):
        assert not cancelled()
        inputs[0].events.append(content)
        return 'rich' if content.html else 'plain'
    inputs[0].paste = paste
    return sock, nonce


def channel(service, session):
    _, connect, auth, *_ = service
    sock = connect()
    auth(sock, dict(codec='paste-v1', session=session))
    return sock


def upload(sock, plain, html=b''):
    sock.sendall(struct.pack('!II', len(plain), len(html)) + plain + html)
    return receive(sock)[1]


def test_rich_paste_via_authenticated_tls_while_display_live(service):
    receiver, _, _, captures, inputs, _, path = service
    sock, nonce = active(service)
    with sock:
        with channel(service, nonce) as p:
            assert receive(p)[1] == {'type': 'paste'}
            assert upload(p, '手机🖋\n\t字'.encode(), '<strong>手机🖋</strong>'.encode())['result'] == 'rich'
        [content] = inputs[0].events
        assert content.unicode.decode('utf-16-le') == '手机🖋\r\n\t字\0'
        assert '<strong>手机🖋</strong>' in fragment(content.html)
        assert len(inputs) == len(captures) == 1
        assert '手机' not in (path/'office.log').read_text('utf8')
        send(sock, dict(type='stop'))


def test_controller_paste_failure_does_not_break_input_or_reuse_clipboard(service):
    sock, nonce = active(service, 'controller')
    inputs = service[4]
    with sock:
        with channel(service, nonce) as p:
            assert receive(p)[1] == {'type':'paste'}
            assert upload(p, b'a'*65536)['result'] == 'plain'
        with channel(service, nonce) as p:
            until(p,'paste')
            assert upload(p, b'\0')['result'] == 'invalid'
        def busy(*args):
            raise OSError('clipboard locked')
        inputs[0].paste = busy
        with channel(service, nonce) as p:
            until(p,'paste')
            assert upload(p, b'test')['result'] == 'failed'
        send(sock, dict(type='text', text='continuing'))
        deadline = time.monotonic()+2
        while len(inputs[0].events) < 2 and time.monotonic()<deadline:
            time.sleep(.005)
        assert inputs[0].events[-1] == dict(type='text', text='continuing')
        send(sock, dict(type='stop'))


def test_only_live_session_before_and_after_receiving_bytes(service):
    with channel(service, 'invalid') as p:
        assert receive(p)[1]['code'] == -4
    sock, nonce = active(service, 'controller')
    with sock, channel(service, nonce) as p:
        until(p,'paste')
        send(sock, dict(type='stop'))
        deadline = time.monotonic() + 2
        while nonce in service[0]._mobile_sessions and time.monotonic() < deadline:
            time.sleep(.005)
        assert nonce not in service[0]._mobile_sessions
        assert upload(p, b'do not paste')['code'] == -4
    with channel(service, nonce) as p:
        assert receive(p)[1]['code'] == -4
    assert service[4][0].events == []


def test_authorization_checked_again_before_writing(service):
    sock, nonce = active(service, 'controller')
    with sock, channel(service, nonce) as p:
        until(p,'paste')
        service[5](False)
        result = upload(p, b'private')
        assert result.get('result') == 'revoked' or result.get('code') == -4
        assert service[4][0].events == []
