"""Optional offline check. Only the isolated headless page receives synthetic input."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


HTML = Path(__file__).resolve().parents[1]/'docs'/'collaboration'/'keyboard-104-check.html'
KEYS = (['NumLock'] + ['Numpad' + str(n) for n in range(10)]
        + ['NumpadDivide', 'NumpadMultiply', 'NumpadSubtract', 'NumpadAdd', 'NumpadEnter', 'NumpadDecimal'])


def verify(page, target):
    def text(name):
        return page.locator('#' + name).inner_text()

    def click(name):
        page.locator('#' + name).click()

    click(target)
    click('reset')
    assert page.locator('#probe').is_disabled() and text('count') == '0 / 17'
    assert page.locator('.cap').count() == 17
    assert set(page.locator('.cap').evaluate_all('list => list.map(cell => cell.dataset.code)')) == set(KEYS)
    click('start')
    assert page.locator('#probe:focus').count() == 1
    for key, code in [('1', 'Digit1'), ('/', 'Slash'), ('Enter', 'Enter'), ('ControlRight', 'ControlRight'),
                      ('AltLeft', 'AltLeft'), ('ArrowRight', 'ArrowRight')]:
        page.keyboard.press(key)
        assert text('wire') == code and text('count') == '0 / 17', (key, text('wire'))
    page.keyboard.insert_text('sample')
    assert text('readout') == '收到文字事件' and text('count') == '0 / 17'
    assert not page.locator('#probe').input_value() and 'sample' not in page.locator('body').inner_text()
    page.keyboard.down('Numpad1')
    page.keyboard.down('Numpad1')
    assert page.locator('.cap.held').count() == 1 and text('count') == '0 / 17'
    page.locator('#probe').blur()
    page.keyboard.up('Numpad1')
    assert not page.locator('.held').count() and text('count') == '0 / 17' and text('status') == '已停止'
    click('start')
    for i, code in enumerate(KEYS):
        page.keyboard.down(code)
        assert text('wire') == code and page.locator('.cap.held').count() == 1, (code, text('wire'))
        assert text('count') == f'{i} / 17'
        page.keyboard.up(code)
        assert text('count') == f'{i+1} / 17' and not page.locator('.held').count()
    assert page.locator('.ok.cap').count() == 17
    page.keyboard.press('Numpad5')
    assert text('count') == '17 / 17'
    click('start')
    assert text('status') == '已停止' and page.locator('#probe').is_disabled()
    click('start')
    page.keyboard.press('Escape')
    assert text('status') == '已停止' and not page.locator('.held').count()
    click('start')
    page.keyboard.down('NumpadDivide')
    click('mac' if target == 'win' else 'win')
    page.keyboard.up('NumpadDivide')
    assert page.locator('#probe').is_disabled() and text('count') == '0 / 17'


def run(channel):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, **({'channel': channel} if channel else {}))
        try:
            page = browser.new_page(offline=True)
            page.set_default_timeout(4500)
            errors, outside = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: outside.append(r.resource_type) if r.url != HTML.as_uri() else None)
            page.goto(HTML.as_uri())
            assert page.locator('#mac').get_attribute('aria-pressed') == 'true'
            page.goto(HTML.as_uri() + '#windows')
            page.reload()
            assert page.locator('#win').get_attribute('aria-pressed') == 'true'
            for target in ('mac', 'win'):
                verify(page, target)
            for scheme in ('dark', 'light'):
                page.emulate_media(color_scheme=scheme)
                for width, height in [(360, 780), (740, 600), (741, 600), (800, 600), (1280, 720), (1920, 1080)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                    assert page.locator('.cap').evaluate_all(
                        'keys => keys.every(k => k.scrollWidth <= k.clientWidth && k.scrollHeight <= k.clientHeight)')
            assert not errors and not outside, (errors, outside)
            print('Passed both directions, 17 positions, main keys, hold, blur, text, exit, 12 layouts, no network')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', choices=['msedge', 'chrome'])
    run(parser.parse_args().channel)
