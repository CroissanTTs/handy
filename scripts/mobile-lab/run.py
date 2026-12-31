"""A single foreground job per invocation. Only use a lab-created simulator."""
import argparse
import asyncio
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic
from uuid import UUID, uuid4

from bridge import Bridge
from build import APP, BUNDLE, ROOT, check_output_dir
from measures import MOTION, SMOOTH, click_delivery, controller_limit, full_video_window, layer_window, live_background, peak_rate, percentile, prepared_source, presentation_window, report, startup_pair, startup_transition, startup_window, validate, verified_video_skip

RUNTIME = 'com.apple.CoreSimulator.SimRuntime.iOS-26-5'
DEVICES = {'phone': 'iPhone-17-Pro', 'pad': 'iPad-Pro-11-inch-M5-12GB'}
# seconds after first frame, start (inclusive), end (exclusive)
CASES = {'link': (2, None, None), 'coding': (66, 2, 65), 'echo': (41, 2, 40), 'echo60': (41, 2, 40),
         'source60': (18.5, 2, 18), **dict.fromkeys(SMOOTH, (18.5, 2, 18)),
         'window': (23.7, 9, 15), 'weak': (29.5, 9, 15), 'full': (19, 2, 18)}


def sim(*args, env=None, check=True, timeout=30):
    return subprocess.run(['xcrun', 'simctl', *args], env=env, stdout=subprocess.PIPE,
                          check=check, text=True, timeout=timeout).stdout.strip()


def label(folder, kind):
    return 'HandyLab-' + kind + '-' + folder.name.removeprefix('mobile-lab-')


def device_type(kind):
    return 'com.apple.CoreSimulator.SimDeviceType.' + DEVICES[kind]


def new(folder, kind):
    record = folder/'device'
    if record.exists():
        raise ValueError('Finish the previous simulator first')
    current = json.loads(sim('list', 'devices', '--json'))['devices']
    if any(item['state'] != 'Shutdown' for group in current.values() for item in group):
        raise RuntimeError('Another simulator is already active')
    value = sim('create', label(folder, kind), device_type(kind), RUNTIME, timeout=90)
    identifier = str(UUID(value)).upper()
    with record.open('x') as file:
        json.dump({'id': identifier, 'kind': kind}, file)
    sim('boot', identifier, timeout=90)
    sim('bootstatus', identifier, timeout=240)
    print(DEVICES[kind], 'ready')


def existing(folder, kind, *, exclusive=False):
    record = json.loads((folder/'device').read_text())
    if record['kind'] != kind:
        raise ValueError('Wrong lab simulator')
    identifier = str(UUID(record['id'])).upper()
    devices = json.loads(sim('list', 'devices', '--json'))['devices']
    for item in devices[RUNTIME]:
        if (item['udid'] == identifier and item['name'] == label(folder, kind)
                and item['deviceTypeIdentifier'] == device_type(kind)):
            if exclusive and any(other is not item and other['state'] != 'Shutdown'
                                 for group in devices.values() for other in group):
                raise RuntimeError('another simulator is already active')
            return identifier, item['state']
    raise ValueError('Only an existing disposable HandyLab simulator may be used')


def active_peer(folder):
    """Resolve the lab record against CoreSimulator and disallow ambiguous destinations."""
    kind = load(folder/'device')['kind']
    if kind not in DEVICES:
        raise ValueError('Unknown mobile lab device')
    identifier, state = existing(folder, kind, exclusive=True)
    if state != 'Booted':
        raise RuntimeError('Expected only the dedicated lab simulator to be running')
    return identifier, kind


def stop(folder, kind):
    device, state = existing(folder, kind)
    if state != 'Shutdown':
        sim('shutdown', device, timeout=90)
    sim('delete', device, timeout=90)
    (folder/'device').unlink()
    print(DEVICES[kind], 'disposed')


def load(path):
    return json.loads(path.read_text())


async def rendezvous(host, folder):
    for _ in range(240):
        if (folder/'listener').is_file():
            return load(folder/'listener')
        if host.returncode is not None:
            raise RuntimeError('host stopped before listening')
        await asyncio.sleep(.05)
    raise RuntimeError('listener startup timeout')


async def return_from_simulator_app(path, device, mobile, launch):
    """Switch only the private test simulator. Keep forwarding TLS during both launches."""
    async def foreground(bundle):
        if active_peer(path)[0] != device:
            raise RuntimeError('Simulator changed during the run')
        process = await asyncio.create_subprocess_exec('xcrun', 'simctl', 'launch', device, bundle,
                                                       stdout=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=10)
        except asyncio.TimeoutError:
            if process.returncode is None:
                process.kill()
            await process.wait()
            raise
        if process.returncode:
            raise RuntimeError('Simulator application switch failed')
        return output.decode().strip()

    # No interaction with Settings. It only covers the test window.
    await foreground('com.apple.Preferences')
    for _ in range(160):
        if (mobile/'away').is_file():
            break
        await asyncio.sleep(.05)
    else:
        raise RuntimeError('Missing real background and retained-picture evidence')
    await asyncio.sleep(15)
    if not launch.startswith(BUNDLE + ': ') or not launch.split(': ')[-1].isdigit():
        raise RuntimeError('Missing original simulator process')
    if await foreground(BUNDLE) != launch:
        raise RuntimeError('Application relaunched instead of resuming')


def app_return_report(host, app):
    """Reject stale pictures, another login or a quiet disconnect during a real scene change."""
    if any(type(host.get(k)) is not int or host[k] != v for k, v in
           [('pauses', 1), ('resumes', 1), ('paused_samples', 0)]):
        raise ValueError('Expected exactly one display pause with zero samples')
    times = app.get('app_return')
    if not isinstance(times, list) or len(times) != 3 or not all(
            type(t) in (int, float) and math.isfinite(t) for t in times):
        raise ValueError('Missing simulator scene timing')
    away, active, enabled = times
    frames, sequences = app['accepted'], app['sequences']
    i = next((n for n, at in enumerate(frames) if at >= active), None)
    if (not i or len(frames) != len(sequences) or not 15 <= active-away <= 40
            or not frames[i-1] <= away < active <= frames[i] <= enabled
            or sequences[i-1] == sequences[i]):
        raise ValueError('Did not receive a new image before enabling input')
    layer = next((t for t, seq in app['layers'] if seq == sequences[i] and t >= frames[i]), None)
    if layer is None or not math.isfinite(layer) or not active <= layer <= enabled+4:
        raise ValueError('First returning picture was not observed on the view layer')
    return dict(away_ms=round(1000*(active-away), 2), picture_ms=round(1000*(frames[i]-active), 2),
                input_ms=round(1000*(enabled-active), 2), layer_ms=round(1000*(layer-active), 2))


async def collect(host, folder, mobile, bridge, scene, *, paste=False, switch_app=None):
    checked = dropped = False
    until = monotonic()+CASES[scene][0]+55
    while monotonic() < until and host.returncode is None:
        if not checked and (mobile/'proof').is_file():
            proof = (mobile/'proof').read_bytes()
            if len(proof) != 32:
                raise ValueError('invalid proof format')
            (folder/'writing').write_bytes(proof)
            (folder/'writing').rename(folder/'proof')
            checked = True
        if switch_app is not None and (mobile/'leave').is_file():
            await switch_app()
            switch_app = None
        if scene == 'link' and not dropped and (mobile/'interrupt').is_file():
            if len(bridge.writers) != 4:
                raise RuntimeError('expected two live TLS streams')
            bridge.interrupt()
            dropped = True
        if (mobile/'mobile.json').is_file():
            values = load(mobile/'mobile.json')
            if 'error' in values:
                raise RuntimeError(f"app stopped at {values['error']}, "
                                   f"{values['received']} accepted, {values['echo_count']} matches")
            if not checked or dropped != (scene == 'link' and not paste) or bridge.failed or switch_app is not None:
                raise RuntimeError('incomplete pair or reconnect evidence')
            return values
        await asyncio.sleep(.04 if not checked or scene == 'link' else .15)
    raise RuntimeError(f'lab timeout, proof={checked}, forwarded={bridge.count}')

def summary(kind, scene, host, app, link, art):
    validate(scene, kind, host, app)
    frames = app['accepted']
    packets = host['packets']
    if not packets or not frames or not host['ack'] or host['reviews'] != 1:
        raise ValueError('missing frame evidence')
    if not (0 < frames[0]-packets[0][0] < 15 and frames[-1] <= app['finished'] <= monotonic()
            and 0 < app['first_ms'] <= app['pair_to_first_ms']):
        raise ValueError('inconsistent host and simulator clocks')
    if not link.up.delivered or not link.down.delivered or link.count != (5 if scene == 'link' else 3):
        raise ValueError('missing TLS channels')
    info = dict(scene=scene, device=kind, ms_rtt=link.rtt, kbps_down=link.kbps,
                source_hz=host['source_hz'], fps_limit=host['fps_limit'],
                experimental=scene == 'trial60',
                kbps_media=1024 if scene == 'weak' else 4096,
                viewport_pt=app['viewport_pt'], initial_ms=round(app['first_ms'], 2),
                pair_to_first_ms=round(app['pair_to_first_ms'], 2),
                split=app['split'], dictionary=app['dictionary'], tls_streams=link.count, reviews=host['reviews'],
                paired=host['pairs'], sessions=host['streams'], texts=host['texts'],
                clicks=host['clicks'], errors=host['incorrect'], peak=host['peak'],
                coalesced=app.get('coalesced'), peak_waiting=app.get('peak_waiting'),
                fallback=host['fallback'] or app.get('fallback'), hw_encoder=host.get('hardware'),
                repairs=host['repairs'], skipped=host['skipped'])
    if scene == 'link':
        info.update(recover_ms=app['recover_ms'], attempts=app['attempts'], resumed=app['resumed'],
                    verified_resume=app['verified_resume'])
    else:
        _, begin, end = CASES[scene]
        info.update(report(packets, link.down.delivered, link.up.delivered, frames, begin, end))
        if scene == 'coding':
            # RC4 emulator README uses --ms 18500. Also retain the longer RC1 interval.
            info['motion30'] = report(packets, link.down.delivered, link.up.delivered, frames, 2, 18)
        if scene == 'full':
            info['full8'] = full_video_window(packets, link.down.delivered, link.up.delivered, frames, host['ack'])
        first = packets[0][0]
        starts = None
        if scene in MOTION:
            if (info['fallback'] or (scene == 'full60' and not info['video'])
                    or any(seq != i for i, (seq, _) in enumerate(host['starts'], 1))):
                raise ValueError('unverified motion interval')
            starts = dict(host['starts'])
            if 'refresh' in host:
                hints = [ms for t, ms in host['refresh'] if first + begin <= t < first + end]
                if any(not 0 <= ms <= 16.666 for ms in hints):
                    raise ValueError('invalid refresh hint')
                info['refresh_hints'] = len(hints)
                info['next_refresh_ms'] = [percentile(hints, p) for p in (.5, .95)] if hints else None
            if not app['sequences'] or app['sequences'][0] != 1:
                raise ValueError('missing initial UI frame')
            initial, gap, peak = startup_window(starts[1], frames, first+begin, link.down.delivered)
            info.update(first_capture_ui_ms=initial, startup_max_ui_gap_ms=gap, session_peak_down_kB_s=peak)
            sent = {header[0]: p for header, p in zip(host['headers'], packets, strict=True)}
            info['startup_pair'] = startup_pair(app, starts, sent, first+begin)
            info['peak_down_kB_s'] = peak_rate(link.down.delivered, first+begin, first+end)
            info['peak_up_kB_s'] = peak_rate(link.up.delivered, first+begin, first+end)
            arrival = [(t-starts[seq])*1000 for t, seq in zip(frames, app['sequences'], strict=True)
                       if first+begin <= t < first+end]
            if not arrival or min(arrival) < 0:
                raise ValueError('incomplete capture to UI interval')
            info['capture_ui_ms'] = [percentile(arrival, q) for q in (.5, .95)]
        if 'layers' in app:
            info['layers'] = layer_window(frames, app['sequences'], app['layers'], first+begin, first+end,
                                          starts=starts)
            if 'presentation_layers' in app:
                info['presentation_layer'] = presentation_window(app, first+begin, first+end, starts=starts)
            if scene in MOTION:
                info['transition'] = startup_transition(app, sent, first, first+begin)
        acks = [v for t, v in host['ack'] if first+begin <= t < first+end]
        info.update(ack_ms=[percentile(acks, q) for q in (.5, .95)],
                    ack_s=round(len(acks)/(end-begin), 3))
        work = [(a, b) for t, a, b in host['times'] if first+begin <= t < first+end]
        complete = {seq: (t, elapsed) for t, seq, elapsed in app['decode']}
        receive = [(complete[seq][1], 1000*(t - complete[seq][0]))
                   for t, seq in zip(frames, app['sequences'], strict=True) if first+begin <= t < first+end]
        if not work or not receive or min(v for _, v in receive) < 0:
            raise ValueError('invalid codec times')
        for key, values in zip(('synthetic_ms', 'encode_ms', 'decode_ms', 'to_ui_ms'),
                               [*zip(*work), *zip(*receive)], strict=True):
            info[key] = [percentile(values, q) for q in (.5, .95)]
        if info['pixels_s'] <= 0 or info['accepted_s'] <= 0 or not acks or not info['down_kB_s']:
            raise ValueError('empty sampling window')
    if scene == 'echo60':
        info['input_host_ms'] = click_delivery(app['click_sent'], host['click_applied'], app['arrive_ms'])
    for key in ['arrive_ms', 'echo_ms']:
        if app[key]:
            info[key] = [percentile(app[key], q) for q in (.5, .95, 1)]
    if scene in ('window', 'weak', 'coding', 'source60', 'trial60'):
        reference = art['windowStatic' if scene in ('window', 'weak') else 'static']
        info['static_exact'] = app['static'] == reference
    if scene in ('window', 'weak'):
        info['playing_outside_exact'] = live_background(packets, app, art['outside'])
    return info


def measurement_host(path, scene, host_folder):
    """Use the same private simulator and assets when comparing two builds."""
    if scene not in CASES:
        raise ValueError('alternate hosts are for measurements only')
    base = path
    if host_folder is not None:
        base = check_output_dir(host_folder)
        if (base == path or (base/'device').exists()
                or (base/'scene.json').read_bytes() != (path/'scene.json').read_bytes()):
            raise ValueError('use a second idle host folder with the same scene metadata')
    host = base/('host60' if scene in ('echo60', *SMOOTH) else 'host')
    if not host.is_file() or host.is_symlink() or not os.access(host, os.X_OK):
        raise ValueError('build the requested host in its private directory first')
    return host


def prepared_raster(height, app):
    expected = [height * 16 // 9, height]
    if height not in (720, 900, 1080) or app.get('raster') != expected:
        raise ValueError('decoded dimensions do not match requested output')
    return expected


async def measure(path, directory, kind, scene, device, *, binary, layers=False, prepared=False,
                  prepared_height=1080, drop_one=False, limit=None, app_return=False):
    nonce = str(uuid4())
    container = Path(sim('get_app_container', device, BUNDLE, 'data'))
    if not container.is_absolute() or device not in container.parts or not container.is_dir():
        raise RuntimeError('Unexpected simulator application directory')
    tmp = container/'tmp'/nonce
    seconds = CASES[scene][0]
    options = ['--prepared-motion'] if prepared else []
    if drop_one:
        options.append('--drop-one')
    if prepared and prepared_height != 1080:
        options.append(str(prepared_height))
    host = await asyncio.create_subprocess_exec(binary, directory, scene, nonce, *options)
    launched = False
    try:
        listener = await rendezvous(host, directory)
        rtt, cap = (180, 1600) if scene == 'weak' else (4, 10000)
        async with Bridge(listener['port'], rtt, cap) as link:
            # Keep the viewer and final static digest identical across coding runs.
            viewer = 'coding' if scene in ('source60', 'trial60') else scene
            env = {**os.environ, 'SIMCTL_CHILD_LAB_NONCE': nonce, 'SIMCTL_CHILD_LAB_SCENE': viewer,
                   'SIMCTL_CHILD_LAB_HEIGHT': str(prepared_height),
                   'SIMCTL_CHILD_LAB_REFRESH_LIMIT': str(limit or 0),
                   'SIMCTL_CHILD_LAB_LAYERS': '1' if layers else '0',
                   'SIMCTL_CHILD_LAB_DURATION': str(seconds), 'SIMCTL_CHILD_LAB_PORT': str(link.local),
                   'SIMCTL_CHILD_LAB_LEAF': listener['leaf']}
            env['SIMCTL_CHILD_LAB_APP_RETURN'] = '1' if app_return else '0'
            launch = sim('launch', '--terminate-running-process', device, BUNDLE, env=env)
            launched = True
            swap = (lambda: return_from_simulator_app(path, device, tmp, launch)) if app_return else None
            app = await collect(host, directory, tmp, link, scene, switch_app=swap)
    finally:
        (directory/'end').touch()
        try:
            await asyncio.wait_for(host.wait(), timeout=4)
        except TimeoutError:
            host.kill()
            await host.wait()
        if launched:
            sim('terminate', device, BUNDLE, check=False)
    if host.returncode:
        raise RuntimeError('lab host stopped')
    if layers != ('layers' in app):
        raise ValueError('simulator sampling mode does not match this run')
    report = load(directory/'host.json')
    source = prepared_source(scene, prepared, report.get('source_rgb_sha256'))
    if app_return:
        source['app_return'] = app_return_report(report, app)
    if limit is not None:
        if type(app.get('refresh_limit')) is not int or app['refresh_limit'] != limit:
            raise ValueError('simulator did not load the saved controller preference')
        source['refresh_limit'] = limit
    if prepared:
        source['raster'] = prepared_raster(prepared_height, app)
    if drop_one:
        source.update(verified_video_skip(scene, report, app))
    return {**summary(kind, scene, report, app, link, load(path/'scene.json')), **source}


def run(path, kind, action, *, layers=False, host_folder=None, prepared=False, prepared_height=1080,
        drop_one=False, refresh=None, app_return=False):
    if app_return and action != 'link':
        raise ValueError('Only the dedicated link test can switch simulator applications')
    limit = controller_limit(action, refresh, drop_one)
    if drop_one and (action != 'full60' or prepared):
        raise ValueError('A single encoder skip requires the regular full60 source')
    if prepared_height not in (1080, 900, 720) or (prepared_height != 1080 and not prepared):
        raise ValueError('smaller rasters require --prepared-motion with a supported output size')
    if prepared and action != 'full60':
        raise ValueError('prepared motion requires full60')
    if host_folder is not None and action not in CASES:
        raise ValueError('alternate hosts are for measurements only')
    if layers and action not in ('source60', *SMOOTH):
        raise ValueError('layer sampling requires a 60 Hz source')
    if action == 'new':
        return new(path, kind)
    if action == 'dispose':
        return stop(path, kind)
    device, state = existing(path, kind, exclusive=True)
    if action == 'boot':
        if state == 'Shutdown':
            sim('boot', device, timeout=90)
        sim('bootstatus', device, timeout=240)
        print(DEVICES[kind], 'ready')
        return
    if state != 'Booted':
        raise RuntimeError('the dedicated lab simulator must be running')
    if action == 'install':
        sim('install', device, path/(APP+'.app'), timeout=90)
        print(DEVICES[kind], 'app installed')
        return
    binary = measurement_host(path, action, host_folder)
    with tempfile.TemporaryDirectory(dir=path, prefix='run-') as tmp:
        directory = Path(tmp)
        result = asyncio.run(measure(path, directory, kind, action, device, binary=binary,
                                     layers=layers or app_return, prepared=prepared, prepared_height=prepared_height,
                                     drop_one=drop_one, limit=limit, app_return=app_return))
    if host_folder is not None:
        result['alternate_host'] = True
    line = json.dumps(result, ensure_ascii=False)
    filename = 'alternate.jsonl' if host_folder is not None else 'summaries.jsonl'
    with (path/filename).open('a') as f:
        print(line, file=f)
    print(line)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('path', type=Path)
    parser.add_argument('kind', choices=DEVICES)
    parser.add_argument('action', choices=['new', 'boot', 'install', *CASES, 'dispose'])
    parser.add_argument('--layers', action='store_true', help='sample layer image identity on a 60 Hz source')
    parser.add_argument('--app-return', action='store_true', help='switch away for 15 seconds before link interruption')
    parser.add_argument('--controller-refresh', choices=('auto', '30', '60'),
                        help='exercise a per-computer preference on full60, scroll60 or drag60')
    parser.add_argument('--drop-one', action='store_true', help='skip the second full60 encoder tick once')
    parser.add_argument('--prepared-height', type=int, choices=(1080, 900, 720), default=1080,
                        help='pre-scale the prepared Apple video before opening the connection')
    parser.add_argument('--prepared-motion', action='store_true', help='use the Windows 16-frame source for full60')
    parser.add_argument('--host-folder', type=Path, help='use another private build with identical scene metadata')
    args = parser.parse_args()
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(check_output_dir(args.path), args.kind, args.action, layers=args.layers,
            host_folder=args.host_folder, prepared=args.prepared_motion, prepared_height=args.prepared_height,
            drop_one=args.drop_one, refresh=args.controller_refresh, app_return=args.app_return)
