"""One offline Windows encoder to Swift decoder experiment. No sockets or live pixels."""
import fcntl
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from build import CORE, LAB, ROOT, compiler

WINDOWS = 'ef2c2379d98ee92e85c36351428efea0b45bd22d'
SIZE = (1920, 1080)
CLIP = (853, 360, 1493, 720)
MASK = (832, 320, 1536, 768)


def verify(row):
    """Do not hide an incorrect pixel at the right or bottom of the advertised box."""
    if (row['standard_rejected'] != 9 or len(row['H3']) != 8 or row['base_errors'] != 0
            or row['repair_packets'] < 1 or row['repaired_errors'] != 0):
        raise ValueError('ordinary decoder, lossless input, packet count or repair failed')
    if (len(row['changed_inside']) != 9 or any(type(n) is not int or not 0 < n <= 640*360
                                              for n in row['changed_inside'])):
        raise ValueError('material was not painted')
    for mask in [*row['H3'], row['V2']]:
        if (len(mask) != 3 or any(type(v) is not int for v in mask)
                or not 0 <= mask[0] <= 84992 or mask[1:] != [0, 0]):
            raise ValueError('outside pixels or precise crop differ')


def extract(folder):
    # Only load these reviewed, pure image and byte processing modules.
    for package in ['windows', 'tests']:
        (folder/package).mkdir()
        (folder/package/'__init__.py').touch()
    for name in ('tests/office_workload_benchmark', 'windows/office_adaptive',
                 'windows/office_budget', 'windows/office_delta', 'windows/office_video'):
        data = subprocess.check_output(['git', '--no-replace-objects', 'show', f'{WINDOWS}:{name}.py'],
                                       cwd=ROOT)
        if name == 'windows/office_video':
            setting = b'self.workers = 4 if width * height >= 1280 * 720 and (os.cpu_count() or 1) >= 8 else 2'
            if data.count(setting) != 1:
                raise ValueError('recheck the worker limit on this encoder')
            data = data.replace(setting, b'self.workers = 1')
        (folder/(name+'.py')).write_bytes(data)
    sys.path.insert(0, str(folder))


def fixture():
    # Match tests/pc_region_probe.py at 1de03b6. Keep the original packet bytes,
    # including real F fragments before and after the regional frames.
    from tests.office_workload_benchmark import Settings, Workload
    from windows.office_adaptive import AdaptiveEncoder
    from windows.office_delta import FrameChange

    scene = Workload(Settings(size=SIZE, window=(640, 360), seed=12), 'video-window')
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles = encoder.regions = encoder.dict_tiles = True
    encoder.configure_strategy('auto', 4096)
    packets = bytearray()

    def add(kind, body):
        packets.extend(struct.pack('!Ic', len(body)+1, kind))
        packets.extend(body)

    try:
        for n in range(250):
            for packet in encoder.encode(scene.base, now=n/60):
                add(*packet)
            if not encoder.lossy:
                break
        if encoder.lossy:
            raise ValueError('missing initial lossless desktop')
        previous = scene.base
        area = None
        for n in range(8):
            image, cursor = scene.frame(n)
            (kind, data), = encoder.encode(image, cursor, now=5+n/30)
            l, t, r, b = FrameChange(previous, image).box
            if area:
                x, y, u, v = area
                l, t, r, b = min(l, x), min(t, y), max(r, u), max(b, v)
            previous, area = image, (l, t, r, b)
            if kind != b'H' or area != CLIP:
                raise ValueError('unexpected H3 source or changed pixels')
            add(kind, data)
        if encoder.encode(image, cursor, now=5.3):
            raise ValueError('stationary frame changed')
        (kind, data), = encoder.encode(image, cursor, now=6.5)
        if kind != b'V':
            raise ValueError('expected regional JPEG after playback')
        add(kind, data)
        for n in range(250):
            for kind, data in encoder.encode(image, cursor, now=6.6+n/30):
                if kind != b'F':
                    raise ValueError('expected repair tiles')
                add(kind, data)
            if not encoder.lossy:
                break
        if encoder.lossy:
            raise ValueError('repair did not finish')
        return scene.base.tobytes(), image.tobytes(), packets, scene.font.getname()
    finally:
        encoder.close()


def main():
    # The companion is appended to a private copy solely for test access to
    # canvas state. The regular decoder still rejects unnegotiated versions.
    (ROOT/'.tmp').mkdir(exist_ok=True)
    with (ROOT/'.tmp/mobile-lab.lock').open('a') as lock, tempfile.TemporaryDirectory(
            prefix='mobile-region-', dir=ROOT/'.tmp') as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        folder = Path(tmp)
        desktop = CORE/'PCDesktop.swift'
        source = folder/desktop.name
        source.write_text(desktop.read_text()+'\n'+(LAB/'RegionProbe.swift').read_text())
        target = folder/'region'
        others = sorted(p for p in CORE.glob('*.swift') if p != desktop)
        subprocess.run([*compiler('macosx', 'macos14.0'), *others, source, '-o', target], check=True)
        extract(folder)
        base, final, wire, font = fixture()
        result = json.loads(subprocess.check_output([target], input=base+final+wire))
        verify(result)
        result.update(windows=WINDOWS, size=SIZE, clip=CLIP, advertised=MASK, workers=1,
                      base_sha256=sha256(base).hexdigest(), wire_sha256=sha256(wire).hexdigest(),
                      font=font, pillow=version('Pillow'), av=version('av'))
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    for key in ['VECLIB_MAXIMUM_THREADS', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS']:
        os.environ[key] = '1'
    main()
