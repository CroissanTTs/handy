"""Headless release smoke test using only constant-color images and a one-off signing key."""
import json


def synthetic_check(result):
    # Explicit build verification only: CPU-generated pixels, no display,
    # input, network, hardware encoder or receiver is created by this branch.
    from PIL import Image
    import av
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from windows import pc_pairing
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
        'size':size,'chunked_rgb':encoder._pack,'device_art':cases,
        'av':av.__version__, 'windows_peer':'signature, h264, tiles'}),encoding='utf-8')
