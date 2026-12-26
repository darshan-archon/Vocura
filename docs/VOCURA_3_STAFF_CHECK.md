# Compiled staff client smoke check

**MOCK-TESTED.** The extra headless browser check used the production build, a denied sign-in then a synthetic accepted sign-in, empty queues, unavailable optional endpoints, disabled service workers and a restricted network mock. At 390 and 1280 pixels the Live greeting rendered with two attempts, zero uncaught page errors and no horizontal document overflow. It checks client behaviour only. The existing `v3-assistance.mjs` separately tests the staff unconfirmed/confirmed projection and patient retry logic. No real credentials or staff participants.

In PowerShell from the repository root, set `$env:V3_BUILD` to the absolute temporary Vite output path created in the handoff. The script must run from tests/browser to resolve the existing Playwright dependency.

```powershell
Push-Location tests/browser
@'
import {chromium} from 'playwright-core'
import {readFile} from 'node:fs/promises'
import assert from 'node:assert/strict'
const root=process.env.V3_BUILD
const browser=await chromium.launch({channel:'chrome',headless:true})
try {
 for (let width of [390,1280]) {
  const errors=[]
  const page=await browser.newPage({viewport:{width,height:820},serviceWorkers:'block'})
  page.setDefaultTimeout(12000)
  page.on('pageerror',err=>errors.push(err.message))
  let attempts=0
  await page.route('**/*',async route=>{
    const url=new URL(route.request().url())
    const p=url.pathname
    if(url.origin!=='https://staff.test')return route.abort()
    if(p==='/staff')return route.fulfill({body:await readFile(root+'/index.html'),contentType:'text/html'})
    if(/^\/assets\/[\w.-]+$/.test(p))return route.fulfill({body:await readFile(root+p),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':'application/octet-stream'})
    if(p==='/api/staff/sign-in-options')return route.fulfill({json:{passwordRequired:true,accounts:[]}})
    if(p==='/api/staff/session')return ++attempts===1?route.fulfill({status:401}):route.fulfill({json:{username:'desk.demo',role:'receptionist'},headers:{'X-Desk-Ticket':'fixture'}})
    if(['/api/staff/handoffs','/api/staff/active-calls','/api/staff/callbacks'].includes(p))return route.fulfill({json:[]})
    if(p==='/api/staff/line')return route.fulfill({json:{waiting:0,longestSeconds:0}})
    if(p==='/api/staff/desk/link')return route.fulfill({json:{connected:false}})
    return route.fulfill({status:503,body:'Unavailable'})
  })
  try {
    await page.goto('https://staff.test/staff#live')
    const pass=page.locator('#desk-password')
    for(const input of ['fixture-one','fixture-two']){
      await page.locator('input[name=username]').fill('desk.demo')
      await pass.fill(input)
      await page.locator('form .btn.primary').click()
      if(attempts===1)await page.waitForTimeout(350)
    }
    await page.locator('.live-view h1').waitFor()
    await page.waitForTimeout(450)
    const extent=await page.evaluate(()=>document.documentElement.scrollWidth)
    assert.equal(attempts,2)
    assert.deepEqual(errors,[])
    console.log({width,extent,attempts,view:'Live'})
    assert.ok(extent<=width)
  } catch(e){ console.error(errors,(await page.locator('body').innerText()).slice(0,244));throw e }
  await page.close()
 }
}finally{await browser.close()}
'@ | node --input-type=module -
Pop-Location
```
