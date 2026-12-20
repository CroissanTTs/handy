"""Offline Apple 72 or 73 verification. Use only a fresh, disposable browser context."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def verify(page):
    page.set_default_timeout(4000)
    suite, route = page.locator('#suite'), page.locator('#route')
    assert page.locator('#build').input_value() == '72'
    assert suite.input_value() == 'rc21'
    keys = {}
    for name in ('phone', 'pad', 'padpc', 'phonepc', 'macpc', 'pcmac', 'androidpc', 'androidmac'):
        route.select_option(name)
        key = keys[name] = page.evaluate('name => storeKey(name)', name)
        label = page.evaluate('name => version(name)', name)
        assert ('Android 0.15 RC 10' in label) == name.startswith('android'), label
        assert ('Windows 0.15 RC 21' in label) == ('pc' in name), label
        assert ('w21a10' in key) == (name not in ('phone', 'pad')), key
        rows = page.locator('#list [data-id]').evaluate_all('a=>a.map(n=>n.dataset.id)')
        assert len(set(rows)) == len(rows)
        for row in ('androidRail21', 'androidDrag21', 'androidKeys21'):
            assert (row in rows) == name.startswith('android'), (name, row)
        assert ('winLogin21' in rows) == ('pc' in name), name
        for row in ('restore21', 'picture21'):
            assert (row in rows) == (name.startswith('android') or name == 'pcmac')
        for width, height in ((390, 844), (844, 390), (1024, 768)):
            page.set_viewport_size(dict(width=width, height=height))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
    # The Apple-only endpoints have always shared a build bucket, with
    # a distinct row for each controller. Keep that old schema intact.
    assert keys['phone'] == keys['pad'] == 'handy-check-72'
    assert len(set(keys.values())) == 7
    assert page.evaluate('current("phone") !== current("pad")')
    route.select_option('androidpc')
    assert page.url.endswith('#apple72-androidpc-rc21')
    passed = page.locator('[data-id="androidDrag21"] [data-status="pass"]')
    assert passed.get_attribute('aria-pressed') == 'false'
    passed.click()
    page.reload()
    assert passed.get_attribute('aria-pressed') == 'true'
    suite.select_option('rc20')
    assert not passed.count()
    assert page.evaluate('storeKey("androidpc")') == 'handy-check-w20a9-androidpc'
    assert 'Android 0.15 RC 9' in page.evaluate('version("androidpc")')
    old = page.locator('[data-id="frame"] [data-status="issue"]')
    old.click()
    page.goto(page.url.split('#')[0] + '#apple72-androidpc')
    page.reload()
    assert suite.input_value() == 'rc20'
    assert old.get_attribute('aria-pressed') == 'true'
    suite.select_option('rc21')
    assert old.get_attribute('aria-pressed') == 'false'
    assert passed.get_attribute('aria-pressed') == 'true'
    page.locator('#build').select_option('71')
    assert suite.input_value() == 'rc20'
    suite.select_option('rc21')
    assert passed.get_attribute('aria-pressed') == 'true'  # Android to Windows has no Apple endpoint.
    route.select_option('androidmac')
    assert passed.get_attribute('aria-pressed') == 'false'
    passed.click()
    page.locator('#build').select_option('72')
    assert passed.get_attribute('aria-pressed') == 'false'  # The Mac build did change.
    page.locator('#build').select_option('72mac71')
    assert passed.get_attribute('aria-pressed') == 'true'
    assert page.evaluate('storeKey("androidmac")') == 'handy-check-w21a10-71-androidmac'


def verify_mobile11(page):
    page.set_default_timeout(4000)
    build, route, suite = (page.locator('#'+name) for name in ('build', 'route', 'suite'))
    assert suite.locator('option[value="rc21a11"]').count() == 1
    for apple in ('72', '73'):
        build.select_option(apple)
        suite.select_option('rc21')
        old = {}
        directions = ('phone', 'pad', 'padpc', 'phonepc', 'macpc', 'pcmac', 'androidpc', 'androidmac')
        for name in directions:
            route.select_option(name)
            old[name] = page.evaluate('name=>storeKey(name)', name)
        suite.select_option('rc21a11')
        for name in directions:
            route.select_option(name)
            android = name.startswith('android')
            key = page.evaluate('name=>storeKey(name)', name)
            assert (key != old[name]) == android
            assert ('w21a11' in key) == android
            assert ('Android 0.15 RC 11' in page.evaluate('name=>version(name)', name)) == android
            assert ('Android 0.15 RC 11' in page.locator('#guide').inner_text()) == android
            assert page.url.endswith(f'#apple{apple}-{name}-rc21a11')
            rows = page.locator('#list [data-id]').evaluate_all('a=>a.map(n=>n.dataset.id)')
            assert len(set(rows)) == len(rows)
            assert ('androidIcon11' in rows) == android
            if android:
                rail = page.locator('[data-id="androidRail21"]').inner_text()
                assert '旋转' in rail and '仅显示' in rail and '没有旋转键' not in rail
            for width, height in ((390, 844), (844, 390), (1024, 768)):
                page.set_viewport_size(dict(width=width, height=height))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
    route.select_option('androidpc')
    test = page.locator('[data-id="androidIcon11"] [data-status="pass"]')
    test.click()
    page.reload()
    assert test.get_attribute('aria-pressed') == 'true'
    assert suite.input_value() == 'rc21a11'
    suite.select_option('rc21')
    assert not test.count()
    assert '没有旋转键' in page.locator('[data-id="androidRail21"]').inner_text()
    assert page.url.endswith('#apple73-androidpc-rc21')
    suite.select_option('rc21a11')
    assert test.get_attribute('aria-pressed') == 'true'
    route.select_option('androidmac')
    assert test.get_attribute('aria-pressed') == 'false'
    page.goto(page.url.split('#')[0]+'#apple73-androidpc')
    page.reload()
    assert suite.input_value() == 'rc20'


def run(path, channel=None, mobile11=False):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, **({'channel': channel} if channel else {}))
        try:
            page = browser.new_page(offline=True)
            errors, outside = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: outside.append(r.url) if not r.url.startswith('file:') else None)
            page.goto(path.resolve(strict=True).as_uri())
            if mobile11:
                verify_mobile11(page)
            else:
                verify(page)
            assert not errors and not outside, (errors, outside)
            print(('16 routes, 48 layouts' if mobile11 else '8 routes, 24 layouts') +
                  ', old links, scoped local results, no network')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', type=Path)
    parser.add_argument('--channel', choices=['msedge', 'chrome'])
    parser.add_argument('--mobile11', action='store_true', help='Verify the Apple 73 + Android RC 11 candidate')
    args = parser.parse_args()
    run(args.page, args.channel, args.mobile11)
