"""Build the local catalogue and inspect all intrinsic icon/illustration assets."""
from playwright.sync_api import sync_playwright
from snap import ROOT,chrome
from pathlib import Path
import json
from base64 import b64encode
db=json.loads((ROOT/'devices.json').read_text(encoding='utf8'))
models=db['models']
stems={key:[(f,key if i==0 else key+'--'+f) for i,f in enumerate(item['finishes'])] for key,item in models.items()}
files=[stem for finishes in stems.values() for _,stem in finishes]
out=ROOT/'previews'
def card(key):
    d=models[key]
    src='../assets/devices/'
    cards=[]
    for finish,stem in stems[key]:
        name,color=db['finishes'][finish]
        demo='../index.html#platform=win&amp;scene=models&amp;model='+key+'&amp;finish='+finish
        variant='alternate' if stem!=key else 'primary'
        label=d['title']+' · '+name
        cards.append(f"""<article class="{variant}"><a class="design" href="{demo}" aria-label="预览{label}">
        <img src="{src}svg/{stem}.svg" alt=""><b>{d['title']}</b><span class="paintName" style="--finish:{color}">{name}</span></a>
        <div class="formats"><a href="{src}svg/{stem}.svg" aria-label="{label} SVG">SVG</a><i></i><a href="{src}png/{stem}.png" aria-label="{label} PNG">PNG</a><i></i><a href="{src}small/{stem}.png" aria-label="{label}列表图">列表图</a></div></article>""")
    return ''.join(cards)
def collection(title,cols,groups):
    entries=[k for k,d in models.items() if d['group'] in groups]
    return f"""<div class="group"><h2>{title}<em>{len(entries)}</em></h2><div style="--cols:{cols}" class="collection">{''.join(map(card,entries))}</div></div>"""
def mark(theme,cls,name):
    return f"""<article class="{cls}"><img src="../assets/brand/wordmark-{theme}.svg" alt="Handy" class="lockup">
    <div class="note">{name}</div><div class="formats"><a href="../assets/brand/mark-{theme}.svg">标志</a><i></i><a href="../assets/brand/wordmark-{theme}.svg">组合字标</a></div></article>"""
html=(ROOT/'src/visuals.html').read_text(encoding='utf8')
parts=dict(
    MODELS=str(len(models)),TOTAL=str(len(files)),
    GROUPS=collection('Windows 与服务器',4,['win'])+collection('Mac',5,['mac'])+collection('手机、平板与通用设备',4,['phone','tablet','other']),
    LOGOS=mark('graphite','dark','石墨琥珀')+mark('ivory','light','暖白陶橙'),
    ICONS=''.join(f'<a href="../assets/brand/app-{k}.png"><img src="../assets/brand/app-{k}.svg" alt="{s}"><small>{s}</small></a>' for k,s in [('graphite','石墨'),('ivory','暖白'),('clay','陶橙')]),
    SIZES=''.join(f'<a style="--w:{n}px" href="../assets/handy{f}.svg"><img src="../assets/handy{f}.svg" alt=""><small>{n} px</small></a>' for n,f in [(x,'-small' if x<25 else '') for x in [16,20,24,32,48,64,80]])
)
for name,value in parts.items():html=html.replace('@@'+name+'@@',value)
path=out/'devices.html'
path.write_text(html,encoding='utf8')
assert '@@' not in html
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=chrome,headless=True)
    p=b.new_page(viewport=dict(width=1520,height=980),reduced_motion='reduce')
    p.context.set_offline(True)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('console',lambda m:errors.append(m.text[:120]) if m.type in ['error','warning'] else None)
    p.on('request',lambda r:errors.append('external request') if r.url.startswith(('https:','http:')) else None)
    p.goto(path.as_uri())
    p.evaluate('()=>Promise.all([document.fonts.ready,...Array.from(document.images,i=>i.decode())])')
    for link in p.locator('a').evaluate_all("els=>els.map(e=>e.getAttribute('href').split('#')[0])"):
        if link:assert (out/link).is_file(),link
    assert p.locator('.design:visible').count()==len(models)
    p.locator('#devices').screenshot(path=out/'devices.png')
    p.locator('#brand').screenshot(path=out/'brand.png')
    for w,h in [(1440,900),(980,660),(768,1024),(844,390),(390,844),(320,640)]:
        p.set_viewport_size(dict(width=w,height=h))
        for n in [len(files),len(models)]:
            p.locator('label[for="showFinishes"]').click()
            assert p.locator('.design:visible').count()==n
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), w
        overlap=p.evaluate("""()=>[...document.querySelectorAll('.identity .note')].some(el=>el.getBoundingClientRect().right>el.nextElementSibling.getBoundingClientRect().left)""")
        assert not overlap,w
    # Check the serialized SVGs with an independent image load. This catches
    # missing definitions and invisible internal references in exported assets.
    sources={key:[b64encode((ROOT/'assets'/'devices'/kind/(key+'.'+kind)).read_bytes()).decode() for kind in ['svg','png']] for key in files}
    check=b.new_page()
    check.context.set_offline(True)
    findings=check.evaluate("""async(sources)=>{const issues=[];
     for(const [key,[vector,raster]] of Object.entries(sources)){
       const img=new Image(), target=new Image();
       img.src='data:image/svg+xml;base64,'+vector;
       target.src='data:image/png;base64,'+raster;
       await Promise.all([img.decode(),target.decode()]);
       const w=img.width,h=img.height;
       const can=document.createElement('canvas');can.width=w;can.height=h;
       const c=can.getContext('2d',{willReadFrequently:true});c.drawImage(img,0,0);
       const d=c.getImageData(0,0,w,h).data;let count=0;for(let j=3;j<d.length;j+=4)if(d[j]>164)count++;
       c.clearRect(0,0,w,h);c.drawImage(target,0,0);
       const ref=c.getImageData(0,0,w,h).data;let total=0;
       for(let q=0;q<ref.length;q++)total+=Math.abs(ref[q]-d[q]);
       if(count<.14*w*h||total/d.length>2.8)issues.push([key,count,total/d.length]);
    }return issues}""",sources)
    assert not findings,findings
    assert not errors,errors[:5]
    b.close()
    print('All device vectors, brand images, gallery links and six widths checked.')
