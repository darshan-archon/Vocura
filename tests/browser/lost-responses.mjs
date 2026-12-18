// Only use a disposable local stack without a voice worker or outbound services.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
const base = process.env.VOCURA_ISOLATED_URL
assert.match(base || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const browser = await chromium.launch({channel:'chrome',headless:true,
  args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
try {
  const page = await browser.newPage({viewport:{width:360,height:740}})
  page.setDefaultTimeout(25000)
  let made, dialCount = 0, closeCount = 0
  await page.route('**/api/calls',async route => {
    const response = await route.fetch()
    const data = await response.json()
    if (++dialCount === 1) {
      made = data
      return route.abort()
    }
    assert.equal(data.call, made.call)
    assert.equal(data.close_secret, made.close_secret)
    await route.fulfill({response})
  })
  await page.goto(base + '/')
  await page.locator('.call-start').click()
  await page.locator('.help-urgent').waitFor()
  assert.equal(dialCount,2)
  await page.getByText(/Voice reception hasn’t connected/).waitFor()
  // An existing routine handoff isn't proof of urgent routing.
  await page.route('**/api/calls/*/assist', route => route.fulfill({
    json:{attempt:'routine',phase:'requested',urgentRecorded:false}
  }),{times:1})
  await page.locator('.help-urgent').click()
  await page.getByText(/Urgent request unconfirmed/).waitFor()
  // A silent transport should not hold the urgent control for a normal 20s turn.
  await page.route('**/api/calls/*/assist',async route => {
    await new Promise(resolve => setTimeout(resolve, 6000))
    await route.abort().catch(() => {})
  },{times:1})
  await page.locator('.help-urgent').click()
  await page.getByText(/Sending urgent request/).waitFor()
  await page.getByText(/Urgent request unconfirmed/).waitFor({timeout:5500})
  await page.route('**/api/calls/*/assist', async route => {
    const response = await route.fetch()
    assert.equal((await response.json()).urgentRecorded,true)
    await route.abort()
  },{times:1})
  await page.locator('.help-urgent').click()
  await page.getByText(/Urgent request recorded/).waitFor()
  assert.equal(await page.getByText(/Urgent request unconfirmed/).count(),0)
  await page.route('**/api/calls/*/end', async route => {
    if (++closeCount === 1) return route.abort()
    await route.continue()
  })
  await page.locator('.controls .danger').click()
  await page.locator('.headline').filter({hasText:'Call ended'}).waitFor()
  assert.equal(closeCount,2)
  const status = await page.request.post(base+'/api/calls/'+made.call+'/transfer',{data:{secret:made.close_secret}})
  assert.equal(status.status(),404)
  console.log('PASS one admission after lost response, missing voice fallback, urgent reconciliation and closure retry')
} finally {await browser.close()}
