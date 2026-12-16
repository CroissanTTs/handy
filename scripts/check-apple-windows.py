"""Serial Mac checks against reviewed Windows endpoints. No real devices."""
import argparse
from contextlib import contextmanager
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
REVIEWED_013 = "caefa1212249f0fbf26a2b0aa4bfe7356bf12e16"
REVIEWED_013_RC2 = "3999bd4a3d9fe4a3b8acb66dbb30d1b2bbdca997"
REVIEWED_013_RC3 = "2f49fcce4cca65daa1054bfb5d0e9b89c82b3eeb"
REVIEWED_013_RC4 = "0b9e163def0acc5adbe627c3407b4451da9f7cb3"
REVIEWED_014_RC1 = "ef2c2379d98ee92e85c36351428efea0b45bd22d"
ROOT = Path(__file__).resolve().parents[1]
CASES = (
    "test_no_listener[shortcuts]",
    "test_stages_and_temporary_identity[permanent]",
    "test_stages_and_temporary_identity[pin]",
    "test_stages_and_temporary_identity[success]",
    "test_probe_against_handycheck[compare_hello-2]",
)


@contextmanager
def mobile_peer(folder):
    """Only a dedicated, already booted mobile lab may replace the Mac test client."""
    if folder is None:
        yield
        return
    import fcntl
    sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
    try:
        from run import active_peer, check_output_dir
    finally:
        sys.path.pop(0)
    with (ROOT / ".tmp/mobile-lab.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identifier, kind = active_peer(check_output_dir(folder))
        print("Simulator client:", kind, flush=True)
        os.environ["HANDY_TEST_SIMULATOR"] = identifier
        try:
            yield
        finally:
            os.environ.pop("HANDY_TEST_SIMULATOR", None)


def main():
    if sys.platform != "darwin":
        raise SystemExit("Requires macOS with Xcode")
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--rc", action="store_true", help="require the reviewed 0.12 split desktop and input session")
    checks.add_argument("--rc-media", action="store_true",
                        help="only run the reviewed 0.12 viewer against synthetic Mac frames")
    checks.add_argument("--rc-rate", action="store_true",
                        help="only check live display budgets with the 0.12 client and receiver")
    checks.add_argument("--rc13", action="store_true",
                        help="check Windows 0.13 RC 1, including authorized styled clipboard writes in memory")
    checks.add_argument("--rc13-2", dest="rc2", action="store_true",
                        help="check 0.13 RC 2 with transfer-only access")
    checks.add_argument("--rc13-3", dest="rc3", action="store_true",
                        help="check 0.13 RC 3 host-authorized files with synthetic roots")
    checks.add_argument("--rc13-4", dest="rc4", action="store_true",
                        help="check 0.13 RC 4 including PC negotiation, display and fallback")
    checks.add_argument("--rc14", action="store_true",
                        help="check 0.14 RC 1 using the PC paths, without Android-only negotiation")
    checks.add_argument("--rc14-mobile", type=Path, metavar="LAB",
                        help="run the mobile PC client against the reviewed 0.14 receiver on loopback")
    checks.add_argument("--rc14-link", action="store_true",
                        help="check hidden Catalyst pairing and recovery on the 0.14 PC paths")
    checks.add_argument("--rc14-clock", nargs=2, metavar=("LAB", "SCENE"),
                        help="measure one 0.14 PC sender on macOS with portable coding or source60")
    args = parser.parse_args()
    if args.rc14_clock and args.rc14_clock[1] not in ("coding", "source60"):
        parser.error("--rc14-clock needs a lab directory and coding or source60")
    if args.rc14_mobile is not None or args.rc14_clock or args.rc14_link:
        args.rc14 = True
    pc_media = args.rc4 or args.rc14
    local_files = args.rc3 or pc_media
    styled = args.rc13 or args.rc2 or local_files
    reviewed = REVIEWED_RC if args.rc or args.rc_media or args.rc_rate else REVIEWED
    for flag in ("HANDY_PC_SPLIT_FIXTURE", "HANDY_PC_STYLED_FIXTURE", "HANDY_PC_LOCAL_FILES_FIXTURE",
                 "HANDY_PC_REGIONS_FIXTURE"):
        os.environ.pop(flag, None)
    if styled:
        reviewed = REVIEWED_013_RC2 if args.rc2 else REVIEWED_013
        os.environ["HANDY_PC_STYLED_FIXTURE"] = "1"
    if local_files:
        reviewed = REVIEWED_013_RC4 if args.rc4 else REVIEWED_013_RC3
        os.environ["HANDY_PC_LOCAL_FILES_FIXTURE"] = "1"
    if args.rc14:
        reviewed = REVIEWED_014_RC1
    if pc_media:
        os.environ["HANDY_PC_REGIONS_FIXTURE"] = "1"
    if args.rc or args.rc_rate or styled:
        os.environ["HANDY_PC_SPLIT_FIXTURE"] = "1"
    os.chdir(ROOT)
    os.nice(15)
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.pop("PYTEST_ADDOPTS", None)
    for key in ("HANDY_TEST_SIMULATOR", "HANDY_TEST_DISPLAY_SIMULATOR"):
        os.environ.pop(key, None)
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[key] = "1"
    sys.dont_write_bytecode = True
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

        modules = [pc_synthetic_host, test_office_server, test_office_session_v3, office_server]
        if local_files:
            from windows import file_permissions, file_grants, file_transfer
            modules.extend([file_permissions, file_grants, file_transfer])
        if pc_media:
            from windows import office_adaptive, office_delta
            modules.extend([office_adaptive, office_delta])
        if styled:
            from windows import mobile_clipboard, pc_clipboard, pc_pairing
            modules.extend([mobile_clipboard, pc_clipboard, pc_pairing])
        for module in modules:
            if not Path(module.__file__).resolve().is_relative_to(peer):
                raise RuntimeError("Unexpected receiver source")
        if args.rc14_clock or args.rc14_link:
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            try:
                if args.rc14_link:
                    from build import catalyst
                    from windows_link import run_suite
                    with catalyst(link=True) as binary:
                        run_suite(binary, test_office_server.service)
                    return 0
                from windows_clock import measure
                folder, scene = args.rc14_clock
                measure(Path(folder), scene, reviewed, test_office_server.service)
                return 0
            finally:
                sys.path.pop(0)
        client = "Mobile PC" if args.rc14_mobile else "Mac app model"
        print(f"{client} / Windows {reviewed[:7]} / local synthetic TLS only", flush=True)
        cases = ["scripts/test_apple_diagnostics.py::" + name for name in CASES]
        if args.rc_media or args.rc_rate:
            from windows import pc_desktop

            if not Path(pc_desktop.__file__).resolve().is_relative_to(peer) or not hasattr(pc_desktop, "update_box"):
                raise RuntimeError("Reviewed partial-paint viewer required")
            # One Swift process per case, the Python process takes the other role.
            cases = ["scripts/test_apple_loopback.py::" + name for name in (
                "test_mac_tile_cache_replay", "test_mac_tile_viewer_snapshots",
                "test_windows_mac_edit", "test_windows_mac_preview", "test_windows_mac_video",
                "test_windows_mac_live_video",
            )]
        if args.rc_rate:
            cases = ["scripts/test_apple_diagnostics.py::test_stages_and_temporary_identity[permanent]",
                     "scripts/test_apple_loopback.py::test_windows_mac_live_video"]
        if args.rc or args.rc_rate or styled:
            cases.append("scripts/test_apple_loopback.py::test_windows_split_mac")
        if styled:
            cases.extend(f"scripts/test_apple_diagnostics.py::test_stages_and_temporary_identity[{name}]"
                         for name in ("file_pair", "file_identity_changed"))
        if local_files:
            cases.extend(f"scripts/test_apple_diagnostics.py::test_stages_and_temporary_identity[{name}]"
                         for name in ("file_batch", "file_withdrawn"))
        if args.rc_media or styled:
            cases.append("scripts/test_apple_loopback.py::test_mac_scroll_replay")
        if pc_media:
            cases.extend("scripts/test_apple_loopback.py::" + name for name in (
                "test_swift_desktop", "test_swift_busy_display", "test_swift_live_rates", "test_swift_video",
                "test_windows_rejects_pending_mac_video",
            ))
        if args.rc14:
            cases.extend(["scripts/test_apple_loopback.py::test_swift_reconnect[desktop]",
                          "scripts/test_apple_loopback.py::test_swift_input_recovery"])
        if args.rc14_mobile is not None:
            # The reviewed Windows receiver runs here, never on a paired computer.
            cases = ["scripts/test_apple_loopback.py::" + name for name in (
                "test_swift_hello_only", "test_swift_desktop[view]", "test_swift_desktop[desktop]",
                "test_swift_reconnect[desktop]", "test_swift_input_recovery", "test_swift_files",
            )]
        # Keep the probe binary, synthetic credentials, receipts and media
        # under the same disposable parent as the reviewed sources. Pytest
        # normally retains the last three sessions in the shared temp root.
        scratch = peer / "test-data"
        if scratch.exists() or scratch.is_symlink():
            raise RuntimeError("Test data path must be fresh")
        with mobile_peer(args.rc14_mobile):
            return pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp", str(scratch),
                                "--import-mode=importlib", "--tb=short", *cases])


if __name__ == "__main__":
    sys.exit(main())
