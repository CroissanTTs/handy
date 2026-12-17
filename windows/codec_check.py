"""Headless release smoke test using only constant-color images and a one-off signing key."""
import json
import re


def synthetic_check(result):
    # Explicit build verification only: CPU-generated pixels, no display,
    # input, network, hardware encoder or receiver is created by this branch.
    from PIL import Image
    import av
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from pathlib import Path
    import sys
    from windows import pc_pairing, pc_share, pc_share_rule, temporary_ui
    from windows.host_ui import BUILD
    directory = (Path(sys._MEIPASS) if getattr(sys, 'frozen', False)
                 else Path(__file__).resolve().parents[1]/'scripts')
    plan = pc_share.plan('10.0.0.1', '10.0.0.2', '11', mode='files', files='read')
    if (plan.seconds != 660 or plan.scope.view or '只读' not in temporary_ui.description(plan)
            or not pc_share_rule.verified((directory/pc_share_rule.SCRIPT).read_bytes())):
        raise RuntimeError('Invalid temporary sharing components')
    from windows import visuals
    from windows.pc_desktop import Decoder
    from windows.office_delta import TileEncoder
    from windows.office_adaptive import VIDEO_HEADER
    from windows.office_video import H264Encoder
    auth = pc_pairing.proof(Ed25519PrivateKey.generate(), '1'*64, 'A'*43, 'adaptive-v3')
    pc_pairing.verify(auth, '1'*64, 'A'*43)
    size = (1920, 1080)
    encoder = H264Encoder(*size)
    decoder = Decoder()
    count = total = 0
    try:
        for value in range(8):
            rgb = (value * 20, 40, 90)
            packet = encoder.encode(Image.new('RGB', size, rgb))
            total += len(packet)
            header = VIDEO_HEADER.pack(1, 3 if not value else 2, value, *size, 0, 0, 0, len(packet))
            image = decoder.decode(b'H', header + packet)[1]
            if image.size == size and all(
                max(abs(a-b) for a, b in zip(image.getpixel(point), rgb)) <= 14
                for point in ((0, 0), (960, 540), (1919, 1079))
            ):
                count += 1
    finally:
        encoder.close()
    # Exercise the frozen mobile encoder across its first refresh. The
    # Android wire parser rejects parameter sets accompanying P slices.
    mobile = H264Encoder(640, 360, fps=12, bitrate=500000, low_bandwidth=True, rolling_refresh=True)
    display = av.CodecContext.create('h264', 'r')
    decoded = 0
    try:
        for index in range(49):
            unit = mobile.encode(Image.new('RGB', (640, 360), (index * 4, 24, 80)))
            types = {nal[0] & 31 for nal in re.findall(rb'\x00\x00\x01(.)', unit, re.S)}
            if (index == 0 and not {5, 7, 8} <= types) or (index and (1 not in types or types & {5, 7, 8})):
                raise RuntimeError('Invalid mobile refresh')
            if index == 48 and 6 not in types:
                raise RuntimeError('Missing mobile recovery point')
            decoded += len(display.decode(av.Packet(unit)))
    finally:
        mobile.close()
    if decoded != 49:
        raise RuntimeError('Synthetic mobile refresh verification failed')
    sample = Image.new('RGB', (128,72), '#224488')
    frame = decoder.decode(b'F', TileEncoder().encode(sample)[0])
    if count != 8 or frame[1].tobytes() != sample.tobytes():
        raise RuntimeError('Synthetic codec verification failed')
    # Catch missing frozen assets without starting a receiver or making a Tk window.
    visuals.masks()
    for mode in ('graphite','ivory'):
        with Image.open(visuals.ART/f'wordmark-{mode}.png') as mark:
            mark.verify()
    cases = 0
    for kind, model in visuals.MODELS.items():
        for finish in model['finishes']:
            for small in (True,False):
                visuals.device_image(kind,finish,small)
            cases += 1
    result.write_text(json.dumps({'synthetic_frames':count,'encoded_bytes':total,
        'size':size,'chunked_rgb':encoder._pack,'device_art':cases,'mobile_refresh_frames':decoded,
        'temporary_share':BUILD,
        'av':av.__version__, 'windows_peer':'signature, h264, tiles'}),encoding='utf-8')
