"""Exercise the offline DOM click comparator in a disposable browser (no desktop input)."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


PAGE = Path(__file__).resolve().parents[1] / 'docs/collaboration/handy-click-check.html'


def verify(page):
    def row(name):
        return page.locator('#' + name + 'Row td').all_text_contents()

    blank = ['0', '0', '—', '0']
    word = page.locator('#word')
    assert row('local') == row('remote') == blank
    for kind in ['mousedown', 'mouseup', 'click', 'dblclick']:
        word.dispatch_event(kind, {'button': 0, 'detail': 2, 'bubbles': True})
    word.click(button='right')
    assert row('local') == blank
    word.click()
    word.click()
    assert row('local') == ['2', '2', '1·1', '0']
    assert '均为单击' in page.locator('#result').inner_text()
    page.locator('#remote').click()
    word.dblclick()
    assert row('remote') == ['2', '2', '1·2', '1']
    assert page.locator('#result').get_attribute('data-ok') == 'true'
    assert page.evaluate('window.getSelection().toString().trim()') == 'Handy'
    page.locator('#local').click()
    page.locator('#reset').click()
    assert row('local') == blank and row('remote') == ['2', '2', '1·2', '1']
    word.click(click_count=3)
    assert row('local')[:3] == ['3', '3', '1·2·3']
    for _ in range(4):
        word.click()
    assert row('local')[:3] == ['7', '7', '2·3·1·1·1·1']
    page.reload()
    assert row('local') == row('remote') == blank


def run(path, channel):
    errors, outside = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, **({'channel': channel} if channel else {}))
        try:
            page = browser.new_page(offline=True)
            page.set_default_timeout(4000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: outside.append(r.url) if not r.url.startswith('file:') else None)
            page.goto(path.resolve().as_uri())
            verify(page)
            for color in ('light', 'dark'):
                page.emulate_media(color_scheme=color)
                for width, height in [(320, 560), (390, 844), (844, 390), (768, 1024), (1366, 768)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    page.locator('#reset').click()
                    word = page.locator('#word')
                    word.scroll_into_view_if_needed()
                    start = word.bounding_box()
                    word.dblclick()
                    assert word.bounding_box() == start
                    assert page.locator('#localRow td').all_text_contents() == ['2', '2', '1·2', '1']
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert page.evaluate('Array.from(document.querySelectorAll("td")).every(c=>c.scrollWidth<=c.clientWidth)')
            assert not errors and not outside, (errors, outside)
            print('DOM single/double/triple, native word selection, lane reset, 10 layouts, no network')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', nargs='?', type=Path, default=PAGE)
    parser.add_argument('--channel', choices=['msedge', 'chrome'])
    args = parser.parse_args()
    run(args.page, args.channel)
