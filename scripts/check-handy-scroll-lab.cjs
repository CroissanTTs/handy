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
    const file = path.resolve('docs/collaboration/handy-scroll-lab.html');
    await page.goto(pathToFileURL(file).href);
    const expected = require('../docs/collaboration/handy-78-scroll.json');
    assert.equal(expected.traces.length, 15);
    assert.equal(await page.locator('#distance').inputValue(), String(expected.distancePt));
    for (const {hz, speedPtPerSec, notched, fine} of expected.traces) {
      await page.locator('#hz').getByText(String(hz), {exact:true}).click();
      await page.locator('#speed').getByText(String(speedPtPerSec), {exact:true}).click();
      const numbers = await page.locator('.num strong').allTextContents();
      assert.deepEqual(numbers.map(Number), [notched.firstMs, fine.firstMs, notched.reverseMs, fine.reverseMs]);
      const counts = (await page.locator('#counts td').allTextContents()).map(x => Number(x.replaceAll(',', '')));
      for (const [index, ref] of [[1, notched], [6, fine]]) {
        assert.deepEqual(counts.slice(index, index + 4), [ref.first250, ref.outPackets, ref.outUnits, ref.roundTripBytes]);
      }
      await page.click('#turn');
      assert.equal(await page.textContent('#atOld'), '96 点');
      const distance = expected.distancePt - Math.round(fine.reverseMs * hz / 1000) * speedPtPerSec / hz;
      assert.equal(await page.textContent('#atFine'), distance + ' 点');
      assert.equal(await page.textContent('#atPos'), await page.textContent('#atFine'));
    }
    await page.click('#reset');
    for (const [distance, count] of [[12,0],[23,0],[24,1],[25,1]]) {
      await page.locator('#distance').fill(String(distance));
      assert.equal(Number(await page.locator('#counts td').nth(2).innerText()), count);
      assert.equal(Number(await page.locator('#counts td').nth(8).innerText()), distance * 5);
    }
    await page.click('#reset');
    await page.click('#play');
    await page.waitForFunction(() => document.querySelector('#play').textContent === '暂停');
    await page.click('#play');
    await page.locator('#scrub').fill('56');
    assert.equal(await page.textContent('#atPos'), '112 点');
    await page.click('#reset');
    for (const width of [1320, 1024, 820, 667, 390, 320]) {
      await page.setViewportSize({width, height:width>=820 ? 910 : 844});
      await layout();
      assert.equal(await page.locator('#plot path').count() > 5, true);
      assert.ok(await page.locator('.table').evaluate(el => el.scrollWidth - el.clientWidth <= 1));
      if (process.env.HANDY_DESIGN_SHOTS && [1320,390,320].includes(width)) {
        await page.screenshot({path:path.join(process.env.HANDY_DESIGN_SHOTS, 'trace-' + width + '.png'),fullPage:true});
      }
    }
    await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
    await layout();
    process.stdout.write('Scroll lab: 15 Swift traces, 4 short strokes, 6 widths, scrubber and playback passed\n');
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
run().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
