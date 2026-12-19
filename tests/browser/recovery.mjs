// Requires an isolated synthetic stack with password-free demo accounts, LiveKit and no paid voice worker.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
const base = process.env.VOCURA_ISOLATED_URL
assert.ok(base && /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/.test(base), 'Supply VOCURA_ISOLATED_URL for a disposable stack')
const browser = await chromium.launch({channel:'chrome',headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
const errors = []
async function tab(path, width=1280, height=900) {
  const page = await browser.newPage({viewport:{width,height}})
  page.setDefaultTimeout(16000)
  page.on('pageerror',e => errors.push(e.message))
  await page.goto(base+path)
  return page
}
const button = (p,name) => p.getByRole('button',{name,exact:true}).first()
async function signIn(path, index) {
  const page = await tab(path)
  await page.locator('button.desk').nth(index).click()
  await page.locator(path==='/wall'?'.wall':'#staff-nav').waitFor()
  assert.equal(await page.evaluate(() => !!sessionStorage.getItem('vocura.console.credentials')), false)
  return page
}
let patient
try {
  patient = await tab('/',320,568)
  await patient.locator('.call-start').waitFor()
  await patient.locator('.lang label').last().click()
  await patient.evaluate(() => document.fonts.ready)
  const box = await patient.locator('.call-start').boundingBox()
  assert.ok(box.y+box.height<=568, 'Hindi primary action below fold')
  await patient.locator('.lang label').first().click()
  await patient.setViewportSize({width:390,height:844})
  const desk = await signIn('/staff',0)
  const second = await signIn('/staff',1)
  const wall = await signIn('/wall',0)
  await patient.locator('.call-start').click()
  // Lose the feed after a plausible snapshot. Old times and positive
  // staff status must disappear until the server answers again.
  let phase = 'snapshot'
  const before = {status:'Staff accepted',phase:'accepted',confirmed:false,language:'en-IN',
    progress:{clinic:'Synthetic clinic', offer:'2030-01-01T09:30:00'}}
  await patient.route('**/api/calls/*/transfer', route => {
    if (phase === 'snapshot') return route.fulfill({json:before})
    if (phase === 'brokenSlip') return route.fulfill({json:{...before,progress:{
      booking:{reference:'UNVERIFIED'}, times:{slots:null}}}})
    if (phase === 'outage') return route.fulfill({json:{...before,status:{}}})
    return route.continue()
  })
  await patient.locator('.slip').getByText('Synthetic clinic').waitFor()
  phase = 'brokenSlip'
  await patient.locator('.slip').getByText('Synthetic clinic').waitFor({state:'hidden'})
  assert.equal(await patient.getByText('UNVERIFIED').count(), 0)
  await patient.getByText('Staff accepted your request', {exact:true}).first().waitFor()
  phase = 'outage'
  await patient.getByText('Checking call status', {exact:true}).waitFor()
  assert.equal(await patient.locator('.slip').count(),0)
  assert.equal(await patient.getByText('Staff accepted your request').count(),0)
  await patient.getByRole('button',{name:'Ask for staff'}).waitFor()
  phase = 'restored'
  await patient.getByText('Checking call status', {exact:true}).waitFor({state:'hidden'})
  await patient.locator('.slip').waitFor()
  console.log('PASS stale patient status hidden and live polling restored')
  // A 200 with a malformed body is no more evidence than a network failure.
  await patient.route('**/api/calls/*/assist', route => route.fulfill({
    json:{attempt:'synthetic',phase:'unexpected'}
  }), {times:1})
  await button(patient,'Urgent help').click()
  await patient.getByText(/Urgent request unconfirmed/).waitFor()
  // Reload the handler for a separate transport failure, then use the real stack.
  await patient.route('**/api/calls/*/assist', async route => {
    await patient.getByText(/Sending urgent request/).waitFor()
    await route.abort()
  }, {times:1})
  await button(patient,'Urgent help').click()
  await patient.getByText(/Urgent request unconfirmed/).waitFor()
  assert.match(await patient.getByText(/Urgent request unconfirmed/).innerText(), /112/)
  await button(patient,'Type instead').click()
  await patient.locator('.assistance input').fill('I have chest pain')
  await button(patient,'Send').click()
  await wall.locator('.wall.red').waitFor()
  await patient.getByText(/Urgent request recorded/).waitFor()
  await desk.locator('.hlist .hcard.urgent .btn.danger').first().click()
  await button(desk,'We can hear each other').waitFor()
  // Reproduce the short desktop viewport and the narrowest patient device.
  for (const [width,height] of [[1280,660],[1024,720],[390,844],[320,568],[1280,660]]) {
    await desk.setViewportSize({width,height})
    await desk.evaluate(() => document.fonts.ready)
    assert.ok(await desk.evaluate(() => {
      const dock = document.querySelector('.dock')
      const title = document.querySelector('.dock-what')
      const nav = document.querySelector('#staff-nav')
      return document.querySelector('.stage').getBoundingClientRect().bottom <= dock.getBoundingClientRect().top + 1
        && dock.scrollWidth <= dock.clientWidth + 1 && title.clientWidth >= 170
        && (innerWidth < 1024 || nav.scrollHeight <= nav.clientHeight + 1)
    }), 'dedicated call row and full navigation at ' + width)
    assert.equal(await desk.locator('.calllist .callrow').count(),0,'one handoff, no duplicate call')
  }
  await patient.locator('audio[data-speaker^="staff"]').first().waitFor({state:'attached'})
  await desk.locator('audio[data-speaker^="demo-"]').first().waitFor({state:'attached'})
  await button(patient,'I can’t hear staff').waitFor()
  if (process.env.CHECK_TIMEOUT === '1') {
    // Leave the mic live without confirming. The server must release this claim.
    await desk.locator('ul.hlist li[data-stage="Joined"]').first().waitFor()
    await second.locator('.hlist .hcard.urgent .btn.danger').waitFor({state:'hidden'})
    const start = Date.now()
    await second.locator('.hlist .hcard.urgent .btn.danger').first().waitFor({timeout:115000})
    assert.ok(Date.now()-start > 75000, 'Claim released before the configured test deadline')
    console.log('PASS H-02 unconfirmed live microphone expired at the server deadline')
  } else await button(desk,'Audio failed · requeue').click()
  await second.locator('.hlist .hcard.urgent .btn.danger').first().waitFor()
  await wall.getByRole('heading',{name:/1 waiting/}).waitFor()
  await second.locator('.hlist .hcard.urgent .btn.danger').first().click()
  await button(second,'We can hear each other').waitFor()
  for(const page of [second,patient]) {
    await page.waitForFunction(() => [...document.querySelectorAll('audio[data-speaker]')].some(a=>!a.paused && a.currentTime>0.2 && a.srcObject?.getAudioTracks().some(t=>t.readyState==='live')))
  }
  // Synthetic stand-in for staff reporting the result of a verbal check.
  await second.locator('#staff-nav a[href="#appointments"]').click()
  await second.getByRole('heading',{name:'Appointments',level:1}).waitFor()
  await button(second,'We can hear each other').click()
  await second.getByText('Two-way communication confirmed').waitFor()
  await wall.locator('.wall:not(.red)').waitFor()
  await second.getByRole('link',{name:'View staff request'}).click()
  const outcome = second.locator('.resolve input').first()
  await outcome.waitFor()
  assert.ok(await button(second,'Mark resolved').isDisabled())
  await outcome.fill('Synthetic contact confirmed')
  await button(second,'Mark resolved').click()
  await second.locator('.resolve input').first().waitFor({state:'hidden'})
  const lateReports = []
  second.on('request', request => {
    if (request.url().endsWith('/communication')) lateReports.push(request.method())
  })
  await patient.locator('.controls .danger').click()
  await patient.close()
  await second.getByText('Audio ended · Outcome saved').waitFor()
  assert.deepEqual(lateReports, [], 'a resolved attempt should not report a late audio failure')
  patient = await browser.newPage({viewport:{width:390,height:844}})
  patient.setDefaultTimeout(12000)
  await patient.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('Denied','NotAllowedError') }
  })
  await patient.goto(base+'/')
  await patient.locator('.call-start').click()
  await patient.locator('.assistance input').waitFor()
  const check = patient.waitForResponse(response => response.url().endsWith('/text'))
  await patient.locator('.assistance input').fill('Hello')
  await button(patient,'Send').click()
  assert.equal((await check).status(),200)
  console.log('PASS: microphone denied, text still accepted on the admitted call')
  assert.deepEqual(errors,[])
  console.log('PASS: 320px Hindi, typed escalation, real LiveKit tracks in both directions, fallback, second desk, simulated human confirmation and resolution')
} finally {
  await patient?.locator('.controls .danger').first().click({timeout:1000}).catch(()=>{})
  await browser.close()
}
