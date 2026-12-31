"""W-080 review only. Synthetic local transitions, not a transport or a capability.

An epoch belongs to one authenticated display, grant and session. Strings below
are fixture labels. A Windows login is deliberately not a Mac source.
"""
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Source:
    binding: tuple
    number: int
    kind: str


class Display:
    """Minimal host/viewer contract. Scheduling, decoding and presentation differ."""

    def __init__(self, negotiated=True):
        self.binding = ("session", "display", "grant") if negotiated else None
        self.number = 0
        self.cancel()

    def cancel(self):
        self.offered = self.cleared = self.permitted = None
        self.pending = self.drawn = self.preview = None

    def revoke(self):
        self.binding = None
        self.cancel()

    def switch(self, source):
        # New source stops the send path before any protected media escapes.
        # These steps model receipt of the ordered notice and invalidation of
        # the old renderer. Surface/snapshot retirement still needs completion.
        self.cancel()
        if (not self.binding or not source or source.binding != self.binding
                or type(source.number) is not int
                or source.number != self.number + 1
                or source.kind not in {"desktop", "cover", "locked"}):
            self.binding = None
            return
        self.number = source.number
        self.offered = source

    def finish_clear(self, source, retired=True):
        if source and source == self.offered and retired:
            self.cleared = source
            return source

    def confirm(self, ack):
        if ack and ack == self.offered == self.cleared:
            self.permitted = ack

    def decode(self, source, *, full=True):
        if source and self.permitted == source and (full or source == self.drawn):
            self.pending = source

    def present(self, source):
        if source and self.permitted == source == self.pending:
            self.pending = None
            self.drawn = source
            self.preview = source if source.kind == "desktop" else None


def open_source(display, source):
    display.switch(source)
    assert display.permitted is None
    display.confirm(display.finish_clear(source))
    display.decode(source)
    assert not display.preview
    display.present(source)


@pytest.mark.parametrize("lane", ["v3", "v4"])
@pytest.mark.parametrize("kind", ["desktop", "cover", "locked"])
def test_clear_before_first_media(lane, kind):
    view = Display()
    view.binding = ("current", lane, "owner")
    source = Source(view.binding, 1, kind)
    view.switch(source)
    assert view.finish_clear(source, retired=False) is None
    # An input confirmation, previous identity or another grant is insufficient.
    for binding in [("current", "input", "owner"), ("previous", lane, "owner"),
                    ("current", lane, "old")]:
        view.confirm(Source(binding, 1, kind))
    view.confirm(source)  # Even a matching token cannot precede local clearing.
    view.decode(source)
    view.present(source)
    assert not (view.permitted or view.drawn or view.preview)
    view.confirm(view.finish_clear(source))
    view.decode(source, full=False)
    view.present(source)
    assert not (view.drawn or view.preview)
    view.decode(source)
    assert not view.preview
    view.present(source)
    assert view.drawn == source and bool(view.preview) == (kind == "desktop")


@pytest.mark.parametrize("intermediate", ["cover", "locked", "desktop"])
def test_same_size_switch_and_unlock(intermediate):
    view = Display()
    first, second, last = (Source(view.binding, n, kind) for n, kind in
                           enumerate(["desktop", intermediate, "desktop"], 1))
    open_source(view, first)
    assert view.preview == first
    view.decode(first, full=False)
    view.switch(second)
    view.present(first)
    view.confirm(view.finish_clear(first))
    assert not (view.pending or view.permitted or view.preview or view.drawn)
    view.confirm(view.finish_clear(second))
    view.decode(second)
    view.present(second)
    assert bool(view.preview) == (intermediate == "desktop")
    view.switch(last)
    view.confirm(second)
    assert not view.permitted
    view.confirm(view.finish_clear(last))
    view.decode(last)
    view.present(second)
    assert not view.preview
    view.present(last)
    assert view.preview == last


@pytest.mark.parametrize("number,kind", [(0, "desktop"), (1, "desktop"), (3, "desktop"),
                                          (2, ""), (2, "new"), (2, "login-v1")])
def test_missing_stale_or_unknown_closes_preview(number, kind):
    view = Display()
    first = Source(view.binding, 1, "desktop")
    open_source(view, first)
    view.switch(Source(view.binding, number, kind) if number else None)
    view.confirm(first)
    view.decode(first)
    view.present(first)
    assert not (view.binding or view.permitted or view.preview or view.drawn)
    view.switch(Source(first.binding, 2, "desktop"))
    assert not view.offered  # No silent downgrade/re-entry.


@pytest.mark.parametrize("stage", ["announced", "cleared", "confirmed", "decoded", "drawn"])
def test_suspend_or_expiry_invalidates_async_work(stage):
    view = Display()
    source = Source(view.binding, 1, "desktop")
    for name, action in [
        ("announced", view.switch), ("cleared", view.finish_clear), ("confirmed", view.confirm),
        ("decoded", view.decode), ("drawn", view.present)
    ]:
        action(source)
        if name == stage:
            break
    view.cancel()
    view.finish_clear(source)
    view.confirm(source)
    view.decode(source)
    view.present(source)
    assert not (view.permitted or view.preview or view.drawn or view.pending)
    # A pause on this connection still requires a fresh notice and base.
    resumed = Source(view.binding, 2, "desktop")
    open_source(view, resumed)
    assert view.preview == resumed


@pytest.mark.parametrize("kind", ["desktop", "locked", "cover"])
def test_legacy_has_no_negotiated_preview_or_protected_path(kind):
    view = Display(negotiated=False)
    source = Source(("legacy", "display", "paired"), 1, kind)
    open_source(view, source)
    assert not (view.permitted or view.preview)
    # Ordinary real-time media on legacy transports is outside this model.


@pytest.mark.parametrize("replacement", [
    ("replacement", "display", "grant"), ("session", "input", "grant"),
    ("session", "display", "replacement"),
])
def test_late_ack_cannot_restore_retired_binding(replacement):
    view = Display()
    original = Source(view.binding, 1, "desktop")
    open_source(view, original)
    locked = Source(view.binding, 2, "locked")
    view.switch(locked)
    receipt = view.finish_clear(locked)
    assert receipt and not view.permitted and not view.preview
    view.revoke()
    view.confirm(receipt)
    view.confirm(receipt)
    view.decode(locked)
    view.present(locked)
    assert not (view.binding or view.drawn or view.preview or view.permitted)
    open_source(view, Source(original.binding, 3, "desktop"))
    assert not view.drawn
    different = Display()
    different.binding = replacement
    different.switch(original)
    assert not different.offered
