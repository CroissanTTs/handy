"""Verify real Android views against an isolated, fully synthetic loopback session."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from tests.office_emulator_benchmark import Capture, Lab, Loopback, OFFICE
from tests.test_office_server import identity
from tests.test_mobile_paste import fragment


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

    def __init__(self, root):
        super().__init__(root, 'static', fixed_pointer=True)
        self.capture_factory = typing_target
        self.batch = []
        self.attempts = 0
        self.keys.output = self.output
        self.mobile_clipboard = object()  # No OS backend in this fixture.
        self.declined = 0
        self.mouse_packets = []
        self.channels = []

    async def _read(self, reader):
        request = await super()._read(reader)
        if request['type'] == 'auth':
            self.channels.append(request['codec'])
        # Atomic clicks themselves position the synthetic cursor. Count wire
        # movement separately so those positions cannot mask a broken trackpad.
        if request['type'] in MOUSE_COMMANDS:
            self.mouse_packets.append(request.copy())
        return request

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        note = value.get('type') if isinstance(value, dict) else None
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


def run(lab, *, rotate=False, rail_only=False, view_only=False):
    if view_only and not rail_only:
        raise ValueError('View-only verification requires the isolated rotation scenario.')
    if lab.execute('shell','getprop','ro.boot.qemu.avd_name') not in ('HandyPure013', 'HandyPerf014'):
        raise ValueError('Requires a disposable HandyPure013 or HandyPerf014 emulator.')
    with tempfile.TemporaryDirectory(prefix='handy-input-avd-') as folder:
        root = Path(folder)
        key, cert = identity()
        credentials = root / 'credentials'
        credentials.mkdir()
        encoding = serialization.Encoding
        (credentials/'cert.pem').write_bytes(cert.public_bytes(encoding.PEM))
        (credentials/'key.pem').write_bytes(key.private_bytes(encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                              serialization.NoEncryption()))
        der = base64.b64decode(lab.instrument('identity')['testPublic'], validate=True)
        client = x509.load_der_x509_certificate(der)
        if not isinstance(client.public_key(), rsa.RSAPublicKey):
            raise ValueError('Invalid AVD identity.')
        device = dict(name='AVD fixture', enabled=True, cert=client.public_bytes(encoding.PEM).decode('ascii'))
        (root/'paired-state.json').write_text(json.dumps({'root':{'named_devices':[device]}}), encoding='utf8')
        host = InputFixture(root)
        try:
            host.start()
            if host.host != '127.0.0.1' or host.port <= 0:
                raise RuntimeError('Loopback unavailable.')
            lab.execute('reverse','--no-rebind',OFFICE,'tcp:'+str(host.port))
            try:
                info = lab.instrument('rotation' if rail_only else 'input', mode=4,
                                      readonly=str(view_only).lower(), rotate=str(rotate).lower(),
                                      hostTestPublic=base64.b64encode(cert.public_bytes(encoding.DER)).decode('ascii'))
            except RuntimeError as exc:
                raise RuntimeError(f'{exc}  Phases: {host.events[:8]}') from None
            finally:
                lab.execute('reverse','--remove',OFFICE)
        finally:
            host.stop()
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
    if mouse.get('mouseLayouts') != '30':
        raise RuntimeError('Incomplete mouse layout matrix.')
    return dict(homeLayouts=len(sizes), taps=taps, mouseLayouts=30)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial', required=True)
    parser.add_argument('--port','--server-port', type=int, required=True)
    rotation = parser.add_mutually_exclusive_group()
    rotation.add_argument('--rotate', action='store_true')
    rotation.add_argument('--rotation-only', action='store_true', help='Hit the visible rail twice in both desktop roles')
    parser.add_argument('--layouts', action='store_true', help='Also cover home and mouse layout sizes at 340 dpi.')
    args = parser.parse_args()
    lab = Lab(args.serial, args.port)
    results = check_layouts(lab) if args.layouts else {}
    if args.rotation_only:
        results['rotation'] = [run(lab, rail_only=True, view_only=only) for only in (False, True)]
    else:
        results.update(run(lab, rotate=args.rotate))
    print(json.dumps(results))
