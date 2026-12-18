"""Protocol evidence for one reviewed Windows RC 12 receiver. Never log payloads."""
import asyncio
from collections import Counter
import struct
from time import monotonic


class PauseTrace:
    """Watch the service's existing fake desktop. Preserve the original I/O."""
    def __init__(self, receiver, captures, *, delay=0):
        self.requests = []
        self.replies = []
        self.media = 0
        self.hold = None
        self.intervals = []
        self.next_frame = False
        self.sequence = 0
        self.fresh = []
        self.sent_fences, self.returned_fences = [], []
        self.auth = []
        self.pongs = Counter()
        self.inputs_during_fence = 0
        self.changes = []
        self.presented = []
        self.replacements = []
        readers = {}
        original_read, original_write = receiver._read, receiver._write

        async def read(reader):
            value = await original_read(reader)
            kind = value['type']
            if kind == 'pc_auth':
                readers[reader] = value['codec']
                self.auth.append(value['codec'])
            elif kind == 'ack' and self.replacements and value['sequence'] == self.replacements[-1]:
                self.presented.append(value['sequence'])
            elif kind == 'display_pause':
                self.requests.append(value['paused'])
            elif kind == 'pong':
                if 'fence' in value:
                    self.returned_fences.append(value['fence'])
                elif self.hold:
                    self.pongs[readers.get(reader)] += 1
            elif kind in ('button', 'key', 'text', 'pointer_button', 'move', 'move_abs', 'wheel', 'pointer_wheel'):
                if self.fresh and len(self.returned_fences) < len(self.fresh):
                    self.inputs_during_fence += 1
            return value

        async def write(writer, lock, kind, value, *args, **kwargs):
            if kind in (b'V', b'F', b'H'):
                sequence, = struct.unpack_from('!I', value, 2)
                self.media += len(value)+5
                if self.next_frame:
                    self.replacements.append(sequence)
                    self.fresh.append((sequence == (self.sequence + 1) & 0xffffffff,
                                       value[0] == 1 and (kind == b'V' or bool(value[1] & 1))))
                    self.next_frame = False
                self.sequence = sequence
            elif kind == b'J':
                if value['type'] == 'display_paused':
                    self.replies.append(value.get('paused'))
                    if value.get('paused'):
                        self.hold = (monotonic(), self.media, len(captures))
                        self.changes.append(bool(captures and captures[-1].closed))
                    elif self.hold:
                        start, total, count = self.hold
                        self.intervals.append((monotonic()-start, self.media-total, len(captures)-count))
                        self.hold = None
                        self.next_frame = True
                if value['type'] == 'ping' and 'fence' in value:
                    assert self.presented == self.replacements and self.presented
                    self.sent_fences.append(value['fence'])
                    if delay:
                        await asyncio.sleep(delay)
            return await original_write(writer, lock, kind, value, *args, **kwargs)
        receiver._read, receiver._write = read, write

    def check_return(self, count=1, split=True):
        assert self.requests == self.replies == [True, False]*count, (self.requests, self.replies)
        assert self.changes == [True]*count, self.changes
        assert len(self.intervals) == count and all(m == n == 0 for _, m, n in self.intervals), self.intervals
        assert self.fresh == [(True, True)]*count, self.fresh
        assert len(self.sent_fences) == (count if split else 0), len(self.sent_fences)
        assert self.presented == self.replacements
        assert self.sent_fences == self.returned_fences
        assert self.inputs_during_fence == 0, self.inputs_during_fence
