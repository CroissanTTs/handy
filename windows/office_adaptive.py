"""Synthetic-image adaptive codec and bounded feedback, with no OS side effects.

Image/cache state belongs to the encoder worker. Only the small feedback policy
crosses threads; its lock never covers image encoding or network operations.
"""
from collections import OrderedDict
import hashlib
import io
import struct
import threading
import time

from PIL import ImageChops

from windows.office_delta import TileEncoder, MAX_FRAME, TILE, PATCH, HEADER as PNG_HEADER
from windows.office_budget import ALLOWED_RATES

VIDEO_HEADER = struct.Struct('!BBIHHHHBI')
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
            self.good=0

    def settings(self):
        with self.lock:
            return self.fps, self.quality

    def reset_delivery(self):
        """Cancel render debt on a display pause while retaining known late ACKs."""
        with self.lock:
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

    def sent(self, sequence, size, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.history) >= 64:
                _, (_, _, acked) = next(iter(self.history.items()))
                if not acked:
                    raise RuntimeError('Feedback history full')
                self.history.popitem(last=False)
            self.history[sequence] = [now, size, False]
            self.outstanding_bytes += size

    def drained(self, size, elapsed):
        with self.lock:
            self.drain_ewma = .5 * self.drain_ewma + .5 * max(0, elapsed)
            self.byte_ewma = .75 * self.byte_ewma + .25 * size
            bandwidth = size / max(.001, elapsed)
            self.bandwidth_ewma = .75 * self.bandwidth_ewma + .25 * bandwidth
            # Bytes relative to observed drain throughput also constrain pacing.
            pressure = self.byte_ewma / max(1, self.bandwidth_ewma)
            self._adjust(self.drain_ewma > .08 or pressure > .1,
                         self.drain_ewma < .025 and self.queue_ewma < .08)

    def ack(self, sequence, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            entry = self.history.get(sequence)
            if entry is None:
                return False
            if entry[2]:
                return True  # Repeated known ACK is harmless, with no policy update.
            rtt = max(0, now - entry[0])
            self.ack_ewma = .5 * self.ack_ewma + .5 * rtt
            self.min_rtt = rtt if self.min_rtt is None else min(self.min_rtt, rtt)
            # Stable propagation delay is not congestion. Only delay above the
            # observed baseline, write blocking and outstanding bytes matter.
            self.queue_ewma = .5 * self.queue_ewma + .5 * (rtt - self.min_rtt)
            # TLS and UI delivery are ordered. A later applied frame also confirms
            # earlier frames; uint32 wrap is handled by insertion order.
            for key, record in self.history.items():
                if not record[2]:
                    self.outstanding_bytes -= record[1]
                    record[2] = True
                if key == sequence:
                    break
            self._adjust(self.queue_ewma > .15 or self.outstanding_bytes >= MAX_OUTSTANDING_BYTES,
                         self.queue_ewma < .08 and self.drain_ewma < .025)
            return True

    def can_capture(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            pending = [record for record in self.history.values() if not record[2]]
            if pending and now - pending[0][0] >= ACK_TIMEOUT:
                raise TimeoutError('Render acknowledgment timed out')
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
        self.video_parameter_time = 0.0
        self.image_cost_ewma = self.image_rate_ewma = 0.0
        self.image_cost_time = None
        self.image_cost_samples = 0
        # None retains the original v1/v2 behavior. Only v3 config opts in.
        self.strategy = None
        self.limit_kbps = 1024
        self._diagnostic = {'codec': 'control', 'reason': 'office'}
        self._failure_reason = None
        self._cost_tiles = TileEncoder()
        self._cost_sample_time = None
        self._expensive_since = self._quiet_since = None
        self._switch_time = None
        self._force_png = False

    def configure_strategy(self, strategy, limit_kbps=1024):
        """Opt in to v3 strategy, called only by the owning encoder worker.

        CPU libx264 has a 1 Mbps minimum. At 256/512 kbps it still encodes at
        1 Mbps; the session's MediaBudget limits *actual* bytes and resulting
        frame rate. At larger caps coarse encoder bands never exceed the cap.
        """
        if strategy not in ('office', 'auto', 'video'):
            raise ValueError('Unsupported image strategy')
        if type(limit_kbps) is not int or limit_kbps not in ALLOWED_RATES:
            raise ValueError('Unsupported media rate')
        changed = strategy != self.strategy
        self.strategy, self.limit_kbps = strategy, limit_kbps
        self.policy.configure_strategy(strategy)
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
        if self.video_encoder is not None:
            self.video_encoder.close()
        self.video_encoder = None
        self.video_parameters = None

    def configure_video(self, enabled, decode_failed=False):
        """Configure capability, distinguishing a decoder error from user pause.

        v3's video_error operation explicitly supplies decode_failed=True. A
        display/video toggle is reversible and never fabricates a failure.
        """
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
        quality = self.policy.settings()[1]
        bitrate = 1000000 if quality <= 70 else (2000000 if quality <= 87 else 4000000)
        if self.strategy is not None:
            cap = max(1000000, self.limit_kbps * 1000)
            bitrate = max(band for band in (1000000, 2000000, 4000000)
                          if band <= min(cap, bitrate))
        parameters = (image.width, image.height, bitrate)
        reset = self.video_encoder is None
        if not reset and (parameters[:2] != self.video_parameters[:2] or
                          (self.strategy is not None and self.video_parameters[2] > cap) or
                          (now - self.video_parameter_time >= 2 and parameters != self.video_parameters)):
            self._close_video()
            reset = True
        try:
            from windows.office_video import H264Encoder
            if reset:
                self.video_encoder = H264Encoder(image.width, image.height, bitrate=bitrate)
                self.video_parameters = parameters
                self.video_parameter_time = now
            unit = self.video_encoder.encode(image)
            if not unit or len(unit) + VIDEO_HEADER.size > MAX_FRAME:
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
        self.lossy = True
        return [(b'H', VIDEO_HEADER.pack(1, 3 if reset else 2, self.sequence,
                                        image.width, image.height, cx, cy, visible, len(unit)) + unit)]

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

    def _encode_strategy(self, image, cursor, now):
        """Office is exact; auto/video classify PNG cost before choosing output.

        The private PNG canvas models actual incremental compression/cache cost
        during H as well as F. It never learns from H access-unit sizes. Cold
        or repair resets are excluded. Candidate PNG packets remain worker-local
        until a codec decision, so a costly update can go directly to H.
        """
        cursor = TileEncoder.validate(image, cursor)
        if (self.strategy=='office' and self.previous is not None and self.previous.size==image.size
                and not self.lossy and not self._force_png):
            # TileEncoder owns a complete immutable pixel snapshot already.
            # Avoid another whole-screen difference and two extra RGB copies.
            self.tiles.sequence=self.sequence
            frames=[(b'F',body) for body in self.tiles.encode(image,cursor)]
            self.sequence=self.tiles.sequence
            self.previous,self.cursor=self.tiles.previous,cursor
            self._cost_tiles=self._copy_tiles(self.tiles)
            self._diagnose('png','office')
            return frames
        image = image.convert('RGB')
        now = time.monotonic() if now is None else now
        resized = self.previous is None or self.previous.size != image.size
        changed = resized or ImageChops.difference(self.previous, image).getbbox() is not None
        if changed:
            self.last_change = now
        if resized:
            self._force_png = self._force_png or self.video_encoder is not None
            self._close_video()
            self._cost_tiles = TileEncoder()
            self._cost_sample_time = None
            self._expensive_since = self._quiet_since = None
            # One preview per new/reset geometry. No continuous JPEG fallback.
            if self._failure_reason is None and not self._force_png:
                jpeg = self._startup_jpeg(image)
                if len(jpeg) + VIDEO_HEADER.size <= MAX_FRAME:
                    self.sequence = (self.sequence + 1) & 0xffffffff
                    cx, cy, visible = cursor
                    frames = [(b'V', VIDEO_HEADER.pack(1, 3, self.sequence, image.width,
                               image.height, cx, cy, visible, len(jpeg)) + jpeg)]
                    self.tiles.previous = None
                    self.tiles.cache.clear()
                    self.lossy = True
                    self.previous, self.cursor = image.copy(), cursor
                    # Source pixels establish an analytical base without counting
                    # first/reset compression as evidence of ongoing motion.
                    self._cost_tiles.previous, self._cost_tiles.cursor = self.previous, cursor
                    self._diagnose('jpeg', 'first_frame')
                    return frames

        active_video = self.video_encoder is not None
        can_video = (self.strategy in ('auto', 'video') and self.enable_video and not self.video_failed)
        cost_frames = None
        expensive = severe = False
        if can_video and changed and not resized:
            self._cost_tiles.sequence = self.sequence
            threshold = max(131072, self.limit_kbps * 125)
            cooled = self._switch_time is None or now - self._switch_time >= 2
            size = self._large_png_cost(image) if cooled else 0
            if size >= threshold:
                # A bounded set of real compressed tiles already establishes
                # obvious expensive motion. Do not encode full-canvas PNG first.
                self._cost_tiles.previous, self._cost_tiles.cursor = image.copy(), cursor
            else:
                cost_frames = self._cost_tiles.encode(image, cursor)
                size = sum(map(len, cost_frames))
            elapsed = None if self._cost_sample_time is None else max(.001, now - self._cost_sample_time)
            self._cost_sample_time = now
            # The byte floor protects small palette/text updates even at high
            # sampling rates. Video preference lowers cost/observation thresholds.
            floor = 8192 if self.strategy == 'video' else 16384
            expensive = (size >= 32768 or (size >= floor and elapsed is not None and
                         size / elapsed >= self.limit_kbps * 125 * .7))
            severe = size >= threshold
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

        leaving_video = self._force_png or (active_video and (not can_video or
                         (self._quiet_since is not None and now - self._quiet_since >= 2)))
        if leaving_video:
            self._close_video()
            active_video = False
            self._switch_time = now
            self._expensive_since = None

        delay = .5 if self.strategy == 'video' else 2.0
        sustained = self._expensive_since is not None and now - self._expensive_since >= delay
        cooled = self._switch_time is None or now - self._switch_time >= 2
        use_video = can_video and not resized and not leaving_video and (
                    active_video or (changed and cooled and (severe or sustained)))
        if use_video:
            if not changed and cursor == self.cursor:
                return []
            frames = self._h264(image, cursor, now)
            if frames:
                self.previous, self.cursor = image.copy(), cursor
                self._diagnose('h264', 'motion_cost')
                return frames
            # Failed encode closes the prediction chain and repairs this exact
            # input with a full PNG reset; no JPEG or stale cache references.
            leaving_video = True

        stable_reset = self.lossy and not active_video and now - self.last_change >= .350
        if not changed and cursor == self.cursor and not stable_reset and not leaving_video:
            return []
        if self.lossy and not changed and not stable_reset and not leaving_video:
            self.sequence = (self.sequence + 1) & 0xffffffff
            self.cursor = cursor
            cx, cy, visible = cursor
            self._diagnose('png', 'office' if self.strategy == 'office' else 'sparse_motion')
            return [(b'F', PNG_HEADER.pack(1, 2, self.sequence, image.width, image.height,
                                          cx, cy, visible, 0, 0))]

        if self.lossy or resized or leaving_video:
            self.tiles.previous = None
            self.tiles.cache.clear()
        if cost_frames is not None and not self.lossy and not resized and not leaving_video:
            # This analytical baseline matches the receiver's exact PNG state.
            self.tiles = self._copy_tiles(self._cost_tiles)
            frames = [(b'F', body) for body in cost_frames]
        else:
            self.tiles.sequence = self.sequence
            frames = [(b'F', body) for body in self.tiles.encode(image, cursor)]
        self.sequence = self.tiles.sequence
        self.lossy = False
        self._force_png = False
        self.previous, self.cursor = image.copy(), cursor
        self._cost_tiles = self._copy_tiles(self.tiles)
        self._diagnose('png', 'office' if self.strategy == 'office' else 'sparse_motion')
        return frames

    def _large_png_cost(self, image):
        """Conservative bounded PNG probe; normal updates use exact tile cost.

        Twelve evenly spaced changed tiles are actually PNG-compressed. Use the
        *cheapest* sampled byte/pixel ratio, cache references included, to avoid
        promoting cheap palette animations over expensive static backgrounds.
        Verified scroll copies are removed before sampling. Only obvious broad
        incompressible motion takes this shortcut; all other decisions use the
        full incremental encoder and its real cache/scroll results.
        """
        old = self._cost_tiles.previous
        if old is None or old.size != image.size:
            return 0
        box = ImageChops.difference(old, image).getbbox()
        if box is None:
            return 0
        copy = TileEncoder._scroll(old, image, box)
        if copy:
            sx, sy, dx, dy, w, h = copy
            base = old.copy()
            base.paste(old.crop((sx, sy, sx + w, sy + h)), (dx, dy))
        else:
            base = old
        difference = ImageChops.difference(base, image)
        changed, pixels = [], 0
        for y in range(box[1] // TILE * TILE, box[3], TILE):
            for x in range(box[0] // TILE * TILE, box[2], TILE):
                tile_box = (x, y, min(x + TILE, image.width), min(y + TILE, image.height))
                if difference.crop(tile_box).getbbox() is not None:
                    changed.append(tile_box)
                    pixels += (tile_box[2] - x) * (tile_box[3] - y)
        if len(changed) < 12:
            return 0
        cheapest = float('inf')
        for index in range(12):
            tile = image.crop(changed[index * (len(changed) - 1) // 11])
            raw = tile.tobytes()
            entry = self._cost_tiles.cache.get((*tile.size, hashlib.sha256(raw).digest()))
            if entry is not None and entry[1] == raw:
                return 0  # Even one cheap repeated tile warrants exact costing.
            stream = io.BytesIO()
            tile.save(stream, format='PNG', compress_level=3)
            cheapest = min(cheapest, len(stream.getvalue()) / (tile.width * tile.height))
        return cheapest * pixels + len(changed) * PATCH.size
