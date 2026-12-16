"""Capture app surfaces only, without the review toolbar. Uses an offline browser."""
from snap import ROOT, DIMS, chrome
from playwright.sync_api import sync_playwright
import os, sys, json
from pathlib import Path
TARGET=Path(os.environ.get('FRAME_DIR',str(ROOT/'previews'/'screens')))
def home_frames():
    for plat,(w,h) in DIMS.items():
        for layout in (['landscape'] if plat in ('win','mac') else ['landscape','portrait']):
            for theme in ['dark','light']:
                tag=f'{plat}-{layout}-{theme}'
                yield (tag,plat,theme,layout,'devices',[])
scopes={'android-access-'+kind:kind for kind in ['none','read','folder','write']}
examples={
 'windows-look':{},
 'windows-server':{'model':'server'},
 'windows-android':{'peer':'android'},
 'windows-fold':{'peer':'fold'},
 'mac-iphone':{'peer':'iphone'},
 'mac-ipad':{'peer':'ipad'},
 'mac-look':{},
 'mac-imac':{'model':'imac'},
 'ios-neo':{'model':'neo'},
 'ipad-studio':{'model':'macstudio'}
}
special=[
 ('windows-look','win','light','landscape','share',['editLook:local']),
 ('windows-server','win','dark','landscape','devices',[]),
 ('windows-android','win','light','landscape','access',[]),
 ('windows-fold','win','dark','landscape','access',[]),
 ('mac-iphone','mac','light','landscape','access',[]),
 ('mac-ipad','mac','dark','landscape','access',[]),
 ('mac-look','mac','dark','landscape','share',['editLook:local','setLook:neo']),
 ('mac-imac','mac','light','landscape','share',[]),
 ('ios-neo','ios','light','portrait','devices',[]),
 ('ipad-studio','ipad','dark','landscape','devices',[]),
 *((name,'android','light','portrait','files',[]) for name in scopes),
 ('windows-sharing','win','dark','landscape','share',[]),
 ('windows-qr','win','dark','landscape','share',['open:showQR']),
 ('windows-approval','win','light','landscape','approval',['approval:control','switch:grantFiles']),
 ('windows-permissions','win','light','landscape','access',['approval:control','switch:grantFiles','approve','go:access']),
 ('windows-files','win','dark','landscape','files',['pick:2','pick:3']),
 ('windows-dual','win','dark','landscape','session',['another']),
 ('mac-files','mac','light','landscape','files',['pick:2','pick:3']),
 ('mac-shortcuts','mac','light','landscape','combos',[]),
 ('mac-session','mac','light','landscape','session',[]),
 ('android-view','android','dark','landscape','session',[]),
 ('android-mouse','android','dark','portrait','mouse',[]),
 ('android-keyboard','android','dark','portrait','session',['open:keyboard']),
 ('android-keys','android','light','landscape','shortcuts',[]),
 ('android-files','android','dark','landscape','files',['pick:2','pick:3']),
 ('ios-touch','ios','dark','portrait','session',[]),
 ('ios-hand','ios','light','portrait','mouse',['mouseMode:point','modeRef:pad','calibrateStep','calibrateStep','calibrateStep']),
 ('ios-landscape','ios','light','landscape','session',[]),
 ('ios-draft','ios','light','portrait','session',['open:batch','DRAFT']),
 ('ios-files','ios','light','portrait','files',['pick:2','pick:3']),
 ('harmony-calibration','harmony','light','portrait','calibrate',['modeRef:pad','calibrateStep']),
 ('harmony-input','harmony','light','portrait','input',[]),
 ('harmony-display','harmony','dark','landscape','view',[]),
 ('harmony-voice','harmony','dark','portrait','voice',[]),
 ('harmony-control','harmony','dark','portrait','session',[]),
 ('ipad-display','ipad','dark','landscape','view',['hideTools']),
 ('ipad-session','ipad','light','landscape','session',['open:picture','res:match','dismiss']),
 ('ipad-portrait','ipad','light','portrait','session',[]),
 ('matepad-files','matepad','light','landscape','files',['pick:2','pick:3']),
 ('matepad-mouse','matepad','dark','portrait','mouse',[]),
 ('matepad-shortcuts','matepad','dark','portrait','combos',[]),
 ('droidpad-tools','droidpad','dark','landscape','shortcuts',[]),
 ('droidpad-files','droidpad','dark','portrait','files',['pick:2','pick:3']),
 ('droidpad-preferences','droidpad','light','landscape','settings',[]),
]
def render(args):
    TARGET.mkdir(exist_ok=True,parents=True)
    frames=[*home_frames(),*special]
    rows=[]; errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True,executable_path=chrome,args=['--disable-lcd-text'])
        ctx=b.new_context(reduced_motion='reduce',device_scale_factor=float(os.getenv('HANDY_DPR','1.5')))
        ctx.set_offline(True)
        p=ctx.new_page()
        p.set_default_timeout(4500)
        p.on('pageerror',lambda ex:errors.append([tag,str(ex)]))
        p.on('console',lambda msg: errors.append([tag,msg.text[:160]]) if msg.type in ['error','warning'] else None)
        for tag,plat,theme,orient,page,actions in frames:
            w,h=sorted(DIMS[plat],reverse=orient=='landscape')
            rows.append(dict(name=tag,platform=plat,theme=theme,orientation=orient,scene=page,width=w,height=h))
            if tag in scopes:rows[-1]['scope']=scopes[tag]
            if tag in examples:rows[-1].update(examples[tag],example=True)
            if args and tag not in args:continue
            print(tag,flush=True)
            if tag=='windows-permissions': page='approval'  # follow the request shown alongside it
            p.set_viewport_size({'width':w,'height':h})
            p.goto('about:blank')
            extra='&scope='+scopes[tag] if tag in scopes else ''
            extra+=''.join('&'+k+'='+v for k,v in examples.get(tag,{}).items())
            p.goto((ROOT/'index.html').as_uri()+f'#platform={plat}&theme={theme}&layout={orient}&scene={page}&raw=1'+extra)
            p.evaluate('document.fonts.ready')
            for action in actions:
                if action=='DRAFT':
                    p.locator('#draftArea').fill('本周进展\n\n完成了桌面端和移动端的交互评审。\n下一步请整理测试记录，并标注需要复查的场景。')
                else:
                    p.locator(f'[data-act="{action}"]').last.click()
            if 'calibrateStep' in actions or 'approve' in actions:p.wait_for_timeout(2630)
            p.mouse.move(1,1)
            p.wait_for_timeout(190)
            assert p.locator('#device').is_visible()
            assert len(p.locator('#app').inner_text())>0 or 'display' in tag
            assert p.locator('#device').bounding_box()['width']>=w-1
            p.screenshot(path=TARGET/(tag+'.png'),animations='disabled')
        b.close()
    if errors:raise AssertionError(errors[:5])
    (TARGET/'frames.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verified',len(args) or len(frames),'artboards')
if __name__=='__main__':render(sys.argv[1:])
