"""No live devices or system requests. Only synthetic process tables."""
import importlib.util
import plistlib
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location("mac_reception", Path(__file__).with_name("check-mac-reception.py"))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

HEADER = "Proto Recv-Q Send-Q Local Address Foreign Address (state) rxbytes txbytes rhiwat shiwat process:pid state"
PROC = "117 /Example Project/build/Apple-065/HandyMac.app/Contents/MacOS/HandyMac"
TABLE = HEADER + """
tcp46 0 0 *.47993 *.* LISTEN 0 0 0 0 HandyMac:117 0
tcp4 0 0 host.47993 other.1234 ESTABLISHED 9 9 9 9 HandyMac:117 0
tcp6 0 0 host.47993 private.2 ESTABLISHED 0 0 0 0 HandyMac:117 0
tcp4 0 0 host.1234 other.47993 ESTABLISHED 0 0 0 0 HandyMac:117 0
tcp4 0 0 host.47993 private.3 TIME_WAIT 0 0 0 0 HandyMac:117 0
tcp4 0 0 host.47993 other.4 ESTABLISHED 0 0 0 0 other:2117 0
"""
POWER = """
 pid 117(HandyMac): [0x01] 00:19:00 PreventUserIdleSystemSleep named: "private"
 pid 117(HandyMac): [0x02] 00:11:34 PreventUserIdleDisplaySleep named: "private"
 pid 2117(HandyMac): [0x03] 00:12:54 PreventUserIdleDisplaySleep named: "private"
"""


def sample(*, asleep=False, **overrides):
    values = {"process": PROC, "tcp": TABLE, "power": POWER, "idle": '"HIDIdleTime" = 655000000000',
              "supply": "Now drawing from 'AC Power'", "settings": "Battery Power:\n displaysleep 2\nAC Power:\n displaysleep 10"}
    values.update(overrides)
    return check.observe(Path("/Example Project"), values.__getitem__, lambda: asleep)


def test_counts_only_this_receiver_and_never_prints_identifiers():
    stats = sample()
    assert (stats["build"], stats["listeners"], stats["incoming"], stats["outgoing"]) == ("65", 1, 2, 1)
    assert stats["display_hold_seconds"] == 694 and stats["system_hold_seconds"] == 1140
    assert stats["idle_seconds"] == 655 and stats["display_timeout_seconds"] == 600
    assert stats["past_timeout"] is True
    assert not any(data in repr(stats) for data in ("117", "private", "Example", "other", "host.", "HandyMac"))


def test_fixed_install_uses_its_metadata_and_still_counts_accepted_sockets(tmp_path, monkeypatch):
    home = tmp_path.resolve() / "Test Home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    bundle = home / "Applications/HandyMac.app"
    exe = bundle / "Contents/MacOS/HandyMac"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"fixture")
    metadata = bundle / "Contents/Info.plist"
    info = dict(CFBundleVersion="78", CFBundlePackageType="APPL", CFBundleExecutable="HandyMac",
                CFBundleIdentifier="org.lanremote.handy.mac")
    metadata.write_bytes(plistlib.dumps(info))
    process = "117 " + str(exe)
    stats = sample(process=process)
    assert (stats["build"], stats["listeners"], stats["incoming"], stats["outgoing"]) == ("78", 1, 2, 1)
    assert all(s not in repr(stats) for s in ("Test Home", "117", "Applications", "HandyMac"))
    for invalid in (process + "\n" + PROC, process.replace("Applications", "Downloads")):
        with pytest.raises(ValueError):
            sample(process=invalid)
    metadata.write_bytes(plistlib.dumps(dict(info, CFBundleIdentifier="other")))
    with pytest.raises(ValueError):
        sample(process=process)
    metadata.write_bytes(b"broken")
    with pytest.raises(ValueError):
        sample(process=process)


def test_no_idle_claim_when_input_just_resumed_or_a_file_connection_remains():
    assert not sample(idle='"HIDIdleTime" = 1000000')["past_timeout"]
    assert not sample(power="No assertions")["past_timeout"]
    assert not sample(power=POWER.replace("00:11:34", "00:00:22"))["past_timeout"]
    assert not sample(tcp=TABLE.split("tcp4 ")[0])["past_timeout"]
    assert not sample(asleep=True)["past_timeout"]
    assert not sample(asleep=None)["past_timeout"]
    assert not sample(settings="AC Power:\n displaysleep 0")["past_timeout"]
    assert sample(supply="Now drawing from 'Battery Power'")["display_timeout_seconds"] == 120
    assert not sample(supply="Power source missing")["past_timeout"]
    assert sample(process=PROC.replace("065/", "067-Voice/"))["build"] == "67-Voice"


def test_incomplete_channel_ownership_is_inconclusive():
    # Avoid reporting a disconnected receiver when netstat redacts the accepted
    # sockets but still identifies a listener.
    for value in ("?:0", "-:0", "HandyMac:0", "HandyMac", "HandyMac:"):
        with pytest.raises(ValueError):
            sample(tcp=TABLE.replace("9 9 HandyMac:117", "9 9 " + value))


def test_unknown_shapes_and_multiple_copies_cannot_be_called_disconnected():
    for changes in [dict(tcp=TABLE.replace("process:pid", "owner")), dict(tcp=""), dict(process=""),
                    dict(process=PROC + "\n" + PROC.replace("117", "118")),
                    dict(process=PROC.replace("Example", "Some Other")),
                    dict(tcp=TABLE.replace("HandyMac:117", "Other:117"))]:
        with pytest.raises(ValueError):
            sample(**changes)
    assert sample(idle="no timer")["idle_seconds"] is None
    assert not sample(idle="no timer")["past_timeout"]
    assert sample(settings="no timer")["display_timeout_seconds"] is None
    calls = iter([PROC, PROC.replace("117", "120")])
    with pytest.raises(ValueError):
        check.observe(Path("/Example Project"), lambda k: next(calls) if k == "process" else TABLE, lambda: False)


def compare(first=TABLE, second=TABLE, **changes):
    # Use the numeric formatting of netstat -n with documentation-only networks.
    def numeric(table):
        return (table.replace("tcp6 0 0 host.", "tcp6 0 0 2001:db8::1.")
                .replace("host.", "192.0.2.5.").replace("other.", "198.51.100.2.")
                .replace("private.", "2001:db8::2."))

    values = dict(process=PROC, tcp=numeric(first), power=POWER, idle='"HIDIdleTime" = 655000000000',
                  supply="Now drawing from 'AC Power'", settings="AC Power:\n displaysleep 10")
    waits = []

    def after(seconds):
        waits.append(seconds)
        values.update(tcp=numeric(second), idle='"HIDIdleTime" = 661000000000')
        values.update(changes)

    result = check.confirm(Path("/Example Project"), values.__getitem__, lambda: False, after)
    assert waits == [6]
    return result


def test_confirm_requires_deltas_in_both_directions_on_one_matched_incoming_socket():
    traffic = TABLE.replace("9 9 9 9 HandyMac:117", "18 23 9 9 HandyMac:117")
    stats = compare(second=traffic)
    assert stats["same_incoming"] and stats["two_way_traffic"] and stats["idle_both"]
    assert all(s not in repr(stats) for s in ("117", "192.0.", "198.51.", "2001:", "Example", "HandyMac"))
    assert not compare()["two_way_traffic"]
    assert not compare(second=TABLE.replace("other.47993 ESTABLISHED 0 0", "other.47993 ESTABLISHED 8 8"))["two_way_traffic"]
    cross = TABLE.replace("9 9 9 9 HandyMac:117", "18 9 9 9 HandyMac:117")
    cross = cross.replace("private.2 ESTABLISHED 0 0", "private.2 ESTABLISHED 0 23")
    assert not compare(second=cross)["two_way_traffic"]
    assert not compare(second=traffic, idle='"HIDIdleTime" = 1000000000')["idle_both"]
    assert not compare(second=traffic, settings="AC Power:\n displaysleep 2")["idle_both"]


def test_confirm_distinguishes_same_counts_from_same_endpoints_and_monotone_counters():
    changed = TABLE.replace("other.1234", "other.1235")
    for table in (changed, TABLE.replace("9 9 9 9 HandyMac:117", "8 11 9 9 HandyMac:117"),
                  TABLE.split("tcp4 ")[0]):
        result = compare(second=table)
        assert result["same_incoming"] is False
        assert result["two_way_traffic"] is None
    switched = compare(second=TABLE.replace("HandyMac:117", "HandyMac:118"),
                       process=PROC.replace("117", "118"), power=POWER.replace("117(", "118("))
    assert not switched["same_incoming"] and not switched["idle_both"]


def test_confirm_rejects_unusable_socket_identifiers_and_ambiguous_counters():
    for table in (TABLE.replace("rxbytes", "unknown"), TABLE.replace("other.1234", "*.*"),
                  TABLE.replace("other.1234", "hidden.1234"), TABLE.replace("private.2", "::.2"),
                  TABLE.replace("9 9 9 9 HandyMac:117", "? 9 9 9 HandyMac:117"),
                  TABLE + TABLE.splitlines()[2] + "\n"):
        with pytest.raises(ValueError):
            compare(second=table)
