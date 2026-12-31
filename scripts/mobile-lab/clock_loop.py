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
from measures import (MOTION, SMOOTH, controller_limit, controller_window, headless_window, keyboard_samples,
                      keyboard_windows, motion_window, pointer_window, region_window)
from run import collect, load, rendezvous


async def finish(process):
    try:
        return await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise


CAPTURES = ('1280x720', '1366x768', '1512x982', '1663x1080', '1920x1080')


def verify_capture(host, client, capture, policy):
    if capture is None:
        if 'capture' in host or 'capture' in client or policy != 'native':
            raise ValueError('Unexpected synthetic capture')
        return None
    w, h = map(int, capture.split('x'))
    actual = host.get('capture')
    if (not isinstance(actual, dict) or actual.get('policy') != policy
            or actual.get('width') != w or actual.get('height') != h
            or type(actual.get('pitch')) is not int or not (w * 4 <= actual['pitch'] <= 4096 * 4)
            or actual['pitch'] % 4 or client.get('capture') != [w, h]):
        raise ValueError('Sender and controller did not agree on the capture comparison')
    return actual


def mobile_video_receipt(layout, data):
    expected = {'phone': [750, 382], 'pad': [1210, 777]}.get(layout)
    if (not expected or data.get('hidden_mobile') != layout or data.get('viewport_pt') != expected
            or type(data.get('refresh_limit')) is not int or data['refresh_limit'] != 0
            or data.get('fallback') is not False):
        raise ValueError('Invalid hidden controller layout or stream')
    return expected


async def measure(root, work, scene, regions='off', view=False, drop_one=False, refresh=None,
                  eager=False, copy_video=False, *, capture=None, composite=False, ordinary_tiles=False,
                  fresh_offset=False, in_place=False, click_echo=False, hidden_mobile=None, cycle_keyboard=False):
    limit = controller_limit(scene, refresh, drop_one, eager=eager)
    if cycle_keyboard and not hidden_mobile:
        raise ValueError('Keyboard transitions require a hidden mobile client')
    if hidden_mobile is not None and (hidden_mobile not in ('phone', 'pad') or not click_echo or limit != 0):
        raise ValueError('The hidden mobile layout requires automatic refresh and click echo')
    if click_echo and (scene != 'full60' or limit is None or drop_one or eager or copy_video or capture):
        raise ValueError('Click echo requires unmodified full60 with a controller refresh preference')
    if sum((composite, ordinary_tiles, fresh_offset, in_place)) > 1:
        raise ValueError('Change one capture variable at a time')
    policy = 'composite' if composite else 'ordinary' if ordinary_tiles else 'fresh' if fresh_offset else 'native'
    if capture is not None or policy != 'native' or in_place:
        if (capture not in CAPTURES or scene not in MOTION or refresh != '60'
                or copy_video or drop_one or eager or ((ordinary_tiles or fresh_offset or in_place) and scene != 'scroll60')):
            raise ValueError('Choose one capture variable and a 60 fps controller for the synthetic motion scene')
    if copy_video and (scene not in MOTION or refresh not in ('auto', '60') or drop_one or eager):
        raise ValueError('Copy comparison requires a continuous smooth sender and uncapped controller')
    if drop_one and scene != 'full60':
        raise ValueError('A single encoder skip requires full60')
    nonce = str(uuid4())
    window = scene in ('window', 'weak')
    if not window and (regions != 'off' or view):
        raise ValueError('Regional trials require the window or weak scene')
    pointer = scene == 'pointer60'
    binary = 'host60' if scene in SMOOTH or pointer else 'host'
    if regions in ('host', 'both'):
        binary = 'host-regions'
    sink = 'clock-sink-regions' if regions in ('sink', 'both') else 'clock-sink'
    if hidden_mobile:
        sink = 'HandyLayoutCheck.app/Contents/MacOS/HandyLayoutCheck'
        binary_path = root/sink
        if (binary_path.resolve() != binary_path or not binary_path.is_file()
                or binary_path.stat().st_uid != os.getuid() or (root/'device').exists()):
            raise ValueError('Build the hidden Catalyst client in an idle lab')
    flags = ['--drop-one'] if drop_one else (['--copy-video'] if copy_video else [])
    if click_echo:
        flags = ['--click-echo']
    if capture:
        flags = ['--capture', *capture.split('x'), policy]
    host = await asyncio.create_subprocess_exec(root/binary, work, scene, nonce, *flags)
    client = None
    try:
        info = await rendezvous(host, work)
        limits = (180, 1600) if scene == 'weak' else (4, 10000)
        async with Bridge(info['port'], *limits) as link:
            env = {'PATH': os.environ['PATH'], 'LAB_CLOCK_DIR': str(work), 'LAB_NONCE': nonce,
                   'LAB_LEAF': info['leaf'], 'LAB_PORT': str(link.local)}
            if limit is not None:
                env['LAB_REFRESH_LIMIT'] = str(limit)
                if click_echo:
                    env['LAB_CLICK_ECHO'] = '1'
                if capture:
                    env['LAB_CAPTURE'] = capture
                    if in_place:
                        env['LAB_IN_PLACE'] = '1'
                if eager:
                    env['LAB_EAGER_RGB'] = '1'
            if pointer:
                env['LAB_POINTER'] = '1'
            if window:
                env.update(LAB_WINDOW=scene, LAB_VIEW='1' if view else '0')
            if hidden_mobile:
                env.update(LAB_CASE=hidden_mobile, LAB_RUN=str(work), LAB_WINDOWS='0',
                           LAB_CYCLE_KEYBOARD=str(int(cycle_keyboard)))
            client = await asyncio.create_subprocess_exec(root/sink, env=env)
            if hidden_mobile:
                # Relay only the one-time proof between the two private test processes.
                pending = asyncio.create_task(collect(host, work, work/nonce, link, scene))
                try:
                    status = await asyncio.wait_for(client.wait(), timeout=40)
                    if not status:
                        client_data = await asyncio.wait_for(pending, timeout=2)
                finally:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
            else:
                status = await asyncio.wait_for(client.wait(), timeout=65)
            if status or link.count != (2 if view else 3) or link.failed:
                raise RuntimeError('clock control is incomplete')
    finally:
        (work/'end').touch()
        if client and client.returncode is None:
            client.kill()
            await client.wait()
        await finish(host)
    if host.returncode:
        raise RuntimeError('synthetic clock host failed')
    host_data = load(work/'host.json')
    if not hidden_mobile:
        client_data = load(work/'sink.json')
    receipt = verify_capture(host_data, client_data, capture, policy)
    if host_data.get('copy_video', False) is not copy_video:
        raise ValueError('Wrong sender binary or surface policy')
    if window:
        row = region_window(scene, regions, view, host_data, client_data, link.down.delivered, link.up.delivered)
    elif pointer:
        row = pointer_window(host_data, client_data, link.down.delivered, link.up.delivered)
    elif limit is not None:
        if client_data.get('eager_rgb', False) is not eager:
            raise ValueError('controller comparison mode did not match the requested mode')
        row = controller_window(limit, host_data, client_data, link.down.delivered, link.up.delivered,
                                scene=scene, click_echo=click_echo)
        if 'eager_rgb' in client_data:
            row['eager_rgb'] = eager
    elif scene in MOTION:
        row = motion_window(scene, host_data, client_data, link.down.delivered, link.up.delivered,
                            drop_one=drop_one)
    else:
        row = headless_window(scene, host_data, client_data)
    row.update(measurement='mac-headless' if limit is None else 'mac-controller-callback',
               ms_rtt=link.rtt, kbps_down=link.kbps,
               kbps_media=1024 if scene == 'weak' else 4096)
    if hidden_mobile:
        row.update(measurement='catalyst-controller-callback', hidden_mobile=hidden_mobile,
                   viewport_pt=mobile_video_receipt(hidden_mobile, client_data),
                   keyboard=keyboard_samples(client_data, cycle_keyboard))
        if cycle_keyboard:
            row['keyboard']['transitions'] = keyboard_windows(client_data.get('keyboard_at'), client_data['times'])
    if receipt:
        row['capture'] = receipt
        if scene == 'scroll60':
            spare = client_data.get('with_spare')
            if (client_data.get('in_place') is not in_place or type(spare) is not int
                    or not 0 <= spare <= len(client_data['controller_decode']) or (in_place and spare)):
                raise ValueError('Unverified scroll canvas policy or incorrect sink binary')
            row.update(in_place=in_place, with_spare=spare)
    return row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('scene', choices=('coding', 'source60', 'trial60', 'window', 'weak', 'pointer60', *MOTION))
    parser.add_argument('--regions', choices=('off', 'host', 'sink', 'both'), default='off')
    parser.add_argument('--view', action='store_true')
    parser.add_argument('--drop-one', action='store_true', help='skip the second full60 encoder tick once')
    parser.add_argument('--click-echo', action='store_true',
                        help='measure 40 marked responses during the full60 controller session')
    parser.add_argument('--hidden-mobile', choices=('phone', 'pad'),
                        help='measure automatic click echo through the hidden mobile desktop')
    parser.add_argument('--cycle-keyboard', action='store_true',
                        help='cycle the on-screen computer keyboard, shortcut bar and collapsed bar eight times')
    parser.add_argument('--controller-refresh', choices=('auto', '30', '60'),
                        help='full60, scroll60 or drag60 via PCConnection callbacks, without a physical display')
    parser.add_argument('--eager-rgb', action='store_true',
                        help='30 fps controller only, convert every frame for comparison')
    parser.add_argument('--copy-video', action='store_true',
                        help='compare full-frame copying with the smooth sender video pool')
    parser.add_argument('--capture', choices=CAPTURES, help='fixed synthetic source for a 60 fps controller')
    control = parser.add_mutually_exclusive_group()
    control.add_argument('--composite', action='store_true', help='omit source stride for the same capture')
    control.add_argument('--ordinary-tiles', action='store_true', help='retain the prior narrow tile policy on scroll60')
    control.add_argument('--in-place', action='store_true', help='use the prior single-canvas decoder on scroll60')
    control.add_argument('--fresh-offset', action='store_true', help='estimate the full displacement on every scroll60 frame')
    args = parser.parse_args()
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        folder = check_output_dir(args.path)
        if (folder/'device').exists():
            raise ValueError('Finish the simulator run first')
        with tempfile.TemporaryDirectory(dir=folder, prefix='case-' if args.hidden_mobile else 'clock-') as directory:
            result = asyncio.run(measure(folder, Path(directory), args.scene, args.regions, args.view,
                                         args.drop_one, args.controller_refresh, args.eager_rgb, args.copy_video,
                                         capture=args.capture, composite=args.composite,
                                         ordinary_tiles=args.ordinary_tiles, fresh_offset=args.fresh_offset,
                                         in_place=args.in_place, click_echo=args.click_echo,
                                         hidden_mobile=args.hidden_mobile, cycle_keyboard=args.cycle_keyboard))
        line = json.dumps(result)
        with (folder/'clock.jsonl').open('a') as f:
            print(line, file=f)
        print(line)
