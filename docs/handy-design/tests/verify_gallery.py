"""Check local links, asset dimensions, controls, keyboard navigation, and common windows."""
from snap import ROOT, chrome
from playwright.sync_api import sync_playwright
import os, json, pathlib

def run():
    screens=ROOT/'previews'/'screens'
    rows=json.loads((screens/'frames.json').read_text(encoding='utf8'))
    files={entry['name'] for entry in rows}
    assert files=={file.stem for file in screens.glob('*.png')}
    start=(ROOT/'previews'/'index.html').as_uri()
    errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chrome,headless=True)
        p=b.new_page(reduced_motion='reduce')
        p.context.set_offline(True)
        p.set_default_timeout(4800)
        p.on('request',lambda r:errors.append('unexpected request') if r.url.startswith(('http:','https:')) else None)
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('console',lambda msg:errors.append(msg.text[:140]) if msg.type in ('warning','error') else None)
        p.goto(start);p.evaluate('document.fonts.ready')
        cards=p.locator('.frame')
        assert cards.count()==len(files)
        assert set(cards.evaluate_all('els=>els.map(el=>el.dataset.id)'))==files
        info=p.evaluate("""async()=>{const out=[];for(const i of document.querySelectorAll('.tile img')){
          i.loading='eager';await i.decode();
          if(Math.abs(i.naturalWidth/i.naturalHeight-i.getAttribute('width')/i.getAttribute('height'))>0.004)out.push('unexpected image');
          if(i.naturalWidth<+i.getAttribute('width')||i.naturalHeight<+i.getAttribute('height'))out.push(i.src)
        }return out}""")
        assert not info,info[:4]
        for row in rows:
            tag=row['name']
            p.locator(f'.frame[data-id="{tag}"]').evaluate('e=>e.click()')
            assert p.locator('#original').get_attribute('href').endswith(tag+'.png')
            q=p.evaluate("()=>Object.fromEntries(new URLSearchParams(new URL(document.querySelector('#demo').href).hash.slice(1)))")
            assert q['platform']==row['platform'] and q['theme']==row['theme'] and q['layout']==row['orientation'] and q['scene']==row['scene']
            for field in ('scope','model','peer'):assert q.get(field)==row.get(field)
            p.keyboard.press('Escape')
        for w,h in [(1440,900),(1024,768),(768,1024),(412,892),(844,390),(320,640)]:
            p.set_viewport_size(dict(width=w,height=h))
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),w
            p.evaluate('scrollTo(0,0)')
            if os.getenv('SNAP_DIR') and w in (1440,412):
                p.screenshot(path=str(pathlib.Path(os.environ['SNAP_DIR'])/f'gallery-{w}.png'))
            p.locator('#section').select_option(label='共享与权限')
            p.locator('#kind').select_option(label='手机')
            assert cards.count()==4
            cards.first.click();p.locator('#large').evaluate('el=>el.decode()')
            assert p.locator('#focus').is_visible()
            assert p.evaluate("""()=>['#close','#next','#demo','#zoom','#large'].every(s=>{
              const e=document.querySelector(s).getBoundingClientRect();
              return e.right<=innerWidth+1&&e.left>=-1&&e.bottom<=innerHeight+1&&e.top>=-1})"""), (w,h)
            p.locator('#zoom').click()
            assert p.locator('#zoom').get_attribute('aria-pressed')=='true'
            p.keyboard.press('ArrowRight')
            assert p.locator('#position').inner_text()=='2 / 4'
            assert 'scope=read' in p.locator('#demo').get_attribute('href')
            p.keyboard.press('Escape')
            assert not p.locator('#focus').is_visible()
            p.locator('#clear').click()
            assert cards.count()==len(rows)
        p.locator('.frame[data-id="android-access-none"]').click()
        p.locator('#demo').click()
        p.locator('.scopeOff').wait_for(state='visible')
        assert not errors,errors[:5]
        print('Verified',len(rows),'gallery cards, images and links in six layouts. No network requests or script errors.')
        b.close()

if __name__=='__main__':run()
