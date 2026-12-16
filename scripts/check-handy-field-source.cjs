// Verify a local, generated scene only. One browser, one page, no actual session.
const assert = require('node:assert/strict')
const path = require('node:path')
const {pathToFileURL} = require('node:url')
const {chromium} = require('playwright-core')

// Independent RGB references from the editor and full-image offset + ellipse
// implementation, before PNG sprite packing. Pillow 13.0.0, default font.
const {id,frames} = require('../docs/benchmarks/handy-field-source-v1.json')
const references = Object.fromEntries(frames.map(f=>[f.name,f.sha256]))
assert.equal(Object.keys(references).length,11)

async function run(){
  const browser=await chromium.launch({headless:true,args:['--disable-background-networking',
    '--renderer-process-limit=1','--disable-component-update','--disable-extensions','--disable-sync']})
  try {
    const page=await browser.newPage({viewport:{width:1280,height:800},locale:'zh-CN',offline:true})
    const errors=[]
    page.on('request',r=>{if(!r.url().startsWith('file:')&&!r.url().startsWith('data:'))errors.push('external request')})
    page.on('pageerror',e=>errors.push(e.message))
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,100))})
    // Advance a single controlled display clock without waiting for six real-time sessions.
    await page.addInitScript(()=>{
      let next=0
      const queued=new Map()
      window.requestAnimationFrame=fn=>{queued.set(++next,fn);return next}
      window.cancelAnimationFrame=key=>queued.delete(key)
      window.drawAt=ms=>{
        const batch=Array.from(queued.values())
        queued.clear()
        for(const fn of batch)fn(ms)
        return queued.size
      }
    })
    const target=path.resolve(process.argv[2]||'build/handy-field-source.html')
    await page.goto(pathToFileURL(target).href)
    await page.waitForFunction(()=>!document.getElementById('start').disabled,null,{timeout:3500,polling:75})
    assert.deepEqual(errors,[])
    const read=sel=>page.locator(sel).textContent()
    const click=sel=>page.locator(sel).evaluate(el=>el.click())
    const tick=ms=>page.evaluate(ms=>window.drawAt(ms),ms)
    const check=async name=>{
      const hash=await page.evaluate(async()=>{
        const ctx=document.getElementById('art').getContext('2d')
        const pixels=ctx.getImageData(0,0,1920,1080).data
        const bytes=new Uint8Array(1920*1080*3)
        for(let i=0,j=0;i<pixels.length;i+=4){
          bytes[j++]=pixels[i]; bytes[j++]=pixels[i+1]; bytes[j++]=pixels[i+2]
        }
        return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)))
          .map(b=>b.toString(16).padStart(2,'0')).join('')
      })
      assert.equal(hash,references[name],name)
    }
    assert.equal(await read('#sourceId'),id,'The published source differs. Check the Pillow version and template.')
    assert.equal(await tick(0),0)
    for(const [width,height] of [[320,586],[390,844],[744,960],[844,390],[1200,760],[1920,1080]]){
      await page.setViewportSize({width,height})
      const sizes=await page.evaluate(()=>[document.documentElement.scrollWidth-innerWidth,
        [...document.querySelectorAll('button')].filter(b=>b.scrollWidth>b.clientWidth+1||b.clientHeight<44).length])
      assert.deepEqual(sizes,[0,0])
    }
    const start=async key=>{
      await click('[data-key="'+key+'"]')
      await click('#start')
      assert(await page.isVisible('#stage'))
      assert.equal(await tick(0),1)
    }
    const escape=async()=>{
      await page.keyboard.press('Escape')
      assert(!(await page.isVisible('#stage')))
      assert.equal(await tick(20000),0)
      assert.equal(await page.getAttribute('#report','data-invalid'),'true')
    }
    await start('code30')
    await check('code0')
    await page.evaluate(()=>{for(let i=1;i<=75;i++)drawAt(i*1000/30+.01)})
    await check('code75')
    await page.evaluate(()=>{for(let i=76;i<=465;i++)drawAt(i*1000/30+.01)})
    await check('caretOff')
    await page.evaluate(()=>{for(let i=466;i<=480;i++)drawAt(i*1000/30+.01)})
    await check('caretOn')
    await page.evaluate(()=>{for(let i=481;i<=555;i++)drawAt(i*1000/30+.01)})
    assert.equal(await page.getAttribute('#report','data-invalid'),'false')
    assert((await read('#numbers')).includes('30.00'))
    assert.equal(await tick(20000),0)
    await start('code60')
    await page.evaluate(()=>{for(let i=1;i<=151;i++)drawAt(i*1000/60+.01)})
    await check('code60')
    await page.evaluate(()=>{for(let i=152;i<=1110;i++)if(i!==251)drawAt(i*1000/60+.01)})
    assert((await read('#numbers')).includes('59.94'))
    assert((await read('#numbers')).includes('959 / 960'))
    await start('window')
    await check('still')
    await page.evaluate(()=>{for(let i=1;i<=240;i++)drawAt(i*1000/30+.01)})
    await check('win0')
    await page.evaluate(()=>{for(let i=241;i<=315;i++)drawAt(i*1000/30+.01)})
    await check('win75')
    await page.evaluate(()=>{for(let i=316;i<=450;i++)drawAt(i*1000/30+.01)})
    await check('still')
    await escape()
    await start('weak')
    await tick(1500)
    assert(!(await page.isVisible('#stage')))
    assert.equal(await page.getAttribute('#report','data-invalid'),'true')
    await start('full')
    await check('full0')
    await page.evaluate(()=>{for(let i=1;i<=75;i++)drawAt(i*1000/30+.01)})
    await check('full75')
    await page.evaluate(()=>{for(let i=76;i<=300;i+=15)drawAt(i*1000/30+.01);drawAt(10000.01)})
    await check('code0')
    await escape()
    await start('echo')
    const color=()=>page.evaluate(()=>Array.from(document.getElementById('art').getContext('2d').getImageData(32,32,1,1).data))
    assert.deepEqual(await color(),[0,0,255,255])
    await page.mouse.click(32,32)
    assert.deepEqual(await color(),[255,0,0,255])
    await page.mouse.click(32,32,{button:'right'})
    assert.deepEqual(await color(),[0,255,0,255])
    await tick(50)
    assert.deepEqual(await color(),[0,255,0,255])
    await page.mouse.click(320,240)
    assert(!(await page.isVisible('#stage')))
    assert.equal(await page.getAttribute('#report','data-invalid'),'true')
    await page.evaluate(()=>paint('code30',1199))
    await check('last')
    await start('code30')
    await page.evaluate(()=>window.dispatchEvent(new Event('resize')))
    assert.equal(await tick(100),1,'A queued notification without any size change must not cancel playback.')
    await page.setViewportSize({width:1800,height:1024})
    await page.waitForFunction(()=>document.getElementById('stage').hidden,null,{timeout:1800,polling:40})
    assert.equal(await tick(200),0)
    assert.equal(await page.getAttribute('#report','data-invalid'),'true')
    await start('code30')
    await page.evaluate(()=>{
      Object.defineProperty(document,'hidden',{value:true,configurable:true})
      document.dispatchEvent(new Event('visibilitychange'))
    })
    assert.equal(await tick(500),0)
    assert.equal(await page.getAttribute('#report','data-invalid'),'true')
    assert.deepEqual(errors,[])
    console.log('Shared source: 6 layouts, 6 cases, 11 RGB references, 30/60 timing, click colors and interruption checks passed')
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1})
