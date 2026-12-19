"""Replay the shared Apple 59 desktop pause fixtures with real Windows parsers."""
import asyncio
from contextlib import nullcontext
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tests.test_pc_viewer_pause import KEY, PAUSE, PAUSED, RESUME, RESUMED, STATE, display, tiles
from windows import office_server
from windows.pc_client import Channel, Peer, PeerError
from windows.pc_desktop import Desktop, configuration


DATA = json.loads((Path(__file__).resolve().parents[1] / 'docs/protocol/display-pause-v1.json')
                  .read_text(encoding='utf8'))


def test_apple_pause_fixture():
    assert (DATA['schema'], DATA['capability'], DATA['lane'], DATA['kind']) == (1, 'display-pause-v1', 'desktop', 'J')
    assert [len(DATA[k]) for k in ('offers', 'packets', 'reject', 'traces')] == [6, 4, 14, 5]


@pytest.mark.parametrize('offer', DATA['offers'])
def test_pause_offers_for_pc_peers(tmp_path, offer):
    peer = Peer(tmp_path, 'synthetic.invalid')
    desk = Desktop(peer, split=False)
    stream = Channel(nullcontext())
    stream.codec = 'adaptive-v3'
    ready = dict(type='ready', codec=stream.codec, tile=64, capabilities=offer['capabilities'])
    if offer['platform'] is not None:
        ready['platform'] = offer['platform']
    stream.send = lambda _: None
    stream.receive = lambda *_: ready
    stream.duplex = lambda *a, **kw: ()
    peer.connect = lambda *a, **kw: stream
    config = dict(configuration('office'), display=offer['display'],
                  role='display' if offer['display'] else 'controller')
    desk.run(config)
    assert desk.pause_supported is offer['enabled']


def consume(packet, reply):
    if reply:
        kind, data = Channel.decode(packet[4:], desktop_stream=True)
        assert kind == b'J' and data['type'] == 'display_paused'
        return data['paused']

    async def run():
        server = office_server.OfficeReceiver.__new__(office_server.OfficeReceiver)
        server._log = lambda _: None
        reader = asyncio.StreamReader()
        reader.feed_data(packet)
        reader.feed_eof()
        pause = office_server._DisplayPause(lambda: None)
        pause.displaying = True
        view = SimpleNamespace(pc_lease=None, pause=pause, split=None, worker=None,
                               config={'display': True}, delivery_changed=asyncio.Event())
        await server._inputs(reader, None, asyncio.Event(), [0], view=view)
        return pause.pending

    return asyncio.run(run())


@pytest.mark.parametrize('case', DATA['packets'])
def test_shared_complete_packets(case):
    packet = bytes.fromhex(case['packet_hex'])
    assert Channel.encode(json.loads(case['payload'])) == packet
    assert consume(packet, case['reply']) is case['paused']


@pytest.mark.parametrize('case', DATA['reject'])
def test_invalid_pause_values(case):
    with pytest.raises(PeerError if case['reply'] else office_server.ProtocolError):
        consume(Channel.encode(json.loads(case['payload'])), case['reply'])


@pytest.mark.parametrize('trace', DATA['traces'], ids=lambda item: item['name'])
def test_foreground_traces(tmp_path, trace):
    def script(desk, take):
        yield b'J', dict(type='state', display=True, width=80, height=80)
        for step in trace['steps']:
            if 'want' in step:
                desk.set_foreground(not step['want'])
            else:
                yield b'J', dict(type='display_paused', paused=step['reply'])
            assert not step.get('error')
            expected = step['emit']
            assert take() == ([] if expected is None else [dict(type='display_pause', paused=expected)])
            assert desk._suspended() is step['blocked']

    if trace['steps'][-1].get('error'):
        with pytest.raises(PeerError, match='暂停确认'):
            display(tmp_path, script)
    else:
        display(tmp_path, script)


def test_apple_59_input_round_trip_happens_before_desktop_confirmation(tmp_path):
    """Exercise both desktop workers. Only the two scripted endpoints are fake."""
    peer = Peer(tmp_path, 'synthetic.invalid')
    desk = Desktop(peer, ack_on_paint=True)
    main, side = Channel(nullcontext()), Channel(MagicMock())
    main.codec, side.codec = 'adaptive-v4', 'input-v1'
    main.nonce = 'test'
    main.send = lambda config: None
    main.receive = lambda *_: dict(type='ready', codec=main.codec, platform='macos', tile=64,
                                  capabilities=['input', 'input-v1', 'display-pause-v1'])
    peer.connect = lambda *args, **kwargs: main
    peer.connect_input = lambda *args, **kwargs: side
    pending, answered = threading.Event(), threading.Event()
    replies = []
    token = '839D428F-12F9-44A2-9D9E-FA1915C97F47'

    def independent(take, cancelled, *args, **kwargs):
        if not pending.wait(4):
            return
        yield b'J', dict(type='ping', fence=token)
        replies.extend(take())
        answered.set()
        cancelled.wait(4)

    def desktop(take, *args, **kwargs):
        yield b'J', STATE
        yield b'F', tiles(41)
        assert desk.presented(desk.frames.get(timeout=2)[0])
        assert take() == [dict(type='ack', sequence=41)]
        desk.set_foreground(False)
        assert take() == [PAUSE]
        yield b'J', PAUSED
        desk.set_foreground(True)
        assert take() == [RESUME]
        desk.send(KEY)
        pending.set()
        assert answered.wait(2)
        assert replies == [dict(type='pong', fence=token)]
        assert not take() and desk.waiting_for_frame
        yield b'J', RESUMED
        yield b'F', tiles(42)
        seq = desk.frames.get(timeout=2)[0]
        desk.send(KEY)
        assert not desk._take_commands()
        assert desk.presented(seq) and seq == 42
        assert take() == [dict(type='ack', sequence=42)]
        assert not desk.waiting_for_fence and not desk.waiting_for_frame
        desk.send(KEY)
        assert desk._take_commands() == [KEY]

    main.duplex, side.duplex = desktop, independent
    desk.run(configuration('office'))


@pytest.mark.parametrize('cover', ['gray', 'black'])
def test_apple_still_and_two_same_size_resets_do_not_replay_controls(tmp_path, cover):
    """Both Apple 62's still and 65's silent black frame are ordinary images."""
    import os
    import queue
    import time

    peer = Peer(tmp_path, 'synthetic.invalid')
    desk = Desktop(peer, ack_on_paint=True)
    main, side = Channel(nullcontext()), Channel(MagicMock())
    main.codec, main.nonce, side.codec = 'adaptive-v4', 'test', 'input-v1'
    main.send = lambda config: None
    main.receive = lambda *_: dict(type='ready', codec=main.codec, platform='macos', tile=64,
                                   capabilities=['input', 'input-v1', 'display-pause-v1'])
    peer.connect = MagicMock(return_value=main)
    peer.connect_input = MagicMock(return_value=side)
    pending, replies = queue.Queue(), queue.Queue()

    def independent(take, cancelled, *args, **kwargs):
        while not cancelled.is_set():
            try:
                packet = pending.get(timeout=.1)
            except queue.Empty:
                continue
            yield b'J', packet
            replies.put(take())

    def echo(*prior, fence=None):
        token = {'fence': fence} if fence else {}
        pending.put(dict(type='ping', **token))
        assert replies.get(timeout=3) == [*prior, dict(type='pong', **token)]

    soak = os.environ.get('HANDY_PROTECTED_SOAK') == '1' and cover == 'black'

    def idle(take):
        for _ in range(16):
            if soak:
                time.sleep(1)
            yield b'J', dict(type='ping')
            assert take() == [dict(type='pong')]
            echo()
            assert desk.frames.empty() and not peer.cancelled.is_set()

    def paint(take, seq, background):
        number, image, *_ = desk.frames.get(timeout=3)
        assert number == seq
        assert (image.convert('RGB').getbbox() is None) == (background == 'black')
        assert not desk.presented(seq-1) and desk.presented(seq)
        assert take() == [dict(type='ack', sequence=seq)]

    def desktop(take, *args, **kwargs):
        seq = 80
        yield b'J', STATE
        for cycle in range(2):
            seq += 1
            yield b'F', tiles(seq, cover)
            paint(take, seq, cover)
            yield from idle(take)
            if not cycle:
                desk.set_foreground(False)
                assert take() == [PAUSE]
                seq += 1
                yield b'F', tiles(seq, cover)  # frame already in flight
                yield b'J', PAUSED
                desk.send(KEY)
                echo()
                assert desk.frames.empty() and not take()
                yield from idle(take)
                desk.set_foreground(True)
                assert take() == [RESUME]
                echo(fence='81C0876C-836F-4C20-AC21-31FE704BB0B1')
                yield b'J', RESUMED
                yield b'J', STATE
                seq += 1
                yield b'F', tiles(seq, cover)
                desk.send(KEY)
                assert not desk.send_actions((KEY, dict(KEY, down=False)))
                echo()
                paint(take, seq, cover)
            # The receiving Mac drops this probe before accepting the fresh base.
            # Check that it is before the fence and never appears afterwards.
            discarded = dict(type='text', text='discard')
            desk.send(discarded)
            echo(discarded, fence=f'81C0876C-836F-4C20-AC21-31FE704BB0C{cycle}')
            yield b'J', STATE
            seq += 1
            yield b'F', tiles(seq, 'navy')
            paint(take, seq, 'navy')
            after = dict(type='text', text=f'after-{cycle}')
            desk.send(after)
            echo(after)
        desk.cancel()

    main.duplex, side.duplex = desktop, independent
    desk.run(configuration('office'))
    peer.connect.assert_called_once()
    peer.connect_input.assert_called_once()
    assert peer.cancelled.is_set()
