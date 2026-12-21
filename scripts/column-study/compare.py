"""Compare pinned Mac scans on synthetic data. No product build, capture, or network."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap

HERE = Path(__file__).resolve().parent
SRC = 'ipad/Sources/OfficeDisplayCore/MacFrameEncoder.swift'
OLD = '1d463ff59f9bf583ebef8a9a925ea8ecfe05e326'
NEW = '62838d57dcd78c01ec028c50b9917b30fe674206'


def method(sha, name):
    # Only use the two reviewed snapshots. Never follow a moving branch.
    data = subprocess.check_output(
        ['git', '--no-replace-objects', 'show', sha + ':' + SRC],
        cwd=HERE, env=dict(os.environ, GIT_NO_LAZY_FETCH='1'), text=True)
    start = data.index('        private func changedColumns(')
    end = data.index('\n        }\n', start) + len('\n        }')
    return textwrap.indent(textwrap.dedent(data[start:end]), '    ').replace('changedColumns(', name + '(')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', nargs='?', default='verify',
                        choices=('verify', 'caret', 'video', 'sidebar'))
    parser.add_argument('--rust', action='store_true', help='also link the local rustc comparison')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('requires macOS with Xcode command line tools')
    if args.rust and not shutil.which('rustc'):
        parser.error('--rust requires rustc in PATH')
    os.nice(max(0, 19 - os.nice(0)))
    with tempfile.TemporaryDirectory(prefix='handy-columns-') as tmp:
        root = Path(tmp)
        methods = method(OLD, 'baseline') + '\n\n' + method(NEW, 'candidate')
        entry = root / 'main.swift'
        template = (HERE / 'Columns.swift.in').read_text()
        marker = '    // INSERT_SCANS'
        if template.count(marker) != 1:
            raise ValueError('missing method location')
        entry.write_text(template.replace(marker, methods))
        exe = root / 'scan'
        swift = ['xcrun', 'swiftc', '-j', '1', '-num-threads', '1', '-O',
                 '-import-objc-header', HERE / 'Columns.h', entry, '-o', exe]
        if args.rust:
            lib = root / 'libcolumns.a'
            subprocess.run(['rustc', '--edition=2021', '--crate-type=staticlib',
                            '-C', 'opt-level=3', '-C', 'codegen-units=1',
                            '-C', 'overflow-checks=yes', '-C', 'panic=abort',
                            HERE / 'columns.rs', '-o', lib], check=True)
            swift.extend(['-D', 'WITH_RUST', lib])
        subprocess.run(swift, check=True)
        subprocess.run([exe, args.case], check=True)


if __name__ == '__main__':
    main()
