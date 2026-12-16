"""Export the actual component artwork as self-contained SVG and transparent PNG."""
from pathlib import Path
from base64 import b64encode
from xml.etree import ElementTree as ET
from playwright.sync_api import sync_playwright
import json,re,struct
from snap import ROOT,chrome

TARGET=ROOT/'assets'/'devices'
def read(f):
    return (ROOT/f).read_text(encoding='utf8')
def data(name):
    return b64encode((ROOT/'assets'/(name+'.webp')).read_bytes()).decode('ascii')

def load_component(page):
    css=''.join('--'+name+':url("data:image/webp;base64,'+data(name)+'");' for name in ['ridge','tide','moss','clay'])
    page.set_content('<!doctype html><meta charset="utf-8"><style>:root{'+css+'}*{margin:0}#single{width:100vw;height:100vh;display:block}#single svg{width:100%;height:100%;display:block}</style><main id="single"></main>')
    sources=['devices','hardware','screens','chassis']
    page.add_script_tag(content='const deviceData='+read('devices.json')+';const $=q=>document.querySelector(q);\n'+'\n'.join(read('src/'+src+'.js') for src in sources))
    page.evaluate("()=>{document.body.insertAdjacentHTML('afterbegin',hardwarePaint())}")

# Keep only the referenced gradients, masks, bitmaps, patterns, and paths.
EXPORT=r"""([key,finish,mini])=>{
 const slot=document.querySelector('#single'),model=profile.models[key];
 slot.innerHTML=hardware(sampleMachine(key,finish),mini);
 const svg=slot.querySelector('svg'), source=document.querySelector(svg.querySelector('use').getAttribute('href'));
 const defs=[],seen=new Set();
 function visit(node){
   for(const [,id] of node.outerHTML.matchAll(/#(hw-[a-zA-Z0-9-]+)/g)){
      if(seen.has(id)) continue;
      seen.add(id);
      const def=document.getElementById(id);
      if(!def)throw Error('Missing SVG definition '+id);
      if(source.contains(def))continue;
      visit(def);
      defs.push(def.outerHTML)
   }
 }
 visit(source);
 return '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="'+svg.getAttribute('viewBox')+'" width="'+(mini?144:840)+'" height="'+(mini?84:492)+'" role="img" aria-label="'+model.title+'"><defs>'+defs.join('')+'</defs>'+source.outerHTML+'</svg>'
}"""
def export():
    items=json.loads(read('devices.json'))['models']
    forms=[(key,finish,key if i==0 else key+'--'+finish)
           for key,item in items.items() for i,finish in enumerate(item['finishes'])]
    for sub in ['svg','png','small']:(TARGET/sub).mkdir(exist_ok=True,parents=True)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chrome,headless=True,args=['--disable-lcd-text'])
        p=b.new_page(reduced_motion='reduce')
        p.context.set_offline(True)
        problems=[]
        p.on('request',lambda req: problems.append(req.url[:30]) if req.url.startswith(('http:','https:')) else None)
        p.on('pageerror',lambda err:problems.append(str(err)))
        load_component(p)
        for small in [False,True]:
            w,h=(144,84) if small else (840,492)
            p.set_viewport_size(dict(width=w,height=h))
            seen=set()
            for key,finish,name in forms:
                svg=p.evaluate(EXPORT,[key,finish,small])
                assert f'id="hw-{key}-{finish}-' in svg,name
                # The browser expands element end tags when serializing inline SVG.
                # Bind the legacy xlink namespace on export for older viewers.
                svg=svg.replace(' href="',' xlink:href="')
                root=ET.fromstring(svg)
                assert not re.search(r'xlink:href="(?!#|data:)',svg),key
                png=p.screenshot(omit_background=True,animations='disabled')
                assert png[25]==6 and struct.unpack('>II',png[16:24])==(w,h),key
                assert png not in seen,('indistinguishable render',name,small)
                seen.add(png)
                if not small:(TARGET/'svg'/(name+'.svg')).write_text(svg,encoding='utf8')
                (TARGET/('small' if small else 'png')/(name+'.png')).write_bytes(png)
        b.close()
        assert not problems,problems[:4]
    print('Exported',len(items),'device forms as',len(forms),'standalone SVGs and',len(forms)*2,'transparent PNGs.')
if __name__=='__main__':export()
