"""Rebuild native alpha masks and transparent Handy wordmarks from the design package."""

import base64
import json
from pathlib import Path
import re
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / 'docs/handy-design'
ASSETS = DESIGN / 'assets'
OUT = ROOT / 'windows/art'
NAMES = (
    'monitor monitor-up monitor-play monitor-smartphone folder folder-open files command shield-check columns-2 '
    'shield-alert settings plus copy qr-code search list-filter refresh-cw chevron-down chevron-up '
    'chevron-left chevron-right ellipsis check x move-up-right play power power-off settings-2 '
    'inbox info file-text arrow-right-left square pencil-line sun moon sun-moon smartphone '
    'trash-2 link unlink keyboard mouse mic clipboard eye eye-off lock-keyhole sliders-horizontal '
    'laptop tablet wifi network clock arrow-up arrow-down folder-up download upload'
).split()


def build():
    OUT.mkdir(exist_ok=True)
    symbols = (ASSETS / 'icons.svg').read_text('utf8')
    available = set(re.findall('id="ic-([^"]+)"', symbols))
    if set(NAMES) - available:
        raise ValueError('Missing ' + str(set(NAMES) - available))
    with sync_playwright() as pw:
        executable = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
        browser = pw.chromium.launch(
            executable_path=os.environ.get('HANDY_CHROME', str(executable) if executable.is_file() else None)
        )
        page = browser.new_page(viewport=dict(width=8 * 72, height=((len(NAMES) + 7) // 8) * 72))
        page.context.set_offline(True)
        page.set_content(
            '<style>body{margin:0;display:grid;grid-template-columns:repeat(8,72px)}</style>'
            + symbols
            + ''.join(
                '<svg width="72" height="72" fill="none" stroke="white" '
                'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
                f'viewBox="0 0 24 24"><use href="#ic-{name}"/></svg>'
                for name in NAMES
            )
        )
        page.screenshot(path=str(OUT / 'icons.png'), omit_background=True)
        (OUT / 'icons.json').write_text(json.dumps(NAMES), encoding='utf8')
        for variant in ['graphite', 'ivory']:
            encoded = base64.b64encode((ASSETS / f'brand/wordmark-{variant}.svg').read_bytes()).decode()
            page.set_viewport_size(dict(width=540, height=148))
            page.set_content(
                '<style>body{margin:0}</style><img width="540" src="data:image/svg+xml;base64,'
                + encoded
                + '">'
            )
            page.evaluate('document.images[0].decode()')
            page.locator('img').screenshot(path=str(OUT / f'wordmark-{variant}.png'), omit_background=True)
        browser.close()


if __name__ == '__main__':
    build()
