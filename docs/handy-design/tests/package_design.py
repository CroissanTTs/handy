"""Package a reproducible complete handoff and a smaller, standalone art library."""
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import argparse
import json
import posixpath
import re
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DOCS = {'README.md', 'DESIGN.md', 'VISUALS.md', 'LICENSE', 'NOTICE.txt'}
VISUALS = {'devices.json', 'index.html', 'assets/handy.svg', 'assets/handy-small.svg',
           'assets/manrope.woff2', 'previews/brand.png', 'previews/devices.html',
           'previews/devices.png'} | (DOCS - {'README.md', 'DESIGN.md'})
TYPES = {'assets': {'.ico', '.icns', '.svg', '.js', '.png', '.webp', '.woff2', '.xml', '.json'},
         'src': {'.js', '.css', '.html', '.txt'}, 'tests': {'.py'},
         'previews': {'.html', '.png', '.json'}, 'output': {'.pdf'}}


class LocalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        self.links.extend(value for key, value in attrs if key in ('src', 'href') and value)


def collect():
    files = {}
    for path in sorted(ROOT.rglob('*')):
        name = path.relative_to(ROOT).as_posix()
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ValueError('Unexpected link: '+name)
        if not path.is_file() or any(p.startswith('.') or p == '__pycache__'
                                     for p in path.relative_to(ROOT).parts):
            continue
        if name in DOCS | {'tokens.json','index.html','devices.json','build.cjs'} or \
                path.suffix in TYPES.get(name.split('/')[0], set()):
            files[name] = path.read_bytes()
    for name in VISUALS | DOCS | {'previews/index.html','output/pdf/Handy-Design-2.0.pdf'}:
        if not files.get(name):
            raise ValueError('Missing deliverable: '+name)
    models = json.loads(files['devices.json'])['models']
    forms = {key if i == 0 else key+'--'+finish for key, model in models.items()
             for i, finish in enumerate(model['finishes'])}
    for folder, extension in [('svg','.svg'), ('png','.png'), ('small','.png')]:
        prefix = 'assets/devices/'+folder+'/'
        actual = {n for n in files if n.startswith(prefix)}
        expected = {prefix+stem+extension for stem in forms}
        if actual != expected:
            raise ValueError('Check exported device assets: '+str(actual ^ expected))
    return files


def check_links(files):
    for name, data in files.items():
        if name.endswith('.md'):
            links = re.findall(r'\]\(([^)]+)\)', data.decode('utf8'))
        elif name in {'index.html','previews/devices.html','previews/index.html'}:
            page = LocalLinks()
            page.feed(data.decode('utf8'))
            links = page.links
        else:
            continue
        for url in links:
            target = urlsplit(url)
            if target.scheme == 'data' or not target.path:
                continue
            if name.endswith('.md') and target.scheme == 'https':
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(target.path)))
            folder = target.path.endswith('/') and any(n.startswith(resolved+'/') for n in files)
            if target.scheme or target.netloc or (resolved not in files and not folder):
                raise ValueError('Missing link in '+name+': '+url[:130])


def write_bundle(target, folder, files):
    check_links(files)
    with ZipFile(target, 'w') as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(folder+'/'+name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=6)
    with ZipFile(target) as archive:
        if len(archive.namelist()) != len(files) or archive.testzip():
            raise ValueError('Archive integrity failure: '+target.name)
        for name, data in files.items():
            if sha256(archive.read(folder+'/'+name)).digest() != sha256(data).digest():
                raise ValueError('Payload mismatch: '+name)
    print(target.name, len(files), 'files,', target.stat().st_size, 'bytes, SHA-256',
          sha256(target.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Output folder outside the design source')
    out = parser.parse_args().output.resolve()
    if ROOT == out or ROOT in out.parents:
        parser.error('Use an output directory outside the source tree.')
    files = collect()
    compact = {k: v for k, v in files.items()
               if k in VISUALS or k.startswith(('assets/brand/', 'assets/devices/'))}
    # The smaller archive omits the full screenshot gallery. Its navigation
    # takes the reader directly to an interactive example of the new artwork.
    key = 'previews/devices.html'
    compact[key] = compact[key].replace('<a href="index.html">图集</a>'.encode(),
        '<a href="../index.html#platform=win&amp;scene=access&amp;peer=fold">权限</a>'.encode())
    out.mkdir(parents=True, exist_ok=True)
    write_bundle(out/'Handy-Visuals-2.0.zip', 'handy-visuals', compact)
    write_bundle(out/'Handy-Design-2.0.zip', 'handy-design', files)


if __name__ == '__main__':
    main()
