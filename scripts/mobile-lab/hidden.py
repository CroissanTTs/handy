"""End-to-end functional checks on a hidden Catalyst surface. No timing claims."""
import asyncio
import fcntl
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir, mac
from run import collect, load, rendezvous


SIZES = {'phone': [[402, 778], [750, 382]], 'pad': [[834, 1153], [1210, 777]]}


def check_evidence(shape, host, client, transports, platform='macos'):
    # Pair once, then a display/input pair for each of three sessions.
    counts = dict(reviews=1, pairs=1, streams=3, texts=3, clicks=3, incorrect=0)
    if platform == 'macos':
        count = host.get('pauses')
        if (type(count) is not int or count < 1 or host.get('resumes') != count
                or host.get('paused_samples') != 0 or client.get('displayPause') is not True):
            raise ValueError('missing pause or capture continued while parked')
    if (shape not in SIZES or transports != 7 or not host.get('ack')
            or any(host.get(k) != v for k, v in counts.items())
            or platform not in ('macos', 'windows') or client.get('platform') != platform
            or client.get('runtime') != 'hidden-catalyst' or client.get('case') != shape
            or client.get('sizes') != SIZES[shape]
            or any(client.get(k) is not True for k in ('split', 'pinned', 'resumed', 'background'))
            or client.get('colors') != [2, 0, 0, 0, 1, 1, 0]):
        raise ValueError('incomplete synthetic pairing, recovery, input or color evidence')


async def finish(process):
    if process is None or process.returncode is not None:
        return
    try:
        await asyncio.wait_for(process.wait(), timeout=4)
    except TimeoutError:
        if process.returncode is None:
            process.kill()
        await process.wait()


async def measure(folder, binary, case, shape, rtt, kbps, *, paste=False):
    nonce = str(uuid4())
    client = None
    host = await asyncio.create_subprocess_exec(folder/'host', case, 'link', nonce, *(['--paste'] if paste else []))
    try:
        listener = await rendezvous(host, case)
        async with Bridge(listener['port'], rtt, kbps) as bridge:
            env = dict(os.environ, LAB_NONCE=nonce, LAB_LEAF=listener['leaf'], LAB_PORT=str(bridge.local),
                       LAB_CASE=shape, LAB_RUN=str(case), LAB_WINDOWS='0', LAB_PASTE=str(int(paste)))
            client = await asyncio.create_subprocess_exec(binary, env=env)
            # The same nonce proof and the same two-stream interruption as the simulator.
            pending = asyncio.create_task(collect(host, case, case/nonce, bridge, 'link', paste=paste))
            try:
                if await asyncio.wait_for(client.wait(), timeout=55):
                    raise RuntimeError('hidden client stopped')
                payload = await pending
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
        if (bridge.count != 6 + mirrored or payload != {'confirmed': 2, 'rejected': 1, 'resumed': True} or not host.get('ack')
                or any(host.get(key) != value for key, value in expected.items())):
            raise ValueError('Unexpected mobile Paste sequence or extra Mac input')
        print(f'Hidden {shape} / Mac: resumed, {mirrored} automatic writes, 2 confirmed pastes, 1 rejected, exactly 2 Command+V chords', flush=True)
        return
    check_evidence(shape, host, payload, bridge.count)
    print(f'Hidden Catalyst {shape} layout {rtt} ms / {kbps} kbps passed, '
          f'one approval, three sessions, three clicks, three texts, no extra input, '
          f'{host["pauses"]} display pauses, zero samples while paused', flush=True)


def run_suite(binary, *, paste_only=False):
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
            for rtt, kbps in ([(4, 10000)] if paste_only else [(4, 10000), (180, 1600)]):
                for shape in SIZES:
                    with tempfile.TemporaryDirectory(dir=folder, prefix='case-') as case:
                        asyncio.run(measure(folder, binary, Path(case), shape, rtt, kbps, paste=paste_only))
