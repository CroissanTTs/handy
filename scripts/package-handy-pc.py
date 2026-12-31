"""Compatibility launcher for the unified Handy Windows package."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_windows import BUILD, package
from scripts.prepare_console import prepare


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--voice', action='store_true', help='Include the verified local Windows voice runtime')
    args = parser.parse_args()
    print('HandyPC is now part of Handy Windows. Building the full package.')
    prepare(Path(__file__).resolve().parents[1], fetch=True)
    package(version=BUILD, windows_only=True, voice=args.voice)
