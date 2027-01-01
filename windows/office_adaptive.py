"""Synthetic-image adaptive codec and bounded feedback, with no OS side effects.

Image/cache state belongs to the encoder worker. Only the small feedback policy
crosses threads; its lock never covers image encoding or network operations.
"""
from collections import OrderedDict, deque
from itertools import pairwise
import io
import struct
import threading
import time

from PIL import Image, ImageChops

from windows.office_delta import (FrameChange, TileEncoder, TileRepair, MAX_FRAME, TILE, VIDEO_COST_LIMIT,
                                  PATCH, HEADER as PNG_HEADER, is_frozen, snapshot, unchanged_outside)
from windows.office_budget import ALLOWED_RATES, DEFAULT_BURST_BYTES

VIDEO_HEADER = struct.Struct('!BBIHHHHBI')
# v2 retains desktop coordinates and adds the actual AVC raster before the length.
SCALED_VIDEO_HEADER = struct.Struct('!BBIHHHHBHHI')
# Negotiated H3/H4 and V2 add a desktop-pixel x/y/width/height before length.
REGION_HEADER = struct.Struct('!BBIHHHHBHHHHI')
SCALED_REGION_HEADER = struct.Struct('!BBIHHHHBHHHHHHI')
ACK_TIMEOUT = 120.0
MAX_OUTSTANDING_BYTES = 524288


class _VideoDelivery:
    """A per-stream AVC ceiling from *displayed* bytes, under the feedback lock.

    A fast local drain only measures the sender's socket buffer. Use cumulative
    presentation acknowledgments while a real queue is growing. Ordinary movie
    frames which happen to compress well cannot lower the bitrate ceiling.
    """
    MAX = 4000000
    STEP = 125000

    def __init__(self):
        self.limit = self.MAX
        self.samples = deque(maxlen=64)
        self.hold_until = 0
        self.healthy_since = None
        self.preview = self.route_ms = self.seed = self.repair_batch = None
        self.repairs = deque(maxlen=3)
        self.pc_ramp = False

    def note_repair(self, now, size, rtt):
        if self.preview is not None and size >= 8192 and 0 <= now - self.preview[0] <= 4:
            self.repairs.append((now, size, rtt))

    def check_route(self, now, route_ms):
        self.route_ms = route_ms
        rate = self._preview_rate(now, route_ms)
        # Subdivide only where one typical repair could occupy the window.
        # On faster links, too many small batches repaint the same edits.
        narrow = rate is not None and self.repair_window(now, route_ms) <= 32768
        self.repair_batch = max(8192, int(rate * .09)) if narrow else None
        pacing = self.repair_rate(now)
        if pacing is not None:
            # Even a path which can hold many repairs in flight must leave
            # space between them for fresh text, cursor and button feedback.
            self.repair_batch = max(8192, int(pacing * .065))
        if rate is None or self.seed is not None or len(self.repairs) < 3:
            return
        # Corroborate the initial JPEG with three independent large tile
        # deliveries. A slow initial decode, a cursor and tiny edits are
        # insufficient evidence for cutting the first movie's bitrate.
        for _, size, delay in self.repairs:
            if not .5 * size / rate <= delay - route_ms / 1000 <= 1.8 * size / rate + .04:
                return
        self.seed = self.repairs[-1][0], rate, route_ms

    def begin_motion(self, now):
        seed, self.seed = self.seed, None
        self.repairs.clear()
        if seed is None or self.limit != self.MAX or self.route_ms is None:
            return
        observed, rate, route_ms = seed
        if 0 <= now - observed <= 20 and abs(self.route_ms-route_ms) <= max(40, .25 * route_ms):
            target = max(750000, round(.86 * rate * 8 / self.STEP) * self.STEP)
            if target < self.MAX:
                self.limit = target
                self.hold_until = now + 2
                self.healthy_since = self.preview = None

    def reset_preview(self, preview=None):
        self.pc_ramp = False
        self.seed = None
        self.preview = preview
        self.repair_batch = None
        self.repairs.clear()

    def _preview_rate(self, now, route_ms):
        # The independent heartbeat separates propagation from serialization.
        if self.preview is None or route_ms is None:
            return None
        arrived, size, rtt = self.preview
        serial = rtt - route_ms / 1000
        if size < 65536 or serial < .25 or not 0 <= now - arrived <= 4:
            return None
        return size / serial

    def long_preview(self, now):
        if self.preview is None or self.route_ms is None or not 400 <= self.route_ms <= 3500:
            return False
        stamp, size, elapsed = self.preview
        transit = self.route_ms / 1000
        return (0 <= now-stamp <= 4 and size >= 65536
                and transit * .85 <= elapsed <= transit + 1)

    def repair_rate(self, now):
        """Pace repairs softly even if signing time biased the first estimate."""
        if not self.long_preview(now):
            return None
        _, size, delay = self.preview
        extra = delay - self.route_ms / 1000
        if extra < .10:
            return None
        # Small positive residuals are ambiguous. Limit bursts for a few
        # seconds without using the estimate to set the actual codec rate.
        return min(256 * 1024, size / extra)

    def repair_window(self, now, route_ms, measuring=False):
        if measuring and route_ms is None and self.preview is not None:
            # On startup even two early pings may be behind the JPEG. Admit
            # the first small batches while waiting, without assigning a rate.
            arrived, size, elapsed = self.preview
            if size >= 65536 and elapsed >= .4 and 0 <= now - arrived <= .75:
                return 49152
        # Do not put several hundred KiB of old PNG patches in front of new
        # edits. Leave one path's worth of bytes and a small scheduling margin.
        rate = self._preview_rate(now, route_ms)
        if rate is None:
            return MAX_OUTSTANDING_BYTES
        return max(32768, min(MAX_OUTSTANDING_BYTES, int(rate * (route_ms / 1000 + .075))))

    def start_video(self, now, route_ms):
        # Never infer a new AVC ceiling from the JPEG alone.
        if self.preview is None or route_ms is None or len(self.samples) < 3:
            return
        if 400 <= route_ms <= 3500 and 0 <= now - self.samples[-1][0] <= .8:
            # An initial key exchange can include substantial signing time.
            # Shorter actual round trips from this very video establish an
            # upper bound; using an old session-wide minimum can do the opposite.
            shortest = min(sample[3] for sample in self.samples)
            route_ms = min(route_ms, round(shortest * 1000))
        rate = self._preview_rate(now, route_ms)
        self.preview = None
        if rate is None or self.limit < self.MAX:
            return
        target = max(1000000, round(.74 * rate * 8 / self.STEP) * self.STEP)
        if target < self.limit:
            self.limit = target
            self.healthy_since = None
            self.hold_until = now + 2

    def bound_flight(self, baseline):
        # Even uncongested AVC will stutter if one round trip of pictures
        # exceeds the fixed acknowledgement budget. Do not enlarge the
        # queue. Keep a little space for an IDR and the next input response.
        if self.route_ms is None or baseline is None:
            return
        transit = min(self.route_ms / 1000, baseline)
        if transit < .9:
            return
        target = max(750000, round(.80 * MAX_OUTSTANDING_BYTES * 8 / transit / self.STEP) * self.STEP)
        if target < self.limit:
            self.limit = target
            self.healthy_since = None

    def reset_samples(self):
        self.samples.clear()
        self.healthy_since = None

    def observe(self, now, total, delay, rtt):
        if total is None:
            self.reset_samples()
            return
        recent = self.samples
        if recent and (now - recent[-1][0] > .75 or total <= recent[-1][1]):
            recent.clear()
            self.healthy_since = None
        recent.append((now, total, delay, rtt))
        while len(recent)>2 and now - recent[1][0] >= .55:
            recent.popleft()
        span = now - recent[0][0]
        count = total - recent[0][1]
        if span < .34 or len(recent)<6 or count < 16384:
            self.healthy_since = None
            return
        rate = 8 * count / span
        lower = min(recent[-i][2] for i in range(1, 5))
        # One keyframe may delay several following pictures. Their ACKs
        # arrive together while the queue is already draining. Require time
        # under pressure as well as a count, and disregard a falling tail.
        stressed_since = now
        # On the PC's initial 2 Mbps band, sustained moderate queue growth
        # can precede an expensive jump to 4 Mbps. React earlier only when
        # both a recent large preview and actual H1 deliveries corroborate it.
        # The preview uses the best observed RTT as a conservative floor.
        # Its duration never determines the target bandwidth.
        probing = (self.pc_ramp and self.limit == self.MAX and 1_250_000 <= rate < 2_500_000
                   and self._preview_rate(now, (rtt - delay) * 1000) is not None)
        threshold = .05 if probing else .10
        if lower >= threshold:
            for when, _, queued, _ in reversed(recent):
                if queued < threshold:
                    break
                stressed_since = when
        # A severe backlog needs a quicker cut than modest decoder jitter.
        duration = .16 if lower >= .18 else .32
        if now - stressed_since >= duration and delay >= recent[-4][2] - .04:
            self.healthy_since = None
            if now < self.hold_until:
                return
            # Reserve headroom for keyframes, TLS overhead and interaction.
            # One congested flight must not trigger several encoder resets.
            target = max(500000, round(.82 * rate / self.STEP) * self.STEP)
            if target < self.limit:
                self.limit = target
                self.hold_until = now + max(1.8, 2 * delay)
                recent.clear()
            return
        if self.limit == self.MAX or now < self.hold_until or rate < self.limit * .55 or now - stressed_since >= .12:
            self.healthy_since = None
            return
        if self.healthy_since is None:
            self.healthy_since = now
        elif now - self.healthy_since >= 8:
            # Probe one small step after sustained clean delivery. Never jump
            # straight back to the user's maximum after six good receipts.
            step = max(self.STEP, round(self.limit * .2 / self.STEP) * self.STEP)
            self.limit = min(self.MAX, self.limit + step)
            self.healthy_since = None


class _PcVideoFlight:
    """Cap PC picture debt without a separate path-delay measurement.

    Equal ACK delays can reflect a full decoder queue. Reusing that delay as
    network transit, then multiplying it by the *requested* FPS makes the queue
    grow again. Use the best delay of this uninterrupted run and the observed
    completion rate as a second, strictly smaller-or-equal allowance.
    """
    def __init__(self):
        self.receipts = deque(maxlen=12)
        self.reset()

    def reset(self, start_bytes=0):
        # Delayed ACKs from a different strategy still clear old byte debt,
        # but cannot establish this run's delay or presentation cadence.
        self.start_bytes = start_bytes
        self.receipts.clear()
        self.floor = None
        self.completed = 0

    def observe(self, now, rtt, count):
        if not count:
            return
        samples = self.receipts
        if samples:
            average = (samples[-1][0] - samples[0][0]) / max(1, len(samples) - 1)
            # Even the first two pictures may straddle a path change. Gaps
            # within one trip are normal on long routes with a small flight.
            if now - samples[-1][0] > max(.08, self.floor, 2.5 * average):
                self.reset(self.start_bytes)
        self.floor = rtt if self.floor is None else min(self.floor, rtt)
        self.completed += count
        samples.append((now, self.completed))

    def limit(self, fps):
        samples = self.receipts
        if len(samples) < 6:
            return 64
        # The faster quartile leaves room to probe past link jitter and
        # occasional large frames. One batched receipt cannot raise the cap.
        # Serial decoding sets a floor even on paths with long propagation.
        intervals = sorted((b - a) / (n - m)
                           for (a, m), (b, n) in pairwise(samples))
        period = intervals[len(intervals) // 4]
        if period > 0:
            fps = min(fps, 1 / period)
        return max(3, 2 + round(fps * self.floor))


class AdaptivePolicy:
    # Feedback must stay on one high-resolution clock. Python 3.10 on
    # Windows can quantize monotonic() to 15.625 ms, hiding short delays.
    def __init__(self, max_fps=60, *, pc_cadence=False):
        self.lock = threading.Lock()
        self._pc_flight = _PcVideoFlight() if pc_cadence else None
        self.max_fps = max(1, min(60, int(max_fps)))
        self.min_fps = 1
        self.fps, self.quality = min(30, self.max_fps), 85
        self.history = OrderedDict()
        self.outstanding_bytes = 0
        self.drain_ewma = self.ack_ewma = 0.0
        self.min_rtt = None
        self.queue_ewma = 0.0
        self.byte_ewma = self.bandwidth_ewma = 0.0
        self.good = 0
        self.strategy = None
        self._slow_png = False
        self._preview_sequence = None
        self._constrained = False
        self._clean_acks = 0
        self._last_ack_ms = 0
        self._warm_samples = 0
        self._consecutive_video = 0
        self._video_budget_waits = 0
        self._route_samples = None
        self._next_delay_cut = 0.0
        self._video_delivery = _VideoDelivery()
        self._video_bytes = 0
        self._small_receipts = deque(maxlen=36)
        self._interactive_flight = 0

    def begin_motion(self, now):
        with self.lock:
            self._video_delivery.begin_motion(now)

    def set_pc_startup(self, active):
        # This eligibility belongs to the first 2 Mbps encoder only. A
        # transition retires it without discarding a real bandwidth cap.
        with self.lock:
            self._video_delivery.pc_ramp = active

    def repair_target(self, maximum):
        with self.lock:
            return min(maximum, self._video_delivery.repair_batch or maximum)

    def startup_spacing(self, size, *, video=False, now=None):
        """Bound the initial burst on a long path without retuning the codec."""
        now = time.perf_counter() if now is None else now
        with self.lock:
            delivery = self._video_delivery
            if video and self._preview_sequence is not None and self._prime_allowed(now):
                return .125
            if self._constrained or not delivery.long_preview(now):
                return 0
            if video and self._warm_samples >= 3:
                return 0
            delay = 1/12 if video else 0
            rate = delivery._preview_rate(now, delivery.route_ms) if video else delivery.repair_rate(now)
            if size >= 4096 and rate is not None:
                delay = max(delay, size / (.86 * rate))
            return min(.14, delay)

    def video_limit(self):
        with self.lock:
            return self._video_delivery.limit

    def video_budget_limited(self):
        with self.lock:
            return self._video_budget_waits >= 3

    def pc_upgrade_ready(self):
        """A long, stable round trip alone is not a reason to hold back an upgrade."""
        with self.lock:
            if self._constrained or self.drain_ewma >= .012 or self.queue_ewma >= .04:
                return False
            # Do not let one fresh ACK erase recent congestion. Samples are
            # already bounded to a single run and a short feedback interval.
            samples = self._video_delivery.samples
            return len(samples) < 6 or sum(delay >= .04 for _, _, delay, _ in samples) < 4

    def high_refresh_ready(self, *, video=False):
        """A fast local socket alone cannot justify a faster capture clock."""
        with self.lock:
            if (self._warm_samples < 3 or self._preview_sequence is not None or self._constrained
                    or self.drain_ewma >= .012 or self.queue_ewma >= .04 or self.ack_ewma >= .12
                    or self.outstanding_bytes >= 131072 or (video and self._video_delivery.limit < _VideoDelivery.MAX)):
                return False
            # Small PNG edits can accumulate many frames of presentation debt
            # without approaching the byte limit. Never accelerate a stalled UI.
            return sum(not entry[2] for entry in self.history.values()) < 4 + round(self.ack_ewma * self.fps)

    def _back_off(self):
        # The first large ACK can arrive long before the socket actually
        # blocks. Stop building a large queue behind that first measurement.
        self._constrained = True
        self._clean_acks = 0

    def constrained(self):
        with self.lock:
            return self._constrained

    def _prime_allowed(self, now):
        # Only the adaptive mobile lane has an independent route estimate.
        # A long trip otherwise leaves a still image for the ENTIRE RTT.
        route = self._video_delivery.route_ms
        entry = self.history.get(self._preview_sequence)
        if (entry is None or route is None or not 400 <= route <= 3500 or
                self.strategy not in ('auto', 'video') or self._constrained or
                self.drain_ewma >= .025 or entry[2] or not 65536 <= entry[1] <= 196608):
            return False
        # Let the JPEG get ahead. At most one small, paced flight after it,
        # with a byte threshold checked before admitting each complete picture.
        age = now - entry[0]
        return (entry[1] / 327680 <= age <= route / 1000 + 1
                and self.outstanding_bytes - entry[1] < 98304)

    def may_prime_video(self, now):
        with self.lock:
            return self._prime_allowed(now)

    def may_prime_pc_video(self, sequence, now):
        """One small IDR on a clean, still unconfirmed PC startup preview.

        The PC protocol has no separate route estimate. Neither this wait
        nor the JPEG size provides evidence for increasing the flight.
        """
        with self.lock:
            if (self._pc_flight is None or self._preview_sequence != sequence
                    or len(self.history) != 1 or self._constrained or self.drain_ewma >= .025
                    or self.strategy not in ('auto', 'video')):
                return False
            sent, size, retired, _, _ = self.history[sequence]
            return (not retired and 98304 <= size <= 163840 and self.outstanding_bytes == size
                    and max(.32, size / 327680) <= now - sent <= .85)

    def preview_pending(self):
        with self.lock:
            return self._preview_sequence is not None

    def delivery(self):
        with self.lock:
            return self.outstanding_bytes, self._last_ack_ms, self._constrained

    def pc_motion_ready(self):
        """Require a presented picture, a clear queue and less than two frames of delay."""
        with self.lock:
            return (self._pc_flight is not None and self.max_fps == 60 and self._warm_samples > 0
                    and self._preview_sequence is None and not self.outstanding_bytes
                    and not self._constrained and self._last_ack_ms < 33
                    and self.drain_ewma < .012 and self.queue_ewma < .04)

    def png_delivered(self, elapsed):
        # Includes deliberate budget waits, unlike the congestion estimator.
        # A slow completed batch matters even on an otherwise fast network.
        with self.lock:
            self._slow_png = elapsed >= .75

    def slow_png(self):
        with self.lock:
            return self._slow_png

    def configure_strategy(self, strategy):
        if strategy not in ('office','auto','video'):
            raise ValueError('Unsupported feedback strategy')
        with self.lock:
            if strategy==self.strategy:
                return
            self.strategy=strategy
            if self._pc_flight is not None:
                self._pc_flight.reset(self._video_bytes)
            self._small_receipts.clear()
            self._interactive_flight = 0
            self._video_delivery = _VideoDelivery()
            self.fps=self.max_fps if strategy=='office' else min(30,self.max_fps)
            self.quality=85
            self.drain_ewma=self.ack_ewma=self.queue_ewma=0.0
            self.byte_ewma=self.bandwidth_ewma=0.0
            self.min_rtt=None
            self._warm_samples=0
            self._video_budget_waits = 0
            self._route_samples = None
            self._next_delay_cut = 0.0
            self.good=0

    def settings(self):
        with self.lock:
            if self._preview_sequence is not None:
                return min(self.fps, 15), self.quality
            if self._constrained and self.strategy in ('auto', 'video'):
                # Short updates can overlap propagation on a measured long
                # route. Only tiny confirmed updates can go above 12 Hz.
                if self._interactive_flight:
                    return min(self.max_fps, 18 if self._interactive_flight > 16 else 12), self.quality
                return min(self.fps, 12), self.quality
            return self.fps, self.quality

    def reset_delivery(self):
        """Cancel render debt on a display pause while retaining known late ACKs."""
        with self.lock:
            if self._pc_flight is not None:
                self._pc_flight.reset(self._video_bytes)
            self._slow_png = False
            self._small_receipts.clear()
            self._interactive_flight = 0
            self._preview_sequence = None
            self._video_delivery.reset_preview()
            self._video_delivery.reset_samples()
            self._consecutive_video = 0
            self._warm_samples = 0
            self._video_budget_waits = 0
            self._route_samples = None
            self._next_delay_cut = 0.0
            for record in self.history.values():
                record[2] = True
            self.outstanding_bytes = 0

    def _adjust(self, congested, healthy):
        if self.strategy=='office':
            # Like the original office path: serialized sends and bounded ACK
            # debt already pace capture. Do not add a second, sticky FPS penalty.
            return
        if congested:
            self.fps = max(self.min_fps, self.fps * .8)
            self.quality = max(65, self.quality - 5)
            self.good = 0
        elif healthy:
            self.good += 1
            if self.good >= 8:
                self.fps = min(self.max_fps, self.fps + 2)
                self.quality = min(92, self.quality + 2)
                self.good = 0
        else:
            self.good = 0

    def sent(self, sequence, size, now=None, *, preview=False, video=False):
        now = time.perf_counter() if now is None else now
        with self.lock:
            if len(self.history) >= 64:
                if not next(iter(self.history.values()))[2]:
                    raise RuntimeError('Feedback history full')
                self.history.popitem(last=False)
            if video and not self._consecutive_video:
                self._warm_samples = 0
            if self._pc_flight is not None and not video and self._consecutive_video:
                self._pc_flight.reset(self._video_bytes)
            self._consecutive_video = min(4,self._consecutive_video+1) if video else 0
            if video:
                self._video_bytes += size
            self.history[sequence] = [now, size, False, 0 < self._consecutive_video <= 3,
                                      self._video_bytes if video else None]
            self.outstanding_bytes += size
            # v3's first visual is independently displayable. Wait for its
            # real UI ACK before committing a potentially huge PNG reset.
            if preview and self.strategy is not None:
                self._preview_sequence = sequence

    def drained(self, size, elapsed, *, budget_wait=0.):
        with self.lock:
            # Deliberate token waits count only toward the AVC cadence probe.
            # They never enter socket pressure or delivery rate estimates.
            if self._consecutive_video and budget_wait >= .01:
                self._video_budget_waits = min(3, self._video_budget_waits + 1)
            else:
                self._video_budget_waits = 0
            if elapsed >= .08:
                self._small_receipts.clear()
                self._interactive_flight = 0
                self._route_samples = None
            if self.strategy is not None and elapsed >= .35:
                self._back_off()
            self.drain_ewma = .5 * self.drain_ewma + .5 * max(0, elapsed)
            self.byte_ewma = .75 * self.byte_ewma + .25 * size
            bandwidth = size / max(.001, elapsed)
            self.bandwidth_ewma = .75 * self.bandwidth_ewma + .25 * bandwidth
            # Bytes relative to observed drain throughput also constrain pacing.
            pressure = self.byte_ewma / max(1, self.bandwidth_ewma)
            self._adjust(self.drain_ewma > .08 or pressure > .1,
                         self.drain_ewma < .025 and self.queue_ewma < .08)

    def _queue_delay(self, rtt):
        # Longer paths have more presentation and scheduling jitter. Keep
        # some room for it, bounded even on a very slow path.
        margin = min(.2, .2 * self.min_rtt)
        return max(0.0, rtt - self.min_rtt - margin)

    def _observe_route(self, entry, rtt, now):
        # A route can change mid-session. Only raise the delivery baseline
        # after fresh, small frames also see the new, stable delay. Frames
        # already in flight at the first slow ACK cannot prove that.
        if (self._queue_delay(rtt) < .08 or self.drain_ewma >= .025
                or self._preview_sequence is not None or entry[1] > 65536
                or self.outstanding_bytes >= MAX_OUTSTANDING_BYTES // 2):
            self._route_samples = None
            return
        if self._route_samples is not None:
            first, last, initial, low, high, count = self._route_samples
            low, high = min(low, rtt), max(high, rtt)
            # Do not ratchet the baseline upwards while the queue is
            # growing, even if several adjacent samples are close together.
            spread = min(.45, .13 + low * .35)
            if 0 <= now - last <= max(2, 2 * low) and high - low <= spread:
                if (count + 1 >= 6 and now - first >= .6 and entry[0] >= first
                        and rtt <= initial + .03):
                    self.min_rtt = low
                    self.queue_ewma = 0.0
                    self._route_samples = None
                    self._next_delay_cut = 0.0
                else:
                    self._route_samples = first, now, initial, low, high, count + 1
                return
        self._route_samples = now, now, rtt, rtt, rtt, 1

    def _retire_locked(self, sequence):
        # TLS and UI delivery are ordered. A later applied frame also confirms
        # earlier frames; uint32 wrap is handled by insertion order.
        confirmed_video = 0
        for key, record in self.history.items():
            if not record[2]:
                if (self._pc_flight is not None and record[4] is not None
                        and record[4] > self._pc_flight.start_bytes):
                    confirmed_video += 1
                self.outstanding_bytes -= record[1]
                record[2] = True
                if self._preview_sequence == key:
                    self._preview_sequence = None
            if key == sequence:
                break
        return confirmed_video

    def ack(self, sequence, now=None):
        now = time.perf_counter() if now is None else now
        with self.lock:
            entry = self.history.get(sequence)
            if entry is None:
                return False
            if entry[2]:
                return True  # Repeated known ACK is harmless, with no policy update.
            if (self._pc_flight is not None and entry[4] is not None
                    and entry[4] <= self._pc_flight.start_bytes):
                # A receipt from the previous PC video run still releases
                # bytes, but cannot set the current path's latency floor.
                self._retire_locked(sequence)
                return True
            rtt = max(0, now - entry[0])
            self._last_ack_ms = int(rtt * 1000)
            # A cold codec can take longer than half a second to admit its
            # first three samples. Keep the small window and byte budget, but
            # do not classify those samples as sustained path congestion.
            # Socket backpressure and timeouts remain authoritative.
            cold = entry[3] and self.drain_ewma < .025 and self.outstanding_bytes < 196608
            # Late tile ACKs from the previous canvas are common on long
            # paths. Only receipts for the new codec may warm its window.
            current_codec = not self._consecutive_video or entry[4] is not None
            if current_codec and not cold and sequence != self._preview_sequence and self._warm_samples < 3:
                self._warm_samples += 1
            self.ack_ewma = .5 * self.ack_ewma + .5 * rtt
            self.min_rtt = rtt if self.min_rtt is None else min(self.min_rtt, rtt)
            adaptive = self.strategy in ('auto', 'video')
            if (adaptive and sequence != self._preview_sequence and self.drain_ewma < .025
                    and entry[1] <= 32768 and .18 <= rtt <= 4.5):
                self._small_receipts.append((entry[0], now, rtt, entry[1]))
            else:
                self._small_receipts.clear()
                self._interactive_flight = 0
            if adaptive and sequence == self._preview_sequence:
                # The first IDR may be encoding (only the V1 in history),
                # waiting for its byte budget or already enqueued. Its 2 Mbps
                # ramp must survive the V1 receipt in each of those cases.
                keep_ramp = (self._pc_flight is not None and self._video_delivery.pc_ramp
                             and (len(self.history) == 1 or self._consecutive_video == 1))
                self._video_delivery.reset_preview((now, entry[1], rtt))
                if keep_ramp:
                    self._video_delivery.pc_ramp = True
            elif adaptive and entry[4] is None and not self._consecutive_video:
                self._video_delivery.note_repair(now, entry[1], rtt)
            if adaptive:
                self._video_delivery.observe(now, None if cold else entry[4], rtt - self.min_rtt, rtt)
            if adaptive and not cold:
                self._observe_route(entry, rtt, now)
            excess = self._queue_delay(rtt) if adaptive else rtt - self.min_rtt
            if cold:
                excess = 0
            if self.strategy is not None and not cold:
                preview = self.history.get(self._preview_sequence)
                # A delayed but consistent propagation interval is not a
                # blocked decoder. Preserve the full stall test above it.
                route = self._video_delivery.route_ms or 0
                transit = route / 1000 if 400 <= route <= 3500 else 0
                slow_preview = preview is not None and now - preview[0] >= 1.0 + transit
                if slow_preview or excess >= .45:
                    self._back_off()
                elif self._constrained:
                    # Don't clear a slow-link finding on duplicate ACKs or a
                    # single fast packet. A steady high RTT can still recover.
                    if excess < .12 and self.drain_ewma < .08:
                        self._clean_acks += 1
                        if self._clean_acks >= 6:
                            self._constrained = False
                    else:
                        self._clean_acks = 0
            # Stable propagation delay is not congestion. Only delay above the
            # observed baseline, write blocking and outstanding bytes matter.
            self.queue_ewma = .5 * self.queue_ewma + .5 * excess
            confirmed_video = self._retire_locked(sequence)
            if self._pc_flight is not None and entry[4] is not None and self._consecutive_video:
                self._pc_flight.observe(now, rtt, confirmed_video)
            saturated = self.outstanding_bytes >= MAX_OUTSTANDING_BYTES
            if adaptive and self.queue_ewma > .15 and not saturated:
                # A batch of delayed ACKs reflects one earlier queue. Allow
                # new frames to see the previous cut before applying another.
                # Socket pressure and the in-flight limits remain independent.
                # For small updates on a freely draining socket the byte
                # and frame windows already slow delivery. Retain enough
                # samples to notice when the path improves.
                light = (self.fps <= 6 and self.drain_ewma < .025
                         and self.outstanding_bytes < 32768 and entry[1] <= 32768)
                if light or excess < .08 or now < self._next_delay_cut:
                    self.good = 0
                    return True
                self._next_delay_cut = now + min(1, max(.25, rtt))
            self._adjust(self.queue_ewma > .15 or saturated, self.queue_ewma < .08 and self.drain_ewma < .025)
            return True

    def _small_window(self, now, pending, route_ms):
        """Overlap small updates on a confirmed long route.

        Large variable propagation can keep the three-frame emergency window
        full even with a few KB outstanding. Require independent heartbeat
        evidence and distinct completed flights. A single late burst, frozen
        decoder or slowly draining socket cannot arm this path.
        """
        samples = self._small_receipts
        if (route_ms is None or not 250 <= route_ms <= 3500 or self.drain_ewma >= .025
                or len(samples) < 4 or now - samples[-1][1] > 4
                or samples[-1][0] < samples[0][1] or samples[-1][1] - samples[0][1] < .25):
            return 0
        transit = route_ms / 1000
        current = [item for item in samples if now-item[1] <= 8]
        if len(current) < 4 or current[-1][0] < current[0][1]:
            return 0
        times = sorted(item[2] for item in current)
        best = times[0]
        if (best > transit + .9 or best < transit * .35
                or (pending and now-pending[0][0] > min(4., 2*transit+1.4))):
            return 0
        # A jittery route's minimum can be much smaller than its usual
        # travel time. Be more permissive only for recent small, independent
        # updates. Ordered presentation, ACK timeout and byte caps still apply.
        effective = min(2*transit+.15, times[len(times)//2])
        quiet = len(current) >= 8 and all(item[3] <= 4096 for item in current[-8:])
        if quiet and all(item[1] <= 4096 for item in pending):
            return min(24, 4 + round(effective * 18))
        return min(16, 3 + round(effective * 12))

    def can_capture(self, now=None, *, video=False, route_ms=None, measuring=False):
        now = time.perf_counter() if now is None else now
        with self.lock:
            pending = [record for record in self.history.values() if not record[2]]
            if pending and now - pending[0][0] >= ACK_TIMEOUT:
                raise TimeoutError('Render acknowledgment timed out')
            # No dependent video or queued tile repair behind the single
            # provisional IDR. ACK timeout and real cumulative receipts above
            # remain authoritative, even if the decoder never shows the JPEG.
            if self._pc_flight is not None and self._preview_sequence is not None and self._consecutive_video:
                return False
            # While the preview is pending the encoder already holds back
            # pixel updates. A large first image must not block cursor metadata.
            self._interactive_flight = 0
            if measuring:
                self._video_delivery.check_route(now, route_ms)
            if self._constrained and self._preview_sequence is None:
                if measuring:
                    self._interactive_flight = self._small_window(now, pending, route_ms)
                byte_limit = 32768
                if (not video and self._interactive_flight and all(entry[1] < 16384 for entry in pending)):
                    # Let several independent, short repair strips share the
                    # path. A large patch, stale ACK or drain cancels this.
                    byte_limit = min(131072, 12288 * self._interactive_flight)
                return self.outstanding_bytes < byte_limit and len(pending) < (self._interactive_flight or 3)
            window = 64
            if video:
                if measuring and self._preview_sequence is not None and self._consecutive_video:
                    # Before the real first draw, never enlarge the allowance
                    # using codec ACKs left over from a previous geometry.
                    return (self._prime_allowed(now)
                            and len(pending) < min(16, 3 + round(route_ms * .008)))
                self._video_delivery.start_video(now, route_ms)
                # Tiny inter frames can queue for seconds long before they hit
                # the byte limit. Bound display debt in frames, not just bytes.
                # Do not size the pipeline from a single cold preview. Once
                # warm, keep a path's worth of frames plus two decode slots.
                baseline = self.min_rtt if self._warm_samples >= 3 else 0
                if (measuring and self._consecutive_video and self.strategy in ('auto','video')
                        and self.outstanding_bytes >= MAX_OUTSTANDING_BYTES * .75):
                    self._video_delivery.bound_flight(baseline)
                window = min(64, max(3, 2 + round((baseline or 0) * self.fps)))
                if self._pc_flight is not None and route_ms is None:
                    window = min(window, self._pc_flight.limit(self.fps))
                if route_ms is not None:
                    # A decoder running behind presents late even over loopback.
                    # Do not turn that delay into more queued frames. Leave
                    # three local slots and account for propagation separately.
                    window = min(window, 3 + round(route_ms * self.fps / 1000))
                    if measuring and self._warm_samples < 3 and self._video_delivery.long_preview(now):
                        # After a real preview ACK, allow only one gently paced
                        # flight, at most 24 frames or 192 KiB. This prevents
                        # three instantaneous AVC frames and then a whole RTT
                        # of silence. Normal budgeting still applies.
                        if self.outstanding_bytes >= 196608:
                            return False
                        window = min(24, 3 + round(route_ms * min(12, self.fps) / 1000))
            elif self.outstanding_bytes >= self._video_delivery.repair_window(now, route_ms, measuring):
                return False
            return self.outstanding_bytes < MAX_OUTSTANDING_BYTES and len(pending) < window


class _VideoTileChange:
    """Exact whole-tile queries for an active PC video cost probe only."""
    scroll = None

    def __init__(self, old, new):
        self.old, self.new = old, new
        self.before, self.after = old.load(), new.load()
        self.box = (0, 0, *old.size)

    @classmethod
    def detect(cls, old, new):
        w, h = new.size
        if (old is new or old.size != new.size or old.mode != 'RGB' or new.mode != 'RGB'
                or min(w, h) < 360 or w * h > 1920 * 1080):
            return None
        delta = cls(old, new)
        # Two opposite corners prove the exact bounds without a full RGB delta.
        if delta.before[0, 0] == delta.after[0, 0] or delta.before[w-1, h-1] == delta.after[w-1, h-1]:
            return None
        # Any full-width scroll of at least TILE rows includes a complete
        # aligned TILE/2-row strip. Sample four columns with unchanged row
        # coordinates. If even one strip might match, defer to FrameChange
        # for its full search and pixel verification. Never infer a copy.
        left, right = (im.resize((4, h), Image.Resampling.NEAREST).tobytes() for im in (old, new))
        stride = (TILE // 2) * 4 * 3
        if any(right[i:i+stride] in left for i in range(0, len(right)-stride+1, stride)):
            return None
        return delta

    def has_changes(self, box):
        x, y, right, bottom = box
        before, after = self.before, self.after
        if before[x, y] != after[x, y]:
            return True
        center = (x + right) // 2, (y + bottom) // 2
        if before[center] != after[center] or before[right-1, bottom-1] != after[right-1, bottom-1]:
            return True
        # A matching sample cannot suppress an edit, even one changed bit.
        return self.old.crop(box).tobytes() != self.new.crop(box).tobytes()


class AdaptiveEncoder:
    def __init__(self, policy=None, enable_video=False):
        self.policy = policy or AdaptivePolicy()
        self.tiles = TileEncoder()
        self.sequence = 0
        self.previous = None
        self.cursor = None
        self.lossy = False
        self.last_change = 0.0
        self.enable_video = bool(enable_video)
        self.video_failed = False
        self.video_encoder = None
        self.motion_since = None
        self.last_large = None
        self.video_parameters = None
        self.video_fps = None
        self._bounded_video = False
        self._picture_times = deque(maxlen=90)
        self._fast_picture_at = None
        self._lower_cadence_at = None
        self.video_parameter_time = 0.0
        self.image_cost_ewma = self.image_rate_ewma = 0.0
        self.image_cost_time = None
        self.image_cost_samples = 0
        # None retains the original v1/v2 behavior. Only v3 config opts in.
        self.strategy = None
        self.limit_kbps = 1024
        self.compact_video = False
        self._diagnostic = {'codec': 'control', 'reason': 'office'}
        self._failure_reason = None
        self._cost_tiles = TileEncoder()
        self._cost_sample_time = None
        self._motion_probe = None
        self._expensive_since = self._quiet_since = None
        self._scroll_still = None
        self._switch_time = None
        self._force_png = False
        self.pc_tiles = False
        self._pc_prime = False
        self._prime_sample = None
        self.mobile_tiles = False  # v4 accepts exact progressive repairs over a JPEG base.
        self.regions = False
        self.mobile_60 = False
        self.pc_cadence = False  # PC H1 pacing only. Does not enable any mobile header.
        self._window = None
        self.dict_tiles = False  # optional, explicitly negotiated by v4 viewers
        self._video_region = False
        self._repair = None

    def configure_strategy(self, strategy, limit_kbps=1024, compact_video=False):
        """Opt in to v3 strategy, called only by the owning encoder worker.

        Before congestion feedback, native video uses a 1 Mbps floor and
        compact video halves the target. A slow v4 route may cap either
        stream as low as 500 kbps. MediaBudget still gates actual bytes.
        """
        if strategy not in ('office', 'auto', 'video'):
            raise ValueError('Unsupported image strategy')
        if type(limit_kbps) is not int or limit_kbps not in ALLOWED_RATES:
            raise ValueError('Unsupported media rate')
        changed = strategy != self.strategy
        leaving_low_rate = self.limit_kbps <= 1024 < limit_kbps
        if ((self.mobile_60 or self.pc_cadence)
                and (changed or self.limit_kbps != limit_kbps or self.compact_video != compact_video)):
            self._picture_times.clear()
            self._fast_picture_at = self._lower_cadence_at = None
            if self.pc_cadence:
                self._pc_prime = False
                self.policy.set_pc_startup(False)
        self.strategy, self.limit_kbps = strategy, limit_kbps
        self.compact_video = compact_video
        self.policy.configure_strategy(strategy)
        if self._repair is not None and (strategy == 'office' or leaving_low_rate):
            self._force_png = True
            self._repair = None
        if changed:
            self._expensive_since = self._quiet_since = None
            if strategy == 'office':
                self._force_png = self._force_png or self.video_encoder is not None
                self._close_video()
            if self._failure_reason is None:
                self._diagnostic = {'codec': self._diagnostic['codec'], 'reason': 'office'}

    def diagnostics(self):
        """Fresh snapshot; the encoder worker copies this to the TLS owner."""
        return dict(self._diagnostic)

    def _diagnose(self, codec, reason):
        self._diagnostic = {'codec': codec, 'reason': self._failure_reason or reason}

    @staticmethod
    def _copy_tiles(source):
        clone = TileEncoder()
        clone.previous, clone.cursor = source.previous, source.cursor
        clone.sequence = source.sequence
        clone.last_scroll = source.last_scroll
        clone.cache = source.cache.copy()
        clone.dictionary = source.dictionary
        clone.sources = source.sources.copy()
        clone.destinations = source.destinations.copy()
        clone.patterns = source.patterns.copy()
        clone.stats = source.stats.copy()
        return clone

    def _record_image_cost(self, frames, now, changed):
        if not changed:
            return
        size = sum(len(body) for _, body in frames)
        previous = self.image_cost_time
        expensive = size >= 32768 or (previous is not None and
                    size / max(.001, now - previous) >= 131072)
        # Two first-use palette tiles may be costly on noisy static borders;
        # require repeated incremental cost before abandoning the PNG cache.
        self.image_cost_samples = min(3, self.image_cost_samples + 1) if expensive else 0
        if previous is None or now - previous > .75:
            self.image_cost_ewma, self.image_rate_ewma = float(size), 0.0
        else:
            self.image_cost_ewma = .5 * self.image_cost_ewma + .5 * size
            rate = size / max(.001, now - previous)
            self.image_rate_ewma = .5 * self.image_rate_ewma + .5 * rate
        self.image_cost_time = now

    def _costly_motion(self, now):
        return (self.image_cost_samples >= 3 and self.image_cost_time is not None and
                now - self.image_cost_time <= .75 and
                (self.image_cost_ewma >= 32768 or self.image_rate_ewma >= 131072))

    def _close_video(self):
        self._scroll_still = None
        self._window = None
        self._motion_probe = None
        if self.video_encoder is not None:
            if self.pc_cadence:
                self.policy.set_pc_startup(False)
            self.video_encoder.close()
        self.video_encoder = None
        self.video_parameters = None
        self.video_fps = None
        self._picture_times.clear()
        self._fast_picture_at = self._lower_cadence_at = None

    def configure_video(self, enabled, decode_failed=False):
        """Configure capability, distinguishing a decoder error from user pause.

        v3's video_error operation explicitly supplies decode_failed=True. A
        display/video toggle is reversible and never fabricates a failure.
        """
        if not enabled:
            self._pc_prime = False
        if not enabled and self._repair is not None:
            self._repair = None
            self._force_png = True
        if self.strategy is not None and not enabled and self.video_encoder is not None:
            self._force_png = True
        if self.strategy is not None and decode_failed and not self.video_failed:
            self.video_failed = True
            self._failure_reason = 'video_decode_failed'
            self._force_png = True
            self._diagnose(self._diagnostic['codec'], 'video_decode_failed')
        self.enable_video = bool(enabled) and not self.video_failed
        if not self.enable_video:
            self._close_video()
            self.motion_since = self.last_large = None

    def close(self):
        # A disconnected session no longer needs a canvas or RGB dictionary.
        self.request_reset()

    def request_reset(self):
        """Forget delivered pixels after a display/config transition, not sequence."""
        self._pc_prime = False
        self._prime_sample = None
        self._video_region = False
        self._close_video()
        self._repair = None
        self.previous = None
        self.cursor = None
        self.lossy = False
        self.last_change = 0.0
        self.motion_since = self.last_large = None
        self.tiles.previous = None
        self.tiles.cursor = None
        self.tiles.last_scroll = None
        self.tiles.clear()
        self.image_cost_ewma = self.image_rate_ewma = 0.0
        self.image_cost_time = None
        self.image_cost_samples = 0
        self._cost_tiles = TileEncoder()
        self._cost_sample_time = None
        self._expensive_since = self._quiet_since = None
        self._switch_time = None
        self._force_png = False

    def _motion_window(self, image, change, *, preview=False):
        """Union of dirty tiles since the last *exact* mobile bitmap.

        The AVC raster itself remains full-size (or negotiated 2/3). Only the
        visible window changes, so growth never restarts a working decoder.
        A full-surface stream has no guaranteed bitmap underneath to reuse.
        """
        if (not self.regions or not self.mobile_tiles or self.strategy != 'auto'
                or self._force_png or self.previous is None or self.previous.size != image.size):
            return None
        retained = self._window
        if preview and self._repair is not None:
            # A subsequent fallback JPEG can replace the whole previous
            # JPEG region. Never treat a partly repaired full preview as
            # an exact background or a base for a new video surface.
            retained = self._repair.region
        if self.lossy and not retained:
            return None
        # While the movie plays, its whole existing extent is already shown
        # on the video layer. Only outside pixels can enlarge that extent.
        if (change is None and self.mobile_60 and retained and not preview
                and unchanged_outside(self.previous, image, retained)):
            return retained
        # Fast motion classification samples pixels. It cannot prove that
        # another pixel (such as a caret) outside a movie is unchanged.
        box = (change or FrameChange(self.previous, image)).box
        if box is None:
            return retained
        left, top, right, bottom = box
        if retained is not None:
            x, y, w, h = retained
            left, top = min(x, left), min(y, top)
            right, bottom = max(x + w, right), max(y + h, bottom)
            if preview and self._repair is not None:
                # Edits outside the old window may still be waiting for
                # their first tile. The latest snapshot already has them.
                for x, y in self._repair.edits:
                    left, top = min(x, left), min(y, top)
                    right, bottom = max(x + TILE, right), max(y + TILE, bottom)
        left, top = left // TILE * TILE, top // TILE * TILE
        right = min(image.width, (right + TILE - 1) // TILE * TILE)
        bottom = min(image.height, (bottom + TILE - 1) // TILE * TILE)
        if (right-left) * (bottom-top) * 2 > image.width * image.height:
            return None
        return left, top, right-left, bottom-top

    def _picture_rate(self, now, changed):
        # Sampling at 60 Hz doesn't make a 30 Hz movie a 60 Hz one. Changing
        # the AVC cadence changes the SPS and may restart a hardware decoder.
        times = self._picture_times
        while times and now - times[0] > 1.25:
            times.popleft()
        if changed:
            times.append(now)
        duration = now - times[0] if times else 0
        return (len(times) - 1) / duration if duration >= .85 else 0

    def _feedback_video_fps(self, now, changed, sampling, full_rate):
        rate = self._picture_rate(now, changed)
        # A movie may speed up in an already warm 30 Hz stream. Five actual
        # changes in 77 ms establish demand before the larger 30 Hz pictures
        # use up the burst. Retain that evidence through the IDR cooldown.
        if changed and len(self._picture_times) >= 5 and now - self._picture_times[-5] <= 4 / 52:
            self._fast_picture_at = now
        if not full_rate or sampling < 45 or not rate:
            return 30
        # Require clean receipts for every promotion. A single late ACK
        # should not restart a working decoder. Sustained slower presentation
        # is reflected in the picture rate and the independent bitrate cap.
        ready = self.policy.high_refresh_ready(video=True)
        if sampling >= 60 and (ready or self.video_fps == 60):
            fast = now - self._fast_picture_at if self._fast_picture_at is not None else float('inf')
            limited = self.video_fps in (30, 45) and fast <= 2 and self.policy.video_budget_limited()
            # Coalesce a fast warm-up with the bitrate increase even while the
            # 1.25 s average still includes the original 30 Hz samples.
            if rate >= (47 if self.video_fps == 60 else 50) or (fast <= .4 and rate >= 39) or limited:
                return 60
        if self.video_fps in (45, 60):
            # When a 60 Hz clip changes to 30 Hz the longer average passes
            # through 45. Check the latest 400 ms before paying for two IDRs.
            if self.video_fps == 60 and sum(now - t <= .4 for t in self._picture_times) <= 14:
                return 30
            return 45 if rate >= 34 else 30
        return 45 if ready and rate >= 39 else 30

    def _h264(self, image, cursor, now, window=None, *, changed=True, provisional=False):
        # Feedback maps to broad bands, sampled at most every two seconds.
        sampling, quality = self.policy.settings()
        constrained = self.strategy in ('auto', 'video') and self.policy.constrained()
        bitrate = 1000000 if quality <= 70 else (2000000 if quality <= 87 else 4000000)
        if self.strategy is not None:
            cap = max(1000000, self.limit_kbps * 1000)
            bitrate = max(band for band in (1000000, 2000000, 4000000)
                          if band <= min(cap, bitrate))
        desktop = image.size
        # Never downsample text tiles, repair frames, the motion history or input.
        # Round each dimension to the nearest even 2/3 size for 4:2:0 AVC.
        scaled = self.compact_video and min(desktop) >= 720
        header = SCALED_VIDEO_HEADER if scaled else VIDEO_HEADER
        if window:
            header = SCALED_REGION_HEADER if scaled else REGION_HEADER
        size = tuple(2 * ((side + 1) // 3) for side in desktop) if scaled else desktop
        if scaled:
            bitrate //= 2
            cap //= 2
        eligible = (self.strategy in ('auto', 'video') and size[0] * size[1] <= 1920 * 1080)
        pc_ramp = eligible and self.pc_cadence and self.limit_kbps == 4096
        if self.strategy in ('auto', 'video'):
            if self.video_encoder is None:
                self.policy.begin_motion(now)
            cap = min(cap, self.policy.video_limit())
            bitrate = min(bitrate, cap)
        if constrained:
            bitrate = 500000
        # At 4 Mbps, budgeting an access unit for 1/30 of a second can
        # throttle a healthy 60 Hz link behind MediaBudget. Raise the AVC
        # rate-control cadence only at the top feedback band. The token
        # bucket, lossless repair and actual desktop dimensions do not change.
        fps = 30
        if pc_ramp or (eligible and self.mobile_tiles and self.mobile_60 and self.limit_kbps == 4096):
            full_rate = 2000000 if scaled else 4000000
            # Leave room for the first motion observations on a warm desktop.
            # 30 Hz at the full bitrate could otherwise exhaust all the tokens.
            if self.video_encoder is None and self.policy.max_fps >= 60 and self.policy.high_refresh_ready(video=True):
                bitrate = min(bitrate, full_rate // 2)
            fps = self._feedback_video_fps(now, changed, sampling, bitrate == full_rate)
            # Coalesce the cold bitrate and clock changes. Avoid a large
            # IDR while receipts show pressure, but let the normal policy
            # probe again after eight seconds. A new stable route can stay
            # above the previous RTT floor without a real queue.
            age = now - self.video_parameter_time
            if (self.video_fps == 30 and fps < 60 and bitrate == full_rate
                    and self.video_parameters[2] < bitrate and self.policy.max_fps >= 60
                    and ((sampling >= 39 and age < 2.75)
                         or (pc_ramp and age < 8 and not self.policy.pc_upgrade_ready()))):
                fps, bitrate = self.video_fps, self.video_parameters[2]
            if (self.video_fps in (45, 60) and fps < self.video_fps
                    and bitrate == full_rate and sampling >= 45):
                # Never relax actual pacing, queue limits or rate caps. Wait
                # only on changing the nominal AVC clock, which costs an IDR.
                if self._lower_cadence_at is None:
                    self._lower_cadence_at = now
                if now - self._lower_cadence_at < .65:
                    fps = self.video_fps
            else:
                self._lower_cadence_at = None
        else:
            if eligible and bitrate == 4000000 and sampling >= 45:
                fps = 60 if self.strategy == 'video' and sampling >= 60 else 45
            if self.strategy == 'auto' and (self.pc_tiles or self.mobile_tiles):
                if self._picture_rate(now, True) < (34 if self.video_fps == 45 else 39):
                    fps = 30
        if constrained and self.mobile_tiles:
            # The 12 Hz emergency cadence gets a full 1/12 s per picture,
            # instead of encoding at 30 Hz and discarding most of its budget.
            fps = 12
        parameters = (*size, bitrate)
        starting = self.video_encoder is None
        reset = starting
        if not reset and (parameters[:2] != self.video_parameters[:2] or
                          (constrained and not self._bounded_video) or
                          (self.strategy is not None and self.video_parameters[2] > cap) or
                          (now - self.video_parameter_time >= 2 and
                           (parameters != self.video_parameters or constrained != self._bounded_video
                            or fps != self.video_fps))):
            self._close_video()
            reset = True
        try:
            from windows.office_video import H264Encoder
            if reset:
                self.video_encoder = H264Encoder(*size, fps=fps, bitrate=bitrate,
                                                 low_bandwidth=constrained, rolling_refresh=self.mobile_tiles)
                self._bounded_video = constrained
                self.video_parameters = parameters
                self.video_fps = fps
                self.video_parameter_time = now
                if starting and pc_ramp and fps == 30 and bitrate == 2_000_000:
                    self.policy.set_pc_startup(True)
            if scaled:
                unit = self.video_encoder.encode_compact(image)
            elif not changed and not reset and self.previous is image and is_frozen(image):
                # A tile packet can retire a viewer's AVC predictor. Preserve
                # the continuous stream but skip re-packing the same RGB plane.
                unit = self.video_encoder.encode_repeat(image)
            else:
                unit = self.video_encoder.encode(image)
            if provisional and len(unit) + header.size + 5 > DEFAULT_BURST_BYTES:
                # No sequence, reference or bitmap has been published. Retry
                # from a fresh keyframe only after ordinary admission resumes.
                self._close_video()
                return None
            if not unit or len(unit) + header.size > MAX_FRAME:
                raise ValueError('Oversized H.264 access unit')
        except Exception:
            # Never continue after dropping a reference frame. This session uses
            # the existing JPEG/PNG path from this exact input onwards.
            self.video_failed = True
            if self.strategy is not None:
                self._failure_reason = 'video_encode_failed'
            self.configure_video(False)
            return None
        self.sequence = (self.sequence + 1) & 0xffffffff
        cx, cy, visible = cursor
        self.tiles.previous = None
        self.tiles.clear()
        self._repair = None
        self.lossy = True
        self._window = window
        version = (2 if scaled else 1) + (2 if window else 0)
        metadata = header.pack(version, 3 if reset else 2, self.sequence,
                               *desktop, cx, cy, visible, *(size if scaled else ()), *(window or ()), len(unit))
        return [(b'H', metadata + unit)]

    def _jpeg(self, image):
        stream = io.BytesIO()
        image.save(stream, format='JPEG', quality=self.policy.settings()[1], subsampling=0)
        return stream.getvalue()

    def _startup_jpeg(self,image, *, optimize_large=False):
        # A temporary native-pixel preview, not the later lossless office canvas.
        # Try up to three qualities. Complex images need not fit 64 KiB.
        best=None
        for quality in (65,45,30):
            stream=io.BytesIO()
            # Keep the same sampling and quantization. Only change the
            # Huffman coding of a large final candidate, never its pixels.
            compact = optimize_large and quality == 30 and len(best) >= 160 * 1024
            try:
                image.save(stream, format='JPEG', quality=quality, subsampling=2, optimize=compact)
            except OSError:
                if not compact:
                    raise
                # Some encoders cannot allocate the optional Huffman tables.
                # Do not re-use a partially written stream for the retry.
                stream = io.BytesIO()
                image.save(stream, format='JPEG', quality=quality, subsampling=2)
            data=stream.getvalue()
            if best is None or len(data)<len(best):
                best=data
            if len(data)+VIDEO_HEADER.size<=65536:
                break
        return best

    def encode(self, image, cursor=(0, 0, False), now=None, *, last_scroll=None, last_motion=None):
        if self.strategy is not None:
            return self._encode_strategy(image, cursor, now, last_scroll, last_motion)
        cursor = TileEncoder.validate(image, cursor)
        if image.mode != 'RGB':
            image = image.convert('RGB')
        now = time.perf_counter() if now is None else now
        resized = self.previous is None or self.previous.size != image.size
        if resized:
            # Cold whole-desktop JPEG/PNG costs describe a new base, not the
            # incremental animation that the motion policy is deciding about.
            self.image_cost_ewma = self.image_rate_ewma = 0.0
            self.image_cost_time = None
            self.image_cost_samples = 0
        identical = self.previous is image and is_frozen(image)
        difference = None if resized or identical else ImageChops.difference(self.previous, image)
        changed = resized or (not identical and difference.getbbox() is not None)
        large = resized
        active_video = self.video_encoder is not None
        if changed and not resized:
            channels = difference.split()
            mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
            fraction = sum(mask.histogram()[1:]) / (image.width * image.height)
            large = fraction >= .35 or (self.enable_video and fraction >= .10 and
                                        (active_video or self._costly_motion(now)))
            del channels, mask
        del difference
        if changed:
            self.last_change = now
        resized_video = resized and active_video
        if self.enable_video:
            if changed and large and not resized:
                # A blocked write creates a capture gap, not evidence that the
                # desktop stopped moving. Only an observed non-motion image
                # below resets the sustained-motion classifier.
                if self.motion_since is None:
                    self.motion_since = now
                self.last_large = now
            elif not active_video:
                self.motion_since = None
            if resized:
                self.motion_since = now - .5 if resized_video else None
                self.last_large = now if resized_video else None
                self._close_video()
                active_video = False
        leaving_video = active_video and self.last_large is not None and now - self.last_large >= .5
        if leaving_video:
            self._close_video()
            self.motion_since = self.last_large = None
        stable_reset = leaving_video or (self.lossy and not changed and now - self.last_change >=
                                         (.5 if self.enable_video else .350))
        use_h264 = self.enable_video and (not resized or resized_video) and not leaving_video and (active_video or
                    (self.motion_since is not None and now - self.motion_since >= .5))
        if use_h264 and (changed or cursor != self.cursor):
            frames = self._h264(image, cursor, now)
            if frames:
                self._record_image_cost(frames, now, changed and not resized)
                self.previous = snapshot(image)
                self.cursor = cursor
                return frames
        if not changed and cursor == self.cursor and not stable_reset:
            return []
        if self.lossy and not changed and not stable_reset:
            # Cursor metadata does not read or copy pixels from a lossy base.
            # Keep the JPEG canvas until actual image stability triggers repair.
            self.sequence = (self.sequence + 1) & 0xffffffff
            self.cursor = cursor
            cx, cy, visible = cursor
            return [(b'F', PNG_HEADER.pack(1, 2, self.sequence, image.width, image.height,
                                           cx, cy, visible, 0, 0))]
        video = not leaving_video and (resized or (changed and large))
        frames = []
        if video:
            jpeg = self._jpeg(image)
            if len(jpeg) + VIDEO_HEADER.size <= MAX_FRAME:
                self.sequence = (self.sequence + 1) & 0xffffffff
                cx, cy, visible = cursor
                frames = [(b'V', VIDEO_HEADER.pack(1, 3, self.sequence, image.width, image.height,
                                                  cx, cy, visible, len(jpeg)) + jpeg)]
                # A JPEG receiver has no exact lossless base or PNG cache.
                self.tiles.previous = None
                self.tiles.clear()
                self.lossy = True
        if not frames:
            if self.lossy:
                self.tiles.previous = None
                self.tiles.clear()
            self.tiles.sequence = self.sequence
            frames = [(b'F', body) for body in self.tiles.encode(image, cursor)]
            self.sequence = self.tiles.sequence
            self.lossy = False
        self.previous = snapshot(image) if self.lossy else self.tiles.previous
        self.cursor = cursor
        reset_pixels = any(kind == b'F' and body[1] & 1 for kind, body in frames)
        self._record_image_cost(frames, now, changed and not resized and not reset_pixels)
        return frames

    @staticmethod
    def _first_preview_jpeg(image, jpeg, limit):
        # Never feed a softened image back into change detection or PNG tiles.
        # Keep the original bytes whenever the normal native preview fits.
        if len(jpeg) <= limit:
            return jpeg

        def optimized(source, quality):
            stream = io.BytesIO()
            source.save(stream, format='JPEG', quality=quality, subsampling=2, optimize=True)
            return stream.getvalue()

        ratio = len(jpeg) / limit
        if ratio <= 4:
            # Try to preserve sharp edges and fine text before spatial filtering.
            native = optimized(image, max(8, int(25 / ratio)))
            if len(native) <= limit:
                return native
        factor = max(2, min(12, round(ratio * .8)))
        for _ in range(2):
            result = optimized(image.reduce(factor).resize(image.size, Image.Resampling.BILINEAR), 15)
            if len(result) <= limit:
                return result
            factor = min(16, max(factor + 2, round(factor * 1.15 * len(result) / limit)))

        # A detailed 4K picture can exhaust even the wire packet limit.
        # Align flat blocks with JPEG's color samples, including odd edges.
        for block in (16, 32):
            grid = image.reduce(block)
            size = grid.width * block, grid.height * block
            result = optimized(grid.resize(size, Image.Resampling.NEAREST).crop((0, 0, *image.size)), 16)
            if len(result) <= limit:
                break
        return result

    def _preview(self, image, cursor, reason, max_bytes=MAX_FRAME, *, window=None):
        self._prime_sample = None
        self._pc_prime = (reason == 'first_frame' and self.sequence == 0 and self.previous is None
                          and self.pc_cadence and self.pc_tiles and self.dict_tiles and not self.mobile_tiles
                          and self.strategy in ('auto', 'video') and self.limit_kbps == 4096
                          and self.enable_video and not self.video_failed and not window
                          and 360 <= min(image.size) and image.width * image.height <= 1920 * 1080)
        desktop = image
        header = REGION_HEADER if window else VIDEO_HEADER
        if window:
            x, y, w, h = window
            image = image.crop((x, y, x+w, y+h))
        jpeg = None
        if (self.mobile_tiles and self.strategy != 'video' and reason in ('first_frame', 'sparse_motion')
                and min(image.size) >= 480):
            # Typical editors have mostly flat backgrounds. Spend a modest
            # part of the existing startup allowance on full-chroma edges,
            # without scaling or weakening the exact follow-up repairs.
            sample = image.resize((96, 54), Image.Resampling.NEAREST)
            distribution = sample.getcolors(96*54)
            if distribution and sum(sorted((n for n, _ in distribution), reverse=True)[:6]) >= 96*54*.55:
                budget = min(max_bytes, 160*1024, 65536 + self.limit_kbps*125//4)
                picture = io.BytesIO()
                image.save(picture, format='JPEG', quality=76, subsampling=0, optimize=True)
                if picture.tell() + header.size <= budget:
                    jpeg = picture.getvalue()
                elif picture.tell() <= budget * 2:
                    # A text-heavy canvas can miss the full-chroma target
                    # by a few KiB. Try optimized luma at native resolution
                    # before the generic cold-start quality ladder.
                    quality = 64 if picture.tell() <= budget * 1.45 else 56
                    compact = io.BytesIO()
                    image.save(compact, format='JPEG', quality=quality, subsampling=2, optimize=True)
                    if compact.tell() + header.size <= budget:
                        jpeg = compact.getvalue()
        if jpeg is None:
            jpeg = self._startup_jpeg(image, optimize_large=self._pc_prime)
        split_repair = False
        if self.mobile_tiles and reason == 'video_decode_failed':
            # Fall back to a self-contained native-size preview, then repair
            # exact pixels progressively instead of queuing a huge PNG reset.
            max_bytes = min(max_bytes, max(49152, self.limit_kbps * 125 // 4))
            jpeg = self._first_preview_jpeg(image, jpeg, max_bytes - header.size)
        elif reason == 'first_frame':
            # A fresh budget has one burst available. Bound the additional
            # pacing to two seconds, independent of network and encode time.
            max_bytes = min(max_bytes, DEFAULT_BURST_BYTES + 2 * self.limit_kbps * 125)
            # Even at the top rate an oversized 4K preview can hide fresh
            # edits behind tens of seconds of PNGs. Only the PC v3 viewer
            # supports self-contained tiles over a decoded visual.
            split_repair = (len(jpeg) + VIDEO_HEADER.size > max_bytes and self.pc_tiles
                            and self.limit_kbps > 1024 and self.strategy in ('auto', 'video')
                            and self.enable_video and not self.video_failed)
            jpeg = self._first_preview_jpeg(image, jpeg, max_bytes - header.size)
        if len(jpeg) + header.size > max_bytes:
            return None
        self.sequence = (self.sequence + 1) & 0xffffffff
        cx, cy, visible = cursor
        image = desktop
        packet = header.pack(2 if window else 1, 3, self.sequence, image.width, image.height,
                             cx, cy, visible, *(window or ()), len(jpeg)) + jpeg
        self.tiles.previous = None
        self.tiles.clear()
        self._repair = TileRepair(image.size, window) if split_repair or (self.mobile_tiles and self.strategy != 'office') else None
        self.lossy = True
        self.previous, self.cursor = snapshot(image), cursor
        self._cost_tiles.clear()
        self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
        self._diagnose('jpeg', reason)
        return [(b'V', packet)]

    def _refine_pc(self, image, change, cursor):
        if self._repair is None:
            self._repair = TileRepair(image.size)
            self.tiles.clear()
        self.tiles.sequence = self.sequence
        target = self.limit_kbps * 125 // 10
        if self.limit_kbps <= 1024 or (self.mobile_tiles and self.policy.constrained()):
            target = min(8192, target)
        target = self.policy.repair_target(target)
        payload, done = self._repair.next_batch(self.tiles, image, change, cursor, target,
                                                 refine_edits=self.mobile_tiles)
        self.sequence = self.tiles.sequence
        self.cursor = cursor
        if change.box is not None:
            self.previous = snapshot(image)
        self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
        if done:
            # All positions now match this capture. The PC has received every
            # dictionary entry in order, so normal references and copies are safe.
            self._repair = None
            self.lossy = False
            self.tiles.previous, self.tiles.cursor = self.previous, cursor
            self._cost_tiles = self._copy_tiles(self.tiles)
        self._diagnose('png', 'sparse_motion')
        return [(b'F', payload)]

    def _cursor_only(self, image, cursor):
        if cursor == self.cursor:
            return []
        self.sequence = (self.sequence + 1) & 0xffffffff
        self.cursor = cursor
        return [(b'F', PNG_HEADER.pack(1, 2, self.sequence, image.width, image.height,
                                       *cursor, 0, 0))]

    def _prime_motion(self, image, cursor, now):
        """Two dense changes while waiting for a distant first presentation."""
        if (self.strategy not in ('auto', 'video') or self._force_png or self.video_failed
                or not self.enable_video or min(image.size) < 360):
            return None
        if self.mobile_tiles:
            if not self.policy.may_prime_video(now):
                return None
        elif not self._pc_prime or not self.policy.may_prime_pc_video(self.sequence, now):
            return None
        size = (64, 36)
        previous = self._prime_sample
        if previous is not None and now - previous[0] < .06:
            return None
        sample = image.resize(size, Image.Resampling.NEAREST).convert('RGB')
        base = self.previous.resize(size, Image.Resampling.NEAREST).convert('RGB')
        if sample.getcolors(64) is not None or ImageChops.difference(sample, base).convert('L').histogram()[0] > 960:
            self._prime_sample = None
            return None
        self._prime_sample = now, sample
        if previous is None or ImageChops.difference(sample, previous[1]).convert('L').histogram()[0] > 960:
            return None
        image = image if image.mode == 'RGB' else image.convert('RGB')
        if self._pc_prime:
            self._pc_prime = False
            frames = self._h264(image, cursor, now, provisional=True)
        else:
            frames = self._h264(image, cursor, now)
        if frames:
            self._prime_sample = None
            self.last_change = self._motion_probe = self._expensive_since = now
            self._quiet_since = None
            self.previous, self.cursor = snapshot(image), cursor
            self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
            self._diagnose('h264', 'motion_cost')
        return frames

    def _known_motion(self, image, now):
        # A difference between directly sampled pixels proves movement. A
        # negative sample never proves stillness: always compare the full
        # image in that case, including single-pixel edits and text cursors.
        if (self.video_encoder is None or self._force_png
                or (self._quiet_since is not None and now - self._quiet_since >= .1)
                or self._motion_probe is None or now - self._motion_probe >= .60
                or self.previous is image or min(image.size) < 360):
            return False
        size = (64, 36)
        old = self.previous.resize(size, Image.Resampling.NEAREST)
        new = image.resize(size, Image.Resampling.NEAREST)
        changed = ImageChops.difference(old, new)
        box = changed.getbbox()
        if not box:
            return False
        # A spinner and caret at opposite corners can span the whole
        # desktop. Require real dirty samples, not just a large bounding box.
        total = size[0] * size[1]
        dirty = total - changed.convert('L').histogram()[0]
        if dirty < total * .035:
            return False
        if now - self._motion_probe >= .18:
            # The full cost probe can exceed a frame interval at 1080p.
            # Extend its interval only for dense textured video. A full
            # comparison is still mandatory every 600 ms, and immediately
            # for repeated frames, sparse edits or a pending lossless repair.
            return dirty >= total * .55 and new.getcolors(64) is None
        return self._video_region or (box[2]-box[0]) * (box[3]-box[1]) >= total * .6

    def _pc_scroll_settled(self, now, wheel):
        """Require repeated adjacent unchanged captures, not elapsed network time."""
        if (self._scroll_still is None or self._scroll_still[0] != wheel
                or not 0 < now - self._scroll_still[2] <= .16):
            self._scroll_still = wheel, now, now, 1
            return False
        _, first, _, count = self._scroll_still
        self._scroll_still = wheel, first, now, count + 1
        return count >= 2 and now - first >= .20 and now - wheel >= .25

    def _tile_change(self, image, window=None):
        # A recovery preview is not an exact source for a scroll copy.
        hint = self.tiles.last_scroll if not self.lossy else None
        return FrameChange(self.previous, image, window=window,
                           hint=hint if self.mobile_60 else None,
                           pc_hint=hint if self.pc_tiles else None)

    def _encode_strategy(self, image, cursor, now, last_scroll=None, last_motion=None):
        """Office is exact; auto/video classify PNG cost before choosing output.

        The private PNG canvas models actual incremental compression/cache cost
        during H as well as F. It never learns from H access-unit sizes. Cold
        or repair resets are excluded. Candidate PNG packets remain worker-local
        until a codec decision, so a costly update can go directly to H.
        """
        cursor = TileEncoder.validate(image, cursor)
        self.tiles.dictionary = self._cost_tiles.dictionary = self.dict_tiles
        if (self.lossy and self.video_encoder is None and self.previous is not None and
                self.previous.size == image.size and self.policy.preview_pending()):
            # Never enqueue a lossless repaint behind an unacknowledged base.
            # A demonstrably moving movie can instead start with an independent
            # IDR on a long path. This never unblocks the resize input fence.
            when = time.perf_counter() if now is None else now
            return self._prime_motion(image, cursor, when) or self._cursor_only(image, cursor)
        if (self.strategy=='office' and self.previous is not None and self.previous.size==image.size
                and not self.lossy and not self._force_png):
            # TileEncoder owns a complete immutable pixel snapshot already.
            # Avoid another whole-screen difference and two extra RGB copies.
            self.tiles.sequence=self.sequence
            change = None
            if (self.mobile_60 or self.pc_tiles) and self.tiles.last_scroll and image.mode == 'RGB':
                change = self._tile_change(image)
            pixels = self.tiles.encode(image, cursor, change=change, trim_tiles=self.pc_tiles or self.mobile_tiles)
            frames = [(b'F', body) for body in pixels]
            self.sequence=self.tiles.sequence
            self.previous,self.cursor=self.tiles.previous,cursor
            self._cost_tiles=self._copy_tiles(self.tiles)
            self._diagnose('png','office')
            return frames
        if image.mode != 'RGB':
            image = image.convert('RGB')
        now = time.perf_counter() if now is None else now
        resized = self.previous is None or self.previous.size != image.size
        motion = not resized and self._known_motion(image, now)
        if motion:
            # A repeated capture between two moving pictures is normal when
            # the video frame rate is lower than the desktop polling rate.
            self._quiet_since = None
        region = self._window if self.mobile_60 and self.video_encoder is not None else None
        change = None
        if not resized and not motion:
            # The regular 600 ms cost recheck still tests every tile and
            # compresses the same twelve. Only a lossy PC base uses whole
            # tiles throughout. Edits on exact canvases require pixel bounds.
            if (self.pc_cadence and self.pc_tiles and not self.mobile_tiles and self.lossy
                    and self.limit_kbps == 4096 and self.video_encoder is not None
                    and not self._force_png and self._repair is None
                    and self._motion_probe is not None and now - self._motion_probe >= .60):
                change = _VideoTileChange.detect(self.previous, image)
            if change is None:
                change = self._tile_change(image, region)
        changed = resized or motion or change.box is not None
        if changed:
            self.last_change = now
        elif self.previous is not image and is_frozen(image):
            # FrameChange proved every pixel equal. Rebind only exact aliases
            # of the source, preserving separate preview/repair baselines.
            for tiles in (self.tiles, self._cost_tiles):
                if tiles.previous is self.previous:
                    tiles.previous = image
            self.previous = image
        if resized:
            self._force_png = self._force_png or self.video_encoder is not None
            self._repair = None
            self._close_video()
            self._cost_tiles = TileEncoder()
            self._cost_tiles.dictionary = self.dict_tiles
            self._cost_sample_time = None
            self._expensive_since = self._quiet_since = None
            self._video_region = False
            if self.mobile_tiles and self.video_failed and self.strategy != 'office':
                self._force_png = False
                preview = self._preview(image, cursor, 'video_decode_failed')
                if preview:
                    return preview
            # Older decoders require an exact lossless base after video_error.
            if self._failure_reason is None and not self._force_png:
                preview = self._preview(image, cursor, 'first_frame')
                if preview:
                    return preview

        # No H.264 references survive decoder failure. Only when a *real* PNG
        # batch took >=750ms AND the next change is expensive, send an
        # independent JPEG. Stillness takes the normal lossless repair below.
        if (self.mobile_tiles and self.video_failed and self.strategy != 'office'
                and changed and not resized and not self._force_png):
            box = change.box if change is not None else None
            if box and (box[2]-box[0])*(box[3]-box[1]) >= image.width*image.height*.03:
                cost = self._large_png_cost(image, change)
                if cost >= max(32768, self.limit_kbps * 125 // 8):
                    preview = self._preview(image, cursor, 'video_decode_failed',
                                            window=self._motion_window(image, change, preview=True))
                    if preview:
                        return preview
        failed = (self._failure_reason == 'video_decode_failed' or
                  (self.pc_cadence and self._failure_reason == 'video_encode_failed'))
        if (not self.mobile_tiles and failed and self.strategy in ('auto', 'video')
                and changed and not resized and not self._force_png and self.policy.slow_png()):
            cost = self._large_png_cost(image, change)
            if cost >= max(131072, self.limit_kbps * 125 * .75):
                preview = self._preview(image, cursor, self._failure_reason, min(MAX_FRAME, cost / 2))
                if preview:
                    return preview

        active_video = self.video_encoder is not None
        pc_motion = (last_motion is not None and 0 <= now-last_motion <= 1.25
                     and self.pc_cadence and self.dict_tiles and self.pc_tiles and not self.mobile_tiles
                     and not self.regions and self.strategy == 'auto' and self.limit_kbps == 4096
                     and self.policy.max_fps == 60 and not self._force_png and not resized)
        can_video = (self.strategy in ('auto', 'video') and self.enable_video and not self.video_failed)
        constrained = can_video and self.policy.constrained()
        refine_pc = self.pc_tiles and can_video and (self.limit_kbps <= 1024 or self._repair is not None)
        cost_frames = None
        expensive = severe = False
        broad = motion
        if changed and not resized and not motion:
            x0, y0, x1, y1 = change.box
            broad = (x1-x0) * (y1-y0) >= image.width * image.height * .6
        updating_visual = self.lossy and changed and not resized and not self._force_png
        # The scroll copy is cheap only on an exact bitmap. Also check
        # while AVC is active, otherwise continuous scrolling can look idle
        # and trigger a full JPEG, then another keyframe on the next tick.
        mobile_visual = self.mobile_tiles and (self._repair is not None or active_video)
        large_scroll = (updating_visual and change is not None and
                        ((refine_pc and TileRepair.large_scroll(change)) or
                         (mobile_visual and TileRepair.moved_content(change))))
        scrolling = large_scroll and (refine_pc or (can_video and (constrained or self.limit_kbps <= 1024)))
        if large_scroll and self.mobile_tiles and not scrolling:
            # A moving page can invalidate a whole repair pass every tick.
            # Finish one exact snapshot now so the next frame can copy rows.
            self._repair = None
        # After a slow preview ACK, only legacy canvases require an entire
        # repaint for the next edit. A mobile repair already prioritizes fresh
        # tiles. Keep measuring their cost, even under pressure, so a spinner
        # or a blinking caret cannot by itself trigger a video session.
        # While H is active, the visual is lossy and the repair queue is
        # empty. Treating *every* change in it as severe under pressure
        # would prevent a blinking caret from ever leaving video.
        mobile_avc = self.mobile_tiles and active_video
        partial_canvas = refine_pc or (self.mobile_tiles and self._repair is not None) or mobile_avc
        if scrolling or (constrained and updating_visual and not partial_canvas):
            self._expensive_since = self.last_change
            self._quiet_since = None
            severe = True
        elif can_video and changed and not resized and not motion:
            self._cost_tiles.sequence = self.sequence
            # At low rates a 100 KiB full-screen change takes several seconds.
            # Classify at about one second of media before queuing PNG bytes.
            minimum = 32768 if refine_pc else 131072
            threshold = 32768 if constrained else max(minimum, self.limit_kbps * 125)
            # Over a quarter second of the entire budget for one frame
            # already starves the next capture. Test cost, not bounding-box
            # area alone, so sparse edits and scroll copies stay lossless.
            fast_switch = self.mobile_tiles or self.pc_tiles
            if fast_switch:
                threshold = min(threshold, max(49152, self.limit_kbps * 125 // 4))
            # A thumbnail appearing once under the pointer should not
            # replace an entire exact desktop. Measure the real tile bytes
            # when even the uncompressed edit fits one burst. An expensive
            # sample updates _motion_probe below, including on this path, so
            # a second picture can still switch after a cursor-only tick.
            local_edit = (self.mobile_tiles and self.strategy == 'auto' and not self.lossy
                          and threshold <= DEFAULT_BURST_BYTES
                          and (x1-x0)*(y1-y0) <= min(DEFAULT_BURST_BYTES//3, image.width*image.height*.03)
                          and (self._motion_probe is None or
                               now-self._motion_probe >= DEFAULT_BURST_BYTES/(self.limit_kbps*125)))
            cooled = self._switch_time is None or now - self._switch_time >= 2
            size = self._large_png_cost(image, change) if (cooled or active_video) and not local_edit else 0
            # Repeating rows can fool the usual scroll vote and overstate
            # the first jump's cost. Measure real bytes against an exact PC
            # dictionary only. A costly result can still switch to video.
            # Above one sampled byte per bounding pixel, skip this retry:
            # a photo pan would otherwise compress a whole noisy canvas.
            if (threshold <= size <= (x1-x0)*(y1-y0)
                    and self.pc_cadence and self.pc_tiles and self.dict_tiles
                    and not self.mobile_tiles and self.strategy == 'auto' and not self.lossy
                    and not constrained and not active_video and change.confirm_page_shift()):
                size = 0
            if active_video and broad:
                self._motion_probe = now
            # A second independently expensive full-screen change should not
            # occupy the link with tile bursts throughout the motion timer.
            repeated = (broad and cooled and size >= 65536 and self._expensive_since is not None
                        and now - self._expensive_since >= .08)
            if not (size >= threshold or repeated or (active_video and size >= VIDEO_COST_LIMIT)):
                # After a preview, or when a cached sample disqualifies the
                # quick estimate during video, a full-screen cost pass can
                # stall desktop capture. Only the private lossy canvas can
                # discard bytes. Cheap edits still get an exact measurement.
                if (self.lossy and (not active_video or not size) and self.pc_cadence and self.pc_tiles
                        and not self.mobile_tiles and self.limit_kbps == 4096 and self._repair is None
                        and not self._force_png and self._cost_tiles.previous is self.previous
                        and change.box == (0, 0, *image.size) and change.scroll is None):
                    limit = VIDEO_COST_LIMIT if active_video else threshold
                    size = self._cost_tiles.video_tile_cost(image, change, limit)
                else:
                    cost_frames = self._cost_tiles.encode(
                        image, cursor, change=change, trim_tiles=self.mobile_tiles or (self.pc_tiles and not self.lossy))
                    size = sum(map(len, cost_frames))
            elapsed = None if self._cost_sample_time is None else max(.001, now - self._cost_sample_time)
            self._cost_sample_time = now
            # The byte floor protects small palette/text updates even at high
            # sampling rates. Video preference lowers cost/observation thresholds.
            floor = 8192 if self.strategy == 'video' else 16384
            expensive = (size >= VIDEO_COST_LIMIT or (size >= floor and elapsed is not None and
                         size / elapsed >= self.limit_kbps * 125 * .7))
            dense = (fast_switch and size >= max(24576, self.limit_kbps * 125 // 16)
                     and change.scroll is None and not self._force_png)
            large = size >= threshold
            if large and local_edit:
                large = size + self.policy.delivery()[0] > DEFAULT_BURST_BYTES
            # A-059. A motion hint alone cannot promote a frame. Exact scroll
            # copies and cheap edits still win, including sparse full-bounds text.
            anticipated = (pc_motion and now-last_motion <= .150 and broad and dense
                           and not self.lossy and self._repair is None and self.policy.pc_motion_ready())
            severe = large or repeated or (dense and self._expensive_since is not None) or anticipated
            if dense and expensive:
                self._video_region = True
                self._motion_probe = now
            if expensive:
                if self._expensive_since is None:
                    self._expensive_since = now
                self._quiet_since = None
            else:
                self._expensive_since = None
                if self._quiet_since is None:
                    self._quiet_since = now
        elif can_video and not changed:
            # An observed unchanged capture is evidence. Elapsed time between
            # captures alone never resets a motion candidate after a blocked send.
            self._expensive_since = None
            if self._quiet_since is None:
                self._quiet_since = now

        # Postpone a large lossless repaint during pointer interaction.
        if constrained and not mobile_avc and cursor != self.cursor:
            self._quiet_since = None
        # Measure stillness from an observed unchanged capture, not from a
        # pause in reads while waiting for the network or first display ACK.
        # A mobile client can restore text with a bounded JPEG and progressive
        # exact tiles. Mouse metadata alone must not postpone that restoration.
        dwell = 4 if constrained else 2
        if mobile_avc and self.strategy == 'auto':
            dwell = .28 if constrained else .65
        # Only a recently scrolled page that actually stopped is eligible.
        # Keep the normal movie dwell on slow routes, pending frames,
        # continuing animation, or a scroll unrelated to the last picture.
        scroll_idle = (last_scroll is not None and active_video and not changed and not constrained
                       and (self.pc_cadence or mobile_avc) and self.strategy == 'auto'
                       and self.limit_kbps == 4096 and 0 <= now-last_scroll <= 1.25
                       and self.last_change >= last_scroll-.1 and not self.policy.delivery()[0])
        if scroll_idle and now-last_scroll >= .45 and now-self.last_change >= .45:
            dwell = .45
        # On the negotiated PC path, a burst of identical samples is a
        # stronger signal than two widely separated samples. A later movie
        # frame, another detent, or ACK debt discards all early evidence.
        if (pc_motion and (last_scroll is None or last_motion - last_scroll >= .12)
                and active_video and not changed and not constrained
                and last_motion <= self.last_change <= last_motion + .5 and not self.policy.delivery()[0]):
            # A desktop slide may outlast the key chord by several hundred
            # milliseconds. Require consecutive identical captures after it.
            if self._pc_scroll_settled(now, last_motion):
                dwell = .20
        elif (scroll_idle and self.pc_cadence and self.dict_tiles and self.pc_tiles
                and not self.mobile_tiles and self.last_change <= last_scroll + .20):
            if self._pc_scroll_settled(now, last_scroll):
                dwell = .20
        else:
            self._scroll_still = None
        settled = self._quiet_since is not None and now - self._quiet_since >= dwell
        leaving_video = self._force_png or (active_video and (not can_video or settled))
        window = None
        if leaving_video:
            if active_video:
                window = self._motion_window(image, change)
            self._close_video()
            active_video = False
            self._switch_time = now
            self._expensive_since = None

        delay = .5 if self.strategy == 'video' else 2.0
        sustained = self._expensive_since is not None and now - self._expensive_since >= delay
        cooled = self._switch_time is None or now - self._switch_time >= 2
        use_video = can_video and not resized and not leaving_video and (
                    active_video or scrolling or (changed and cooled and (severe or sustained)))
        if use_video:
            if not changed and cursor == self.cursor:
                if now - self.last_change >= 1.:
                    self.video_encoder.release_scratch()
                return []
            frames = self._h264(image, cursor, now, self._motion_window(image, change), changed=changed)
            if frames:
                if broad and self._motion_probe is None:
                    self._motion_probe = now
                self.previous = self._cost_tiles.previous if cost_frames is not None else snapshot(image)
                self.cursor = cursor
                self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
                self._diagnose('h264', 'motion_cost')
                return frames
            # Failed encode closes the prediction chain and repairs this exact
            # input with a full PNG reset; no JPEG or stale cache references.
            leaving_video = True

        if self.mobile_tiles and self.strategy != 'office' and (leaving_video or self._force_png):
            # H.264 pixels are on a separate surface. A V reset is an
            # independently decodable bridge back to the bitmap canvas.
            self._force_png = False
            preview = self._preview(image, cursor, 'video_decode_failed' if self.video_failed else 'sparse_motion',
                                    window=window)
            if preview:
                return preview

        stable_reset = (self._repair is not None or
                        (self.lossy and not active_video and now - self.last_change >= .350
                         and (not constrained or settled)))
        if not changed and cursor == self.cursor and not stable_reset and not leaving_video:
            return []
        if self.lossy and not changed and not stable_reset and not leaving_video:
            self._diagnose('png', 'office' if self.strategy == 'office' else 'sparse_motion')
            return self._cursor_only(image, cursor)

        if (self.mobile_tiles and self._repair is not None and not resized
                and self.video_encoder is None and change is not None):
            return self._refine_pc(image, change, cursor)
        if (refine_pc and self.lossy and not resized and not self._force_png
                and not self.video_failed and self.video_encoder is None and change is not None):
            return self._refine_pc(image, change, cursor)
        self._repair = None
        if self.lossy or resized or leaving_video:
            self.tiles.previous = None
            self.tiles.clear()
        if cost_frames is not None and not self.lossy and not resized and not leaving_video:
            # This analytical baseline matches the receiver's exact PNG state.
            self.tiles = self._copy_tiles(self._cost_tiles)
            frames = [(b'F', body) for body in cost_frames]
        else:
            self.tiles.sequence = self.sequence
            payloads = self.tiles.encode(image, cursor, change=change, trim_tiles=self.pc_tiles or self.mobile_tiles)
            frames = [(b'F', body) for body in payloads]
        self.sequence = self.tiles.sequence
        self.lossy = False
        self._force_png = False
        self.previous, self.cursor = self.tiles.previous, cursor
        self._cost_tiles = self._copy_tiles(self.tiles)
        self._diagnose('png', 'office' if self.strategy == 'office' else 'sparse_motion')
        return frames

    def _large_png_cost(self, image, change):
        """Conservative bounded PNG probe; normal updates use exact tile cost.

        Twelve evenly spaced changed tiles are actually PNG-compressed. Use the
        *cheapest* sampled byte/pixel ratio, cache references included, to avoid
        promoting cheap palette animations over expensive static backgrounds.
        Verified scroll copies are removed before sampling. Only obvious broad
        incompressible motion takes this shortcut; all other decisions use the
        full incremental encoder and its real cache/scroll results.
        """
        old = self._cost_tiles.previous
        if old is None or old is not change.old or image is not change.new:
            return 0
        box = change.box
        if box is None:
            return 0
        nx = (box[2]-1)//TILE - box[0]//TILE + 1
        ny = (box[3]-1)//TILE - box[1]//TILE + 1
        if nx * ny < 12 or change.scroll:
            # The exact tile path reuses a verified scroll and only encodes
            # the uncovered strips. A second full-canvas probe is unnecessary.
            return 0
        changed, pixels = [], 0
        trim = self.mobile_tiles or (self.pc_tiles and not self.lossy)
        for y in range(box[1] // TILE * TILE, box[3], TILE):
            for x in range(box[0] // TILE * TILE, box[2], TILE):
                tile_box = (x, y, min(x + TILE, image.width), min(y + TILE, image.height))
                if trim:
                    dirty = change.changed_box(tile_box)
                    if dirty is None:
                        continue
                elif change.has_changes(tile_box):
                    dirty = tile_box
                else:
                    continue
                changed.append((tile_box, dirty))
                pixels += (dirty[2] - dirty[0]) * (dirty[3] - dirty[1])
        if len(changed) < 12:
            return 0
        cheapest = float('inf')
        for index in range(12):
            whole, dirty = changed[index * (len(changed) - 1) // 11]
            # Probe both possible cache hits without mutating the live slots.
            # Only the rectangle that would need a PNG contributes pixels.
            if whole != dirty:
                _, full, _, cached = self._cost_tiles._lookup(image, whole)
                if cached is not None and cached[1] == full:
                    return 0
            tile, raw, key, entry = self._cost_tiles._lookup(image, dirty)
            if entry is not None and entry[1] == raw:
                return 0
            if tile is None:
                tile = image.crop(dirty)
            stream = io.BytesIO()
            tile.save(stream, format='PNG', compress_level=3)
            cheapest = min(cheapest, len(stream.getvalue()) / (tile.width * tile.height))
        return cheapest * pixels + len(changed) * PATCH.size
