"""Replay the reviewed Windows desktop packets with the actual Apple desktop decoder."""
import base64
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess

from build import CORE, LAB, compiler


def initial_tiles(image, delta):
    """Only the initial RGB desktop needs wrapping. Keep every scroll packet intact."""
    width, height = image.size
    blocks = []
    for top in range(0, height, delta.TILE):
        for left in range(0, width, delta.TILE):
            tile = image.crop((left, top, min(left + delta.TILE, width), min(top + delta.TILE, height)))
            buffer = BytesIO()
            tile.save(buffer, 'PNG', compress_level=1)
            png = buffer.getvalue()
            blocks.append(delta.PATCH.pack(left, top, *tile.size, 1 + len(blocks) % 256, len(png)) + png)
    for start in range(0, len(blocks), 64):
        part = blocks[start:start + 64]
        flags = int(start == 0) | (2 if start + len(part) == len(blocks) else 0)
        packet = delta.HEADER.pack(1, flags, 0, width, height, 0, 0, 0, 0, len(part)) + b''.join(part)
        if len(packet) > delta.MAX_FRAME:
            raise ValueError('Oversized initial fragment')
        yield packet


def encode(blob):
    return base64.b64encode(blob).decode('ascii')


def verify_page_shifts(peer):
    """Match RC 40's seven generated page jumps. No GUI, real capture or OS input."""
    from PIL import Image, ImageDraw
    from windows import office_adaptive, office_delta, office_video
    for module in (office_adaptive, office_delta, office_video):
        if peer not in Path(module.__file__).resolve().parents:
            raise ValueError('Expected the pinned RC 40 encoder')
    # Same scene as tests/pc_performance_smoke.py, without its Tk viewer.
    page = Image.new('RGB', (1920, 2160), '#121d30')
    draw = ImageDraw.Draw(page)
    for row in range(96):
        draw.text((80, 24 * row), f'{row:03d}   ' + 'Handy   Adaptive desktop    0123456789    ' * 5,
                  fill=('#e0e6f1' if row % 2 else '#8ad1cf'))
    base = page.crop((0, 0, 1920, 1080))
    binary, fixture = peer / 'replay', peer / 'page.json'
    subprocess.run([*compiler('macosx', 'macos14.0'), *sorted(CORE.glob('*.swift')),
                    LAB/'ScrollReplay.swift', '-o', binary], check=True)
    for offset in (168, 528, 808, 1040, 360, 712, 32):
        policy = office_adaptive.AdaptivePolicy(pc_cadence=True)
        steps = []
        with closing(office_adaptive.AdaptiveEncoder(policy=policy, enable_video=True)) as codec:
            codec.pc_cadence = codec.pc_tiles = codec.dict_tiles = True
            codec.configure_strategy('auto', 4096)

            def frame(image, now):
                packets = codec.encode(image, (0, 0, False), now=now)
                if not packets or any(kind not in (b'V', b'F', b'H') for kind, body in packets):
                    raise ValueError('Missing page packets')
                kind = packets[-1][0]
                size = sum(len(body) + 5 for _, body in packets)
                policy.sent(codec.sequence, size, now=now, preview=kind == b'V', video=kind == b'H')
                policy.drained(size, .001)
                if not policy.ack(codec.sequence, now=now+.004):
                    raise ValueError('Missing synthetic page acknowledgment')
                pixels = None if codec.lossy else sha256(image.tobytes()).hexdigest()
                steps.append(dict(packets=[encode(tag + body) for tag, body in packets], pixels=pixels))
                return kind, size

            if frame(base, 0)[0] != b'V':
                raise ValueError('Missing page preview')
            if frame(base, .5)[0] != b'F' or codec.lossy:
                raise ValueError('Expected an exact base before jumping')
            motion_bytes = 0
            for i in range(90):
                top = (offset + i * 8) % 1080
                image = page.crop((0, top, 1920, 1080 + top))
                kind, size = frame(image, 4 + i / 60)
                if kind != b'F' or codec.lossy:
                    raise ValueError(f'Expected lossless tiles at offset {offset}, step {i}')
                motion_bytes += size
        fixture.write_text(json.dumps(steps))
        subprocess.run([binary, fixture, '--pages'], check=True, timeout=60)
        print(f'RC 40 page {offset}: {motion_bytes} bytes, 0 video, 90/90 exact, '
              'final and retained RGB verified', flush=True)
    return 0


def verify_repeat(peer):
    """Compare the two encodes for RC 30 or RC 31, then deliver its original F packets to Apple."""
    from PIL import Image
    from tests import pc_repeat_capture as cases
    from windows import office_adaptive, office_delta, pc_desktop
    for module in (cases, office_adaptive, office_delta, pc_desktop):
        if peer not in Path(module.__file__).resolve().parents:
            raise ValueError('Use the isolated RC 30 or RC 31 sources')
    binary = peer / 'replay'
    subprocess.run([*compiler('macosx', 'macos14.0'), *sorted(CORE.glob('*.swift')),
                    LAB/'ScrollReplay.swift', '-o', binary], check=True)
    fixture = peer / 'repeat.json'
    for size in [(1180, 820), (1366, 768), (1661, 1080), (1920, 1080), (2560, 1440)]:
        width, height = size
        image = Image.new('RGB', size, (22, 29, 31))
        for y in range(8, height - 24, 19):
            image.paste('#d0d2dd', (40, y, width - 83 - y % 57, y + 2))
        image._handy_frozen = True
        edit = image.copy()
        edit.putpixel((width - 1, height - 1), (22, 29, 30))
        pixels = [sha256(frame.tobytes()).hexdigest() for frame in (image, edit)]
        for strategy in ('office', 'auto'):
            control, _ = cases.play(image, strategy, False)
            updates, _ = cases.play(image, strategy, True)
            if control != updates or len(updates) != 26 or pixels[0] == pixels[1]:
                raise ValueError('Capture replacement changed the send schedule or bytes')
            if any(kind != b'F' for batch in updates for kind, _ in batch):
                raise ValueError('Expected lossless base, pointer and single pixel updates')
            groups = [[encode(raw) for _, raw in batch] for batch in updates]
            fixture.write_text(json.dumps(dict(size=size, groups=groups, pixels=pixels)), encoding='ascii')
            subprocess.run([binary, fixture, '--repeat'], check=True, timeout=45)
            print(f'{width}x{height} {strategy} 8 pointer updates, 16 silent ticks, RGB + last pixel OK', flush=True)
    return 0


def dictionary_counts(packet, delta):
    """Count compressed RGB patches that use a prior slot and those that stand alone."""
    copies, patches = delta.HEADER.unpack_from(packet)[-2:]
    offset = delta.HEADER.size + copies * delta.COPY.size
    based = independent = 0
    for _ in range(patches):
        entry, size = delta.PATCH.unpack_from(packet, offset)[-2:]
        source = entry >> 16
        if source > 257:
            raise ValueError('Unknown dictionary slot')
        based += int(0 < source <= 256)
        independent += int(source == 257)
        offset += delta.PATCH.size + size
    if offset != len(packet):
        raise ValueError('Unexpected tile payload')
    return based, independent


def mobile_fixture(peer, size, delta):
    """An exact reversal and two further steps, the last with an edit outside the pane."""
    from tests import pc_scroll_capture as sample
    if peer not in Path(sample.__file__).resolve().parents:
        raise ValueError('Use the isolated RC 31 samples')
    writer, reference = delta.TileEncoder(), delta.TileEncoder()
    for encoder in (writer, reference):
        encoder.dictionary = True
        encoder.sequence = 0xffffffff  # The first emitted frame has sequence zero.
    marks, scroll, base, reused = [], [], [], []
    based = independent = 0
    for index, image in enumerate(sample.captures(size)):
        change = delta.FrameChange(writer.previous, image, pc_hint=writer.last_scroll) if index else None
        packets = writer.encode(image, change=change, trim_tiles=True)
        # The second writer never receives the previous displacement as a hint.
        if reference.encode(image, trim_tiles=True) != packets:
            raise ValueError(f'RC 31 packet mismatch at update {index}')
        for packet in packets:
            previous, standalone = dictionary_counts(packet, delta)
            based += previous
            independent += standalone
        if index:
            if len(packets) != 1 or writer.sequence != index or not writer.last_scroll:
                raise ValueError('Expected exactly one COPY update')
            if change._deferred is not None:
                reused.append(index)
            scroll.append(encode(packets[0]))
        else:
            base = [encode(packet) for packet in packets]
        marks.append(sha256(image.tobytes()).hexdigest())
    if (not base or len(scroll) != 18 or marks[0] != marks[16] or marks[1] != marks[17]
            or marks[2] == marks[18] or reused != [*range(2, 9), *range(10, 17)]
            or not based or not independent or not writer.stats['references']):
        raise ValueError('Missing RC 31 reversal, independent edit, dictionary or repeated scroll')
    return dict(base=base, scroll=scroll, pixels=marks, size=size, dictionary=True), len(reused), based, independent


def verify(peer, *, mobile_capture=False):
    from tests import pc_scroll_decode as cases
    from windows import office_delta, pc_desktop
    for module in (cases, office_delta, pc_desktop):
        if peer not in Path(module.__file__).resolve().parents:
            raise ValueError('Use the isolated RC 29, RC 30 or RC 31 sources')
    binary = peer / 'replay'
    subprocess.run([*compiler('macosx', 'macos14.0'), *sorted(CORE.glob('*.swift')),
                    LAB/'ScrollReplay.swift', '-o', binary], check=True)
    fixture = peer / 'frames.json'
    checked = 0
    for size in [(1366, 768), (1661, 1080), (1920, 1080)]:
        for name, pane in cases.panes(*size).items():
            first, paper, frames = cases.sequence(size, pane)
            cases.validate(first, paper, frames, pane)
            x, y, w, h = pane
            expected = first.copy()
            pixels = [sha256(first.tobytes()).hexdigest()]
            for offset, _ in frames:
                expected.paste(paper.crop((0, offset, w, offset + h)), (x, y))
                pixels.append(sha256(expected.tobytes()).hexdigest())
            if len(frames) != 16 or pixels[0] != pixels[-1]:
                raise ValueError('Expected a full reversal')
            raw = [packet for _, packet in frames]
            fixture.write_text(json.dumps(dict(base=[encode(b) for b in initial_tiles(first, office_delta)],
                                               scroll=[encode(b) for b in raw], pixels=pixels, size=size)),
                               encoding='ascii')
            subprocess.run([binary, fixture], check=True, timeout=45)
            print(f'{size[0]}x{size[1]} {name} {len(raw)} {sha256(b"".join(raw)).hexdigest()[:12]}', flush=True)
            checked += 1
    if checked != 18:
        raise ValueError('Incomplete scroll replay')
    print('288 original updates on 18 desktops, RGB and retained images matched')
    if mobile_capture:
        for size in [(1366, 768), (1661, 1080), (1920, 1080)]:
            case, reused, based, independent = mobile_fixture(peer, size, office_delta)
            fixture.write_text(json.dumps(case), encoding='ascii')
            subprocess.run([binary, fixture], check=True, timeout=45)
            print(f'{size[0]}x{size[1]} PC tiles for mobile, 18 updates, repeated scrolls {reused}, '
                  f'{len(case["base"])} base fragments, {based} dictionary and {independent} independent RGB patches',
                  flush=True)
    return 0
