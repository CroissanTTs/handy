"""A-080: offline compatibility examples only, never a production admission check."""
from types import SimpleNamespace

import pytest

from windows.login_receiver import LoginReceiver


@pytest.mark.parametrize("pc,pause,codec,permitted", [
    (True, False, "adaptive-v3", True),
    (True, False, "adaptive-v4", True),
    (False, True, "adaptive-v3", True),
    (False, True, "adaptive-v4", True),
    (False, False, "adaptive-v3", False),
    (False, False, "adaptive-v4", False),
    (False, True, "adaptive-v2", False),
    (True, False, "files-v2", False),
])
def test_rc41_route_has_no_controller_ui_signal(pc, pause, codec, permitted):
    # Observe just the existing routing filter. A positive result is not a grant.
    receiver = SimpleNamespace(permitted=lambda: True,
                               pc_pairs=SimpleNamespace(requires_invitation=lambda name: False))
    request = {"codec": codec, "name": "fixture"}
    if permitted:
        LoginReceiver.check_login_route(receiver, request, pc, pause)
    else:
        with pytest.raises(PermissionError):
            LoginReceiver.check_login_route(receiver, request, pc, pause)


def _next_policy(stage, declaration, *, current_access=True, trusted_offer=True,
                 same_session=True, conflicting=False, supported_route=True):
    """A decision table for discussion. No wire names or protocol messages."""
    if not current_access or not same_session or not supported_route:
        return "stop"
    if stage == "desktop":
        return "ordinary"
    if stage != "first-login" or conflicting or not trusted_offer:
        return "stop"
    if type(declaration) is not str or declaration != "restricted-ui-1":
        return "stop"
    return "restricted"


@pytest.mark.parametrize("stage,signal,expected", [
    ("desktop", None, "ordinary"),
    ("desktop", "unknown", "ordinary"),
    ("desktop", "restricted-ui-1", "ordinary"),
    ("first-login", None, "stop"),
    ("first-login", "", "stop"),
    ("first-login", "unknown", "stop"),
    ("first-login", "restricted-ui-2", "stop"),
    ("first-login", "login-v1", "stop"),
    ("first-login", "restricted-ui-1 ", "stop"),
    ("first-login", True, "stop"),
    ("first-login", ["restricted-ui-1"], "stop"),
    ("first-login", "restricted-ui-1", "restricted"),
    ("unknown", "restricted-ui-1", "stop"),
])
def test_proposed_policy_distinguishes_ordinary_from_first_login(stage, signal, expected):
    assert _next_policy(stage, signal) == expected


@pytest.mark.parametrize("change", [
    {"current_access": False}, {"same_session": False}, {"supported_route": False},
    {"trusted_offer": False}, {"conflicting": True},
])
def test_declaration_never_substitutes_for_existing_requirements(change):
    assert _next_policy("first-login", "restricted-ui-1", **change) == "stop"
