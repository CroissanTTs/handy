"""Serial Mac app checks against a reviewed Windows receiver. No real endpoints."""
import argparse
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

# Bump only after reviewing the receiver and fixtures. Never execute a branch tip
# or select executable code from a collaboration status file.
REVIEWED = "7005afeb370452cc33db9f0c0e2f87faba6dc3bd"
REVIEWED_RC = "952fc753356ca8de511b7d409ec1c69b74e61d17"
ROOT = Path(__file__).resolve().parents[1]
CASES = (
    "test_no_listener[shortcuts]",
    "test_stages_and_temporary_identity[permanent]",
    "test_stages_and_temporary_identity[pin]",
    "test_stages_and_temporary_identity[success]",
    "test_probe_against_handycheck[compare_hello-2]",
)


def main():
    if sys.platform != "darwin":
        raise SystemExit("Requires macOS with Xcode")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rc", action="store_true", help="require the reviewed 0.12 split desktop and input session")
    args = parser.parse_args()
    reviewed = REVIEWED_RC if args.rc else REVIEWED
    os.environ.pop("HANDY_PC_SPLIT_FIXTURE", None)
    if args.rc:
        os.environ["HANDY_PC_SPLIT_FIXTURE"] = "1"
    os.chdir(ROOT)
    os.nice(15)
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.pop("PYTEST_ADDOPTS", None)
    import pytest

    source = subprocess.check_output(
        ["git", "--no-replace-objects", "archive", "--format=tar", reviewed, "--", "windows/*.py", "tests/*.py"]
    )
    with tempfile.TemporaryDirectory(prefix="handy-loopback-") as directory:
        peer = Path(directory).resolve()
        with tarfile.open(fileobj=io.BytesIO(source)) as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                if not entry.isfile() or not entry.name.endswith(".py"):
                    raise ValueError("Unexpected receiver archive entry")
                archive.extract(entry, peer, filter="data")
        (peer / "tests/__init__.py").touch()
        sys.path[:0] = [str(peer), str(ROOT)]
        from tests import pc_synthetic_host, test_office_server, test_office_session_v3
        from windows import office_server

        for module in (pc_synthetic_host, test_office_server, test_office_session_v3, office_server):
            if not Path(module.__file__).resolve().is_relative_to(peer):
                raise RuntimeError("Unexpected receiver source")
        print(f"Mac app model / Windows {reviewed[:7]} / local synthetic TLS only", flush=True)
        cases = ["scripts/test_apple_diagnostics.py::" + name for name in CASES]
        if args.rc:
            cases.append("scripts/test_apple_loopback.py::test_windows_split_mac")
        return pytest.main(["-q", "--import-mode=importlib", "--tb=short", *cases])


if __name__ == "__main__":
    sys.exit(main())
