"""Isolate sender cadence with a local decoder. One synthetic run, no display."""
import argparse
import asyncio
import fcntl
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir
from measures import headless_window
from run import load, rendezvous


async def finish(process):
    try:
        return await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise


async def measure(root, work, scene):
    nonce = str(uuid4())
    binary = 'host60' if scene == 'trial60' else 'host'
    host = await asyncio.create_subprocess_exec(root/binary, work, scene, nonce)
    client = None
    try:
        info = await rendezvous(host, work)
        async with Bridge(info['port'], 4, 10000) as link:
            env = {'PATH': os.environ['PATH'], 'LAB_CLOCK_DIR': str(work), 'LAB_NONCE': nonce,
                   'LAB_LEAF': info['leaf'], 'LAB_PORT': str(link.local)}
            client = await asyncio.create_subprocess_exec(root/'clock-sink', env=env)
            if await asyncio.wait_for(client.wait(), timeout=51) or link.count != 3 or link.failed:
                raise RuntimeError('clock control is incomplete')
    finally:
        (work/'end').touch()
        if client and client.returncode is None:
            client.kill()
            await client.wait()
        await finish(host)
    if host.returncode:
        raise RuntimeError('synthetic clock host failed')
    row = headless_window(scene, load(work/'host.json'), load(work/'sink.json'))
    row.update(measurement='mac-headless', ms_rtt=link.rtt, kbps_down=link.kbps, kbps_media=4096)
    return row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('scene', choices=('coding', 'source60', 'trial60'))
    args = parser.parse_args()
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        folder = check_output_dir(args.path)
        if (folder/'device').exists():
            raise ValueError('Finish the simulator run first')
        with tempfile.TemporaryDirectory(dir=folder, prefix='clock-') as directory:
            result = asyncio.run(measure(folder, Path(directory), args.scene))
        line = json.dumps(result)
        with (folder/'clock.jsonl').open('a') as f:
            print(line, file=f)
        print(line)
