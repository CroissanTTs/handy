"""Simulated actions only. Never contacts a network or an installed Handy application."""
from snap import ROOT,chrome
from playwright.sync_api import sync_playwright
import sys,os
def run(pw):
    b=pw.chromium.launch(executable_path=chrome,headless=True)
    ctx=b.new_context(viewport={'width':1440,'height':900},reduced_motion='reduce')
    ctx.set_offline(True)
    p=ctx.new_page()
    p.set_default_timeout(3800)
    errors=[];total=0
    p.on('pageerror',lambda ex:errors.append(str(ex)))
    p.on('console',lambda msg: errors.append(msg.text[:180]) if msg.type in ('error','warning') else None)
    p.on('request',lambda r: errors.append('network request') if r.url.startswith(('http:','https:')) else None)
    def load(query='platform=win'):
        p.goto('about:blank');p.goto((ROOT/'index.html').as_uri()+'#'+query)
        p.evaluate('document.fonts.ready')
    def cmd(code):return p.locator(f'[data-act="{code}"]').last
    def click(code):
        nonlocal total
        try:cmd(code).click()
        except Exception:
            print('click failed',code,'at',p.url.split('#')[-1]);raise
        total+=1
    def select(kind,value):p.locator(f'select[data-preview="{kind}"]').select_option(value)
    def field(key):return p.locator(f'[data-field="{key}"]')
    def seen(query):p.locator(query).first.wait_for(state='visible')
    def no(query):assert not p.locator(query).count(),query
    def form(name):seen(f'[data-form="{name}"]')
    def scene(name):seen('#device[data-scene="'+name+'"]')
    def qr():
        click('go:share');no('.qr');click('open:showQR');seen('.qr');click('dismiss');no('.qr')
        click('open:showQR');p.keyboard.press('Escape');no('.qr')
        click('open:showQR');select('scene','devices');no('.qr')
        click('go:share');no('.qr')
        click('open:approve');form('approve')
        assert cmd('switch:grantFiles').get_attribute('aria-checked')=='false'
        click('approval:control');click('switch:grantFiles');click('approve')
        click('go:access')
        assert '设计用平板' in p.locator('.peerTitle').inner_text()
        assert cmd('permit:control').get_attribute('aria-checked')=='false'  # one session only
        assert cmd('filesToggle').get_attribute('aria-checked')=='true'
        click('reviewAccess');scene('files')
        assert '设计用平板' in p.locator('.reviewName').inner_text()
        assert '书房电脑' in cmd('open:dest').inner_text()
        assert cmd('upload').is_enabled()
        click('returnToPermissions');scene('access')
        click('open:filePermit');click('permission:read')
        click('reviewAccess')
        assert cmd('upload').is_disabled()
        click('pick:2');click('download');form('download');click('dismiss')
        click('returnToPermissions')
        click('filesToggle');assert '只读' in cmd('open:filePermit').inner_text()
        click('reviewAccess');seen('.scopeOff');no('.fileList');no('[data-act="upload"]')
        click('refreshFiles');p.keyboard.press('Escape');scene('access')
        click('filesToggle');assert '只读' in cmd('open:filePermit').inner_text()
        click('go:share');click('receive');click('stopReceive');no('[data-act="open:showQR"]')
        click('receive');no('.qr')
        click('open:approve');no('[data-act="switch:grantFiles"]')
        assert '已记住 · 只读' in p.locator('.sheet').inner_text()
        click('approve');click('go:access')
        assert '只读' in cmd('open:filePermit').inner_text()
        click('open:filePermit');click('permission:folder');click('reviewAccess')
        assert '传输目录' in p.locator('.crumbs').inner_text()
        assert cmd('updir').is_disabled()
        no('[data-act="dir:root"]')
        click('upload');assert '传输目录' in p.locator('.sheet').inner_text()
        click('doUpload');seen('.taskList');click('returnToPermissions')
        click('peer:0');assert '全部文件' in cmd('open:filePermit').inner_text()
        click('peer:5');click('open:revoke');click('revoke')
        assert '设计用平板' not in p.locator('.peerList').inner_text()
        click('go:share');click('receive');click('stopReceive');click('receive')
        click('open:approve');assert cmd('switch:grantFiles').get_attribute('aria-checked')=='false'
        click('switch:grantFiles');click('open:initialScope');click('initialScope:read')
        form('approve');assert '只读' in cmd('open:initialScope').inner_text()
        click('approve');click('go:access')
        assert '只读' in cmd('open:filePermit').inner_text()
        click('reviewAccess');assert cmd('upload').is_disabled();click('returnToPermissions')
        click('open:revoke');click('revoke')
        click('go:share');click('receive');click('stopReceive');click('receive')
        click('open:approve');click('approve');click('go:access')
        assert '仅本次' in p.locator('.peerList').inner_text()
        assert cmd('filesToggle').get_attribute('aria-checked')=='false'
        click('go:share');click('dropTablet');click('go:access')
        assert '设计用平板' not in p.locator('.peerList').inner_text()
        click('go:share');click('receive');click('stopReceive');click('receive')
        click('open:approve');click('approve');click('go:access')
        click('open:filePermit');click('permission:read')
        assert cmd('filesToggle').get_attribute('aria-checked')=='false'
        click('filesToggle');click('go:share');click('dropTablet');click('go:access')
        assert '设计用平板' in p.locator('.peerTitle').inner_text()
        assert '只读' in cmd('open:filePermit').inner_text()
        click('open:revoke');click('revoke')
        click('go:share');click('receive');click('stopReceive');click('receive')
        click('open:approve');click('decline');click('go:devices')
    def file_flow():
        click('start:files');form('connecting');scene('files')
        click('pick:2');click('pick:3');click('download')
        click('downloadPlace:docs');click('doDownload');seen('.taskList')
        click('stopJob:0');click('retryJob:0');click('fileTab:remote')
        click('updir');click('updir');assert cmd('upload').is_disabled()
        click('dir:data');click('dir:archive');click('upload');click('uploadChoice:1');click('doUpload')
        p.wait_for_timeout(3000)
        assert '讨论记录' in p.locator('.taskList').inner_text()
        click('fileTab:remote');assert '讨论记录' in p.locator('.fileList').inner_text()
        click('go:devices')
    def hand():
        click('open:add');no('.qr');click('addMode:scan');seen('.qr')
        click('newPeer');form('pairing');click('refused');form('add')
        click('addMode:manual');field('typed').fill('127');click('manualAdd')
        assert p.locator('.fieldErr').inner_text()
        field('typed').fill('192.0.2.44');click('manualAdd');click('paired');scene('devices')
        assert '新电脑' in p.locator('.deviceSummary h2').inner_text()
        click('select:0');click('start:mouse');form('connecting');scene('mouse')
        click('mouseMode:point');click('modeRef:pad');click('calibrateStep');click('calibrateStep');click('calibrateStep')
        assert '平板画面' in p.locator('.modeState').inner_text()
        click('pause');click('pause');click('open:sensitivity');click('cursor:normal');click('dismiss')
        click('end');click('leave');scene('devices')
    def session():
        click('start:desktop');form('connecting');no('.screenPlane');scene('session')
        click('open:keys');click('keys:single');click('fnkey:Ctrl');click('fnkey:F1');click('closeOverlay')
        click('open:input');click('open:keyboard');field('live').fill('中文 Hello')
        assert '中文 Hello' in p.locator('.demoOutput').first.inner_text()
        click('open:batch');field('draft').fill('示例草稿');click('voice')
        click('record');p.wait_for_timeout(900);click('record');click('sendVoice')
        assert len(field('draft').input_value())>4
        click('switch:focusTarget');click('sendDraft');no('.sheet')
        click('open:more');click('sync');click('agreeSync');click('closeOverlay')
        click('open:stats');form('stats');click('closeOverlay')
        click('hideTools');seen('.toolHandle');click('showTools')
        click('open:more');click('interrupt');click('reconnect');form('connecting');p.wait_for_timeout(1050)
        no('.sheet');scene('session');click('end');click('leave')
        click('open:mode');click('start:view');scene('session');seen('.viewOnly')
        no('.inputFab');no('[data-act="open:input"]');no('[data-act="open:keys"]')
        click('end');click('leave')
    try:
        load();qr()
        click('theme');assert p.locator('body').get_attribute('data-theme')=='light'
        click('select:1');assert 'MacBook' in p.locator('.deviceSummary h2').inner_text()
        click('select:0');file_flow()
        click('go:combos');click('newCombo');field('comboName').fill('截图预览');field('comboSteps').fill('Ctrl + A\nCtrl + S')
        click('saveCombo');click('tryCombo');form('testCombo');click('dismiss')
        select('scene','session');click('another');assert p.locator('.screenPlane').count()==2
        click('activate:1');click('another');assert 'MacBook' in p.locator('.linkName').inner_text()
        select('scene','devices')
        print('Desktop flows passed',total,flush=True)
        click('previewType:phone');select('platform','android')
        hand();session()
        print('Android flows passed',total,flush=True)
        click('previewType:tablet');select('platform','matepad');click('rotate')
        select('scene','voice');click('record');p.wait_for_timeout(2600);click('sendVoice');no('.sheet')
        click('fromSession');scene('files');click('backSession');scene('session')
        click('previewType:desktop');select('platform','mac');select('scene','share');no('.qr')
        click('open:showQR');click('closeOverlay');no('.qr')
        click('open:showQR');select('platform','win');no('.qr')
        select('platform','mac');click('go:access');click('peer:3');click('reviewAccess')
        assert '我的 Mac' in cmd('open:dest').inner_text()
        assert '文稿' in p.locator('.crumbs').inner_text()
        assert cmd('upload').is_disabled()
        click('returnToPermissions')
        select('scene','settings');click('pickTheme:dark')
        assert p.locator('body').get_attribute('data-theme')=='dark'
        assert not errors,errors[:4]
        print('PASS',total,'actions, no runtime errors or network requests')
    except Exception:
        print('errors',errors[:4],'URL',p.url.split('#')[-1])
        if 'SNAP_DIR' in os.environ:p.screenshot(path=os.path.join(os.environ['SNAP_DIR'],'debug.png'))
        raise
    finally:
        b.close()
if __name__=='__main__':
    with sync_playwright() as pw:run(pw)
