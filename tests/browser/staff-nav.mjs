// Run after npm run build in apps/web. Offline: vite preview plus page.route fixtures for a supervisor session, one
// urgent handoff, two active calls and call events. Checks the queue row, supervision controls, rail navigation (panels
// show and hide without unmounting), a supervision 409 alert, and that the fixed connection bar survives navigation.
// Set SHOT_DIR to also write screenshots at 1440 and 548 px wide.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const requireWeb = createRequire(new URL('package.json', web))
const {preview} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error',
  preview: {host: '127.0.0.1', port: 0}})
const shots = process.env.SHOT_DIR
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage({viewport: {width: 1280, height: 800}})
  const urgent = 'c7a19e02-0000-4000-8000-000000000001'
  const callA = 'aaaaaaaa-0000-4000-8000-00000000000a'
  const callB = 'bbbbbbbb-0000-4000-8000-00000000000b'
  let role = 'supervisor'
  let releaseB
  const holdB = new Promise(done => { releaseB = done })
  const supervisionCalls = []
  const json = (route, body, status = 200) => route.fulfill({status, json: body})
  await page.route('**/api/**', route => json(route, []))
  await page.route('**/api/staff/session', route => json(route, {username: 'arun.demo', role}))
  await page.route('**/api/staff/triage-duty', route => json(route, {nurses: ['Nurse Priya'], assigned: 'Nurse Priya'}))
  await page.route('**/api/staff/reminder-guides', route => json(route, [{clinic: 'general', department: 'General medicine',
    visit_type: 'New visit', documents: 'ID', preparation: 'None', location: 'Desk 1'}]))
  await page.route('**/api/staff/handoffs', route => json(route, [{call: urgent, reason: 'Urgency or distress', state: 'Waiting for triage nurse',
    urgency: 'Urgent', summary: 'Caller reported chest tightness during booking.', owner: null, context: {Language: 'Hindi'},
    assignedNurse: 'Nurse Priya', destination: 'Triage nurse', canAccept: true, canResolve: false,
    history: [{kind: 'requested', at: new Date(Date.now() - 74000).toISOString(), detail: {}},
      {kind: 'alerted', at: new Date(Date.now() - 73000).toISOString(), detail: {}}]}]))
  await page.route('**/api/staff/active-calls', route => json(route, [
    {call: callA, language: 'hi-IN', stage: 'Staff handoff'},
    {call: callB, language: 'en-IN', stage: 'Booking confirmation', resolved: true}]))
  await page.route('**/api/staff/calls/*/timeline', route => {
    const call = route.request().url().split('/').at(-2)
    return json(route, {call, events: [{seq: 1, call, kind: 'handoff.requested', at: new Date().toISOString(), detail: {}}],
      fields: {intake: null, returnPurpose: null}})
  })
  await page.route('**/api/staff/calls/*/supervision', async route => {
    const call = route.request().url().split('/').at(-2)
    supervisionCalls.push(call)
    if (call === callB) await holdB
    return json(route, {detail: call === callA ? 'Another supervisor is already on this call' : 'This call has just ended'}, 409)
  })
  await page.addInitScript(() => {
    let stream
    window.EventSource = class extends EventTarget {
      constructor() {
        super(); stream = this
        setTimeout(() => {
          this.onopen?.()
          this.onmessage?.({lastEventId: 'b0.e0', data: JSON.stringify([{reference: 'VC-4821', slot: '2026-12-14 10:30',
            visitType: 'New visit', arrivalSupport: true, visitStatus: 'Waiting', followUp: null}])})
        })
      }
      close() {}
    }
    window.emitCall = (call, seq) => stream.dispatchEvent(new MessageEvent('call', {lastEventId: 'b0.e' + seq,
      data: JSON.stringify({call, seq, kind: 'handoff.requested', at: new Date().toISOString(), detail: {}})}))
  })
  const heading = name => page.getByRole('heading', {name, level: 2})
  const mounted = name => page.locator('h2').filter({hasText: new RegExp('^' + name + '$')})  // counts hidden panels too
  const nav = page.getByRole('navigation', {name: 'Staff sections'})
  const go = id => nav.locator(`a[href="#${id}"]`).click()
  const shot = async name => {
    if (!shots) return
    for (const width of [1440, 548]) {
      await page.setViewportSize({width, height: width > 1000 ? 900 : 1100})
      await page.screenshot({path: `${shots}/${name}-${width}.png`})
    }
    await page.setViewportSize({width: 1280, height: 800})
  }

  // ---- overview: summary, queue row, active calls ----
  await page.goto(server.resolvedUrls.local[0] + 'staff')
  await heading('Staff handoffs').waitFor()
  await page.evaluate(([a, b]) => { window.emitCall(a, 1); window.emitCall(b, 2) }, [callA, callB])
  const row = page.locator(`li[data-call="${urgent}"]`)
  await row.waitFor()
  assert.equal(await row.getByText('Urgent', {exact: true}).count(), 1, 'queue row shows Urgent')
  await row.getByRole('button', {name: 'Accept and join'}).waitFor()
  assert.equal(await row.getAttribute('data-stage'), 'Alert delivered')
  await row.getByText(/^\d+:\d\d waiting$/).waitFor()
  await row.getByText('Routed to').waitFor()
  await page.getByText('2 active calls', {exact: true}).waitFor()
  await page.getByText('1 urgent handoff', {exact: true}).waitFor()
  await page.getByText('1 confirmed visit loaded', {exact: true}).waitFor()
  assert.equal(await page.getByRole('button', {name: 'Listen Live'}).count(), 2)
  assert.equal(await page.getByRole('button', {name: 'Join Call'}).count(), 2)
  assert.equal(await page.getByRole('button', {name: 'Takeover', exact: true}).count(), 2)
  assert.equal(await page.getByRole('button', {name: 'Hand back to AI'}).count(), 1)
  assert.ok(await page.getByRole('button', {name: 'Takeover'}).last().isDisabled(), 'takeover is disabled for a resolved call')
  console.log('PASS: overview shows the urgent queue row, summary counts and supervision controls')
  await shot('t3-overview')

  // ---- timeline drawer, opened from three places, one selection ----
  const drawer = page.getByRole('complementary', {name: 'Call timeline'})
  await page.getByRole('button', {name: 'Timeline aaaaaaaa'}).click()
  await drawer.getByRole('heading', {name: 'Call aaaaaaaa'}).waitFor()
  await page.keyboard.press('Escape')
  await drawer.waitFor({state: 'detached'})
  await row.getByRole('button', {name: 'Open timeline for c7a19e02'}).click()
  await drawer.getByRole('heading', {name: 'Call c7a19e02'}).waitFor()
  await shot('t3-drawer')
  await drawer.getByRole('button', {name: 'Close timeline'}).click()
  await drawer.waitFor({state: 'detached'})
  console.log('PASS: timeline drawer opens from the events list and the queue row, closes with the button and Escape')

  // ---- rail: each view shows its own headings and hides the rest ----
  const modules = {'Staff handoffs': 'h', 'Active calls': 'h', 'Call events': 'h', 'Pending waitlist offers': 'h', 'Confirmed visits': 'h',
    'Visit desk': 'h', 'Patient registry desk': 'h', 'Caller verification': 'h', 'Hospital record status': 'h', 'Triage coverage': 'h'}
  const views = {
    overview: ['Staff handoffs', 'Active calls', 'Call events', 'Confirmed visits'],
    calls: ['Active calls', 'Call events'],
    handoffs: ['Staff handoffs'],
    appointments: ['Pending waitlist offers', 'Confirmed visits'],
    visits: ['Visit desk'],
    registry: ['Patient registry desk'],
    verify: ['Caller verification'],
    records: ['Hospital record status'],
    coverage: ['Triage coverage'],
    guides: [],
  }
  const guides = page.getByText('Approved reminder guides')
  for (const [id, shown] of Object.entries(views)) {
    await go(id)
    await nav.locator(`a[href="#${id}"][aria-current="page"]`).waitFor()
    for (const name of Object.keys(modules)) {
      assert.equal(await heading(name).isVisible(), shown.includes(name), `${name} on #${id}`)
      assert.equal(await mounted(name).count(), 1, `${name} stays mounted on #${id}`)
    }
    assert.equal(await guides.isVisible(), id === 'guides', `reminder guides on #${id}`)
    if (id === 'verify' || id === 'guides' || id === 'coverage') await shot('t3-view-' + id)
  }
  assert.equal(await page.getByRole('heading', {level: 1}).textContent(), 'Reminder guides')
  await go('overview')
  console.log('PASS: every rail view shows its module headings and hides the others; all stay mounted')

  // ---- supervision 409: alert text, visible on any view, dismissible ----
  await go('calls')
  const alert = page.getByRole('alert').filter({hasText: 'Another supervisor is already on this call'})
  await page.locator('.calls li', {hasText: 'aaaaaaaa'}).getByRole('button', {name: 'Listen Live'}).click()
  await alert.waitFor()
  await go('registry')
  assert.ok(await alert.isVisible(), 'the 409 alert stays on screen when the view changes')
  await page.getByRole('button', {name: 'Dismiss'}).click()
  await alert.waitFor({state: 'detached'})
  console.log('PASS: supervision 409 detail appears as an alert and survives navigation')

  // ---- connection bar: same DOM node across every view while a request is pending ----
  await go('calls')
  await page.locator('.calls li', {hasText: 'bbbbbbbb'}).getByRole('button', {name: 'Join Call'}).click()
  const status = page.getByRole('status').filter({hasText: 'Connecting to call bbbbbbbb'})
  await status.waitFor()
  const bar = await page.getByRole('region', {name: 'Your call connection'}).elementHandle()
  await bar.evaluate(node => { node.dataset.mounted = 'original' })
  await shot('t3-connbar')
  for (const id of Object.keys(views)) {
    await go(id)
    await nav.locator(`a[href="#${id}"][aria-current="page"]`).waitFor()
    assert.ok(await bar.evaluate(node => node.isConnected && node.dataset.mounted === 'original' && node.parentElement.parentElement === document.body),
      `connection bar is the same node on #${id}`)
    assert.ok(await bar.isVisible(), `connection bar visible on #${id}`)
    await status.waitFor()
    // the pending join disables the other supervision controls wherever they are rendered
  }
  await go('overview')
  assert.ok(await page.getByRole('button', {name: 'Listen Live'}).first().isDisabled(), 'controls are disabled while a join is pending')
  releaseB()
  await bar.waitForElementState('hidden')
  await page.getByRole('alert').filter({hasText: 'This call has just ended'}).waitFor()
  assert.deepEqual(supervisionCalls, [callA, callB])
  console.log('PASS: connection bar stays the same visible node on all ten views while a supervision request is pending')

  // ---- nurse path still renders the queue (card presentation is covered by nurse-queue.mjs) ----
  role = 'triage_nurse'
  await page.goto('about:blank')
  await page.goto(server.resolvedUrls.local[0] + 'staff')
  await page.getByRole('heading', {name: 'My triage queue'}).waitFor()
  await page.locator(`li[data-call="${urgent}"]`).getByRole('button', {name: 'Accept and join'}).waitFor()
  console.log('PASS: nurse view keeps its queue heading, row and Accept and join')

  // ---- receptionist: no supervisor-only views or controls; unknown hash falls back to overview ----
  role = 'receptionist'
  await page.goto('about:blank')  // a hash-only goto would not reload
  await page.goto(server.resolvedUrls.local[0] + 'staff#coverage')
  await page.getByRole('heading', {level: 1, name: 'Overview'}).waitFor()
  assert.equal(await nav.getByRole('link', {name: 'Triage coverage'}).count(), 0)
  assert.equal(await nav.getByRole('link', {name: 'Reminder guides'}).count(), 0)
  assert.equal(await mounted('Triage coverage').count(), 0, 'supervisor-only modules are not mounted for a receptionist')
  await page.getByText('Call aaaaaaaa').first().waitFor()
  assert.equal(await page.getByRole('button', {name: 'Listen Live'}).count(), 0)
  console.log('PASS: receptionist sees no supervisor views or controls')
  await shot('t3-receptionist')
} finally {
  await browser?.close()
  await server.close()
}
