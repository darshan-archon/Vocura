// Screenshots of the running desk (docker compose stack on :5173), one per page, for a visual check.
// Usage: node shoot-live.mjs <out-dir> [user] [width]
import {chromium} from 'playwright-core'
const [out, user = 'arun.demo', width = '1440'] = process.argv.slice(2)
const browser = await chromium.launch({channel: 'chrome', headless: true})
const page = await browser.newPage({viewport: {width: Number(width), height: 900}})
await page.goto('http://localhost:5173/staff')
await page.locator('button.desk').filter({hasText:user}).first().click()
await page.locator('#staff-nav').waitFor()
const pages = (process.env.PAGES || 'live,appointments,followups,patients?id=96,link,settings').split(',')
for (const view of pages) {
  await page.goto('http://localhost:5173/staff#' + view)
  await page.waitForTimeout(Number(process.env.WAIT || 2500))
  await page.screenshot({path: `${out}/${user}-${view.replace(/[?=]/g, '_')}-${width}.png`, fullPage: process.env.FULL !== '0'})
}
if (process.env.WALL) { await page.goto('http://localhost:5173/wall'); await page.waitForTimeout(2500); await page.screenshot({path: `${out}/wall-${width}.png`}) }
await browser.close()
