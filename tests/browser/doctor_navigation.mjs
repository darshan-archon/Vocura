// Read-only smoke test against the local demo staff desk. No patient details logged.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'

const browser = await chromium.launch({channel: 'chrome'})
try {
  const page = await browser.newPage()
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('pageerror', e => errors.push(e.name))
  await page.goto('http://localhost:5173/staff')
  await page.locator('button.desk').first().click()
  await page.locator('#staff-nav a[href="#departments"]').click()
  const grid = page.locator('.dept-card')
  await grid.first().waitFor()
  const doctor = page.locator('button.doc')
  const detail = page.locator('.dept-detail .brief')
  let checked = 0
  for (const width of [1280, 390]) {
    await page.setViewportSize({width, height: 850})
    for (const department of await grid.all()) {
      await department.click()
      await doctor.first().waitFor()
      for (const button of await doctor.all()) {
        const name = await button.locator('.doc-name b').innerText()
        await button.click()
        await detail.locator('h2').filter({hasText:name}).waitFor()
        assert.equal(await button.getAttribute('aria-pressed'), 'true')
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
        checked++
      }
    }
  }
  const next = detail.getByRole('button', {name:/Next available/})
  if (await next.count()) {
    const chosen = await doctor.and(page.locator('.on')).locator('b').first().innerText()
    await next.click()
    await page.locator('#brief-title').filter({hasText:chosen}).waitFor()
  }
  await page.setViewportSize({width:1280,height:850})
  await page.locator('#staff-nav a[href="#appointments"]').click()
  await page.locator('.daynav .icon-btn').last().click()
  const room = page.locator('.room-who').first()
  await room.waitFor()
  const day = await page.locator('.day-label').innerText()
  const title = await room.getAttribute('title')
  await room.click()
  await page.locator('#brief-title').waitFor()
  assert.equal(await page.locator('.day-label').innerText(), day)
  assert.ok(title.includes(await page.locator('.doc.on .doc-name b').innerText()))
  assert.deepEqual(errors, [])
  console.log('PASS',checked,'roster selections and dated appointment link')
} finally {
  await browser.close()
}
