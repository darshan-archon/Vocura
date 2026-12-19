// Exercise the actual shared queue on a disposable local stack.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
const url = process.env.VOCURA_ISOLATED_URL
assert.match(url || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const browser = await chromium.launch({channel:'chrome',headless:true,
  args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
const callers = []
async function urgentCaller(request, action='staff') {
  const created = await request.post(url + '/api/calls', {data: {}})
  assert.ok(created.ok())
  const {call, close_secret: secret} = await created.json()
  callers.push({call, secret})
  assert.ok((await request.post(url+'/api/calls/'+call+'/assist',{data:{action,secret}})).ok())
  return call
}
const fakeGrant = (room, call) => ({json: {
  token: ['e30', Buffer.from(JSON.stringify({video: {room}})).toString('base64url'), 'x'].join('.'), rtc_url: 'ws://127.0.0.1:1', call}})

try {
  const context = await browser.newContext()
  const desk = await context.newPage()
  const a = await urgentCaller(desk.request, 'urgent')
  const b = await urgentCaller(desk.request)
  desk.setDefaultTimeout(14000)
  await desk.goto(url + '/staff')
  await desk.locator('button.desk').first().click()
  await desk.getByRole('heading', {name: 'Staff requests'}).waitFor()
  const row = call => desk.locator(`li[data-call="${call}"]`)
  await row(b).waitFor()
  const queue = desk.locator('section').filter({has: desk.getByRole('heading', {name: 'Staff requests'})})
  const order = async () => queue.locator('ul.hlist > li[data-call]').evaluateAll(items => items.map(item => item.dataset.call))

  // Hold: while the pointer moves over the queue a new urgent call must wait at the end instead of shifting rows.
  const box = await row(a).boundingBox()
  let moving = true
  const jiggle = (async () => { for (let i = 0; moving; i++) { await desk.mouse.move(box.x + 30 + (i % 2) * 6, box.y + 30); await desk.waitForTimeout(300) } })()
  await queue.locator('ul[data-held="true"]').waitFor()
  const before = await order()
  const c = await urgentCaller(desk.request,'urgent')
  await row(c).waitFor()
  const during = await order()
  moving = false
  await jiggle
  assert.deepEqual(during.slice(0, before.length), before, 'Rows moved under the pointer during the hold')
  assert.equal(during.at(-1), c, 'The new urgent call should wait at the end while the order is held')
  await desk.mouse.move(5, 5)
  await queue.locator('ul[data-held="true"]').waitFor({state: 'detached'})
  assert.deepEqual((await order()).slice(0,3), [a,c,b], 'Restore priority while preserving arrival order')

  // Accept A while D arrives: one request, for A, every Accept button disabled meanwhile, and a grant for another
  // call (B's room) must be refused without joining.
  const requests = []
  await desk.route('**/api/staff/handoffs/*/accept', async route => {
    requests.push(route.request().url())
    await desk.waitForTimeout(1500)
    await route.fulfill(fakeGrant(b, a))
  })
  const d = urgentCaller(desk.request)
  await row(a).getByRole('button', {name: 'Accept and talk'}).click()
  for (const button of await queue.getByRole('button', {name: 'Accept and talk'}).all()) assert.ok(await button.isDisabled())
  await desk.getByText('This grant does not match the selected call').first().waitFor()
  await d
  assert.deepEqual(requests.map(r => r.split('/api/')[1]), [`staff/handoffs/${a}/accept`])
  assert.equal(await row(a).getAttribute('data-stage'), 'Failed or timed out')
  assert.notEqual(await row(b).getAttribute('data-stage'), 'Failed or timed out')

  // A grant whose call field names another call is refused too.
  await desk.unroute('**/api/staff/handoffs/*/accept')
  await desk.route('**/api/staff/handoffs/*/accept', route => route.fulfill(fakeGrant(a, b)))
  await row(a).getByRole('button', {name: 'Accept and talk'}).click()
  await desk.getByText('This grant does not match the selected call').first().waitFor()

  // The real grant joins A only; "Joined" appears from the server's microphone evidence, and B is untouched.
  await desk.unroute('**/api/staff/handoffs/*/accept')
  await row(a).getByRole('button', {name: 'Accept and talk'}).click()
  await desk.locator(`li[data-call="${a}"][data-stage="Joined"]`).waitFor({timeout: 35000})
  assert.ok(await row(b).getByRole('button',{name:'Accept and talk'}).count())
  await desk.getByRole('button', {name:'Leave the call'}).click()
  console.log('PASS: queue held under pointer; accept bound to the selected call; mismatched grants refused; B unchanged.')
} finally {
  for (const {call, secret} of callers) await fetch(`${url}/api/calls/${call}/end`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret})}).catch(() => {})
  await browser.close()
}
