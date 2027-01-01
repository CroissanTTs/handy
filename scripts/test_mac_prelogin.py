"""No network, real devices, system changes, or personal data."""
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location("prelogin", Path(__file__).with_name("check-mac-prelogin.py"))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

ADDRESS = "192.0.2.42"
TABLE = """Proto Recv-Q Send-Q Local Address Foreign Address (state)
tcp4  0 0 192.0.2.42.51000 192.0.2.2.22 ESTABLISHED
tcp46 0 0 *.47993 *.* LISTEN
tcp4  0 0 127.0.0.1.5900 *.* LISTEN
"""


def tail(**peers):
    return {"BackendState": "Running", "Peer": peers,
            "Self": {"Online": True, "PrimaryRoutes": ["192.0.2.0/24"]}}


@pytest.mark.parametrize("peer, expected", [
    ({"Online": True, "PrimaryRoutes": ["192.0.2.0/24"]}, "online_match"),
    ({"Online": True, "PrimaryRoutes": ["192.0.2.42/32"]}, "online_match"),
    ({"Online": False, "PrimaryRoutes": ["192.0.2.0/24"]}, "offline_match"),
    ({"Online": True, "PrimaryRoutes": ["0.0.0.0/0", "::/0", "198.51.100.0/24"]}, "none_seen"),
    ({"Online": True, "AllowedIPs": ["192.0.2.0/24"]}, "none_seen"),
    ({"Online": "false", "PrimaryRoutes": ["192.0.2.0/24"]}, "unknown"),
    ({"Online": True, "PrimaryRoutes": ["broken"]}, "unknown"),
])
def test_only_current_primary_subnet_routes_of_other_devices_count(peer, expected):
    assert check.route_hint(tail(other=peer), ADDRESS) == expected


def test_missing_route_data_is_not_negative_evidence():
    for ts in [None, {}, {"Peer": {}}, [], dict(tail(), BackendState="Stopped")]:
        assert check.route_hint(ts, ADDRESS) == "unknown"
    assert check.route_hint(tail(), None) == "unknown"
    assert check.route_hint(tail(), ADDRESS) == "none_seen"


@pytest.mark.parametrize("address", ["0.0.0.0", "127.0.0.1", "169.254.2.7", "bad-value"])
def test_no_usable_physical_interface_does_not_disprove_a_route(address):
    assert check.route_hint(tail(), address) == "unknown"


def test_online_subnet_hint_wins_over_offline_overlap():
    down = {"Online": False, "PrimaryRoutes": ["192.0.2.0/24"]}
    up = {"Online": True, "PrimaryRoutes": ["192.0.2.42/32"]}
    assert check.route_hint(tail(first=down, second=up), ADDRESS) == "online_match"
    assert check.route_hint(tail(first=up, second=down), ADDRESS) == "online_match"


def test_local_listeners_are_not_evidence_of_an_incoming_path():
    assert check.listener(TABLE, 22) == "none_seen"
    assert check.listener(TABLE, 5900) == "loopback_only"
    assert check.listener(TABLE + "tcp46 0 0 *.22 *.* LISTEN\n", 22) == "observed"
    assert check.listener("denied", 22) == "unknown"
    assert check.listener(TABLE + "tcp6 0 0 ::1.22 *.* LISTEN\n", 22) == "loopback_only"
    assert check.listener(TABLE + "tcp6 0 0 ::ffff:127.0.0.1.22 *.* LISTEN\n", 22) == "loopback_only"


def test_report_uses_only_sanitized_local_signals():
    def run(*argv):
        if argv[0] == "/bin/launchctl":
            return (113, "") if argv[-1].endswith("sshd") else (1, "not permitted")
        return 0, {
            "/usr/bin/fdesetup": "FileVault is On.",
            "/usr/bin/sw_vers": "26.5.1",
            "/usr/sbin/sysctl": "1",
            "/usr/sbin/netstat": TABLE,
            "/sbin/route": "interface: en0",
            "/usr/sbin/ipconfig": ADDRESS,
            "/usr/sbin/networksetup": "Hardware Port: Wi-Fi\nDevice: en0\nEthernet Address: private",
            "/bin/df": "Filesystem 512-blocks Used Available Capacity Mounted on\n/dev/example 1 1 0 100% /System/Volumes/Data",
        }[argv[0]]

    route = {"Online": True, "DNSName": "secret", "PrimaryRoutes": ["192.0.2.0/24"]}
    result = check.observe(run, tail(personal=route))
    assert result["scope"] == "current_session_only"
    assert result["filevault"] == "on" and result["apple_silicon"] is True
    assert result["macos_major"] == 26 and result["link"] == "wifi"
    assert result["handy_fixed_install"] == "data_volume"
    assert result["remote_login"] == {"job": "not_found", "listener": "none_seen"}
    assert result["screen_sharing"]["job"] == "unknown"
    assert result["other_subnet_router"] == "online_match"
    for private in [ADDRESS, "private", "personal", "secret", "/Users/", "/dev/", "ready"]:
        assert private not in json.dumps(result)


def test_denied_commands_and_untrusted_interface_values():
    commands = []

    def run(*argv):
        commands.append(argv)
        if argv[0] == "/sbin/route":
            return 0, "interface: en0;other"
        return 1, "denied"

    result = check.observe(run, None)
    assert result["remote_login"] == {"job": "unknown", "listener": "unknown"}
    assert result["filevault"] == result["other_subnet_router"] == "unknown"
    assert result["macos_major"] is result["apple_silicon"] is None
    assert not any(x[0] == "/usr/sbin/ipconfig" for x in commands)


def test_loaded_jobs_and_listening_ports_do_not_qualify_a_boot():
    def run(*argv):
        if argv[0] == "/bin/launchctl":
            return 0, "sensitive"
        if argv[0] == "/usr/sbin/netstat":
            return 0, TABLE + "tcp46 0 0 *.22 *.* LISTEN\n"
        return 1, ""

    report = check.observe(run, None)
    assert report["remote_login"] == {"job": "loaded", "listener": "observed"}
    assert report["screen_sharing"] == {"job": "loaded", "listener": "loopback_only"}
    assert report["scope"] == "current_session_only"
    assert "sensitive" not in json.dumps(report)


@pytest.mark.parametrize("answer, expected", [
    ((0, "true\n"), True), ((0, "false\n"), False), ((1, "true"), None), ((0, "true\nextra"), None),
])
def test_authenticated_restart_is_only_a_capability_query(answer, expected):
    queries = []

    def run(*argv):
        if argv[0] == "/usr/bin/fdesetup":
            queries.append(argv[1:])
            if argv[1:] == ("status",):
                return 0, "FileVault is On."
            return answer
        return 1, ""

    report = check.observe(run, None)
    assert queries == [("status",), ("supportsauthrestart",)]
    assert report["authenticated_restart_reported"] is expected
    assert report["filevault"] == "on"
    assert report["scope"] == "current_session_only"
    assert "extra" not in json.dumps(report)


@pytest.mark.parametrize("upstream, brew, expected", [
    (113, 113, ("not_found", "not_found")), (0, 113, ("loaded", "not_found")),
    (113, 0, ("not_found", "loaded")), (1, None, ("unknown", "unknown")),
])
def test_gui_and_system_jobs_are_independent_observations(upstream, brew, expected):
    def run(*argv):
        if argv[0] == "/bin/launchctl":
            assert argv[1] == "print" and argv[2].startswith("system/")
            code = {"system/com.tailscale.tailscaled": upstream,
                    "system/homebrew.mxcl.tailscale": brew}.get(argv[2], 113)
            return code, "private job details"
        if argv[0] == "/bin/df" and argv[-1] in {
            "/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/local/bin", "/Library/LaunchDaemons"
        }:
            return 0, "/dev/example 1 1 0 100% /System/Volumes/Data"
        return 1, ""

    report = check.observe(run, None)
    assert report["tailscale_gui_install"] == "data_volume"
    assert report["tailscaled_system_jobs"] == dict(zip(("upstream", "homebrew"), expected))
    assert report["tailscaled_standard_directories"] == {"program": "data_volume", "service": "data_volume"}
    assert report["other_subnet_router"] == "unknown"
    assert "private" not in json.dumps(report)
