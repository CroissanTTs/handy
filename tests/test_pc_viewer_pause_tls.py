"""Two private TLS receivers. Use HANDY_PAUSE_SOAK=1 for real heartbeat intervals."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import asyncio
import os
import threading
import time

import pytest

from tests.test_pc_multi_windows import receiver
from tests.test_pc_permissions import scoped
from tests.test_pc_remote import approved, wait_for
from tests.test_pc_viewer_pause import DRAG, KEY
from windows import office_server, pc_pairing
from windows.pc_client import AccessRevoked, PeerError
from windows.pc_desktop import Desktop, configuration


class Wire:
    """Count only per-lane messages and packet metadata, never contents or credentials."""
    def __init__(self, host, monkeypatch):
        self.lanes = {}
        self.allow_fence = threading.Event()
        self.auth, self.pongs, self.media, self.acks, self.fences = [], [], [], [], []
        read, write = host._read, host._write

        async def incoming(reader, *args, **kwargs):
            event = await read(reader, *args, **kwargs)
            if event['type'] == 'pc_auth':
                self.lanes[reader] = event['codec']
                self.auth.append(event['codec'])
            lane = self.lanes.get(reader)
            if event['type'] == 'pong':
                (self.fences if 'fence' in event else self.pongs).append(lane)
            if event['type'] == 'ack':
                self.acks.append(event['sequence'])
            if event['type'] in ('ack', 'display_pause'):
                assert lane in ('adaptive-v3', 'adaptive-v4')
            return event

        async def outgoing(writer, lock, kind, value, *args, **kwargs):
            if kind in (b'F', b'V', b'H'):
                self.media.append((kind, value[1], int.from_bytes(value[2:6], 'big'), len(value)+5))
            elif kind == b'J' and 'fence' in value:
                while not self.allow_fence.is_set():
                    await asyncio.sleep(.005)
            return await write(writer, lock, kind, value, *args, **kwargs)

        monkeypatch.setattr(host, '_read', incoming)
        monkeypatch.setattr(host, '_write', outgoing)


def test_two_desktops_keep_both_channels_on_switch_and_revoke_while_paused(tmp_path, monkeypatch):
    soak = os.environ.get('HANDY_PAUSE_SOAK') == '1'
    if not soak:
        monkeypatch.setattr(office_server, 'HEARTBEAT_INTERVAL', .06)
        monkeypatch.setattr(office_server, 'PAUSED_HEARTBEAT_INTERVAL', .06)
    with ExitStack() as stack:
        left, right = [stack.enter_context(receiver(tmp_path / name)) for name in ('left', 'right')]
        a, b = [Wire(side[0], monkeypatch) for side in (left, right)]
        first = Desktop(approved(left), ack_on_paint=True)
        second = Desktop(scoped(right, pc_pairing.Access()), ack_on_paint=True, split=False)
        pool = stack.enter_context(ThreadPoolExecutor(2))
        stack.callback(first.peer.cancel)
        stack.callback(second.peer.cancel)
        stack.callback(a.allow_fence.set)
        task_a = pool.submit(first.run, configuration('office'))
        assert first.presented(first.frames.get(timeout=5)[0])
        assert first.split_input and first.pause_supported
        first.send(KEY)
        first.send(DRAG)
        wait_for(lambda: left[4] and len(left[4][0].events) >= 3)
        first.set_foreground(False)
        wait_for(lambda: first.paused)
        start = time.monotonic()
        assert {e['type'] for e in left[4][0].events if e.get('down') is False} == {'button', 'key'}
        sent = len(a.media)
        acked = list(a.acks)
        stats = first.metrics()
        reads = sum(capture.reads for capture in left[3])
        pongs = len(a.pongs)
        task_b = pool.submit(second.run, configuration('office'))
        assert second.presented(second.frames.get(timeout=5)[0])
        assert not second.split_input and not second.receiver.supports('input') and second.pause_supported
        second.send(KEY)
        first.send(KEY)
        deadline = start + (16.1 if soak else .35)
        while time.monotonic() < deadline:
            assert not task_a.done() and not task_b.done()
            time.sleep(.04)
        elapsed = time.monotonic() - start
        assert len(a.media) == sent and a.acks == acked and first.frames.empty()
        assert first.metrics()['media_bytes'] == stats['media_bytes']
        assert first.metrics()['decoded_frames'] == stats['decoded_frames']
        assert sum(capture.reads for capture in left[3]) == reads
        heartbeats = a.pongs[pongs:]
        assert set(heartbeats) == {'adaptive-v4', 'input-v1'}
        assert left[4][0].events[-1].get('down') is False and not right[4]
        second.set_foreground(False)
        wait_for(lambda: second.paused)
        first.set_foreground(True)
        seq, image, _ = first.frames.get(timeout=5)
        kind, flags, fresh, _ = a.media[sent]
        assert kind == b'V' or flags & 1
        assert seq == fresh == (a.media[sent-1][2]+1) & 0xffffffff
        assert image.getpixel((4, 4)) == (17, 34, 68) or kind == b'V'
        assert first.waiting_for_frame and first.presented(seq)
        assert first.waiting_for_fence and first.waiting_for_frame
        first.send(KEY)
        assert not first.send_actions([dict(type='text', text='too early')])
        a.allow_fence.set()
        wait_for(lambda: a.fences == ['input-v1'])
        assert not first.waiting_for_fence and not first.waiting_for_frame
        first.send(dict(type='text', text='new'))
        wait_for(lambda: left[4][0].events[-1].get('text') == 'new')
        assert left[4][0].events.count(KEY) == 1
        assert [e['text'] for e in left[4][0].events if e['type'] == 'text'] == ['new']
        # Several changes faster than a round trip. Only the last intent survives.
        for _ in range(12):
            first.set_foreground(False)
            first.set_foreground(True)
        assert first.presented(first.frames.get(timeout=5)[0])
        assert not task_a.done() and not first.paused and not task_b.done()
        assert a.auth == ['pair', 'adaptive-v4', 'input-v1'] and b.auth == ['pair', 'adaptive-v3']
        assert not any(side[0].pc_pairs.reviews() for side in (left, right))
        assert not right[4] and not second.receiver.supports('input')
        print('A/B approvals=1/1 desktop=1/1 input=1/0',
              f'pause={elapsed:.2f}s paused_frames=0 paused_bytes=0',
              f'main_pongs={heartbeats.count("adaptive-v4")} input_pongs={heartbeats.count("input-v1")}',
              f'inflight={stats["pause_inflight_frames"]}/{stats["pause_inflight_bytes"]}B',
              f'resumed={kind.decode()}{flags} seq={fresh} released=key,button')
        right[0].pc_pairs.revoke()
        with pytest.raises((AccessRevoked, PeerError, OSError)):
            task_b.result(timeout=5)
        assert second.peer.cancelled.is_set() and not task_a.done()
