"""Print the editable review book with Chromium, preserving embedded CJK font shaping."""
from snap import ROOT,chrome
from playwright.sync_api import sync_playwright
from pathlib import Path
import os, sys, shutil
output=ROOT/'output'/'pdf'
out=output/'Handy-Design-2.0.pdf'
preview=ROOT/'previews'
screen=preview/'screens'
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--disable-lcd-text'])
    ctx=browser.new_context(viewport={'width':1600,'height':1040},device_scale_factor=1.0)
    ctx.set_offline(True)
    p=ctx.new_page();errors=[]
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.on('console',lambda msg: errors.append(msg.text[:140]) if msg.type=='error' else None)
    p.goto((ROOT/'src/book.html').as_uri())
    p.evaluate("()=>Promise.all([document.fonts.ready,...Array.from(document.images,i=>i.decode())])")
    check=p.evaluate("""()=>Array.from(document.querySelectorAll('article'),(a,i)=>{
        const box=a.getBoundingClientRect(),head=a.querySelector('.subtitle')||a.querySelector('header'),bottom=a.querySelector('footer');
        const figs=Array.from(a.querySelectorAll('figure,aside,.rules,.toneSpec')).map(e=>e.getBoundingClientRect());
        let l=Math.min(...figs.map(f=>f.left)),r=1600-Math.max(...figs.map(f=>f.right));
        let t=Math.min(...figs.map(f=>f.top))-head.getBoundingClientRect().bottom;
        let b=bottom.getBoundingClientRect().top-Math.max(...figs.map(f=>f.bottom));
        return [i+1,...[l,r,t,b].map(Math.round)]
    })""")
    assert not errors,errors
    print('Page with minimum clearance of title/footer/left/right:',min(check,key=lambda v:min(v[1:])))
    print('Flags:',[row for row in check if min(row[1:])<14])
    output.mkdir(exist_ok=True,parents=True)
    p.pdf(path=out,print_background=True,prefer_css_page_size=True,margin={k:"0px" for k in ['top','bottom','left','right']},tagged=True)
    print('PDF',len(check),'pages',out.stat().st_size)
    for idx,n in [(0,'overview'),(7,'phones'),(11,'tablets'),(4,'access-flow'),(5,'access-states'),(20,'peer-preview')]:
        p.locator('article').nth(idx).screenshot(path=preview/f'{n}.png')
    for src,name in [('windows-sharing','sharing'),('windows-permissions','permissions'),('win-landscape-dark','windows-dark'),('mac-landscape-light','macos-light')]:
        shutil.copyfile(screen/(src+'.png'),preview/(name+'.png'))
    browser.close()
    if any(min(row[1:])<0 for row in check):sys.exit(1)
