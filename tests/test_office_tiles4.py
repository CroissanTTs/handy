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
