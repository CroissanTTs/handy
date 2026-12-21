"""Offline A-059 desktop slide, based on MacTestPicture.scrolling in Apple 80.

Use python -m tests.pc_switch_smoke. Add --apple81 for the 24 updates with
stationary rails and moving title marks. This is a media byte comparison under
a synthetic 10 ms presentation ACK. Compute a common 60 Hz byte charge from
the media envelope (including its five-byte header). No capture, rendering
or TLS time is modeled. Also report repair bytes and verify exact pixels.
No desktop, network, keyboard, credentials, or client state is used.
"""
import argparse
import json

from PIL import Image, ImageChops, ImageDraw, ImageStat
SCENES = ("plain", "sidebar", "title", "space")

from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy
from windows.pc_desktop import Decoder


WIDTH, HEIGHT = 1920, 1080
RATE, FPS = 4096, 60


def document(offset):
    page = Image.new("RGB", (WIDTH, HEIGHT), "white")
    for y in range(0, HEIGHT, 17):
        page.paste("blue", (4, y, 80, y + 6))
    page.paste("blue", (83, 8, WIDTH - 41, 43))
    page.paste("blue", (83, HEIGHT - 30, WIDTH - 41, HEIGHT - 10))
    for y in range(0, HEIGHT + offset, 13):
        top = max(57, y - offset)
        bottom = min(HEIGHT - 37, y - offset + 4)
        if top < bottom:
            length = WIDTH - 124 - y * 47 % (WIDTH // 2)
            page.paste("black", (83, top, 83 + length, bottom))
    return page


def text_document(offset):
    # Text page from pc_performance_smoke. Rasterization varies with Pillow.
    page = Image.new("RGB", (WIDTH, HEIGHT), "#121d30")
    draw = ImageDraw.Draw(page)
    for row in range(96):
        line = f"{row:03d}   " + "Handy   Adaptive desktop    0123456789    " * 5
        draw.text((80, 24 * row - offset), line, fill="#e0e6f1" if row % 2 else "#8ad1cf")
    return page


def slides(source):
    left, right = source(0), source(37)
    for step in range(7):
        x = 104 * step
        image = Image.new("RGB", (WIDTH, HEIGHT))
        image.paste(left, (-x, 0))
        image.paste(right, (WIDTH - x + 12, 0))
        yield image


def motion(source, scene):
    """Match MacTestPicture.motionSequence in Apple 81, including header bits."""
    if scene not in SCENES:
        raise ValueError("Unknown desktop motion")
    moving = scene == 'space'
    left, right = source(0), source(37)
    marker = 512 if scene == 'title' else 8
    for phase in range(25):
        if moving:
            x = WIDTH * phase // 24
            image = Image.new("RGB", (WIDTH, HEIGHT))
            image.paste(left, (-x, 0))
            image.paste(right, (WIDTH - x, 0))
        else:
            image = source(phase * 32)
        if scene != 'plain':
            for bit in range(5):
                x = marker + 32 * bit
                image.paste("white" if phase & (1 << bit) else "black", (x, 8, x + 32, 40))
        yield image


def measure(hint, source=document, *, scene=None):
    encoder = AdaptiveEncoder(policy=AdaptivePolicy(max_fps=FPS, pc_cadence=True), enable_video=True)
    encoder.pc_cadence = encoder.pc_tiles = encoder.dict_tiles = True
    encoder.configure_strategy("auto", RATE)
    decoder = Decoder(dict_tiles=True)

    def deliver(packets, when):
        size = sum(len(body) + 5 for _, body in packets)
        if not packets:
            raise RuntimeError("No picture for a changed frame")
        final, _ = packets[-1]
        encoder.policy.sent(encoder.sequence, size, now=when, preview=final == b"V", video=final == b"H")
        for index, (kind, body) in enumerate(packets):
            result = decoder.decode(kind, body)
            if (result is not None) != (index == len(packets) - 1):
                raise RuntimeError("Unexpected fragment order")
        sequence, decoded, _ = result
        if sequence != encoder.sequence or decoded.size != (WIDTH, HEIGHT):
            raise RuntimeError("Unexpected picture sequence or dimensions")
        if not encoder.policy.ack(sequence, now=when + .010):
            raise RuntimeError("Presentation not acknowledged")
        return decoded, size

    try:
        pictures = slides(source) if scene is None else motion(source, scene)
        first = next(pictures)
        deliver(encoder.encode(first, now=0.), 0.)
        # Use the actual Windows repair point, which can precede 1.55 s.
        restored = None
        for t in (.9, 1.55):
            packets = encoder.encode(first, now=t)
            if packets:
                restored, _ = deliver(packets, t)
        if encoder.lossy or restored is None or ImageChops.difference(first, restored).getbbox():
            raise RuntimeError("Missing exact baseline")
        at = 2.
        sizes, kinds, resets, errors = [], [], 0, []
        wheel = scene in ("plain", "sidebar", "title")
        when = 2. if hint else None
        for image in pictures:
            packets = encoder.encode(image, now=at, last_motion=None if wheel else when,
                                     last_scroll=when if wheel else None)
            decoded, cost = deliver(packets, at)
            kinds.append(packets[-1][0].decode("ascii"))
            sizes.append(cost)
            resets += sum(kind == b"H" and body[1] & 1 for kind, body in packets)
            diff = ImageChops.difference(image, decoded)
            errors.append(round(sum(ImageStat.Stat(diff).mean) / 3, 3))
            if not encoder.lossy and diff.getbbox():
                raise RuntimeError("Exact tiles differ from source")
            at += max(1/FPS, cost/(RATE*125))
        end = at
        # Let the last source settle. The hint stays anchored to the first
        # slide. Do not synthesize another input when the image stops changing.
        recovery_bytes = 0
        while encoder.lossy and at < end + 5:
            packets = encoder.encode(image, now=at, last_motion=None if wheel else when,
                                     last_scroll=when if wheel else None)
            if packets:
                decoded, cost = deliver(packets, at)
                recovery_bytes += cost
            else:
                cost = 0
            at += max(1/FPS, cost/(RATE*125))
        if encoder.lossy or ImageChops.difference(image, decoded).getbbox():
            raise RuntimeError("Final lossless picture not restored")
        return dict(scene=scene or source.__name__, source=source.__name__, hint=hint,
                    copies=encoder.tiles.stats["copies"], formats=kinds, avc_resets=resets,
                    bytes=sizes, total=sum(sizes), budget_ms=round((end-2)*1000, 2),
                    recovery_bytes=recovery_bytes, total_with_repair=sum(sizes)+recovery_bytes,
                    max_frame_rgb_mae=max(errors))
    finally:
        encoder.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apple81", action="store_true", help="24 updates per Mac 81 scene")
    if parser.parse_args().apple81:
        for name in SCENES:
            print(json.dumps(measure(True, scene=name)), flush=True)
    else:
        for draw_page in (document, text_document):
            for enabled in (False, True):
                print(json.dumps(measure(enabled, draw_page)), flush=True)
