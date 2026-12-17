// Abort a real authenticated SSE reader, hold its retry, commit a booking through
// the patient turn endpoint, then release the cursor request to the actual server.
import {chromium} from 'playwright-core'
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'
const base=process.env.VOCURA_ISOLATED_URL
assert.match(base || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const browser=await chromium.launch({channel:'chrome',headless:true})
const page=await browser.newPage()
page.setDefaultTimeout(17000)
let call,secret
try {
  await page.addInitScript(()=>{
    const native=window.fetch
    window.fetch=async (input,init={})=>{
      const url=new URL(input instanceof Request?input.url:input,location.href)
      if(url.pathname!='/api/staff/events')return native(input,init)
      const controller=new AbortController()
      window.cut=()=>controller.abort()
      if(window.hold){
        window.after=url.searchParams.get('after')
        await new Promise(resolve=>window.resume=resolve)
      }
      return native(input,{...init,signal:AbortSignal.any([init.signal,controller.signal].filter(Boolean))})
    }
  })
  await page.goto(base+'/staff')
  await page.locator('button.desk').first().click()
  await page.locator('#staff-nav a[href="#appointments"]').click()
  await page.getByText('Bookings made on calls, live.').waitFor()
  const send=async (path,body)=>{
    const res=await page.request.post(base+path,{data:body})
    assert.equal(res.status(),200)
    return res.json()
  }
  ;({call,close_secret:secret}=await send('/api/calls',{}))
  const turn=text=>send('/api/calls/'+call+'/text',{secret,text,turn_id:randomUUID()})
  assert.match((await turn('Book an appointment')).reply,/confirm to book/i)
  await page.waitForFunction(()=>window.cut)
  await page.waitForTimeout(1300)
  await page.evaluate(()=>{window.hold=true;window.cut()})
  await page.waitForFunction(()=>window.resume!==undefined)
  assert.ok(await page.evaluate(()=>window.after),'Missing resume cursor')
  const ref=(await turn('Yes confirm')).reply.match(/V-[0-9A-F]{10}/)?.[0]
  assert.ok(ref)
  const shown=page.locator('td code.ref').filter({hasText:ref})
  assert.equal(await shown.count(),0)
  await page.evaluate(()=>{window.hold=false;window.resume()})
  await shown.waitFor()
  assert.equal(await shown.count(),1)
  await page.reload()
  await shown.waitFor()
  assert.equal(await shown.count(),1)
  console.log('PASS D-09 stream cancelled, server change replayed once by cursor and after reload')
} finally {
  if(call)await page.request.post(base+'/api/calls/'+call+'/end',{data:{secret}}).catch(()=>{})
  await browser.close()
}
