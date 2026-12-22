"""Windows sender under delayed cumulative feedback. Run in a dedicated process.

python -B -m tests.pc_sender_window [--link normal|weak] [--release partial|prefix|cumulative]
The only source is the generated film. The two TLS connections use temporary
credentials, loopback sockets, a fake display and a recording input sink.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import select
import socket
import struct
from tempfile import TemporaryDirectory
from time import perf_counter as clock
from unittest.mock import patch

from tests import pc_display_phase_probe as phase
from tests import video_path_probe as path
from windows.office_adaptive import MAX_OUTSTANDING_BYTES
from windows.pc_desktop import Decoder

FINAL = 16
RELEASES = ("partial", "prefix", "cumulative")


def stamp(base, index):
    image = base.copy()
    for bit in range(5):
        color = 233 if index & (1 << bit) else 22
        left = 64 * bit
        image.paste((color,)*3, (left, 0, left + 64, 64))
    image._handy_frozen = True
    return image


def identify(image):
    return sum((1 << bit) for bit in range(5) if sum(image.getpixel((bit*64 + 32, 32))) > 384)


class Host(path.MeasuredHost):
    def __init__(self, root, link):
        super().__init__(root, "video-full", link, source_fps=60, fixed_pointer=True, prepared_motion=True)
        source = self.capture_factory()
        assert len(source.prepared) == FINAL
        self.pictures = [stamp(img, i) for i, (img, _) in enumerate(source.prepared)]
        self.pictures.append(stamp(self.pictures[0], FINAL))
        source.prepared = ()
        self.capture_factory = lambda: source
        self.reads, self.frames, self.evaluations, self.receipts = [], {}, [], {}
        self.stop_at = None
        self.crossings = []
        self.peak = 0
        self.paid = {}

        async def capture():
            now = clock()
            origin = self.reads[0][0] if self.reads else now
            t = int((now - origin) * 60) % 30
            index = FINAL if self.stop_at is not None and now >= self.stop_at else min(t, 30 - t)
            self.reads.append((now, index))
            return self.pictures[index], (0, 0, False)

        source.read = capture

    async def _frames_v2(self, writer, lock, encoder, closing, ready, view):
        policy = encoder.policy
        original_gate, original_sent, original_ack = policy.can_capture, policy.sent, policy.ack

        def gate(*args, **kwargs):
            allowed = original_gate(*args, **kwargs)
            self.evaluations.append((clock(), allowed, tuple(self.trace.pending)))
            return allowed

        def sent(sequence, size, *args, **kwargs):
            self.paid[sequence] = clock(), size
            before = policy.outstanding_bytes
            cap = 32768 if policy.constrained() and not policy.preview_pending() else MAX_OUTSTANDING_BYTES
            original_sent(sequence, size, *args, **kwargs)
            self.peak = max(self.peak, policy.outstanding_bytes)
            if kwargs.get("video") and before < cap <= policy.outstanding_bytes:
                self.crossings.append((sequence, before, size, cap))

        def ack(sequence, *args, **kwargs):
            accepted = original_ack(sequence, *args, **kwargs)
            if accepted:
                self.receipts[sequence] = clock()
            return accepted

        policy.can_capture, policy.sent, policy.ack = gate, sent, ack
        try:
            return await super()._frames_v2(writer, lock, encoder, closing, ready, view)
        finally:
            del policy.can_capture, policy.sent, policy.ack

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        if typ in path.MEDIA and value[1] & 2:
            seq = struct.unpack_from("!I", value, 2)[0]
            self.frames[seq] = (*self.reads[-1], clock(), typ, bool(value[1] & 1))
        return await super()._write(writer, lock, typ, value, *args, **kwargs)


def ms(seconds):
    return round(seconds*1000, 2)


def release_sequence(held, mode):
    # Free only the oldest, all but the newest, or the entire backlog.
    return held[{"partial": 0, "prefix": -2, "cumulative": -1}[mode]]


def trial(host, sockets, release):
    screen, side = sockets
    decoder = Decoder(dict_tiles=True)
    held, rows = [], []
    started = clock()
    hold = first_ack = fallback = saw_end = None
    events = [dict(type="key", code=65, down=d) for d in (True, False)]

    def ack(seq):
        path.send(screen, dict(type="ack", sequence=seq))

    while True:
        now = clock()
        if now - started > 20:
            raise TimeoutError(("synthetic trial", len(rows), len(held), bool(host.stop_at),
                                bool(first_ack), bool(saw_end)))
        if held and host.stop_at is None:
            at, allowed, pending = host.evaluations[-1]
            if not allowed and pending == tuple(held) and at >= hold and now - rows[-1][1] >= .08:
                if len(held) < 2:
                    raise RuntimeError(("Only one outstanding frame", host.peak, rows[-1][2]))
                # Stop only after every frame in the blocked window was decoded.
                # The final image never changes again, even after a partial ACK.
                host.stop_at = clock()
                for event in events:
                    path.send(side, event)
        if host.stop_at and not first_ack and now - host.stop_at >= .22 and len(host.keys.events) >= 2:
            if host.keys.events != events:
                raise RuntimeError("Incorrect split input sequence")
            first_ack = clock()
            ack(release_sequence(held, release))
        if (first_ack and not fallback and not saw_end and release != "cumulative"
                and now - first_ack >= .8 and held[-1] in host.trace.pending):
            # A partial receipt can leave the flight above either limit.
            # This extra wait is deliberately introduced by the test client.
            fallback = clock()
            ack(held[-1])
        if saw_end and now - saw_end > .8 and not host.trace.pending:
            break
        sockets_ready = [s for s in sockets if s.pending()] or select.select(sockets, [], [], .005)[0]
        for sock in sockets_ready:
            kind, packet = path.receive(sock)
            if kind == b"J":
                if packet.get("type") == "ping":
                    path.send(sock, {"type": "pong", **{k: packet[k] for k in ("probe", "fence") if k in packet}})
                continue
            if kind not in path.MEDIA or sock is not screen:
                raise ValueError("Unexpected media")
            arrived = clock()
            seq, image, _ = decoder.decode(kind, packet)
            if not packet[1] & 2:
                continue
            drawn = clock()
            marker = identify(image)
            if marker != host.frames[seq][1]:
                raise ValueError(("Decoded marker mismatch", seq, marker, host.frames[seq][1]))
            rows.append((seq, drawn, marker, kind, arrived))
            if not hold and kind == b"H" and drawn - rows[0][1] > 1.6 and len(rows) >= 14:
                hold = drawn
            if not hold:
                ack(seq)
            elif not first_ack:
                held.append(seq)
            else:
                ack(seq)
                if marker == FINAL and not saw_end:
                    saw_end = drawn
    return summarize(host, rows, held, events, hold, first_ack, fallback, saw_end, release)


def summarize(host, rows, held, events, hold, first_ack, fallback, saw_end, release):
    after = [row for row in rows if row[1] >= first_ack]
    confirmed = host.receipts[release_sequence(held, release)]
    stamps = [r[1] for r in rows]
    seen = [r[2] for r in rows]
    if host.keys.events != events or not after:
        raise ValueError("Missing synthetic events or frames")
    seq = after[0][0]
    read, _, queue_time, _, _ = host.frames[seq]
    active = [entry for entry in rows if entry[1] - stamps[0] < 1.6]
    old = [entry for entry in host.frames.values() if entry[0] < host.stop_at and entry[3] == b"H"]
    # The last release time counts only an ACK that actually preceded this capture.
    released = fallback if fallback and host.receipts.get(held[-1], float("inf")) <= read else first_ack
    return dict(
        release=release, held=len(held), applied=len(host.keys.events), h264=sum(row[3] == b"H" for row in rows),
        captured=len(host.reads), pictures=len(rows), changed=1 + sum(a != b for a, b in zip(seen, seen[1:])),
        active_changed=1 + sum(a[2] != b[2] for a, b in zip(active, active[1:])),
        active_gap_ms=ms(max((b[1] - a[1] for a, b in zip(active, active[1:])), default=0)),
        active_bytes=sum(host.paid[row[0]][1] for row in active),
        first_h_ms=ms(old[0][2] - old[0][0]), max_h_ms=ms(max(x[2] - x[0] for x in old)),
        before_release=sum(host.stop_at <= t < confirmed for t, _ in host.reads),
        stale_captures=sum(m != FINAL for t, m in host.reads if t >= host.stop_at),
        delayed_old=sum(t < host.stop_at <= sent for t, _, sent, _, _ in host.frames.values()),
        first_after=after[0][2], final=seen[-1], final_ms=ms(saw_end - host.stop_at),
        ack_to_final_ms=ms(saw_end - first_ack), released_to_final_ms=ms(saw_end - released),
        server_ack_to_capture_ms=ms(read - confirmed), final_encode_ms=ms(queue_time - read),
        hold_ms=ms(first_ack - hold), max_gap_ms=ms(max(b - a for a, b in zip(stamps, stamps[1:]))),
        fallback_wait_ms=ms(released - first_ack), fallback_sent=fallback is not None,
        idrs=sum(k == b"H" and reset for _, _, _, k, reset in host.frames.values()),
        new_idrs=sum(k == b"H" and reset and t >= host.stop_at for t, _, _, k, reset in host.frames.values()),
        app_bytes=sum(v[2] for v in host.trace.packets), down_bytes=host.link.down.total,
        up_bytes=host.link.up.total, peak=host.peak, crossings=host.crossings,
    )


def run(weak, release):
    if release not in RELEASES:
        raise ValueError("Choose a release mode")
    rtt, kbps = (180, 1800) if weak else (4, 10000)
    profiles = path.server.device_profiles
    with TemporaryDirectory() as folder, patch.object(profiles, "warm_up"), \
            patch.object(profiles, "local_kind", return_value="tower"), patch.object(profiles, "remember"):
        root = Path(folder)
        host = Host(root, path.SyntheticLink(rtt, kbps))
        pin = path.credentials(root, host, False, False)
        try:
            host.start()
            with ExitStack() as resources:
                sockets, _ = phase.channels(host, root, pin, False, resources)
                try:
                    return dict(rtt=rtt, kbps=kbps, **trial(host, sockets, release))
                finally:
                    for sock in sockets:
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
        finally:
            host.stop()
            host.pictures.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--link", choices=["both", "normal", "weak"], default="both")
    parser.add_argument("--release", choices=["all", *RELEASES], default="all")
    args = parser.parse_args()
    for link in ("normal", "weak"):
        if args.link not in (link, "both"):
            continue
        for mode in RELEASES:
            if args.release in (mode, "all"):
                print(json.dumps(run(link == "weak", mode)), flush=True)
