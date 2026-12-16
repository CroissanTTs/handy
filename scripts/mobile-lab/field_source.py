"""Write a portable synthetic display source. No screen capture or remote session."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile

from PIL import Image, ImageFont

import scenes

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
# Source Hz, duration, sample start (inclusive) and end (exclusive) in seconds.
CASES = {'code30': [30, 18.5, 2, 18], 'code60': [60, 18.5, 2, 18],
         'window': [30, 23.7, 9, 15], 'weak': [30, 29.5, 9, 15],
         'full': [30, 26, 2, 10], 'echo': [30, 40, 2, 40]}


def assets(folder):
    # Keep font selection independent of which fonts the host OS has installed.
    info = scenes.prepare(folder, seconds=40, font=ImageFont.load_default())
    info['atlasRows'] = min(info['rows'], 128)
    return info


def native_assets(folder):
    """Same scene and embedded font. Include enough icons for a 66 s lab run."""
    return scenes.prepare(folder, seconds=70, font=ImageFont.load_default())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def pack(folder, info):
    """Pack a fresh synthetic scene, never a user-specified directory."""
    metadata = canonical([CASES, info, {'format': 1}])
    digest = hashlib.sha256(metadata.encode('ascii'))
    images = {}

    def save(name, image):
        digest.update(name.encode('ascii'))
        digest.update(image.tobytes())
        buf = BytesIO()
        image.save(buf, format='PNG', compress_level=3)
        images[name] = buf.getvalue()

    def read(name, size, alpha=False):
        kind, raw = ('RGBA', 'BGRA') if alpha else ('RGB', 'BGRX')
        data = (folder/name).read_bytes()
        if len(data) != size[0]*size[1]*4:
            raise ValueError('incomplete synthetic image')
        return Image.frombytes(kind, size, data, 'raw', raw)

    for name in ('editor', 'still'):
        save(name, read(name, scenes.SPEC.size))
    sheet = Image.new('RGB', (40*48, 30*48))
    strip = read('icons', (48, 1200*48))
    for i in range(1200):
        sheet.paste(strip.crop((0, i*48, 48, (i+1)*48)), (i % 40 * 48, i // 40 * 48))
    save('icons', sheet)
    w, h, count, limit = (info[k] for k in ('width', 'height', 'rows', 'atlasRows'))
    rows = read('rows', (w, h*count))
    atlas = Image.new('RGB', (w*((count+limit-1)//limit), h*limit))
    for pos in range(0, count, limit):
        block = rows.crop((0, pos*h, w, min(pos+limit, count)*h))
        atlas.paste(block, (pos//limit*w, 0))
    save('rows', atlas)
    for name in ('window', 'full'):
        f = info['film'][name]
        path = name+'-texture'
        save(path, read(path, (f['w'], f['h'])))
        for i, radius in enumerate(f['radii']):
            path = name+'-'+str(i)
            save(path, read(path, (2*radius+1,)*2, alpha=True))
    return images, digest.hexdigest()


def render(info, images, digest):
    template = (LAB/'field_source.html').read_text(encoding='utf-8')
    if template.count('__PAYLOAD__') != 1:
        raise ValueError('missing field source template')
    encoded = {k: 'data:image/png;base64,'+base64.b64encode(v).decode('ascii') for k, v in images.items()}
    data = dict(id=digest, scenes=CASES, info=info, images=encoded)
    return template.replace('__PAYLOAD__', canonical(data).replace('<', r'\u003c'))


def write_once(path, page):
    if path.is_symlink():
        raise FileExistsError('Unexpected symbolic link')
    payload = page.encode('utf-8')
    try:
        with path.open('xb') as out:
            out.write(payload)
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(payload) or path.read_bytes() != payload:
            raise


def main():
    target = ROOT/'build'
    target.mkdir(exist_ok=True)
    if not target.is_dir() or target.resolve() != target:
        raise ValueError('Unexpected build directory')
    with tempfile.TemporaryDirectory(prefix='handy-source-') as tmp:
        info = assets(Path(tmp))
        images, digest = pack(Path(tmp), info)
    page = render(info, images, digest)
    path = target/'handy-field-source.html'
    write_once(path, page)
    print(path.relative_to(ROOT), 'source', digest)


if __name__ == '__main__':
    main()
