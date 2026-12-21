"""Verify real Android views against an isolated, fully synthetic loopback session."""
import argparse
import asyncio
import base64
from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import tempfile
import time
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from tests.office_emulator_benchmark import Capture, Lab, Loopback, OFFICE
from tests.test_office_server import identity
from tests.test_mobile_paste import fragment
from windows import pc_clipboard, pc_pairing


MOUSE_COMMANDS = ('move', 'move_abs', 'button', 'wheel', 'pointer_button', 'pointer_wheel')


def typing_target():
    """Put legible static text under the synthetic pointer, even on a short IME."""
    from PIL import ImageDraw
    capture = Capture('static', fixed_pointer=True)
    scene = capture.scenes['static']
    paint = ImageDraw.Draw(scene.base)
    paint.rounded_rectangle((866,459,1338,648), radius=12, fill='#233244', outline='#41556d', width=2)
    paint.text((886,478), 'Handy   /   调试笔记', fill='#85e5cd', font=scene.font)
    paint.line((884,515,1318,515), fill='#405573')
    paint.text((886,535), '在这里输入文字', fill='#c6d6e7', font=scene.font)
    paint.line((1040,535,1040,560), fill='#83e1cf', width=2)
    paint.text((886,592), '按 Enter 换行', fill='#93a5b8', font=scene.font)
    return capture


class InputFixture(Loopback):
    fixture_codecs = Loopback.fixture_codecs + ('mobile-output-v1','mobile-sync-v1')

    def __init__(self, root, mac_keyboard=False, documents=False):
        super().__init__(root, 'static', fixed_pointer=True)
        self.mac_keyboard = mac_keyboard
        self.documents = documents
        self.writes = []
        if documents:
            if not mac_keyboard:
                raise ValueError('Document fixture requires a PC desktop.')
            self.fixture_codecs += ('clipboard-v1',)
        self.multiline = []
        self.capture_factory = typing_target
        self.batch = []
        self.attempts = 0
        self.keys.output = self.output
        self.mobile_clipboard = object()  # No OS backend in this fixture.
        self.declined = 0
        self.mouse_packets = []
        self.channels = []

    async def accept_document(self, data, writer, receive, send, authorize, **unused):
        # Only the synthetic macOS target offers a PC clipboard. Authenticate
        # the side channel normally but keep this one-shot sink in memory.
        authorize()
        await send(dict(type='clipboard'))
        request = await receive()
        authorize()
        if (self.writes or set(request) != {'type', 'text'} or request['type'] != 'text'
                or not isinstance(request['text'], str)):
            raise RuntimeError('Unexpected document request.')
        self.writes.append(request['text'])
        await send(dict(type='done'))

    async def _read(self, reader):
        request = await super()._read(reader)
        if request['type'] in ('auth','pc_auth'):
            self.channels.append(request['codec'])
        if request['type'] == 'text' and '\n' in request['text']:
            self.multiline.append(request['text'])
        # Atomic clicks themselves position the synthetic cursor. Count wire
        # movement separately so those positions cannot mask a broken trackpad.
        if request['type'] in MOUSE_COMMANDS:
            self.mouse_packets.append(request.copy())
        return request

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        note = value.get('type') if isinstance(value, dict) else None
        if self.mac_keyboard and note == 'ready' and value.get('codec') == 'adaptive-v4':
            # Change only the announced keyboard target. The authenticated
            # input sink stays the in-memory fixture, never the OS backend.
            features = ['input', 'input-v1', 'keyboard-104-v1']
            if self.documents:
                features.append('clipboard-v1')
            value = dict(value, platform='macos', capabilities=features)
        if note == 'sync_ready':
            raise RuntimeError('Guest clipboard access is never authorized.')
        if note == 'output_result' and self.attempts in (3, 4):
            await asyncio.sleep(1.1)
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if note == 'sync_wait' and self.attempts == 5:
            ticket = self.clipboard_grants.current()
            asyncio.get_running_loop().call_later(1.6, self.decline, ticket)

    def decline(self, ticket):
        if self.clipboard_grants.decide(ticket, allow=False):
            self.declined += 1

    def output(self, content, authorize, cancelled):
        authorize()
        if cancelled():
            raise RuntimeError('Output was interrupted.')
        self.attempts += 1
        if self.attempts in (3, 4, 5):
            plain = content.unicode.decode('utf-16-le')
            if plain != ('手动输出\0' if self.attempts == 5 else '延时确认\0'):
                raise RuntimeError("Unexpected payload from draft")
            if self.attempts == 4:
                self.batch.append(plain)
                return 'copied'
            return 'busy'
        if self.attempts == 1:
            return 'busy'
        if not content.html or '<b>测试</b>' not in fragment(content.html):
            return 'failed'
        self.batch.append(content.unicode.decode('utf-16-le'))
        return 'copied'  # In-memory receipt only. No access to the Windows clipboard.


def check_mouse(host, info):
    if (info.get('pinchOut'), info.get('pinchIn'), info.get('resetZoom')) != ('200', '150', 'true'):
        raise RuntimeError('Local focal zoom and reset did not complete.')
    if host.modes != [True]:
        raise RuntimeError('Local gestures must not reconfigure the host.')

    # The hidden fixture cursor starts at the centre of the 1920 x 1080
    # desktop. Touch coordinates in dp always move two desktop pixels per dp.
    def move(x, y):
        return dict(type='move_abs', x=x, y=y)

    def button(x, y, down, index=1):
        return dict(type='pointer_button', x=x, y=y, button=index, down=down)

    expected = [
        move(1008, 564), button(1008, 564, True), button(1008, 564, False),
        # Pinch-out and staggered release must emit nothing before this swipe.
        move(1032, 572),
        # Pinch-in, lifting the other contact first, and menu reset stay local.
        button(1032, 572, True, 3), button(1032, 572, False, 3),
        dict(type='pointer_wheel', x=1032, y=572, vertical=120, horizontal=0),
        # Holding 180 ms arms the drag. The button goes down before movement.
        button(1032, 572, True), move(1064, 556), button(1064, 556, False),
        # Changing the text target through the live IME sends one final click.
        button(1064, 556, True), button(1064, 556, False),
    ]
    if host.mouse_packets != expected:
        raise RuntimeError('Unexpected mouse packets from Android. '+repr(host.mouse_packets[:15]))
    # The left release and right press bracket both pinches. The only
    # permitted packet between them is the explicit swipe at 200% zoom.
    start = host.mouse_packets.index(button(1008, 564, False)) + 1
    stop = host.mouse_packets.index(button(1032, 572, True, 3))
    zoom_packets = host.mouse_packets[start:stop]
    zoom_packets.remove(move(1032, 572))

    applied = []
    for packet in expected:
        applied.append(move(packet['x'], packet['y']))
        if packet['type'] == 'pointer_button':
            applied.append(dict(type='button', button=packet['button'], down=packet['down']))
        elif packet['type'] == 'pointer_wheel':
            applied.append(dict(type='wheel', vertical=packet['vertical'], horizontal=packet['horizontal']))
    actual = [event for event in host.keys.events if event['type'] in MOUSE_COMMANDS]
    if actual != applied:
        raise RuntimeError('Synthetic input driver did not receive the complete gesture sequence. '+repr(actual[:24]))
    return dict(live_moves=sum(p['type'] == 'move_abs' for p in host.mouse_packets),
                buttons=sum(e['type'] == 'button' for e in actual), wheel=sum(e['type'] == 'wheel' for e in actual),
                pinch_out_percent=int(info['pinchOut']), pinch_in_percent=int(info['pinchIn']),
                reset_zoom=info['resetZoom'] == 'true', pinch_mouse_packets=len(zoom_packets))


def check(host, info):
    if info.get('complete') != 'true' or not host.packets:
        raise RuntimeError('No input fixture receipt.')
    if host.attempts != 5 or host.batch != ['测试草稿追加\0','延时确认\0']:
        raise RuntimeError('Missing or duplicated batch.')
    if host.declined != 1:
        raise RuntimeError('Missing or duplicated clipboard permission request.')
    events = host.keys.events
    if ''.join(e['text'] for e in events if e['type'] == 'text') != '汉字A🙂新':
        raise RuntimeError('Uncommitted, missing or duplicated text.')
    if info.get('holdFeedback') != 'true':
        raise RuntimeError('No hold feedback request before drag.')
    mouse = check_mouse(host, info)
    keys = [(e['code'] & 255, e['down']) for e in events if e['type'] == 'key']
    if keys != [(key, down) for letter in (67,86) for key,down in (
            (162,True),(letter,True),(letter,False),(162,False))]:
        raise RuntimeError('Copy and paste must use the same remote keyboard. '+repr(keys[:10]))
    if any(e['type'] not in ('button','text','wheel','move','move_abs','key') for e in events):
        raise RuntimeError('Unexpected key in fixture.')
    return dict(ime_gap_px=int(info['imeGap']), function_row_px=int(info['keyTop']),
                hold_feedback=True, toolbar_px=int(info['toolbarPx']), launcher_px=int(info['launcherPx']),
                tray_px=[int(info['trayWidthPx']), int(info['trayHeightPx'])],
                editor_height_px=int(info['draftHeight']), voice_height_px=int(info['voiceHeight']), **mouse,
                preview=[int(info['previewWidthPx']), int(info['previewPx'])],
                side_keys=info.get('sideKeys')=='true', focus=info.get('focusDesktop')=='true',
                committed=5, zoom_percent=int(info['zoomPercent']), key_events=len(keys), batches=len(host.batch), declined=host.declined)


def scroll_target(host, pattern):
    from tests.pc_scroll_smoke import Trial
    # Automatic on Windows uses one 24 dp notch. In fine mode the very
    # first event includes the complete distance used to establish intent.
    deltas = {'first': [120], 'slow': [70]+[25]*13, 'fast': [60]+[15]*38,
              'reverse': [60]+[15]*19+[-15]*19}[pattern]
    scene = Trial(1, 0, 4, 10000)
    host.link = scene.link
    host.capture_factory = lambda: scene
    original = host.keys.apply

    def record(event):
        original(event)
        scene.input(event)

    host.keys.apply = record
    top = scene.position(1, [(0, step) for step in deltas])
    stamp = 1
    pixels = scene.page_at(top).crop((96,96,608,192)).tobytes()
    for r, g, b in struct.iter_unpack('BBB', pixels):
        stamp = (31*stamp + (r << 16) + (g << 8) + b) & 0xffffffff
    return scene, deltas, stamp


def scroll_receipt(host, info, setup, pattern, refresh):
    from tests.pc_scroll_smoke import p95, peak_kb
    scene, deltas, _ = setup
    if (info.get('complete') != 'true' or host.modes != [True] or host.attempts
            or host.channels != ['adaptive-v4', 'input-v1'] or not host.feedback
            or any(m['type'] != 'pointer_wheel' or m['horizontal'] for m in host.mouse_packets)
            or [m['vertical'] for m in host.mouse_packets] != deltas
            or [step for _, step in scene.strokes] != deltas):
        mismatches = [(i, x, y) for i, (x, (_, y)) in enumerate(zip(deltas, scene.strokes)) if x != y]
        raise AssertionError(f'Unexpected synthetic {pattern} input: {len(host.mouse_packets)} packets, '
                             f'{len(scene.strokes)} applied, {len(host.feedback)} ACKs, {host.channels}, '
                             f'first differing synthetic steps {mismatches[:4]}')
    start = scene.strokes[0][0]
    end = scene.strokes[-1][0]+3.2
    packets = sorted((t,n) for t,n in host.link.down.delivered if start <= t < end)
    upload = sum(n for t,n in host.link.up.delivered if start <= t < end)
    times = sorted(int(t)/1000 for t in info['scrollUs'].split(','))
    if not times or len(times) >= 120 or int(info['firstUs']) < 0:
        raise AssertionError('Missing first draw or overwritten presentation history')
    stop = int(info['gestureUs'])/1000 + 90
    active = [0, *(t for t in times if t < stop), stop]
    gaps = [b-a for a,b in zip(active,active[1:])]
    return dict(scene=pattern, refresh=refresh, actions=len(deltas), signed=sum(deltas),
                first_ms=round(int(info['firstUs'])/1000, 1), first_250=sum(t < 250 for t in times),
                gap_p95_ms=p95(gaps), max_gap_ms=round(max(gaps), 1),
                sharp_ms=round(int(info['sharpUs'])/1000, 1) if int(info['sharpUs']) >= 0 else None,
                presented=len(times), tls_bytes=sum(n for _,n in packets), tls_up_bytes=upload,
                peak_tls_kB_s=peak_kb(packets))


def check_side_rail(host, info, mac, pointer):
    expected_channels = ['adaptive-v4', 'input-v1'] + (['clipboard-v1'] if host.documents else [])
    if (info.get('surface') != 'side-rail' or info.get('complete') != 'true'
            or info.get('keyboardRoundTrip') != 'true'
            or info.get('macKeyboard') != str(mac).lower() or not host.packets or not host.feedback
            or host.modes != [True] or host.channels != expected_channels
            or host.attempts or (host.mouse_packets and not pointer) or info.get('typingPointer') != pointer):
        raise RuntimeError('Incomplete side-rail input receipt or unexpected channel.')
    keys, text, mouse = [], [], []
    for event in host.keys.events:
        if event['type'] == 'key':
            keys.append((event['code'], event['down']))
        elif event['type'] == 'text' and not keys:
            text.append(event['text'])
        elif pointer and event['type'] in ('move_abs', 'button', 'wheel'):
            mouse.append(event)
        else:
            raise RuntimeError('Unexpected side-rail event or late text.')
    sample = '  甲\t  🙂\n\n乙\n\n\n' + '丙\n\n\n\n\n\n\n\n' * 16 + '丁\n  '
    # The mobile identity sends one text block. A PC session writes a
    # document only after an explicit grant and sends Cmd+V on acknowledgement.
    # Without that grant it must not substitute text or paste a stale document.
    expected_text = '汉字A🙂' + ('' if mac else sample)
    expected_blocks = [sample] if not mac or host.documents else []
    if (''.join(text) != expected_text or host.multiline != expected_blocks or sample.count('\n') != 134
            or host.writes != ([sample] if host.documents else [])):
        counts = [(len(s), s.count('\n'), s.count('\r'), s.count('\t')) for s in text]
        raise RuntimeError(f'Unexpected synthetic IME commits mac={mac} mode={pointer}: '
                           f'(chars,LF,CR,TAB)={counts[:8]} joined={("".join(text) == "汉字A🙂" + sample)}')
    if pointer:
        buttons = [(e['button'], e['down']) for e in mouse if e['type'] == 'button']
        wheel = [e['vertical'] for e in mouse if e['type'] == 'wheel']
        # At 25 dp a known Mac gets a precise delta and Windows a full notch.
        if (buttons != [(1, True), (1, False)] * 4 or len(wheel) != 2
                or not all(123 <= delta <= 127 if mac else delta == 120 for delta in wheel)
                or not any(e['type'] == 'move_abs' for e in mouse)):
            raise RuntimeError(f'Bad synthetic {pointer} input: buttons={buttons[:12]}, wheel={wheel[:6]}')
    # Preserve physical scan codes including the extended Enter and right
    # Control. Cancelling Shift must not send any key or modify the next one.
    chords = [(91 if mac else 0x11d, 0x12e), (0x147,), (0x19c,), (0x19d, 0x11e)]
    if host.documents:
        chords.insert(0, (91, 86))
    expected = [(k, down) for chord in chords for down in (True, False)
                for k in (chord if down else reversed(chord))]
    if keys != expected:
        raise RuntimeError(f'Synthetic physical key sequence mismatch: {keys[:16]}')
    return dict(surface='side-rail', target='mac' if mac else 'windows', pointer=pointer, keyboard_round_trip=True,
                key_events=len(keys), committed=len(''.join(text)), documents=len(host.writes),
                linefeeds=sum(value.count('\n') for value in host.multiline), acks=len(host.feedback))


def cover_frames(folder):
    """Pinned synthetic Apple samples only. Never read a whole directory or take a screenshot."""
    from PIL import Image
    samples = {
        'wake': '6dc4cdabd5b103728a9cd6b7bb24c88a6d4695bcf8d0914414693f5aa235964d',
        'wakeOnly': '57caa06495f80d30fc7a388507c36bc946d57e7d0176b52ab303de9565368179',
        'preparing': 'f49a830e12d8bd9e5520c15953a136dacee2587571c218d71f51795b4ba85067',
        'permission': '02c442b1f47a05a6ccd7cc61849a700be5f009b46ecb6f5c349d19912ce04d53',
        'restricted': '0ebfff5e1f88d1045d9d3ff9687ecd0d0a01f5bfa59e23f557feccd2d4e5953e',
        'retry': '229714a73f40202fafe1856f023fdad71cfa19a0dda920c70551321afe522679',
        'restoring': 'd925a54fbbbf59a206fb3904ca2727a193c91049c9b03d70e9d0a128207375f5',
    }
    frames = []
    for name, digest in samples.items():
        path = folder / f'cover-{name}.jpg'
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024*1024:
            raise ValueError('Expected Apple 77 cover')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('Unrecognized cover')
        frames.append((960, 540, data))
    for width, height in ((960, 540), (1280, 720)):
        buf = io.BytesIO()
        Image.new('RGB', (width, height), (42, 95, 117)).save(buf, 'JPEG')
        frames.append((width, height, buf.getvalue()))
    return frames


class CoverFixture(InputFixture):
    """Mac-style surface changes on the normal PC handshake, with no OS input."""
    def __init__(self, root, covers):
        super().__init__(root)
        self.frames = cover_frames(covers)
        self.timeline = []

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        if typ == b'J' and value.get('type') == 'input_ready':
            # The late lane intentionally waits for the production media ACK.
            deadline = time.perf_counter() + 6
            while not self.feedback:
                if time.perf_counter() >= deadline:
                    raise TimeoutError('Media failed to progress before input')
                await asyncio.sleep(.01)
            await asyncio.sleep(.60)
        await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ == b'J' and value.get('type') in ('ready', 'input_ready', 'state'):
            self.timeline.append((value['type'], time.perf_counter()))

    async def _frames_v2(self, writer, lock, encoder, closing, ready, view):
        from windows.office_adaptive import VIDEO_HEADER
        view.feedback = encoder.policy
        if view.pause is None:
            raise ValueError('Need a desktop with display pause')
        caps = dict(view.pc_ready, platform='macos')
        await self._write(writer, lock, b'J', dict(type='ready', width=960, height=540, fps_limit=60,
                          tile=64, codec='adaptive-v4', **caps),
                          queued=view.split.announced.set if view.split else None)
        for seq, (width, height, data) in enumerate(self.frames, 1):
            view.mode = dict(width=width, height=height, adapted=False, reason='disabled')
            view.pause.displaying = True
            await self._write(writer, lock, b'J', dict(type='state', display=True, **view.mode))
            # Give the UI observer an interval in which no old bitmap may remain.
            await asyncio.sleep(.45)
            body = VIDEO_HEADER.pack(1, 3, seq, width, height, 0, 0, 0, len(data)) + data

            def queued():
                encoder.policy.sent(seq, len(body)+5)
                ready.set()

            await self._write(writer, lock, b'V', body, queued=queued, timing=dict(budget_wait=0., drain=0.))
            while seq in self.issued and not closing.is_set():
                await asyncio.sleep(.01)
            if closing.is_set():
                return
            if seq == 1 and view.split:
                await asyncio.wait_for(view.split.bound.wait(), timeout=6)
            await asyncio.sleep(1.1 if seq == 1 else .55)
        await closing.wait()

    def timings(self):
        if not self.timeline:
            return {}
        base = self.timeline[0][1]
        return dict(first_ack_ms=round((self.feedback[0][0]-base)*1000) if self.feedback else None,
                    input_sent_ms=next((round((t-base)*1000) for label,t in self.timeline
                                        if label=='input_ready'), None), acks=len(self.feedback))


def run(lab, *, rotate=False, rail_only=False, view_only=False, scroll=None, refresh=0,
        keyboard=None, pointer=None, stored=False, covers=None, documents=False):
    if view_only and not (rail_only or covers):
        raise ValueError('View-only verification requires the isolated rotation scenario.')
    if lab.execute('shell','getprop','ro.boot.qemu.avd_name') not in ('HandyPure013', 'HandyPerf014'):
        raise ValueError('Requires a disposable HandyPure013 or HandyPerf014 emulator.')
    if documents and (keyboard != 'mac' or covers or rail_only or view_only or scroll):
        raise ValueError('Document check only applies to the synthetic Mac keyboard.')
    with tempfile.TemporaryDirectory(prefix='handy-input-avd-') as folder, ExitStack() as mocks:
        root = Path(folder)
        key, cert = identity()
        credentials = root / 'credentials'
        credentials.mkdir()
        encoding = serialization.Encoding
        (credentials/'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (credentials/'key.pem').write_bytes(key.private_bytes(encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                              serialization.NoEncryption()))
        public = base64.b64encode(cert.public_bytes(encoding.DER)).decode('ascii')
        peer = {}
        host = CoverFixture(root, covers) if covers else InputFixture(root, mac_keyboard=keyboard == 'mac',
                                                                    documents=documents)
        if documents:
            mocks.enter_context(patch.object(pc_clipboard, 'serve', host.accept_document))
        if scroll:
            setup = scroll_target(host, scroll)
        try:
            if keyboard == 'mac' or covers:
                # Mac controllers use PC authentication. A platform field in
                # the legacy mobile handshake should be rejected, not ignored.
                host.fixture_alpn = pc_pairing.PC_SPLIT_ALPN
                client = lab.instrument('pcIdentity', hostTestPublic=public)['testPcPublic']
                if not re.fullmatch(r'[a-f0-9]{64}', client):
                    raise ValueError('Invalid synthetic peer.')
                peer['testPcPublic'] = client
                # PC consent groups files with clipboard. Only clipboard-v1 is
                # added to this test server, never a file codec or a real sink.
                host.pc_pairs._store({}, client, 'AVD fixture',
                                     pc_pairing.Access(control=not view_only, files=documents, clipboard=documents))
            else:
                der = base64.b64decode(lab.instrument('identity')['testPublic'], validate=True)
                client = x509.load_der_x509_certificate(der)
                if not isinstance(client.public_key(), rsa.RSAPublicKey):
                    raise ValueError('Invalid AVD identity.')
                device = dict(name='AVD fixture', enabled=True, cert=client.public_bytes(encoding.PEM).decode('ascii'))
                (root/'paired-state.json').write_text(json.dumps({'root':{'named_devices':[device]}}), encoding='utf8')
            host.start()
            if host.host != '127.0.0.1' or host.port <= 0:
                raise RuntimeError('Loopback unavailable.')
            lab.execute('reverse','--no-rebind',OFFICE,'tcp:'+str(host.port))
            try:
                if covers:
                    info = lab.instrument('media', mode=4, macCovers='true', readonly=str(view_only).lower(),
                                          hostTestPublic=public, **peer)
                elif scroll:
                    info = lab.instrument('scroll', mode=0, pattern=scroll, refresh=refresh, target=setup[2],
                                          hostTestPublic=public)
                else:
                    touch = dict(typingPointer=pointer, typingStored=str(stored).lower()) if pointer else {}
                    info = lab.instrument('rotation' if rail_only else 'input', mode=4,
                                          readonly=str(view_only).lower(), rotate=str(rotate).lower(),
                                          hostTestPublic=public, **peer, **touch)
            except RuntimeError as exc:
                if covers:
                    raise RuntimeError(f'{exc} view_only={view_only} {host.timings()} {host.events[:8]}') from None
                raise RuntimeError(f'{exc}  Phases: {host.events[:8]}') from None
            finally:
                lab.execute('reverse','--remove',OFFICE)
        finally:
            try:
                host.stop()
            finally:
                if peer and lab.instrument('pcForget', **peer).get('removed') != 'true':
                    raise RuntimeError('Temporary keyboard identity not removed.')
        if covers:
            expected = ['adaptive-v4'] if view_only else ['adaptive-v4', 'input-v1']
            if (info.get('surfaces') != '9' or info.get('retired') != '8' or host.channels != expected
                    or (not view_only and info.get('heldForInput') != 'true')
                    or info.get('readOnly') != str(view_only).lower() or host.modes != [True]
                    or [seq for _, seq, *_ in host.feedback] != list(range(1,10))
                    or host.keys.events or host.mouse_packets or host.attempts):
                raise RuntimeError(f'Cover check failed, view only={view_only}, lanes={host.channels}, '
                                   f'ACK count={len(host.feedback)}')
            return dict(view_only=view_only, surfaces=9, retired=8, **host.timings(),
                        channels=host.channels, inputs=0)
        if scroll:
            return scroll_receipt(host, info, setup, scroll, refresh)
        if (rotate or rail_only) and info.get('rotation') != 'true':
            raise RuntimeError('No round trip rotation')
        if rail_only:
            if (info.get('complete') != 'true' or info.get('readonly') != str(view_only).lower()
                    or not host.packets or not host.feedback):
                raise RuntimeError('No verified frame and round trip rotation receipt.')
            # A desktop with control also authenticates the dedicated input channel.
            expected = ['adaptive-v4'] if view_only else ['adaptive-v4', 'input-v1']
            if (host.channels != expected or host.modes != [True]
                    or host.keys.events or host.mouse_packets or host.attempts):
                raise RuntimeError(f'Rotation verification failed for readonly={view_only}: '
                                   f'channels={host.channels}, commands={dict(host.commands)}, inputs={len(host.keys.events)}, '
                                   f'mouse={len(host.mouse_packets)}, attempts={host.attempts}, roles={host.modes}')
            return dict(view_only=view_only, rotated_twice=True, acknowledgements=len(host.feedback),
                        inputs=len(host.keys.events), configs=host.commands['config'], channels=host.channels)
        if keyboard or info.get('surface') == 'side-rail':
            return dict(rotated=rotate, **check_side_rail(host, info, keyboard == 'mac', pointer))
        return dict(rotated=rotate, portrait_rows=int(info.get("portraitRows", 0)), **check(host, info))


def check_layouts(lab):
    """Check reflow on the detached Android views, including very short split windows."""
    if lab.execute('shell', 'getprop', 'ro.boot.qemu.avd_name') not in ('HandyPure013', 'HandyPerf014'):
        raise ValueError('Requires a disposable HandyPure013 or HandyPerf014 emulator.')
    sizes = ((480, 220), (482, 235), (488, 235), (480, 254), (530, 258),
             (568, 276), (602, 291), (885, 369), (320, 530), (360, 586))
    taps = 0
    for width, height in sizes:
        try:
            result = lab.instrument('homeLayout', widthDp=width, heightDp=height)
            if (result.get('complete') != 'true' or result.get('inputKept') != 'true'
                    or int(result['minTouchDp']) < 48 or int(result['taps']) < 20):
                raise RuntimeError('Missing or undersized touch targets or lost input.')
            taps += int(result['taps'])
        except (RuntimeError, KeyError, ValueError) as error:
            raise RuntimeError(f'Home layout {width}x{height} dp: {error}') from error
    mouse = lab.instrument('mouseLayout')
    if mouse.get('mouseLayouts') != '35':
        raise RuntimeError('Incomplete mouse layout matrix.')
    return dict(homeLayouts=len(sizes), taps=taps, mouseLayouts=35)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial', required=True)
    parser.add_argument('--port','--server-port', type=int, required=True)
    rotation = parser.add_mutually_exclusive_group()
    rotation.add_argument('--rotate', action='store_true')
    rotation.add_argument('--rotation-only', action='store_true', help='Hit the visible rail twice in both desktop roles')
    rotation.add_argument('--desktop-keys', action='store_true',
                          help='Exercise IME and physical keys through the current rail for both keyboard targets')
    rotation.add_argument('--keyboard-touch', action='store_true',
                          help='Fresh test copy only. Verify desktop gestures with both keyboards, peers and modes')
    rotation.add_argument('--scroll', choices=('first','slow','fast','reverse','all'),
                          help='Send two-finger gestures through the installed synthetic desktop')
    rotation.add_argument('--mac-covers', type=Path, help='Apple 77 synthetic cover folder, both desktop roles')
    parser.add_argument('--refresh', type=int, choices=(0,30,60), default=0)
    parser.add_argument('--layouts', action='store_true', help='Also cover home and mouse layout sizes at 340 dpi.')
    args = parser.parse_args()
    lab = Lab(args.serial, args.port)
    results = check_layouts(lab) if args.layouts else {}
    if args.mac_covers:
        results['covers'] = [run(lab, covers=args.mac_covers, view_only=only) for only in (True, False)]
    elif args.scroll:
        patterns = ['first','slow','fast','reverse'] if args.scroll == 'all' else [args.scroll]
        results['scroll'] = [run(lab, scroll=pattern, refresh=args.refresh) for pattern in patterns]
    elif args.rotation_only:
        results['rotation'] = [run(lab, rail_only=True, view_only=only) for only in (False, True)]
    elif args.desktop_keys:
        results['keyboards'] = [run(lab, rotate=True, keyboard=target, documents=allowed)
                                for target, allowed in (('windows',False),('mac',False),('mac',True))]
    elif args.keyboard_touch:
        results['typing'] = []
        for pointer in ('mouse', 'direct'):
            for target in ('windows', 'mac'):
                results['typing'].append(run(lab, keyboard=target, pointer=pointer, stored=bool(results['typing'])))
    else:
        results.update(run(lab, rotate=args.rotate))
    print(json.dumps(results))
