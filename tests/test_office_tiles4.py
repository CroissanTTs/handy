"""Cross-language v4 pixel and recovery tests. All captures are synthetic."""
import io
from pathlib import Path
import random
import shutil
import struct
import subprocess
import time

import pytest
from PIL import Image, ImageDraw

from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER
from windows.office_delta import HEADER, PATCH, TileEncoder
from tests.test_office_server import service, receive, send, until
from tests.test_office_session_v3 import setup, configured
from tests.test_office_split import authenticate


def mobile(strategy='auto', *, rate=4096, dictionaries=True):
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = True
    encoder.dict_tiles = dictionaries
    encoder.configure_strategy(strategy, rate)
    return encoder


def _clear_base(e, canvas):
    frames = e.encode(canvas, now=0)
    assert frames[0][0] == b'V'
    for i in range(1, 250):
        frames = e.encode(canvas, now=i / 60)
        if not e.lossy:
            assert frames and frames[0][0] == b'F'
            return
    pytest.fail('no full bitmap')


def _movie(base, seed, pos=(64, 128)):
    image = base.copy()
    noise = Image.frombytes('RGB', (320, 192), random.Random(seed).randbytes(320 * 192 * 3))
    image.paste(noise, pos)
    return image


def _packet(e, image, at, expected, version):
    (kind, body), = e.encode(image, now=at)
    assert (kind, body[0]) == (expected, version)
    return body


@pytest.mark.parametrize('compact', [False, True])
def test_mobile_regions_preserve_still_text_until_local_exact_repair(compact):
    e = mobile(rate=1024)
    e.regions = True
    e.configure_strategy('auto', 1024, compact)
    editor = Image.new('RGB', (1280, 720), '#123123')
    ImageDraw.Draw(editor).text((500, 47), 'def still_sharp(): return True', fill='white')
    _clear_base(e, editor)
    try:
        h = struct.Struct('!BBIHHHHB' + ('HH' if compact else '') + 'HHHHI')
        frame = _movie(editor, 40)
        first = _packet(e, frame, 5, b'H', 4 if compact else 3)
        values = h.unpack_from(first)
        assert values[1] == 3 and values[3:5] == editor.size and values[-5:-1] == (64, 128, 320, 192)
        assert values[-1] + h.size == len(first)
        if compact:
            assert values[8:10] == (854, 480)
        # Dense motion on the fast path and one isolated extra pixel outside
        # the sampled grid must both be included in the displayed union.
        frame = _movie(editor, 41)
        frame.putpixel((428, 330), (70, 20, 10))
        second = _packet(e, frame, 5.04, b'H', 4 if compact else 3)
        assert h.unpack_from(second)[-5:-1] == (64, 128, 384, 256)
        frame = _movie(editor, 42)
        third = _packet(e, frame, 5.08, b'H', 4 if compact else 3)
        assert h.unpack_from(third)[-5:-1] == (64, 128, 384, 256)
        assert not e.encode(frame, now=5.2)
        packet = _packet(e, frame, 6.1, b'V', 2)
        header = struct.Struct('!BBIHHHHBHHHHI')
        v = header.unpack_from(packet)
        assert v[1] == 3 and v[3:5] == editor.size and v[-5:-1] == (64, 128, 384, 256)
        assert v[-1] + header.size == len(packet)
        with Image.open(io.BytesIO(packet[header.size:])) as crop:
            assert crop.size == (384, 256)
        # New edits outside the original window cannot be lost or force
        # another reset. All other repairs stay local to the movie.
        changed = frame.copy()
        changed.putpixel((1027, 47), (1, 2, 3))
        coords = []
        for n in range(100):
            patch = _packet(e, changed, 6.2+n/30, b'F', 1)
            offset = HEADER.size
            for _ in range(HEADER.unpack_from(patch)[-1]):
                x, y, w, height, _, length = PATCH.unpack_from(patch, offset)
                coords.append((x, y))
                offset += PATCH.size + length
            assert offset == len(patch)
            if not e.lossy:
                break
        expected = {(x, y) for y in range(128, 384, 64) for x in range(64, 448, 64)}
        assert not e.lossy and set(coords) == expected | {(1024, 0)}
        assert e.previous.tobytes() == changed.tobytes()
    finally:
        e.close()


@pytest.mark.parametrize('opt_in', [False, True])
def test_mobile_regions_require_negotiation_and_retire_on_wide_motion(opt_in):
    e = mobile(rate=1024)
    e.regions = opt_in
    editor = Image.new('RGB', (1000, 586), '#254789')
    _clear_base(e, editor)
    try:
        first = _packet(e, _movie(editor, 41, (680, 394)), 5, b'H', 3 if opt_in else 1)
        if opt_in:
            assert struct.unpack_from('!BBIHHHHBHHHHI', first)[-5:-1] == (640, 384, 360, 202)
        second = _movie(editor, 42, (680, 394))
        second.putpixel((1, 1), (200, 90, 10))
        expanded = _packet(e, second, 5.05, b'H', 1)
        assert expanded[1] == 2  # no decoder restart just to show the complete picture
        third = _movie(second, 43, (680, 394))
        _packet(e, third, 5.1, b'H', 1)
        assert not e.encode(third, now=5.2)
        _packet(e, third, 6.1, b'V', 1)
        e.request_reset()
        _packet(e, third, 6.2, b'V', 1)
        _packet(e, _movie(editor, 44, (680, 394)), 6.24, b'H', 1)
    finally:
        e.close()


def test_mobile_regions_decoder_fallback_does_not_recompress_static_background():
    e = mobile(rate=1024)
    e.regions = True
    e.configure_video(False, decode_failed=True)
    e.request_reset()
    editor = Image.new('RGB', (1280, 720), '#172432')
    _clear_base(e, editor)
    header = struct.Struct('!BBIHHHHBHHHHI')
    try:
        for i in range(6):
            frame = _movie(editor, i)
            packet = _packet(e, frame, 5+i/15, b'V', 2)
            assert header.unpack_from(packet)[-5:-1] == (64, 128, 320, 192)
        # A pending exact edit cannot be lost if fallback motion resumes.
        # One batch cannot contain all of these incompressible tiles.
        changed = frame.copy()
        strip = Image.frombytes('RGB', (64, 256), random.Random(8).randbytes(64*256*3))
        changed.paste(strip, (384, 128))
        _packet(e, changed, 6, b'F', 1)
        assert e._repair.edits
        frame = _movie(changed, 25)
        expanded = _packet(e, frame, 6.1, b'V', 2)
        assert header.unpack_from(expanded)[-5:-1] == (64, 128, 384, 256)
        broad = _movie(frame, 26)
        broad.putpixel((1279, 719), (2, 3, 4))
        _packet(e, broad, 6.2, b'V', 1)
        _packet(e, _movie(broad, 27), 6.3, b'V', 1)
    finally:
        e.close()


def test_mobile_regions_alpn_preserves_old_offers(service):
    import socket
    import ssl
    host, *_, root = service
    setup(host)
    names = ['handy-mobile-regions-v1', 'handy-mobile-edit-v1', 'handy-spatial-v1']
    for index, expected in enumerate(names):
        context = ssl.create_default_context(cafile=str(root/'credentials/cert.pem'))
        context.check_hostname = False
        context.set_alpn_protocols(names[index:])
        with socket.create_connection(('127.0.0.1', host.port), timeout=3) as wire:
            with context.wrap_socket(wire, server_hostname='localhost') as sock:
                assert sock.selected_alpn_protocol() == expected
                authenticate(sock, root, 'adaptive-v4')
                send(sock, configured(role='display', display=True, input=False))
                assert until(sock, 'ready')['codec'] == 'adaptive-v4'


def test_wire_to_android_cache_eviction_odd_edges_and_exact_repair(tmp_path):
    project = Path(__file__).resolve().parents[1]
    jdk = Path('C:/Program Files/Java/jdk-21/bin')
    java = str(jdk/'java.exe') if (jdk/'java.exe').exists() else shutil.which('java')
    javac = str(jdk/'javac.exe') if (jdk/'javac.exe').exists() else shutil.which('javac')
    if not java or not javac:
        pytest.skip('needs a JDK')
    stream = tmp_path/'synthetic.bin'
    rng = random.Random(103)
    image = Image.new('RGB', (133, 79), '#203447')
    from tests.office_workload_benchmark import Settings, Workload
    icon = Workload(Settings(avatar_fps=30), 'coding')
    e = mobile()
    packets = 0
    with stream.open('wb') as f:
        f.write(bytes(4))
        for i in range(342):
            if i == 291:
                e.configure_video(False, decode_failed=True)
                e.policy.reset_delivery()
                e.request_reset()
            draw = ImageDraw.Draw(image)
            x, y = i % 13, i % 7
            tone = rng.randrange(1 << 24)
            draw.ellipse((x, y, 62, 60), fill=tone)
            draw.line((125, 72, 132, 78), fill=tone)
            if i % 19 == 0:
                draw.rectangle((63, 1, 124, 65), fill='#483921')
            # Exercise non-adjacent compression dictionaries on the Java
            # decoder across eviction, recovery and odd tile boundaries.
            if 10 <= i < 289:
                image.paste(icon._avatar(i), (70,8))
            frames = e.encode(image, (i%133,0,True), i/30)
            assert frames and frames[0][0] in (b'F', b'V')
            for kind, packet in frames:
                packets += 1
                f.write(kind + struct.pack('!I',len(packet)) + packet)
                exact = kind == b'F' and not e.lossy and bool(packet[1] & 2)
                f.write(bytes([exact]))
                if exact:
                    f.write(image.tobytes())
        f.seek(0)
        f.write(struct.pack('!I',packets))
    e.close()
    subprocess.run([javac, '-encoding', 'UTF-8', '-d', str(tmp_path),
                    str(project/'tests/java/OfficeDesktopLifecycleTest.java')], cwd=project,
                   check=True, capture_output=True, timeout=50)
    result = subprocess.run([java, '-Dfile.encoding=UTF-8','-cp',str(tmp_path),'OfficeDesktopLifecycleTest', str(stream)],
                            cwd=project, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode('utf8',errors='replace')[-1600:]

    # Exercise genuine AVC headers and JPEG/PNG transitions in the Android
    # parser and software canvas. Two different window bounds hit partial
    # right and bottom tiles, both at native and compact AVC resolution.
    for compact, size in [(False, (1280, 720)), (True, (1314, 734))]:
        _write_region_stream(stream, compact, size)
        result = subprocess.run([java, '-Dfile.encoding=UTF-8', '-cp', str(tmp_path), 'OfficeDesktopLifecycleTest',
                                 '--regions', str(stream)], cwd=project, capture_output=True, timeout=60)
        assert result.returncode == 0, result.stderr.decode('utf8', errors='replace')[-1600:]


def _write_region_stream(path, compact, size):
    encoder = mobile(rate=1024)
    encoder.regions = True
    encoder.configure_strategy('auto', 1024, compact)
    editor = Image.new('RGB', size, '#152438')
    ImageDraw.Draw(editor).text((65, 23), 'Stable text should stay exact.', fill='white')
    count = 0
    try:
        with path.open('wb') as out:
            out.write(bytes(4))

            def feed(image, at):
                nonlocal count
                for kind, payload in encoder.encode(image, now=at):
                    count += 1
                    exact = kind == b'F' and not encoder.lossy and bool(payload[1] & 2)
                    out.write(kind + struct.pack('!I', len(payload)) + payload + bytes([exact]))
                    if exact:
                        out.write(image.tobytes())

            for i in range(100):
                feed(editor, i/30)
                if not encoder.lossy:
                    break
            assert not encoder.lossy
            for i in range(3):
                image = _movie(editor, i, (size[0]-320, size[1]-192))
                feed(image, 4+i/30)
            feed(image, 4.2)
            feed(image, 5.1)
            edited = image.copy()
            edited.putpixel((65, 27), (1, 7, 9))
            for i in range(100):
                feed(edited, 5.2+i/30)
                if not encoder.lossy:
                    break
            assert not encoder.lossy
            # Lose the hardware decoder and then return to a moving window.
            encoder.configure_video(False, decode_failed=True)
            encoder.request_reset()
            for i in range(100):
                feed(editor, 10+i/30)
                if not encoder.lossy:
                    break
            assert not encoder.lossy
            for i in range(3):
                updated = _movie(editor, 3+i)
                feed(updated, 14+i/15)
            for i in range(100):
                feed(updated, 14.5+i/30)
                if not encoder.lossy:
                    break
            assert not encoder.lossy
            out.seek(0)
            out.write(struct.pack('!I', count))
    finally:
        encoder.close()


def test_legacy_desktop_does_not_receive_v4_patch_frames():
    image = Image.new('RGB',(99,65),'white')
    for allowed in [True, False]:
        tiles = TileEncoder()
        tiles.dictionary = allowed
        tiles.encode(image)
        next_image = image.copy()
        next_image.putpixel((65,2),(1,2,3))
        packet, = tiles.encode(next_image,trim_tiles=True)
        _,_,w,h,cid,length = PATCH.unpack_from(packet,HEADER.size)
        assert (w,h)==(1,1) and length
        assert cid >> 16 == (257 if allowed else 0)


@pytest.mark.parametrize('value',[True,None,'dict-v2',{},1])
def test_negotiation_rejects_unknown_optional_extension(service,value):
    receiver, connect, *_, root = service
    setup(receiver)
    with connect() as sock:
        authenticate(sock,root,'adaptive-v4')
        send(sock, configured(role='display', display=True, input=True, tile_codec=value))
        assert until(sock,'error')['code']==-1


def test_lost_hardware_decoder_gets_independent_bound_visual_not_megabytes():
    image = Image.frombytes('RGB',(1920,1080),random.Random(98).randbytes(1920*1080*3))
    e=mobile(rate=1024)
    e.policy.sent(1,51200,0)
    e.sequence = 1
    e.configure_video(False,decode_failed=True)
    e.request_reset()
    e.policy.reset_delivery()
    try:
        assert e.policy.can_capture(20)
        (kind,payload),=e.encode(image, now=20)
        assert kind == b'V' and len(payload)<=49152
        assert VIDEO_HEADER.unpack_from(payload)[1:5] == (3,2,1920,1080)
        assert e.lossy and e._repair
        (kind,repair),=e.encode(image, now=20.04)
        assert kind == b'F' and repair[1] == 2 and HEADER.unpack_from(repair)[-2] == 0
        assert len(repair)<25000
    finally:
        e.close()


@pytest.mark.parametrize("rate", [1024, 4096])
def test_mobile_sparse_edits_under_pressure_do_not_switch_to_video(rate):
    # A slow initial display ACK need not turn a small spinner or caret into
    # a full-screen video. Current tiles can overtake the progressive repair.
    image = Image.new("RGB", (1280, 720), "#253141")
    encoder = mobile(rate=rate)
    try:
        [(kind, body)] = encoder.encode(image, now=0)
        assert kind == b'V' and encoder._repair is not None
        encoder.policy.sent(encoder.sequence, len(body), now=.01, preview=True)
        assert encoder.policy.ack(encoder.sequence, now=1.6)
        assert encoder.policy.constrained()
        for i in range(5):
            image.putpixel((250+i, 560), (80, 130, 210))
            image.putpixel((1180-i, 20), (120, 190, 240))
            [(kind, pixels)] = encoder.encode(image, (30+i,15,True), now=1.65+i/12)
            assert kind == b'F' and len(pixels) < 16384
            assert encoder.video_encoder is None
        # Expensive real motion still switches while the connection is slow.
        image = Image.frombytes('RGB', image.size, random.Random(94).randbytes(1280*720*3))
        [(kind, body)] = encoder.encode(image, now=2.2)
        assert kind == b'H' and body[1] == 3
    finally:
        encoder.close()


def test_delayed_code_repair_with_separated_typing_and_avatar_stays_incremental():
    from tests.office_workload_benchmark import Settings, Workload
    desktop = Workload(Settings(), 'coding')
    encoder = mobile()
    try:
        initial, cursor = desktop.frame(28)
        [(kind, preview)] = encoder.encode(initial, cursor, now=0)
        assert kind == b'V' and encoder._repair is not None
        screen, cursor = desktop.frame(54)
        frames = encoder.encode(screen, cursor, now=.87)
        assert len(frames) == 1
        kind, partial = frames[0]
        assert kind == b'F' and not (partial[1] & 1)
        assert HEADER.unpack_from(partial)[-2] == 0
        assert encoder._repair is not None
    finally:
        encoder.close()


def test_a_busy_editor_cannot_starve_quiet_tiles_during_mobile_repair():
    from windows.office_delta import FrameChange, TileRepair
    from tests.test_office_delta import Decoder

    # Each strip has high detail. Even one tile will fill the byte target.
    rng = random.Random(576)
    size = (384, 128)
    old = Image.frombytes('RGB', size, rng.randbytes(size[0]*size[1]*3))
    tiles = TileEncoder()
    repair = TileRepair(size)
    viewer = Decoder()
    viewer.image = Image.new('RGB', size)
    target = 1024
    for i in range(60):
        page = old.copy()
        page.paste((i, 4, 5), (0, 0, 192, 1))
        body, done = repair.next_batch(tiles, page, FrameChange(old, page), (2, 2, True),
                                       target, refine_edits=True)
        assert not done and HEADER.unpack_from(body)[-2:] == (0, 1)
        assert len(body) <= target + 13000
        viewer.apply([body])
        if i == 0:
            assert viewer.image.getpixel((0, 0)) == (0, 4, 5)
        old = page
    assert not repair.background
    assert viewer.image.crop((0, 64, 384, 128)).tobytes() == page.crop((0, 64, 384, 128)).tobytes()
    for _ in range(3):
        body, done = repair.next_batch(tiles, page, FrameChange(page, page), (2, 2, True),
                                       target, refine_edits=True)
        viewer.apply([body])
        if done:
            break
    assert done and viewer.image.tobytes() == page.tobytes()


@pytest.mark.parametrize('reason', ['first_frame', 'sparse_motion'])
def test_text_preview_uses_remaining_budget_to_preserve_strokes(reason):
    from PIL import ImageChops, ImageStat
    # Synthetic strokes, independent of installed fonts. A full-chroma
    # preview would exceed the budget, a sharper optimized JPEG fits.
    image = Image.new('RGB', (1920, 1080), '#192331')
    for y in range(75, 1060, 24):
        for i in range(0, 240, 12):
            x = 88+i
            image.paste('#bae1fd', (x, y, x+2, y+14))
            image.paste('#f9ce8b', (x+3, y+i%5, x+9, y+i%5+2))
    e = mobile(rate=1024)
    try:
        original = e._startup_jpeg(image)
        [(kind, payload)] = e._preview(image, (8, 8, True), reason)
        assert kind == b'V' and len(payload) <= 65536 + 1024*125//4
        assert VIDEO_HEADER.unpack_from(payload)[3:5] == image.size
        def error(buf):
            decoded = Image.open(io.BytesIO(buf)).convert('L')
            mask = (88, 75, 328, 1060)
            return ImageStat.Stat(ImageChops.difference(
                image.crop(mask).convert('L'), decoded.crop(mask))).rms[0]
        assert error(payload[VIDEO_HEADER.size:]) < .82 * error(original)
    finally:
        e.close()
