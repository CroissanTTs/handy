"""A-022. Run one Windows sender trial in its own process.

python -m tests.pc_source_cadence [--view-only] [--receive-only] [--profile] [--full-diff]
Add --source-phase edge|middle [--source-hz 59.94|60|60.06] for source-clock stress only.

Only synthetic pictures and a temporary, pinned TLS loopback. No native input.
No trial protocol, refresh hints, or changes to production delivery policy.
"""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import struct
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests import pc_display_phase_probe as phase
from tests import video_path_probe as path
from windows.office_adaptive import _VideoTileChange
from windows.office_delta import FrameChange
from windows.office_video import H264Encoder

RGB_SHA256 = '3e38d03ed6908c4a97083f53745b9aab7710c8ebb4912d76e7a1e2e74f53a7cc'
START, END = 2, 18


@dataclass
class Sample:
    at: float
    tick: int
    image: int
    attempts: int = 0
    failures: int = 0
    writes: list[tuple[float, str]] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)


@contextmanager
def watch_encoding(rows):
    """One sequential capture/encode/write worker. RGB conversion precedes this call."""
    encode = H264Encoder._encode

    def watch(encoder, frame):
        row = rows[-1]
        row.attempts += 1
        try:
            result = encode(encoder, frame)
        except Exception:
            row.failures += 1
            raise
        if not result:
            row.failures += 1
        return result

    with patch.object(H264Encoder, '_encode', watch):
        yield


@contextmanager
def profile_costs(samples):
    """Optional inclusive stage times, attributed to this worker's current sample."""
    def observer(label, fn):
        def record(*args, **kwargs):
            t0 = path.clock()
            result = fn(*args, **kwargs)
            elapsed = 1000 * (path.clock() - t0)
            times = samples[-1].timings
            times[label] = times.get(label, 0.) + elapsed
            return result
        return record

    adaptive = path.server.AdaptiveEncoder
    methods = [(FrameChange, '__init__', 'delta'),
               (adaptive, '_large_png_cost', 'png'), (adaptive, '_h264', 'avc')]
    with ExitStack() as stack:
        for cls, name, key in methods:
            stack.enter_context(patch.object(cls, name, observer(key, getattr(cls, name))))
        detect = observer('delta', _VideoTileChange.detect)
        stack.enter_context(patch.object(_VideoTileChange, 'detect', staticmethod(detect)))
        yield


def costs(samples, encodes, lo, hi):
    """Classify long capture gaps by the work observed at the start of each gap."""
    probes, workers, others = [], [], []
    after_probe = other = 0
    for i, (sample, following) in enumerate(zip(samples, samples[1:])):
        probe = 'png' in sample.timings
        if min(following.at, hi) - max(sample.at, lo) > .030:
            if probe:
                after_probe += 1
            else:
                other += 1
        if not lo <= sample.at < hi:
            continue
        if i >= len(encodes) or not sample.at <= encodes[i][0] <= following.at:
            raise ValueError('Capture and encoding clocks disagree')
        if probe:
            probes.append(sample)
        (workers if probe else others).append(encodes[i][1])
    intervals = [1000 * (b.at - a.at) for a, b in zip(probes, probes[1:])]
    return dict(png_probes=len(probes), long_gap_after_probe=after_probe, long_gap_other=other,
                probe_spacing_ms=path.percentiles(intervals), worker_ms=path.percentiles(workers),
                other_worker_ms=path.percentiles(others),
                **{key + '_ms': path.percentiles(row.timings.get(key, 0.) for row in probes)
                   for key in ('delta', 'png', 'avc')})


def summarize(samples, lo, hi):
    """Use the previous actual sample even across the left boundary."""
    if not lo < hi:
        raise ValueError('Empty observation interval')
    rows = []
    captures, writes = [], []
    counts = dict.fromkeys(('captures', 'same_tick', 'same_frame_new_tick', 'skipped_ticks',
                            'repeat_no_write', 'changed_no_write', 'changed_no_attempt',
                            'encode_attempts', 'encode_failures', 'encoded_no_write',
                            'written_captures', 'writes', 'video_writes', 'from_before',
                            'after_window', 'sent_in_window'), 0)
    previous = None
    for row in samples:
        if previous and (row.at < previous.at or row.tick < previous.tick
                         or previous.writes and previous.writes[-1][0] > row.at):
            raise ValueError('Overlapping or out-of-order captures')
        if not 0 <= row.failures <= row.attempts:
            raise ValueError('Invalid encoding totals')
        video = 0
        last = row.at
        for when, kind in row.writes:
            if when < last:
                raise ValueError('Out-of-order writes')
            last = when
            video += kind.startswith('H')
            if lo <= when < hi:
                writes.append(when)
                counts['from_before'] += row.at < lo
        if video > row.attempts - row.failures:
            raise ValueError('AVC write without a successful encode')
        if lo <= row.at < hi:
            captures.append(row.at)
            repeated = previous is not None and previous.image == row.image
            if previous:
                delta = row.tick - previous.tick
                counts['skipped_ticks'] += max(0, delta - 1)
                counts['same_tick'] += delta == 0
                counts['same_frame_new_tick'] += repeated and delta > 0
            if row.writes:
                counts['written_captures'] += 1
            else:
                counts['repeat_no_write' if repeated else 'changed_no_write'] += 1
                counts['changed_no_attempt'] += not repeated and not row.attempts
            counts['encode_attempts'] += row.attempts
            counts['encode_failures'] += row.failures
            counts['encoded_no_write'] += row.attempts - row.failures - video
            counts['video_writes'] += video
            counts['after_window'] += sum(t >= hi for t, _ in row.writes)
            rows.extend(kind for _, kind in row.writes)
        previous = row

    counts.update(captures=len(captures), writes=len(rows), sent_in_window=len(writes),
                  write_kinds=dict(Counter(rows)))
    if counts['writes'] + counts['from_before'] - counts['after_window'] != len(writes):
        raise ValueError('Inconsistent window accounting')
    for name, times in (('capture', captures), ('write', writes)):
        edges = [lo, *times, hi]
        gaps = [b - a for a, b in zip(edges, edges[1:])]
        counts[name + '_gap_max_ms'] = round(1000 * max(gaps), 2)
        counts[name + '_gaps_over_30ms'] = sum(gap > .030 for gap in gaps)
    return counts


def fixture_shift(samples, origin, hz, where):
    """Predict one warm-up sample, then freeze the synthetic source clock."""
    expected = median(s.at + i / 60 for i, s in enumerate(reversed(samples[-15:]), 1))
    target = {'edge': 0., 'middle': .5}[where]
    return (target - (expected - origin) * hz) % 1


class Host(phase.Host):
    def __init__(self, root, link, source_phase=None, source_hz=60.):
        super().__init__(root, link)
        self.samples = []
        ids = {}
        digest = sha256()
        for i, (image, _) in enumerate(self.source.prepared):
            ids[id(image)] = i
            digest.update(image.tobytes())
        if len(ids) != 16 or digest.hexdigest() != RGB_SHA256:
            raise ValueError('Unexpected video-full-16 fixture')
        read = self.source.read
        self.shift = None

        async def capture():
            pair = await read()
            at = self.actual[-1][0]
            origin = self.actual[0][0]
            tick = int((at - origin) * 60)
            if source_phase:
                # Stress fixture only. Align the *source* once during warm-up.
                # No change to sender deadlines, capture clock or ACK timing.
                if self.shift is None and at - origin >= 1.70 and len(self.samples) >= 15:
                    self.shift = fixture_shift(self.samples, origin, source_hz, source_phase)
                tick = int((at - origin) * source_hz + (self.shift or 0.))
                pair = self.source.frame_at(tick)
                self.actual[-1] = (at, self.reference[id(pair[0])])
            self.samples.append(Sample(at, tick, ids[id(pair[0])]))
            return pair

        self.source.read = capture

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ in path.MEDIA:
            when, kind, _, complete_picture = self.trace.packets[-1]
            if complete_picture:
                # Trace excludes partial chunks and cursor-only F updates.
                seq, = struct.unpack_from('!I', value, 2)
                if self.frame[seq] is not self.actual[-1]:
                    raise RuntimeError('Capture changed during an outstanding write')
                self.samples[-1].writes.append((when, kind))


def run(*, view_only=False, receive_only=False, profile=False, full_diff=False,
        source_phase=None, source_hz=60.):
    if source_hz != 60. and source_phase is None:
        raise ValueError('Select a source phase for a stress trial')
    with TemporaryDirectory() as folder:
        root = Path(folder)
        link = path.SyntheticLink(4, 10000)
        host = Host(root, link, source_phase, source_hz)
        pin = path.credentials(root, host, False, view_only)
        profiles = path.server.device_profiles
        trace = host.trace
        with watch_encoding(host.samples), path.observe(trace), ExitStack() as watch, \
                patch.object(profiles, 'warm_up'), patch.object(profiles, 'local_kind', return_value='tower'), \
                patch.object(profiles, 'remember'):
            if full_diff:
                # Reuse the ordinary FrameChange fallback for a paired comparison.
                watch.enter_context(patch.object(_VideoTileChange, 'detect', staticmethod(lambda a, b: None)))
            if profile:
                watch.enter_context(profile_costs(host.samples))
            try:
                host.start()
                with ExitStack() as stack:
                    sockets, trial = phase.channels(host, root, pin, view_only, stack)
                    if trial or len(sockets) != (1 if view_only else 2):
                        raise RuntimeError('Unexpected synthetic capabilities')
                    # Let the last in-window capture finish before closing the sink.
                    if receive_only:
                        path.collect(sockets, trace, END + .5, 0)
                    else:
                        phase.receive(host, sockets, end=END + .5, feedback=False, offset_ms=0, rgb=False)
            finally:
                host.stop()

        lo, hi = trace.started + START, trace.started + END
        if not host.samples or host.samples[-1].at < hi:
            raise RuntimeError('Incomplete capture window')
        if (not trace.pc_cadence or trace.screen != [1920, 1080] or host.commands['config'] != 1
                or trace.config['strategy'] != 'auto' or trace.config['rate_kbps'] != 4096):
            raise RuntimeError('Unexpected video configuration')
        stats = summarize(host.samples, lo, hi)
        trace.delivered = list(link.down.delivered)
        stable = trace.window(START, END)
        if stats['sent_in_window'] != sum(1 for t, _, _, p in trace.packets if p and lo <= t < hi):
            raise RuntimeError('Picture accounting mismatch')
        fields = ('avc_nominal', 'reasons', 'encode_ms', 'ack_ms', 'ack_gate_ms', 'budget_wait_ms',
                  'drain_ms', 'tls_down_B_s', 'tls_peak_B')
        result = dict(seconds=[START, END], alpn=trace.alpn, screen=trace.screen, full_diff=full_diff,
                      side=len(sockets) == 2, ack='receive' if receive_only else 'decode',
                      video_errors=host.commands['video_error'], cadence=stats,
                      transport={key: stable[key] for key in fields})
        if profile:
            result['costs'] = costs(host.samples, trace.encodes, lo, hi)
        if source_phase:
            if host.shift is None:
                raise RuntimeError('No synthetic phase adjustment')
            result['source'] = dict(phase=source_phase, hz=source_hz, shift=round(host.shift, 6))
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--view-only', action='store_true')
    parser.add_argument('--receive-only', action='store_true')
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--full-diff', action='store_true')
    parser.add_argument('--source-phase', choices=('edge', 'middle'))
    parser.add_argument('--source-hz', type=float, default=60., choices=(59.94, 60., 60.06))
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
