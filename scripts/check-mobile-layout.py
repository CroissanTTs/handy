"""Measure the shared UIKit desktop without booting a simulator or opening a window."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="run synthetic loopback pairing and recovery instead")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("Requires Xcode on a Mac")
    os.chdir(ROOT)
    os.nice(15)
    sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
    from build import catalyst
    with catalyst(link=args.link) as binary:
        if args.link:
            from hidden import run_suite
            run_suite(binary)
            return
        subprocess.run([binary], check=True, timeout=30)
        # Also exercise the iOS 15 control and file layouts on a newer Catalyst runtime.
        subprocess.run([binary, "--ios15-layout"], check=True, timeout=30)


if __name__ == "__main__":
    main()
