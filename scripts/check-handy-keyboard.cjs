// Run from the repository root with playwright-core. All events stay in an
// isolated offline document. No desktop input or real connection is required.
const assert=require('node:assert/strict')
const path=require('node:path')
const {pathToFileURL}=require('node:url')
const {chromium}=require('playwright-core')

async function checkNumberPad(browser){
 const page=await browser.newPage({viewport:{width:920,height:800},offline:true,locale:'zh-CN'})
 const url=pathToFileURL(path.resolve('docs/collaboration/keyboard-104-check.html')).href
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.on('request',r=>{if(r.url().split('#')[0]!==url)errors.push(r.url())})
 page.setDefaultTimeout(3500)
 const count=async n=>assert.equal(await page.innerText('#count'),n+' / 17')
 const start=async()=>{
  await page.click('#start')
  assert.equal(await page.locator('#probe:focus').count(),1)
 }
 const keys=['NumLock','NumpadDivide','NumpadMultiply','NumpadSubtract','NumpadAdd','NumpadDecimal',
             'NumpadEnter',...Array.from({length:10},(_,n)=>'Numpad'+n)]
 for(const target of ['mac','windows']){
  await page.goto(url+'#'+target)
  await page.reload()
  assert.equal(await page.innerText('#layout'),(target==='mac'?'Mac':'Windows')+' 数字区')
  assert.equal(await page.locator('.cap').count(),17)
  await start()
  for(const [key,code] of [['1','Digit1'],['/','Slash'],['Enter','Enter'],['ControlRight','ControlRight']]){
   await page.keyboard.press(key)
   assert.equal(await page.innerText('#wire'),code)
   await count(0)
  }
  await page.keyboard.insertText('sample')
  assert.equal(await page.innerText('#readout'),'收到文字事件')
  assert.equal(await page.inputValue('#probe'),'')
  assert(!(await page.innerText('body')).includes('sample'))
  await page.keyboard.down('Numpad1')
  await page.keyboard.down('Numpad1')
  assert.equal(await page.locator('.cap.held').count(),1)
  await page.locator('#probe').blur()
  await page.keyboard.up('Numpad1')
  await count(0)
  assert.equal(await page.locator('.cap.held').count(),0)
  await start()
  for(const [i,code] of keys.entries()){
   await page.keyboard.down(code)
   assert.equal(await page.innerText('#wire'),code)
   await count(i)
   await page.keyboard.up(code)
   await count(i+1)
  }
  await page.keyboard.press('Numpad1')
  await count(17)
  await page.keyboard.press('Escape')
  assert(await page.isDisabled('#probe'))
  await start()
  await page.keyboard.down('NumpadDivide')
  await page.click(target==='mac'?'#win':'#mac')
  await page.keyboard.up('NumpadDivide')
  await count(0)
  assert(await page.isDisabled('#probe'))
  assert.deepEqual(await page.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0])
 }
 for(const colorScheme of ['light','dark']){
  await page.emulateMedia({colorScheme})
  for(const [width,height] of [[320,568],[390,844],[568,320],[741,600],[810,1080],[1080,810],[1440,900]]){
   await page.setViewportSize({width,height})
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&
    Array.from(document.querySelectorAll('.cap,button')).every(el=>
     el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1)),width+' '+colorScheme)
  }
 }
 assert.deepEqual(errors,[])
 await page.close()
 console.log('Offline keypad passed · both targets, 17 positions, text, repeat, blur, Esc, 14 layouts')
}

async function run(){
 const browser=await chromium.launch({headless:true,executablePath:process.env.HANDY_CHROMIUM||undefined,
  args:['--disable-background-networking','--renderer-process-limit=1','--disable-component-update','--disable-extensions','--disable-sync']})
 try{
  const page=await browser.newPage({viewport:{width:920,height:800},offline:true,locale:'zh-CN'})
  const url=pathToFileURL(path.resolve('docs/collaboration/handy-keyboard-check.html')).href
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  page.on('request',r=>{if(r.url().split('#')[0]!==url)errors.push(r.url())})
  page.setDefaultTimeout(3500)
  await page.goto(url)
  const state=id=>page.getAttribute('#'+id,'data-state')
  const count=async n=>assert.equal(await page.innerText('#progress'),'已松开 '+n+' / 8')
  const event=(kind,params)=>page.dispatchEvent('#pad',kind,params)
  const signal=async params=>{
    await event('keydown',params)
    await event('keyup',params)
  }
  const start=async()=>{
   await page.click('#start')
   assert(await page.locator('#pad').evaluate(el=>el===document.activeElement))
   assert.equal(await page.innerText('#state'),'检查中')
  }
  assert.equal(await page.locator('#grid .key').count(),8)
  assert.equal(await page.innerText('#MetaRight b'),'右 ⌘')
  await signal({code:'ControlLeft'})
  await count(0)
  await start()
  for(const family of ['Control','Shift','Alt','Meta']){
   const left=family+'Left',right=family+'Right'
   await page.keyboard.down(left)
   await page.keyboard.down(right)
   assert.equal(await state(left),'held')
   assert.equal(await state(right),'held')
   await page.keyboard.up(left)
   assert.equal(await state(left),'up')
   assert.equal(await state(right),'held')
   await page.keyboard.up(right)
   assert.equal(await state(right),'up')
  }
  await count(8)
  await page.keyboard.press('Escape')
  assert.equal(await state('escape'),'up')
  await count(8)
  await event('keydown',{code:'ShiftRight'})
  await count(7)
  await event('keydown',{code:'ShiftRight',repeat:true})
  await event('keyup',{code:'ShiftLeft'})
  assert.equal(await state('ShiftRight'),'held')
  await page.locator('#pad').blur()
  assert.equal(await state('ShiftRight'),'interrupted')
  await count(7)
  await start()
  await event('keyup',{code:'ShiftRight'})
  assert.equal(await state('ShiftRight'),'interrupted')
  await signal({code:'ShiftRight'})
  await count(8)
  await page.click('#windows')
  await count(0)
  assert.equal(await page.innerText('#MetaLeft b'),'左 Win')
  assert.equal(await page.innerText('#AltRight b'),'右 Alt')
  assert.equal(await state('escape'),'idle')
  await start()
  await signal({key:'Shift',location:0})
  await signal({code:'ControlRight',location:1})
  assert.equal(await page.isVisible('#notice'),true)
  await count(0)
  await signal({code:'Unidentified',key:'Control',location:2})
  await signal({code:'OSLeft',key:'OS',location:1})
  await signal({key:'OS',location:2})
  for(const id of ['ControlRight','MetaLeft','MetaRight'])assert.equal(await state(id),'up')
  await count(3)
  const before=await page.innerText('body')
  await page.keyboard.type('NoText-731')
  await signal({code:'ShiftLeft',isComposing:true})
  await signal({code:'KeyB',key:'Meta',location:1})
  assert.equal(await page.innerText('body'),before)
  assert.deepEqual(await page.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0])
  for(const kind of ['blur','pagehide','visibilitychange']){
   await start()
   await event('keydown',{code:'ControlLeft'})
   await page.evaluate(type=>{
    if(type==='visibilitychange'){
     Object.defineProperty(document,'hidden',{value:true,configurable:true})
     document.dispatchEvent(new Event(type))
     delete document.hidden
    }else window.dispatchEvent(new Event(type))
   },kind)
   assert.equal(await state('ControlLeft'),'interrupted')
   assert.equal(await page.innerText('#state'),'已暂停')
   await signal({code:'ControlLeft'})
   assert.equal(await state('ControlLeft'),'interrupted')
   await count(3)
  }
  await page.click('#reset')
  await count(0)
  await page.goto(url+'#windows')
  await page.reload()
  assert.equal(await page.innerText('#MetaRight b'),'右 Win')
  await page.click('#mac')
  assert.equal(await page.innerText('#AltLeft b'),'左 Option')
  await start()
  for(const family of ['Control','Shift','Alt','Meta'])for(const side of ['Left','Right']){
   await event('keydown',{code:family+side})
  }
  for(const colorScheme of ['light','dark']){
   await page.emulateMedia({colorScheme})
   for(const [width,height] of [[320,568],[390,844],[568,320],[768,1024],[1024,768],[1440,900]]){
    await page.setViewportSize({width,height})
    const bad=await page.evaluate(()=>[document.documentElement,...document.querySelectorAll('button,.key,.stats,#held,#pad')]
     .filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.id||el.tagName))
    assert.deepEqual(bad,[],width+' '+colorScheme)
   }
  }
  assert.deepEqual(errors,[])
  console.log('Handy offline keyboard checks passed · 8 sides, Esc, overlap, blur, privacy, 12 layouts')
  await page.close()
  await checkNumberPad(browser)
 }finally{await browser.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1})
