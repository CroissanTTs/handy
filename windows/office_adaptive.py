"""Synthetic-image adaptive codec and bounded feedback, with no OS side effects.

Image/cache state belongs to the encoder worker. Only the small feedback policy
crosses threads; its lock never covers image encoding or network operations.
"""
from collections import OrderedDict
import io
import struct
import threading
import time

from PIL import Image, ImageChops

from windows.office_delta import (FrameChange, TileEncoder, TileRepair, MAX_FRAME, TILE,
                                  PATCH, HEADER as PNG_HEADER, snapshot)
from windows.office_budget import ALLOWED_RATES, DEFAULT_BURST_BYTES

VIDEO_HEADER = struct.Struct('!BBIHHHHBI')
# v2 retains desktop coordinates and adds the actual AVC raster before the length.
SCALED_VIDEO_HEADER = struct.Struct('!BBIHHHHBHHI')
ACK_TIMEOUT = 120.0
MAX_OUTSTANDING_BYTES = 524288


class AdaptivePolicy:
    def __init__(self, max_fps=60):
        self.lock = threading.Lock()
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
        self._route_samples = None
        self._next_delay_cut = 0.0

    def _back_off(self):
        # The first large ACK can arrive long before the socket actually
        # blocks. Stop building a large queue behind that first measurement.
        self._constrained = True
        self._clean_acks = 0

    def constrained(self):
        with self.lock:
            return self._constrained

    def preview_pending(self):
        with self.lock:
            return self._preview_sequence is not None

    def delivery(self):
        with self.lock:
            return self.outstanding_bytes, self._last_ack_ms, self._constrained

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
            self.fps=self.max_fps if strategy=='office' else min(30,self.max_fps)
            self.quality=85
            self.drain_ewma=self.ack_ewma=self.queue_ewma=0.0
            self.byte_ewma=self.bandwidth_ewma=0.0
            self.min_rtt=None
            self._route_samples = None
            self._next_delay_cut = 0.0
            self.good=0

    def settings(self):
        with self.lock:
            if self._preview_sequence is not None:
                return min(self.fps, 15), self.quality
            if self._constrained and self.strategy in ('auto', 'video'):
                return min(self.fps, 12), self.quality
            return self.fps, self.quality

    def reset_delivery(self):
        """Cancel render debt on a display pause while retaining known late ACKs."""
        with self.lock:
            self._slow_png = False
            self._preview_sequence = None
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

    def sent(self, sequence, size, now=None, *, preview=False):
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.history) >= 64:
                _, (_, _, acked) = next(iter(self.history.items()))
                if not acked:
                    raise RuntimeError('Feedback history full')
                self.history.popitem(last=False)
            self.history[sequence] = [now, size, False]
            self.outstanding_bytes += size
            # v3's first visual is independently displayable. Wait for its
            # real UI ACK before committing a potentially huge PNG reset.
            if preview and self.strategy is not None:
                self._preview_sequence = sequence

    def drained(self, size, elapsed):
        with self.lock:
            if elapsed >= .08:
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

    def ack(self, sequence, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            entry = self.history.get(sequence)
            if entry is None:
                return False
            if entry[2]:
                return True  # Repeated known ACK is harmless, with no policy update.
            rtt = max(0, now - entry[0])
            self._last_ack_ms = int(rtt * 1000)
            self.ack_ewma = .5 * self.ack_ewma + .5 * rtt
            self.min_rtt = rtt if self.min_rtt is None else min(self.min_rtt, rtt)
            adaptive = self.strategy in ('auto', 'video')
            if adaptive:
                self._observe_route(entry, rtt, now)
            excess = self._queue_delay(rtt) if adaptive else rtt - self.min_rtt
            if self.strategy is not None:
                preview = self.history.get(self._preview_sequence)
                slow_preview = preview is not None and now - preview[0] >= 1.0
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
            # TLS and UI delivery are ordered. A later applied frame also confirms
            # earlier frames; uint32 wrap is handled by insertion order.
            for key, record in self.history.items():
                if not record[2]:
                    self.outstanding_bytes -= record[1]
                    record[2] = True
                    if self._preview_sequence == key:
                        self._preview_sequence = None
                if key == sequence:
                    break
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

    def can_capture(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            pending = [record for record in self.history.values() if not record[2]]
            if pending and now - pending[0][0] >= ACK_TIMEOUT:
                raise TimeoutError('Render acknowledgment timed out')
            # While the preview is pending the encoder already holds back
            # pixel updates. A large first image must not block cursor metadata.
            if self._constrained and self._preview_sequence is None:
                return self.outstanding_bytes < 32768 and len(pending) < 3
            return self.outstanding_bytes < MAX_OUTSTANDING_BYTES and len(pending) < 64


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
        self._switch_time = None
        self._force_png = False
        self.pc_tiles = False
        self._repair = None

    def configure_strategy(self, strategy, limit_kbps=1024, compact_video=False):
        """Opt in to v3 strategy, called only by the owning encoder worker.

        Native video uses a 1 Mbps floor. Compact video halves the selected
        target, with a 500 kbps floor. MediaBudget still gates actual bytes.
        """
        if strategy not in ('office', 'auto', 'video'):
            raise ValueError('Unsupported image strategy')
        if type(limit_kbps) is not int or limit_kbps not in ALLOWED_RATES:
            raise ValueError('Unsupported media rate')
        changed = strategy != self.strategy
        leaving_low_rate = self.limit_kbps <= 1024 < limit_kbps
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
        clone.cache = source.cache.copy()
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
        self._motion_probe = None
        if self.video_encoder is not None:
            self.video_encoder.close()
        self.video_encoder = None
        self.video_parameters = None
        self.video_fps = None

    def configure_video(self, enabled, decode_failed=False):
        """Configure capability, distinguishing a decoder error from user pause.

        v3's video_error operation explicitly supplies decode_failed=True. A
        display/video toggle is reversible and never fabricates a failure.
        """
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
        self._close_video()

    def request_reset(self):
        """Forget delivered pixels after a display/config transition, not sequence."""
        self._close_video()
        self._repair = None
        self.previous = None
        self.cursor = None
        self.lossy = False
        self.last_change = 0.0
        self.motion_since = self.last_large = None
        self.tiles.previous = None
        self.tiles.cursor = None
        self.tiles.cache.clear()
        self.image_cost_ewma = self.image_rate_ewma = 0.0
        self.image_cost_time = None
        self.image_cost_samples = 0
        self._cost_tiles = TileEncoder()
        self._cost_sample_time = None
        self._expensive_since = self._quiet_since = None
        self._switch_time = None
        self._force_png = False

    def _h264(self, image, cursor, now):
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
        size = tuple(2 * ((side + 1) // 3) for side in desktop) if scaled else desktop
        if scaled:
            bitrate //= 2
            cap //= 2
        if constrained:
            bitrate = 500000
        # At 4 Mbps, budgeting an access unit for 1/30 of a second can
        # throttle a healthy 60 Hz link behind MediaBudget. Raise the AVC
        # rate-control cadence only at the top feedback band. The token
        # bucket, lossless repair and actual desktop dimensions do not change.
        fps = 30
        if (self.strategy in ('auto', 'video') and bitrate == 4000000
                and sampling >= 45 and size[0] * size[1] <= 1920 * 1080):
            fps = 60 if self.strategy == 'video' and sampling >= 60 else 45
        parameters = (*size, bitrate)
        reset = self.video_encoder is None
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
            if scaled:
                image = image.resize(size, Image.Resampling.BILINEAR)
            if reset:
                self.video_encoder = H264Encoder(image.width, image.height, fps=fps, bitrate=bitrate,
                                                 low_bandwidth=constrained)
                self._bounded_video = constrained
                self.video_parameters = parameters
                self.video_fps = fps
                self.video_parameter_time = now
            unit = self.video_encoder.encode(image)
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
        self.tiles.cache.clear()
        self._repair = None
        self.lossy = True
        metadata = header.pack(2 if scaled else 1, 3 if reset else 2, self.sequence,
                               *desktop, cx, cy, visible, *(size if scaled else ()), len(unit))
        return [(b'H', metadata + unit)]

    def _jpeg(self, image):
        stream = io.BytesIO()
        image.save(stream, format='JPEG', quality=self.policy.settings()[1], subsampling=0)
        return stream.getvalue()

    def _startup_jpeg(self,image):
        # A temporary native-pixel preview, not the later lossless office canvas.
        # Do at most three bounded encodes; complex images need not fit 64 KiB.
        best=None
        for quality in (65,45,30):
            stream=io.BytesIO()
            image.save(stream,format='JPEG',quality=quality,subsampling=2)
            data=stream.getvalue()
            if best is None or len(data)<len(best):
                best=data
            if len(data)+VIDEO_HEADER.size<=65536:
                break
        return best

    def encode(self, image, cursor=(0, 0, False), now=None):
        if self.strategy is not None:
            return self._encode_strategy(image, cursor, now)
        cursor = TileEncoder.validate(image, cursor)
        image = image.convert('RGB')
        now = time.monotonic() if now is None else now
        resized = self.previous is None or self.previous.size != image.size
        if resized:
            # Cold whole-desktop JPEG/PNG costs describe a new base, not the
            # incremental animation that the motion policy is deciding about.
            self.image_cost_ewma = self.image_rate_ewma = 0.0
            self.image_cost_time = None
            self.image_cost_samples = 0
        difference = None if resized else ImageChops.difference(self.previous, image)
        changed = resized or difference.getbbox() is not None
        large = resized
        active_video = self.video_encoder is not None
        if changed and not resized:
            channels = difference.split()
            mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
            fraction = sum(mask.histogram()[1:]) / (image.width * image.height)
            large = fraction >= .35 or (self.enable_video and fraction >= .10 and
                                        (active_video or self._costly_motion(now)))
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
                self.previous = image.copy()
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
                self.tiles.cache.clear()
                self.lossy = True
        if not frames:
            if self.lossy:
                self.tiles.previous = None
                self.tiles.cache.clear()
            self.tiles.sequence = self.sequence
            frames = [(b'F', body) for body in self.tiles.encode(image, cursor)]
            self.sequence = self.tiles.sequence
            self.lossy = False
        self.previous = image.copy()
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

    def _preview(self, image, cursor, reason, max_bytes=MAX_FRAME):
        jpeg = self._startup_jpeg(image)
        split_repair = False
        if reason == 'first_frame':
            # A fresh budget has one burst available. Bound the additional
            # pacing to two seconds, independent of network and encode time.
            max_bytes = min(max_bytes, DEFAULT_BURST_BYTES + 2 * self.limit_kbps * 125)
            # Even at the top rate an oversized 4K preview can hide fresh
            # edits behind tens of seconds of PNGs. Only the PC v3 viewer
            # supports self-contained tiles over a decoded visual.
            split_repair = (len(jpeg) + VIDEO_HEADER.size > max_bytes and self.pc_tiles
                            and self.limit_kbps > 1024 and self.strategy in ('auto', 'video')
                            and self.enable_video and not self.video_failed)
            jpeg = self._first_preview_jpeg(image, jpeg, max_bytes - VIDEO_HEADER.size)
        if len(jpeg) + VIDEO_HEADER.size > max_bytes:
            return None
        self.sequence = (self.sequence + 1) & 0xffffffff
        cx, cy, visible = cursor
        packet = VIDEO_HEADER.pack(1, 3, self.sequence, image.width, image.height,
                                   cx, cy, visible, len(jpeg)) + jpeg
        self.tiles.previous = None
        self.tiles.cache.clear()
        self._repair = TileRepair(image.size) if split_repair else None
        self.lossy = True
        self.previous, self.cursor = snapshot(image), cursor
        self._cost_tiles.cache.clear()
        self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
        self._diagnose('jpeg', reason)
        return [(b'V', packet)]

    def _refine_pc(self, image, change, cursor):
        if self._repair is None:
            self._repair = TileRepair(image.size)
            self.tiles.cache.clear()
        self.tiles.sequence = self.sequence
        target = self.limit_kbps * 125 // 10
        if self.limit_kbps <= 1024:
            target = min(8192, target)
        payload, done = self._repair.next_batch(self.tiles, image, change, cursor, target)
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

    def _known_motion(self, image, now):
        # A difference between directly sampled pixels proves movement. A
        # negative sample never proves stillness: always compare the full
        # image in that case, including single-pixel edits and text cursors.
        if (self.video_encoder is None or self._force_png or self._quiet_since is not None
                or self._motion_probe is None or now - self._motion_probe >= .18
                or self.previous is image or min(image.size) < 360):
            return False
        size = (64, 36)
        old = self.previous.resize(size, Image.Resampling.NEAREST)
        new = image.resize(size, Image.Resampling.NEAREST)
        box = ImageChops.difference(old, new).getbbox()
        return bool(box and (box[2]-box[0]) * (box[3]-box[1]) >= size[0]*size[1]*.6)

    def _encode_strategy(self, image, cursor, now):
        """Office is exact; auto/video classify PNG cost before choosing output.

        The private PNG canvas models actual incremental compression/cache cost
        during H as well as F. It never learns from H access-unit sizes. Cold
        or repair resets are excluded. Candidate PNG packets remain worker-local
        until a codec decision, so a costly update can go directly to H.
        """
        cursor = TileEncoder.validate(image, cursor)
        if (self.lossy and self.video_encoder is None and self.previous is not None and
                self.previous.size == image.size and self.policy.preview_pending()):
            # Do not queue stale pixels behind the initial JPEG. Keep sampling
            # geometry and send independent cursor metadata for shared control.
            # The next real update compares against the last delivered image.
            return self._cursor_only(image, cursor)
        if (self.strategy=='office' and self.previous is not None and self.previous.size==image.size
                and not self.lossy and not self._force_png):
            # TileEncoder owns a complete immutable pixel snapshot already.
            # Avoid another whole-screen difference and two extra RGB copies.
            self.tiles.sequence=self.sequence
            frames=[(b'F',body) for body in self.tiles.encode(image,cursor,trim_tiles=self.pc_tiles)]
            self.sequence=self.tiles.sequence
            self.previous,self.cursor=self.tiles.previous,cursor
            self._cost_tiles=self._copy_tiles(self.tiles)
            self._diagnose('png','office')
            return frames
        if image.mode != 'RGB':
            image = image.convert('RGB')
        now = time.monotonic() if now is None else now
        resized = self.previous is None or self.previous.size != image.size
        motion = not resized and self._known_motion(image, now)
        change = None if resized or motion else FrameChange(self.previous, image)
        changed = resized or motion or change.box is not None
        if changed:
            self.last_change = now
        if resized:
            self._force_png = self._force_png or self.video_encoder is not None
            self._repair = None
            self._close_video()
            self._cost_tiles = TileEncoder()
            self._cost_sample_time = None
            self._expensive_since = self._quiet_since = None
            # One preview per new/reset geometry. A decode failure must first
            # deliver a fresh lossless base before evaluating actual send time.
            if self._failure_reason is None and not self._force_png:
                preview = self._preview(image, cursor, 'first_frame')
                if preview:
                    return preview

        # No H.264 references survive decoder failure. Only when a *real* PNG
        # batch took >=750ms AND the next change is expensive, send an
        # independent JPEG. Stillness takes the normal lossless repair below.
        if (self._failure_reason == 'video_decode_failed' and self.strategy in ('auto', 'video')
                and changed and not resized and not self._force_png and self.policy.slow_png()):
            cost = self._large_png_cost(image, change)
            if cost >= max(131072, self.limit_kbps * 125 * .75):
                preview = self._preview(image, cursor, 'video_decode_failed', min(MAX_FRAME, cost / 2))
                if preview:
                    return preview

        active_video = self.video_encoder is not None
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
        scrolling = (refine_pc and updating_visual and change is not None
                     and TileRepair.large_scroll(change))
        if scrolling or (constrained and updating_visual and not refine_pc):
            # Avoid accumulating stale rows while scrolling on a partial PC
            # canvas. Other receivers need a complete repaint after a visual.
            self._expensive_since = self.last_change
            self._quiet_since = None
            severe = True
        elif can_video and changed and not resized and not motion:
            self._cost_tiles.sequence = self.sequence
            # At low rates a 100 KiB full-screen change takes several seconds.
            # Classify at about one second of media before queuing PNG bytes.
            minimum = 32768 if refine_pc else 131072
            threshold = 32768 if constrained else max(minimum, self.limit_kbps * 125)
            cooled = self._switch_time is None or now - self._switch_time >= 2
            size = self._large_png_cost(image, change) if cooled or active_video else 0
            if active_video and broad:
                self._motion_probe = now
            # A second independently expensive full-screen change should not
            # occupy the link with tile bursts throughout the motion timer.
            repeated = (broad and cooled and size >= 65536 and self._expensive_since is not None
                        and now - self._expensive_since >= .08)
            if not (size >= threshold or repeated or (active_video and size >= 32768)):
                cost_frames = self._cost_tiles.encode(image, cursor, change=change,
                                                      trim_tiles=self.pc_tiles and not self.lossy)
                size = sum(map(len, cost_frames))
            elapsed = None if self._cost_sample_time is None else max(.001, now - self._cost_sample_time)
            self._cost_sample_time = now
            # The byte floor protects small palette/text updates even at high
            # sampling rates. Video preference lowers cost/observation thresholds.
            floor = 8192 if self.strategy == 'video' else 16384
            expensive = (size >= 32768 or (size >= floor and elapsed is not None and
                         size / elapsed >= self.limit_kbps * 125 * .7))
            severe = size >= threshold or repeated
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
        if constrained and cursor != self.cursor:
            self._quiet_since = None
        # Measure stillness from an observed unchanged capture, not from a
        # pause in reads while waiting for the network or first display ACK.
        settled = self._quiet_since is not None and now - self._quiet_since >= (4 if constrained else 2)
        leaving_video = self._force_png or (active_video and (not can_video or settled))
        if leaving_video:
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
                return []
            frames = self._h264(image, cursor, now)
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

        stable_reset = (self._repair is not None or
                        (self.lossy and not active_video and now - self.last_change >= .350
                         and (not constrained or settled)))
        if not changed and cursor == self.cursor and not stable_reset and not leaving_video:
            return []
        if self.lossy and not changed and not stable_reset and not leaving_video:
            self._diagnose('png', 'office' if self.strategy == 'office' else 'sparse_motion')
            return self._cursor_only(image, cursor)

        if (refine_pc and self.lossy and not resized and not self._force_png
                and not self.video_failed and self.video_encoder is None and change is not None):
            return self._refine_pc(image, change, cursor)
        self._repair = None
        if self.lossy or resized or leaving_video:
            self.tiles.previous = None
            self.tiles.cache.clear()
        if cost_frames is not None and not self.lossy and not resized and not leaving_video:
            # This analytical baseline matches the receiver's exact PNG state.
            self.tiles = self._copy_tiles(self._cost_tiles)
            frames = [(b'F', body) for body in cost_frames]
        else:
            self.tiles.sequence = self.sequence
            payloads = self.tiles.encode(image, cursor, change=change, trim_tiles=self.pc_tiles)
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
        trim = self.pc_tiles and not self.lossy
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
            stream = io.BytesIO()
            tile.save(stream, format='PNG', compress_level=3)
            cheapest = min(cheapest, len(stream.getvalue()) / (tile.width * tile.height))
        return cheapest * pixels + len(changed) * PATCH.size
