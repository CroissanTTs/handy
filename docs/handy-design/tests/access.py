"""Exercise the four controller states and their boundaries in the offline design."""
from snap import ROOT, chrome
from layout import CHECK, combos
from playwright.sync_api import sync_playwright

def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome,headless=True)
        p = browser.new_page(reduced_motion='reduce')
        p.context.set_offline(True)
        p.set_default_timeout(2800)
        errors = []
        p.on('request',lambda r: errors.append('external') if r.url.startswith(('http:','https:')) else None)
        p.on('pageerror',lambda error: errors.append(str(error)))
        p.on('console',lambda message: errors.append(message.text[:140]) if message.type in ('warning','error') else None)
        total = 0
        base = (ROOT/'index.html').as_uri()
        for platform,layout,theme,w,h in combos(extra=True):
            p.set_viewport_size(dict(width=w,height=h))
            for scope in ('none','read','folder','write'):
                p.goto('about:blank')
                params=f'platform={platform}&layout={layout}&theme={theme}&scene=files&w={w}&h={h}&scope={scope}&raw=1'
                p.goto(base+'#'+params)
                p.evaluate('document.fonts.ready')
                p.evaluate('()=> new Promise(resolve=>requestAnimationFrame(()=>resolve(1)))')
                def button(action):
                    return p.locator(f'[data-act="{action}"]').first
                if scope=='none':
                    assert p.locator('.scopeOff').is_visible(),params
                    assert not p.locator('.fileItem,.filePath,[data-act="upload"],[data-act="download"]').count(),params
                else:
                    assert button('upload').is_disabled()==(scope=='read'),params
                    assert button('updir').is_disabled()==(scope=='folder'),params
                    assert bool(p.locator('[data-act="dir:root"]').count())==(scope!='folder' and w>=700 and platform not in ['ios','android','harmony']),params
                    if scope=='folder':
                        assert '传输目录' in p.locator('.crumbs').inner_text(),params
                        assert '会议记录' not in p.locator('.fileList').inner_text(),params
                    else:
                        assert '会议记录' in p.locator('.fileList').inner_text(),params
                total+=1
                flags=p.evaluate(CHECK)
                if flags: errors.append([params,flags])
        print('Verified',total,'file scoping layouts.',len(errors),'issues')
        assert not errors,errors[:5]
        browser.close()

if __name__=='__main__': run()
