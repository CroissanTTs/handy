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
    const expected = [
      [60, 400, 666.7, 133.3, 105, 10746],
      [120, 200, 333.3, 66.7, 53, 5506],
      [240, 100, 166.7, 33.3, 27, 2778],
      [480, 50, 83.3, 16.7, 14, 1414],
      [960, 33.3, 50, 16.7, 7, 707]
    ];
    for (const rate of [60, 120]) {
      await page.locator('#hz').getByText(String(rate), {exact:true}).click();
      for (const [speed, a, b, c, events, bytes] of expected) {
        await page.locator('#speed').getByText(String(speed), {exact:true}).click();
        const numbers = await page.locator('.num strong').allTextContents();
        const special = rate === 120 && speed === 960;
        assert.deepEqual(numbers.map(Number), [special ? 25 : a, c, special ? 41.7 : b, 16.7]);
        const counts = (await page.locator('#counts td').allTextContents()).map(x => Number(x.replaceAll(',', '')));
        assert.deepEqual(counts.slice(2, 5), [4,480,412]);
        assert.deepEqual(counts.slice(7), [events,560,bytes]);
        await page.click('#turn');
        assert.equal(await page.textContent('#atOld'), '96 点');
        assert.equal(await page.textContent('#atFine'), (112 - speed / 60) + ' 点');
        assert.equal(await page.textContent('#atPos'), await page.textContent('#atFine'));
      }
    }
    await page.click('#reset');
    for (const [distance, count] of [[12,0],[23,0],[24,1],[25,1]]) {
      await page.locator('#distance').fill(String(distance));
      assert.equal(Number(await page.locator('#counts td').nth(2).innerText()), count);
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
    process.stdout.write('Scroll lab: 10 Swift traces, 4 short strokes, 6 widths, scrubber and playback passed\n');
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
run().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
