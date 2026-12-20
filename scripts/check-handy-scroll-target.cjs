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
    const file = path.resolve('docs/collaboration/handy-scroll-target.html');
    await page.goto(pathToFileURL(file).href);
    const read = id=>page.locator('#'+id).innerText();
    const phase = name=>page.waitForFunction(x=>document.body.dataset.phase===x,name);
    const move = async()=>{
      const rect=await page.locator('#paper').boundingBox();
      await page.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);
    };
    const wheel = async(dy,sign,count)=>{
      await page.mouse.wheel(0,dy);
      await page.waitForFunction(([n,s])=>{
        const v=document.querySelector('#paper');
        const centre=(v.scrollHeight-v.clientHeight)/2;
        return (v.scrollTop-centre)*s>0 && Number(document.querySelector('#events').textContent)===n;
      },[count,sign]);
    };
    async function image(label) {
      if(process.env.HANDY_DESIGN_SHOTS)await page.screenshot({
        path:path.join(process.env.HANDY_DESIGN_SHOTS,'wheel-'+label+'.png'),fullPage:true
      });
    }
    await phase('idle');
    await layout();
    assert.equal(await read('events'),'—');
    await page.click('#start');
    await phase('ready');
    assert.ok(await page.isEnabled('#finish'));
    await page.click('#finish');
    await phase('empty');
    assert.equal(await read('events'),'0');
    assert.equal(await read('gap'),'—');
    assert.ok((await read('tip')).includes('未收到'));
    // A change in scroll position alone cannot be attributed to a wheel event.
    await page.click('#start');await phase('ready');
    await page.locator('#paper').evaluate(v=>{v.scrollTop+=48});
    await page.waitForFunction(()=>document.querySelector('#travel').textContent==='48 px');
    await page.click('#finish');await phase('empty');
    assert.ok((await read('tip')).includes('页面已移动'));
    assert.equal(await read('events'),'0');

    // Model a host widget that accepts wheel input without moving the document.
    await page.click('#start');await phase('ready');
    await move();
    await page.locator('#paper').evaluate(v=>{
      v.addEventListener('wheel',e=>e.preventDefault(),{once:true,passive:false});
    });
    await page.mouse.wheel(0,12);
    await phase('active');
    await page.click('#finish');await phase('still');
    assert.equal(await read('events'),'1');
    assert.equal(await read('travel'),'0 px');
    assert.ok((await read('tip')).includes('页面未移动'));

    await page.click('#start');await phase('ready');
    await move();
    await page.locator('#paper').evaluate(v=>{
      v.dispatchEvent(new WheelEvent('wheel',{deltaY:-5}));
      v.dispatchEvent(new WheelEvent('wheel',{deltaY:6,ctrlKey:true}));
    });
    assert.equal(await read('events'),'0');
    await page.mouse.wheel(40,0);
    await wheel(96,1,1);
    await phase('active');
    await wheel(96,1,2);
    await wheel(-240,-1,3);
    await page.waitForFunction(()=>document.querySelector('#turns').textContent==='1');
    await page.waitForFunction(()=>document.querySelector('#moves').textContent==='1');
    assert.equal(await read('events'),'3');
    assert.notEqual(await read('gap'),'—');
    await page.click('#finish');await phase('done');
    const held=await page.innerText('.summary');
    assert.equal(await read('offset'),'-1 行');
    await image('desktop');
    await move();
    await page.mouse.wheel(0,450);
    await page.waitForFunction(()=>{
      const v=document.querySelector('#paper');
      return v.scrollTop>(v.scrollHeight-v.clientHeight)/2;
    });
    assert.equal(await page.innerText('.summary'),held);

    await page.click('#start');await phase('ready');
    assert.equal(await read('events'),'0');
    await move();await wheel(48,1,1);
    await page.setViewportSize({width:970,height:808});
    await phase('invalid');
    await page.click('#start');await phase('ready');
    await move();await wheel(-80,-1,1);
    await page.locator('#paper').evaluate(v=>{v.scrollTop=0});
    await phase('invalid');
    await page.click('#start');await phase('ready');
    await move();await wheel(55,1,1);
    await page.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
    await phase('invalid');
    for(const [width,height] of [[1180,820],[820,1180],[768,440],[667,320],[390,844],[320,568]]){
      await page.setViewportSize({width,height});
      await layout();
      if(width===390){
        await page.click('#start');await phase('ready');
        await page.click('#finish');await phase('empty');
        await image('phone');
      }
    }
    assert.equal(await page.evaluate(()=>localStorage.length),0);
    await page.reload();await phase('idle');
    assert.equal(await read('events'),'—');
    process.stdout.write('Offline wheel target: zero events, zero travel, direction, opposite travel, untrusted event exclusion, reset, invalidation and six sizes passed\n');
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
run().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
