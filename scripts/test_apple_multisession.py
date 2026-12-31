"""Two independent TLS desktops in each direction. Synthetic capture and input only."""
from contextlib import ExitStack, contextmanager
import os
from queue import Empty
import subprocess
import time

import pytest

from scripts.apple_pause_trace import PauseTrace
from scripts.apple_video_trace import (EncoderTrace, Receipt, SurfaceClock, feedback_rows, motion_trace,
                                       recovery_report, scheduling_bounds, summarize, surface_report,
                                       video_due, video_progress)
from scripts.test_apple_loopback import ROOT, mac_test_command
from tests.test_office_server import service
from tests.test_office_session_v3 import setup

NATIVE_END = os.environ.get("HANDY_PC_RC24_FIXTURE") == "1"
pytestmark = pytest.mark.skipif(os.environ.get("HANDY_PC_RC12_FIXTURE") != "1",
                                reason="Requires the reviewed Windows RC 12 peer")


@contextmanager
def endpoint(path):
    path.mkdir()
    fixture = service.__wrapped__(path)
    receiver, _, _, captures, inputs, _, _ = next(fixture)
    try:
        assert receiver.host == "127.0.0.1" and receiver.pc_split
        setup(receiver)
        (path / "port").write_text(str(receiver.port))
        yield receiver, captures, inputs, PauseTrace(receiver, captures, delay=.25)
    finally:
        next(fixture, None)


@contextmanager
def verified_child(case, **environment):
    command = mac_test_command(case)
    with subprocess.Popen(command, cwd=ROOT, env=dict(os.environ, **environment)) as child:
        def wait(label, predicate, timeout=8):
            deadline = time.monotonic() + timeout
            while not predicate():
                if child.poll() is not None or time.monotonic() >= deadline:
                    pytest.fail(f"Loopback stopped at {label}")
                time.sleep(.02)
        try:
            yield wait
            assert child.wait(timeout=10) == 0
        finally:
            if child.poll() is None:
                child.terminate()


@pytest.mark.skipif(os.environ.get("HANDY_PC_RC20_FIXTURE") != "1", reason="Requires a reviewed RC 20+ host")
def test_swift_presence_windows(tmp_path):
    """An old host sends a valid hello but must never receive a desktop proof."""
    from windows.pc_pairing import Access

    folder = tmp_path / "presence"
    with endpoint(folder) as (receiver, captures, inputs, trace):
        receiver._desktop_available = lambda: True
        with verified_child("WindowsDesktopTests.testReadOnlyWindowsPresence",
                            HANDY_TEST_DIR=str(folder), HANDY_TEST_PORT=str(receiver.port)) as wait:
            proof = folder / "synthetic-check"
            wait("synthetic pairing", lambda: receiver.pc_pairs.reviews() and proof.exists())
            item, = receiver.pc_pairs.reviews()
            assert item["address"] == "127.0.0.1" and item["check"] == proof.read_text()
            assert receiver.pc_pairs.decide(item["id"], True, access=Access(control=True))
        assert trace.auth == (["pair", "desktop-status-v1"] if NATIVE_END else ["pair"])
        assert not captures and not inputs and not receiver.pc_pairs.reviews()
        assert receiver._viewer is None and receiver._release_desktop is None
        assert not receiver._collaborators


@pytest.mark.skipif(os.environ.get("HANDY_PC_RC20_FIXTURE") != "1", reason="Requires desktop-release-v1")
def test_swift_handoff_windows(service):
    run_swift_handoff(service, opted_in=NATIVE_END)


@pytest.mark.skipif(os.environ.get("HANDY_PC_RC20_FIXTURE") != "1", reason="Requires split release")
@pytest.mark.parametrize("first", ["desktop", "input"])
def test_swift_handoff_end_order(service, monkeypatch, first):
    """Delay one test lane. RC 24 must negotiate W-054 and produce both reasons itself."""
    import asyncio

    receiver = service[0]
    original_read, original_write = receiver._read, receiver._write
    advertised, acknowledgements, order = [], [], []
    input_lanes = set()
    notified = set()
    main_readers = set()

    async def read(reader):
        value = await original_read(reader)
        if value["type"] == "config" and value.get("role") == "display":
            main_readers.add(reader)
        if value["type"] == "desktop_end_support":
            assert len(acknowledgements) < len(advertised) and value == {"type": "desktop_end_support"}
            assert reader in main_readers and reader not in acknowledgements
            acknowledgements.append(reader)
            if NATIVE_END:
                return value
            # The original service has no handler for this one-way notification.
            return await original_read(reader)
        return value

    async def write(writer, lock, kind, value, *args, **kwargs):
        if kind == b"J":
            if value["type"] == "ready" and (NATIVE_END or not advertised):
                advertised.append(writer)
                if NATIVE_END:
                    assert value["capabilities"].count("desktop-end-v1") == 1
                else:
                    value = dict(value, capabilities=[*value["capabilities"], "desktop-end-v1"])
            elif value["type"] == "input_ready":
                input_lanes.add(writer)
            elif value["type"] == "disconnect":
                lane = "input" if writer in input_lanes else "desktop"
                assert len(acknowledgements) == 1 and lane not in notified
                if NATIVE_END:
                    assert value == {"type": "disconnect", "reason": "desktop_replaced"}
                notified.add(lane)
                if lane != first:
                    await asyncio.sleep(.06)
                order.append(lane)
                if not NATIVE_END:
                    value = dict(value, reason="desktop_replaced")
        return await original_write(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(receiver, "_read", read)
    monkeypatch.setattr(receiver, "_write", write)
    run_swift_handoff(service, opted_in=True)
    assert order[0] == first
    if NATIVE_END:
        assert notified == {"desktop", "input"}
        assert len(advertised) == len(acknowledgements) == 2  # Owner and replacement.
    else:
        assert len(acknowledgements) == 1


def run_swift_handoff(service, opted_in=False):
    from windows.pc_pairing import Access

    receiver, _, _, captures, targets, _, folder = service
    assert receiver.host == "127.0.0.1" and receiver.pc_split
    setup(receiver)
    # Only the synthetic service controls this simulated host lock. Real
    # desktop availability checks are never called or changed by this test.
    receiver._desktop_available = lambda: (folder / "allow").exists()

    def seen(text):
        return any(e.get("text") == text for target in targets for e in target.events)

    def mark(name):
        (folder / name).touch(exist_ok=False)

    with verified_child("WindowsDesktopTests.testSwiftViewerHandsOffWindowsDesktop",
                        HANDY_TEST_END_OFFERED="1" if opted_in else "0",
                        HANDY_TEST_DIR=str(folder), HANDY_TEST_PORT=str(receiver.port)) as wait:
        proof = folder / "synthetic-check"
        for _ in range(2):
            wait("approval", lambda: receiver.pc_pairs.reviews() and proof.exists())
            item, = receiver.pc_pairs.reviews()
            assert not proof.is_symlink() and not captures and not targets
            assert item["address"] == "127.0.0.1" and item["check"] == proof.read_text()
            proof.unlink()
            assert receiver.pc_pairs.decide(item["id"], True, access=Access(control=True))
        wait("protected owner", lambda: seen("owner") and receiver._desktop_reason() == "desktop_active")
        initial = receiver._viewer
        assert initial is not None
        mark("ready")
        wait("availability", lambda: (folder / "allow").exists())
        mark("allowed")
        wait("dismissal", lambda: seen("still-active"))
        assert len(captures) == len(targets) == 1 and not captures[0].closed
        assert receiver._viewer is initial
        mark("retained")
        wait("park", lambda: receiver._desktop_reason() == "desktop_paused")
        mark("parked")
        wait("handoff", lambda: seen("replacement"))
        # Windows reuses one SharedInputArbiter. Verify the claim changed
        # and the old key was released once, not the number of factories.
        assert receiver._viewer is not None and receiver._viewer is not initial
        assert len(receiver._collaborators) == 1 and len(targets) == 1 and captures[0].closed
        assert [e["down"] for e in targets[0].events if e.get("code") == 0x12a] == [True, False]
        assert not receiver.pc_pairs.reviews()
        mark("received")
    assert [e["text"] for target in targets for e in target.events if e["type"] == "text"] == [
        "owner", "still-active", "replacement"]


@pytest.mark.skipif(os.environ.get("HANDY_PC_RC20_FIXTURE") != "1", reason="Requires desktop-release-v1")
def test_windows_handoff_mac(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from windows import pc_pairing
    from windows.pc_client import DesktopEnded, Peer, PeerError, SessionBusy
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testWindowsViewerHandsOffMacDesktop",
                                                  HANDY_HANDOFF_HOST=str(tmp_path)))

        def expect(name):
            wait(name, lambda: (tmp_path / name).is_file())

        expect("port")
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536

        def peer(index):
            return Peer(tmp_path / f"viewer-{index}", "127.0.0.1", port)

        for index in range(2):
            def approve(note, number=index):
                if note.startswith("请在对方电脑核对 "):
                    path = tmp_path / f"check-{number}"
                    scratch = path.with_suffix(".partial")
                    scratch.write_text(note.split("核对 ")[1][:14])
                    scratch.replace(path)

            client = peer(index)
            client.prepare(approve)
            assert not client.temporary

        # Only one active desktop. A rejected claimant never owns a worker.
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))

        def start(index):
            desk = Desktop(peer(index), ack_on_paint=True)
            stack.callback(desk.cancel)
            task = pool.submit(desk.run, configuration("office"))
            assert desk.presented(desk.frames.get(timeout=5)[0])
            assert desk.split_input and desk.pause_supported
            return desk, task

        def conflict(*, control):
            contender = peer(1)
            config = dict(configuration("office"), input=control)
            with pytest.raises(SessionBusy) as err:
                Desktop(contender).run(config)
            return err.value.desktop_offer(contender, config)

        owner, first = start(0)
        owner.send(dict(type="text", text="owner"))
        expect("ready")
        assert conflict(control=False) is None
        assert conflict(control=True) is not None
        assert not first.done()
        owner.send(dict(type="text", text="still-active"))
        expect("retained")
        owner.set_foreground(False)
        expect("parked")
        wait("pause receipt", lambda: owner.paused)
        offer = conflict(control=True)
        assert offer and not first.done()
        if NATIVE_END:
            from windows.pc_client import DesktopReplaced
            assert peer(1).desktop_status(offer.fingerprint) == "controlled"
            assert peer(1).desktop_owner(offer) and not first.done()
        peer(1).release_desktop(offer)
        with pytest.raises(DesktopReplaced if NATIVE_END else DesktopEnded):
            first.result(timeout=5)
        with pytest.raises(PeerError):
            peer(1).release_desktop(offer)
        replacement, last = start(1)
        replacement.send(dict(type="text", text="replacement"))
        expect("received")
        replacement.cancel()
        last.result(timeout=5)


def motion_phase(image, gesture):
    """An in-band five-bit stripe identifies changes after the real Windows decoder."""
    assert image.size == (1920, 1080)
    # Move only the counter to compare an update above the sidebar with
    # the identical scroll and a counter above the body of the document.
    marker_x = 512 if gesture == "wheelBody24" else 8
    shades = [sum(image.getpixel((marker_x + 16 + 32 * i, 24))[:3]) / 3 for i in range(5)]
    assert all(v < 80 or v > 175 for v in shades), "ambiguous phase marker"
    return sum(1 << i for i, v in enumerate(shades) if v > 175)


def sustained_response(viewer, gesture, start, before):
    # ACK every consumed image, including unchanged lossless repairs. Do not
    # equate sequential transport IDs with distinct source frames or panel Hz.
    changes, receipts = [], []
    trace = os.environ.get("HANDY_RELEASE_MOTION") == "1"
    first_decode = first_receiver = None
    phase = 0
    while phase != 24:
        remaining = start + 5 - time.perf_counter()
        assert remaining > 0, (gesture, changes)
        frame = viewer.frames.get(timeout=remaining)
        ready = time.perf_counter()
        value = motion_phase(frame[1], gesture)
        if value and (trace or first_decode is None):
            # RC 23 keeps arrival time and decode duration until the ACK.
            # Read only the synthetic frame's timing on the viewer's own clock.
            with viewer._lock:
                arrived, decode = viewer._pending[frame[0]]
            if first_decode is None:
                first_decode = round(decode * 1000, 2)
                first_receiver = round((ready - arrived) * 1000, 2)
            if trace:
                receipts.append((value, Receipt(frame[0], round(start * 1e9), round(arrived * 1e9),
                                                 round(ready * 1e9), round(decode * 1e9), None)))
        assert viewer.presented(frame[0])
        assert phase <= value <= 24, (gesture, changes, value)
        if value != phase:
            phase = value
            changes.append((value, round((ready - start) * 1000, 2)))
    assert len(changes) > 1, "got only the final image"
    after = viewer.traffic.snapshot()
    down = after["received_bytes"] - before["received_bytes"]
    media = after["media_bytes"] - before["media_bytes"]
    assert down >= media > 0
    times = [p[1] for p in changes]
    print(f"motion24 {gesture} changes={len(changes)} first_ms={times[0]} "
          f"max_gap_ms={max(round(b - a, 2) for a, b in zip(times, times[1:]))} "
          f"last_ms={times[-1]} receiver_ms={first_receiver} decode_ms={first_decode} "
          f"down_bytes={down} media_bytes={media} phases={changes}", flush=True)
    return receipts


def video_link(stack, monkeypatch, port, *, weak=False):
    """Run the RC 24 test link on the viewer side of both loopback sockets."""
    import socket
    from types import SimpleNamespace
    from tests.office_emulator_benchmark import SyntheticLink
    from windows import pc_client

    link = SyntheticLink(180, 1800) if weak else SyntheticLink(4, 10_000)
    # The Swift host is a different process. At the viewer end of the link
    # raw -> pair is downlink, so swap the two directional queues once.
    link.up, link.down = link.down, link.up

    class LocalEnd(socket.socket):
        def setsockopt(self, level, option, *args):
            # The link configures TCP_NODELAY on the real TCP endpoint. This
            # socketpair endpoint is local and has no TCP options.
            if level == socket.IPPROTO_TCP and option == socket.TCP_NODELAY:
                return
            return super().setsockopt(level, option, *args)

    def connect(target, timeout):
        assert target == ("127.0.0.1", port)
        raw = stack.enter_context(socket.create_connection(target, timeout=timeout))
        local = stack.enter_context(link.attach(raw))
        end = LocalEnd(fileno=local.detach())
        end.settimeout(timeout)
        return end

    transport = SimpleNamespace(**vars(socket))
    transport.create_connection = connect
    monkeypatch.setattr(pc_client, "socket", transport)
    return link.up


def video16_response(viewer, downlink, *, weak=False, drop=False):
    """Match RC 24's 16-second moving gradient, 71 inputs, and TLS byte window.

    Acknowledgement follows synchronous consumption, without a GUI or display
    scanout. Measure what arrived at the decoder and keep that distinction.
    """
    from math import ceil

    source = os.environ.get("HANDY_PC_SYNTHETIC_SURFACE")
    expected = {"opaque-900": (1600, 900), "opaque-720": (1280, 720)}.get(
        source, (1661 if source in ("odd-copy", "odd-pool") else 1920, 1080))
    probes = [((48 + n * 32) * expected[1] // 1080, 16 * expected[1] // 1080) for n in range(8)]

    def marker(image):
        assert image.size == expected
        return sum(1 << n for n, point in enumerate(probes) if image.getpixel(point)[0] > 127)

    def p95(values):
        return round(sorted(values)[ceil(.95 * len(values)) - 1], 2)

    warm = time.perf_counter() + 2.2
    while time.perf_counter() < warm:
        number, image, *_ = viewer.frames.get(timeout=3)
        assert marker(image) == 0 and viewer.presented(number)
    # Both processes are on this Mac. The PC viewer timestamps frames with
    # perf_counter; verify epoch compatibility with the Swift fixture.
    before = time.perf_counter_ns()
    assert before <= time.clock_gettime_ns(time.CLOCK_UPTIME_RAW) <= time.perf_counter_ns()
    sends, decoded, gaps, decode_ms, receipts = [], {}, [], [], {}
    observed = []
    timeline, changes = [], []
    limits = [(4, 1800), (10, 10_000)] if drop else []
    clocked = os.environ.get("HANDY_PC_VIDEO_CLOCK") == "1"
    previous = None
    start = time.perf_counter()
    end = start + 16
    # The 71st input is only about 240 ms from the boundary. Under a
    # 180 ms RTT, wait separately for its visual response. Never include
    # that drain in the 16 s throughput or delivered frame counts.
    drain = end + (2 if weak else 0)
    frames = 0
    while True:
        now = time.perf_counter()
        if now >= drain or (now >= end and 71 in decoded):
            break
        if limits and now >= start + limits[0][0]:
            # Change only future serialization. Do not flush either socket,
            # move the propagation deadline or recreate the decoder.
            with downlink.lock:
                downlink.kbps = limits.pop(0)[1]
                changes.append(time.perf_counter() - start)
            continue
        due = start + video_due(len(sends), clocked) if len(sends) < 71 else (end if now < end else drain)
        if now >= due:
            sends.append(now)
            viewer.send(dict(type="pointer_wheel", x=400, y=400, vertical=120, horizontal=0))
            continue
        try:
            wake = min(due, start + limits[0][0]) if limits else due
            frame = viewer.frames.get(timeout=wake - now)
        except Empty:
            continue
        ready = time.perf_counter()
        with viewer._lock:
            arrived, duration = viewer._pending[frame[0]]
            # RC 24 has only the broader decode interval.
            sample = getattr(viewer, "_video_samples", {}).get(frame[0])
            stages = (sample.decode_ns, sample.rgb_ns) if sample is not None else None
        value = marker(frame[1])
        assert viewer.presented(frame[0])
        if ready >= drain:
            break
        assert 0 <= value <= len(sends)
        if value and value not in decoded:
            decoded[value] = ready
            receipts[value] = Receipt(frame[0], round(sends[value - 1] * 1e9), round(arrived * 1e9),
                                      round(ready * 1e9), round(duration * 1e9), stages)
        if ready >= end:
            continue
        if previous is not None:
            gaps.append(1000 * (ready - previous))
        previous = ready
        frames += 1
        observed.append(frame[0])
        if drop:
            timeline.append(ready - start)
        decode_ms.append(duration * 1000)
    delays = [1000 * (seen - sends[n - 1]) for n, seen in decoded.items()]
    assert len(sends) == 71 and frames > 1 and delays and min(delays) >= 0
    from importlib import import_module
    measures = import_module("scripts.mobile-lab.measures")
    with downlink.lock:
        delivered = list(downlink.delivered)
    rate = downlink.kb_per_second(start, end)
    peak, session_peak = measures.video_peaks(delivered, start, end)
    assert rate > 0 and 0 < peak <= session_peak
    link = "rtt_ms=180 cap_mbps=1.8" if weak else "rtt_ms=4 cap_mbps=10"
    if drop:
        link = "rtt_ms=4 cap_mbps=10/1.8/10"
    p95_feedback = p95(delays) if len(delays) == 71 else "incomplete"
    print(f"video16 {link} ack={frames} decoder_hz={frames/16:.2f} "
          f"markers={len(delays)}/71 feedback_p95_ms={p95_feedback} decode_p95_ms={p95(decode_ms)} "
          f"gap_p95_ms={p95(gaps)} gap_max_ms={max(gaps):.2f} tls_down_kBps={rate} "
          f"tls_peak_kBps={peak:.3f} tls_session_peak_kBps={session_peak:.3f}", flush=True)
    if weak and 71 in decoded:
        print(f"video16 final_feedback_ms={1000*(decoded[71] - sends[-1]):.2f} "
              f"beyond_window_ms={1000*max(0, decoded[71] - end):.2f}", flush=True)
    if drop:
        print(recovery_report(timeline, changes), flush=True)
    return receipts, observed


def motion_cases():
    if os.environ.get("HANDY_PC_VIDEO16_FIXTURE") == "1":
        return ["video16"]
    if os.environ.get("HANDY_PC_MOTION_WEAK") == "1":
        return ["space24", "wheel24", "wheelBody24"]
    if os.environ.get("HANDY_PC_ONSET") == "1":
        paths = ["cold", "timer", "offer"] if os.environ.get("HANDY_RELEASE_MOTION") == "1" else ["timer", "offer"]
        # Rotate which path comes first. Each case starts its own isolated Mac receiver.
        return [f"{action}-{path}-{delay}" for action in ("wheel", "space")
                for i, delay in enumerate((4, 8, 12)) for path in paths[i:] + paths[:i]]
    return ["space", "wheel", "space24", "wheel24", "wheelBody24"]


@pytest.mark.skipif(os.environ.get("HANDY_PC_MOTION_FIXTURE") != "1", reason="Use the one-worker motion fixture")
@pytest.mark.parametrize("gesture", motion_cases())
def test_windows_motion_mac(tmp_path, monkeypatch, gesture):
    """Use the actual receiver and its split input path, never system events or a live display."""
    from concurrent.futures import ThreadPoolExecutor
    from windows import pc_pairing
    from windows.pc_client import Peer
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testWindowsViewerStartsMotionOnMac",
                                                  HANDY_MOTION_HOST=str(tmp_path), HANDY_MOTION_GESTURE=gesture))
        wait("listener", lambda: (tmp_path / "port").is_file())
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536
        peer = Peer(tmp_path / "viewer", "127.0.0.1", port)

        def approve(note):
            if note.startswith("请在对方电脑核对 "):
                partial = tmp_path / "partial"
                partial.write_text(note.split("核对 ")[1][:14])
                partial.replace(tmp_path / "check")

        peer.prepare(approve)
        assert not peer.temporary
        weak = os.environ.get("HANDY_PC_MOTION_WEAK") == "1"
        downlink = video_link(stack, monkeypatch, port, weak=weak) if gesture == "video16" or weak else None
        viewer = Desktop(peer, ack_on_paint=True)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        stack.callback(viewer.cancel)
        task = pool.submit(viewer.run, configuration("auto"))
        first = viewer.frames.get(timeout=5)
        assert viewer.presented(first[0]) and viewer.split_input and viewer.dict_tiles
        if gesture == "video16":
            import json
            drop = os.environ.get("HANDY_PC_BANDWIDTH_DROP") == "1"
            receipts, observed = video16_response(viewer, downlink, weak=weak, drop=drop)
            (tmp_path / "end").touch()
            viewer.cancel()
            task.result(timeout=5)
            path = tmp_path / "submitted.json"
            wait("source timings", path.is_file)
            submitted = json.loads(path.read_text())
            # Print the host side as well on failure. Do not silently censor
            # a slow input or pass partial data to the per-stage statistics.
            print(video_progress(submitted, observed, receipts), flush=True)
            assert set(receipts) == set(range(1, 72))
            clock = None
            encoder = None
            if os.environ.get("HANDY_PC_VIDEO_CLOCK") == "1":
                clock = SurfaceClock(json.loads((tmp_path / "offers.json").read_text()))
                snapshots = json.loads((tmp_path / "costs.json").read_text())
                mode = "timer" if os.environ.get("HANDY_PC_TIMER_ONLY") == "1" else "surface"
                if target := os.environ.get("HANDY_PC_SOURCE_AGE_MS"):
                    anchor = json.loads((tmp_path / "anchor.json").read_text())
                    initial = clock.warmup(submitted, anchor)
                    print(f"video16 target_ms={target} warm_age_ms={initial:.2f}", flush=True)
                print(f"video16 pacing={mode}", flush=True)
                # On a slow link the process counter snapshots may refer to
                # source ticks outside the fixed interval at the receiver.
                print(clock.report(submitted, observed, None if weak or drop else snapshots), flush=True)
                if source := os.environ.get("HANDY_PC_SYNTHETIC_SURFACE"):
                    paths = json.loads((tmp_path / "surfaces.json").read_text())
                    print(surface_report(source, paths, observed, weak=weak or drop), flush=True)
                    encoder = EncoderTrace(json.loads((tmp_path / "encoder.json").read_text()),
                                           json.loads((tmp_path / "processed.json").read_text()))
            rows = feedback_rows(submitted, receipts, clock=clock, encoder=encoder)
            print(summarize(rows), flush=True)
            print(scheduling_bounds(rows), flush=True)
            return
        sustained = gesture.endswith("24")
        onset = "-" in gesture
        # The full-size striped page crosses the 200 ms JPEG startup budget.
        # The original small canvas deliberately keeps its JPEG first image.
        assert viewer.codec == ("h264" if sustained else "jpeg")
        wait("initial ACK", lambda: (tmp_path / "acknowledged").is_file())
        if onset:
            # Keep the same idle interval in both variants. The first trip through
            # h264() may otherwise include a one-off PyAV load before codec timing.
            import sys
            settled = time.monotonic() + .400
            imported = "av" in sys.modules
            preload_ms = 0.0
            if not imported and os.environ.get("HANDY_PC_PRELOAD_AV") == "1":
                begin = time.monotonic()
                __import__("av")
                preload_ms = (time.monotonic() - begin) * 1000
            time.sleep(max(0, settled - time.monotonic()))
        if sustained:
            assert motion_phase(first[1], gesture) == 0
            # Allow the initial picture and static repairs to drain before input.
            until = time.monotonic() + 2.6
            while (remaining := until - time.monotonic()) > 0:
                try:
                    repair = viewer.frames.get(timeout=remaining)
                except Empty:
                    break
                assert motion_phase(repair[1], gesture) == 0 and viewer.presented(repair[0])
            before = viewer.traffic.snapshot()
            if os.environ.get("HANDY_RELEASE_MOTION") == "1":
                earlier = time.perf_counter_ns()
                assert earlier <= time.clock_gettime_ns(time.CLOCK_UPTIME_RAW) <= time.perf_counter_ns()
        if gesture.startswith("space"):
            start = time.perf_counter()
            for code, down in [(0x19d, True), (0x1cd, True), (0x1cd, False), (0x19d, False)]:
                viewer.send(dict(type="key", code=code, down=down))
        else:
            viewer.send(dict(type="pointer_wheel", x=22, y=13, vertical=120, horizontal=0))
            time.sleep(.04)
            start = time.perf_counter()
            viewer.send(dict(type="pointer_wheel", x=22, y=13, vertical=-120, horizontal=0))
        if sustained:
            receipts = sustained_response(viewer, gesture, start, before)
            if weak:
                assert downlink is not None and receipts
                print(f"weak24 {gesture} rtt_ms=180 cap_kbps=1800 final_phase={receipts[-1][0]}", flush=True)
                # A pair of ~390 KiB full refreshes takes seconds on this link.
                # Bound the bytes for this exact scene, not wall time on a busy test machine.
                total = viewer.traffic.snapshot()["media_bytes"] - before["media_bytes"]
                assert total < 225_000 and len({phase for phase, _ in receipts}) >= 3
        else:
            moved = viewer.frames.get(timeout=5)
            ready = time.perf_counter()
            if onset:
                with viewer._lock:
                    arrived, decode = viewer._pending[moved[0]]
                    sample = viewer._video_samples[moved[0]]
            assert viewer.presented(moved[0]) and moved[0] == first[0] + 1
            assert viewer.codec == "h264" and moved[1].size == first[1].size
            assert moved[1].tobytes() != first[1].tobytes()
        (tmp_path / "end").touch()
        viewer.cancel()
        task.result(timeout=5)
        if onset:
            import json
            path = tmp_path / "onset.json"
            wait("fresh surface", path.is_file)
            stale, offer, pickup = json.loads(path.read_text())
            index = None
            if os.environ.get("HANDY_RELEASE_MOTION") == "1":
                assert moved[1].size == (1920, 1080)
                index = json.loads((tmp_path / "index.json").read_text())
                assert type(index) is int and index in (0, 1)
                if "-cold-" in gesture:
                    assert index == 0
            # A different codec alone changes pixel bytes. Check the actual moved stripe.
            for image, bright, dark in ((first[1], 40, 56), (moved[1], 56, 40)):
                assert min(image.getpixel((bright, 45))[:3]) > 180
                assert min(image.getpixel((dark, 45))[:3]) < 160
            assert 0 < stale < offer <= pickup
            assert start <= stale / 1e9 <= pickup / 1e9 <= arrived <= ready
            assert 0 <= sample.decode_ns + sample.rgb_ns <= decode * 1e9
            print(f"onset {gesture} feedback_ms={(ready-start)*1000:.3f} "
                  f"producer_ms={(offer-stale)/1e6:.3f} pickup_ms={(pickup-offer)/1e6:.3f} "
                  f"pre_sample_ms={stale/1e6-start*1000:.3f} to_receiver_ms={arrived*1000-pickup/1e6:.3f} "
                  f"decode_ms={decode*1000:.3f} codec_ms={sample.decode_ns/1e6:.3f} "
                  f"rgb_ms={sample.rgb_ns/1e6:.3f} video_index={index} "
                  f"av_loaded={int(imported)} preload_ms={preload_ms:.3f}", flush=True)
        if sustained and os.environ.get("HANDY_RELEASE_MOTION") == "1":
            import json
            path = tmp_path / "submitted.json"
            wait("motion timings", path.is_file)
            samples = json.loads((tmp_path / "sampled.json").read_text())
            result = motion_trace(samples, json.loads(path.read_text()), receipts)
            print(f"trace24 {gesture} " + " ".join(f"{key}={value}" for key, value in result.items()), flush=True)


def test_swift_switches_windows(tmp_path):
    from windows.pc_pairing import Access

    with ExitStack() as stack:
        links = [stack.enter_context(endpoint(tmp_path / str(i))) for i in range(2)]
        (a, sources, targets, trace), (b, other, unused, readonly) = links
        wait = stack.enter_context(verified_child("WindowsDesktopTests.testSwiftViewerSwitchesWindowsHosts",
                                                  HANDY_TABS_VIEWER=str(tmp_path)))

        def approve(index):
            service, captures, inputs, _ = links[index]
            proof = tmp_path / str(index) / "synthetic-check"
            wait("approval", lambda: service.pc_pairs.reviews() and proof.exists())
            item, = service.pc_pairs.reviews()
            assert not captures and not inputs and not proof.is_symlink()
            assert item["address"] == "127.0.0.1" and item["check"] == proof.read_text()
            assert service.pc_pairs.decide(item["id"], True, access=Access(control=index == 0))
            proof.unlink()

        def emit(name):
            (tmp_path / name).touch(exist_ok=False)

        approve(0)
        wait("held inputs", lambda: targets and len(targets[0].events) >= 3)
        emit("held")
        wait("pause A", lambda: trace.replies == [True])
        assert len(sources) == 1 and sources[0].closed
        reads, total = sources[0].reads, trace.media
        emit("idle")
        approve(1)
        wait("pause B", lambda: readonly.replies == [True], timeout=25)
        assert len(sources) == 1 and sources[0].reads == reads and trace.media == total
        assert len(other) == 1 and other[0].closed
        saved = readonly.media
        assert trace.pongs["adaptive-v4"] and trace.pongs["input-v1"]
        emit("parked")
        wait("first resumed input", lambda: any(e.get("text") == "first" for e in targets[0].events))
        emit("returned")
        wait("closing B", lambda: not b._collaborators and b._viewer is None)
        assert not unused and len(other) == 1 and readonly.media == saved
        emit("closed")
        wait("input after closing B", lambda: any(e.get("text") == "last" for e in targets[0].events))
        emit("done")
        # The shared Windows input sink lives until the receiver stops. Only
        # the current owner's keys, capture, claim and TLS streams must close.
        wait("closing A", lambda: not a._collaborators and a._viewer is None and
             not a._split_sessions and sources[-1].closed)
        emit("released")
        assert not a.pc_pairs.reviews() and not b.pc_pairs.reviews()
        assert len(a.pc_pairs.devices()) == len(b.pc_pairs.devices()) == 1
        assert trace.auth == ["pair", "adaptive-v4", "input-v1"]
        assert readonly.auth == ["pair", "adaptive-v4"]
        assert readonly.requests == readonly.replies == [True]
        assert len(targets) == 1
        events = targets[0].events
        assert [e.get("text") for e in events if e["type"] == "text"] == ["first", "last"]
        for kind, field, value in [("key", "code", 0x19d), ("key", "code", 0x12a), ("button", "button", 1)]:
            assert [e["down"] for e in events if e["type"] == kind and e[field] == value] == [True, False]
        assert [e["type"] for e in events].count("key") == 4
        trace.check_return(3)
        elapsed = trace.intervals[0][0]
        assert elapsed > 15 and len(sources) == 4 and all(c.closed for c in sources)
        print(f"Swift viewer: pause {elapsed:.2f}s, 0 bytes, "
              f"pongs {trace.pongs['adaptive-v4']}/{trace.pongs['input-v1']}, "
              "three independent replacements including a switch during the input fence")


class MacStream:
    """Inspect decoded TLS packet boundaries, retaining only counts and per-pause order."""
    def __init__(self):
        self.lanes, self.receipts, self.media = [], [], []
        self.fences, self.replies, self.pongs = [], [], []
        self.paused = False
        self.delay_next_ack = False

    def record(self, codec, original, channel, take, *args, **kwargs):
        self.lanes.append(codec)

        def outgoing():
            commands = take()
            for value in commands:
                if value["type"] == "ack" and self.delay_next_ack:
                    # Delay the desktop socket only. A newly clicked button
                    # can reach the input socket before this frame's ACK.
                    self.delay_next_ack = False
                    time.sleep(.12)
                if value["type"] == "pong":
                    if "fence" in value:
                        assert codec == "input-v1" and self.paused
                        self.replies.append(value["fence"])
                    elif self.paused:
                        self.pongs.append(codec)
            return commands

        for kind, value in original(channel, outgoing, *args, **kwargs):
            if kind == b"J":
                if value["type"] == "display_paused":
                    self.paused = value["paused"]
                    self.delay_next_ack = not self.paused
                    self.receipts.append((self.paused, len(self.media), len(self.replies)))
                elif "fence" in value:
                    assert codec == "input-v1" and self.paused
                    self.fences.append(value["fence"])
            elif kind in (b"V", b"F", b"H"):
                assert not self.paused
                sequence = int.from_bytes(value[2:6], "big")
                independent = value[0] == 1 and (kind == b"V" or bool(value[1] & 1))
                self.media.append((sequence, independent))
            yield kind, value


def test_windows_switches_mac(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from windows import pc_pairing
    from windows.pc_client import Channel, Peer
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    traces = {}
    original = Channel.duplex

    def monitor(channel, take, *args, **kwargs):
        port = channel.sock.getpeername()[1]
        yield from traces[port].record(channel.codec, original, channel, take, *args, **kwargs)

    monkeypatch.setattr(Channel, "duplex", monitor)
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child("MacPairingTests.testWindowsViewerSwitchesMacHosts",
                                                  HANDY_TABS_HOST=str(tmp_path)))

        def expect(name):
            wait(name, lambda: (tmp_path / name).is_file())

        def desktop(index):
            def approve(note):
                if note.startswith("请在对方电脑核对 "):
                    (tmp_path / f"check-{index}").write_text(note.split("核对 ")[1][:14])

            expect(f"port-{index}")
            port = int((tmp_path / f"port-{index}").read_text())
            assert 0 < port < 65536 and port not in traces
            traces[port] = MacStream()
            peer = Peer(tmp_path / f"viewer-{index}", "127.0.0.1", port)
            peer.prepare(approve)
            assert not peer.temporary
            return Desktop(peer, ack_on_paint=True), traces[port]

        (a, main), (b, other) = desktop(0), desktop(1)
        # Two connections in this single case, with at most one screen sampling.
        clients = stack.enter_context(ThreadPoolExecutor(max_workers=2))
        stack.callback(a.peer.cancel)
        stack.callback(b.peer.cancel)
        one = clients.submit(a.run, configuration("office"))
        assert a.presented(a.frames.get(timeout=5)[0])
        assert a.pause_supported and a.split_input
        a.send(dict(type="key", code=0x19d, down=True))
        a.send(dict(type="button", button=1, down=True))
        expect("held")
        a.set_foreground(False)
        wait("paused A", lambda: a.paused)
        start = time.monotonic()
        baseline = len(main.media)
        total = a.metrics()["media_bytes"]
        two = clients.submit(b.run, dict(configuration("office"), input=False))
        assert b.presented(b.frames.get(timeout=5)[0])
        assert b.pause_supported and not b.split_input and not b.receiver.supports("input")
        b.send(dict(type="text", text="read-only"))
        a.send(dict(type="text", text="background"))
        while time.monotonic() - start < 16:
            for task in (one, two):
                if task.done():
                    task.result()
                    pytest.fail("Ended before tab return")
            # Paint foreground updates as well as the first frame. Never
            # acknowledge a picture that belongs to a background desktop.
            try:
                picture = b.frames.get(timeout=.1)
            except Empty:
                continue
            assert b.presented(picture[0])
        elapsed = time.monotonic() - start
        assert a.frames.empty() and len(main.media) == baseline and a.metrics()["media_bytes"] == total
        primary, side = (main.pongs.count(lane) for lane in ("adaptive-v4", "input-v1"))
        assert primary and side
        b.set_foreground(False)
        wait("paused B", lambda: b.paused)
        expect("idle")
        saved = len(other.media)
        a.set_foreground(True)
        fresh = a.frames.get(timeout=5)[0]
        assert a.waiting_for_frame and not a.send_actions([dict(type="text", text="too early")])
        assert a.presented(fresh) and not a.waiting_for_fence
        # The first input action is allowed immediately after presenting the replacement.
        for down in (True, False):
            a.send(dict(type="pointer_button", x=12, y=14, button=1, down=down))
        a.send(dict(type="text", text="first"))
        expect("returned")
        for _ in range(6):
            a.set_foreground(False)
            a.set_foreground(True)
        assert a.presented(a.frames.get(timeout=5)[0])
        assert not one.done() and not two.done() and not a.waiting_for_frame
        assert len(other.media) == saved and other.receipts == [(True, saved, 0)]
        b.peer.cancel()
        wait("closing B", two.done)
        expect("closed")
        assert not one.done()
        a.send(dict(type="text", text="last"))
        a.send(dict(type="key", code=0x12a, down=True))
        expect("finish")
        a.peer.cancel()
        wait("closing A", one.done)
        expect("done")
        assert sorted(main.lanes) == ["adaptive-v4", "input-v1"] and other.lanes == ["adaptive-v4"]
        assert len(main.fences) == 2 and main.fences == main.replies
        assert [entry[0] for entry in main.receipts] == [True, False, True, False]
        assert main.media[baseline][0] == fresh
        for index in range(2):
            (_, count, before), (_, resumed, after) = main.receipts[index*2:index*2+2]
            assert count == resumed and (before, after) == (index, index + 1)
            assert main.media[count] == ((main.media[count-1][0]+1) & 0xffffffff, True)
        print(f"Windows viewer: pause {elapsed:.2f}s, 0 bytes, pongs {primary}/{side}, "
              "two independent replacements and matching pre-resume input replies")


@pytest.mark.skipif(os.environ.get("HANDY_PC_CARET_FIXTURE") != "1", reason="Requires Windows RC 17 or newer")
@pytest.mark.parametrize("split,mode", [(True, "control"), (False, "control"), (True, "view"),
                                        (True, "legacy"), (True, "locked"), (True, "denied")])
def test_windows_caret(tmp_path, monkeypatch, split, mode):
    """The Windows receiver consumes positions from the real Swift display channel."""
    from concurrent.futures import ThreadPoolExecutor
    from windows import pc_pairing, device_profiles
    from windows.pc_client import Peer
    from windows.pc_desktop import Desktop, configuration
    from windows.pc_ime import CaretAnchor

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    monkeypatch.setattr(device_profiles, "local_kind", lambda: "pc")
    monkeypatch.setattr(device_profiles, "warm_up", lambda: None)
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child(
            "MacPairingTests.testWindowsViewerReadsCaretOnlyOnApprovedForegroundDesktop",
            HANDY_CARET_HOST=str(tmp_path), HANDY_CARET_MODE=mode))

        def expect(name):
            wait(name, lambda: (tmp_path / name).is_file())

        def approve(note):
            if note.startswith("请在对方电脑核对 "):
                (tmp_path / "check").write_text(note.split("核对 ")[1][:14])

        expect("port")
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536
        peer = Peer(tmp_path / "viewer", "127.0.0.1", port)
        peer.prepare(approve)
        expect("ready")
        desk = Desktop(peer, ack_on_paint=True, split=split, device_hints=mode != "legacy")
        statuses, painted = [], set()
        record = desk.record_status

        def status(value):
            if "caret" in value:
                statuses.append(value)
            record(value)

        desk.record_status = status
        send, held = desk.send, []

        def delay_first_ack(value):
            if split and mode == "control" and value.get("type") == "ack" and not held:
                held.append(value)
            else:
                send(value)

        desk.send = delay_first_ack
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        stack.callback(getattr(desk, "cancel", peer.cancel))
        config = configuration("office")
        if mode == "view":
            config["input"] = False
        worker = pool.submit(desk.run, config)

        def paint(width=128, until=None):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                if worker.done():
                    worker.result()
                    pytest.fail("Unexpected desktop close")
                try:
                    seq, image, _ = desk.frames.get(timeout=.04)
                    if desk.presented(seq) and image.width == width:
                        painted.add(seq)
                        if until is None:
                            return seq
                except Empty:
                    pass
                if until is not None and until():
                    return
            pytest.fail(f"Missing {width}px paint or IME position after {len(painted)} paints and {len(statuses)} reports")

        first = paint(960 if mode == "locked" else 128)
        assert not statuses
        assert desk.receiver.supports("ime-caret-v1") == (mode == "control")
        if os.environ.get("HANDY_PC_RC19_FIXTURE") == "1" and mode in ("view", "control"):
            assert desk.receiver.supports("keyboard-104-v1") == (mode == "control")
            if mode == "view":
                assert not desk.receiver.supports("input") and not desk.split_input
        if mode == "control":
            assert desk.split_input == split
            anchor = CaretAnchor((3, 3), (128, 64), sequence=first)
            for action, expected, point in [("one", 1, (25, 15)), ("same", 1, None),
                                            ("secure", 1, None), ("line", 2, (6, 35))]:
                desk.send(dict(type="text", text=action))
                if split and action == "one":
                    expect("input")
                    assert len(held) == 1
                    send(held[0])
                if point is None:
                    end = time.monotonic() + .32
                    paint(until=lambda: time.monotonic() >= end)
                else:
                    paint(until=lambda: len(statuses) >= expected and desk.ime_hint is not None)
                    assert anchor.feedback(desk.ime_hint, max(painted), (128, 64))
                    assert anchor.point == point and anchor.height == 14
                assert len(statuses) == expected
            desk.set_foreground(False)
            wait("pause", lambda: desk.paused)
            assert desk.ime_hint is None
            desk.set_foreground(True)
            paint()
            wait("resumed", lambda: not desk.waiting_for_frame)
            desk.send(dict(type="text", text="line"))
            paint(until=lambda: len(statuses) >= 3)
            assert statuses[-1]["caret"] == [6, 28, 14]
            (tmp_path / "protect").touch()
            paint(960)
            assert desk.ime_hint is None
            desk.send(dict(type="text", text="never-deliver"))
            end = time.monotonic() + .25
            paint(960, until=lambda: time.monotonic() >= end)
            assert len(statuses) == 3
            for report in statuses:
                assert set(report) == {"type", "role", "width", "height", "sequence", "caret",
                                       "strategy", "rate_kbps", "encode_ms"}
                assert report["sequence"] in painted
            (tmp_path / "covered").touch()
        else:
            if mode != "view":
                desk.send(dict(type="text", text="ignored"))
            end = time.monotonic() + .3
            paint(until=lambda: time.monotonic() >= end)
            assert not statuses and desk.ime_hint is None
        (tmp_path / "finish").touch()
        expect("done")


def test_windows_locked_mac(tmp_path, monkeypatch):
    """A signed Windows desktop can start before, and survive, real protocol transitions."""
    from concurrent.futures import ThreadPoolExecutor
    from windows import pc_pairing
    from windows.pc_client import Peer
    from windows.pc_desktop import Desktop, configuration

    monkeypatch.setattr(pc_pairing.socket, "gethostname", lambda: "Handy Loopback")
    with ExitStack() as stack:
        wait = stack.enter_context(verified_child(
            "MacPairingTests.testWindowsViewerEntersProtectedMacAndRecoversWithoutPairingAgain",
            HANDY_LOCK_HOST=str(tmp_path)))

        def expect(name):
            wait(name, lambda: (tmp_path / name).is_file())

        def approve(note):
            if note.startswith("请在对方电脑核对 "):
                (tmp_path / "check").write_text(note.split("核对 ")[1][:14])

        expect("port")
        port = int((tmp_path / "port").read_text())
        assert 0 < port < 65536
        peer = Peer(tmp_path / "viewer", "127.0.0.1", port)
        peer.prepare(approve)
        expect("locked")
        desk = Desktop(peer, ack_on_paint=True)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        stop = getattr(desk, "cancel", peer.cancel)
        stack.callback(stop)
        worker = pool.submit(desk.run, configuration("office"))

        def paint(width):
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if worker.done():
                    worker.result()
                    pytest.fail("Unexpected close during console change")
                try:
                    seq, image, _ = desk.frames.get(timeout=.2)
                except Empty:
                    continue
                if desk.presented(seq) and image.width == width:
                    return
            pytest.fail(f"Missing synthetic desktop width {width}")

        for index in range(2):
            paint(960)
            assert desk.split_input and not peer.cancelled.is_set()
            # A protected surface from macOS is still part of its existing
            # desktop. Never confuse it with the Windows boot login receiver.
            receiver = getattr(desk, "receiver", None)
            if hasattr(receiver, "login"):
                assert receiver.platform == "macos" and not receiver.login
                assert not receiver.supports("restart-v1")
            if index:
                (tmp_path / "relocked").touch()
            # Only the protected bitmap is visible. A premature command must
            # never reach the host or be deferred into the next canvas.
            desk.send(dict(type="text", text="blocked"))
            if not index:
                start = time.monotonic()
                while time.monotonic() - start < 16:
                    if worker.done():
                        worker.result()
                        pytest.fail("Closed during protected wait")
                    try:
                        seq, frame, _ = desk.frames.get(timeout=.15)
                    except Empty:
                        continue
                    assert frame.width == 960 and desk.presented(seq)
            (tmp_path / f"resume-{index}").touch()
            paint(128)
            expect(f"restored-{index}")
            desk.send(dict(type="text", text="new"))
        expect("done")
        stop()
        wait("closing after unlock", worker.done)
        if hasattr(desk, "cancel"):
            worker.result()
        print("Windows viewer: one signed desktop, protected connect for 16s, two unlocks, no stale input")
