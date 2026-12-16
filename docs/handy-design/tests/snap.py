"""Render local prototype states for review. Usage: python tests/snap.py win ios-light-landscape-session"""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys,json,os
ROOT=Path(__file__).resolve().parents[1]
DIMS=json.loads((ROOT/'tokens.json').read_text(encoding='utf8'))['frames']
default=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
chrome=os.environ.get('HANDY_CHROME',str(default) if default.exists() else None)
def run():
    target=Path(os.environ.get('SNAP_DIR',str(ROOT/'previews')))
    target.mkdir(exist_ok=True,parents=True)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chrome,headless=True)
        p=b.new_page(device_scale_factor=float(os.getenv('DPR','1')))
        p.context.set_offline(True)
        p.on('pageerror',lambda err: print('JS ERROR:',err))
        p.on('console',lambda msg: print(msg.type,msg.text[:160]) if msg.type=='error' else None)
        for arg in sys.argv[1:] or ['win']:
            a=arg.split('-'); plat=a[0]
            theme=a[1] if len(a)>1 else 'dark'
            if plat=='studio':
                w,h=map(int,theme.split('x'))
                query=a[2] if len(a)>2 else 'platform=win'
            else:
                w,h=DIMS[plat]
                orientation=a[2] if len(a)>2 else 'portrait'
                if orientation in ('land','landscape') and w<h: w,h=h,w
                screen=a[3] if len(a)>3 else 'devices'
                query=f'raw=1&platform={plat}&theme={theme}&scene={screen}&layout={"portrait" if h>w else "landscape"}'
                if len(a)>4: query+='&'+a[4]
            p.set_viewport_size(dict(width=w,height=h))
            p.goto('about:blank')
            p.goto((ROOT/'index.html').as_uri()+'#'+query)
            p.evaluate('document.fonts.ready')
            p.wait_for_timeout(200)
            p.screenshot(path=target/(arg+'.png'),animations='disabled')
            print(arg, p.evaluate('''() => [document.querySelector('#device')?.dataset?.scene,...[...document.querySelectorAll('[data-scroll]')].map(e=>[e.dataset.scroll,e.clientWidth-e.scrollWidth,e.clientHeight-e.scrollHeight])]'''))
        b.close()
if __name__=='__main__':
    run()
