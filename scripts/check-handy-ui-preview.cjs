// Run from the repository root with playwright-core and a local Chromium headless shell.
// The preview is self-contained and the browser context stays offline.
const assert=require("node:assert/strict")
const path=require('node:path')
const {pathToFileURL}=require('node:url')
const {chromium}=require('playwright-core')
async function run(){
 const browser=await chromium.launch({headless:true,args:['--disable-background-networking','--renderer-process-limit=1','--disable-component-update','--disable-extensions','--disable-sync']})
 try{
  const page=await browser.newPage({viewport:{width:1310,height:954},deviceScaleFactor:1,offline:true,locale:'zh-CN'})
  const bad=[]
  page.on('pageerror',e=>bad.push(e.message))
  page.on('request',r=>{if(!r.url().startsWith('file://'))bad.push(r.url())})
  page.on('console',m=>{if(m.type()==='error')bad.push(m.text().slice(0,130))})
  page.setDefaultTimeout(6000)
  await page.goto(pathToFileURL(path.resolve("docs/collaboration/handy-ui-preview.html")).href)
  const check=()=>assert.deepEqual(bad,[])
  check()
  const hit=async id=>page.locator('[data-action="'+id+'"]').first().click()
  await hit('draft')
  await page.fill('#draft','Handy 本地草稿')
  await hit('wide')
  assert.equal(await page.inputValue('#draft'),'Handy 本地草稿')
  await hit('close')
  await hit('input')
  await hit('draft')
  assert.equal(await page.inputValue('#draft'),'Handy 本地草稿')
  await hit('send')
  assert.equal(await page.innerText('#toast'),'模拟发送完成')
  await hit('input')
  await hit('key')
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.kbd').count(),0)
  for(const purpose of ['仅控制','纯文字输入','仅显示','显示与控制']){
    await hit('home')
    await page.selectOption('#use',{label:purpose})
    await hit('connect')
    const display=['仅显示','显示与控制'].includes(purpose)
    if(display)await hit('ready')
    assert.equal(await page.locator('#display').count(),display?1:0)
    assert.equal(await page.locator('.control-pad').count(),display?0:1)
    if(purpose==='纯文字输入')assert.equal(await page.locator('[data-action=pointer]').count(),0)
  }
  await hit('S5')
  await hit('save')
  assert.ok((await page.innerText('.sheet')).includes('已保存'))
  await hit('refresh')
  assert.ok((await page.innerText('.sheet')).includes('无重复下载'))
  await hit('I3')
  await hit('speak')
  await hit('finish')
  await hit('apply')
  assert.ok((await page.inputValue('#draft')).length>5)
  await hit('S7')
  await hit('simulate')
  await hit('home')
  await hit('choose')
  await hit('confirm')
  await hit('session')
  await hit('I2')
  assert.equal(await page.inputValue('#draft'),'')
  await page.selectOption('#platform','desktop')
  await hit('small')
  await page.click('#large')
  await hit('more')
  await hit('share')
  await hit('offer')
  await hit('stop')
  await hit('revoke')
  await hit('home')
  await hit('connect')
  await hit('ready')
  await page.selectOption('#situation','lost')
  await hit('rejoin')
  assert.equal(await page.locator('[data-action=input]').count(),0)
  await hit('ready')
  check()
  await page.selectOption('#situation','identity')
  assert.equal(await page.locator('.mask button').count(),1)
  assert.equal(await page.locator('.mask button').innerText(),'返回设备')
  await page.click('#theme')
  assert.equal(await page.getAttribute('#screen','data-light'),'true')
  await hit('home')
  const result=await page.evaluate(()=>{
    let layouts=0
    let issues=[]
    for(const kind of ['phone','tablet','split','desktop'])
      for(const wide of [false,true])
       for(const large of [false,true]){
        s=defaultState();s.kind=kind;s.wide=wide;s.large=large
        for(const id of Object.keys(cases)){
          if(id==='H3'&&kind!=='desktop')continue
          openCase(id);render()
          const device=$('screen')
          const note=extra=>issues.push({kind,wide,large,id,...extra})
          if(device.scrollWidth>device.clientWidth+1||device.scrollHeight>device.clientHeight+1)
            note({box:'screen',width:device.scrollWidth,height:device.scrollHeight})
          for(const child of device.querySelectorAll('.sheet,.bar,.card,.home,.kbd,article,.options,button')){
            if(child.scrollWidth>child.clientWidth+1)note({box:child.className,text:child.textContent.slice(0,15),gap:child.scrollWidth-child.clientWidth})
          }
          if(s.page==='session'){
            const inline=Array.from(device.querySelectorAll('.bar button'),b=>b.dataset.action)
            const all=inline.concat(folded.map(row=>row[0]))
            if(new Set(all).size!==all.length||!all.includes('disconnect')||!all.includes('stats')||!all.includes('files'))note({box:'routing'})
          }
          if(s.panel==='key'&&!device.querySelector('.kbd'))note({box:'no keyboard'})
          if(s.panel==='draft'&&!device.querySelector('#draft'))note({box:'no draft'})
          layouts++
        }
        for(const state of ['view','waiting','lost','resume','denied','identity']){
          s.page='session';s.state=state;s.panel='';render()
          const banned=['pointer','input','actions','clip','key','draft','voice','combo','send']
          if([...$('screen').querySelectorAll('button')].some(b=>banned.includes(b.dataset.action)))issues.push({kind,state,unsafe:true})
          if(state==='view'&&folded.some(row=>banned.includes(row[0])))issues.push({kind,state,unsafe:true})
          if(state!=='view'&&!$('screen').querySelector('[role=alertdialog]'))issues.push({kind,state,noDialog:true})
          layouts++
        }
       }
    return {layouts,issues}
  })
  console.log(JSON.stringify({layouts:result.layouts,issues:result.issues.length,first:result.issues.slice(0,6)}))
  await page.setViewportSize({width:390,height:844})
  await page.click('#reset')
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390)
  check()
  assert.equal(result.issues.length,0)
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
