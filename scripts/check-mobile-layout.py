"""Measure the shared UIKit desktop without booting a simulator or opening a window."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--link", action="store_true", help="run synthetic loopback pairing and recovery instead")
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--pointer-only", action="store_true", help="check local and remote cursor presentation")
    suite.add_argument("--motion-only", action="store_true", help="reverse local controls on a synthetic desktop")
    suite.add_argument("--home-only", action="store_true", help="run the connection layouts only")
    suite.add_argument("--tablet-only", action="store_true", help="run the tablet session layouts only")
    suite.add_argument("--sessions-only", action="store_true", help="check device tabs and the desktop picker")
    suite.add_argument("--shortcuts-only", action="store_true", help="check shortcut presets, reordering and editor layouts")
    suite.add_argument("--zoom-only", action="store_true", help="verify the local zoom panel in compatibility mode")
    suite.add_argument("--keyboard-headers-only", action="store_true", help="check iOS 15 and modern keyboard paste headers")
    suite.add_argument("--keys-only", action="store_true", help="measure the live shortcut keyboard only")
    suite.add_argument("--appearance-only", action="store_true", help="check theme updates and relaunch with a synthetic session")
    suite.add_argument("--names-only", action="store_true", help="relaunch with a synthetic paired device list")
    parser.add_argument("--home-samples", type=Path,
                        help="render synthetic home, tablet session, --zoom-only or --keys-only views under .tmp")
    link_modes = parser.add_mutually_exclusive_group()
    link_modes.add_argument("--paste-only", action="store_true", help="test mobile Paste to an in-memory Mac peer")
    link_modes.add_argument("--suspend-only", action="store_true", help="pause the private client for 5 and 17 seconds")
    args = parser.parse_args()
    if (args.paste_only or args.suspend_only) and not args.link:
        parser.error("--paste-only and --suspend-only require --link")
    if args.link and (args.keyboard_headers_only or args.pointer_only or args.motion_only or args.sessions_only or args.shortcuts_only or args.zoom_only or args.home_only or args.tablet_only or args.keys_only
                      or args.names_only or args.appearance_only or args.home_samples):
        parser.error("run network and layout fixtures separately")
    if (args.pointer_only or args.motion_only or args.names_only or args.appearance_only) and args.home_samples:
        parser.error("the selected check does not export home samples")
    if sys.platform != "darwin":
        raise SystemExit("Requires Xcode on a Mac")
    os.chdir(ROOT)
    os.nice(15)
    command = ["--home-only"] if args.home_only else ["--tablet-only"] if args.tablet_only else []
    if args.home_samples:
        folder = args.home_samples.absolute()
        if (folder.resolve() != folder or ROOT/".tmp" not in folder.parents
                or not folder.parent.is_dir() or folder.exists()):
            parser.error("choose an unused sample directory under this project's .tmp")
        folder.mkdir(mode=0o700)
        command += ["--home-samples", str(folder)]
    sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
    from build import catalyst
    with catalyst(link=args.link) as binary:
        if args.link:
            from hidden import run_suite
            run_suite(binary, paste_only=args.paste_only, suspend_only=args.suspend_only)
            return
        if args.keyboard_headers_only:
            for buttons in (["--ios15-layout"], []):
                subprocess.run([binary, "--keyboard-headers-only", *buttons, *command], check=True, timeout=30)
            return
        if args.sessions_only:
            subprocess.run([binary, "--sessions-only", *command], check=True, timeout=40)
            return
        if args.shortcuts_only:
            subprocess.run([binary, "--shortcuts-only", "--ios15-layout", *command], check=True, timeout=45)
            return
        if args.zoom_only:
            subprocess.run([binary, "--zoom-only", *command], check=True, timeout=25)
            return
        if args.pointer_only:
            subprocess.run([binary, "--pointer-only"], check=True, timeout=30)
            return
        if args.motion_only:
            subprocess.run([binary, "--motion-only"], check=True, timeout=45)
            return
        if args.appearance_only or not (args.names_only or args.keys_only or args.tablet_only or args.home_samples):
            suite_id = str(uuid.uuid4())
            for phase in ("record", "reopen"):
                subprocess.run([binary, "--appearance", phase, suite_id], check=True, timeout=25)
            if args.appearance_only:
                return
        if args.names_only or not (args.keys_only or args.home_samples):
            suite_id = str(uuid.uuid4())
            for phase in ("record", "reopen"):
                subprocess.run([binary, "--paired-names", phase, suite_id], check=True, timeout=15)
            if args.names_only:
                return
        if args.keys_only or not (args.home_only or args.tablet_only or args.home_samples):
            if not args.keys_only:
                subprocess.run([binary, "--zoom-only"], check=True, timeout=25)
                subprocess.run([binary, "--sessions-only"], check=True, timeout=40)
            # The actual test iPad uses the iOS 15 paste button. Keep the
            # default check on the modern system control as well.
            legacy = ["--ios15-layout"] if args.home_samples else []
            subprocess.run([binary, "--keys-only", *legacy, *command], check=True, timeout=25)
            if args.keys_only:
                return
        # The single-process matrix includes keyboard transitions, rail hit tests
        # and optional PNG renders. Keep each pass serial on a low-priority Mac.
        layout_timeout = 90
        subprocess.run([binary, *command], check=True, timeout=layout_timeout)
        if args.home_only or args.tablet_only:
            return
        # Also exercise the iOS 15 control and file layouts on a newer Catalyst runtime.
        subprocess.run([binary, "--ios15-layout"], check=True, timeout=layout_timeout)


if __name__ == "__main__":
    main()
