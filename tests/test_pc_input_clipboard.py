"""Signed loopback and memory-only clipboard checks for the split PC input stream."""
import asyncio
from contextlib import closing, contextmanager
import json
import struct
import threading
import uuid

import pytest

from tests.test_office_server import service, send, until
from tests.test_office_session_v3 import setup
from tests.test_pc_permissions import scoped, change
from tests.test_pc_remote import wait_for
from tests.test_pc_split_host import connect, display
from windows import office_server, pc_clipboard, pc_pairing, pc_share


FULL = pc_pairing.Access(control=True, files=True, clipboard=True)
MARK = '  test-移动端\t👋\r\n\n\n e\u0301  '
TOKEN = '4238d4aa-896c-4ca1-a9a6-d4a12e297631'


def request(text=MARK, token=TOKEN):
    return dict(type='clipboard_write', id=token, text=text)


def encoded(message, extra=b''):
    body = json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode() + extra
    return struct.pack('!I', len(body) + 1) + b'J' + body


def decode(data):
    async def parse():
        reader = asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        return await office_server.OfficeReceiver._read(None, reader)
    return asyncio.run(parse())


@pytest.mark.parametrize('message', [
    request(''), request('a\0b'), request(42), request(None), request('🙂' * 1024 + '!'),
    request(token=42), request(token=TOKEN.replace('-', '')), request(token='none'),
    dict(request(), attachment='file'), dict(request(), runs=[]), dict(request(), html=''),
    dict(type='clipboard_write', id=TOKEN), dict(type='clipboard_write', text=MARK),
])
def test_input_write_is_a_strict_uuid_and_bounded_plain_text(message):
    with pytest.raises(office_server.ProtocolError):
        decode(encoded(message))


def test_body_limit_is_measured_on_the_raw_payload():
    value = request('🙂' * 1024, TOKEN.upper())
    raw = encoded(value)
    assert decode(raw) == value
    padding = b' ' * (8192 - len(raw) + 5)
    assert decode(encoded(value, padding)) == value
    with pytest.raises(office_server.ProtocolError):
        decode(encoded(value, padding + b' '))
    for replacement in (b'{"text":"a",', b'{"text":"b","text":"a",'):
        duplicate = raw[:5] + replacement + raw[6:]
        with pytest.raises(office_server.ProtocolError):
            decode(struct.pack('!I', len(duplicate) - 4) + duplicate[4:])
    # The independent editor protocol has its own larger envelope.
    assert decode(encoded(dict(type='text', text='a' * 16000)))['text'] == 'a' * 16000


@contextmanager
def active(service, monkeypatch, writer):
    host = service[0]
    setup(host)
    monkeypatch.setattr(pc_clipboard, 'clipboard', writer)
    host._input_clipboard_enabled = True
    host._desktop_available = lambda: True
    peer = scoped(service, FULL)
    screen, session, features = display(service, peer)
    with closing(screen):
        assert {'input', 'input-v1', 'clipboard-v1', 'clipboard-input-v1'} <= features
        with closing(connect(service, peer, session=session)[0]) as side:
            until(side, 'input_ready')
            yield host, peer, screen, side


def expect(side, result, token=TOKEN):
    assert until(side, 'clipboard_result') == dict(type='clipboard_result', id=token, result=result)


@pytest.mark.parametrize('enabled,control,grant', [
    (False, True, FULL), (True, False, FULL), (True, True, pc_pairing.Access(control=True, files=True))
])
def test_not_offered_outside_a_regular_authorized_split_desktop(service, monkeypatch, enabled, control, grant):
    host = service[0]
    setup(host)
    writes = []
    monkeypatch.setattr(pc_clipboard, 'clipboard', writes.append)
    host._input_clipboard_enabled = enabled
    host._desktop_available = lambda: True
    peer = scoped(service, grant)
    screen, session, caps = display(service, peer, control=control)
    with closing(screen):
        assert 'clipboard-input-v1' not in caps
        if control:
            with closing(connect(service, peer, session=session)[0]) as side:
                until(side, 'input_ready')
                send(side, request())
                assert until(side, 'error')['code'] < 0
    assert not writes
    assert not pc_share.ViewReceiver.allow_input_clipboard
    assert not pc_share.OneSessionReceiver.allow_input_clipboard


def test_display_stream_cannot_write_even_with_a_valid_clipboard_grant(service, monkeypatch):
    writes = []
    with active(service, monkeypatch, writes.append) as (_, _, screen, side):
        send(screen, request())
        assert until(screen, 'error')['code'] < 0
    assert not writes


def test_serialized_ack_preserves_bytes_and_never_generates_its_own_keystroke(service, monkeypatch):
    written = []

    def publish(text):
        pc_clipboard._incoming_text_guard.get()()
        written.append(text.encode())

    with active(service, monkeypatch, publish) as (host, _, _, side):
        for text in (MARK, '🙂' * 1024):
            token = str(uuid.uuid4()).upper()
            side.sendall(encoded(request(text, token)))
            expect(side, 'ok', token)
        assert written == [MARK.encode(), ('🙂' * 1024).encode()]
        assert not service[4][0].events
    wait_for(lambda: not host._split_sessions)
    log = (host.data / 'office.log').read_bytes()
    assert MARK.encode() not in log and token.encode() not in log and b'test-' not in log


def test_next_input_write_after_receipt_does_not_wait_for_previous_drain(service, monkeypatch):
    """The client can receive an ACK before the host coroutine resumes."""
    original_submit = office_server._InputClipboard.submit
    original_reply = office_server._InputClipboard.reply
    second_submitted = threading.Event()
    written = []

    async def submit(channel, request):
        await original_submit(channel, request)
        if request['id'] != TOKEN:
            second_submitted.set()

    async def reply(channel, token, result):
        await original_reply(channel, token, result)
        if token == TOKEN:
            assert await asyncio.to_thread(second_submitted.wait, 3)

    monkeypatch.setattr(office_server._InputClipboard, 'submit', submit)
    monkeypatch.setattr(office_server._InputClipboard, 'reply', reply)
    with active(service, monkeypatch, written.append) as (_, _, _, side):
        send(side, request())
        expect(side, 'ok')
        second = str(uuid.uuid4())
        send(side, request('第二次', second))
        expect(side, 'ok', second)
        assert second_submitted.is_set() and written == [MARK, '第二次']
        assert not service[4][0].events


def test_reject_locked_reviewing_busy_and_failed_writes_without_dropping_input(service, monkeypatch):
    written = []

    def publish(text):
        written.append(text)
        raise OSError('synthetic owner is busy')

    with active(service, monkeypatch, publish) as (host, peer, _, side):
        host._desktop_available = lambda: False
        send(side, request())
        expect(side, 'denied')
        host._desktop_available = lambda: True
        host.file_grants.reviewing.set()
        try:
            send(side, request())
            expect(side, 'denied')
        finally:
            host.file_grants.reviewing.clear()
        with closing(connect(service, peer, negotiate=False, request_codec='clipboard-v1')[0]) as other:
            until(other, 'clipboard')
            send(side, request())
            expect(side, 'denied')
            send(other, dict(type='finish'))
            until(other, 'done')
        wait_for(lambda: host._pc_clipboard_owner is None)
        assert not written
        send(side, request())
        expect(side, 'failed')
        assert written == [MARK]
        send(side, dict(type='key', code=65, down=True))
        wait_for(lambda: service[4][0].events)


@pytest.mark.parametrize('race', ['lock', 'revoke', 'disconnect', 'retire'])
def test_stalled_native_write_does_not_block_input_or_outlive_its_generation(service, monkeypatch, race):
    entered, proceed, finished = threading.Event(), threading.Event(), threading.Event()
    written = []

    def publish(text):
        try:
            entered.set()
            assert proceed.wait(5)
            pc_clipboard._incoming_text_guard.get()()
            written.append(text)
        finally:
            finished.set()

    with active(service, monkeypatch, publish) as (host, peer, _, side):
        send(side, request())
        assert entered.wait(3)
        try:
            send(side, dict(type='move_abs', x=10, y=12))
            wait_for(lambda: any(v['type'] == 'move_abs' for v in service[4][0].events))
            second = str(uuid.uuid4())
            send(side, request('later', second))
            expect(side, 'denied', second)
            with closing(connect(service, peer, negotiate=False, request_codec='clipboard-v1')[0]) as other:
                assert until(other, 'error')['code'] == -8
            if race == 'revoke':
                change(service, pc_pairing.Access(control=False))
            elif race == 'disconnect':
                side.close()
                wait_for(lambda: not host._split_sessions)
            elif race == 'lock':
                host._desktop_available = lambda: False
            else:
                host._pc_clipboard_view.worker.retired.set()
        finally:
            proceed.set()
        assert finished.wait(2)
        if race in ('lock', 'retire'):
            expect(side, 'denied')
    assert not written
