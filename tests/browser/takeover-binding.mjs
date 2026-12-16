import assert from 'node:assert/strict'
import fs from 'node:fs'
import {execFileSync} from 'node:child_process'
import {chromium} from 'playwright-core'

// Several urgent callers, a nurse queue that gains rows under the pointer, and an "Accept and join" action that must
// stay bound to the call the nurse clicked. Needs the local stack (docker compose up) and a disposable nurse on duty:
// set TEST_NURSE_LOGIN/TEST_NURSE_PASSWORD and pick that nurse under Triage coverage, as for check.mjs CHECK_URGENT.
const url = 'http://localhost:5173'
const root = new URL('../../', import.meta.url)
const env = Object.fromEntries(fs.readFileSync(new URL('.env', root), 'utf8').split(/\r?\n/)
  .filter(line => line.includes('=')).map(line => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]))
const username = process.env.TEST_NURSE_LOGIN, password = process.env.TEST_NURSE_PASSWORD
assert.ok(username && password, 'Supply disposable TEST_NURSE_LOGIN and TEST_NURSE_PASSWORD')
const browser = await chromium.launch({executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true,
  args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']})
const callers = []

// The internal turn endpoint is not published on the host, so the urgent utterance goes in through the api container.
const TURN = `import json,os,sys,urllib.request,uuid
req=urllib.request.Request("http://127.0.0.1:8000/internal/turn",method="POST",
  data=json.dumps({"call_id":sys.argv[1],"turn_id":str(uuid.uuid4()),"text":"I have chest pain"}).encode(),
  headers={"Content-Type":"application/json","X-Service-Token":os.environ["SERVICE_TOKEN"]})
urllib.request.urlopen(req).read()`
async function urgentCaller(request) {
  const created = await request.post(url + '/api/calls', {data: {}})
  assert.ok(created.ok())
  const {call, close_secret: secret} = await created.json()
  callers.push({call, secret})
  execFileSync('docker', ['compose', 'exec', '-T', 'api', 'python', '-c', TURN, call], {cwd: root, stdio: 'pipe'})
  return call
}
const fakeGrant = (room, call) => ({json: {
  token: ['e30', Buffer.from(JSON.stringify({video: {room}})).toString('base64url'), 'x'].join('.'), rtc_url: 'ws://127.0.0.1:1', call}})

try {
  const context = await browser.newContext({httpCredentials: {username, password, origin: url}})
  const nurse = await context.newPage()
  const a = await urgentCaller(nurse.request)
  const b = await urgentCaller(nurse.request)
  await nurse.goto(url + '/staff')
  await nurse.getByRole('heading', {name: 'Needs a person'}).waitFor()
  const row = call => nurse.locator(`li[data-call="${call}"]`)
  await row(b).waitFor()
  const queue = nurse.locator('section').filter({has: nurse.getByRole('heading', {name: 'Needs a person'})})
  const order = async () => queue.locator('li[data-call]').evaluateAll(items => items.map(item => item.dataset.call))

  // Hold: while the pointer moves over the queue a new urgent call must wait at the end instead of shifting rows.
  const box = await row(a).boundingBox()
  let moving = true
  const jiggle = (async () => { for (let i = 0; moving; i++) { await nurse.mouse.move(box.x + 30 + (i % 2) * 6, box.y + 12); await nurse.waitForTimeout(300) } })()
  await queue.locator('ul[data-held="true"]').waitFor()
  const before = await order()
  const c = await urgentCaller(nurse.request)
  await row(c).waitFor()
  const during = await order()
  moving = false
  await jiggle
  assert.deepEqual(during.slice(0, before.length), before, 'Rows moved under the pointer during the hold')
  assert.equal(during.at(-1), c, 'The new urgent call should wait at the end while the order is held')
  await nurse.mouse.move(5, 5)
  await queue.locator('ul[data-held="true"]').waitFor({state: 'detached'})
  assert.equal((await order())[0], c, 'The queue should return to server order once the hold lifts')

  // Accept A while D arrives: one request, for A, every Accept button disabled meanwhile, and a grant for another
  // call (B's room) must be refused without joining.
  const requests = []
  await nurse.route('**/api/staff/handoffs/*/accept', async route => {
    requests.push(route.request().url())
    await nurse.waitForTimeout(1500)
    await route.fulfill(fakeGrant(b, a))
  })
  const d = urgentCaller(nurse.request)
  await row(a).getByRole('button', {name: 'Accept and join'}).click()
  for (const button of await queue.getByRole('button', {name: 'Accept and join'}).all()) assert.ok(await button.isDisabled())
  await nurse.getByText('This grant does not match the selected call').first().waitFor()
  await d
  assert.deepEqual(requests.map(r => r.split('/api/')[1]), [`staff/handoffs/${a}/accept`])
  assert.equal(await row(a).getAttribute('data-stage'), 'Failed or timed out')
  assert.notEqual(await row(b).getAttribute('data-stage'), 'Failed or timed out')

  // A grant whose call field names another call is refused too.
  await nurse.unroute('**/api/staff/handoffs/*/accept')
  await nurse.route('**/api/staff/handoffs/*/accept', route => route.fulfill(fakeGrant(a, b)))
  await row(a).getByRole('button', {name: 'Accept and join'}).click()
  await nurse.getByText('This grant does not match the selected call').first().waitFor()

  // The real grant joins A only; "Joined" appears from the server's microphone evidence, and B is untouched.
  await nurse.unroute('**/api/staff/handoffs/*/accept')
  await row(a).getByRole('button', {name: 'Accept and join'}).click()
  await nurse.locator(`li[data-call="${a}"][data-stage="Joined"]`).waitFor({timeout: 35000})
  assert.equal(await row(b).getAttribute('data-stage'), 'Alert delivered')
  await nurse.getByText('Leave the call').click()
  console.log('PASS: queue held under pointer; accept bound to the selected call; mismatched grants refused; B unchanged.')
} finally {
  for (const {call, secret} of callers) await fetch(`${url}/api/calls/${call}/end`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret})}).catch(() => {})
  await browser.close()
}
