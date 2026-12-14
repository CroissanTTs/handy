"""PC ALPN negotiation and per-window channel isolation. Local generated TLS only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import socket
import threading

import pytest

from tests.test_office_server import service
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import approved, setup_display, wait_for
from windows import pc_client, pc_pairing
from windows.pc_client import Peer, PeerError, transient
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration
from windows.office_input_queue import LatestInputQueue


@contextmanager
def running(desk, config=None):
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, config or configuration('office'))
        try:
            wait_for(lambda: task.done() or not desk.frames.empty())
            if task.done():
                task.result()
            assert desk.presented(desk.frames.get(timeout=2)[0])
            yield task
        finally:
            desk.peer.cancel()
    assert desk.wake is None and desk.input_wake is None


def record_requests(receiver, monkeypatch):
    requests = []
    original = receiver._read

    async def capture(reader, *args, **kwargs):
        event = await original(reader, *args, **kwargs)
        # Preserve the wire fields before the server consumes optional config extensions.
        requests.append((reader, dict(event)))
        return event

    monkeypatch.setattr(receiver, '_read', capture)
    return requests


def test_bound_input_keeps_working_during_blocked_media_and_releases_on_drop(service, monkeypatch):
    host, _, _, _, inputs, *_ = service
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True)
    requests = record_requests(host, monkeypatch)
    stalled, resume = threading.Event(), threading.Event()
    original = host._media_drain

    async def block(writer, deadline, typ, total, queued, started):
        await original(writer, deadline, typ, total, queued, started)
        if total == queued and not stalled.is_set():
            stalled.set()
            while not resume.is_set():
                await asyncio.sleep(.005)

    monkeypatch.setattr(host, '_media_drain', block)
    with running(desk) as task:
        try:
            assert stalled.wait(2) and desk.split_input
            auth = [(r, v) for r, v in requests if v['type'] == 'pc_auth']
            assert [v['codec'] for _, v in auth] == ['adaptive-v4', 'input-v1']
            (primary, screen), (secondary, keys) = auth
            assert primary is not secondary and screen['key'] == keys['key']
            assert keys['session'] in host._split_sessions
            first = next(v for r, v in requests if r is primary and v['type'] == 'config')
            assert first['input'] is True and first['tile_codec'] == 'dict-v1' and desk.dict_tiles
            assert desk.send_actions([dict(type='key', code=65, down=True),
                                      dict(type='key', code=65, down=False)])
            held = dict(type='button', button=1, down=True)
            desk.send(held)
            wait_for(lambda: inputs and len(inputs[0].events) == 3)
            assert inputs[0].events[-1] == held
            desk.send(configuration('auto'))
            wait_for(lambda: sum(v['type'] == 'config' for _, v in requests) == 2)
            assert all(r is secondary for r, v in requests if v['type'] in ('key', 'button'))
            assert all(r is primary for r, v in requests if v['type'] in ('ack', 'config'))
            assert not task.done() and not resume.is_set()
            side = desk.peer.input_peer
            socket.socket.shutdown(side.sock, socket.SHUT_RDWR)
            with pytest.raises((PeerError, OSError)):
                task.result(timeout=3)
        finally:
            resume.set()
    wait_for(lambda: inputs[0].events[-1] == dict(held, down=False))
    wait_for(lambda: not host._split_sessions)
    assert side.sock.fileno() < 0 and desk.peer.cancelled.is_set()


def test_alpn_absent_signs_v3_once_and_never_adds_split_fields(request, monkeypatch):
    from windows.office_server import OfficeReceiver
    monkeypatch.setattr(OfficeReceiver, 'pc_split', False)
    service = request.getfixturevalue('service')
    host, _, _, _, inputs, *_ = service
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True)
    requests = record_requests(host, monkeypatch)
    with running(desk):
        desk.send(dict(type='text', text='synthetic'))
        wait_for(lambda: inputs and inputs[0].events)
        assert not desk.split_input and desk.peer.input_peer is None
        assert [v['codec'] for _, v in requests if v['type'] == 'pc_auth'] == ['adaptive-v3']
        assert all('input' not in v for _, v in requests if v['type'] == 'config')
        assert len({r for r, _ in requests}) == 1


def test_view_only_never_binds_or_queues_input(service, monkeypatch):
    host = service[0]
    setup_display(host)
    desk = Desktop(scoped(service, pc_pairing.Access()), ack_on_paint=True)
    requests = record_requests(host, monkeypatch)
    with running(desk):
        assert [v['codec'] for _, v in requests if v['type'] == 'pc_auth'] == ['adaptive-v4']
        assert not desk.split_input and not desk.receiver.supports('input')
        assert not desk.send_actions([dict(type='text', text='local only')])
        desk.send(dict(type='key', code=65, down=True))
        desk.send(configuration('office'))
        wait_for(lambda: sum(v['type'] == 'config' for _, v in requests) == 2)
        assert not any(v['type'] == 'key' for _, v in requests)
        assert not service[4] and not host._split_sessions


def test_explicit_view_only_cannot_enable_remote_input_or_resize(service, monkeypatch):
    host = service[0]
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True)
    requests = record_requests(host, monkeypatch)
    initial = dict(configuration('auto', adapt=True), input=False)
    with running(desk, initial):
        assert not desk.receiver.supports('input') and not desk.split_input
        assert not desk.receiver.supports('display-mode') and not desk.receiver.supports('clipboard-v1')
        desk.send(dict(type='key', code=65, down=True))
        desk.send(dict(initial, input=True))
        wait_for(lambda: sum(v['type'] == 'config' for _, v in requests) == 2)
        first, second = [v for _, v in requests if v['type'] == 'config']
        assert not first['input'] and not first['adapt']
        assert 'input' not in second and not second['adapt']
        assert initial['input'] is False and initial['adapt'] is True
        assert not service[4] and not host._split_sessions


@pytest.mark.parametrize('corrupt', ['ready', 'ack', 'input-traffic'])
def test_malformed_split_reply_never_enables_legacy_input(service, monkeypatch, corrupt):
    host = service[0]
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True)
    requests = record_requests(host, monkeypatch)
    original = host._write

    async def reply(writer, lock, kind, data, *args, **kwargs):
        if kind == b'J' and data['type'] == 'ready' and corrupt == 'ready':
            data = dict(data, codec='adaptive-v3')
        if kind == b'J' and data['type'] == 'input_ready':
            if corrupt == 'ack':
                data = dict(data, extra=1)
            if corrupt == 'input-traffic':
                await original(writer, lock, kind, data, *args, **kwargs)
                return await original(writer, lock, kind, dict(type='state'))
        await original(writer, lock, kind, data, *args, **kwargs)

    monkeypatch.setattr(host, '_write', reply)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration())
        try:
            with pytest.raises(PeerError) as error:
                task.result(timeout=4)
            assert not transient(error.value)
        finally:
            desk.peer.cancel()
    assert all(v.get('codec') != 'adaptive-v3' for _, v in requests)
    assert not any(v['type'] in ('key', 'button', 'text') for _, v in requests)


@pytest.mark.parametrize('names', [[], ['input'], ['input-v1'], ['files-v1', 'input']])
def test_one_capability_is_not_a_control_grant(names):
    features = ReceiverFeatures(dict(codec='adaptive-v4', platform='windows', capabilities=names))
    assert not features.supports('input') and not features.supports('input-v1')


def test_mac_split_desktop_requires_explicit_capabilities_and_known_platform():
    fields = dict(codec='adaptive-v4', platform='macos', capabilities=['input', 'input-v1'])
    features = ReceiverFeatures(fields)
    assert features.supports('input') and features.supports('input-v1')
    assert not features.supports('display-mode')
    with pytest.raises(PeerError):
        ReceiverFeatures(dict(fields, platform='unknown'))


def test_resize_discards_pending_text_releases_dispatched_keys_and_preserves_configuration(tmp_path):
    desk = Desktop(Peer(tmp_path, 'example.invalid'))
    desk._media_commands = LatestInputQueue(256)
    desk.split_input = True
    desk._display_state(dict(display=True, width=100, height=80))
    key = dict(type='key', code=17, down=True)
    desk.send(key)
    assert desk._take_commands() == [key]
    desk.send(dict(type='text', text='stale'))
    desk.send(dict(type='ack', sequence=7))
    desk.send(dict(type='pong'))
    desk.send(dict(configuration('office'), input=True, tile_codec='dict-v1'))
    assert desk.metrics()['pending_commands'] == 4
    desk._display_state(dict(display=True, width=200, height=100))
    assert not desk.send_actions([dict(type='text', text='invalid coordinates')])
    assert desk._take_media() == [dict(type='pong'), configuration('office')]
    assert desk._take_commands() == [dict(key, down=False)]
    assert not desk.metrics()['pending_commands']


def test_both_channels_respond_to_own_heartbeat_and_share_only_traffic_totals(service, monkeypatch):
    from windows import office_server, pc_viewer
    from windows.pc_desktop import _InputTraffic
    host = service[0]
    setup_display(host)
    desk = Desktop(approved(service), ack_on_paint=True)
    monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .06)
    requests = record_requests(host, monkeypatch)
    with running(desk) as task:
        readers = {r for r, v in requests if v['type'] == 'pc_auth'}
        assert len(readers) == 2
        wait_for(lambda: {r for r, v in requests if v['type'] == 'pong'} == readers)
        assert not task.done()
        assert '独立输入通道' in pc_viewer.performance_text({}, desk.metrics(), 4096)
    desk.traffic.record(pending=17, unclassified=7)
    previous = desk.metrics()
    side = _InputTraffic(desk.traffic)
    side.record(pending=6, received=4, sent=8, unclassified=4)
    current = desk.metrics()
    assert current['received_bytes'] == previous['received_bytes'] + 4
    assert current['sent_bytes'] == previous['sent_bytes'] + 8
    assert current['pending_bytes'] == 23 and desk.traffic._unclassified == 7
    side.record(pending=0)
    assert desk.metrics()['pending_bytes'] == 17


@pytest.mark.parametrize('problem', ['pin', 'key', 'alpn', 'denied'])
def test_side_identity_or_grant_failure_is_terminal_without_v3_retry(service, monkeypatch, problem):
    host = service[0]
    setup_display(host)
    peer = approved(service)
    requests = record_requests(host, monkeypatch)
    original = peer.connect_input

    def changed(*args, **kwargs):
        if problem == 'pin':
            pc_pairing.write_map(peer.book, {peer.address: 'f'*64})
        elif problem == 'key':
            other = pc_pairing.identity(peer.data/'other')
            monkeypatch.setattr(pc_pairing, 'identity', lambda *a, **k: other)
        elif problem == 'alpn':
            monkeypatch.setattr(pc_client, 'PC_SPLIT_ALPN', 'no-overlap')
        else:
            from windows import office_server
            async def deny(*args, **kwargs):
                raise office_server._SessionError(-2, 'Invalid PC identity')
            monkeypatch.setattr(host, '_side_input', deny)
        return original(*args, **kwargs)

    monkeypatch.setattr(peer, 'connect_input', changed)
    desk = Desktop(peer)
    with pytest.raises(PeerError) as error:
        desk.run(configuration('office'))
    assert not transient(error.value) and desk.frames.empty() and not desk.split_input
    codecs = [v['codec'] for _, v in requests if v['type'] == 'pc_auth']
    assert codecs == (['adaptive-v4', 'input-v1'] if problem == 'denied' else ['adaptive-v4'])
    assert not host.pc_pairs.reviews()

def test_input_lane_answers_resize_confirmation_on_the_same_tls_only(service,monkeypatch):
    host=service[0]
    setup_display(host)
    desk=Desktop(approved(service), ack_on_paint=True)
    received=record_requests(host,monkeypatch)
    original=host._write
    stamp='2A244779-86a3-4344-a9f9-3c3111d28001'

    async def send_ping(writer,lock,kind,data,*args,**kwargs):
        await original(writer,lock,kind,data,*args,**kwargs)
        if kind==b'J' and data['type']=='input_ready':
            await original(writer,lock,kind,dict(type='ping',fence=stamp))

    monkeypatch.setattr(host,'_write',send_ping)
    with running(desk) as task:
        wait_for(lambda: task.done() or any('fence' in v for _,v in received))
        assert not task.done()
        side,= [r for r,v in received if v.get('codec')=='input-v1']
        assert [(r,v) for r,v in received if 'fence' in v] == [(side,dict(type='pong',fence=stamp))]
