// Offline tests for the generated file. Clipboard writes stay inside a page stub.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const args = process.argv.slice(2)
const expectedNative = args.includes('--native')
const input = args.find((x) => !x.startsWith('--')) || 'build/Handy-iPad-Prototype.html'

async function run() {
  const browser = await chromium.launch({
    headless: true,
    args: [
      '--disable-background-networking',
      '--renderer-process-limit=1',
      '--disable-component-update',
      '--disable-extensions',
      '--disable-sync',
    ],
  })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, offline: true })
    const failures = []
    page.on('pageerror', (e) => failures.push(e.message))
    page.on('request', (r) => {
      if (!/^(file|data):/.test(r.url())) failures.push('external request')
    })
    page.setDefaultTimeout(4000)
    await page.addInitScript(() =>
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: async (text) => (window.testCopy = text) },
      })
    )
    const loc = (s) => page.locator(s)
    const click = (sel) => loc(sel).first().click()
    const act = (key, box = '') => click(box + ' [data-a="' + key + '"]')
    const url = pathToFileURL(path.resolve(input)).href
    const mode = (v, angle, os) => page.goto(url + '?variant=' + v + '&rotate=' + angle + '&target=' + os)
    const copied = () => page.evaluate(() => window.testCopy)
    const checkBounds = async () => {
      const faults = await page.evaluate(() => {
        const missing = []
        for (const use of document.querySelectorAll('use'))
          if (!document.querySelector(use.getAttribute('href'))) missing.push(use.getAttribute('href'))
        const d = document.querySelector('#device').getBoundingClientRect()
        for (const el of document.querySelectorAll('#grip,#pins,#signal,#kbd,#rail,#pop,#gyro')) {
          if (!el.offsetWidth) continue
          const r = el.getBoundingClientRect()
          if (
            r.x < d.x - 1 ||
            r.y < d.y - 1 ||
            r.right > d.right + 1 ||
            r.bottom > d.bottom + 1 ||
            el.scrollWidth > el.offsetWidth + 1
          )
            missing.push(el.id)
        }
        return missing
      })
      assert.deepEqual([...new Set([...failures, ...faults])], [])
    }
    await mode('A', 'landscape', 'Mac')
    assert.equal(await loc('#review55').isVisible(), expectedNative)
    assert(await loc('#grip').isVisible())
    await click('#grip')
    await act('input', '#rail')
    await act('keyboard', '#pop')
    assert.equal(await loc('#quick button').count(), 17, 'Android editing order')
    assert.match(await loc('#quick').innerText(), /⌘ C/)
    assert.match(await loc('#quick').innerText(), /⌘ Space/)
    await act('cmd:all', '#quick')
    await act('letter:h', '#keys')
    await act('letter:i', '#keys')
    assert.equal(await loc('#text').textContent(), 'hi')
    await act('rotate:portrait')
    await checkBounds()
    await act('hideKeys', '#kbtop')
    await click('#signal')
    assert.equal(await loc('#pop .metrics strong').count(), 3)
    await act('frame', '#pop')
    await act('zoom:适应', '#pop')
    await act('default', '#panel')
    await act('custom', '#panel')
    await act('up:paste', '#pop')
    await act('keyboard', '#pop')
    assert.equal(await loc('#quick button').first().getAttribute('data-a'), 'cmd:paste')
    await act('hideKeys', '#kbtop')
    await act('reorder', '#panel')
    await act('up:mouse', '#pop')
    await act('show', '#pop')
    assert.equal(await loc('#rail button').first().getAttribute('data-a'), 'mouse')
    const copyBox = await loc('#panel [data-a="report"]').boundingBox()
    assert(copyBox.y + copyBox.height <= 800, 'copy action stays visible above the fold')
    await act('report', '#panel')
    assert.match(await copied(), /鼠标 → 输入/)
    assert(!(await copied()).includes('hi'))
    assert(!(await copied()).includes('file:'))
    const pref = 'Handy.iPad.preset.v1'
    await click('#writeNote')
    assert.equal(await page.evaluate(() => document.activeElement.id), 'feedback')
    await loc('#feedback').fill('private review comment')
    await click('#presetMenu summary')
    await click('#saveLayout')
    assert.equal(
      await page.evaluate((k) => localStorage.getItem(k).includes('private review'), pref),
      false
    )
    await mode('B', 'landscape', 'Windows')
    await click('#presetMenu summary')
    await click('#restoreLayout')
    assert.equal(await loc('#device').getAttribute('data-v'), 'A')
    assert.equal(await loc('#rotation [aria-pressed=true]').getAttribute('data-a'), 'rotate:portrait')
    assert.equal(await loc('#os [aria-pressed=true]').getAttribute('data-a'), 'os:Mac')
    await act('show', '#panel')
    assert.equal(await loc('#rail button').first().getAttribute('data-a'), 'mouse')
    await act('keyboard', '#panel')
    assert.equal(await loc('#quick button').first().getAttribute('data-a'), 'cmd:paste')
    await page.evaluate((k) => localStorage.setItem(k, '{"order":["<script>"]}'), pref)
    await click('#restoreLayout')
    assert.equal(await loc('#device').getAttribute('data-v'), 'A')
    await click('#deleteLayout')
    assert.equal(await page.evaluate((k) => localStorage.getItem(k), pref), null)
    const unavailable = await page.evaluate(() => {
      Object.defineProperty(window, 'localStorage', {
        get() {
          throw new Error('storage disabled')
        },
        configurable: true,
      })
      document.getElementById('saveLayout').click()
      return document.getElementById('storageStatus').textContent
    })
    assert.match(unavailable, /本页/)
    let checked = 0
    for (const v of ['A', 'B', 'C'])
      for (const rotation of ['portrait', 'landscape']) {
        await page.setViewportSize(
          rotation === 'portrait' ? { width: 810, height: 1080 } : { width: 1220, height: 830 }
        )
        await mode(v, rotation, 'Windows')
        assert.equal(await loc('#device').getAttribute('data-v'), v)
        await click(v === 'C' ? '#pins [data-a="toggleRail"]' : '#grip')
        await checkBounds()
        checked++
        for (const edge of ['max', 'min']) {
          await page.evaluate((dir) => {
            for (const id of ['height', 'size', 'opacity']) {
              const slider = document.getElementById(id)
              slider.value = slider[dir]
              slider.dispatchEvent(new Event('input', { bubbles: true }))
            }
          }, edge)
          await checkBounds()
          checked++
          await act('mouse', '#rail')
          await checkBounds()
          checked++
          await act('pointer', '#pop')
          assert(await loc('#pointer').isHidden())
          await act('pointer', '#pop')
          await act('mouse', '#rail')
        }
        await act('input', '#rail')
        await act('keyboard', '#pop')
        assert.match(await loc('#quick').innerText(), /Ctrl C/)
        assert.match(await loc('#quick').innerText(), /Win D/)
        await checkBounds()
        checked++
        await act('hideKeys', '#kbtop')
        await page.setViewportSize({ width: 390, height: 763 })
        await checkBounds()
        checked++
      }
    console.log('Verified', checked, 'offline layouts, shortcuts, tool order, pointer and host choices')
    if (expectedNative) {
      await page.setViewportSize({ width: 1330, height: 865 })
      await mode('C', 'portrait', 'Windows')
      await click('#review55')
      assert.equal(await loc('#compare55').getAttribute('role'), 'dialog')
      const reference = loc('#refImg')
      const photo = async () => {
        await page.waitForFunction(() => {
          const img = document.querySelector('#refImg')
          return img.complete && img.naturalWidth > 0
        })
        return await reference.boundingBox()
      }
      const note = async (x, y, message) => {
        const box = await photo()
        await page.mouse.click(box.x + box.width * x, box.y + box.height * y)
        await loc('#refDraft').fill(message)
        await click('#refSave')
      }
      const sample = '工具下移 <b>保留按钮</b>'
      await click('[data-scene="floating"]')
      await note(0.94, 0.39, sample)
      assert.equal(await loc('#dots button').count(), 1)
      await click('[data-turn="landscape"]')
      await click('[data-scene="session"]')
      assert.equal(await loc('#dots button').count(), 0)
      await note(0.37, 0.08, '保留顶部栏开关')
      await click('#refDone')
      assert.equal(await loc('#compare55').isVisible(), false)
      assert.match(await loc('#vTitle').textContent(), /^C/)
      assert.equal(await loc('#rotation [aria-pressed=true]').getAttribute('data-a'), 'rotate:portrait')
      await act('report')
      const report = await copied()
      for (const phrase of ['Windows', '竖屏', '右侧竖条', sample, '横屏', '顶部栏', '保留顶部栏开关'])
        assert(report.includes(phrase), phrase)
      assert.equal(await loc('#report b').count(), 0)
      await click('#review55')
      await click('[data-scene="floating"]')
      await click('#dots button')
      assert.equal(await loc('#refDraft').inputValue(), sample)
      await click('#refDelete')
      await page.keyboard.press('Escape')
      await act('report')
      assert(!(await copied()).includes(sample))
      let count = 0
      for (const [width, height] of [
        [1366, 768],
        [1024, 768],
        [810, 1080],
        [780, 360],
        [390, 844],
        [320, 568],
      ]) {
        await page.setViewportSize({ width, height })
        assert(
          await page.evaluate(() =>
            [...document.querySelectorAll('#studio>header button')].every(
              (b) => b.getBoundingClientRect().right <= innerWidth + 1
            )
          )
        )
        await click('#review55')
        for (const dir of ['portrait', 'landscape']) {
          await click('[data-turn="' + dir + '"]')
          for (const scene of ['immersive', 'floating', 'session']) {
            await click('[data-scene="' + scene + '"]')
            const b = await photo()
            assert(
              b.width > 80 &&
                b.height > 80 &&
                b.x >= -1 &&
                b.y >= -1 &&
                b.x + b.width <= width + 1 &&
                b.y + b.height <= height + 1
            )
            assert(Math.abs(b.width / b.height - (dir === 'portrait' ? 820 / 1180 : 1180 / 820)) < 0.01)
            assert(
              await page.evaluate(() =>
                [...document.querySelectorAll('#compare55 button')]
                  .filter((b) => b.offsetWidth)
                  .every((b) => {
                    const r = b.getBoundingClientRect()
                    return (
                      r.x >= -1 && r.y >= -1 && r.right <= innerWidth + 1 && r.bottom <= innerHeight + 1
                    )
                  })
              )
            )
            count++
          }
        }
        await click('#refDone')
      }
      console.log('Verified', count, 'reference layouts and annotation handling')
    }
    assert.deepEqual(failures, [])
  } finally {
    await browser.close()
  }
}
run().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
