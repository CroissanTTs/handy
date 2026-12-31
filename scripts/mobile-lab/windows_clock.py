"""One synthetic PC session on macOS, using only the reviewed Windows sender."""
import asyncio
from contextlib import AsyncExitStack, contextmanager, nullcontext
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import tempfile
from time import monotonic
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir
from measures import pc_motion_delivery, pc_startup_origin, pc_video_window, prepared_source, synthetic_idr, windows_clock


class Source:
    def __init__(self, root, hz):
        from PIL import Image
        data = json.loads((root/'scene.json').read_text())
        if hz not in (30, 60) or data['icons'] < 1200:
            raise ValueError('Expected the portable code source')
        self.x, self.y = data['x'], data['y']
        self.hz, self.started, self.closed = hz, None, False

        def load(name, width, height, count):
            raw = (root/name).read_bytes()
            size = width*height*4
            if len(raw) != size*count:
                raise ValueError('Invalid synthetic input')
            return [Image.frombytes('RGB', (width, height), raw[i:i+size], 'raw', 'BGRX')
                    for i in range(0, len(raw), size)]

        self.image, = load('editor', 1920, 1080, 1)
        self.icons = load('icons', 48, 48, data['icons'])
        self.rows = load('rows', data['width'], data['height'], data['rows'])
        check = json.loads((ROOT/'docs/benchmarks/handy-field-source-v1.json').read_text())
        cases = [r for r in check['frames'] if r['scene'] in ('coding', 'source60')]
        if len(cases) != 6 or any(hashlib.sha256(self.picture(r['tick'], r['hz']).tobytes()).hexdigest()
                                   != r['sha256'] for r in cases):
            raise ValueError('Expected identical portable source')
        self.source = check['id']

    def picture(self, tick, hz):
        image = self.image.copy()
        image.paste(self.icons[tick % len(self.icons)], (1864, 9))
        image.paste(self.rows[(tick*8//hz) % len(self.rows)], (self.x, self.y))
        image._handy_frozen = True
        return image

    async def read(self):
        now = monotonic()
        if self.started is None:
            self.started = now
        return self.picture(int((now - self.started)*self.hz), self.hz), (0, 0, False)

    def close(self):
        self.closed = True


class Film:
    """The 60 Hz / 1080p texture and sprite sequence used by Pictures.smoothFilm."""
    def __init__(self, root, *, prepared=False, stop_motion=False):
        from PIL import Image
        self.table = json.loads((root/'scene.json').read_text())['film']['full']
        w, h = self.table['w'], self.table['h']
        if (w, h) != (1920, 1080) or self.table['radii'] != [1080//(8+i) for i in range(4)]:
            raise ValueError('expected the shared full-screen texture')
        self.texture = Image.frombytes('RGB', (w, h), (root/'full-texture').read_bytes(), 'raw', 'BGRX')
        self.sprites = []
        for i, radius in enumerate(self.table['radii']):
            size = (2*radius+1,)*2
            sprite = Image.frombytes('RGBA', size, (root/('full-'+str(i))).read_bytes(), 'raw', 'BGRA')
            self.sprites.append((sprite.convert('RGB'), sprite.getchannel('A')))
        for tick in (0, 1, 7, 114, 480, 870):
            if self.positions(tick*2) != self.table['frames'][tick]:
                raise ValueError('unexpected film motion')
        self.captures = []
        self.captured = 0
        self.closed = False

        self.prepared = tuple(self.picture(i) for i in range(16)) if prepared else ()
        self.stop = self.resume = self.terminal = None
        if stop_motion:
            if not prepared:
                raise ValueError('the stopped image requires the prepared source')
            self.terminal = self.prepared[0].copy()
            for i in range(5):
                level = 255 if i % 2 == 0 else 0
                self.terminal.paste((level,)*3, (64+32*i, 64, 96+32*i, 96))
            self.terminal._handy_frozen = True
        self.metadata = {}
        if prepared:
            digest = hashlib.sha256()
            for image in self.prepared:
                digest.update(image.tobytes())
            self.metadata = prepared_source('full60', True, digest.hexdigest())

    @staticmethod
    def prepared_index(tick):
        # Windows tests.office_emulator_benchmark.Capture, revision 0fd6eac.
        phase = tick % 30
        return min(phase, 30-phase)

    def positions(self, tick):
        t, w, h = tick/60, self.table['w'], self.table['h']
        result = [round(t*w*.16) % w, round(t*h*.09) % h]
        for i, r in enumerate(self.table['radii']):
            result.extend((round(w*(.50+.39*math.sin(1.3*t+i)))-r,
                           round(h*(.50+.33*math.cos(2.1*t+i*1.3)))-r))
        return result

    def picture(self, tick):
        from PIL import ImageChops
        dx, dy, *coordinates = self.positions(tick)
        image = ImageChops.offset(self.texture, dx, dy)
        for i, (sprite, mask) in enumerate(self.sprites):
            image.paste(sprite, tuple(coordinates[2*i:2*i+2]), mask)
        image._handy_frozen = True
        return image

    async def read(self):
        now = monotonic()
        self.captures.append(now)
        tick = int((now-self.captures[0])*60)
        if self.stop is not None and self.stop <= now < self.resume:
            image = self.terminal
        else:
            image = self.prepared[self.prepared_index(tick)] if self.prepared else self.picture(tick)
        self.captured = monotonic()
        return image, (0, 0, False)

    def close(self):
        self.closed = True
        self.prepared = ()
        self.terminal = None


@contextmanager
def observe_encoder(source, cls):
    """Count encoder submissions only in the explicitly selected, single-client lab."""
    from unittest.mock import patch
    original = cls._encode
    calls = []

    def measured(codec, frame):
        # This sender awaits each encode before reading the next capture.
        stamp = source.captures[-1]
        ok = False
        try:
            unit = original(codec, frame)
            ok = bool(unit)
            return unit
        finally:
            calls.append((stamp, ok))

    with patch.object(cls, '_encode', measured):
        yield calls


def source_cadence(captures, units, calls, origin):
    """Attribute media by capture, accounting for writes crossing either window edge."""
    from collections import Counter
    lo, hi = origin + 2, origin + 18
    if (not math.isfinite(origin) or len(captures) < 3 or captures[0] > origin or captures[-1] < hi
            or any(not math.isfinite(t) for t in captures)
            or any(a >= b for a, b in zip(captures, captures[1:]))):
        raise ValueError('incomplete source window')
    known = set(captures)
    good, failed, writes, video = Counter(), Counter(), Counter(), Counter()
    for stamp, ok in calls:
        if stamp not in known or type(ok) is not bool:
            raise ValueError('invalid encoder submission')
        (good if ok else failed)[stamp] += 1
    before = after = sent = 0
    for u in units:
        t, end = u['capture'], u['sent']
        if t not in known or not math.isfinite(end) or t > end or u['kind'] not in ('H', 'V', 'F'):
            raise ValueError('invalid write on source clock')
        writes[t] += 1
        if u['kind'] == 'H':
            video[t] += 1
        if lo <= end < hi:
            sent += 1
            before += int(t < lo)
        elif lo <= t < hi:
            after += 1
    if video - good:
        raise ValueError('missing H.264 submission for completed picture')

    ticks = [int((t-captures[0])*60) for t in captures]
    result = dict.fromkeys(('captures', 'same_tick', 'same_frame_new_tick', 'skipped_ticks',
                            'repeat_no_write', 'changed_no_write', 'changed_no_attempt',
                            'encode_attempts', 'encode_failures', 'encoded_no_write',
                            'written_captures', 'writes', 'video_writes'), 0)
    for i, t in enumerate(captures):
        if not lo <= t < hi:
            continue
        tick, previous = ticks[i], ticks[i-1]
        repeat = Film.prepared_index(tick) == Film.prepared_index(previous)
        result['captures'] += 1
        result['same_tick'] += int(tick == previous)
        result['same_frame_new_tick'] += int(tick != previous and repeat)
        result['skipped_ticks'] += max(0, tick - previous - 1)
        result['encode_attempts'] += good[t] + failed[t]
        result['encode_failures'] += failed[t]
        result['encoded_no_write'] += good[t] - video[t]
        if writes[t]:
            result['written_captures'] += 1
            result['writes'] += writes[t]
            result['video_writes'] += video[t]
        elif repeat:
            result['repeat_no_write'] += 1
        else:
            result['changed_no_write'] += 1
            result['changed_no_attempt'] += int(not good[t] and not failed[t])
    if not result['captures'] or result['writes'] + before - after != sent:
        raise ValueError('inconsistent source attribution')
    return dict(result, from_before=before, after_window=after, sent_in_window=sent)


class Display:
    async def configure(self, width, height, enabled=True):
        return dict(width=1920, height=1080, adapted=False, reason='disabled')

    async def close(self):
        pass


def acknowledge(pending, sequence, now):
    """A cumulative receipt retires every earlier picture on this channel."""
    if sequence not in pending or not math.isfinite(now) or now < pending[sequence]:
        raise ValueError('invalid PC media acknowledgement')
    elapsed = 1000 * (now - pending[sequence])
    for key in list(pending):
        del pending[key]
        if key == sequence:
            break
    return elapsed


def phase_counts(trial, mode, observed):
    """A-021 synthetic status. Only aggregate counts leave the temporary session."""
    if mode not in ('on', 'off') or not trial.active or trial.announced != (mode == 'on'):
        raise ValueError('unexpected display phase negotiation')
    counts = trial.hints, trial.phase.valid, observed
    changes = trial.phase.shifts
    if (any(type(n) is not int or n < 0 for n in counts) or observed != trial.hints
            or trial.phase.valid > observed or (mode == 'off' and observed)
            or 16 * len(changes) > trial.phase.valid
            or any(not 0 < us <= 4000 for _, us in changes)):
        raise ValueError('unexpected display phase totals')
    return dict(mode=mode, announced=trial.announced, received=observed,
                valid=trial.phase.valid, adjustments=len(changes))


def confirmed_status(client, reports):
    """Last display snapshot read by Swift, potentially one or more reports behind send."""
    fields = ('status_codec', 'reason', 'fps')
    status = client.get('host_status')
    if not isinstance(status, dict) or set(status) != set(fields):
        raise ValueError('missing viewer report')
    codec, reason, fps = (status[k] for k in fields)
    if (codec not in ('jpeg', 'h264', 'png') or type(fps) is not int or not 0 <= fps <= 60
            or reason not in ('first_frame', 'motion_cost', 'sparse_motion', 'office', 'static',
                              'video_encode_failed', 'video_decode_failed', 'video_disabled',
                              'video_unavailable', 'video', 'video_priority', 'auto', 'budget_limited',
                              'waiting', 'configured', 'reset', 'pointer_busy')
            or not any(type(sent[2]) is int and sent == (codec, reason, fps) for sent in reports)):
        raise ValueError('viewer report does not match a Windows display status')
    return status


def confirmed_directory(events, client, label, kind, expected_kind):
    """Keep only aggregate evidence from the synthetic, already-approved desktop."""
    if (events != ['ack', 'device-name-v1', 'name_hello', 'name_sync', 'name_confirm', 'name_done']
            or client.get('directory_verified') is not True or label != '苹果样例'
            or expected_kind not in ('ipad', 'iphone') or kind != expected_kind):
        raise ValueError('unexpected name exchange or incomplete confirmation')
    return dict(exchanges=1, after_ack=True, mutual=True)


class DirectoryTrial:
    def __init__(self, root):
        from windows import device_names
        self.root = root
        self.events = []
        self.actor = self.kind = None
        device_names.rename_local(root, '接收端样例', 0)

    def read(self, request):
        tag = request['type']
        if tag == 'ack' and not self.events:
            self.events.append(tag)
        if tag == 'pc_auth' and request.get('codec') == 'device-name-v1':
            if self.events != ['ack']:
                raise ValueError('expected one directory connection after the first frame acknowledgement')
            from windows import device_directory
            self.actor = 'pc:' + request['key']
            device_directory.set_sharing(self.root, self.actor, True)
            self.events.append('device-name-v1')
        if tag in ('name_hello', 'name_sync', 'name_confirm'):
            if '不应向外发出' in json.dumps(request, ensure_ascii=False):
                raise ValueError('the local alias was transmitted')
            if tag == 'name_hello':
                self.kind = request.get('kind')
            self.events.append(tag)

    def result(self, client):
        from windows import device_names
        if not self.actor or device_names.local(self.root).name != '接收端样例':
            raise ValueError('missing peer or unexpected change to the receiver name')
        expected = {'pad': 'ipad', 'phone': 'iphone'}.get(client['device'])
        return confirmed_directory(self.events, client, device_names.label(self.root, self.actor),
                                   self.kind, expected)


class Trace:
    def __init__(self, receiver, film=None, directory=None):
        self.protocol = None
        self.units, self.video_flags = [], []
        self.display_statuses = []
        self.refresh_hints = 0
        self.auth, self.settings = [], []
        self.video_errors = self.fragment_bytes = 0
        self.attempt = None
        self.packets, self.feedback, self.config = [], [], []
        self.pending, self.peak = {}, 0
        self.first_ack = None
        self.receipts = []
        original_read, original_write = receiver._read, receiver._write

        async def read(reader):
            request = await original_read(reader)
            if directory is not None:
                directory.read(request)
            if request['type'] == 'pc_auth' and request.get('codec') != 'pair':
                self.auth.append(request.get('codec'))
            if request['type'] == 'video_error':
                self.video_errors += 1
            if request['type'] == 'config':
                self.video_flags.append((request.get('video'), request.get('adapt')))
                self.settings.append([request.get(k) for k in ('width', 'height', 'display', 'input',
                                                              'device_kind', 'timing')])
                self.config.append([request.get(k) for k in ('role', 'strategy', 'rate_kbps', 'tile_codec')])
            if request['type'] == 'ack':
                if 'refresh_us' in request:
                    self.refresh_hints += 1
                now = monotonic()
                self.feedback.append([now, acknowledge(self.pending, request['sequence'], now)])
                if film is not None and film.stop is not None:
                    self.receipts.append((now, request['sequence']))
                if self.first_ack is None:
                    self.first_ack = (now, request['sequence'])
            return request

        async def write(writer, lock, kind, value, *args, **kwargs):
            media = kind in (b'F', b'V', b'H')
            if media and film is not None:
                if self.attempt is None:
                    self.attempt = monotonic()
                    self.protocol = writer.get_extra_info('ssl_object').selected_alpn_protocol()
                self.fragment_bytes += len(value)+5
            if media and value[1] & 2:
                seq, = struct.unpack_from('!I', value, 2)
                if film is None:
                    self.pending[seq] = monotonic()
                    self.peak = max(self.peak, len(self.pending))
                else:
                    queued = kwargs['queued']

                    def mark():
                        queued()
                        self.pending[seq] = monotonic()
                        self.peak = max(self.peak, len(self.pending))

                    kwargs['queued'] = mark
            await original_write(writer, lock, kind, value, *args, **kwargs)
            if (directory is not None and kind == b'J' and isinstance(value, dict)
                    and value.get('type') == 'name_done'):
                directory.events.append('name_done')
            if (kind == b'J' and isinstance(value, dict) and value.get('type') == 'status'
                    and value.get('role') == 'display' and film is not None):
                self.display_statuses.append(tuple(value.get(k) for k in ('status_codec', 'reason', 'fps')))
            if media:
                sent = monotonic()
                if not self.packets and film is not None and film.terminal is not None:
                    # Do not change the existing [2, 18) interval. Hold the final image
                    # for a full weak-link RTT and more, then let the sink finish.
                    film.stop, film.resume = sent + 18.05, sent + 19.30
                self.packets.append([sent, len(value)+5, kind.decode('ascii')])
                if film is not None and value[1] & 2:
                    timing = kwargs['timing']
                    self.units.append(dict(sequence=seq, capture=film.captures[-1], captured=film.captured,
                                           attempt=self.attempt, sent=sent, size=self.fragment_bytes,
                                           kind=kind.decode('ascii'), version=value[0],
                                           idr=kind == b'H' and synthetic_idr(value),
                                           budget_ms=timing['budget_wait']*1000,
                                           drain_ms=timing['drain']*1000))
                    self.attempt, self.fragment_bytes = None, 0

        receiver._read, receiver._write = read, write


@contextmanager
def temporary_peer(path, service):
    # The reviewed pytest fixture generates a temporary host, uses FakeInput
    # and stops the TLS listener when the generator is resumed.
    fixture = service.__wrapped__(path)
    endpoint = next(fixture)
    receiver = endpoint[0]
    try:
        if (receiver.host != '127.0.0.1' or not receiver.pc_split or receiver.fps != 60
                or receiver.mobile_clipboard is not None or getattr(receiver, 'login_only', False) is not False
                or getattr(receiver, 'restart', None) is not None):
            raise ValueError('Expected only a synthetic PC service')
        receiver.display_factory = receiver.readonly_display_factory = lambda _: Display()
        yield endpoint
    finally:
        next(fixture, None)


async def match_pair(endpoint, client, nonce, proof, *, access=None):
    receiver, _, _, captures, inputs, _, _ = endpoint
    deadline = monotonic() + 11
    while monotonic() < deadline and (client is None or client.returncode is None):
        reviews = receiver.pc_pairs.reviews()
        if reviews and proof.is_file():
            item, = reviews
            expected = hashlib.sha256((nonce+'|'+item['check']).encode()).digest()
            if (receiver.host != '127.0.0.1' or captures or inputs or item['address'] != '127.0.0.1'
                    or proof.is_symlink() or proof.read_bytes() != expected
                    or not receiver.pc_pairs.decide(item['id'], True, **({} if access is None else {'access': access}))):
                raise ValueError('Synthetic pairing failed')
            return
        await asyncio.sleep(.02)
    raise ValueError('Missing fresh synthetic proof')


async def synthetic_trial(root, service, source, *, strategy=None, device=None, view=False, weak=False,
                          phase=None, names=False, hidden=None, cycle_keyboard=False):
    receiver, _, _, captures, _, _, work = service
    if names and (not device or phase is not None or strategy != 'auto' or receiver.host != '127.0.0.1'
                  or os.environ.get('HANDY_DEVICE_NAMES_FIXTURE') != '1'):
        raise ValueError('directory needs a reviewed loopback mobile peer')
    directory = DirectoryTrial(work) if names else None

    def capture():
        captures.append(source)
        return source

    receiver.capture_factory = capture
    trace = Trace(receiver, source if strategy else None, directory)
    nonce = str(uuid4())
    leaf = hashlib.sha256((work/'host.der').read_bytes()).hexdigest()
    rtt, down = (180, 1800) if weak else (4, 10000)
    async with AsyncExitStack() as stack:
        if phase is not None:
            # Trace observes the original ACK before the trial takes the optional field.
            if not device or phase not in ('off', 'on') or strategy != 'auto':
                raise ValueError('expected a single automatic mobile PC display')
            from tests.pc_display_phase import display_trial
            trial = stack.enter_context(display_trial(receiver, enabled=phase == 'on'))
        link = await stack.enter_async_context(Bridge(receiver.port, rtt, down))
        env = dict(PATH=os.environ['PATH'], LAB_WINDOWS='1', LAB_LEAF=leaf, LAB_PORT=str(link.local),
                   LAB_CLOCK_DIR=str(work), LAB_NONCE=nonce)
        if strategy:
            env['LAB_STRATEGY'] = strategy
            if source.terminal is not None:
                env['LAB_MARK_STOP'] = '1'
        if device:
            env['LAB_VIEW'] = '1' if view else '0'
            env['LAB_PC_NAMES'] = '1' if directory is not None else '0'
            data = await trial_with_screen(service, link, device, env, strategy)
            if directory is not None:
                trace.directory = directory.result(data)
            if link.failed or link.count != (2 if view else 3) + int(names):
                raise ValueError('unexpected simulator connection count')
            if phase is not None:
                trace.phase_result = phase_counts(trial, phase, trace.refresh_hints)
            return trace, data, link
        binary, folder, result = root/'clock-sink', work, 'sink.json'
        if hidden:
            binary = root/'HandyLayoutCheck.app/Contents/MacOS/HandyLayoutCheck'
            if (binary.resolve() != binary or not binary.is_file() or binary.stat().st_uid != os.getuid()
                    or (root/'device').exists()):
                raise ValueError('build the hidden Catalyst client in an idle lab')
            folder, result = work/nonce, 'mobile.json'
            env.update(LAB_CASE=hidden, LAB_RUN=str(work), LAB_CYCLE_KEYBOARD=str(int(cycle_keyboard)))
        client = await asyncio.create_subprocess_exec(binary, env=env, stderr=asyncio.subprocess.DEVNULL)
        try:
            await match_pair(service, client, nonce, folder/'proof')
            if await asyncio.wait_for(client.wait(), timeout=36) or link.failed or link.count != 3:
                raise ValueError('Incomplete PC session')
        finally:
            if client.returncode is None:
                client.kill()
                await client.wait()
    data = json.loads((folder/result).read_text())
    return trace, data, link


async def trial_with_screen(service, link, device, env, strategy):
    from run import BUNDLE, sim

    container = Path(sim('get_app_container', device, BUNDLE, 'data'))
    if not container.is_absolute() or device not in container.parts or not container.is_dir():
        raise ValueError('unexpected simulator container')
    folder = container/'tmp'/env['LAB_NONCE']
    if folder.exists() or folder.is_symlink():
        raise ValueError('expected fresh simulator output')
    launch = {**os.environ, **{'SIMCTL_CHILD_'+k: v for k, v in env.items() if k.startswith('LAB_')}}
    launch.update(SIMCTL_CHILD_LAB_SCENE='windows-full60', SIMCTL_CHILD_LAB_DURATION='19.5',
                  SIMCTL_CHILD_LAB_LAYERS='1', SIMCTL_CHILD_LAB_STRATEGY=strategy)
    sim('launch', '--terminate-running-process', device, BUNDLE, env=launch)
    try:
        await match_pair(service, None, env['LAB_NONCE'], folder/'proof')
        until = monotonic()+45
        while monotonic() < until and not link.failed:
            out = folder/'mobile.json'
            if out.is_file() and not out.is_symlink():
                data = json.loads(out.read_text())
                if 'error' in data:
                    raise ValueError('mobile PC session did not finish at '+str(data['error']))
                return data
            await asyncio.sleep(.10)
        raise ValueError('incomplete simulator PC trial')
    finally:
        sim('terminate', device, BUNDLE, check=False)
        if folder.is_dir() and not folder.is_symlink():
            for name in ('mobile.json', 'proof'):
                (folder/name).unlink(missing_ok=True)
            folder.rmdir()


def measure_video(folder, strategy, revision, service, *, mobile=False, prepared=False, weak=False, stop_motion=False,
                  require_status=False, phase=None, names=False, codec=None, hidden=None, rolling_trial=False,
                  cycle_keyboard=False):
    """One requested strategy per invocation. Never start or share another simulator."""
    from run import active_peer
    root = check_output_dir(folder)
    if cycle_keyboard and not hidden:
        raise ValueError('keyboard trials require a hidden client')
    if hidden is not None and not (hidden in ('pad', 'phone') and mobile and prepared and stop_motion
                                   and strategy == 'auto' and phase is None and not names):
        raise ValueError('hidden playback requires only the prepared mobile motion trial')
    if phase is not None and (not mobile or not prepared or strategy not in ('auto', 'view')):
        raise ValueError('display phase trials need prepared automatic mobile PC video')
    if codec is not None and not (prepared and ((mobile and strategy in ('auto', 'view'))
                                                or (stop_motion and strategy == 'auto'))):
        raise ValueError('source counts require prepared mobile or stop-motion PC video')
    view = mobile and strategy == 'view'
    if view:
        strategy = 'auto'
    if strategy not in ('office', 'auto', 'video'):
        raise ValueError('invalid video strategy')
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if hidden:
            device, kind = None, hidden
        elif mobile:
            device, kind = active_peer(root)
        else:
            device, kind = None, 'mac-decoder'
            sink = root/'clock-sink'
            if ((root/'device').exists() or not sink.is_file() or sink.is_symlink()
                    or sink.stat().st_uid != os.getuid()):
                raise ValueError('build the Mac sink in an idle lab')
        source = Film(root, prepared=prepared, stop_motion=stop_motion)
        with tempfile.TemporaryDirectory(dir=root, prefix='case-' if hidden else 'pc-video-') as tmp:
            with (temporary_peer(Path(tmp), service) as endpoint,
                  (observe_encoder(source, codec) if codec is not None else nullcontext()) as calls):
                trace, data, link = asyncio.run(synthetic_trial(root, endpoint, source,
                                                                strategy=strategy, device=device, view=view,
                                                                weak=weak, phase=phase, names=names,
                                                                hidden=hidden, cycle_keyboard=cycle_keyboard))
            _, _, _, captures, inputs, _, _ = endpoint
            events = [v for target in inputs for v in target.events]
            hint = {'pad': 'ipad', 'phone': 'iphone', 'mac-decoder': 'pro'}[kind]
            if (captures != [source] or not source.closed or data.get('device', 'mac-decoder') != kind
                    or data.get('hidden_pad', False) is not (hidden == 'pad')
                    or data.get('hidden_phone', False) is not (hidden == 'phone')):
                raise ValueError('invalid synthetic PC device or source')
            expected_auth = ['adaptive-v4'] if view else ['adaptive-v4', 'input-v1']
            if names:
                expected_auth.append('device-name-v1')
            if (events != ([] if view else [dict(type='text', text='Handy 端侧合成校验')])
                    or trace.auth != expected_auth):
                raise ValueError('unexpected PC input or authentication channels')
            if (trace.config != [['display', strategy, 4096, 'dict-v1']]
                    or trace.video_flags != [(strategy != 'office', False)]
                    or trace.settings != [[1920, 1080, True, not view, hint, None]]
                    or trace.protocol != 'handy-pc-tiles-hints-v1'):
                raise ValueError('unexpected first PC configuration or ALPN')
            row = pc_video_window(strategy, trace.units, source.captures, data, link.down.delivered,
                                  link.up.delivered, trace.feedback, trace.peak, fragments=trace.packets)
            if cycle_keyboard != ('keyboard' in row):
                raise ValueError('wrong keyboard trial')
            if stop_motion:
                row['motion'] = pc_motion_delivery(trace.units, data, source.stop, source.resume, trace.receipts)
            if names:
                row['directory'] = trace.directory
            if phase is not None:
                row['phase'] = trace.phase_result
            if require_status or 'host_status' in data:
                row['host_status'] = confirmed_status(data, trace.display_statuses)
            start = trace.packets[0][0]
            if calls is not None:
                row['cadence'] = source_cadence(source.captures, trace.units, calls, start)
            row['capture_origin'] = pc_startup_origin(source.captures[0], start, trace.units[0]['sequence'],
                                                      trace.first_ack)
            versions = sorted({u['kind']+str(u['version']) for u in trace.units if 2 <= u['sent']-start < 18})
            startup_versions = sorted({u['kind']+str(u['version']) for u in trace.units if 0 <= u['sent']-start < 2})
            row.update(ms_rtt=link.rtt, kbps_down=link.kbps, kbps_media=4096, fps_limit=60, revision=revision,
                       alpn=trace.protocol, video_errors=trace.video_errors, versions=versions,
                       startup_versions=startup_versions,
                       **(source.metadata or {'source': 'handy-full60-v1'}),
                       input=not view, auth=trace.auth, video_enabled=trace.video_flags[0][0],
                       tile_codec=trace.config[0][3], device_kind=hint)
        if rolling_trial:
            row['trial'] = 'rolling-refresh'
        target = root/('windows-video-rolling.jsonl' if rolling_trial else 'windows-video.jsonl')
        if target.is_symlink():
            raise ValueError('unexpected summary link')
        line = json.dumps(row)
        with target.open('a') as out:
            print(line, file=out)
        print(line)


def measure(folder, scene, revision, service):
    root = check_output_dir(folder)
    hz = {'coding': 30, 'source60': 60}.get(scene)
    if (root/'device').exists() or not hz:
        raise ValueError('Only an idle lab with synthetic 30/60 Hz code')
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        source = Source(root, hz)
        sink = root/'clock-sink'
        if not sink.is_file() or sink.is_symlink() or sink.stat().st_uid != os.getuid():
            raise ValueError('Build the local clock sink first')
        with tempfile.TemporaryDirectory(dir=root, prefix='pc-') as tmp:
            with temporary_peer(Path(tmp), service) as endpoint:
                trace, data, link = asyncio.run(synthetic_trial(root, endpoint, source))
            _, _, _, captures, inputs, _, _ = endpoint
            events = [v for target in inputs for v in target.events]
            if (captures != [source] or not source.closed or data.get('split') is not True
                    or events != [dict(type='text', text='Handy 端侧合成校验')]
                    or trace.config != [['display', 'auto', 4096, 'dict-v1']]):
                raise ValueError('Invalid fixture or settings')
            row = windows_clock(hz, trace.packets, trace.feedback, data, link.down.delivered,
                                link.up.delivered, trace.peak)
            row.update(ms_rtt=link.rtt, kbps_down=link.kbps, kbps_media=4096, fps_limit=60,
                       revision=revision, source=source.source)
        line = json.dumps(row)
        target = root/'windows-clock.jsonl'
        if target.is_symlink():
            raise ValueError('Unexpected summary link')
        with target.open('a') as out:
            print(line, file=out)
        print(line)
