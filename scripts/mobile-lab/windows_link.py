"""Hidden mobile UI against an isolated reviewed Windows PC endpoint on macOS."""
import asyncio
from copy import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from bridge import Bridge
from build import ROOT, check_output_dir
from hidden import check_evidence, finish, SIZES
from windows_clock import match_pair, Source, temporary_peer


def key_chord(modifier, key):
    return [dict(type='key', code=code, down=down)
            for code, down in [(modifier, True), (key, True), (key, False), (modifier, False)]]


# Ctrl+C from a saved physical shortcut, then the target's semantic Paste.
NATIVE_PASTE = key_chord(0x11d, 0x12e) + key_chord(17, 86)


def validate_events(events):
    expected = [dict(type='key', code=code, down=down)
                for code, down in [(17, True), (67, True), (67, False), (17, False),
                                   (18, True), (9, True), (9, False), (18, False),
                                   *((key, state) for key in (0x11d, 0x12a, 0x138, 91, 0x19d, 0x136, 0x1b8, 92)
                                     for state in (True, False)),
                                   (0x11d, True), (92, True), (0x11d, False),
                                   (0x12f, True), (0x12f, False),
                                   (0x101, True), (0x101, False), (92, False),
                                   (0x12a, True), (0x101, True), (0x101, False), (0x12a, False)]]
    # The 1920 x 1080 fixture hides its cursor. In desktop mouse mode the
    # first swipe starts at the frame centre and is sent as an absolute
    # pixel, so an older host cursor cannot reverse the next slow swipe.
    expected.append(dict(type='move_abs', x=1920 // 2 + 14, y=1080 // 2 - 7))
    for button in (1, 3, 1):
        expected.append(dict(type='text', text='Handy 端侧合成校验'))
        for down in (True, False):
            expected.extend((dict(type='move_abs', x=32, y=32), dict(type='button', button=button, down=down)))
    if events != expected:
        # A synthetic session must reject extra keys as well as missing keys.
        # Never include text payloads or other connection data in a failure.
        def describe(event):
            if not event:
                return "end"
            return {k: event[k] for k in ('type', 'code', 'down', 'button', 'x', 'y', 'dx', 'dy') if k in event}
        index = next((i for i, pair in enumerate(zip(events, expected)) if pair[0] != pair[1]),
                     min(len(events), len(expected)))
        actual = describe(events[index] if index < len(events) else None)
        wanted = describe(expected[index] if index < len(expected) else None)
        raise ValueError(f'Synthetic input event {index}, received {actual}, expected {wanted} '
                         f'({len(events)} events, expected {len(expected)})')


def observe(endpoint, source, *, short_writes=None):
    receiver, _, _, captures, inputs, _, _ = endpoint
    auth, settings, acks = [], [], []
    original_read = receiver._read

    async def read(reader):
        message = await original_read(reader)
        if message['type'] == 'pc_auth':
            auth.append(message['codec'])
        elif message['type'] == 'clipboard_write' and short_writes is not None:
            short_writes.append(message['id'])
        elif message['type'] == 'config':
            settings.append([message.get(k) for k in ('role', 'strategy', 'rate_kbps', 'tile_codec')])
        elif message['type'] == 'ack':
            acks.append(len(settings))
        return message

    def capture():
        # Independent clock per desktop, with the marker preserved by the peer.
        current = copy(source)
        original = current.read

        async def draw():
            image, cursor = await original()
            released = [m['button'] for target in inputs for m in target.events
                        if m['type'] == 'button' and not m['down']]
            color = {1: '#ff0000', 3: '#00ff00'}[released[-1]] if released else '#0000ff'
            image.paste(color, (0, 0, 64, 64))
            return image, cursor

        current.read = draw
        captures.append(current)
        return current

    receiver._read = read
    receiver.capture_factory = capture
    return auth, settings, acks


async def connect(binary, endpoint, shape, rtt, kbps, *, default_scope=False, paste_trace=None):
    paste = paste_trace is not None
    receiver, _, _, _, _, _, case = endpoint
    nonce = str(uuid4())
    mobile = case/nonce
    leaf = hashlib.sha256((case/'host.der').read_bytes()).hexdigest()
    async with Bridge(receiver.port, rtt, kbps) as bridge:
        env = dict(os.environ, LAB_NONCE=nonce, LAB_LEAF=leaf, LAB_PORT=str(bridge.local),
                   LAB_CASE=shape, LAB_RUN=str(case), LAB_WINDOWS='1', LAB_DEFAULT_SCOPE=str(int(default_scope)),
                   LAB_PASTE=str(int(paste)))
        # This fixture always expects LabPaste.button (long), provider (short), then one rejection.
        env.pop('LAB_PASTE_TEXT', None)
        env.pop('LAB_PASTE_JOIN', None)
        client = await asyncio.create_subprocess_exec(binary, env=env)
        try:
            if paste:
                from windows.pc_pairing import Access
                await match_pair(endpoint, client, nonce, mobile/'proof',
                                 access=Access(control=True, files=True, clipboard=True))
                # Wait for the real split input stream, not a fixed sleep.
                for _ in range(600):
                    if client.returncode is not None:
                        raise ValueError('Mobile client exited before the two paste receipts')
                    if paste_trace.hold is not None and not (mobile/'parked').exists():
                        (mobile/'parked').touch()
                    events = [event for target in endpoint[4] for event in target.events]
                    if len(events) == len(NATIVE_PASTE) and not (mobile/'native').exists():
                        if events != NATIVE_PASTE:
                            raise ValueError('Windows copy and native paste keys out of order')
                        (mobile/'native').touch()
                    received = len(events) - len(NATIVE_PASTE)
                    if received == 4 and not (mobile/'first').exists():
                        (mobile/'first').touch()
                    if received >= 8:
                        (mobile/'pasted').touch()
                        break
                    await asyncio.sleep(.03)
                else:
                    raise ValueError('Missing Windows Ctrl+V after clipboard receipts')
                if await asyncio.wait_for(client.wait(), timeout=10):
                    raise ValueError('Mobile failure path was not handled')
                return json.loads((mobile/'mobile.json').read_text()), bridge.count
            if default_scope:
                # The RC 8 approval form uses Access(), unlike the legacy
                # test-pattern approval API which grants keyboard and mouse.
                from windows.pc_pairing import Access
                await match_pair(endpoint, client, nonce, mobile/'proof', access=Access())
                if await asyncio.wait_for(client.wait(), timeout=30):
                    raise ValueError('Windows default view-only authorization was not explained')
                return json.loads((mobile/'mobile.json').read_text()), bridge.count
            await match_pair(endpoint, client, nonce, mobile/'proof')
            for _ in range(800):
                if client.returncode is not None:
                    raise ValueError('Hidden PC client ended before recovery')
                if (mobile/'interrupt').is_file():
                    if len(bridge.writers) != 4 or bridge.count != 3:
                        raise ValueError('Expected two active desktop and input streams')
                    bridge.interrupt()
                    break
                await asyncio.sleep(.03)
            else:
                raise ValueError('Missing synthetic interruption')
            if await asyncio.wait_for(client.wait(), timeout=40):
                raise ValueError('Hidden PC recovery failed')
        finally:
            await finish(client)
    if bridge.failed or not bridge.up.delivered or not bridge.down.delivered:
        raise ValueError('Incomplete PC transport')
    return json.loads((mobile/'mobile.json').read_text()), bridge.count


def measure(binary, case, service, source, shape, rtt, kbps, *, fence_delay):
    with temporary_peer(case, service) as endpoint:
        auth, settings, acks = observe(endpoint, source)
        trace = None
        if os.environ.get('HANDY_PC_RC12_FIXTURE') == '1':
            from scripts.apple_pause_trace import PauseTrace
            trace = PauseTrace(endpoint[0], endpoint[3], delay=fence_delay)
        payload, streams = asyncio.run(connect(binary, endpoint, shape, rtt, kbps))
    _, _, _, captures, inputs, _, _ = endpoint
    pauses = 0
    if trace:
        if payload.get('displayPause') is not True:
            raise ValueError('Windows did not negotiate display pause')
        pauses = len(trace.intervals)
        # Reopening in the background may reach the host before activation.
        if pauses not in (3, 4):
            raise ValueError('Missing overlay, background or tab pause or unexpected extra interruption')
        trace.check_return(pauses)
    if (auth != ['pair'] + ['adaptive-v4', 'input-v1']*3 or set(acks) != {1, 2, 3}
            or settings != [['display', 'auto', 4096, 'dict-v1']]*3
            or len(captures) != 3+pauses or not all(c.closed for c in captures)):
        raise ValueError('Missing pinned sessions, split input, capture or acknowledgment evidence')
    events = [value for target in inputs for value in target.events]
    validate_events(events)
    host = dict(reviews=auth.count('pair'), pairs=auth.count('pair'), streams=len(settings), ack=acks,
                texts=sum(e['type'] == 'text' for e in events),
                clicks=sum(e['type'] == 'button' and not e['down'] for e in events), incorrect=0)
    print(check_evidence(shape, host, payload, streams, platform='windows'), flush=True)
    print(f'Hidden Windows PC {shape} {rtt} ms / {kbps} kbps passed, one pair, three desktops, '
          'three input channels, Ctrl+C, Alt+Tab, independent left/right keys, '
          f'movement, three clicks, three texts and no extra input, {pauses} negotiated pauses, '
          f'added input delay {int(1000 * fence_delay)} ms', flush=True)


def check_paste(binary, service, folder, shape, *, paste_input=False):
    from tests.test_office_server import FakeCapture
    from unittest.mock import patch
    from windows import pc_clipboard

    writes = []
    chord = key_chord(17, 86)
    # Keep these byte-identical to LabPaste in LabShared.swift.
    samples = ['\n  Handy 中🙂  \r\n\r\n\tsecond   line　e\u0301  \n\n\n' * 240,
               '\t   virtual 键盘  \n\n\n\n\n\n\n\n  末尾   \t\n', 'not committed']

    def exchange(value=None):
        # No reads, file objects, styled writes or OS clipboard operations.
        if value is None or len(writes) >= len(samples) or value != samples[len(writes)]:
            raise ValueError('Unexpected synthetic paste')
        if sum(len(t.events) for t in endpoint[4]) != len(NATIVE_PASTE) + len(writes) * len(chord):
            raise ValueError('Paste before receipt or overlapping operations')
        writes.append(value)
        if len(writes) == 3:
            raise OSError('Synthetic write failure')

    with patch.object(pc_clipboard, 'clipboard', exchange), patch.object(
            pc_clipboard, '_write_styled', side_effect=ValueError('Only plain text in this fixture')):
        with temporary_peer(folder, service) as endpoint:
            short_writes = []
            if paste_input:
                # Only the disposable FakeInput service with the memory clipboard above.
                endpoint[0]._input_clipboard_enabled = True
                endpoint[0]._desktop_available = lambda: True
            auth, settings, acks = observe(endpoint, FakeCapture(), short_writes=short_writes)
            from scripts.apple_pause_trace import PauseTrace
            trace = PauseTrace(endpoint[0], endpoint[3])
            payload, streams = asyncio.run(connect(binary, endpoint, shape, 4, 10000, paste_trace=trace))
            trace.check_return()
    events = [event for target in endpoint[4] for event in target.events]
    inline = 2 if paste_input else 0
    if (auth != ['pair', 'adaptive-v4', 'input-v1'] + ['clipboard-v1'] * (3 - inline) or not acks
            or len(short_writes) != inline or len(set(short_writes)) != inline
            or len(settings) != 1 or streams != 6 - inline or writes != samples or events != NATIVE_PASTE + chord*2
            or payload != {'confirmed': 2, 'rejected': 1, 'resumed': True}):
        raise ValueError('Expected one native paste followed by two confirmed mobile pastes')
    print(f'Hidden {shape} / Windows: native Ctrl+C then Ctrl+V, resumed, 2 confirmed mobile pastes, 1 rejected, '
          f'{inline} input clipboard requests', flush=True)


def run_suite(binary, service, *, paste_only=False, paste_input=False, return_timing=False):
    from field_source import native_assets
    tmp = ROOT/'.tmp'
    tmp.mkdir(exist_ok=True)
    if tmp.resolve() != tmp:
        raise ValueError('Private lab must be local')
    with (tmp/'mobile-lab.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=tmp, prefix='mobile-lab-') as directory:
            root = check_output_dir(directory)
            if paste_only:
                for shape in SIZES:
                    with tempfile.TemporaryDirectory(dir=root, prefix='case-') as folder:
                        check_paste(binary, service, Path(folder), shape, paste_input=paste_input)
                return
            native_assets(root)
            source = Source(root, 30)
            if os.environ.get('HANDY_GUEST_FIXTURE') == '1':
                with tempfile.TemporaryDirectory(dir=root, prefix='case-') as folder:
                    with temporary_peer(Path(folder), service) as endpoint:
                        auth, _, acks = observe(endpoint, source)
                        result, count = asyncio.run(connect(binary, endpoint, 'pad', 4, 10000, default_scope=True))
                    if (result != {'readOnly': True} or count != 2 or auth != ['pair', 'adaptive-v4']
                            or not acks or any(target.events for target in endpoint[4])):
                        raise ValueError('Unexpected input or transport in a view-only PC session')
                    print('Windows view-only grant: visible explanation, no input channel or events', flush=True)
            for rtt, kbps in ((4, 10000), (180, 1600)):
                for shape in SIZES:
                    with tempfile.TemporaryDirectory(dir=root, prefix='case-') as folder:
                        measure(binary, Path(folder), service, source, shape, rtt, kbps,
                                fence_delay=0 if return_timing else .12)
