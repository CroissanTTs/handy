"""Synthetic Windows v4 repairs replayed by the Android renderer on a JVM."""
from contextlib import closing
from pathlib import Path
import shutil
import struct
import subprocess

import pytest
from PIL import Image

from windows.office_adaptive import AdaptiveEncoder
from windows.office_delta import HEADER, PATCH, TILE


def _capture(encoder, image, records):
    (kind, payload), = encoder.encode(image, (8, 8, True), now=len(records) / 30)
    records.append((kind, payload, None if encoder.lossy else image.tobytes()))
    return kind, payload


def _queued_repairs(encoder, records):
    # 272 distinct tiles exhaust both the 64-patch batch and the 256-slot cache.
    w, h = 16 * TILE + 7, 15 * TILE + 3
    image = Image.new('RGB', (w, h))
    grid = {(x, y) for y in range(0, h, TILE) for x in range(0, w, TILE)}
    for x, y in grid:
        color = (13 * (x // TILE), 15 * (y // TILE), 77)
        image.paste(color, (x, y, min(x + TILE, w), min(y + TILE, h)))
        image.putpixel((x, y), (250, 248, 253))
    original = image.copy()
    assert _capture(encoder, image, records)[0] == b'V'
    assert encoder.lossy

    # Reproduce a brief delivery stall deterministically, keeping the real
    # adaptive encoder, capture snapshots and cache across every update.
    budget = 128 * 1024
    encoder.policy.repair_target = lambda target: budget
    seen, sources = set(), set()
    references = set()

    def repair():
        kind, packet = _capture(encoder, image, records)
        assert kind == b'F'
        _, flags, _, width, height, _, _, _, copies, count = HEADER.unpack_from(packet)
        assert flags == 2 and (width, height) == (w, h) and copies == 0
        assert 0 < count <= 64
        offset = HEADER.size
        batch = set()
        for _ in range(count):
            x, y, tw, th, slot, size = PATCH.unpack_from(packet, offset)
            # Deployed Android v4 viewers require complete aligned tiles until
            # the entire JPEG has been replaced, even for previously sent keys.
            assert (x, y) in grid and (x, y) not in batch
            assert (tw, th) == (min(TILE, w - x), min(TILE, h - y))
            batch.add((x, y))
            if size:
                sources.add(slot >> 16)
            else:
                references.add((x, y))
            offset += PATCH.size + size
        assert offset == len(packet)
        seen.update(batch)
        return batch

    first = repair()
    hot = [(i * TILE, 0) for i in range(5)]
    corner = (w - 7, h - 3)
    assert len(first) == 64 and first.issuperset(hot) and corner not in first
    budget = HEADER.size + 1  # Exactly one tile can leave on each of three ticks.
    for x, y in hot:
        image.putpixel((x + 2, y + 4), (250, 0, 0))
    image.putpixel((w - 1, h - 1), (1, 2, 3))
    assert repair() == {hot[0]}

    # The fourth tile now has disjoint pending edits. The corner still has
    # only JPEG pixels on the receiver and must retain all its untouched pixels.
    image.putpixel((3 * TILE + 55, 57), (0, 230, 150))
    image.putpixel((w - 2, h - 2), (50, 100, 220))
    assert repair() == {hot[1]}

    # Undo one queued edit completely and one partially, before either is sent.
    for point in ((4 * TILE + 2, 4), (w - 1, h - 1)):
        image.putpixel(point, original.getpixel(point))
    assert repair() == {hot[2]}

    # Undo a tile that already reached the receiver. It should hit its cache.
    image.putpixel((2, 4), original.getpixel((2, 4)))
    budget = 128 * 1024
    priority = repair()
    assert {hot[0], hot[3], corner} <= priority and hot[0] in references
    for _ in range(5):
        if not encoder.lossy:
            break
        repair()
    assert not encoder.lossy and seen == grid
    if encoder.dict_tiles:
        assert 257 in sources and any(1 <= source <= 256 for source in sources)
    else:
        assert sources == {0}

    # After cache eviction, edit an early tile plus the right, bottom and corner
    # strips. Both this ordinary delta and its undo must use the repaired base.
    changed = image.copy()
    for point in ((0, TILE), (w - 1, TILE + 2), (TILE + 12, h - 1), (w - 1, h - 1)):
        changed.putpixel(point, (65, 222, 9))
    for snapshot in (changed, image):
        kind, payload = _capture(encoder, snapshot, records)
        assert kind == b'F' and not encoder.lossy
        header = HEADER.unpack_from(payload)
        assert header[1] == 2 and header[-2:] == (0, 4)


@pytest.mark.parametrize('compact', [False, True])
def test_queued_repairs_keep_v4_tile_boundaries(compact):
    with closing(AdaptiveEncoder(enable_video=True)) as encoder:
        encoder.mobile_tiles = True
        encoder.dict_tiles = compact
        encoder.configure_strategy('auto', 4096)
        _queued_repairs(encoder, [])


def test_android_replays_queued_edits_and_undo_pixel_for_pixel(tmp_path):
    project = Path(__file__).resolve().parents[1]
    jdk = Path('C:/Program Files/Java/jdk-21/bin')
    java = str(jdk / 'java.exe') if (jdk / 'java.exe').exists() else shutil.which('java')
    javac = str(jdk / 'javac.exe') if (jdk / 'javac.exe').exists() else shutil.which('javac')
    if not java or not javac:
        pytest.skip('needs a JDK')

    records = []
    with closing(AdaptiveEncoder(enable_video=True)) as encoder:
        encoder.mobile_tiles = encoder.dict_tiles = True
        encoder.configure_strategy('auto', 4096)
        _queued_repairs(encoder, records)
        # A resize must discard the previous dictionaries. Exercise the JVM
        # harness's >100 exact frames and dictionary references on a small canvas.
        small = Image.new('RGB', (137, 39), '#284561')
        assert _capture(encoder, small, records)[0] == b'V'
        assert _capture(encoder, small, records)[0] == b'F' and not encoder.lossy
        for i in range(105):
            for x in (2, TILE + 2):
                small.paste((i, x, 200), (x, 5, x + 15, 24))
            assert _capture(encoder, small, records)[0] == b'F' and not encoder.lossy

    stream = tmp_path / 'repair.bin'
    with stream.open('wb') as out:
        out.write(struct.pack('!I', len(records)))
        for kind, payload, expected in records:
            out.write(kind + struct.pack('!I', len(payload)) + payload)
            out.write(bytes([expected is not None]))
            if expected is not None:
                out.write(expected)
    subprocess.run([javac, '-encoding', 'UTF-8', '-d', str(tmp_path),
                    str(project / 'tests/java/OfficeDesktopLifecycleTest.java')],
                   cwd=project, check=True, timeout=50)
    subprocess.run([java, '-Dfile.encoding=UTF-8', '-cp', str(tmp_path),
                    'OfficeDesktopLifecycleTest', str(stream)],
                   cwd=project, check=True, timeout=60)
