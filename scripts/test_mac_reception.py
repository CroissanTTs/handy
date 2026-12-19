"""No live devices or system requests. Only synthetic process tables."""
import importlib.util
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
