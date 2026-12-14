"""HandyPC desktop → Files → desktop, using in-memory streams and a fake display."""
import asyncio
import json
import struct
from unittest.mock import AsyncMock, Mock

import pytest

from windows import file_transfer
from windows.office_budget import MediaBudget
from windows.office_server import ProtocolError, _StageFailure, _ViewSession
from windows.pc_pairing import Access, PcPairs
from windows.pc_share import OneSessionReceiver, ViewReceiver


def config(display=True, **changes):
    return dict(dict(type='config', role='display', width=1920, height=1080, display=display,
                     adapt=False, video=False, strategy='office', rate_kbps=1024), **changes)


def send(reader, value):
    body = b'J' + json.dumps(value).encode()
    reader.feed_data(struct.pack('!I', len(body)) + body)


def session(folder, *, files=True, control=False, split=None, file_scope='transfer'):
    key = bytes(range(32)).hex()
    PcPairs(folder)._store({}, key, 'test', Access())
    server = OneSessionReceiver(folder, 'unused', 'unused', selected=key,
                                scope=Access(files=files, control=control), file_scope=file_scope,
                                capture_factory=Mock(side_effect=AssertionError('unexpected capture')))
    display = AsyncMock()
    display.configure.return_value = dict(width=80, height=80, reason='disabled', adapted=False)
    view = _ViewSession(config(), display)
    view.pc_lease = server.pc_pairs.selected
    view.claim = server._viewer = object()
    view.split_control = split
    view.budget = MediaBudget()
    if split:
        view.split = Mock(blocked=False)
    return server, view


def media(server):
    """One synthetic picture per resumed display, using the real media state producer."""
    output = asyncio.Queue()
    encoder = AsyncMock()
    encoder.last_snapshot = {}
    encoder.encode.return_value = [(b'F', bytes(6))]
    encoder.policy = Mock()
    encoder.policy.settings.return_value = (30,)
    encoder.policy.delivery.return_value = (0, 0, False)
    first, second = Mock(), Mock()
    for capture in (first, second):
        capture.read = AsyncMock(return_value=(Mock(width=80, height=80), None))
    server.capture_factory = Mock(side_effect=[first, second])

    async def write(writer, lock, kind, value, queued=None, **options):
        if queued:
            queued()
        if kind == b'F':
            encoder.policy.can_capture.return_value = False
            output.put_nowait('frame')
        elif value['type'] == 'ready':
            output.put_nowait('ready')
        elif value['type'] == 'state':
            assert not value['adapted']
            encoder.policy.can_capture.return_value = value['display']
            output.put_nowait(value['display'])

    server._write = write
    return encoder, output, first, second


@pytest.mark.parametrize('control,split,file_scope', [
    (False, None, 'transfer'), (True, None, 'read'), (False, False, 'read'), (True, True, 'write')])
def test_pause_for_files_is_local_to_an_admitted_display_and_can_resume(
        tmp_path, monkeypatch, control, split, file_scope):
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (tmp_path, True)})

    async def scenario():
        server, view = session(tmp_path, control=control, split=split, file_scope=file_scope)
        worker = Mock() if control else None
        reader, ready = asyncio.StreamReader(), asyncio.Event()
        encoder, output, first, second = media(server)
        task = asyncio.create_task(server._inputs(reader, worker, ready, [0], encoder, view))
        frames = asyncio.create_task(server._frames_v2(None, None, encoder, asyncio.Event(), ready, view))

        async def expect(event):
            try:
                assert await asyncio.wait_for(output.get(), 2) == event
            finally:
                for job in (task, frames):
                    if job.done():
                        job.result()

        try:
            await expect('ready')
            await expect(True)
            await expect('frame')
            assert ready.is_set()
            send(reader, config(False))
            await expect(False)
            first.close.assert_called_once()
            if worker:
                worker.apply.assert_called_once_with({'type': 'stop'})
            assert server.allows(dict(type='key', code=65, down=True)) is control
            assert not server.allows(dict(type='pc_auth', codec='clipboard-v1'))

            # Opening two distinct file streams neither inherits pause permission nor ends the desktop.
            async def files(started, other_started):
                stream = asyncio.StreamReader()
                send(stream, {'type': 'roots'})
                reply = AsyncMock()
                ticket = server.file_grants.bind(view.pc_lease.public, 'files-v2')

                async def receive():
                    started.set()
                    await asyncio.wait_for(other_started.wait(), 2)
                    return await server._read(stream)

                await file_transfer.serve(tmp_path, stream, None, receive, reply,
                                          view.pc_lease.check, check_active=ticket.check, codec='files-v2',
                                          scope=ticket.scope, writable=ticket.writable)
                start, *roots, end = [call.args[0] for call in reply.await_args_list]
                assert start == dict(type='files', scope='transfer' if file_scope == 'transfer' else 'device',
                                     writable=file_scope != 'read')
                assert [row['id'] for row in roots] == (['transfer'] if file_scope == 'transfer' else ['transfer', 'V'])
                assert all(row['writable'] is (file_scope != 'read') for row in roots)
                assert end == dict(type='end', more=False)
                send(stream, config(False))
                with pytest.raises(ProtocolError):
                    await server._read(stream)

            a, b = asyncio.Event(), asyncio.Event()
            await asyncio.gather(files(a, b), files(b, a))
            assert not task.done() and not frames.done() and not server.done
            assert view.capture is None and server.capture_factory.call_count == 1
            send(reader, config())
            await expect(True)
            await expect('frame')
            assert view.generation == 2 and view.capture is second
            send(reader, {'type': 'stop'})
            await asyncio.wait_for(task, 2)
            assert not any(call.kwargs['enabled'] for call in view.display.configure.await_args_list)
            send(reader, config(False))
            with pytest.raises(ProtocolError):
                await server._read(reader)
            assert server.pc_pairs.require(view.pc_lease.public) == Access()
        finally:
            task.cancel()
            frames.cancel()
            await asyncio.gather(task, frames, return_exceptions=True)
            await view.close()

    asyncio.run(scenario())


@pytest.mark.parametrize('case', ['initial', 'view_only', 'control_only', 'unready', 'wrong_lease', 'wrong_view',
                                  'side', 'controller', 'resize', 'change_input'])
def test_pause_does_not_expand_the_grant(tmp_path, case):
    async def scenario():
        server, view = session(tmp_path, files=case not in ('view_only', 'control_only'),
                               control=case == 'control_only', split=False)
        assert not ViewReceiver(tmp_path, 'unused', 'unused').allows(config(False))
        reader, ready = asyncio.StreamReader(), asyncio.Event()
        if case != 'unready':
            ready.set()
        if case == 'wrong_lease':
            view.pc_lease = PcPairs(tmp_path).lease(view.pc_lease.public)
        if case == 'wrong_view':
            view.claim = object()
        changes = {'controller': {'role': 'controller'}, 'resize': {'adapt': True},
                   'change_input': {'input': True}}.get(case, {})
        send(reader, config(False, **changes))
        reader.feed_eof()
        with pytest.raises(ProtocolError):
            if case == 'initial':
                await server._read(reader)
            else:
                await server._inputs(reader, None, ready, [0], view=view, side=case == 'side')
        assert view.generation == 0 and view.config == config()

    asyncio.run(scenario())


def test_revoke_while_in_files_blocks_resume(tmp_path):
    async def scenario():
        server, view = session(tmp_path)
        reader, ready = asyncio.StreamReader(), asyncio.Event()
        ready.set()
        send(reader, config(False))
        task = asyncio.create_task(server._inputs(reader, None, ready, [0], view=view))
        try:
            await asyncio.wait_for(view.delivery_changed.wait(), 2)
        finally:
            if task.done():
                task.result()
        assert not view.config['display']
        PcPairs(tmp_path).remove(view.pc_lease.public.hex())
        send(reader, config())
        reader.feed_eof()
        with pytest.raises(_StageFailure) as denied:
            await task
        assert denied.value.stage == 'authorization' and not view.config['display']
        with pytest.raises(PermissionError):
            server.pc_pairs.lease(view.pc_lease.public)

    asyncio.run(scenario())


@pytest.mark.parametrize('split', [None, True], ids=['compatibility', 'separate-input'])
def test_keyboard_grant_can_switch_between_display_and_mouse_without_file_access(tmp_path, split):
    """The Android purposes menu may suspend the canvas even with Files disabled."""
    async def exercise():
        server, view = session(tmp_path, files=False, control=True, split=split)
        worker, reader, ready = Mock(), asyncio.StreamReader(), asyncio.Event()
        ready.set()
        send(reader, config(False))
        send(reader, config(True))
        reader.feed_eof()
        await server._inputs(reader, worker, ready, [0], view=view)
        assert view.generation == 2 and view.config == config()
        assert not server.allows(dict(type='pc_auth', codec='files-v2'))
        assert not server.allows(config(False), reader=reader)
        assert not server.allows(dict(type='pc_auth', codec='clipboard-v1'))
        assert worker.apply.call_count == 2

    asyncio.run(exercise())
