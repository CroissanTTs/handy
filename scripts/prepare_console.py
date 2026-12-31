"""Fetch pinned build inputs only. Never launched by Handy or by the installed service."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import urllib.request
import zipfile

VERSION = '2.8.91'
BASE = 'https://www.tightvnc.com/download/' + VERSION + '/'
MSI = 'tightvnc-2.8.91-gpl-setup-64bit.msi'
SRC = 'tightvnc-2.8.91-src-gpl.zip'
FILES = {
    MSI: '1e62d0c6a61ea0cbe8427c1ed4a926e84c53b0da85bf97056bd2261a88ac8bf8',
    SRC: '08aca9161675f081856a34dd4f217cf547e861c0865ca3560ec367c1b968932c',
}
CACHE = '.cache/provider-' + VERSION


def prepare(root, *, fetch=False):
    folder = root / CACHE
    for part in (root/'.cache', folder):
        part.mkdir(exist_ok=True)
        if not part.is_dir() or part.resolve() != part.absolute():
            raise ValueError('Unexpected cache path')
    for name, expected in FILES.items():
        target = folder/name
        if not os.path.lexists(target) and fetch:
            with tempfile.TemporaryDirectory(dir=folder) as work:
                path = Path(work)/name
                with urllib.request.urlopen(BASE + name, timeout=180) as response:
                    if not response.geturl().startswith('https://'):
                        raise ValueError('HTTPS required')
                    raw = response.read(4*1024*1024+1)
                if sha256(raw).hexdigest() != expected:
                    raise ValueError('Unexpected download for '+name)
                path.write_bytes(raw)
                path.rename(target)
        if (not target.is_file() or target.resolve()!=target.absolute() or
                target.stat().st_size>4*1024*1024 or sha256(target.read_bytes()).hexdigest()!=expected):
            raise ValueError('Expected an unmodified official file at '+str(target))
    with zipfile.ZipFile(folder/SRC) as source:
        if source.testzip() is not None:
            raise ValueError('Invalid source archive')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true', help='Download missing official GPL build inputs')
    prepare(Path(__file__).resolve().parents[1], fetch=parser.parse_args().fetch)
    print('Verified offline console provider and GPL source',VERSION)
