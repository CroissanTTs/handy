"""Measure first acknowledged synthetic markers on the same Windows loopback clock.

Run python -m tests.pc_marker_feedback --refresh 60 --video-seconds 16.
Use --video-only to skip scrolling and switch gestures. Statistics are
[count, median, p95, value at the marker whose total latency is p95] in ms.
Coalesced transitions count once, at the marker actually seen by the viewer.
The Viewer is hidden and the receiver uses only fake input and generated pixels.
The paint boundary is the Tk idle callback, not the physical display.
"""
import argparse
import math
import statistics
import threading
from contextlib import contextmanager
from time import perf_counter as clock
from unittest.mock import patch

from PIL import ImageTk

from tests.pc_feedback import FrameClock
from tests.pc_scroll_smoke import Trial, SIZE, run
from windows import pc_desktop


def first_observations(rows, sent, applied):
    if len(sent) != len(applied) or not sent:
        raise ValueError("Incomplete synthetic inputs")
    previous = 0
    results = []
    for sequence, row in sorted(rows.items()):
        number = row.get('marker')
        if type(number) is not int or not previous <= number <= len(sent):
            raise ValueError("Invalid or regressing marker")
        if number == previous:
            continue
        previous = number
        ordered = ('capture', 'encode', 'encoded', 'decode', 'decoded', 'drawing', 'paint', 'observed')
        if not all(key in row for key in ordered):
            raise ValueError("Incomplete matched sequence")
        points = [sent[number-1], applied[number-1], *(row[key] for key in ordered)]
        if not all(math.isfinite(v) for v in points) or points != sorted(points):
            raise ValueError("Marker interval crosses another sequence")
        names = ('input', 'sample', 'draw', 'encode', 'delivery_queue', 'decode', 'paint_queue', 'draw_tk', 'confirm')
        entry = {key: (b-a)*1000 for key, a, b in zip(names, points, points[1:])}
        entry['feedback'] = (points[-1]-points[0])*1000
        entry['ready'] = (row['decoded']-points[0])*1000
        entry['marker'] = number
        entry['sequence'] = sequence
        if 'components' in row:
            decode_ns, convert_ns = row['components']
            if any(type(x) is not int or x < 0 for x in (decode_ns, convert_ns)):
                raise ValueError("Invalid component time")
            entry['pyav'] = decode_ns/1e6
            entry['rgb'] = convert_ns/1e6
            remaining = entry['decode'] - ((decode_ns+convert_ns)/1e6)
            if remaining < -0.001:
                raise ValueError("Component time outside the decoder")
            entry['rest_decode'] = max(0., remaining)
        if 'paste_start' in row or 'paste_end' in row:
            if 'paste_start' not in row or 'paste_end' not in row:
                raise ValueError("Incomplete paste")
            if not row['drawing'] <= row['paste_start'] <= row['paste_end'] <= row['paint']:
                raise ValueError("Paste outside the draw interval")
            entry['tk_paste'] = (row['paste_end']-row['paste_start'])*1000
            entry['tk_other'] = entry['draw_tk']-entry['tk_paste']
        if 'ack' in row:
            if not math.isfinite(row['ack']) or row['paint'] > row['ack']:
                raise ValueError("ACK before paint")
            entry['ack'] = (row['ack']-row['paint'])*1000
        results.append(entry)
    if not results or results[-1]['marker'] != len(sent):
        raise ValueError("Final input was not painted")
    return results


def summary(records):
    # Select a single real late observation. Never add the marginal P95s.
    def p95(values):
        return sorted(values)[math.ceil(.95*len(values))-1]
    tail = sorted(records, key=lambda row: row['feedback'])[math.ceil(.95*len(records))-1]
    fields = set().union(*(x.keys() for x in records)) - {'sequence', 'marker'}
    result = dict(matched=len(records), tail_marker=tail['marker'], tail_sequence=tail['sequence'])
    for field in sorted(fields):
        values = [x[field] for x in records if field in x]
        result[field] = [len(values), round(statistics.median(values), 3), round(p95(values), 3),
                         round(tail[field], 3) if field in tail else None]
    return result


class MarkerClock(FrameClock):
    def __init__(self, trial):
        super().__init__()
        self.trial = trial
        self.window = None
        self.ui_thread = None

    @contextmanager
    def decoder(self):
        tracker = self
        paste = ImageTk.PhotoImage.paste

        def timed_paste(photo, image):
            view = tracker.window
            if (threading.get_ident() != tracker.ui_thread or view is None or not view.frame
                    or image.size != SIZE):
                return paste(photo, image)
            seq = view.frame[0]
            start = clock()
            response = paste(photo, image)
            tracker.record(seq, paste_start=start, paste_end=clock())
            return response

        with super().decoder():
            class Timed(pc_desktop.Decoder):
                def decode(self, kind, raw):
                    frame = super().decode(kind, raw)
                    if frame is not None and kind == b'H' and self.video_stages is not None:
                        tracker.record(frame[0], components=self.video_stages)
                    return frame

            with patch.object(pc_desktop, 'Decoder', Timed), patch.object(ImageTk.PhotoImage, 'paste', timed_paste):
                yield

    def viewer(self, viewer):
        self.window = viewer
        self.ui_thread = threading.get_ident()
        super().viewer(viewer)
        presented = viewer.desktop.presented

        def note(sequence):
            before = len(self.trial.paints)
            accepted = presented(sequence)
            if accepted and len(self.trial.paints) > before:
                now, marker = self.trial.paints[-1]
                self.record(sequence, scene=self.trial.index, marker=marker, observed=now)
            return accepted

        viewer.desktop.presented = note

    def report(self, start, stop):
        report = super().report(start, stop)
        with self.lock:
            rows = {k: dict(v) for k, v in self.rows.items() if v.get('scene') == self.trial.index}
        with self.trial.lock:
            inputs = [stamp for stamp, _ in self.trial.strokes]
        selected = first_observations(rows, self.trial.sends, inputs)
        report['first_echo'] = dict(inputs=len(inputs), **summary(selected))
        return report


def measure(refresh, seconds, video_only=False):
    trial = Trial(1, seconds, 4, 10000, phases=True)
    if video_only:
        trial.cycle = ()
    trial.timing = MarkerClock(trial)
    with trial.timing.decoder():
        run('auto', 0, SIZE, refresh=refresh, workload=trial)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', type=int, choices=(0, 30, 60), default=60)
    parser.add_argument('--video-seconds', type=int, choices=range(4, 31), default=16)
    parser.add_argument('--video-only', action='store_true')
    args = parser.parse_args()
    measure(args.refresh, args.video_seconds, args.video_only)
