"""A session-owned token bucket for encoded media payloads, never control JSON.

Call ``delay_for`` before each fragment (at most ``burst_bytes``). A positive
result reserves nothing: wait, then retry the same fragment. Zero debits exactly
once. The TLS owner uses one instance across F/V/H packets; no encoder thread
access is needed. kbps means 1000 bits/second; transport overhead is separate.
"""
import math
import time

ALLOWED_RATES = (256, 512, 1024, 2048, 4096)
DEFAULT_BURST_BYTES = 65536


class MediaBudget:
    def __init__(self, rate_kbps=1024, burst_bytes=DEFAULT_BURST_BYTES, clock=time.perf_counter):
        self._validate_rate(rate_kbps)
        if type(burst_bytes) is not int or not 1 <= burst_bytes <= 65536:
            raise ValueError('Unsupported media burst')
        self.clock = clock
        self.burst_bytes = burst_bytes
        self.rate_kbps = rate_kbps
        self._tokens = float(burst_bytes)
        self._time = self._validate_time(clock())

    @staticmethod
    def _validate_rate(rate):
        if type(rate) is not int or rate not in ALLOWED_RATES:
            raise ValueError('Unsupported media rate')

    @staticmethod
    def _validate_time(now):
        if not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError('Invalid media clock')
        return float(now)

    def _refill(self, now):
        now = self._validate_time(now)
        if now > self._time:
            self._tokens = min(self.burst_bytes,
                               self._tokens + (now - self._time) * self.rate_kbps * 125)
            self._time = now

    def configure(self, rate_kbps):
        self._validate_rate(rate_kbps)
        # Accrue existing elapsed time at the old rate; configuring cannot grant
        # a fresh burst or retroactively earn tokens at the new rate.
        self._refill(self.clock())
        self.rate_kbps = rate_kbps

    def full(self):
        """The previous burst has been earned back. This does not spend or reserve bytes."""
        self._refill(self.clock())
        return self._tokens >= self.burst_bytes

    def delay_for(self, size, now=None):
        if type(size) is not int or not 0 <= size <= self.burst_bytes:
            raise ValueError('Media fragment exceeds burst')
        self._refill(self.clock() if now is None else now)
        if size <= self._tokens:
            self._tokens -= size
            return 0.0
        return (size - self._tokens) / (self.rate_kbps * 125)
