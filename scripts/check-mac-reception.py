"""Read-only local snapshots. Never log endpoints, users, device names or PIDs."""
import argparse
import ctypes
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

inspect_version = runpy.run_path(str(Path(__file__).resolve().with_name("install-mac-local.py")))["inspect_version"]

COMMANDS = {
    "process": ["/bin/ps", "-axo", "pid=,comm="],
    # An accepted Network.framework socket can be absent from lsof's FD list.
    "tcp": ["/usr/sbin/netstat", "-anv", "-p", "tcp"],
    "power": ["/usr/bin/pmset", "-g", "assertions"],
    "idle": ["/usr/sbin/ioreg", "-r", "-c", "IOHIDSystem", "-d", "1"],
    "supply": ["/usr/bin/pmset", "-g", "batt"],
    "settings": ["/usr/bin/pmset", "-g", "custom"],
}


def read(key):
    return subprocess.check_output(COMMANDS[key], stderr=subprocess.DEVNULL, timeout=4,
                                   env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
                                   text=True, errors="replace")


def main_display_asleep():
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGMainDisplayID.argtypes = []
    cg.CGMainDisplayID.restype = ctypes.c_uint32
    for predicate in (cg.CGDisplayIsAsleep, cg.CGDisplayIsOnline, cg.CGDisplayIsActive):
        predicate.argtypes = [ctypes.c_uint32]
        predicate.restype = ctypes.c_uint32
    screen = cg.CGMainDisplayID()
    if not screen or not cg.CGDisplayIsOnline(screen):
        return None
    if cg.CGDisplayIsAsleep(screen):
        return True
    return False if cg.CGDisplayIsActive(screen) else None


def running(root, processes):
    copies = [s.strip() for s in processes.splitlines() if s.endswith("/HandyMac.app/Contents/MacOS/HandyMac")]
    if len(copies) != 1:
        raise ValueError
    app = re.fullmatch(r"(\d+)\s+" + re.escape(str(root / "build")) +
                       r"/Apple-(\d{3,})(-Voice)?/HandyMac\.app/Contents/MacOS/HandyMac", copies[0])
    if app:
        return app[1], str(int(app[2])) + (app[3] or "")
    # The stable installation does not encode the version in its path.
    # Do not trust a similarly named binary in any other location.
    fixed = Path.home() / "Applications/HandyMac.app"
    pid, path = copies[0].split(None, 1)
    if not re.fullmatch(r"[1-9]\d*", pid) or path != str(fixed / "Contents/MacOS/HandyMac"):
        raise ValueError
    return pid, str(inspect_version(fixed))


def endpoint(value):
    host, _, port = value.rpartition(".")
    address = ip_address(host)
    if address.is_unspecified or not port.isdecimal() or not 0 < int(port) <= 65535:
        raise ValueError
    return address, int(port)


def channels(table, pid, counters=None):
    header = next((s for s in table.splitlines() if s.startswith("Proto ")), "")
    fields = header.replace("Local Address", "local").replace("Foreign Address", "remote").split()
    if not {"local", "remote", "(state)", "process:pid"} <= set(fields):
        raise ValueError
    local, remote, state, owner = (fields.index(k) for k in ("local", "remote", "(state)", "process:pid"))
    if counters is not None:
        rx, tx = fields.index("rxbytes"), fields.index("txbytes")
    listeners = incoming = outgoing = 0
    for line in table.splitlines():
        row = line.split()
        if not row or not row[0].startswith("tcp"):
            continue
        if len(row) <= max(local, remote, state, owner):
            raise ValueError
        if (row[state] in ("LISTEN", "ESTABLISHED")
                and (row[local].endswith(".47993") or row[remote].endswith(".47993"))
                and not re.fullmatch(r".+:[1-9]\d*", row[owner])):
            raise ValueError
        if row[owner] != "HandyMac:" + pid:
            continue
        if row[local].endswith(".47993"):
            listeners += row[state] == "LISTEN"
            incoming += row[state] == "ESTABLISHED"
            if counters is not None and row[state] == "ESTABLISHED":
                # gencnt need not distinguish different sockets. Keep the actual
                # endpoint pair exclusively in memory until the comparison ends.
                key = (pid, row[0], endpoint(row[local]), endpoint(row[remote]))
                if (key in counters or len(row) <= max(rx, tx)
                        or not row[rx].isdecimal() or not row[tx].isdecimal()):
                    raise ValueError
                counters[key] = (int(row[rx]), int(row[tx]))
        elif row[remote].endswith(".47993"):
            outgoing += row[state] == "ESTABLISHED"
    if not listeners:
        raise ValueError
    return listeners, incoming, outgoing


def display_timeout(settings, source):
    section = re.search(r"'(AC|Battery) Power'", source)
    if not section:
        return None
    active = False
    for line in settings.splitlines():
        if line.rstrip().endswith(":"):
            active = line.strip() == section[1] + " Power:"
        if active and (item := re.fullmatch(r"\s*displaysleep\s+(\d+)\s*", line)):
            return int(item[1]) * 60
    return None


def observe(root, sample, asleep, counters=None):
    pid, build = running(root, sample("process"))
    listen, incoming, outgoing = channels(sample("tcp"), pid, counters)
    holds = {}
    for hours, minutes, seconds, kind in re.findall(
            r"(?m)^\s*pid\s+" + pid + r"\(HandyMac\):\s+\[\w+\]\s+(\d+):(\d\d):(\d\d)\s+"
            r"PreventUserIdle(System|Display)Sleep\b", sample("power")):
        duration = int(hours) * 3600 + int(minutes) * 60 + int(seconds)
        holds[kind] = max(holds.get(kind, 0), duration)
    value = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', sample("idle"))
    idle = int(value[1]) // 1_000_000_000 if value else None
    limit = display_timeout(sample("settings"), sample("supply"))
    dark = asleep()
    if running(root, sample("process")) != (pid, build):
        raise ValueError
    display = holds.get("Display")
    # A point-in-time observation, never proof of the same remote TCP peer,
    # a successful unlock, or the ability to interact after returning.
    past = bool(incoming and limit and idle is not None and idle >= limit
                and display and display >= limit and dark is False)
    return dict(build=build, listeners=listen, incoming=incoming, outgoing=outgoing,
                system_hold_seconds=holds.get("System"), display_hold_seconds=display,
                idle_seconds=idle, display_timeout_seconds=limit, display_asleep=dark, past_timeout=past)


def confirm(root, sample, asleep, wait=time.sleep):
    """Compare two observations. No packets are generated or contents inspected."""
    before, after = {}, {}
    first = observe(root, sample, asleep, before)
    wait(6)
    last = observe(root, sample, asleep, after)
    same = (bool(before) and first["build"] == last["build"] and before.keys() == after.keys()
            and all(after[key][i] >= before[key][i] for key in before for i in (0, 1)))
    traffic = (any(after[key][0] > before[key][0] and after[key][1] > before[key][1]
                   for key in before) if same else None)
    idle = (same and first["past_timeout"] and last["past_timeout"]
            and first["display_timeout_seconds"] == last["display_timeout_seconds"]
            and last["idle_seconds"] >= first["idle_seconds"]
            and last["display_hold_seconds"] >= first["display_hold_seconds"])
    return dict(last, same_incoming=same, two_way_traffic=traffic, idle_both=idle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true", help="compare two samples six seconds apart")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("请在运行 Handy 的 Mac 上检查。")
    os.nice(15)
    try:
        probe = confirm if args.confirm else observe
        print(json.dumps(probe(Path(__file__).resolve().parents[1], read, main_display_asleep)))
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
        sys.exit("无法核对唯一的本机接收进程、端口或系统状态。请保留当前会话。")
