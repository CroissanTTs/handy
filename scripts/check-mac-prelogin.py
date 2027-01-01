"""Read-only, redacted observations from an already running macOS session."""
import argparse
from ipaddress import IPv4Address, ip_address, ip_network
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def read(*args):
    try:
        # Only the exit status of launchctl is needed. Discard private job metadata.
        out = subprocess.DEVNULL if args[0] == "/bin/launchctl" else subprocess.PIPE
        proc = subprocess.run(args, stdout=out, stderr=subprocess.DEVNULL, text=True, errors="replace", timeout=5,
                              stdin=subprocess.DEVNULL, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"})
        return proc.returncode, (proc.stdout or "") if proc.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return None, ""


def route_hint(status, address):
    """Only a hint. A route is not an ACL decision, a boot address, or a reachability check."""
    if not isinstance(status, dict) or status.get("BackendState") != "Running":
        return "unknown"
    peers = status.get("Peer")
    if not isinstance(peers, dict) or not address:
        return "unknown"
    offline = False
    try:
        local = IPv4Address(address)
        if local.is_unspecified or local.is_loopback or local.is_link_local or local.is_multicast or local.is_reserved:
            return "unknown"
        for peer in peers.values():
            if not isinstance(peer, dict):
                return "unknown"
            routes = peer.get("PrimaryRoutes", [])
            if not isinstance(routes, list):
                return "unknown"
            for prefix in routes:
                if not isinstance(prefix, str) or "/" not in prefix:
                    return "unknown"
                route = ip_network(prefix)
                if not route.prefixlen or local not in route:
                    continue
                if type(peer.get("Online")) is not bool:
                    return "unknown"
                if peer["Online"]:
                    return "online_match"
                offline = True
    except ValueError:
        return "unknown"
    return "offline_match" if offline else "none_seen"


def listener(table, port):
    if not re.search(r"^Proto\s+Recv-Q\s+Send-Q\s+Local Address\s+Foreign Address\s+\(state\)", table, re.M):
        return "unknown"
    loopback = False
    for row in table.splitlines():
        fields = row.split()
        if len(fields) < 6 or not fields[0].startswith("tcp") or fields[5] != "LISTEN":
            continue
        host, _, local_port = fields[3].rpartition(".")
        if local_port != str(port):
            continue
        if host == "*":
            return "observed"
        try:
            addr = ip_address(host)
        except ValueError:
            return "unknown"
        if not (getattr(addr, "ipv4_mapped", None) or addr).is_loopback:
            return "observed"
        loopback = True
    return "loopback_only" if loopback else "none_seen"


def observe(run, status):
    def value(*args):
        code, text = run(*args)
        return text.strip() if code == 0 else ""

    sockets = value("/usr/sbin/netstat", "-an", "-p", "tcp")

    def system_job(name):
        code, _ = run("/bin/launchctl", "print", "system/" + name)
        return {0: "loaded", 113: "not_found"}.get(code, "unknown")

    def service(name, port):
        return {"job": system_job(name), "listener": listener(sockets, port)}

    def mount(path):
        # st_dev may be identical on both members of an APFS volume group.
        result = value("/bin/df", "-P", str(path))
        if result.endswith(" /System/Volumes/Data"):
            return "data_volume"
        return "system_volume" if result.endswith(" /") else "unknown"

    version = value("/usr/bin/sw_vers", "-productVersion").split(".")[0]
    vault = value("/usr/bin/fdesetup", "status").splitlines()
    # A hardware capability, never evidence that a reboot is armed or will succeed.
    auth_restart = value("/usr/bin/fdesetup", "supportsauthrestart")
    route = value("/sbin/route", "-n", "get", "default")
    device = re.search(r"^\s*interface:\s*(en[0-9]+)\s*$", route, re.M)
    link, local = "unknown", None
    if device:
        interface = device[1]
        ports = value("/usr/sbin/networksetup", "-listallhardwareports")
        for kind, name in re.findall(r"^Hardware Port: (.+)\nDevice: (\S+)", ports, re.M):
            if name == interface:
                if kind == "Wi-Fi":
                    link = "wifi"
                elif "Ethernet" in kind:
                    link = "ethernet"
                break
        if status is not None:
            local = value("/usr/sbin/ipconfig", "getifaddr", interface)

    return {
        "scope": "current_session_only",
        "apple_silicon": {"0": False, "1": True}.get(value("/usr/sbin/sysctl", "-n", "hw.optional.arm64")),
        "macos_major": int(version) if re.fullmatch(r"[0-9]{1,3}", version) else None,
        "filevault": {"FileVault is On.": "on", "FileVault is Off.": "off"}.get(
            vault[0] if len(vault) == 1 else "", "unknown"),
        "authenticated_restart_reported": {"true": True, "false": False}.get(auth_restart),
        "handy_fixed_install": mount(Path.home() / "Applications/HandyMac.app/Contents/MacOS/HandyMac"),
        "tailscale_gui_install": mount("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
        "tailscaled_system_jobs": {"upstream": system_job("com.tailscale.tailscaled"),
                                   "homebrew": system_job("homebrew.mxcl.tailscale")},
        # Upstream installation locations only, even if tailscaled is not installed.
        "tailscaled_standard_directories": {"program": mount("/usr/local/bin"),
                                            "service": mount("/Library/LaunchDaemons")},
        "remote_login": service("com.openssh.sshd", 22),
        "screen_sharing": service("com.apple.screensharing", 5900),
        "link": link,
        "other_subnet_router": route_hint(status, local),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tailscale-stdin", action="store_true",
                        help="Read one local Tailscale status JSON from stdin, never print or save it.")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("请在 Mac 上运行本地检查。")
    os.nice(15)
    status = None
    if args.tailscale_stdin:
        try:
            limit = 8 * 1024 * 1024
            data = sys.stdin.buffer.read(limit + 1)
            if len(data) > limit:
                raise ValueError
            status = json.loads(data)
            if not isinstance(status, dict):
                raise ValueError
            del data
        except (ValueError, OSError, RecursionError):
            sys.exit("未能读取本机 Tailscale 状态。请勿提交原始输出。")
    print(json.dumps(observe(read, status), sort_keys=True, indent=2))
