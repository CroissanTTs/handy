"""Replay the reviewed Windows desktop packets with the actual Apple desktop decoder."""
import base64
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


def verify_repeat(peer):
    """Compare RC 30's two encodes, then deliver its original F packets to Apple."""
    from PIL import Image
    from tests import pc_repeat_capture as cases
    from windows import office_adaptive, office_delta, pc_desktop
    for module in (cases, office_adaptive, office_delta, pc_desktop):
        if peer not in Path(module.__file__).resolve().parents:
            raise ValueError('Use the isolated RC 30 sources')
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


def verify(peer):
    from tests import pc_scroll_decode as cases
    from windows import office_delta, pc_desktop
    for module in (cases, office_delta, pc_desktop):
        if peer not in Path(module.__file__).resolve().parents:
            raise ValueError('Use the isolated RC 29 or RC 30 sources')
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
    return 0
