"""Offline A-011 pixel masks. Uses the mobile encoder and a test-only compositor.

Run python -m tests.pc_region_probe. Never opens a peer, reads a screen, or
enables new messages on a PC connection. Compares source and decoded RGB at
desktop resolution, before any user interface scaling.
"""
import hashlib
import json
from math import prod

from PIL import ImageChops

from tests.office_workload_benchmark import Settings, Workload
from windows.office_adaptive import AdaptiveEncoder, REGION_HEADER, VIDEO_HEADER
from windows.office_delta import FrameChange
from windows.pc_client import PeerError
from windows.pc_desktop import Decoder


SIZE = (1920, 1080)
CLIP = (853, 360, 1493, 720)
ALIGNED = (832, 320, 1536, 768)


def outside(pixels, rect):
    # 'pixels' is a nonzero mask for any channel mismatch. All boxes use
    # exclusive right/bottom so the first pixel outside is always counted.
    def changed(mask):
        return prod(mask.size) - mask.histogram()[0]
    return changed(pixels) - changed(pixels.crop(rect))


def compare(source, composite, box):
    r, g, b = ImageChops.difference(source, composite).split()
    any_rgb = ImageChops.lighter(r, ImageChops.lighter(g, b))
    return [outside(any_rgb, rect) for rect in (CLIP, ALIGNED, box)]


def composite(decoder, kind, body, precise, dirty):
    """Interpret only this probe's known H3/V2. Ordinary PC must reject them."""
    assert kind in (b'H', b'V')
    try:
        Decoder(dict_tiles=True).decode(kind, body)
    except PeerError:
        pass
    else:
        raise AssertionError('Unnegotiated PC accepted regional media')
    version, flags, seq, w, h, x, y, visible, l, t, rw, rh, length = REGION_HEADER.unpack_from(body)
    assert REGION_HEADER.size == 27 and length == len(body) - REGION_HEADER.size
    movie = kind == b'H'
    if movie:
        assert version == 3 and flags in (2, 3)
    else:
        assert version == 2 and flags == 3
    assert (w, h) == SIZE and decoder.snapshot.size == SIZE and decoder.partial is None
    assert visible == 1 and (x, y) == (w//2, h//2)
    box = (l, t, l + rw, t + rh)
    assert box == ALIGNED
    base = decoder.snapshot.copy()
    # H3 decodes the whole frame before applying the mask, V2 only the crop.
    width, height = SIZE if movie else (rw, rh)
    full = VIDEO_HEADER.pack(1, flags, seq, width, height, 0, 0, 0, length)
    _, picture, _ = decoder.decode(kind, full + body[REGION_HEADER.size:])
    patch = picture.crop(box) if movie else picture
    base.paste(patch, (l, t))
    # Counterfactual: the sender supplies an additional pixel-exact clip.
    # This rectangle is not present in H3/V2. Never infer it from lossy RGB.
    left, top, right, bottom = dirty
    assert l <= left < right <= l+rw and t <= top < bottom <= t+rh
    precise.paste(patch.crop((left-l, top-t, right-l, bottom-t)), (left, top))
    decoder.canvas = decoder.snapshot = base
    decoder._native_frame = None
    assert not decoder.tiles and not decoder._dictionaries
    return box


def measure():
    scene = Workload(Settings(size=SIZE, window=(640, 360), seed=12), 'video-window')
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.regions = encoder.dict_tiles = True
    encoder.configure_strategy('auto', 4096)
    decoder = Decoder(dict_tiles=True)
    report = {'outside_pixels': [prod(SIZE) - (r-l)*(b-t) for l, t, r, b in (CLIP, ALIGNED)],
              'base_rgb_sha256': hashlib.sha256(scene.base.tobytes()).hexdigest()}
    assert report['outside_pixels'] == [1843200, 1758208]
    try:
        for n in range(250):
            for packet in encoder.encode(scene.base, now=n/60):
                decoder.decode(*packet)
            if not encoder.lossy:
                break
        assert not encoder.lossy and scene.base.tobytes() == decoder.snapshot.tobytes()
        # Keep a source-side, monotonically growing union of exact pixel edits.
        precise, previous, dirty = decoder.snapshot.copy(), scene.base, None
        frames = []
        for n in range(8):
            image, cursor = scene.frame(n)
            (kind, body), = encoder.encode(image, cursor, now=5+n/30)
            assert kind == b'H'
            delta = FrameChange(previous, image).box
            if dirty is not None:
                delta = (min(dirty[0], delta[0]), min(dirty[1], delta[1]),
                         max(dirty[2], delta[2]), max(dirty[3], delta[3]))
            dirty, previous = delta, image
            assert dirty == CLIP
            mask = composite(decoder, kind, body, precise, dirty)
            assert compare(image, precise, dirty) == [0, 0, 0]
            counts = compare(image, decoder.snapshot, mask)
            assert counts[1:] == [0, 0]
            frames.append(counts)
        report['H3_mismatches'] = frames
        report['advertised_box'] = mask
        # Hold the last picture long enough to receive the regional JPEG, then
        # apply actual wire F packets to the same base, including dict-v1.
        assert not encoder.encode(image, cursor, now=5.3)
        (kind, body), = encoder.encode(image, cursor, now=6.5)
        assert kind == b'V'
        mask = composite(decoder, kind, body, precise, dirty)
        assert compare(image, precise, dirty) == [0, 0, 0]
        report['experimental_clip'] = dirty
        report['experimental_outside_errors'] = 0
        report['V2_mismatches'] = compare(image, decoder.snapshot, mask)
        assert report['V2_mismatches'][1:] == [0, 0]
        for n in range(250):
            for kind, body in encoder.encode(image, cursor, now=6.6+n/30):
                assert kind == b'F'
                decoder.decode(kind, body)
            if not encoder.lossy:
                break
        assert not encoder.lossy and decoder.partial is None
        assert decoder.snapshot.tobytes() == image.tobytes()
        report['repaired_rgb_pixels'] = prod(SIZE)
        return report
    finally:
        encoder.close()


if __name__ == '__main__':
    print(json.dumps(measure(), sort_keys=True))
