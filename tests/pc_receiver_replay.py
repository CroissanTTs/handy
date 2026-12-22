"""Opt-in A-066 replay. No screen capture, network, OS input or system clipboard.

Run as python -B -m tests.pc_receiver_replay from a trusted source tree, or
use pc_receiver_compare.py for paired comparisons. Times stop at Tk photo
upload and the idle acknowledgement. There is no display scanout here.
"""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import gc
import io
import json
import math
from pathlib import Path
import queue
import statistics
import sys
import threading
import time
from time import perf_counter as now
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageChops
from windows import pc_desktop, pc_picture, pc_viewer
from windows.office_input_queue import LatestInputQueue
from windows.office_pointer_wait import PointerWait
from windows.pc_controls import Controls

if __package__:
    from .pc_receiver_fixture import SIZE, ONE_WAY, deliveries, motion, read_mark, video
else:  # The comparison driver supplies each trusted version of windows on PYTHONPATH.
    from pc_receiver_fixture import SIZE, ONE_WAY, deliveries, motion, read_mark, video


def until(timer, deadline):
    # Per-process high-resolution one-shot timer; never change system resolution.
    while (start := now()) < deadline:
        timer.wait(min(deadline, start + 0.02))


def send_action(desk, name, units):
    if name == "space":
        Controls(desk.send, platform="macos").chord(17, units)
        expected = [
            dict(type="key", code=code, down=down)
            for code, down in ((17, True), (units, True), (units, False), (17, False))
        ]
    else:
        expected = [dict(type="pointer_wheel", x=400, y=400, vertical=units, horizontal=0)]
        desk.send(expected[0].copy())
    if desk._take_commands() != expected:
        raise ValueError("Lost, reordered or duplicated in-memory input")


class Completed(queue.Queue):
    def __init__(self, rows):
        super().__init__(maxsize=1)
        self.rows = rows

    def _put(self, frame):
        self.rows[frame[0]]["queued"] = now()
        super()._put(frame)


class Receiver(pc_desktop.Desktop):
    def __init__(self, rows):
        cancelled = threading.Event()
        super().__init__(SimpleNamespace(cancelled=cancelled, cancel=cancelled.set), ack_on_paint=True)
        self.rows, self.viewport = rows, SIZE
        self.receiver = pc_desktop.ReceiverFeatures(
            dict(
                platform="macos", codec="adaptive-v4", fps_limit=60, capabilities=["input", "input-v1", "h264"]
            )
        )
        self._media_commands, self.split_input = LatestInputQueue(256), True
        self._packets, self.frames = queue.Queue(maxsize=4), Completed(rows)
        self.copy_s = 0.0

    def _new_decoder(self):
        decoder = super()._new_decoder()
        decode = decoder.decode

        def timed(kind, data):
            seq = int.from_bytes(data[2:6], "big")
            row = self.rows[seq]
            row.setdefault("start", now())
            self.copy_s = 0.0
            result = decode(kind, data)
            if result is not None:
                row["decoded"] = now()
                if kind == b"H":
                    avc, rgb = decoder.video_stages
                    row.update(avc=avc * 1e-9, rgb=rgb * 1e-9, pillow=self.copy_s)
                    row["workers"] = decoder.video.thread_count
            return result

        decoder.decode = timed
        return decoder

    def presented(self, sequence):
        row = self.rows[sequence]
        row["idle"] = now()
        accepted = super().presented(sequence)
        if not accepted or self._take_media() != [dict(type="ack", sequence=sequence)]:
            raise ValueError("Missing or unexpected media ACK")
        row["ack"] = now()
        return accepted


class HiddenViewer(pc_viewer.Viewer):
    """Withdraw the only window; upload pixels and observe the real Tk idle acknowledgement."""

    def __init__(self, desk, limit, root):
        import tkinter as tk
        from PIL import ImageTk

        self.desktop = desk
        self.paint_clock = pc_picture.PictureClock(limit)
        self.frame = self.rendered = self.render_bounds = self.paint_ack = None
        self.clip_job = self.callback = None
        self.cross_keys = False
        self.job = SimpleNamespace(done=threading.Event())
        self.closed = self.frame_wait = False
        self.events, self.active_until, self.last_status = queue.Queue(), 0.0, math.inf
        self.previous = None
        self.polls = 0
        self.window = self
        self.root = root
        self.next_poll = tk.IntVar(master=root)
        self.failures = []
        root.report_callback_exception = lambda typ, exc, tb: self.failures.append(str(typ))
        self.canvas = tk.Canvas(root, width=SIZE[0], height=SIZE[1], highlightthickness=0)
        self.photo = ImageTk.PhotoImage("RGB", SIZE, master=self.canvas)
        self.background = self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        root.update_idletasks()
        if root.winfo_ismapped():
            raise RuntimeError("Expected a withdrawn window")
        self.size = SIZE

    def bounds(self):
        return SIZE

    def noop(self):
        pass

    cursor = dispatch_win_shortcuts = flush_move = clear_recovery = apply_saved_resolution = noop

    def next_picture(self, stamp):
        earliest = self.paint_clock.earliest
        frame = super().next_picture(stamp)
        if frame:
            row = self.desktop.rows[frame[0]]
            row["take"] = now()
            row["gate"] = max(0.0, min(earliest or 0.0, row["take"]) - row["queued"])
        return frame

    def after(self, ms, callback):
        # Viewer.poll requests the next Tk tick. Let the test driver check for
        # worker errors between ticks without changing the selected interval.
        if callback != self.poll:
            raise RuntimeError("Unexpected timer")
        self.polls += 1
        return self.root.after(ms, self.next_poll.set, self.polls)

    def wait(self):
        if self.next_poll.get() != self.polls:
            self.root.wait_variable(self.next_poll)
        if self.next_poll.get() != self.polls or self.failures:
            raise RuntimeError("Tk timer or idle callback failed")

    def getpixel(self, xy):
        return tuple(self.root.tk.call(str(self.photo), "get", *xy))

    def after_idle(self, callback, *args):
        self.desktop.rows[self.frame[0]]["draw"] = now()
        self.callback = self.root.after_idle(callback, *args)
        return self.callback

    def after_cancel(self, token):
        self.root.after_cancel(token)
        self.callback = None

    def step(self):
        self.poll()
        if not self.callback:
            return
        self.callback = None
        self.root.update_idletasks()
        row = self.desktop.rows[self.frame[0]]
        if self.root.winfo_ismapped() or self.failures or self.paint_ack or "ack" not in row:
            raise RuntimeError("Missing or invalid hidden paint")
        value = read_mark(self)
        if value != row["frame"].mark:
            raise ValueError("Tk marker differs from decoded frame")
        # Sample the displayed marker and three scene points. A full Tk read
        # per frame would add an unrelated six-megabyte copy to the experiment.
        pixels = self.rendered.load()
        for xy in ((128, 60), (1158, 879), (500, 580)):
            if self.getpixel(xy) != pixels[xy]:
                raise ValueError("Hidden Tk pixel mismatch")
        probe = tuple(pixels[x, y] for y in range(60, 1042, 29) for x in (128, 487, 921, 1158))
        row["changed"] = self.previous is not None and probe != self.previous
        self.previous = probe
        row["observed"] = value

    def finish(self):
        self.root.after_cancel(self.timer)
        data = self.root.tk.call(str(self.photo), "data", "-format", "ppm")
        image = Image.open(io.BytesIO(data)).convert("RGB")
        if image.size != SIZE or self.rendered.size != SIZE or image.tobytes() != self.rendered.tobytes():
            raise ValueError("Last photo pixels differ from the final decoded image")
        return image


def produce(desk, scene, schedule, origin, dispatch, stop):
    events = [(at, 0, i) for i, (at, _) in enumerate(scene.actions)]
    events.extend((at, 1, frame.seq) for at, frame in schedule)
    with closing(PointerWait()) as timer:
        for at, picture, key in sorted(events):
            if picture:
                until(timer, origin + at)
            else:
                # Some marks precede a source boundary by just 86 microseconds.
                # Yield only for the last millisecond of the 71 synthetic sends.
                until(timer, origin + at - 0.0012)
                while now() < origin + at:
                    time.sleep(0)
            if stop.is_set():
                return
            if not picture:
                dispatch.append(now())
                send_action(desk, scene.name, scene.actions[key][1])
                continue
            row = desk.rows[key]
            frame = row["frame"]
            for chunk in frame.chunks:
                row["depth"] = desk._packets.qsize()
                while desk._packets.full():
                    if stop.is_set() or desk.peer.cancelled.is_set():
                        return
                    until(timer, now() + 0.0005)
                row["received"] = now()
                desk._queue_picture(frame.kind, chunk)


def run(scene, *, limit=60, down=10_000):
    import tkinter as tk

    root = tk.Tk()
    try:
        root.withdraw()
        return replay(root, scene, limit, down)
    finally:
        root.destroy()


def replay(root, scene, limit, down):
    schedule = list(deliveries(scene.frames, down))
    if any(len(frame.chunks) != 1 for frame in scene.frames):
        raise ValueError("This replay measures one complete packet per picture")
    rows = {frame.seq: dict(frame=frame, due=at) for at, frame in schedule}
    desk = Receiver(rows)
    view = HiddenViewer(desk, limit, root)
    dispatch, shutdown = [], threading.Event()
    wake = SimpleNamespace(notify=lambda: None)
    # Include allocation as well as unpack for both import implementations.
    module, method = (pc_desktop, "_rgb_canvas") if hasattr(pc_desktop, "_rgb_canvas") else (Image, "frombytes")
    original = getattr(module, method)

    def frombytes(*args, **kwargs):
        start = now()
        value = original(*args, **kwargs)
        desk.copy_s += now() - start
        return value

    with patch.object(module, method, frombytes), ThreadPoolExecutor(2) as workers:
        decoder = workers.submit(desk._decode, desk._packets, wake)
        origin = now() - schedule[0][0] + 0.025
        feeder = workers.submit(produce, desk, scene, schedule, origin, dispatch, shutdown)
        deadline = origin + max(scene.seconds, schedule[-1][0]) + 2.0
        cpu = cpu_end = None
        try:
            while now() < deadline:
                if now() >= origin and cpu is None:
                    cpu = time.process_time()
                if now() >= origin + scene.seconds and cpu_end is None:
                    cpu_end = time.process_time()
                if feeder.done():
                    feeder.result()
                if decoder.done():
                    decoder.result()
                    raise RuntimeError(desk.error or "Unexpected decoder exit")
                view.step()
                if "ack" in rows[scene.frames[-1].seq] and cpu_end is not None:
                    break
                view.wait()
            else:
                raise TimeoutError("Final frame missing")
        finally:
            shutdown.set()
            feeder_done = feeder.exception(timeout=3)
            if not decoder.done():
                desk._packets.put(None, timeout=1)
            decoder.result(timeout=3)
            if feeder_done:
                raise feeder_done
    surface = view.finish()
    if desk.error or desk._pending or desk._held or len(dispatch) != len(scene.actions):
        raise RuntimeError(desk.error or "Unfinished picture or input")
    if scene.expected and ImageChops.difference(scene.expected, surface).getbbox():
        raise ValueError("Final static image is not exact")
    result = summarize(scene, rows, dispatch, origin)
    result.update(
        refresh=limit,
        down_kbps=down,
        final_photo_matches_decoder=True,
        cpu_s=round(cpu_end - cpu, 3),
        session_polls=view.polls,
        session_replaced=desk._skipped,
        image_import=method,
        sink="withdrawn Tk PhotoImage, not scanout",
        tk_version=root.tk.call("info", "patchlevel"),
    )
    if sum("ack" not in r for r in rows.values()) != desk._skipped:
        raise ValueError("Missing snapshot was not counted as replaced")
    return result


def metric(values):
    if not values:
        return None
    values = sorted(values)
    return [
        round(v * 1000, 3)
        for v in (statistics.fmean(values), values[math.ceil(0.95 * len(values)) - 1], values[-1])
    ]


def stages(row):
    keys = ["received", "start", "decoded", "queued", "take", "draw", "idle", "ack"]
    points = [row[key] for key in keys]
    if points != sorted(points):
        raise ValueError("Inconsistent frame timings")
    parts = dict(
        zip(
            ("packet_wait", "decode", "publish", "ui_wait", "hidden_upload", "idle", "ack"),
            [b - a for a, b in zip(points, points[1:])],
        )
    )
    if "avc" in row:
        residual = parts.pop("decode")
        for key in ("avc", "rgb", "pillow"):
            parts[key] = row[key]
            residual -= row[key]
        if residual < -1e-6:
            raise ValueError("Overlapping decoder stages")
        parts["decode_other"] = residual
    parts["gate"] = row["gate"]
    parts["poll"] = parts.pop("ui_wait") - row["gate"]
    return parts


def echo(scene, rows, dispatch, origin):
    seen = {}
    for row in rows:
        mark = row["observed"]
        if mark and row["changed"]:
            action = (mark - 1) // 24 if scene.name == "space" else mark - 1
            seen.setdefault(action, row)
    if not seen or max(seen) + 1 != len(scene.actions):
        raise ValueError("Last input did not produce a changed frame")
    delays = sorted((row["draw"] - origin - scene.actions[i][0], i) for i, row in seen.items())
    rank = math.ceil(0.95 * len(delays))
    delay, key = delays[rank - 1]
    row = seen[key]
    parts = stages(row)
    parts.update(
        input_to_tick=row["frame"].tick - scene.actions[key][0],
        modeled_delivery=row["due"] - row["frame"].tick,
        replay_jitter=row["received"] - origin - row["due"],
    )
    if abs(sum(parts.values()) - (row["ack"] - origin - scene.actions[key][0])) > 1e-6:
        raise ValueError("Tail components do not match the same input and frame")
    result = dict(
        sent=len(dispatch),
        matched=len(seen),
        missed=len(dispatch) - len(seen),
        rank=rank,
        tail_input=key + 1,
        tail_sequence=row["frame"].seq,
        model_to_hidden_upload_ms=round(delay * 1000, 3),
        tail_received_to_draw_ms=round((row["draw"] - row["received"]) * 1000, 3),
        last_input_to_final_draw_ms=round((rows[-1]["draw"] - origin - scene.actions[-1][0]) * 1000, 3),
        tail_parts_ms={k: round(v * 1000, 3) for k, v in parts.items()},
        dispatch_jitter_ms=metric([at - origin - scene.actions[i][0] for i, at in enumerate(dispatch)]),
        late_dispatches=sum(
            dispatch[i] + ONE_WAY
            > origin
            + next(
                frame.tick
                for frame in scene.frames
                if frame.mark >= (i * 24 + 1 if scene.name == "space" else i + 1)
            )
            for i in range(len(dispatch))
        ),
    )
    if not result["late_dispatches"]:
        observed = sorted((r["draw"] - dispatch[i], i) for i, r in seen.items())
        elapsed, actual_key = observed[rank - 1]
        result.update(dispatch_to_hidden_upload_ms=round(elapsed * 1000, 3), dispatch_tail_input=actual_key + 1)
    for label, start in (("first", 0), ("reverse", 1 if scene.name == "space" else 24)):
        if label == "reverse" and scene.name == "video":
            continue
        first = min(i for i in seen if i >= start)
        result[label + "_draw_ms"] = round((seen[first]["draw"] - origin - scene.actions[start][0]) * 1000, 3)
    return result


def byte_counts(rows, seconds):
    """Decimal peak is based on packet completion times in the modeled window."""
    frames = [r for r in rows if 0 <= r["due"] < seconds]
    total = left = pending = peak = 0
    for row in frames:
        pending += row["frame"].size
        total += row["frame"].size
        while frames[left]["due"] <= row["due"] - 1:
            pending -= frames[left]["frame"].size
            left += 1
        peak = max(peak, pending)
    return total, peak


def summarize(scene, rows, dispatch, origin):
    all_rows = list(rows.values())
    end = origin + scene.seconds

    def window(key):
        return [r for r in all_rows if origin <= r.get(key, math.inf) < end]

    shown = window("draw")
    active = [r for r in shown if scene.name != "space" or r["frame"].kind == b"H"]
    decoded = [r for r in window("decoded") if scene.name != "space" or r["frame"].kind == b"H"]
    displayed = [r for r in all_rows if "ack" in r]
    if len(displayed) + sum("ack" not in r and "queued" in r for r in all_rows) != len(all_rows):
        raise ValueError("A frame dependency was lost")
    vectors = [stages(r) for r in active]
    times = {k: metric([v[k] for v in vectors if k in v]) for k in sorted(set().union(*vectors))}
    average = max(times, key=lambda k: times[k][0])
    counts = {k: len(window(k)) for k in ("received", "queued", "take", "draw", "ack")}
    counts["replaced"] = sum("ack" not in r for r in window("queued"))
    pairs = [
        (a, b)
        for a, b in zip(active, active[1:])
        if scene.name != "space" or (a["observed"] <= 24) == (b["observed"] <= 24)
    ]
    intervals = [b["draw"] - a["draw"] for a, b in pairs]
    if not pairs:
        raise ValueError("Too few frames to measure a gap")
    earlier, later = pairs[intervals.index(max(intervals))]
    worst = dict(
        previous_sequence=earlier["frame"].seq,
        sequence=later["frame"].seq,
        since_previous_upload_ms={
            k: round((later[k] - earlier["draw"]) * 1000, 3)
            for k in ("received", "start", "decoded", "queued", "take", "draw", "idle", "ack")
        },
        replay_jitter_ms=round((later["received"] - origin - later["due"]) * 1000, 3),
        parts_ms={k: round(v * 1000, 3) for k, v in stages(later).items()},
    )
    size, peak = byte_counts(all_rows, scene.seconds)
    return dict(
        scene=scene.name,
        corpus=scene.digest(),
        seconds=scene.seconds,
        app_bytes=size,
        app_kB_s=round(size / scene.seconds / 1000, 3),
        app_peak_kB=peak / 1000,
        counts=counts,
        different_hidden_uploads=sum(r["changed"] for r in active),
        changed_phases=len({r["observed"] for r in active if r["changed"]}),
        longest_mean_stage=average,
        stage_ms=times,
        gap_ms=metric(intervals),
        gaps_over_40ms=sum(t > 0.04 for t in intervals),
        worst=worst,
        gate_waits=sum(r["gate"] > 0 for r in active),
        replay_jitter_ms=metric([r["received"] - origin - r["due"] for r in window("received")]),
        all_decode_ms=metric([r["decoded"] - r["start"] for r in decoded]),
        all_pillow_ms=metric([r["pillow"] for r in decoded if "pillow" in r]),
        received_to_hidden_upload_ms=metric([r["draw"] - r["received"] for r in active]),
        received_to_take_ms=metric([r["take"] - r["received"] for r in active]),
        peak_packet_backlog=max(r["depth"] for r in window("received")),
        avc_workers=sorted({r["workers"] for r in all_rows if "workers" in r}),
        final_mark=displayed[-1]["observed"],
        final_exact=True if scene.expected else None,
        feedback=echo(scene, displayed, dispatch, origin),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--scenes",
        nargs="+",
        choices=["scroll", "fine", "space", "video"],
        default=["scroll", "fine", "space", "video"],
    )
    cli.add_argument("--refresh", nargs="+", type=int, choices=[0, 30, 60], default=[60])
    cli.add_argument("--phase-ms", type=int, choices=[3, 8, 13], default=8)
    cli.add_argument("--down-kbps", type=int, choices=[1000, 2500, 5000, 10000], default=10000)
    cli.add_argument("--label", default="current")
    cli.add_argument("--expected-root", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--shared-video", action="store_true", help=argparse.SUPPRESS)
    cli.add_argument("--smoke", action="store_true", help="One video second and four marks only")
    args = cli.parse_args()
    if args.expected_root:
        for module in (pc_desktop, pc_viewer, pc_picture):
            if Path(module.__file__).resolve().parents[1] != args.expected_root.resolve():
                raise RuntimeError("Wrong receiver tree on PYTHONPATH")
    packets = (
        [base64.b64decode(line, validate=True) for line in sys.stdin.read().splitlines()]
        if args.shared_video
        else None
    )
    for name in args.scenes:
        scene = video(args.smoke, args.phase_ms, packets) if name == "video" else motion(name)
        for limit in args.refresh:
            gc.collect()
            result = run(scene, limit=limit, down=args.down_kbps)
            print(
                json.dumps(dict(label=args.label, phase_ms=args.phase_ms if name == "video" else 8, **result)),
                flush=True,
            )


if __name__ == "__main__":
    main()
