"""Serial Mac checks against reviewed Windows endpoints. No real devices."""
import argparse
from contextlib import contextmanager
import hashlib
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
REVIEWED_015_RC1 = "0fd6eaccadd8c598519c72c841b3aee82eae9aaa"
REVIEWED_015_PC_CADENCE = "297007b43859eec43cfde86506b5e38b0c1f4f42"
REVIEWED_015_PC_PREVIEW = "b0aec374a5c2e9ce9d89c8df7007edd14a74da01"
REVIEWED_015_RC2 = "699c496c70fe7bf568b8c77f15298934ca8d4b06"
REVIEWED_015_RC3 = "f677822cf204a72b4afda12a0beacca30c43a791"
REVIEWED_015_RC4 = "4e0095bb5a2e7c1a546f58c7fbc334e53dc0806d"
REVIEWED_015_RC5 = "930edca844124415537abf4ea7c44dca7caeb7fb"
REVIEWED_015_RC6 = "da777256bdc79a9bf2535700a2558bd46a419f7a"
REVIEWED_015_RC7 = "d01f4686e27de24b47fb1c300b55b0fae9367794"
REVIEWED_015_RC8 = "50259b0c21196b5fe7254b344d74e54652e29d0b"
REVIEWED_015_RC9 = "08b897e55afd3f2f39945bca4f0f6354eff9b4d5"
REVIEWED_015_RC12 = "e8ab61529d2b3f30c4935dd78e5d3ac99add130c"
REVIEWED_015_RC14 = "4d6f3934031f105015af72b80d3a16eee0f204f2"
REVIEWED_015_RC15 = "3a1c91f9a1e8d08d69e8fb0255a7c10e143fa88f"
REVIEWED_015_RC16 = "943599c1d7a7fec15a3fde19fe42f8af0797dca3"
REVIEWED_015_RC17 = "5630c8f2d21c39d667a4fed1d4f36b57c38493d4"
REVIEWED_015_RC18 = "659457f08f1371bd67220e02d924da4cd8b4e4b0"
REVIEWED_015_RC19 = "e598d9a0f55c96cad1556f6dc8801dc7ef55b08e"
REVIEWED_015_RC20 = "f8b390f8ac9bb8c1e79a0ddda11753b5cf0d9de2"
REVIEWED_015_RC21 = "99c65b4a2a214eabb31aeab21d8fceafb2528fb5"
REVIEWED_015_RC22 = "b5f19948093b7fdc3822f2ac9132e3263938573f"
REVIEWED_015_RC23 = "ef5f752d43bf745ff950a82cdfa7a6252e62c572"
REVIEWED_015_RC24 = "f1f61eec037daefb19b677ef24e36e950107991c"
REVIEWED_015_RC25 = "58759630387dbbf4e7481a8314850c8ac1781264"
REVIEWED_015_RC26 = "474fceb5552dab220a55b21da5732c1fe049df09"
REVIEWED_015_RC27 = "7c6b4068b441bd0a94939c9a1edeee53ce788141"
REVIEWED_015_RC28 = "ac743af50371ebc77309192acd7fcf355cb800b8"
REVIEWED_015_RC29 = "316efbab7b292edae51b9c39990ef721b96fc05f"
REVIEWED_015_RC30 = "d2504130e9c8cfab86119eefc816df1c72a6b23a"
REVIEWED_015_RC31 = "1e5ff8edce846ca03b5e285751290f6798bc7ebb"
REVIEWED_015_RC32 = "902266685c4d2f60a4e44bcf4ec3dc3dcb72a10b"
REVIEWED_015_RC33 = "900816fdde0c12744f075f17589cda57f5fb0265"
REVIEWED_015_RC34 = "755333819fa8755ede3f0ba1e78c05866cf631b5"
REVIEWED_015_RC35 = "e7193f5177af67b210ca00050ad8438272b1f190"
REVIEWED_015_RC37 = "25462bc78f71d5b7926fbdcc079a0fbdde70a277"
REVIEWED_015_RC38 = "8b882c861baacb807a3a0d91f9fdf4a2b4fae6fb"
REVIEWED_015_RC40 = "7e2e6fa25ec5d787ecaed3f36a1add7b2236fa29"
REVIEWED_015_RC41 = "103f8d186344376b3f4258682cb0a59c3c24bb1a"
REVIEWED_015_RC42 = "8d14bcf36b6fe93d834b272762c8f3bfc70a51b1"
REVIEWED_015_RC43 = "3779dd891d6442996c51a65683ba5275e475f167"
WIN_PASTE_PATCH = "988331cd49bc2184acb926a639808f7c31c48c6439758d644cbb090618230af4"
REVIEWED_MENU_FIX = "71364838631e0af13cfa1a422ba46152e693df16"
# Only explicitly reviewed pins can be selected, even if new RCs appear remotely.
REVIEWED_HOSTS = {
    20: (REVIEWED_015_RC20, "with desktop handoff and confirmed paste"),
    21: (REVIEWED_015_RC21, "including controller profiles and desktop recovery"),
    22: (REVIEWED_015_RC22, "with same-size replacement and paste limits"),
    23: (REVIEWED_015_RC23, "with device file scopes and Mac regional keys"),
    24: (REVIEWED_015_RC24, "with native desktop-end negotiation"),
    25: (REVIEWED_015_RC25, "with sidebar and video timing updates"),
    26: (REVIEWED_015_RC26, "with explicit text clipboard reads"),
    27: (REVIEWED_015_RC27, "with scoped invitation support"),
    28: (REVIEWED_015_RC28, "with host-selected visit support"),
    29: (REVIEWED_015_RC29, "with large scroll updates"),
    30: (REVIEWED_015_RC30, "with verified duplicate captures"),
    31: (REVIEWED_015_RC31, "with verified PC and mobile scroll updates"),
    32: (REVIEWED_015_RC32, "with optional short clipboard writes on the input channel"),
    33: (REVIEWED_015_RC33, "desktop clipboard v1, mobile paste, motion, onset or video"),
    34: (REVIEWED_015_RC34, "desktop clipboard recovery, mobile paste, prepared video"),
    35: (REVIEWED_015_RC35, "clipboard, Swift tab switching, motion and prepared video"),
    37: (REVIEWED_015_RC37, "Mac shortcuts, clipboard, Swift tab switching, motion and prepared video"),
    38: (REVIEWED_015_RC38, "ordinary desktop only: Swift tabs, hidden mobile link and paste"),
    40: (REVIEWED_015_RC40, "ordinary desktop, protected Mac viewer, mobile link, paste, synthetic page changes and hidden mobile video"),
    41: (REVIEWED_015_RC41, "ordinary Swift tabs, shortcuts, protected Mac viewer or synthetic login refusal"),
    42: (REVIEWED_015_RC42, "ordinary mobile link, foreground overlays and background resume"),
    43: (REVIEWED_015_RC43, "ordinary desktop clipboard only, optionally with the reviewed Win+V patch"),
}
REVIEWED_015_DISPLAY_PHASE = "cfbee367b9953d2fc1c2904776246363d657d993"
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
        if os.environ.get("HANDY_PC_HINTS_FIXTURE") == "1":
            os.environ["HANDY_PC_CLIENT_KIND"] = {"phone": "iphone", "pad": "ipad"}[kind]
        try:
            yield
        finally:
            os.environ.pop("HANDY_TEST_SIMULATOR", None)
            os.environ.pop("HANDY_PC_CLIENT_KIND", None)


def limit_interop_codecs(peer, reviewed):
    """Only the reviewed private functional fixture can use the one-worker codecs."""
    if reviewed != REVIEWED_MENU_FIX and not any(reviewed == sha for sha, _ in REVIEWED_HOSTS.values()):
        raise ValueError("A single codec worker requires a reviewed peer fixture")
    for filename, old, new, expected in (
        ("office_video.py", "self.workers = 4 if width * height >= 1280 * 720 and (os.cpu_count() or 1) >= 8 else 2",
         "self.workers = 1", 1),
        ("pc_desktop.py", "threads=2", "threads=1", 2),
    ):
        source = peer / "windows" / filename
        if source.resolve() != source or not source.is_file():
            raise ValueError("Missing private codec source")
        original = source.read_text(encoding="utf-8")
        if original.count(old) != expected:
            raise ValueError("Unexpected codec configuration")
        source.write_text(original.replace(old, new), encoding="utf-8")
    print("Private copy uses one codec worker. Functional checks only.", flush=True)


def trial_rolling_refresh(peer, reviewed):
    """Change only the disposable RC 35 sender, never its negotiated protocol."""
    source = peer / "windows/office_adaptive.py"
    if reviewed != REVIEWED_015_RC35 or source.resolve() != source or not source.is_file():
        raise ValueError("Expected the isolated RC 35 video sender")
    original = source.read_text(encoding="utf-8")
    argument = "rolling_refresh=self.mobile_tiles"
    if original.count(argument) != 1:
        raise ValueError("Unexpected RC 35 encoder configuration")
    source.write_text(original.replace(argument, "rolling_refresh=True"), encoding="utf-8")
    print("Experimental RC 35 rolling refresh in the private sender only", flush=True)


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
    checks.add_argument("--rc15", action="store_true",
                        help="check both directions against the reviewed 0.15 RC 1, including device hints")
    checks.add_argument("--rc15-mobile", type=Path, metavar="LAB",
                        help="check one mobile PC client and the reviewed 0.15 receiver on loopback")
    checks.add_argument("--rc15-link", action="store_true",
                        help="check hidden Catalyst pairing and recovery on the 0.15 PC paths")
    checks.add_argument("--rc15-video", nargs=2, metavar=("LAB", "STRATEGY"),
                        help="one 1080p60 PC trial on macOS, using office, auto or video")
    checks.add_argument("--rc15-video-mobile", nargs=2, metavar=("LAB", "STRATEGY"),
                        help="one mobile PC trial with office, auto, video or view (read-only auto)")
    candidate = parser.add_mutually_exclusive_group()
    candidate.add_argument("--pc-cadence", action="store_true",
                           help="use the reviewed 0.15 PC cadence candidate instead of RC 1")
    candidate.add_argument("--pc-preview", action="store_true",
                           help="use the reviewed 0.15 PC preview startup candidate")
    candidate.add_argument("--rc15-2", action="store_true",
                           help="use the reviewed Windows and Android 0.15 RC 2 PC endpoint")
    candidate.add_argument("--rc15-3", action="store_true",
                           help="use the reviewed Windows 0.15 RC 3 PC startup and ACK policy")
    candidate.add_argument("--rc15-4", action="store_true",
                           help="use the reviewed Windows 0.15 RC 4 sender with bounded video priming")
    candidate.add_argument("--rc15-5", action="store_true",
                           help="check the reviewed Windows 0.15 RC 5 PC path independently of Android refresh")
    candidate.add_argument("--rc15-6", action="store_true",
                           help="check the reviewed Windows 0.15 RC 6, including the optional device name channel")
    candidate.add_argument("--rc15-7", action="store_true",
                           help="check Windows 0.15 RC 7 regular sessions and time-limited guest scopes")
    candidate.add_argument("--rc15-8", action="store_true",
                           help="check Windows 0.15 RC 8 regular sessions and guest scopes with the Handy PC protocol")
    candidate.add_argument("--rc15-9", action="store_true",
                           help="check Windows 0.15 RC 9 signed visits, per-side keys and lock status")
    candidate.add_argument("--rc15-12", action="store_true",
                           help="check Windows 0.15 RC 12 desktop pause, input fences and signed visits")
    candidate.add_argument("--rc15-14", action="store_true",
                           help="check Windows 0.15 RC 14 disconnects, busy reasons and protected Mac desktop")
    candidate.add_argument("--rc15-15", action="store_true",
                           help="check Windows 0.15 RC 15 viewer and protected Mac desktop")
    candidate.add_argument("--rc15-16", action="store_true",
                           help="check Windows 0.15 RC 16 clipboard commands on an isolated Mac desktop")
    candidate.add_argument("--rc15-17", action="store_true",
                           help="check Windows 0.15 RC 17 with a paired, pausable Mac desktop")
    candidate.add_argument("--rc15-18", action="store_true",
                           help="check Windows 0.15 RC 18 with an optional Mac IME position")
    candidate.add_argument("--rc15-19", action="store_true",
                           help="check Windows 0.15 RC 19 with 104 physical keys")
    for number, (_, description) in reversed(REVIEWED_HOSTS.items()):
        candidate.add_argument(f"--rc15-{number}", dest="host_rc", action="store_const", const=number,
                               help=f"check Windows 0.15 RC {number} {description}")
    candidate.add_argument("--pc-phase", choices=("off", "on"),
                           help="W-031, fixed experimental peer and prepared mobile video only")
    parser.add_argument("--sessions-only", nargs="?", choices=("swift", "windows", "lock", "login-guard", "caret", "handoff", "presence", "clipboard", "selected", "motion", "onset", "video", "scroll", "repeat", "keys", "both"), const="both",
                        help="test isolated TLS desktops, clipboard, motion, keys, scroll or capture. "
                             "login-guard checks the ordinary Apple client against a synthetic RC 40/41 login offer")
    parser.add_argument("--display-clock", action="store_true",
                        help="publish synthetic video surfaces at 60 Hz independently of desktop sampling")
    parser.add_argument("--source-age-ms", type=int, choices=(3, 8, 13),
                        help="shift the artificial display once during warm-up for matched phase comparisons")
    parser.add_argument("--synthetic-surface", choices=("pool", "opaque", "odd-copy", "odd-pool", "opaque-900", "opaque-720"),
                        help="compare 1080p, 900p, 720p or padded 1661 pixel inputs against Windows RC 31–33, 35 or 37")
    parser.add_argument("--timer-only", action="store_true",
                        help="keep the synthetic 60 Hz offers but disable source phase tracking in the fixture")
    parser.add_argument("--release-motion", action="store_true",
                        help="build the synthetic motion or video host with Swift release optimizations and one worker")
    parser.add_argument("--low-load-interop", action="store_true",
                        help="use one video worker in the private RC 20–32 desktop/mobile or RC 38/40/42 mobile fixture")
    parser.add_argument("--return-timing", action="store_true",
                        help="time RC 38/40/42 ordinary mobile resume without the artificial 120 ms input delay")
    parser.add_argument("--paste-only", action="store_true",
                        help="exercise native and mobile Paste against the in-memory 0.15 RC 19–35/37 receiver")
    parser.add_argument("--paste-input", action="store_true",
                        help="require one legacy and two short writes on the RC 32–35/37 synthetic paste endpoint")
    parser.add_argument("--input-only", action="store_true",
                        help="check paired desktop pointer, shortcuts and input recovery only (with --rc15)")
    parser.add_argument("--source-cadence", action="store_true",
                        help="count repeated source frames and H.264 submissions in prepared RC 8 or 34/35/37 trials")
    parser.add_argument("--pc-names", action="store_true",
                        help="verify one post-ACK name exchange with an approved mobile PC video session")
    parser.add_argument("--weak-link", action="store_true",
                        help="use 180 ms RTT and 1800 kbps downstream for PC video, RC 32/33/35/37 release motion "
                             "or RC 35/37 release video with --display-clock")
    parser.add_argument("--bandwidth-drop", action="store_true",
                        help="reduce RC 35/37 video downstream from 10 to 1.8 Mbps for seconds 4–10, RTT stays 4 ms")
    parser.add_argument("--prepared-motion", action="store_true",
                        help="use the 16-frame ping-pong source from Windows video_path_probe")
    parser.add_argument("--trial-rolling-refresh", action="store_true",
                        help="compare RC 35 strip refresh on the Mac sink or hidden tablet, test copy only")
    hidden = parser.add_mutually_exclusive_group()
    hidden.add_argument("--hidden-pad", dest="hidden", action="store_const", const="pad",
                        help="measure prepared RC 34/35/37/40 video callbacks in a hidden Catalyst tablet")
    hidden.add_argument("--hidden-phone", dest="hidden", action="store_const", const="phone",
                        help="measure prepared RC 40 video callbacks in a hidden Catalyst phone")
    parser.add_argument("--cycle-keyboard", action="store_true",
                        help="exercise the Windows keyboard and shortcut bar during RC 40 hidden playback")
    parser.add_argument("--preview-clipboard-sync", action="store_true",
                        help="use only the reviewed RC 32 private copy with the proposed A-067 text extension")
    parser.add_argument("--preview-win-paste", action="store_true",
                        help="apply the A-083 candidate to a temporary RC 43 desktop clipboard fixture")
    parser.add_argument("--clipboard-menu-fix", action="store_true",
                        help="test legacy paste with the post-RC 32 fix or RC 33–35/37 without independent sync")
    parser.add_argument("--preload-decoder", action="store_true",
                        help="measure a single PyAV import during the release onset idle interval")
    args = parser.parse_args()
    host_rc = args.host_rc or 0
    if (host_rc == 43 or args.preview_win_paste) and not (
            host_rc == 43 and args.rc15 and args.sessions_only == "clipboard"):
        parser.error("RC 43 and --preview-win-paste require --rc15 --rc15-43 --sessions-only clipboard")
    if host_rc == 42 and not (args.rc15_link and args.low_load_interop and not args.paste_only):
        parser.error("--rc15-42 requires --rc15-link --low-load-interop without --paste-only")
    if host_rc == 41 and not (args.rc15 and args.sessions_only in ("keys", "lock", "login-guard", "swift")):
        parser.error("--rc15-41 requires --rc15 --sessions-only keys, lock, login-guard or swift")
    product_clipboard = host_rc in (33, 34, 35, 37, 43) and args.sessions_only == "clipboard"
    mobile_paste = args.rc15_link and args.paste_only and not args.sessions_only
    film = args.rc15_video or args.rc15_video_mobile
    # Prepared video exercises the Windows sender. The motion sessions below
    # test the opposite direction, where the reviewed versions share the video path.
    hidden40 = (host_rc == 40 and args.hidden is not None and args.rc15_video_mobile is not None
                and not args.source_cadence and not args.trial_rolling_refresh)
    if args.cycle_keyboard and not hidden40:
        parser.error("--cycle-keyboard requires RC 40 hidden mobile video")
    prepared_sender = ((host_rc in (34, 35, 37) or hidden40) and film and film[1] == "auto" and args.prepared_motion
                       and not args.sessions_only and not args.pc_names and args.pc_phase is None)
    if args.hidden and not (prepared_sender and args.rc15_video_mobile and (args.hidden == "pad" or hidden40)):
        parser.error("hidden video requires RC 34/35/37 (tablet) or RC 40 (tablet or phone) "
                     "--rc15-video-mobile LAB auto --prepared-motion")
    if args.trial_rolling_refresh and not (prepared_sender and host_rc == 35
                                           and (args.rc15_video or args.hidden == "pad")):
        parser.error("--trial-rolling-refresh needs RC 35 prepared automatic video and a local sink")
    viewer = host_rc in (33, 35, 37) and args.rc15 and args.sessions_only in ("motion", "onset", "video")
    switch_tabs = host_rc in (35, 37, 38, 40, 41) and args.rc15 and args.sessions_only == "swift"
    ordinary_link = host_rc in (38, 40, 42) and args.rc15_link and args.low_load_interop
    page_shift = host_rc == 40 and args.rc15 and args.sessions_only == "scroll"
    # Windows is only the viewer here. The Swift host is an in-memory test
    # with a loopback listener, no system login and no restart capability.
    protected_mac = host_rc in (40, 41) and args.rc15 and args.sessions_only == "lock"
    login_guard = args.sessions_only == "login-guard"
    if login_guard and not (host_rc in (40, 41) and args.rc15):
        parser.error("--sessions-only login-guard requires --rc15 with --rc15-40 or --rc15-41")
    if args.return_timing and (not ordinary_link or args.paste_only):
        parser.error("--return-timing requires RC 38/40/42 --rc15-link --low-load-interop without --paste-only")
    shortcut_keys = args.sessions_only == "keys"
    if shortcut_keys and not (host_rc in (37, 41) and args.rc15):
        parser.error("--sessions-only keys requires --rc15 with --rc15-37 or --rc15-41")
    if host_rc >= 33 and not (mobile_paste or ordinary_link or (args.rc15 and product_clipboard)
                              or viewer or prepared_sender or switch_tabs or shortcut_keys or page_shift or protected_mac
                              or login_guard):
        parser.error(f"--rc15-{host_rc} requires a reviewed desktop session, --rc15-link --paste-only "
                     "or RC 34/35/37 or hidden RC 40 prepared automatic video")
    if args.preview_clipboard_sync and not (args.rc15 and host_rc == 32 and args.sessions_only == "clipboard"):
        parser.error("--preview-clipboard-sync requires --rc15 --rc15-32 --sessions-only clipboard")
    if args.clipboard_menu_fix and not (args.rc15 and host_rc in (32, 33, 34, 35, 37) and args.sessions_only == "clipboard"
                                        and not args.preview_clipboard_sync):
        parser.error("--clipboard-menu-fix requires --rc15 with --rc15-32 through --rc15-35 or --rc15-37 "
                     "and --sessions-only clipboard without the preview")
    host_selected = host_rc >= 28
    native_end = host_rc >= 24
    recovery_peer = host_rc >= 21
    handoff_peer = host_rc in REVIEWED_HOSTS
    if args.low_load_interop and (not (args.rc15 or args.rc15_link) or not handoff_peer
                                 or args.input_only or args.sessions_only):
        parser.error("--low-load-interop requires RC 20–32 desktop/mobile or the ordinary RC 38/40/42 mobile link")
    full_keys = args.rc15_19 or handoff_peer
    caret_peer = args.rc15_17 or args.rc15_18 or full_keys
    pause_peer = args.rc15_12 or args.rc15_14 or args.rc15_15 or args.rc15_16 or caret_peer
    if args.sessions_only and (not args.rc15 or not pause_peer or args.input_only):
        parser.error("--sessions-only requires --rc15 and a reviewed desktop version without --input-only")
    if args.synthetic_surface and (not args.display_clock or host_rc not in (31, 32, 33, 35, 37)):
        parser.error("--synthetic-surface requires --display-clock and --rc15-31 through --rc15-33, --rc15-35 or --rc15-37")
    if args.source_age_ms is not None and not args.display_clock:
        parser.error("--source-age-ms requires --display-clock")
    if args.timer_only and not args.display_clock:
        parser.error("--timer-only requires --display-clock")
    if args.display_clock and args.sessions_only != "video":
        parser.error("--display-clock requires --sessions-only video")
    if args.release_motion and args.sessions_only not in ("motion", "onset", "video"):
        parser.error("--release-motion requires --sessions-only motion, onset or video")
    if args.sessions_only == "onset" and host_rc not in (31, 32, 33, 35, 37):
        parser.error("--sessions-only onset requires --rc15 with --rc15-31 through --rc15-33, --rc15-35 or --rc15-37")
    if args.preload_decoder and not (args.release_motion and args.sessions_only == "onset"):
        parser.error("--preload-decoder requires --sessions-only onset --release-motion")
    if args.sessions_only == "repeat" and host_rc not in (30, 31, 32):
        parser.error("--sessions-only repeat requires --rc15 with --rc15-30 through --rc15-32")
    if args.sessions_only == "scroll" and host_rc < 29:
        parser.error("--sessions-only scroll requires --rc15 with RC 29–32 or 40")
    if args.sessions_only == "video" and not (args.release_motion and native_end):
        parser.error("--sessions-only video requires --rc15 --release-motion and --rc15-24 through --rc15-33, --rc15-35 or --rc15-37")
    if args.sessions_only == "motion" and host_rc < 23:
        parser.error("--sessions-only motion requires --rc15 and --rc15-23 through --rc15-33, --rc15-35 or --rc15-37")
    if args.sessions_only == "selected" and host_rc < 27:
        parser.error("--sessions-only selected requires --rc15 and --rc15-27 through --rc15-32")
    if args.sessions_only == "clipboard" and host_rc < 25:
        parser.error("--sessions-only clipboard requires --rc15 and --rc15-25 through --rc15-35 or --rc15-37")
    if args.sessions_only == "presence" and not handoff_peer:
        parser.error("--sessions-only presence requires --rc15 and --rc15-20 through --rc15-32")
    if args.sessions_only == "handoff" and not handoff_peer:
        parser.error("--sessions-only handoff requires --rc15 and --rc15-20 through --rc15-32")
    if args.sessions_only == "caret" and not caret_peer:
        parser.error("--sessions-only caret requires --rc15 and --rc15-17 through --rc15-32")
    if args.paste_only and not (args.rc15_link and full_keys):
        parser.error("--paste-only requires --rc15-link and RC 19–35, 37, 38 or 40")
    if args.paste_input and not (mobile_paste and host_rc in (32, 33, 34, 35, 37, 38, 40)):
        parser.error("--paste-input requires --rc15-link --paste-only and RC 32–35, 37, 38 or 40")
    if args.input_only and not args.rc15:
        parser.error("--input-only requires --rc15")
    if args.pc_phase is not None and (not args.rc15_video_mobile or not args.prepared_motion
                                      or film[1] not in ("auto", "view")):
        parser.error("--pc-phase requires --rc15-video-mobile LAB auto|view --prepared-motion")
    timed_video = (args.rc15 and host_rc in (35, 37) and args.release_motion
                   and args.sessions_only == "video" and args.display_clock)
    if args.bandwidth_drop and (not timed_video or args.weak_link):
        parser.error("--bandwidth-drop requires RC 35/37 release video with --display-clock and without --weak-link")
    timed_gesture = (args.rc15 and args.release_motion and host_rc in (32, 33, 35, 37)
                     and args.sessions_only == "motion")
    weak_motion = args.weak_link and (timed_video or timed_gesture)
    if args.weak_link and not (film or weak_motion):
        parser.error("--weak-link requires PC video, RC 32/33/35/37 release motion or RC 35/37 release video with --display-clock")
    if args.prepared_motion and not film:
        parser.error("--prepared-motion is only available for the 0.15 PC video probe")
    if film and film[1] not in ("office", "auto", "video") and not (args.rc15_video_mobile and film[1] == "view"):
        parser.error("expected office, auto or video, or view for mobile")
    if args.rc14_clock and args.rc14_clock[1] not in ("coding", "source60"):
        parser.error("--rc14-clock needs a lab directory and coding or source60")
    mobile = args.rc15_mobile or args.rc14_mobile
    link = args.rc14_link or args.rc15_link
    rc15 = args.rc15 or args.rc15_mobile is not None or args.rc15_link or bool(film)
    modern = args.rc15_9 or pause_peer
    guests = args.rc15_7 or args.rc15_8 or modern
    names = args.rc15_6 or guests
    if args.pc_names and (not names or not args.rc15_video_mobile or not args.prepared_motion
                          or film[1] not in ("auto", "view")):
        parser.error("--pc-names requires a reviewed RC 6–9, 12, 14–32 and --rc15-video-mobile LAB auto|view --prepared-motion")
    rc8_cadence = (args.rc15_8 and args.rc15_video_mobile and args.prepared_motion
                   and film[1] in ("auto", "view"))
    if args.source_cadence and not (rc8_cadence or prepared_sender):
        parser.error("--source-cadence requires prepared RC 8 mobile auto|view or RC 34/35/37 auto video")
    telemetry = args.rc15_5 or names
    if (args.pc_cadence or args.pc_preview or args.rc15_2 or args.rc15_3 or args.rc15_4 or telemetry) and not rc15:
        parser.error("PC candidates require a 0.15 check")
    current = rc15 or args.rc14 or mobile is not None or bool(args.rc14_clock) or link
    pc_media = args.rc4 or current
    local_files = args.rc3 or pc_media
    styled = args.rc13 or args.rc2 or local_files
    reviewed = REVIEWED_RC if args.rc or args.rc_media or args.rc_rate else REVIEWED
    for flag in ("HANDY_PC_SPLIT_FIXTURE", "HANDY_PC_STYLED_FIXTURE", "HANDY_PC_LOCAL_FILES_FIXTURE",
                 "HANDY_PC_REGIONS_FIXTURE", "HANDY_PC_HINTS_FIXTURE", "HANDY_PC_CLIENT_KIND",
                 "HANDY_NAMES_ROLE", "HANDY_NAMES_HOST_DIR", "HANDY_DEVICE_NAMES_FIXTURE",
                 "HANDY_GUEST_FIXTURE", "HANDY_GUEST_ROLE", "HANDY_PC_RC9_FIXTURE", "HANDY_PC_RC12_FIXTURE",
                 "HANDY_PC_RC14_FIXTURE", "HANDY_PC_RC16_FIXTURE", "HANDY_PC_CARET_FIXTURE",
                 "HANDY_PC_RC19_FIXTURE", "HANDY_PC_RC20_FIXTURE", "HANDY_PC_RC22_FIXTURE", "HANDY_PC_RC37_KEYS",
                 "HANDY_PC_RC24_FIXTURE", "HANDY_PC_RC26_FIXTURE", "HANDY_PC_RC27_FIXTURE", "HANDY_PC_RC28_FIXTURE", "HANDY_PC_MOTION_FIXTURE", "HANDY_RELEASE_MOTION",
                 "HANDY_MOTION_HOST", "HANDY_MOTION_GESTURE", "HANDY_PC_VIDEO16_FIXTURE", "HANDY_PC_VIDEO_CLOCK",
                 "HANDY_PC_TIMER_ONLY", "HANDY_PC_SOURCE_AGE_MS", "HANDY_PC_SYNTHETIC_SURFACE", "HANDY_PC_ONSET",
                 "HANDY_PC_PRELOAD_AV", "HANDY_PC_MOTION_WEAK", "HANDY_PC_BANDWIDTH_DROP",
                 "HANDY_TABS_HOST", "HANDY_TABS_VIEWER", "HANDY_LOCK_HOST", "HANDY_CARET_HOST", "HANDY_CARET_MODE"):
        os.environ.pop(flag, None)
    if shortcut_keys:
        os.environ["HANDY_PC_RC37_KEYS"] = "1"
    if host_selected:
        os.environ["HANDY_PC_RC28_FIXTURE"] = "1"
    if host_rc >= 27:
        os.environ["HANDY_PC_RC27_FIXTURE"] = "1"
    if host_rc >= 26:
        os.environ["HANDY_PC_RC26_FIXTURE"] = "1"
    if styled:
        reviewed = REVIEWED_013_RC2 if args.rc2 else REVIEWED_013
        os.environ["HANDY_PC_STYLED_FIXTURE"] = "1"
    if local_files:
        reviewed = REVIEWED_013_RC4 if args.rc4 else REVIEWED_013_RC3
        os.environ["HANDY_PC_LOCAL_FILES_FIXTURE"] = "1"
    if current:
        reviewed = REVIEWED_015_RC1 if rc15 else REVIEWED_014_RC1
    if rc15:
        if args.pc_cadence:
            reviewed = REVIEWED_015_PC_CADENCE
        elif args.pc_preview:
            reviewed = REVIEWED_015_PC_PREVIEW
        elif args.rc15_2:
            reviewed = REVIEWED_015_RC2
        elif args.rc15_3:
            reviewed = REVIEWED_015_RC3
        elif args.rc15_4:
            reviewed = REVIEWED_015_RC4
        elif args.rc15_5:
            reviewed = REVIEWED_015_RC5
        elif args.rc15_6:
            reviewed = REVIEWED_015_RC6
        elif args.rc15_7:
            reviewed = REVIEWED_015_RC7
        elif args.rc15_8:
            reviewed = REVIEWED_015_RC8
        elif args.rc15_9:
            reviewed = REVIEWED_015_RC9
        elif pause_peer:
            reviewed = REVIEWED_015_RC12
            if args.rc15_14 or args.rc15_15 or args.rc15_16 or caret_peer:
                reviewed = REVIEWED_015_RC15 if args.rc15_15 else REVIEWED_015_RC14
                os.environ["HANDY_PC_RC14_FIXTURE"] = "1"
            if args.rc15_16 or caret_peer:
                reviewed = REVIEWED_015_RC16
                os.environ["HANDY_PC_RC16_FIXTURE"] = "1"
            if caret_peer:
                reviewed = REVIEWED_015_RC18 if args.rc15_18 else REVIEWED_015_RC17
                if full_keys:
                    reviewed = REVIEWED_015_RC19
                    os.environ["HANDY_PC_RC19_FIXTURE"] = "1"
                    if handoff_peer:
                        reviewed = (REVIEWED_MENU_FIX if args.clipboard_menu_fix and not product_clipboard
                                    else REVIEWED_HOSTS[host_rc][0])
                        os.environ["HANDY_PC_RC20_FIXTURE"] = "1"
                        if host_rc >= 24:
                            os.environ["HANDY_PC_RC24_FIXTURE"] = "1"
                        if host_rc >= 22:
                            os.environ["HANDY_PC_RC22_FIXTURE"] = "1"
                os.environ["HANDY_PC_CARET_FIXTURE"] = "1"
            os.environ["HANDY_PC_RC12_FIXTURE"] = "1"
        elif args.pc_phase is not None:
            reviewed = REVIEWED_015_DISPLAY_PHASE
        os.environ["HANDY_PC_HINTS_FIXTURE"] = "1"
    if pc_media:
        os.environ["HANDY_PC_REGIONS_FIXTURE"] = "1"
    if args.rc or args.rc_rate or styled:
        os.environ["HANDY_PC_SPLIT_FIXTURE"] = "1"
    os.chdir(ROOT)
    os.nice(15)
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.pop("PYTEST_ADDOPTS", None)
    for key in ("HANDY_TEST_SIMULATOR", "HANDY_TEST_DISPLAY_SIMULATOR", "HANDY_SYNC_HOST", "HANDY_WIN_PASTE_CHECK",
                "HANDY_SYNC_PREVIEW", "HANDY_TEST_MENU_PASTE", "HANDY_SYNC_RC33", "HANDY_TEST_SYNC_VIEWER"):
        os.environ.pop(key, None)
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[key] = "1"
    sys.dont_write_bytecode = True
    import pytest

    # The real desktop viewer imports these read-only appearance tables.
    # Keep the archive limited to source and the two explicitly reviewed files.
    design = ("docs/handy-design/tokens.json", "docs/handy-design/devices.json") if modern else ()
    source = subprocess.check_output(
        ["git", "--no-replace-objects", "archive", "--format=tar", reviewed, "--", "windows/*.py", "tests/*.py", *design]
    )
    with tempfile.TemporaryDirectory(prefix="handy-loopback-") as directory:
        peer = Path(directory).resolve()
        with tarfile.open(fileobj=io.BytesIO(source)) as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                if not entry.isfile() or not (entry.name.endswith(".py") or entry.name in design):
                    raise ValueError("Unexpected receiver archive entry")
                archive.extract(entry, peer, filter="data")
        if args.preview_win_paste:
            patch = (ROOT / "docs/collaboration/windows-paste-after-mac-copy-43.patch").read_bytes()
            if reviewed != REVIEWED_015_RC43 or hashlib.sha256(patch).hexdigest() != WIN_PASTE_PATCH:
                raise ValueError("Unexpected Win+V candidate or Windows base")
            # Apply only to the disposable source archive, never a checkout.
            subprocess.run(["git", "apply", "--no-index", "--whitespace=error", "-"],
                           cwd=peer, input=patch, check=True)
            print("A-083 candidate applied to private RC 43 sources only.", flush=True)
            os.environ["HANDY_WIN_PASTE_CHECK"] = "1"
        if protected_mac or login_guard or page_shift or prepared_sender or switch_tabs or shortcut_keys or (mobile_paste and host_rc in REVIEWED_HOSTS) or (
                host_rc == 32 and args.sessions_only in ("swift", "windows", "lock")):
            limit_interop_codecs(peer, reviewed)
            if args.trial_rolling_refresh:
                trial_rolling_refresh(peer, reviewed)
        elif args.low_load_interop or args.sessions_only in ("motion", "onset", "video", "clipboard", "selected"):
            limit_interop_codecs(peer, reviewed)
            if host_rc >= 23:
                os.environ["HANDY_PC_MOTION_FIXTURE"] = "1"
                if args.sessions_only == "onset":
                    os.environ["HANDY_PC_ONSET"] = "1"
                    if args.preload_decoder:
                        os.environ["HANDY_PC_PRELOAD_AV"] = "1"
                if args.release_motion:
                    os.environ["HANDY_RELEASE_MOTION"] = "1"
                    if weak_motion:
                        os.environ["HANDY_PC_MOTION_WEAK"] = "1"
                    if args.bandwidth_drop:
                        os.environ["HANDY_PC_BANDWIDTH_DROP"] = "1"
                    if args.sessions_only == "video":
                        os.environ["HANDY_PC_VIDEO16_FIXTURE"] = "1"
                        if args.display_clock:
                            os.environ["HANDY_PC_VIDEO_CLOCK"] = "1"
                            if args.synthetic_surface:
                                os.environ["HANDY_PC_SYNTHETIC_SURFACE"] = args.synthetic_surface
                            if args.source_age_ms is not None:
                                os.environ["HANDY_PC_SOURCE_AGE_MS"] = str(args.source_age_ms)
                            if args.timer_only:
                                os.environ["HANDY_PC_TIMER_ONLY"] = "1"
        (peer / "tests/__init__.py").touch()
        sys.path[:0] = [str(peer), str(ROOT)]
        if args.clipboard_menu_fix:
            if reviewed != (REVIEWED_HOSTS[host_rc][0] if product_clipboard else REVIEWED_MENU_FIX):
                raise ValueError("Unexpected clipboard shortcut peer")
            os.environ["HANDY_TEST_MENU_PASTE"] = "1"
        elif product_clipboard:
            if reviewed != REVIEWED_HOSTS[host_rc][0]:
                raise ValueError("Unexpected desktop clipboard peer")
            os.environ["HANDY_SYNC_RC33"] = "1"
        elif args.preview_clipboard_sync:
            if reviewed != REVIEWED_015_RC32:
                raise ValueError("Unexpected clipboard preview peer")
            from scripts.apple_clipboard_preview import adapt
            adapt(peer)
            os.environ["HANDY_SYNC_PREVIEW"] = "1"
        if args.sessions_only == "repeat":
            if reviewed not in (REVIEWED_015_RC30, REVIEWED_015_RC31, REVIEWED_015_RC32):
                raise ValueError("Unreviewed duplicate capture fixture")
            limit_interop_codecs(peer, reviewed)
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            from scroll_replay import verify_repeat
            return verify_repeat(peer)
        if page_shift:
            if reviewed != REVIEWED_015_RC40:
                raise ValueError("Unexpected page shift source")
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            from scroll_replay import verify_page_shifts
            return verify_page_shifts(peer)
        if args.sessions_only == "scroll":
            if reviewed not in (REVIEWED_015_RC29, REVIEWED_015_RC30, REVIEWED_015_RC31, REVIEWED_015_RC32):
                raise ValueError("Unreviewed scroll fixture")
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            from scroll_replay import verify
            return verify(peer, mobile_capture=reviewed in (REVIEWED_015_RC31, REVIEWED_015_RC32))
        from tests import pc_synthetic_host, test_office_server, test_office_session_v3
        from windows import office_server

        modules = [pc_synthetic_host, test_office_server, test_office_session_v3, office_server]
        if reviewed == REVIEWED_015_RC43:
            from windows import mobile_clipboard_win32, pc_sync, pc_sync_link, pc_sync_native, pc_win_shortcuts
            modules.extend([mobile_clipboard_win32, pc_sync, pc_sync_link, pc_sync_native, pc_win_shortcuts])
        if reviewed in (REVIEWED_015_RC38, REVIEWED_015_RC40, REVIEWED_015_RC41, REVIEWED_015_RC42, REVIEWED_015_RC43):
            from windows import unattended
            modules.append(unattended)
            if office_server.OfficeReceiver.login_only is not False or office_server.OfficeReceiver.restart is not None:
                raise RuntimeError("RC 38/40/41/42/43 tests require the ordinary synthetic desktop with no restart handler")
        if local_files:
            from windows import file_permissions, file_grants, file_transfer
            modules.extend([file_permissions, file_grants, file_transfer])
        if pc_media:
            from windows import office_adaptive, office_delta
            modules.extend([office_adaptive, office_delta])
        if styled:
            from windows import mobile_clipboard, pc_clipboard, pc_pairing
            modules.extend([mobile_clipboard, pc_clipboard, pc_pairing])
        if rc15:
            from windows import device_profiles, file_access, pc_client, pc_desktop
            modules.extend([device_profiles, file_access, pc_client, pc_desktop])
        if names:
            from windows import device_names, device_directory, device_name_wire
            modules.extend([device_names, device_directory, device_name_wire])
            os.environ["HANDY_DEVICE_NAMES_FIXTURE"] = "1"
        if guests:
            from windows import pc_share
            modules.append(pc_share)
            os.environ["HANDY_GUEST_FIXTURE"] = "1"
        if modern:
            from windows import pc_controls, pc_keymap, pc_viewer
            modules.extend([pc_controls, pc_keymap, pc_viewer])
            if handoff_peer:
                from windows import desktop_release
                modules.append(desktop_release)
            if recovery_peer:
                from windows import pc_picture, pc_recovery
                modules.extend([pc_picture, pc_recovery])
            os.environ["HANDY_PC_RC9_FIXTURE"] = "1"
        if args.pc_phase is not None:
            from tests import pc_display_phase
            modules.append(pc_display_phase)
        if args.source_cadence:
            from windows import office_video
            modules.append(office_video)
        for module in modules:
            if not Path(module.__file__).resolve().is_relative_to(peer):
                raise RuntimeError("Unexpected receiver source")
        if args.rc14_clock or link or film:
            sys.path.insert(0, str(ROOT / "scripts/mobile-lab"))
            try:
                if link:
                    from build import catalyst
                    from windows_link import run_suite
                    with catalyst(link=True) as binary:
                        run_suite(binary, test_office_server.service, paste_only=args.paste_only,
                                  paste_input=args.paste_input, return_timing=args.return_timing)
                        if args.low_load_interop and not args.paste_only and not args.return_timing:
                            # Reuse the compiled client. Each run still has its own synthetic endpoints.
                            run_suite(binary, test_office_server.service, paste_only=True)
                    return 0
                if film:
                    from windows_clock import measure_video
                    measure_video(Path(film[0]), film[1], reviewed, test_office_server.service,
                                  mobile=bool(args.rc15_video_mobile), prepared=args.prepared_motion,
                                  weak=args.weak_link, require_status=telemetry or args.pc_phase is not None,
                                  stop_motion=bool(prepared_sender), hidden=args.hidden,
                                  rolling_trial=args.trial_rolling_refresh, cycle_keyboard=args.cycle_keyboard,
                                  phase=args.pc_phase, names=args.pc_names,
                                  codec=office_video.H264Encoder if args.source_cadence else None)
                    return 0
                from windows_clock import measure
                folder, scene = args.rc14_clock
                measure(Path(folder), scene, reviewed, test_office_server.service)
                return 0
            finally:
                sys.path.pop(0)
        client = "Mobile PC" if mobile else "Mac app model"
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
        if current:
            cases.extend(["scripts/test_apple_loopback.py::test_swift_reconnect[desktop]",
                          "scripts/test_apple_loopback.py::test_swift_input_recovery"])
        if mobile is not None:
            # The reviewed Windows receiver runs here, never on a paired computer.
            cases = ["scripts/test_apple_loopback.py::" + name for name in (
                "test_swift_hello_only", "test_swift_desktop[view]", "test_swift_desktop[desktop]",
                "test_swift_reconnect[desktop]", "test_swift_input_recovery", "test_swift_files",
            )]
        if rc15:
            cases.append("scripts/test_apple_loopback.py::test_swift_reconnect[controller]")
        if names:
            cases.extend("scripts/test_apple_loopback.py::test_apple_name_client[" + role + "]"
                         for role in ("desktop", "controller", "files"))
            if mobile is None:
                cases.append("scripts/test_apple_loopback.py::test_windows_name_client")
        if guests:
            if mobile is None:
                cases.extend("scripts/test_apple_diagnostics.py::test_guest_entry[" + role + "]"
                             for role in ("view", "control", "files"))
            cases.extend("scripts/test_apple_loopback.py::test_apple_guest[" + role + "]"
                         for role in ("view", "control", "files"))
        # Keep the probe binary, synthetic credentials, receipts and media
        # under the same disposable parent as the reviewed sources. Pytest
        # normally retains the last three sessions in the shared temp root.
        if args.input_only:
            cases = ["scripts/test_apple_diagnostics.py::test_stages_and_temporary_identity[permanent]",
                     "scripts/test_apple_loopback.py::test_swift_input_recovery"]
        if args.input_only and modern and mobile is None:
            cases.append("scripts/test_apple_loopback.py::test_windows_split_mac")
        if modern and mobile is None:
            cases.append("scripts/test_apple_loopback.py::test_windows_approval_and_lock")
            if full_keys:
                cases.extend(["scripts/test_apple_keyboard.py", "scripts/test_apple_resolution.py"])
            if not args.input_only:
                cases.extend(["scripts/test_apple_diagnostics.py::test_two_way_saved_apple_pairing",
                              "scripts/test_apple_diagnostics.py::test_guest_saved_host_isolation",
                              "scripts/test_apple_diagnostics.py::test_guest_entry[clipboard]"])
        selection = ("scripts/test_apple_diagnostics.py::test_selected_host_visit" if host_selected else
                     "scripts/test_apple_diagnostics.py::test_selected_visit_legacy" if host_rc == 27 else None)
        if selection and modern and mobile is None and not args.input_only:
            cases.append(selection)
        if pause_peer and mobile is None and not args.input_only:
            sessions = ["scripts/test_apple_multisession.py"]
            if args.sessions_only in ("video", "onset") or weak_motion:
                sessions = ["scripts/test_apple_multisession.py::test_windows_motion_mac"]
            elif args.sessions_only == "motion":
                sessions = ["scripts/test_apple_multisession.py::test_windows_motion_mac",
                            "scripts/test_apple_loopback.py::test_mac_scroll_replay"]
            elif shortcut_keys:
                sessions = ["scripts/test_apple_keyboard.py"]
                if reviewed == REVIEWED_015_RC41:
                    # Headless cases only, with fresh temporary books. Exclude
                    # the native settings window and its real event loop.
                    suite = peer / "tests/test_pc_shortcut_order.py"
                    sessions.extend(f"{suite}::{case}" for case in (
                        "test_titles_follow_target_and_wire_order",
                        "test_auto_title_is_not_identity_or_user_text",
                        "test_legacy_read_cancel_noop_failed_and_successful_migration",
                        "test_reorder_rejects_stale_or_malformed_input_preserves_other_edits",
                        "test_invalid_data_never_overwritten",
                    ))
            elif args.sessions_only in ("swift", "windows"):
                sessions += ["-k", f"test_{args.sessions_only}_switches"]
            elif login_guard:
                os.environ["HANDY_PC_LOGIN_GUARD_FIXTURE"] = "1"
                sessions = ["scripts/test_apple_loopback.py::test_swift_login_boundary"]
            elif protected_mac:
                sessions = ["scripts/test_apple_loopback.py::test_windows_approval_and_lock",
                            "scripts/test_apple_multisession.py::test_windows_locked_mac"]
            elif args.sessions_only == "lock":
                sessions += ["-k", "test_windows_locked"]
            elif args.sessions_only == "caret":
                sessions += ["-k", "test_windows_caret"]
            elif args.sessions_only == "selected":
                sessions = [selection]
            elif args.clipboard_menu_fix:
                sessions = ["scripts/test_apple_clipboard_preview.py::" + name for name in (
                    "test_windows_menu_copy_keeps_its_revision", "test_mac_preserves_the_windows_menu_copy")]
            elif args.preview_clipboard_sync or product_clipboard:
                sessions = ["scripts/test_apple_clipboard_preview.py::" + name for name in (
                    "test_windows_controls_mac", "test_mac_controls_windows")]
                if product_clipboard:
                    sessions.append("scripts/test_apple_clipboard_preview.py::test_windows_sync_viewer")
                    sessions.append("scripts/test_apple_clipboard_preview.py::test_mac_sync_viewer")
                if args.preview_win_paste:
                    sessions.append("scripts/test_apple_clipboard_preview.py::test_win_v_during_mac_menu_import")
            elif args.sessions_only == "clipboard":
                sessions = ["scripts/test_apple_diagnostics.py::" + name for name in (
                    "test_stages_and_temporary_identity[permanent]",
                    "test_stages_and_temporary_identity[success]",
                    "test_guest_entry[view]", "test_guest_entry[control]",
                    "test_guest_entry[clipboard]", "test_guest_saved_host_isolation")]
            elif args.sessions_only == "presence":
                sessions = ["scripts/test_apple_multisession.py::test_swift_presence_windows"]
            elif args.sessions_only == "handoff":
                sessions += ["-k", "handoff"]
            cases = sessions if args.sessions_only else cases + sessions
        if args.low_load_interop:
            for name in ("test_swift_files", "test_swift_file_recovery", "test_swift_hello_only",
                         "test_windows_mac_video", "test_windows_mac_live_video", "test_windows_mac_edit",
                         "test_windows_mac_preview"):
                extra = "scripts/test_apple_loopback.py::" + name
                if extra not in cases:
                    cases.append(extra)
        scratch = peer / "test-data"
        if scratch.exists() or scratch.is_symlink():
            raise RuntimeError("Test data path must be fresh")
        with mobile_peer(mobile):
            return pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp", str(scratch),
                                "--import-mode=importlib", "--tb=short",
                                *(["-s"] if args.sessions_only else []), *cases])


if __name__ == "__main__":
    sys.exit(main())
