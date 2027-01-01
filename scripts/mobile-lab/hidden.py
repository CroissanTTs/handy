"""End-to-end functional checks on a hidden Catalyst surface. Paste timings exclude system clipboard and UI latency."""
import asyncio
import fcntl
import os
from pathlib import Path
import signal
import tempfile
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir, mac
from run import collect, load, rendezvous


SIZES = {'phone': [[402, 778], [750, 382]], 'pad': [[834, 1153], [1210, 777]]}
RETURNS = ('approval', 'opening', 'overlay', 'foreground', 'tab')


def return_times(client, *, suspended=0):
    def valid(n):
        return type(n) is int and 0 <= n <= 21_000_000

    samples, focus = client.get('returnUS'), client.get('focusUS')
    keys = RETURNS + (('suspended',) if suspended else ())
    if not valid(focus) or type(samples) is not dict or set(samples) != set(keys):
        raise ValueError('missing desktop return samples')
    rows = []
    for key in keys:
        row = samples[key]
        if (type(row) is not list or len(row) != 3 or not all(map(valid, row))
                or row[2] < max(row[:2])):
            raise ValueError('invalid desktop return ordering')
        if key == 'overlay' and row[1] != 0:
            raise ValueError('notification return waited for another picture')
        rows.append(key + '=' + '/'.join(f'{n / 1000:.2f}' for n in row))
    return f'Return ms (synchronous/frame/input) focus={focus / 1000:.2f} ' + ' '.join(rows)


def check_evidence(shape, host, client, transports, platform='macos', *, suspended=0):
    if suspended not in (0, 5, 17) or (suspended and platform != 'macos'):
        raise ValueError('unsupported suspension case')
    timings = return_times(client, suspended=suspended)
    # Pair once. Only the expired session needs another display/input pair.
    expired = int(suspended == 17)
    counts = dict(reviews=1, pairs=1, streams=3+expired, texts=3, clicks=3, incorrect=0)
    if platform == 'macos':
        count = host.get('pauses')
        # Background and tab switch each pause once. Opening can negotiate
        # before activation. Reading notifications must not add a pause.
        expected = (3, 4) if suspended else (2, 3)
        if (type(count) is not int or count not in expected or host.get('resumes') != count-expired
                or host.get('paused_samples') != 0 or client.get('displayPause') is not True):
            raise ValueError('missing pause or capture continued while parked')
    if (shape not in SIZES or transports != 1+2*counts['streams'] or not host.get('ack')
            or any(host.get(k) != v for k, v in counts.items())
            or platform not in ('macos', 'windows') or client.get('platform') != platform
            or client.get('runtime') != 'hidden-catalyst' or client.get('case') != shape
            or client.get('sizes') != SIZES[shape]
            or any(client.get(k) is not True for k in ('split', 'pinned', 'resumed', 'background'))
            or client.get('colors') != [2, 0, 0, 0, 1, 1, 0]):
        raise ValueError('incomplete synthetic pairing, recovery, input or color evidence')
    return timings


async def finish(process):
    if process is None or process.returncode is not None:
        return
    try:
        await asyncio.wait_for(process.wait(), timeout=4)
    except TimeoutError:
        if process.returncode is None:
            process.kill()
        await process.wait()


async def suspend_client(client, marker, seconds):
    """Freeze our own disposable child only. Keep its host and loopback bridge running."""
    if client.returncode is not None or seconds not in (5, 17):
        raise RuntimeError('missing private test client or invalid suspension')
    client.send_signal(signal.SIGSTOP)
    try:
        await asyncio.sleep(seconds)
    finally:
        if client.returncode is None:
            client.send_signal(signal.SIGCONT)
    marker.touch()


async def measure(folder, binary, case, shape, rtt, kbps, *, paste=False, bound=False, sentence=False,
                  join=False, suspended=0):
    nonce = str(uuid4())
    client = None
    lab = dict(os.environ, LAB_PASTE_BOUND=str(int(bound)), LAB_PASTE_JOIN=str(int(join)),
               LAB_PASTE_TEXT='sentence' if sentence else 'long')
    host = await asyncio.create_subprocess_exec(folder/'host', case, 'link', nonce,
                                                *(['--paste'] if paste else []), env=lab)
    try:
        listener = await rendezvous(host, case)
        async with Bridge(listener['port'], rtt, kbps, suspension=suspended == 17) as bridge:
            env = dict(lab, LAB_NONCE=nonce, LAB_LEAF=listener['leaf'], LAB_PORT=str(bridge.local),
                       LAB_PARK_TEST=str(int(bool(suspended))),
                       LAB_CASE=shape, LAB_RUN=str(case), LAB_WINDOWS='0', LAB_PASTE=str(int(paste)))
            client = await asyncio.create_subprocess_exec(binary, env=env)

            async def park():
                if len(bridge.writers) != 4:
                    raise RuntimeError('expected a live desktop and input stream before suspension')
                await suspend_client(client, case/nonce/'continued', suspended)

            # The same nonce proof and the same two-stream interruption as the simulator.
            pending = asyncio.create_task(collect(host, case, case/nonce, bridge, 'link', paste=paste,
                                                   switch_app=park if suspended else None))
            try:
                async def wait_for_client():
                    if await client.wait():
                        raise RuntimeError('hidden client stopped')

                _, payload = await asyncio.wait_for(asyncio.gather(wait_for_client(), pending), timeout=55)
            finally:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
    finally:
        (case/'end').touch()
        await finish(client)
        await finish(host)
    if host.returncode or bridge.failed or not bridge.up.delivered or not bridge.down.delivered:
        raise RuntimeError('incomplete loopback transport')
    host = load(case/'host.json')
    if paste:
        mirrored = int(shape == 'pad')
        expected = dict(pairs=1, reviews=1, streams=1, clicks=0, texts=0, incorrect=0, writes=3, keys=8, mirrored=mirrored,
                        pauses=1, resumes=1, paused_samples=0)
        # One pair and the display/input sockets. Only large texts add
        # another socket once the bound clipboard capability is available.
        expected_links = (3 if sentence else 4) if bound else 6 + (0 if sentence else mirrored)
        if sentence:
            timing = load(case/nonce/'paste-time.json')['command_to_release_ms']
            print(f'Paste trace {shape} rtt={rtt}ms bound={bound} joined={join} links={bridge.count} '
                  f'command_to_release_ms={timing:.2f}', flush=True)
        if (bridge.count != expected_links or payload != {'confirmed': 2, 'rejected': 1, 'resumed': True} or not host.get('ack')
                or any(host.get(key) != value for key, value in expected.items())):
            different = [key for key, value in expected.items() if host.get(key) != value]
            raise ValueError(f'Unexpected Paste sequence, {bridge.count}/{expected_links} transports, '
                             f'changed counters {different}')
        print(f'Hidden {shape} / Mac: resumed, {mirrored} automatic writes, joined={join}, 2 confirmed pastes, 1 rejected, exactly 2 Command+V chords', flush=True)
        return
    print(check_evidence(shape, host, payload, bridge.count, suspended=suspended), flush=True)
    print('Full preview packet sizes (bytes)', [size for _, size, kind in host['packets'] if kind == 'V'], flush=True)
    print(f'Hidden Catalyst {shape} layout {rtt} ms / {kbps} kbps passed, '
          f'one approval, {host["streams"]} sessions, three clicks, three texts, no extra input, '
          f'{host["pauses"]} display pauses, zero samples while paused', flush=True)


def cases(paste_only):
    repeats = int(os.environ.get("HANDY_PASTE_SAMPLES", "1")) if paste_only else 1
    if not 1 <= repeats <= 5:
        raise ValueError("choose one to five sequential samples")
    for rtt, kbps in [(4, 10000), (180, 1600)]:
        if not paste_only:
            for shape in SIZES:
                yield rtt, kbps, shape, False, False, False
            continue
        if rtt == 4:
            for shape in SIZES:
                for bound in [False, True]:
                    yield rtt, kbps, shape, bound, False, False
        # Overlap the explicit shortcut and automatic write only when the
        # simulated delay is long enough to observe the in-flight write.
        for join in ([False] if rtt == 4 else [False, True]):
            for sample in range(repeats):
                for bound in ([True, False] if sample % 2 else [False, True]):
                    yield rtt, kbps, 'pad', bound, True, join


def run_suite(binary, *, paste_only=False, suspend_only=False):
    from field_source import native_assets
    tmp = ROOT/'.tmp'
    tmp.mkdir(exist_ok=True)
    if tmp.resolve() != tmp:
        raise ValueError('private lab directory must be local')
    with (tmp/'mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=tmp, prefix='mobile-lab-') as directory:
            folder = check_output_dir(directory)
            native_assets(folder)
            mac(folder)
            if suspend_only:
                for shape, seconds in [('phone', 5), ('pad', 17)]:
                    with tempfile.TemporaryDirectory(dir=folder, prefix='case-') as case:
                        asyncio.run(measure(folder, binary, Path(case), shape, 4, 10000, suspended=seconds))
                return
            for rtt, kbps, shape, bound, sentence, join in cases(paste_only):
                with tempfile.TemporaryDirectory(dir=folder, prefix='case-') as case:
                    asyncio.run(measure(folder, binary, Path(case), shape, rtt, kbps,
                                        paste=paste_only, bound=bound, sentence=sentence, join=join))
