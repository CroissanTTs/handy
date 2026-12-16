"""Appearance, discovery hints, local overrides and controller permissions (mock data)."""
from snap import ROOT,chrome
from pathlib import Path
import json,os,sys
from layout import CHECK
from playwright.sync_api import sync_playwright
from export_devices import load_component
db=json.loads((ROOT/'devices.json').read_text(encoding='utf8'))
records=db['models']

def verify(p):
    load_component(p)
    # Do not use display names, subnets or unknown platform hints as model evidence.
    cases=[
        ({'os':'Windows 11','name':'MacBook Neo'},'pc'),
        ({'os':'Windows 11','chassis':[10,9]},'laptop'),
        ({'os':'Windows Server','chassis':[3,23]},'pc'),
        ({'os':'Windows','chassis':['23']},'pc'),
        ({'os':'macOS','name':'Mac mini','modelID':'Mac123,77'},'mac'),
        ({'os':'macOS','name':'iMac','modelID':'Macmini9,1'},'mini'),
        ({'os':'macOS','modelID':'Mac17,5'},'neo'),
        ({'os':'macOS','modelID':'MacBookAir10,1'},'air'),
        ({'os':'macOS','modelID':'iMacPro1,1'},'imacpro'),
        ({'os':'macOS','modelID':'MacBookPro18,4'},'pro'),
        ({'os':'macOS','modelID':'iMac21,1'},'imac'),
        ({'os':'macOS','modelID':'MacPro7,1'},'macpro'),
        ({'os':'macOS','kind':'neo','appearance':'server'},'neo'),
        ({'os':'macOS','appearance':'__proto__'},'mac'),
        ({'os':'macOS','modelID':'Mac16,10','appearance':'macstudio'},'macstudio'),
        ({'os':'Windows','chassis':[13],'appearance':'laptop'},'laptop'),
        ({'os':'Windows','modelID':'Mac17,5'},'pc'),
        ({'os':'macOS'},'mac'),({'name':'MacBook Pro'},'unknown'),({},'unknown')
    ]
    for key,entry in records.items():
        for code in entry.get('modelIDs',[]):cases.append((dict(os='macOS',modelID=code),key))
        for chassis in entry.get('chassis',[]):cases.append((dict(os='Windows',chassis=chassis),key))
    actual=p.evaluate('cases=>cases.map(([d])=>profile.look(d).key)',cases)
    for (_,key),v in zip(cases,actual):assert v==key,(v,key)
    print('Matched',len(cases),'structured hardware and fallback cases.')
    p.goto('about:blank')

def run():
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chrome,headless=True)
        p=b.new_page(viewport={'width':1420,'height':900},reduced_motion='reduce')
        p.set_default_timeout(3500);p.context.set_offline(True)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('console',lambda m:errors.append(m.text[:120]) if m.type in ('error','warning') else None)
        p.on('request',lambda r:errors.append('external request') if r.url.startswith(('http:','https:')) else None)
        def load(query):
            p.goto('about:blank')
            p.goto(Path(os.environ.get('HANDY_PROTOTYPE',str(ROOT/'index.html'))).as_uri()+'#'+query)
            p.evaluate('document.fonts.ready')
        def selector(id):return p.locator(f'[data-act="{id}"]:not(.veilOutside):not([inert] *)').last
        def click(id):selector(id).click()
        def has(selector,key,finish=None):
            illustration=p.locator(selector+' .hardware').first
            assert illustration.get_attribute('data-machine')==key,(selector,key)
            if finish:assert illustration.get_attribute('data-finish')==finish,(selector,key,finish)
        def check():
            flags=p.evaluate(CHECK)
            if flags:errors.append([p.url.split('#')[-1],flags[:2]])
        verify(p)
        load('platform=win&scene=models')
        assert p.locator('.modelTile').count()==len(records)
        for key,record in records.items():
            click('viewModel:'+key)
            has('.singleLook',key)
            check()
            assert selector('tryModel').count()==(record['group'] not in ('phone','tablet'))
            for f in record['finishes']:
                if len(record['finishes'])>1:click('sampleColor:'+f)
                has('.singleLook',key,f)
            click('dismiss')
        print('Verified all',len(records),'forms and',sum(len(r['finishes']) for r in records.values()),'finishes.',flush=True)
        click('catalogGroup:mac')
        assert p.locator('.modelTile').count()==10
        click('viewModel:neo');click('sampleColor:indigo');click('tryModel')
        has('.deviceArt','neo','indigo');has('.pcRow.current','neo','indigo')
        click('open:catalog');click('viewModel:server');click('tryModel')
        has('.deviceArt','server');assert p.locator('.pcRow').count()==5
        click('select:0');has('.deviceArt','tower')
        click('editLook:host');click('setLook:convertible');click('dismiss')
        has('.deviceArt','tower')
        click('actions:0');click('editLook:host');click('setLook:laptop');click('caseColor:silver');click('saveLook')
        has('.pcRow.current','laptop','silver')
        click('select:1');has('.deviceArt','pro')
        click('actions:1');click('open:rename')
        p.locator('[data-field=renameValue]').fill('Mac mini')
        click('rename');has('.deviceArt','pro')
        click('select:0');has('.deviceArt','laptop','silver')
        click('editLook:host');click('setLook:auto');click('saveLook');has('.deviceArt','tower')
        click('go:share');has('.deviceArt','laptop');assert not p.locator('.qr').count()
        click('editLook:local');click('setLook:server');click('saveLook');has('.deviceArt','server')
        click('go:devices');has('.deviceArt','tower');click('go:share')
        p.locator('[data-preview=platform]').select_option('mac')
        has('.deviceArt','mac')
        click('editLook:local');click('setLook:imac');click('caseColor:blue');click('saveLook')
        has('.deviceArt','imac','blue')
        p.locator('[data-preview=platform]').select_option('win')
        has('.deviceArt','server')
        click('go:access')
        expected=[('android','android'),('iphone','ios'),('fold','droidpad'),('ipad','ipad'),('pro','mac')]
        for i,(key,platform) in enumerate(expected):
            click('peer:'+str(i));has('.peerTitle',key);has('.peerList .active',key);check()
            click('reviewAccess')
            assert p.locator('#device').get_attribute('data-platform')==platform
            if key=='fold':
                click('pick:0');check();click('changeFold')
                assert p.locator('#device').get_attribute('data-platform')=='android'
                assert '传输目录' in p.locator('.crumbs').inner_text()
                assert selector('updir').is_disabled() and selector('download').is_enabled()
                check();click('changeFold');check()
            click('returnToPermissions');has('.peerTitle',key)
        click('peer:2');before=p.locator('.peerDetail [role=switch]').evaluate_all('arr=>arr.map(x=>x.ariaChecked)')
        click('editLook:peer');click('caseColor:cream');click('saveLook')
        has('.peerTitle','fold','cream');has('.peerList .active','fold','cream')
        assert before==p.locator('.peerDetail [role=switch]').evaluate_all('arr=>arr.map(x=>x.ariaChecked)')
        click('peer:0');has('.peerTitle','android','steel')
        for query in ['platform=ios&layout=portrait','platform=android&layout=landscape','platform=ipad&layout=portrait','platform=win&w=1024&h=660','platform=ios&layout=landscape&w=640&h=320','platform=android&w=320&h=640&layout=portrait']:
            load('raw=1&'+query)
            click('select:1');click('editLook:host');click('setLook:imac');check()
            click('caseColor:mint');click('setLook:neo');click('saveLook');has('.deviceArt','neo')
            click('editLook:host');click('setLook:auto');click('saveLook');has('.deviceArt','pro')
        assert not errors,errors[:4]
        print('Local, remote and per-device appearance changes, permission isolation and small screens passed.')
        b.close()
if __name__=='__main__':run()
