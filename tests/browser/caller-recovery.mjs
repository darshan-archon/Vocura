// Synthetic, isolated, local media only. Requires the guarded recovery Compose stack.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'

const base = process.env.VOCURA_ISOLATED_URL
assert.equal(base, 'http://127.0.0.1:15173')
const browser = await chromium.launch({channel:'chrome', headless:true,
  args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
const errors = []
try {
  for (const width of [390, 1280]) {
    const page = await browser.newPage({viewport:{width,height:840}, locale:'en-IN'})
    page.setDefaultTimeout(20000)
    page.on('pageerror', e => errors.push(e.message))
    const button = name => page.getByRole('button',{name,exact:true}).first()
    await page.goto(base)
    await page.locator('.call-start').click()
    await button('Ask for staff').click()
    await button('Cancel staff request and return to Vocura').click()
    await page.getByText(/Staff request withdrawn/).waitFor()
    await button('Ask for staff').waitFor()
    await button('Urgent help').click()
    await button('Report a misunderstanding').click()
    await page.getByText(/Correction recorded/).waitFor()
    assert.equal(await button('Ask for staff').count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
    // Delay the server receipt. The user must be able to leave immediately.
    let release
    const delay = new Promise(resolve => { release = resolve })
    await page.route('**/api/calls/*/end', async route => {
      const response = await route.fetch()
      await delay
      await route.fulfill({response})
    })
    const receipt = page.waitForResponse(resp => resp.url().endsWith('/end'))
    try {
      await button('End call').click()
      await page.locator('.call-start').waitFor({timeout:5000})
      assert.equal(await page.locator('audio[data-speaker]').count(), 0)
    } finally {
      release()
    }
    assert.equal((await (await receipt).json()).ended, true)
    await page.close()
    console.log('PASS',width,'withdraw, urgent correction, immediate hang-up and server receipt')
  }
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
