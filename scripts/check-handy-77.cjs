// Run from the repository root with playwright-core and HANDY_CHROMIUM set.
// Uses one offline context and one page. No Handy session or user profiles.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright-core');

async function check(){
  const base = 'docs/collaboration/handy-77';
  const contract = JSON.parse(fs.readFileSync(base+'/session-ui.json','utf8'));
  const src = fs.readFileSync(base+'.html','utf8');
  const svg = fs.readFileSync(base+'/controls.svg','utf8');
  assert(src.includes(svg.slice(svg.indexOf('<symbol'),svg.lastIndexOf('</symbol>')+9)));
  const browser=await chromium.launch({ headless:true,executablePath:process.env.HANDY_CHROMIUM,
    args:['--disable-background-networking','--renderer-process-limit=1','--disable-gpu'] });
  try {
    const context=await browser.newContext({ viewport:{width:1320,height:900}, offline:true, reducedMotion:'reduce' });
    const page=await context.newPage();
    page.setDefaultTimeout(2450);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
    page.on('request',req=>{if(!/^(file|data):/.test(req.url()))errors.push('External request')});
    const shot=async name=>{
      if(process.env.HANDY_DESIGN_SHOTS)await page.screenshot({path:path.join(process.env.HANDY_DESIGN_SHOTS,name+'.png'),fullPage:true});
    };
    const url=pathToFileURL(path.resolve(process.argv[2]||base+'.html')).href;
    await page.goto(url);
    const click=selector=>page.locator(selector).click();
    const area=selector=>page.locator(selector).boundingBox();
    const el=(id,k)=>'#'+id+' [data-cmd="'+k+'"]';
    const cmd=(id,k)=>click(el(id,k));
    const tab=async id=>{
      await click('nav a[href="#'+id+'"]');
      await page.locator('#'+id).waitFor({state:'visible'});
    };
    const fits=async ()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    assert.deepEqual(await page.evaluate(()=>config),contract);
    for(const {rttMicros,ageMs,bars} of contract.signal.tests){
      assert.equal(await page.evaluate(([t,a])=>barsFor(t,a),[rttMicros,ageMs]),bars);
    }
    assert.deepEqual(await page.evaluate(()=>[barsFor(18,0,false),barsFor(NaN),barsFor(5,Infinity)]),[0,0,0]);
    await fits();await shot('ui77');
    const variants=[[18,4,'rgb(120, 232, 189)'],[45,3,'rgb(120, 232, 189)'],[86,2,'rgb(255, 180, 95)'],[167,1,'rgb(255, 140, 130)'],[0,0,null]];
    for(const theme of [true,false]){
      await page.locator('#light').setChecked(theme);
      for (const [ms,count,color] of variants){
        await click('[data-us="'+ms*1000+'"]');
        for (const id of ['pad','phone']){
          const bars=page.locator('#'+id+' .signal i');
          assert.equal(await bars.count(),4);
          assert.equal(await page.locator('#'+id+' .signal').getAttribute('data-bars'),String(count));
          assert.match(await page.locator(el(id,'signal')).getAttribute('aria-label'),count?new RegExp(count+' 格'): /暂无/);
          const details=await bars.evaluateAll(es=>es.map(e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).opacity,e.offsetHeight]));
          details.forEach(([rgb,alpha,h],i)=>{
            assert.equal(rgb,i<count?color:'rgb(255, 255, 255)');
            assert.equal(alpha,i<count?'1':count?'0.24':'0.49');
            assert.equal(h,contract.signal.barHeights[i]);
          });
        }
      }
    }
    await click('#reset');
    for(const id of ['phone','pad']){
      const root='#'+id;
      const capsule=await area(root+' .capsule');
      assert.equal(capsule.width,104);assert.equal(capsule.height,48);
      assert.equal((await area(el(id,'signal'))).width,48);
      assert.equal((await area(el(id,'session'))).width,56);
      assert.deepEqual(await page.locator(root+' .footbar>button').evaluateAll(es=>es.map(e=>e.dataset.cmd)),['fold',...contract.dock.buttons]);
      assert.equal(await page.locator(root+' .footbar>button svg').count(),7);
      assert(await page.locator(root+' .footbar>button').evaluateAll(es=>es.every(e=>e.innerText===''&&e.ariaLabel&&e.offsetWidth>=44&&e.offsetHeight>=44)));
      await cmd(id,'signal');
      assert.match(await page.locator(root+' .card').innerText(),/18 ms/);
      await page.keyboard.press('Escape');
      const before=await area(root+' .screen');
      const fold=await area(el(id,'fold'));
      for(let i=0;i<2;i++){
        await cmd(id,'fold');
        assert.deepEqual(await area(root+' .screen'),before);
        assert.deepEqual(await area(el(id,'unfold')),fold);
        await cmd(id,'unfold');
        assert.deepEqual(await area(root+' .screen'),before);
      }
      for(const type of ['keyboardToggle','keyboardV']){
        await cmd(id,type);
        assert(await page.locator(root+' .keys').isVisible());
        assert.equal(await page.locator(el(id,'fold')).count(),0);
        assert.equal(await page.locator(el(id,'keyboardToggle')).getAttribute('aria-label'),'收起键盘');
        if(type==='keyboardV')assert.equal(await page.locator(el(id,type)).getAttribute('aria-pressed'),'true');
        await cmd(id,type==='keyboardToggle'?'dismiss':type);
        assert.deepEqual(await area(root+' .screen'),before);
      }
      await cmd(id,'sliders');
      assert.match(await page.locator(root+' .card').innerText(),/Ctrl \+ C/);
      await cmd(id,'dismissCard');
      await cmd(id,'mic');
      assert.match(await page.locator(root+' .card').innerText(),/未启动麦克风/);
      await page.keyboard.press('Escape');
      await page.locator(el(id,'rail')).first().click();
      await cmd(id,'input');await cmd(id,'keyboardToggle');
      assert.deepEqual(await area(root+' .screen'),before);
      // A movement on either half must win over a tap and stop clear of the right rail.
      for(const [k,dx,dy] of [['session',240,330],['signal',-250,-146]]){
        const a=await area(el(id,k));
        await page.mouse.move(a.x+12,a.y+14);await page.mouse.down();
        await page.mouse.move(a.x+12+dx,a.y+14+dy,{steps:6});await page.mouse.up();
        assert(await page.locator(root+' .shade').isHidden());
        const b=await area(root+' .capsule');
        const left=b.x-before.x,top=b.y-before.y;
        assert(left===12 || top===10 || Math.abs(top+b.height+10-before.height)<1);
        assert(left+b.width<=before.width-93);
        if(k==='session')assert(top>=before.height-59,JSON.stringify({id,top,left,before}));else assert.equal(left,12);
      }
    }
    await cmd('phone','keyboardV');
    const vBox=await area('#phone .screen');
    await cmd('phone','extra');
    assert.match(await page.locator('#phone .chips').innerText(),/粘贴本机/);
    assert.match(await page.locator('#phone .chips').innerText(),/批量输入/);
    assert.deepEqual(await area('#phone .screen'),vBox);
    await cmd('phone','nav');
    assert.equal(await page.locator('#phone .pc button svg').count(),4);
    await cmd('phone','extra');
    assert.equal(await page.locator('#phone .chip').count(),4);
    await cmd('phone','extra');
    await cmd('phone','keyboardV');await cmd('phone','keyboardV');
    assert.equal(await page.locator(el('phone','extra')).getAttribute('aria-pressed'),'false');
    await cmd('phone','extra');await shot('ui77extra');
    await cmd('pad','session');await cmd('pad','mac');
    assert.equal(await page.locator('#target').inputValue(),'mac');
    assert.deepEqual(await page.locator('.device .chip').allTextContents(),['截屏','访达','切换窗口','截屏','访达','切换窗口']);
    await click('#examples');
    assert.equal(await page.locator('.chip').count(),0);
    assert.equal(await page.locator('.footbar>button').count(),10);
    await click('#reset');
    await click('[data-version="13"]');await shot('ui77old');
    assert(await page.locator('#phone .legacyIcon').count());
    assert.equal(await page.locator('#pad .legacyIcon').count(),0);
    const old=await area('#phone .screen');
    await cmd('phone','fold');
    assert((await area('#phone .screen')).height>old.height);
    await click('[data-version="77"]');
    assert.equal(await page.locator('.legacyIcon').count(),0);
    await tab('lock');
    const hashes=new Set();
    assert.equal(await page.locator('#covers button').count(),7);
    for(let i=0;i<7;i++){
      await page.locator('#covers button').nth(i).click();
      const image=await page.locator('#cover').evaluate(async e=>{
        await e.decode();return [e.naturalWidth,e.naturalHeight,e.alt,e.src.slice(0,10),e.src.length];
      });
      assert.deepEqual(image.slice(0,2),[960,540]);assert(image[2]);hashes.add(image[2]);
      assert.equal(image[3].startsWith('data:'),!!process.argv[2]);
      if(i===1)await shot('ui77lock');
    }
    assert.equal(hashes.size,7);
    await tab('kit');await shot('ui77kit');
    assert.equal(await page.locator('#glyphs>div').count(),Object.keys(contract.labels).length);
    for(const [width,height] of [[320,568],[390,844],[844,390],[768,1024],[1024,768]]) {
      await page.setViewportSize({width,height});
      for(const id of ['lock','kit','desktop']){await tab(id);await fits()}
      for(const id of ['phone','pad']){
        assert(await page.locator('#'+id+' .footbar').evaluate(e=>e.clientWidth===e.scrollWidth));
        const position=k=>page.locator(el(id,k)).evaluate(e=>{
          const a=e.getBoundingClientRect(),b=e.closest('.device').getBoundingClientRect();
          return [a.left-b.left,a.top-b.top,a.width,a.height];
        });
        const arrow=await position('fold');await cmd(id,'fold');
        assert.deepEqual(await position('unfold'),arrow);
        await cmd(id,'unfold');
      }
      if(width===320)await shot('ui77narrow');
    }
    assert.deepEqual(errors,[]);
    console.log("PASS Handy 77 offline desktop, signal and lock previews");
  } finally { await browser.close() }
}
check().catch(e=>{console.error(e);process.exitCode=1});
