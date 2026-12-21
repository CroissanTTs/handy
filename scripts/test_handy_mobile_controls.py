"""Offline tests for artwork differences that leave all control rows unchanged."""
from pathlib import Path
import runpy
import unittest

audit = runpy.run_path(str(Path(__file__).with_name("check-handy-mobile-controls.py")))


def page(code, *art):
    return dict(id=code, originals=list(art), controls=[])


class ArtworkTests(unittest.TestCase):
    def compare(self, before, after, old, new, png):
        return audit["artwork_changes"](before, after, old, new, png)

    def test_unchanged_rows_can_link_new_and_replaced_artwork(self):
        before = [page("M16", "bar", "old"), page("M17", "keys")]
        after = [page("M16", "bar", "new"), page("M17", "keys", "new")]
        old = dict(bar={"title": "A"}, old={}, keys={}, mac={})
        new = dict(bar={"title": "B"}, new={}, keys={}, mac={"tag": "Mac"})
        change = self.compare(before, after, old, new, {"keys", "new", "mac", "old"})
        self.assertEqual(change, dict(pages=["M16", "M17"], added=["new"], removed=["old"],
                                      replaced=["keys"], metadata=["bar"]))

    def test_same_pixels_can_change_page_or_navigation(self):
        pages = [page("M01", "a"), page("M02", "b"), page("M03", "c")]
        now = [page("M01", "a"), page("M02", "c"), page("M03", "b")]
        old = dict(a={"links": {"b": "Next"}}, b={}, c={})
        new = dict(a={"links": {"c": "Next"}}, b={}, c={})
        change = self.compare(pages, now, old, new, set())
        self.assertEqual(change["pages"], ["M01", "M02", "M03"])
        self.assertEqual(change["metadata"], ["a"])
        self.assertEqual(change["replaced"], [])

    def test_no_drift_when_only_desktop_changed(self):
        pages = [page("M01", "home", "v80")]
        change = self.compare(pages, pages, {"home": {}, "mac": {}}, {"home": {}, "mac": {"tag": 1}}, {"mac"})
        self.assertFalse(any(change.values()))


if __name__ == "__main__":
    unittest.main()
