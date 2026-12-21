"""Per-sequence timings for the opt-in A-059 loopback experiment only.

Use one process and one monotonic clock. No changes to packets or production
timers, and no records outside the generated, loopback-only workload.
"""
import math
import struct
import threading
from time import perf_counter as clock
from unittest.mock import patch

from windows import pc_desktop


def sequence(raw):
    return struct.unpack_from('!I', raw, 2)[0]


def breakdown(rows, start, stop):
    # Never join two different frames. Only count the last fragment write,
    # and only an explicit ACK, not a later cumulative acknowledgement.
    rows = [row for row in rows if start <= row.get('capture', -1) < stop]
    shown = [row for row in rows if 'paint' in row]
    result = dict(captured_packets=len(rows), submitted=len(shown),
                  confirmed=sum('ack' in row for row in shown))
    for name, a, b, group in (
        ('capture', 'capture', 'encode', rows),
        ('encode', 'encode', 'encoded', rows),
        ('output', 'encoded', 'written', rows),
        ('capture_write', 'capture', 'written', rows),
        ('decode_rgb', 'decode', 'decoded', shown),
        ('avc', 'h264', 'rgb', shown),
        ('rgb', 'rgb', 'converted', shown),
        ('paint_queue', 'decoded', 'drawing', shown),
        ('draw', 'drawing', 'paint', shown),
        ('ack', 'paint', 'ack', shown),
    ):
        durations = sorted((row[b] - row[a]) * 1000 for row in group if a in row and b in row and row[b] >= row[a])
        result[name + '_p95_ms'] = round(durations[math.ceil(.95 * len(durations)) - 1], 2) if durations else None
    return result


class FrameClock:
    def __init__(self):
        self.rows = {}
        self.lock = threading.Lock()

    def record(self, seq, **values):
        with self.lock:
            self.rows.setdefault(seq, {}).update(values)

    def report(self, start, stop):
        with self.lock:
            rows = [dict(row) for row in self.rows.values()]
        return breakdown(rows, start, stop)

    def host(self, receiver):
        frames, write = receiver._frames_v2, receiver._write

        async def measured_frames(writer, lock, encoder, closing, ready, view):
            encode, ack = encoder.encode, encoder.policy.ack

            async def measured_encode(image, cursor):
                before = clock()
                batch = await encode(image, cursor)
                if batch:
                    self.record(sequence(batch[-1][1]), capture=self.capture, encode=before, encoded=clock())
                return batch

            def measured_ack(seq):
                accepted = ack(seq)
                if accepted:
                    self.record(seq, ack=clock())
                return accepted

            with patch.object(encoder, 'encode', measured_encode), patch.object(encoder.policy, 'ack', measured_ack):
                await frames(writer, lock, encoder, closing, ready, view)

        async def measured_write(writer, lock, kind, value, *args, **kwargs):
            result = await write(writer, lock, kind, value, *args, **kwargs)
            if kind in (b'V', b'F', b'H') and kwargs.get('queued') is not None:
                self.record(sequence(value), written=clock())
            return result

        receiver._frames_v2 = measured_frames
        receiver._write = measured_write

    def decoder(self):
        # Keep the real PyAV and Pillow paths, including allocation on an IDR.
        tracker = self

        class RGB:
            def __init__(self, delegate):
                self.delegate = delegate

            def reformat(self, *args, **kwargs):
                before = clock()
                frame = self.delegate.reformat(*args, **kwargs)
                self.start, self.end = before, clock()
                return frame

        class TimedDecoder(pc_desktop.Decoder):
            @property
            def _rgb(self):
                return self.converter

            @_rgb.setter
            def _rgb(self, converter):
                self.converter = None if converter is None else RGB(converter)

            def h264(self, *args):
                self.avc = clock()
                return super().h264(*args)

            def decode(self, kind, raw):
                before = clock()
                frame = super().decode(kind, raw)
                if frame is not None:
                    timing = dict(decode=before, decoded=clock())
                    if kind == b'H':
                        timing.update(h264=self.avc, rgb=self.converter.start, converted=self.converter.end)
                    tracker.record(frame[0], **timing)
                return frame

        return patch.object(pc_desktop, 'Decoder', TimedDecoder)

    def viewer(self, viewer):
        next_picture = viewer.next_picture
        presented = viewer.desktop.presented

        def measured_next(now):
            frame = next_picture(now)
            if frame is not None:
                self.record(frame[0], drawing=clock())
            return frame

        def measured_presented(seq):
            before = clock()
            accepted = presented(seq)
            if accepted:
                self.record(seq, paint=before)
            return accepted

        viewer.next_picture = measured_next
        viewer.desktop.presented = measured_presented
