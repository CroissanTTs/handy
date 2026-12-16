"""Offline layout matrix, including the phone and tablet orientation permutations."""
from snap import ROOT, DIMS, chrome
from playwright.sync_api import sync_playwright
import json,os,sys
CHECK = """() => {
 const q=s=>[...document.querySelectorAll(s)],box=document.querySelector('#device').getBoundingClientRect(),fail=[];
 const add=(el,reason)=>fail.push([(el.dataset.act || el.className?.baseVal || el.className || el.tagName).slice(0,65),reason]);
 const hidden=el=>el.getBoundingClientRect().width<1 || el.closest('svg') || getComputedStyle(el).visibility==='hidden';
 for (let el of q('#device button,#device input,#device select,#device label,#device h2,#device textarea,#device [data-scroll],.tabs,.filePath,.sessionTop,.hostActions,.sheetHead,.workarea,.sidenav,.fileItem,.tone,.topActions,.peerTitle,.modeTabs,.monitorBar,.trackTop,.deviceSummary,.pcRow,.infoLine,.pcName,.localFoot')){
   if(hidden(el))continue;
   const r=el.getBoundingClientRect();
   if(r.left<box.left-2||r.right>box.right+2) add(el,'beyond window '+Math.round(Math.max(box.left-r.left,r.right-box.right)));
   if(el.scrollWidth-el.clientWidth>3 && !el.matches('.clip,.fileLabel,.linkName,.deviceItem,.pageScroll') && !el.closest('.functionBar'))
     add(el,'inner overflow '+(el.scrollWidth-el.clientWidth));
   if(el.matches('button')&&el.scrollHeight-el.clientHeight>4&&!el.matches('.navItem,.ib')&&getComputedStyle(el).overflow!=='hidden')add(el,'label height '+(el.scrollHeight-el.clientHeight));
 }
 for(let el of q('.ic use')){
  const id=el.getAttribute('href');
  if(!document.querySelector(id))fail.push([id,'missing icon'])
 }
 if(document.querySelector('#app').innerText.length===0)fail.push(['app','empty'])
 return fail;
}"""
def combos(extra=False):
    for p,(w,h) in DIMS.items():
        for o in (['landscape'] if p in ['win','mac'] else ['portrait','landscape']):
            x,y=sorted([w,h],reverse=o=='landscape')
            for t in ['dark','light']:
                yield p,o,t,x,y
    if extra:
        for p,w,h in [('android',360,720),('android',720,360),('ios',375,667),('ios',667,375),('android',320,640),('android',640,320),('ios',812,375),('ipad',768,1024),('ipad',1024,768),('ipad',744,1133),('android',384,854),('win',1024,660),('mac',1080,690)]:
            yield p,('portrait' if w<h else 'landscape'),'dark',w,h
def run(extra):
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chrome,headless=True)
        page=b.new_page(reduced_motion='reduce')
        page.context.set_offline(True)
        reports=[];errors=[];total=0;tested=0
        page.on('pageerror',lambda ex: errors.append([case, str(ex)]))
        page.on('console',lambda e: errors.append([case,e.text[:130]]) if e.type in ['warning','error'] else None)
        page.on('request',lambda r: errors.append([case,'external request']) if r.url.startswith(('http:','https:')) else None)
        for p,o,t,w,h in combos(extra):
            tested+=1
            params=f'raw=1&platform={p}&theme={t}&scene=devices&layout={o}&w={w}&h={h}'
            case=[p,o,t,w,h,'devices']
            page.set_viewport_size({'width':w,'height':h})
            page.goto('about:blank')
            page.goto((ROOT/'index.html').as_uri()+'#'+params)
            page.evaluate('document.fonts.ready')
            scenes=page.locator('select[data-preview=scene] option').evaluate_all('(els)=>els.map(e=>e.value)')
            assert len(scenes)>=11
            for screen in scenes:
                case=[p,o,t,w,h,screen]
                page.locator('select[data-preview=scene]').evaluate("""(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}))}""",screen)
                page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(0))))")
                total+=1
                failed=page.evaluate(CHECK)
                if failed: reports.append([case,failed])
            if tested%7==0:print(tested,total,len(reports),'screens with findings',len(errors),'errors',flush=True)
        b.close()
    output={'configurations':tested,'screens':total,'errors':errors,'reports':reports}
    where=os.getenv('LAYOUT_JSON')
    if where:
        from pathlib import Path
        Path(where).write_text(json.dumps(output,indent=1,ensure_ascii=False),encoding='utf-8')
    print('checked',tested,total,len(errors),'errors',len(reports),'layout flags')
    for i in errors[:3]+reports[:5]:print(i)
    if errors or reports:sys.exit(1)
if __name__=='__main__':
    run('--extra' in sys.argv)
