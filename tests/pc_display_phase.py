"""A-021. Single-session loopback fixture, never imported by a shipping host.

Only the synthetic PC main stream can advertise the experiment. The receiver
still validates the original ACK (including its sequence and outstanding work)
and owns all accounting. A hint can postpone only a *future* capture.
"""
from collections import OrderedDict, deque
from contextlib import contextmanager
from statistics import median
import struct
from time import perf_counter
from unittest.mock import patch


CAPABILITY = 'display-phase-v1'
PERIOD = 1 / 60


class Phase:
    def __init__(self):
        self.pending = OrderedDict()
        self.samples = deque(maxlen=16)
        self.spent = deque()
        self.last = None
        self.valid = 0
        self.shifts = []

    def reset(self):
        self.pending.clear()
        self.samples.clear()
        self.last = None

    def queued(self, sequence, now):
        self.pending[sequence] = now
        if len(self.pending) > 64:
            self.reset()

    def retire(self, sequence, hint, now, *, healthy):
        if sequence not in self.pending:
            return
        while True:
            key, sent = self.pending.popitem(last=False)
            if key == sequence:
                break
        if not healthy or not 0 <= now - sent <= .050:
            self.reset()
            return
        if type(hint) is not int or not 0 <= hint <= 16666:
            return
        if self.last is not None and now - self.last > .060:
            self.samples.clear()
        self.samples.append(hint)
        self.last = now
        self.valid += 1

    def delay(self, now):
        if self.last is not None and now - self.last > .060:
            self.reset()
        if len(self.samples) < 16:
            return 0
        # Cut the circle at its largest empty arc. 16.65 and 0.10 ms are
        # neighbours, not evidence for a typical remaining time of 8 ms.
        cycle = PERIOD * 1e6
        offsets = sorted(self.samples)
        doubled = offsets + [x + cycle for x in offsets]
        cut = max(range(1, 17), key=lambda i: doubled[i] - doubled[i-1])
        window = doubled[cut:cut+16]
        if median(window[8:]) - median(window[:8]) > 4500:
            return 0
        slack = median(window) % cycle
        # Never cross a near refresh intentionally just to align the clock.
        if slack <= 5200 or slack >= cycle - 1350:
            return 0
        while self.spent and now - self.spent[0][0] >= 1:
            self.spent.popleft()
        credit = 12000 - sum(v for _, v in self.spent)
        shift = min(4000, credit, round(slack - 4000))
        if shift:
            self.spent.append((now, shift))
            self.shifts.append((now, shift))
            self.reset()  # old receipts cannot change the new target
        return shift


def optional_hint(message, *, announced):
    if announced and message.get('type') == 'ack' and set(message) == {'type', 'sequence', 'refresh_us'}:
        return {'type': 'ack', 'sequence': message['sequence']}, message['refresh_us']
    return message, None


def supports_trial(view, encoder, fps):
    if (view is None or encoder is None or not encoder.pc_cadence or view.mobile_60
            or view.pc_lease is None or view.split_control is None or fps != 60):
        return False
    config = view.config
    return (config['role'] == 'display' and config['display'] and config['video']
            and config['strategy'] in ('auto', 'video') and config['rate_kbps'] == 4096)


class Trial:
    def __init__(self):
        self.phase = Phase()
        self.announced = False
        self.hints = 0
        self.targets = []
        self.raw = None
        self.offset = 0
        self.active = False
        self.hint = None

    def target(self, deadline, now, *, eligible):
        # _FrameCadence carries its absolute deadline across small wakeup
        # errors. Carry the new phase exactly once until it rebases itself.
        if self.raw is None or abs(deadline - self.raw - PERIOD) > .000001:
            self.offset = 0
        self.raw = deadline
        if not eligible or deadline + self.offset <= now:
            self.phase.reset()
            self.offset = 0
        else:
            self.offset += self.phase.delay(now) / 1e6
        return deadline + self.offset


@contextmanager
def display_trial(receiver, *, enabled):
    """Wrap one disposable loopback receiver, before any client connects."""
    if receiver.host != '127.0.0.1' or not receiver.pc_split or receiver.fps != 60:
        raise ValueError('Use a synthetic v4 PC loopback receiver at 60 Hz')
    trial = Trial()
    inputs, frames = receiver._inputs, receiver._frames_v2
    read, write = receiver._read, receiver._write
    viewers = {}
    trial_view = None

    async def receive(reader):
        message = await read(reader)
        if trial.announced and viewers.get(trial_view) is reader:
            message, hint = optional_hint(message, announced=trial.announced)
            if message.get('type') == 'ack':
                trial.hint = (message.get('sequence'), hint)
                trial.hints += int(hint is not None)
            elif message.get('type') in ('config', 'video_error'):
                trial.phase.reset()
        return message

    async def primary(reader, worker, ready, last_seen, encoder=None, view=None, *, side=False):
        if not side:
            viewers[view] = reader
        try:
            return await inputs(reader, worker, ready, last_seen, encoder, view, side=side)
        finally:
            if not side:
                viewers.pop(view, None)

    async def stream(writer, lock, encoder, closing, ready, view):
        nonlocal trial_view
        if trial.active or not supports_trial(view, encoder, receiver.fps):
            return await frames(writer, lock, encoder, closing, ready, view)
        trial.active = True
        trial_view = view
        phase = trial.phase
        original_ack, original_wait = encoder.policy.ack, encoder.wait_until
        new_video = False

        def eligible():
            return (trial.announced and view.sampling_fps == 60 and not view.video_error
                    and supports_trial(view, encoder, receiver.fps)
                    and encoder.policy.high_refresh_ready(video=True))

        def acknowledge(sequence, *args, **kwargs):
            # _inputs has already checked lease, channel, ACK shape, type,
            # range and ready. Never replace the actual policy decision.
            ok = original_ack(sequence, *args, **kwargs)
            pair, trial.hint = trial.hint, None
            if ok and enabled:
                hint = pair[1] if pair and pair[0] == sequence else None
                phase.retire(sequence, hint, perf_counter(), healthy=eligible())
            return ok

        async def send(destination, mutex, kind, value, *args, **kwargs):
            nonlocal new_video
            if writer is destination:
                queued = kwargs.get('queued')
                if kind == b'J' and value.get('type') == 'ready':
                    names = value.get('capabilities', [])
                    if (enabled and not trial.announced and value.get('codec') == 'adaptive-v4'
                            and value.get('fps_limit') == 60 and 'h264' in names
                            and len(names) < 64 and CAPABILITY not in names):
                        value = {**value, 'capabilities': [*names, CAPABILITY]}

                        def announce():
                            if queued:
                                queued()
                            trial.announced = True

                        kwargs['queued'] = announce
                elif kind == b'J' and value.get('type') == 'state':
                    phase.reset()
                    new_video = False
                elif kind in (b'H', b'F', b'V'):
                    new_video = kind == b'H' and value[:2] == b'\x01\x02'
                    if not new_video:
                        phase.reset()
                    elif trial.announced and queued:
                        sequence, = struct.unpack_from('!I', value, 2)

                        def mark():
                            queued()
                            phase.queued(sequence, perf_counter())

                        kwargs['queued'] = mark
            await write(destination, mutex, kind, value, *args, **kwargs)

        async def wait(deadline):
            nonlocal new_video
            if enabled:
                deadline = trial.target(deadline, perf_counter(), eligible=new_video and eligible())
            new_video = False
            await original_wait(deadline)
            trial.targets.append((deadline, perf_counter()))

        with patch.object(receiver, '_write', send), \
                patch.object(encoder.policy, 'ack', acknowledge), patch.object(encoder, 'wait_until', wait):
            return await frames(writer, lock, encoder, closing, ready, view)

    with patch.object(receiver, '_inputs', primary), patch.object(receiver, '_read', receive), \
            patch.object(receiver, '_frames_v2', stream):
        yield trial
