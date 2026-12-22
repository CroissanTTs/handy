"""A-007. Disposable loopback TLS sessions and a synthetic Win32 clipboard only."""
import asyncio
from contextlib import closing
import ctypes as c
import json
import struct
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import configured, setup
from tests.test_pc_permissions import scoped, change
from tests.test_pc_remote import wait_for
from tests.test_pc_split_host import connect, display
from windows import mobile_clipboard, pc_clipboard, pc_pairing
from windows.mobile_clipboard_win32 import Desktop
from windows.pc_desktop import ReceiverFeatures


ACCESS = pc_pairing.Access(control=True, files=True, clipboard=True)
MESSAGE = dict(type='styled', text='前😀后', runs=[dict(start=1, length=2, style=7)])
FEATURE = 'clipboard-runs-v1'


@pytest.fixture
def memory(monkeypatch):
    user, kernel = Mock(), Mock()
    state = SimpleNamespace(user=user, kernel=kernel, number=10, pending={}, formats={}, data={},
                            fail=None, before_commit=lambda:None)
    user.RegisterClipboardFormatW.side_effect = lambda name: state.formats.setdefault(name, 49152+len(state.formats))
    user.GetClipboardSequenceNumber.side_effect = lambda: state.number
    user.IsClipboardFormatAvailable.side_effect = lambda fmt: fmt in state.data
    user.GetClipboardData.side_effect = AssertionError('unexpected read of clipboard content')
    user.GetForegroundWindow.side_effect = AssertionError('unexpected focus check')
    user.SendMessageTimeoutW.side_effect = AssertionError('unexpected input')
    user.CreateWindowExW.return_value = 42
    user.OpenClipboard.return_value = 1

    def allocate(mode, size):
        handle = len(state.pending) + 1
        state.pending[handle] = c.create_string_buffer(size)
        return handle

    def unlock(handle):
        if len(state.pending) == 5:
            state.before_commit()

    def clear():
        state.number += 1
        state.data.clear()
        return 1

    def publish(fmt, handle):
        if fmt == state.formats.get(state.fail, state.fail):
            return 0
        state.data[fmt] = state.pending.pop(handle).raw
        return handle

    kernel.GlobalAlloc.side_effect = allocate
    kernel.GlobalLock.side_effect = lambda handle:c.addressof(state.pending[handle])
    kernel.GlobalUnlock.side_effect = unlock
    kernel.GlobalFree.side_effect = state.pending.pop
    user.EmptyClipboard.side_effect = clear
    user.SetClipboardData.side_effect = publish
    state.desktop = Desktop(user, kernel, sleep=lambda _:None)
    board = mobile_clipboard.Clipboard(state.desktop)
    monkeypatch.setattr(mobile_clipboard, '_local', lambda:board)
    state.write_text = pc_clipboard.clipboard
    legacy = Mock(side_effect=AssertionError('legacy fallback'))
    monkeypatch.setattr(pc_clipboard, 'clipboard', legacy)
    yield state
    assert not state.pending
    assert not user.GetClipboardData.called and not user.GetForegroundWindow.called
    assert not user.SendMessageTimeoutW.called and not legacy.called


def channel(service, peer):
    return connect(service, peer, negotiate=False, request_codec='clipboard-v1')[0]


def request(service, peer, note):
    with closing(channel(service, peer)) as link:
        assert receive(link) == (b'J', {'type':'clipboard'})
        send(link, note)
        return receive(link)[1]


def test_utf16_indices_original_text_and_local_format_only():
    text = '一\r\nA😀e\u0301 <a href="file://x">&'
    data = pc_clipboard.styled_value(dict(type='styled', text=text, runs=[
        dict(start=0, length=1, style=1), dict(start=3, length=1, style=2),
        dict(start=4, length=2, style=4), dict(start=6, length=2, style=7)]))
    assert data.unicode.decode('utf-16-le') == text+'\0'
    fragment = mobile_clipboard._fragment(data.html).decode()
    assert '<b>一</b>' in fragment and '<i>A</i>' in fragment
    assert '<u>😀</u>' in fragment and '<b><i><u>e\u0301</u></i></b>' in fragment
    assert '<a ' not in fragment and '&lt;a ' in fragment and '&amp;' in fragment
    text = '😀'*4096
    runs = [dict(start=2*i, length=2, style=1+i%7) for i in range(128)]
    assert pc_clipboard.styled_value(dict(type='styled', text=text, runs=runs)).html


@pytest.mark.parametrize('note', [
    dict(MESSAGE, url='https://example.invalid'), dict(MESSAGE, type='text'), dict(MESSAGE, text=None),
    dict(MESSAGE, text=''), dict(MESSAGE,text='ab\0c'), dict(MESSAGE,text='😀'*4096+'X'),
    dict(MESSAGE, text='\ud800'), dict(MESSAGE,runs=[]), dict(MESSAGE,runs=None),
    dict(MESSAGE, runs=[dict(start=i,length=1,style=1) for i in range(129)],text='x'*129),
    dict(MESSAGE,runs=[1]), dict(MESSAGE,runs=[dict(start=0,length=1)]),
    dict(MESSAGE,runs=[dict(start=0,length=1,style=1,href='x')]),
    dict(MESSAGE,runs=[dict(start=1,length=2,style=3),dict(start=1,length=2,style=6)]),
    dict(MESSAGE,runs=[dict(start=3,length=1,style=1),dict(start=0,length=1,style=1)]),
] + [dict(MESSAGE,runs=[dict(start=a,length=b,style=s)]) for a,b,s in (
    (1,1,1),(2,1,1),(0,2,1),(-1,1,1),(3,2,1),(0,0,1),(0,-1,1),(False,1,1),
    (0,True,1),(0,1,True),(0.0,1,1),(0,1.0,1),(0,1,1.0),(0,1,8),(0,1,0),(0,1,-1))])
def test_reject_unknown_malformed_overlapping_and_split_surrogates(note):
    with pytest.raises(ValueError):
        pc_clipboard.styled_value(note)


def test_styled_wire_boundary_and_duplicate_object_fields():
    from windows.office_server import OfficeReceiver, ProtocolError

    async def read(raw):
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack('!I',len(raw)+1)+b'J'+raw)
        return await OfficeReceiver._read(None, reader)

    body = json.dumps(MESSAGE, ensure_ascii=False).encode().ljust(32768)
    assert asyncio.run(read(body)) == MESSAGE
    for raw in (body+b' ', b'{"type":"styled","runs":[],"runs":[],"text":"x"}',
                b'{"type":"styled","text":"x","runs":[{"style":1,"style":2}]}'):
        with pytest.raises(ProtocolError):
            asyncio.run(read(raw))


def test_styled_requires_an_explicit_capability_even_if_text_is_authorized(memory):
    replies = []
    async def send_note(value):
        replies.append(value)
    async def receive_note():
        return MESSAGE
    asyncio.run(pc_clipboard.serve(None, None, receive_note, send_note, lambda:None))
    assert replies == [{'type':'clipboard'}, {'type':'error','code':-8}]
    assert not memory.user.OpenClipboard.called


def test_revoke_while_old_owner_handles_empty_clipboard_stops_all_new_content(memory):
    # EmptyClipboard can wait for the previous owner before it returns.
    def check():
        if memory.number != 10:
            raise PermissionError()
    with pytest.raises(PermissionError):
        pc_clipboard._write_styled(pc_clipboard.styled_value(MESSAGE), check)
    assert not memory.user.SetClipboardData.called and not memory.data


def fake_text_publisher(memory, monkeypatch):
    # Keep the real text writer and its context propagation, replacing every OS handle.
    def library(name, **kwargs):
        return {'user32': memory.user, 'kernel32': memory.kernel}[name]
    monkeypatch.setattr(pc_clipboard, 'c', SimpleNamespace(**{**vars(c), 'WinDLL': library}))
    monkeypatch.setattr(pc_clipboard, 'clipboard', memory.write_text)


@pytest.mark.parametrize('revoke', [True, False])
def test_plain_text_checks_same_viewer_after_empty_and_before_receipt(memory, monkeypatch, revoke):
    fake_text_publisher(memory, monkeypatch)
    replies = []

    async def receive_note():
        return dict(type='text', text='文字 🖱\n下一行')

    async def send_note(value):
        replies.append(value)

    async def run():
        await pc_clipboard.serve(None, None, receive_note, send_note, lambda: None,
                                 authorize_styled=lambda: not revoke or memory.number == 10)
        assert pc_clipboard._incoming_text_guard.get() is None

    asyncio.run(run())
    assert not memory.pending
    if revoke:
        assert not memory.user.SetClipboardData.called and not memory.data
        assert replies == [dict(type='clipboard'), dict(type='error', code=-9)]
    else:
        assert memory.data == {13: '文字 🖱\r\n下一行\0'.encode('utf-16-le')}
        assert replies == [dict(type='clipboard'), dict(type='done')]


_BLOCK = '  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n'


@pytest.mark.parametrize('text', [
    pytest.param(_BLOCK, id='mixed'),
    pytest.param('\n' * 2, id='blank-only'),
    pytest.param('\t \n\n\n  \t', id='blanks-tabs'),
    pytest.param('\n' * 8 + '\t' + '\r\n' * 8, id='eight'),
    pytest.param('\n' * 8000, id='dense'),
    pytest.param('　 \r\n' + _BLOCK * 220 + '\r　 ', id='spaces'),
    pytest.param(' ' * (16_383 - len(_BLOCK.encode())) + _BLOCK, id='below'),
    pytest.param(' ' * (16_384 - len(_BLOCK.encode())) + _BLOCK, id='exact'),
    pytest.param('🙂' * 4096, id='emoji-limit'),
])
def test_apple_plain_packet_to_windows_retains_whitespace_once(memory, monkeypatch, text):
    """Synthetic PCClipboardValue envelope, real parser, fake Windows handles."""
    from windows.office_server import OfficeReceiver
    fake_text_publisher(memory, monkeypatch)
    replies, parsed = [], []

    async def receive_note():
        raw = json.dumps(dict(type='text', text=text), ensure_ascii=False, separators=(',', ':')).encode()
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack('!I', len(raw) + 1) + b'J' + raw)
        note = await OfficeReceiver._read(None, reader)
        parsed.append(note['text'].encode())
        return note

    async def send_note(note):
        replies.append(note)

    asyncio.run(pc_clipboard.serve(None, None, receive_note, send_note, lambda: None, authorize_styled=lambda: True))
    assert parsed == [text.encode()]
    assert replies == [dict(type='clipboard'), dict(type='done')]
    assert memory.user.SetClipboardData.call_count == 1
    expected = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\r\n')
    assert memory.data == {13: (expected + '\0').encode('utf-16-le')}


def test_styled_offsets_remain_in_original_utf16_across_lf_and_emoji():
    value = pc_clipboard.styled_value(dict(type='styled', text='甲\n\n🙂\r\n\t  ',
                                          runs=[dict(start=3, length=2, style=1)]))
    assert value.unicode.decode('utf-16-le') == '甲\r\n\r\n🙂\r\n\t  \0'
    assert '甲\n\n<b>🙂</b>\r\n\t  ' in mobile_clipboard._fragment(value.html).decode()


@pytest.mark.parametrize('text', [
    pytest.param('a' * 16381 + '🙂', id='emoji-crossing-limit'),
    pytest.param('a' * 16382 + '甲', id='chinese-crossing-limit'),
    pytest.param('\n' * 16384, id='encoded-overflow'),
])
def test_unrepresentable_text_does_not_change_windows_or_ack(memory, monkeypatch, text):
    fake_text_publisher(memory, monkeypatch)
    memory.data[13] = b'old synthetic value'
    replies = []

    async def receive_note():
        return dict(type='text', text=text)

    async def send_note(note):
        replies.append(note)

    asyncio.run(pc_clipboard.serve(None, None, receive_note, send_note, lambda: None, authorize_styled=lambda: True))
    assert replies == [dict(type='clipboard'), dict(type='error', code=-9)]
    assert memory.data == {13: b'old synthetic value'}
    assert not memory.user.OpenClipboard.called and not memory.user.SetClipboardData.called


@pytest.mark.parametrize('case', ['files', 'revoked', 'cancelled', 'extra_field', 'no_display'])
def test_android_text_read_never_falls_through_to_file_transfer(memory, monkeypatch, case):
    fake_text_publisher(memory, monkeypatch)
    memory.data.update({15: b'synthetic selection', 13: b'must not read this either'})
    waiting, resume = threading.Event(), threading.Event()
    replies = []

    def open_clipboard(_):
        waiting.set()
        if case == 'cancelled':
            assert resume.wait(3)
        return 1

    memory.user.OpenClipboard.side_effect = open_clipboard

    async def receive_note():
        return dict(type='get_text', path='ignored') if case == 'extra_field' else dict(type='get_text')

    async def send_note(note):
        replies.append(note)

    async def run():
        guard = None if case == 'no_display' else lambda: case != 'revoked' or not waiting.is_set()
        task = asyncio.create_task(pc_clipboard.serve(
            None, None, receive_note, send_note, lambda: None, authorize_styled=guard))
        if case != 'cancelled':
            await task
            return
        try:
            assert await asyncio.to_thread(waiting.wait, 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            resume.set()

    asyncio.run(run())
    expected = [dict(type='clipboard')]
    if case != 'cancelled':
        expected.append(dict(type='error', code=-8 if case in ('revoked', 'no_display') else -9))
    assert replies == expected
    assert waiting.is_set() == (case not in ('extra_field', 'no_display'))
    assert memory.user.IsClipboardFormatAvailable.called == (case == 'files')
    assert not memory.user.GetClipboardData.called and not memory.user.EmptyClipboard.called
    assert not memory.user.SetClipboardData.called


def test_copy_does_not_send_oversized_json_to_apple(monkeypatch):
    replies = []
    monkeypatch.setattr(pc_clipboard, 'clipboard', lambda: '\r\n' * 8192)

    async def receive_note():
        return dict(type='get')

    async def send_note(note):
        replies.append(note)

    asyncio.run(pc_clipboard.serve(None, None, receive_note, send_note, lambda: None))
    assert replies == [dict(type='clipboard'), dict(type='error', code=-9)]


@pytest.mark.parametrize('mode', ['exact', 'publish_failed', 'over_limit', 'resized'])
def test_apple_clipboard_v1_to_win32_with_synthetic_target(service, memory, monkeypatch, mode):
    """Emulate Apple PCClipboard + PCKeys on loopback. No Apple runtime or native input."""
    setup(service[0])
    monkeypatch.setattr(pc_pairing, 'WINDOWS_NAME_PREFIX', '')
    monkeypatch.setattr(pc_pairing, 'windows_name', lambda: 'Handy Apple')
    fake_text_publisher(memory, monkeypatch)
    peer = scoped(service, ACCESS)
    screen, session, features = display(service, peer)
    assert {'input', 'clipboard-v1'} <= features
    with closing(screen), closing(connect(service, peer, session=session)[0]) as side:
        assert receive(side)[1] == {'type':'input_ready'}
        target, = service[4]
        applied, sink = target.apply, []

        def key(event):
            if event == dict(type='key', code=86, down=True):
                sink.append(memory.data[13])
            applied(event)

        monkeypatch.setattr(target, 'apply', key)
        memory.data[13] = b'old synthetic content'
        if mode == 'publish_failed':
            memory.fail = 13
        body = '\n' * 8000 + _BLOCK
        source = ' ' * (16_384 - len(body.encode())) + body
        if mode == 'over_limit':
            # Deliberately exceed the raw limit inside a still-valid JSON frame.
            source = 'x' * 16381 + '🙂'
        with closing(channel(service, peer)) as link:
            assert receive(link) == (b'J', dict(type='clipboard'))
            if mode == 'resized':
                send(screen, configured(role='display', display=True, width=96, adapt=True))
                assert until(screen, 'state')['adapted']
            raw = json.dumps(dict(type='text', text=source), ensure_ascii=False, separators=(',', ':')).encode()
            link.sendall(struct.pack('!I', len(raw) + 1) + b'J' + raw)
            reply = receive(link)[1]
        assert not sink and not target.events
        if mode != 'exact':
            assert reply['type'] == 'error' and reply['code'] == (-8 if mode == 'resized' else -9)
            if mode != 'publish_failed':
                assert not memory.user.EmptyClipboard.called
            return
        assert reply == dict(type='done') and memory.user.SetClipboardData.call_count == 1
        chord = [(17, True), (86, True), (86, False), (17, False)]
        for code, down in chord:
            send(side, dict(type='key', code=code, down=down))
        wait_for(lambda: len(target.events) >= len(chord))
        assert [(e['code'], e['down']) for e in target.events] == chord
        expected = source.replace('\r\n', '\n').replace('\n', '\r\n') + '\0'
        assert sink == [expected.encode('utf-16-le')]


@pytest.mark.parametrize('plain', [False, True])
def test_cancelled_task_does_not_write_after_native_lock_becomes_available(memory, monkeypatch, plain):
    if plain:
        fake_text_publisher(memory, monkeypatch)
    waiting, resume = threading.Event(), threading.Event()
    replies = []
    def wait_for_clipboard(_):
        waiting.set()
        assert resume.wait(3)
        return 1
    memory.user.OpenClipboard.side_effect = wait_for_clipboard
    async def receive_note():
        return dict(type='text', text='typing') if plain else MESSAGE
    async def send_note(value):
        replies.append(value)
    async def run():
        task = asyncio.create_task(pc_clipboard.serve(
            None, None, receive_note, send_note, lambda:None, authorize_styled=lambda:None))
        try:
            assert await asyncio.to_thread(waiting.wait, 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            resume.set()
    asyncio.run(run())
    assert not memory.user.EmptyClipboard.called
    assert replies == [{'type':'clipboard'}]


@pytest.mark.parametrize('failure', [None, 'HTML Format', 'CanIncludeInClipboardHistory', 13])
def test_v4_styles_published_once_privately_or_fail_without_plain_fallback(service, memory, failure):
    setup(service[0])
    peer = scoped(service, ACCESS)
    screen, session, features = display(service, peer)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as side:
        assert receive(side)[1] == {'type':'input_ready'}
        assert {'clipboard-v1',FEATURE,'input','input-v1'} <= features
        memory.fail = failure
        assert request(service, peer, dict(MESSAGE,runs=[])) == {'type':'error','code':-9}
        assert not memory.user.OpenClipboard.called
        result = request(service, peer, MESSAGE)
        if failure:
            assert result == {'type':'error','code':-9}
            assert not memory.data
            if failure != 13:
                assert not any(call.args[0] == 13 for call in memory.user.SetClipboardData.call_args_list)
        else:
            assert result == {'type':'done'} and memory.user.EmptyClipboard.call_count == 1
            assert memory.data[13].decode('utf-16-le') == MESSAGE['text']+'\0'
            assert memory.formats['HTML Format'] in memory.data
            for flag in ('ExcludeClipboardContentFromMonitorProcessing', 'CanUploadToCloudClipboard',
                         'CanIncludeInClipboardHistory'):
                assert memory.data[memory.formats[flag]] == bytes(4)
            # A different reader must reject even without a cached write sequence.
            reader = mobile_clipboard.Clipboard(memory.desktop)
            assert reader.read(memory.number, authorize=lambda:None, cancelled=lambda:False) is None
        assert not service[4][0].events


@pytest.mark.parametrize('allowed,interactive', [(False,True),(True,False)])
def test_no_extra_grant_on_readonly_display_or_without_clipboard(service, memory, allowed, interactive):
    setup(service[0])
    peer = scoped(service, ACCESS if allowed else pc_pairing.Access(control=True, files=True))
    screen, session, features = display(service, peer, control=interactive)
    with closing(screen), closing(channel(service, peer)) as link:
        assert not features.intersection({'clipboard-v1',FEATURE})
        assert receive(link)[1]['code'] == -8
        assert not memory.user.OpenClipboard.called


def test_controller_role_cannot_open_a_clipboard_without_a_display(service, memory):
    setup(service[0])
    peer = scoped(service, ACCESS)
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as controller:
        send(controller, configured(role='controller', display=False))
        features = until(controller, 'ready')['capabilities']
        assert not {'clipboard-v1',FEATURE}.intersection(features)
        with closing(channel(service, peer)) as link:
            assert receive(link)[1]['code'] == -8
        assert not memory.user.OpenClipboard.called


@pytest.mark.parametrize('operation', [MESSAGE, {'type': 'get_text'}], ids=['styled', 'text-read'])
def test_previously_opened_styled_channel_cannot_write_across_resize(service, memory, operation):
    setup(service[0])
    peer = scoped(service, ACCESS)
    screen, session, _ = display(service, peer)
    with closing(screen), closing(connect(service, peer, session=session)[0]) as side:
        assert receive(side)[1] == {'type':'input_ready'}
        with closing(channel(service, peer)) as link:
            assert receive(link)[1] == {'type':'clipboard'}
            send(screen, configured(role='display', display=True, width=96, adapt=True))
            assert until(screen, 'state')['adapted']
            send(link, operation)
            assert receive(link)[1]['code'] == -8
        assert not memory.user.OpenClipboard.called


def test_require_ready_input_and_recheck_revocation_at_native_commit(service, memory):
    setup(service[0])
    peer = scoped(service, ACCESS)
    screen, session, features = display(service, peer)
    with closing(screen):
        assert request(service, peer, {'type': 'get_text'})['code'] == -8
        assert request(service, peer, MESSAGE)['code'] == -8
        assert not memory.user.OpenClipboard.called
        with closing(connect(service, peer, session=session)[0]) as side:
            assert receive(side)[1] == {'type':'input_ready'}
            memory.before_commit = lambda: change(service, pc_pairing.Access(control=True, files=True))
            assert request(service, peer, MESSAGE)['code'] == -8
            assert not memory.user.EmptyClipboard.called


@pytest.mark.parametrize('operation', [MESSAGE, {'type': 'get_text'}], ids=['styled', 'text-read'])
def test_only_confirmed_live_desktop_can_set_styles_on_v3(service, memory, operation):
    setup(service[0])
    peer = scoped(service, ACCESS)
    with closing(connect(service, peer, negotiate=False, request_codec='adaptive-v3')[0]) as screen:
        send(screen, configured(role='display', display=True))
        caps = until(screen,'ready')
        assert ReceiverFeatures(caps).supports('clipboard-v1')
        assert FEATURE in caps['capabilities']
        until(screen,'state')
        assert receive(screen)[0] in (b'F',b'V')
        assert request(service, peer, MESSAGE) == {'type':'done'}
        with closing(channel(service, peer)) as stale:
            assert receive(stale)[1] == {'type':'clipboard'}
            screen.close()
            wait_for(lambda: service[0].pc_viewer is None)
            send(stale, operation)
            assert receive(stale)[1]['code'] == -8
        assert memory.user.EmptyClipboard.call_count == 1


@pytest.mark.parametrize('step', ['allocated', 'cleared', 'success'])
def test_cancelled_shortcut_never_publishes_after_a_native_delay(memory, monkeypatch, step):
    from contextlib import nullcontext
    import threading
    fake_text_publisher(memory, monkeypatch)
    channel = Mock()
    channel.receive.return_value = dict(type='text', text='未确认')
    peer = SimpleNamespace(cancelled=threading.Event(), connect=lambda _: nullcontext(channel))
    if step == 'allocated':
        memory.kernel.GlobalUnlock.side_effect = lambda _: peer.cancelled.set()
    if step == 'cleared':
        empty = memory.user.EmptyClipboard.side_effect
        def during_clear():
            result = empty()
            peer.cancelled.set()
            return result
        memory.user.EmptyClipboard.side_effect = during_clear
    before = memory.number
    if step == 'success':
        assert pc_clipboard.exchange(peer, False, None, text_sequence=before) == before + 1
        assert memory.user.SetClipboardData.called
    else:
        with pytest.raises((ValueError, PermissionError)):
            pc_clipboard.exchange(peer, False, None, text_sequence=before)
        assert not memory.user.SetClipboardData.called
        assert memory.user.EmptyClipboard.called == (step == 'cleared')
