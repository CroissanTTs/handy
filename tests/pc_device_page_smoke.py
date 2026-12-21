"""Offline Apple 72–78 verification. Use only a fresh, disposable browser context."""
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


def verify_mobile12(page):
    page.set_default_timeout(4000)
    build, route, suite = (page.locator('#'+name) for name in ('build', 'route', 'suite'))
    assert build.input_value() == '74'
    assert suite.input_value() == 'rc22'
    directions = ('phone', 'pad', 'padpc', 'phonepc', 'macpc', 'pcmac', 'androidpc', 'androidmac')
    for apple in ('74', '73mac74'):
        build.select_option(apple)
        suite.select_option('rc21a11')
        old = {name: page.evaluate('name=>storeKey(name)', name) for name in directions}
        suite.select_option('rc22')
        for name in directions:
            route.select_option(name)
            android = name.startswith('android')
            windows = 'pc' in name
            key = page.evaluate('name=>storeKey(name)', name)
            assert (key != old[name]) == (windows or android), (name, key)
            version = page.evaluate('name=>version(name)', name)
            assert ('Android 0.15 RC 12' in version) == android
            assert ('Windows 0.15 RC 22' in version) == windows
            assert page.url.endswith(f'#apple{apple}-{name}-rc22')
            rows = page.locator('#list [data-id]').evaluate_all('a=>a.map(n=>n.dataset.id)')
            assert len(set(rows)) == len(rows)
            for item in ('androidIcon11', 'androidRail21', 'androidKeys22'):
                assert (item in rows) == android
            for item in ('scroll22', 'paste22'):
                assert (item in rows) == (windows or android)
            assert ('source22' in rows) == (name in ('pcmac','androidmac'))
            assert ('appearance74' in rows) == (apple=='74' and name.startswith(('phone','pad')))
            for width, height in ((390,844),(844,390),(1024,768),(768,1024)):
                page.set_viewport_size(dict(width=width, height=height))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
    route.select_option('androidpc')
    item = page.locator('[data-id="androidKeys22"] [data-status="pass"]')
    item.click()
    page.reload()
    assert item.get_attribute('aria-pressed') == 'true'
    suite.select_option('rc21a11')
    assert not item.count()
    suite.select_option('rc22')
    assert item.get_attribute('aria-pressed') == 'true'
    route.select_option('androidmac')
    assert item.get_attribute('aria-pressed') == 'false'
    page.goto(page.url.split('#')[0]+'#apple74-androidpc')
    page.reload()
    assert suite.input_value() == 'rc21'
    verify_mobile11(page)


def verify_mobile13(page):
    page.set_default_timeout(4000)
    build, route, suite = (page.locator('#'+name) for name in ('build', 'route', 'suite'))
    assert build.input_value() == '74' and suite.input_value() == 'rc22a13'
    directions = ('phone', 'pad', 'padpc', 'phonepc', 'macpc', 'pcmac', 'androidpc', 'androidmac')
    base = page.url.split('#')[0]
    for apple in ('75', '74mac75', '75mac74'):
        build.select_option(apple)
        suite.select_option('rc22')
        previous = {name: page.evaluate('n=>storeKey(n)', name) for name in directions}
        suite.select_option('rc22a13')
        for name in directions:
            route.select_option(name)
            android = name.startswith('android')
            apple75 = name.startswith(('phone','pad')) and apple.startswith('75')
            assert page.url.endswith(f'#apple{apple}-{name}-rc22a13')
            assert (page.evaluate('n=>storeKey(n)', name) != previous[name]) == android
            assert ('Android 0.15 RC 13' in page.evaluate('n=>version(n)', name)) == android
            rows = page.locator('#list [data-id]').evaluate_all('a=>a.map(n=>n.dataset.id)')
            assert len(set(rows)) == len(rows)
            for item in ('androidTouch13','androidRail13','androidIme13','androidKeys22','androidRail21'):
                assert (item in rows) == android, (apple, name, item)
            for item in ('touch75','paste75','layout75'):
                assert (item in rows) == apple75, (apple, name, item)
            for width, height in ((390,844),(844,390),(1024,768),(768,1024)):
                page.set_viewport_size(dict(width=width, height=height))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name, width)
    route.select_option('androidpc')
    item = page.locator('[data-id="androidTouch13"] [data-status="pass"]')
    item.click()
    page.reload()
    assert item.get_attribute('aria-pressed') == 'true'
    suite.select_option('rc22')
    assert not item.count()
    suite.select_option('rc22a13')
    assert item.get_attribute('aria-pressed') == 'true'
    route.select_option('androidmac')
    assert item.get_attribute('aria-pressed') == 'false'
    page.goto(base+'#apple74-androidpc-rc22')
    page.reload()
    verify_mobile12(page)


def verify_mobile14(page):
    page.set_default_timeout(4000)
    build, route, suite = (page.locator('#'+name) for name in ('build','route','suite'))
    if build.input_value() == '74':
        # Upstream keeps its Apple 74 landing page. The Windows bundle
        # opens directly on Mac 78. Both accept the same explicit links.
        page.goto(page.url.split('#')[0]+'#apple78-pcmac-rc23a14')
        page.reload()
    assert build.input_value() == '78' and suite.input_value() == 'rc23a14'
    page.locator('#scrollDetails summary').click()
    directions = ('phone','pad','padpc','phonepc','macpc','pcmac','androidpc','androidmac')
    base = page.url.split('#')[0]
    for apple in ('78','77mac78','78mac77'):
        build.select_option(apple)
        suite.select_option('rc22a13')
        previous = {name: page.evaluate('n=>storeKey(n)',name) for name in directions}
        suite.select_option('rc23a14')
        for name in directions:
            route.select_option(name)
            assert page.url.endswith(f'#apple{apple}-{name}-rc23a14'), page.url
            key, label = page.evaluate('n=>[storeKey(n),version(n)]',name)
            android = name.startswith('android')
            assert (key != previous[name]) == (name not in ('phone','pad')), key
            assert ('w23a14' in key) == (name not in ('phone','pad')), key
            assert ('Windows 0.15 RC 23' in label) == ('pc' in name), label
            assert ('Android 0.15 RC 14' in label) == android, label
            rows = page.locator('#list [data-id]').evaluate_all('a=>a.map(n=>n.dataset.id)')
            assert len(rows) == len(set(rows)) and 'androidKeys22' not in rows
            for item in ('androidTouch13','start23','androidKeys23','dock23'):
                assert (item in rows) == android, (apple,name,item)
            assert ('grant23' in rows) == name.endswith('pc')
            mac_host = name in ('phone','pad','pcmac','androidmac')
            assert ('click78' in rows) == (mac_host and apple.endswith('78')), (apple,name)
            source = apple.endswith('78') if name == 'macpc' else apple.startswith('78')
            scroll = android or (name != 'pcmac' and source)
            assert ('scroll78' in rows) == scroll, (apple,name)
            assert page.locator('#inputModeField').is_visible() == scroll
            for w,h in ((390,844),(844,390),(1024,768),(768,1024)):
                page.set_viewport_size(dict(width=w,height=h))
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (name,w)
    route.select_option('androidpc')
    item = page.locator('[data-id="androidKeys23"] [data-status="pass"]')
    item.click()
    page.locator('#inputMode').select_option('fine')
    assert page.evaluate("scrollKey('androidpc').endsWith('-fine')")
    page.reload()
    assert item.get_attribute('aria-pressed') == 'true'
    suite.select_option('rc22a13')
    page.locator('#scrollDetails summary').click()
    assert not item.count() and not page.locator('#inputModeField').is_visible()
    assert page.locator('[data-id="androidKeys22"]').count() == 1
    suite.select_option('rc23a14')
    assert item.get_attribute('aria-pressed') == 'true'
    route.select_option('androidmac')
    assert item.get_attribute('aria-pressed') == 'false'
    page.goto(base+'#apple78-pcmac-rc22a13')
    page.reload()
    assert route.input_value() == 'pcmac' and suite.input_value() == 'rc22a13'
    assert page.locator('[data-id="click78"]').count() == 1
    page.goto(base+'#apple74-androidpc-rc22a13')
    page.reload()
    verify_mobile13(page)


def run(path, channel=None, mobile11=False, mobile12=False, mobile13=False, mobile14=False):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, **({'channel': channel} if channel else {}))
        try:
            page = browser.new_page(offline=True)
            errors, outside = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: outside.append(r.url) if not r.url.startswith('file:') else None)
            page.goto(path.resolve(strict=True).as_uri())
            if mobile14:
                verify_mobile14(page)
            elif mobile13:
                verify_mobile13(page)
            elif mobile12:
                verify_mobile12(page)
            elif mobile11:
                verify_mobile11(page)
            else:
                verify(page)
            assert not errors and not outside, (errors, outside)
            print(('80 routes, 304 layouts' if mobile14 else '56 routes, 208 layouts' if mobile13 else '32 routes, 112 layouts' if mobile12 else '16 routes, 48 layouts' if mobile11 else '8 routes, 24 layouts') +
                  ', old links, scoped local results, no network')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', type=Path)
    parser.add_argument('--channel', choices=['msedge', 'chrome'])
    parser.add_argument('--mobile11', action='store_true', help='Verify the Apple 73 + Android RC 11 candidate')
    parser.add_argument('--mobile12', action='store_true', help='Verify the Apple 74 + Windows RC 22 + Android RC 12 candidate')
    parser.add_argument('--mobile13', action='store_true', help='Verify Apple 74/75 and the Android RC 13 overlay')
    parser.add_argument('--mobile14', action='store_true', help='Verify Apple 78 + Windows RC 23 + Android RC 14')
    args = parser.parse_args()
    run(args.page, args.channel, args.mobile11, args.mobile12, args.mobile13, args.mobile14)
