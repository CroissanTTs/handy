"""Generate the original UI illustrations in a local Canvas. No network or device access."""
from pathlib import Path
from base64 import b64decode
from playwright.sync_api import sync_playwright
import os

root = Path(__file__).resolve().parents[1]
default_chrome = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
chrome = os.getenv('HANDY_CHROME', str(default_chrome) if default_chrome.is_file() else None)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=chrome)
    page = browser.new_page()
    page.add_script_tag(path=root/'src/artwork.js')
    for name, key in [('ridge','ridge'),('tide',0),('moss',1),('clay',2)]:
        encoded = page.evaluate('(k)=>createHandyArt(k)',key)
        target = root/'assets'/f'{name}.webp'
        target.write_bytes(b64decode(encoded.split(',')[1]))
        print(target.name, target.stat().st_size)
    browser.close()
