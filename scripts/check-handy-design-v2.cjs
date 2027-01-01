// Run with playwright-core and a locally installed Chromium. No live sessions are used.
const assert = require('node:assert/strict');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright-core');

async function run() {
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.HANDY_CHROMIUM || undefined,
    args: ['--disable-background-networking', '--renderer-process-limit=1', '--disable-gpu']
  });
  try {
    const page = await browser.newPage({viewport: {width: 1320, height: 910}, offline: true});
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    page.on('request', req => {
      if (!/^(file|data|blob):/.test(req.url())) errors.push('Unexpected network activity');
    });
    page.setDefaultTimeout(4500);
    async function layout() {
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.ok(overflow <= 1, 'horizontal overflow ' + overflow);
    }
    const source = path.resolve('docs/collaboration/handy-design-v2.html');
    const sheets = await require('node:fs/promises').readFile(source,'utf8');
    const manifest = JSON.parse(sheets.split('id="sheets">')[1].split('</script>')[0]);
    const ids = Object.keys(manifest);
    const visited = new Set(['home']);
    for (const id of visited) for (const link of Object.keys(manifest[id].links)) {
      assert.ok(ids.includes(link), 'Unknown link ' + id + ' > ' + link);
      visited.add(link);
    }
    assert.equal(ids.length, 98);
    async function landing(file) {
      await page.goto(pathToFileURL(file).href);
      await page.waitForSelector('#v80 [data-state="idle"]');
      assert.equal(await page.isVisible('#app'),false);
      assert.equal(await page.locator('#routes80 a[aria-current]').getAttribute('href'),'#v80');
      await page.click('#v80 a[href="#home"]');
      await ready('home');
    }
    await landing(source);
    async function nextEdition(width, height) {
      await page.setViewportSize({width,height});
      await page.click('#review80');
      await page.waitForSelector('#v80 [data-state="idle"]');
      await layout();
      const states = page.locator('#v80 [data-state]');
      const labels = ['空闲','控制中','离线','不支持查询'];
      assert.deepEqual(await states.allTextContents(),labels);
      const refresh = page.getByRole('button',{name:'刷新已知设备状态'});
      await refresh.click();
      assert.ok(await page.locator('#scan80').isDisabled());
      assert.deepEqual(await states.allTextContents(),labels);
      await page.waitForSelector('#scan80:enabled');
      assert.equal(new Set(await states.evaluateAll(es=>es.map(e=>getComputedStyle(e).color))).size,4);
      await page.click('#v80-busy-device');
      assert.ok(await page.locator('#takeover80').isHidden());
      await page.click('#connect80');
      await page.waitForSelector('#takeover80');
      const reduced=await page.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches);
      const animation=await page.locator('#takeover80').evaluate(e=>getComputedStyle(e).animationName);
      assert.equal(animation,reduced?'none':'present80');
      assert.ok(await page.locator('#rows80 img').evaluateAll(imgs=>imgs.every(i=>i.complete&&i.naturalWidth>0)));
      const takeover=page.locator('#takeover80');
      assert.match(await takeover.innerText(),/书房平板.*工作电脑/);
      assert.deepEqual(await takeover.locator('button').allTextContents(),['返回','断开并连接']);
      await layout();
      if(width===820 || width===320)await shot('busy80-'+width);
      await page.keyboard.press('Escape');
      await page.waitForSelector('#takeover80',{state:'hidden'});
      await page.click('#connect80');
      await page.click('#take80');
      await page.waitForSelector('#live80');
      const handle=page.locator('#handle80'), rail=page.locator('#rail80');
      await handle.evaluate(el=>el.scrollIntoView({block:'center'}));
      await handle.scrollIntoViewIfNeeded();
      const start=await handle.boundingBox();
      const base=await page.locator('#desktop80').boundingBox();
      const dy=start.y+30>base.y+base.height/2?-70:70;
      await page.mouse.move(start.x+22,start.y+26);
      await page.mouse.down();
      await page.mouse.move(start.x+22,start.y+26+dy,{steps:4});
      await page.mouse.up();
      assert.equal(await rail.getAttribute('aria-hidden'),'true');
      const moved=await handle.boundingBox();
      assert.ok(Math.abs(moved.y-start.y-dy)<3,'drag distance at '+width+' is '+(moved.y-start.y)+' expected '+dy);
      await handle.click();
      await page.waitForSelector('#exit80');
      const duration=await rail.evaluate(e=>getComputedStyle(e).transitionDuration);
      assert.equal(duration,reduced?'0s':'0.2s, 0.2s, 0s');
      await page.click('#picture80');
      await page.click('#quality80 button:last-of-type');
      const geometry=await page.evaluate(()=>{
        const r=id=>document.getElementById(id).getBoundingClientRect();
        const panel=r('fly80'), anchor=r('rail80'), base=r('desktop80');
        return [Math.round(anchor.left-panel.right),Math.abs(anchor.top+anchor.bottom-base.top-base.bottom)<1,
          panel.left>=base.left && panel.top>=base.top && panel.bottom<=base.bottom, r('exit80').bottom<anchor.top];
      });
      assert.deepEqual(geometry,[8,true,true,true]);
      await page.click('#mouse80');
      await page.click('#pointer80 button:last-child');
      assert.equal(await page.innerText('#hoverLabel80'),'显示鼠标');
      if(width===390||width===820||width===1320)await shot('motion80-'+width);
      await page.click('#fold80');
      assert.equal(await page.getAttribute('#exit80','aria-hidden'),'true');
      assert.equal(await page.locator('#exit80').evaluate(e=>getComputedStyle(e).pointerEvents),'none');
      await page.waitForSelector('#rail80',{state:'hidden'});
      await page.click('#strength80');
      await page.click('#details80');
      assert.ok(await page.isVisible('#metrics80'));
      await page.click('#strength80');
      await handle.click();
      await page.click('#typing80');
      await page.waitForSelector('#inputTray80');
      await page.click('#minimize80');
      await layout();
      await page.click('#v80 a[href="#v80-end"]');
      await page.waitForSelector('#ended80');
      assert.match(await page.innerText('#ended80'),/连接中断[\s\S]*网络/);
      await layout();
      await page.click('#reconnect80');
      await page.waitForSelector('#live80');
      await page.click('#edit80');
      await page.waitForSelector('#finishes80 button');
      assert.equal(await page.getAttribute('#win80','aria-pressed'),'true');
      for (const [target,count] of [['mac',9],['win',6]]) {
        await page.click('#'+target+'80');
        assert.equal(await page.locator('#finishes80 button').count(),count);
        assert.match(await page.innerText('#keys80'),/配色演示/);
        assert.doesNotMatch(await page.innerText('#keys80'),/查看完整配列/);
        assert.deepEqual(await page.locator('#keys80 .tabs80 button').allTextContents(),['Windows','Mac']);
        const keys=page.locator('#caps80 button');
        assert.deepEqual(await keys.allTextContents(),target==='mac'?['⇧','A','C','V','']:['Shift','A','C','V','Enter']);
        assert.equal(await keys.nth(4).locator('svg path').count(),target==='mac'?1:0);
        const boxes=await keys.evaluateAll(buttons=>buttons.map(b=>{
          const {top,width,height}=b.getBoundingClientRect();return {top,width,height};
        }));
        assert.ok(boxes.every(b=>b.width>=44&&b.height>=52&&b.top===boxes[0].top),JSON.stringify(boxes));
        assert.equal(await keys.first().getAttribute('aria-pressed'),'false');
        await keys.first().click();
        assert.equal(await keys.first().getAttribute('aria-pressed'),'true');
        await keys.nth(2).click();
        assert.equal(await keys.first().getAttribute('aria-pressed'),'false');
        assert.equal(await page.getAttribute('#layout80','href'),target==='mac'?'#bookprefs':'#pcprefs');
        assert.equal(await page.locator('#finishes80 button').first().innerText(),target==='mac'?'银色':'黑白');
        assert.deepEqual(await page.locator('#finishes80 h3').allTextContents(),
                         target==='mac'?['MacBook Neo','MacBook Air','MacBook Pro']:['键盘配色']);
        assert.equal(await page.locator('#preview80').evaluate(e=>getComputedStyle(e).position),height>=480?'sticky':'static');
        if(width===390&&target==='mac'){
          for(const testHeight of [479,480]){
            await page.setViewportSize({width,height:testHeight});
            const y=await page.locator('#preview80').evaluate(e=>{
              window.scrollTo(0,e.getBoundingClientRect().top+scrollY+40);
              return e.getBoundingClientRect().top;
            });
            assert.ok(Math.abs(y-(testHeight===480?0:-40))<1,'preview position at '+testHeight+' was '+y);
          }
          await page.setViewportSize({width,height});
        }
        await page.locator('#finishes80 button').last().click();
        if (await page.getAttribute('#depth80','aria-pressed')!=='true') await page.click('#depth80');
        const travel=await page.locator('#caps80').evaluate(e=>getComputedStyle(e).getPropertyValue('--travel'));
        assert.equal(travel,reduced?'0px':target==='mac'?'1.5px':'3.5px');
        assert.equal(await page.locator('#finishes80 [aria-pressed="true"]').count(),1);
        await layout();
        if(width===390 || width===820)await shot('keys80-'+target+width);
      }
      const paint=await page.locator('#caps80 button').nth(1).evaluate(e=>getComputedStyle(e).backgroundColor);
      await page.click('#keys80 a[href="#v80-live"]');
      await page.waitForSelector('#keySample80 button');
      assert.equal(await page.locator('#keySample80 button').first().evaluate(e=>getComputedStyle(e).backgroundColor),paint);
      await page.click('#minimize80');
      await page.click('#live80 a[href="#v80"]');
      await page.click('#v80-idle-device');
      await page.click('#connect80');
      await page.click('#edit80');
      await page.waitForSelector('#mac80[aria-pressed="true"]');
      await page.click('#v80 a[href="#home"]');
      await page.waitForSelector('#app');
      await ready('home');
    }
    await nextEdition(1320,910);
    const routes=await page.evaluate(()=>[
       ...groups.map(group=>group[1]),...sets.flatMap(group=>Object.keys(group))]);
    for(const route of routes)assert.ok(ids.includes(route));
    for(const route of routes)visited.add(route);
    assert.equal(visited.size, ids.length);
    async function ready(id) {
      await page.waitForFunction(want => {
        const f=document.querySelector('#frame');
        const i=document.querySelector('#picture');
        return f.dataset.view===want && !f.hidden && !f.hasAttribute('aria-busy') &&
          i.complete && i.naturalWidth>0 && !f.querySelector('img').hidden;
      },id);
      await layout();
    }
    async function visit(id) {
      await page.evaluate(id => { location.hash=id }, id);
      await ready(id);
    }
    async function click(area, id) {
      await page.locator('#' + area + ' [data-to="' + id + '"]').click();
      await ready(id);
    }
    async function shot(label) {
      if (!process.env.HANDY_DESIGN_SHOTS) return;
      await page.screenshot({animations:'disabled',path:path.join(process.env.HANDY_DESIGN_SHOTS,'v2-' + label + '.png'),fullPage:true});
    }
    async function geometry() {
      const issues=await page.evaluate(()=>{
        const list=[];
        const nav=document.getElementById('nav');
        if(nav.scrollWidth>nav.clientWidth+1)list.push('navigation clipped '+innerWidth+' '+nav.scrollWidth+' / '+nav.clientWidth);
        const box=e=>e.getBoundingClientRect();
        const f=box(document.querySelector('#frame'));
        const stage=box(document.querySelector('#stage'));
        const img=document.querySelector('#picture');
        const tolerance=2;
        if(f.width<1 || f.height<1 || f.x<stage.x-tolerance || f.y<stage.y-tolerance ||
           f.right>stage.right+tolerance || f.bottom>stage.bottom+tolerance) list.push('image outside stage');
        if(Math.abs(f.width-f.height*img.naturalWidth/img.naturalHeight)>tolerance)list.push('deformed');
        const buttons=[...document.querySelectorAll('#regions button')];
        const destinations=new Set([...document.querySelectorAll('#flow button')].map(b=>b.dataset.to));
        for(const b of buttons) {
          const r=box(b);
          if(!b.title || !destinations.has(b.dataset.to))list.push('unlabelled region '+b.dataset.to);
          if(r.width<1 || r.height<1 || r.x<f.x-tolerance || r.y<f.y-tolerance ||
              r.right>f.right+tolerance || r.bottom>f.bottom+tolerance)list.push('out of bounds '+b.title);
          for(const other of buttons) {
            if(other===b)continue;
            const v=box(other);
            if(Math.min(v.right,r.right)-Math.max(v.x,r.x)>.6 &&
                Math.min(v.bottom,r.bottom)-Math.max(v.y,r.y)>.6)list.push('overlapping '+b.title+other.title);
          }
        }
        return list;
      });
      assert.deepEqual(issues,[],page.url().split('#').at(-1)+' '+issues);
    }
    await shot('wide');
    await page.click('#spots');
    await shot('hits');
    await click('regions','loading');
    await click('flow','screen');
    await click('regions','signal');
    await click('regions','diag');
    await click('regions','screen');
    await click('regions','rail');
    await shot('rail');
    await click('regions','video');
    await click('regions','resolution');
    await click('regions','rail');
    await page.click('#spots');
    await click('regions','padbar');
    await shot('bar');
    // M16 opens the M17 board for the same device and orientation. The
    // simulated paste controls must not read from or write to any clipboard.
    for(const [bar,dock] of [['padbar','keyboard'],['tallbar','tallkeys'],['phonebar','phonekeys'],['sidebar','sidekeys']]){
      await visit(bar);
      await click('regions',dock);
      await click('regions',bar);
    }
    for(const [id,w,h,tool,extension] of [
      ['keyboard',1180,820],['locked',1180,820],['tallkeys',820,1180],['padpaste',1180,820],
      ['mini15',320,568],['mini16',320,568],['nopaste',320,568],['phonekeys',390,844],
      ['sidekeys',667,320],['macdock',1180,820,'bookprefs','extraglobal']
    ]){
      await visit(id);
      assert.deepEqual(await page.locator('#picture').evaluate(i=>[i.naturalWidth,i.naturalHeight]),[w,h],id);
      assert.equal(await page.locator('#regions button').count(),4);
      await click('regions',tool||'pcprefs');
      await visit(id);
      await click('regions',extension||'extra86');
    }
    await visit('keyboard');
    await click('variants','padpaste');
    await click('flow','mini16');
    await click('variants','mini15');
    await click('variants','nopaste');
    await visit('padbar');
    await click('regions','edits');
    await click('regions','chord');
    await click('regions','edits');
    await click('flow','settings');
    await click('regions','pcprefs');
    await click('regions','pc104');
    assert.equal(await page.locator('#regions button').count(),0);
    await click('variants','pc72');
    await click('regions','extra72');
    await click('regions','pc72');
    await click('flow','pcprefs');
    await click('regions','bookprefs');
    await click('flow','jp');
    await click('regions','extraglobal');
    await click('regions','jp');
    await shot('jp');
    await click('nav','mac');
    await click('regions','approve');
    await click('regions','guest');
    await click('regions','approve');
    await page.click('#browse');
    assert.equal(await page.locator('#sections button').count(),ids.length);
    await page.fill('#filter','快捷键设置');
    await click('sections','edits');
    await click('regions','presetspc');
    await click('variants','presetsmac');
    await click('regions','starter');
    await click('regions','presetsmac');
    await click('regions','edits');
    for(const id of ['editswide','editsphone','editsside']){
      await click('variants',id);
      await click('regions','chord');
      await click('regions','edits');
    }
    await page.click('#browse');
    await page.fill('#filter','unlisted');
    assert.equal(await page.locator('#sections button').count(),0);
    await page.keyboard.press('Escape');
    await page.keyboard.press('ArrowRight');
    await ready('chord');
    await page.keyboard.press('ArrowLeft');
    await ready('edits');
    await visit('home');
    await page.click('#zoom');
    await page.click('#pixels');
    assert.equal(await page.locator('#large').evaluate(i=>i.clientWidth===i.naturalWidth),true);
    await page.keyboard.press('Escape');
    assert.ok(await page.locator('#zoomLayer').isHidden());
    let total=0;
    for(const [width,height] of [[1320,910],[820,1060],[667,320],[390,844],[320,568]]){
      await nextEdition(width,height);
      for(const prefix of ['pad','tall','phone','side']){
        await visit(prefix+'bar');
        const box=await page.locator('#picture').boundingBox();
        await click('regions',prefix+'fold');
        const folded=await page.locator('#picture').boundingBox();
        assert.deepEqual(folded,box,'fold shifted '+prefix+' at '+width);
        await click('regions',prefix+'bar');
      }
      await visit('home');
      if(width===390 || width===820 || width===320)await shot('home-'+width);
      const checks=width===1320||width===320 ? ids : ['phone','screen','small','edits','pc86','mac'];
      for(const id of checks){
        await visit(id);
        await geometry();
        if(width===1320)total += await page.locator('#regions button').count();
        if(width===390 && id==='small')await shot('phone');
      }
    }
    await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
    await nextEdition(980,680);
    await page.setViewportSize({width:1050,height:765});
    await visit('pc86');
    await shot('night');
    await page.click('#browse');await shot('search');await page.click('#exitAll');
    await visit('home');
    assert.equal(total,256);
    await visit('screen');
    await click('regions','picker');
    await click('variants','pickerpair');
    assert.deepEqual(await page.locator('#picture').evaluate(i=>[i.naturalWidth,i.naturalHeight]), [318,240]);
    await click('variants','pickersmall');
    await click('regions','tabphone');
    for(const [id,w,h] of [['tabphone',390,844],['tabside',844,390],['tabtall',820,1180],['tabpad',1180,820]]) {
      for(const tone of ['', 'dark']) {
        if(id+tone!=='tabphone')await click('variants',id+tone);
        const size=await page.locator('#picture').evaluate(i=>[i.naturalWidth,i.naturalHeight]);
        assert.deepEqual(size,[w,h],id+tone+' home tab size');
      }
    }
    await click('flow','parkfailure');
    await click('regions','tabphonedark');
    await click('flow','picker');
    await click('regions','tabpaddark');
    await visit('compactphone');
    await click('regions','compactstats');
    await click('regions','compactphone');
    await click('regions','zoomphone');
    await visit('video');
    await click('flow','zoomphone');
    for(const [id,w,h] of [['zoomphone',390,844],['zoomside',844,390],['zoomtall',820,1180],['zoompad',1180,820]]) {
      if(id!=='zoomphone')await click('variants',id);
      await geometry();
      const size=await page.locator('#picture').evaluate(i=>[i.naturalWidth,i.naturalHeight]);
      assert.deepEqual(size,[w,h],id+' sample size');
    }
    await click('flow','video');
    await page.evaluate(()=>{location.hash='unknown-slug'});
    await ready('home');
    process.stdout.write(ids.length + ' offline references checked, ' + total + ' labelled regions, four toolbar pairs at five viewports\n');
    if(process.argv[2]){
      await landing(path.resolve(process.argv[2]));
      await nextEdition(810,1080);
      for(const id of ids){
        await visit(id);
        assert.ok(await page.locator('#picture').evaluate(i=>i.src.startsWith('data:image/png;base64,')));
      }
      await visit('mac');
      await click('regions','approve');await click('regions','guest');await click('regions','approve');
      process.stdout.write('Self-contained bundle: every image resolved without external files\n');
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
run().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
