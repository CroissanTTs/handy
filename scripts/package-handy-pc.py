"""Build HandyPC on Windows. Add --voice after preparing the Windows voice files."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_windows import BUILD, package


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--voice', action='store_true', help='Include the verified local Windows voice runtime')
    package(pc=True, version=BUILD, voice=parser.parse_args().voice)
