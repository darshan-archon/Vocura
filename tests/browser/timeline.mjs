// Run after npm run build in apps/web. This uses the actual dashboard with synthetic HTTP and SSE fixtures.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const requireWeb = createRequire(new URL('package.json', web))
const {preview} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error',
  preview: {host: '127.0.0.1', port: 0}})
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage()
  // Two callers waiting for a person; the desk opens each one's timeline from the Needs you list.
  const waiting = call => ({call, reason: 'Asked for a person', state: 'waiting', urgency: 'Routine', summary: '', owner: null, context: {},
    canAccept: true, canResolve: false, history: [{kind: 'handoff.requested', at: new Date().toISOString()}]})
  await page.route('**/api/**', route => {
    const url = route.request().url()
    return route.fulfill({json: url.endsWith('/session') ? {username: 'desk', role: 'receptionist'}
      : url.includes('/api/staff/notices') ? {items: []}
      : url.endsWith('/api/staff/handoffs') ? [waiting('aaaaaaaa'), waiting('bbbbbbbb')]
      : /\/api\/staff\/calls(\?|$)/.test(url) ? {calls: [], next: null} : []})
  })
  await page.addInitScript(() => {
    sessionStorage.setItem('vocura.console.ticket','fixture-ticket')
    const holds = new Map()
    let id = 0
    let feed
    const encoder = new TextEncoder()
    window.fixture = {
      hold(call) { holds.set(call, null) },
      pending(call) { return typeof holds.get(call) === 'function' },
      release(call) { const done = holds.get(call); holds.delete(call); done() },
      emit(call) {
        const seq = ++id
        feed.enqueue(encoder.encode(`event: call\nid: b0.e${seq}\ndata: ${JSON.stringify({call, seq, kind: 'handoff.requested',
          at: new Date().toISOString(), detail: {}})}\n\n`))
      },
      ready() { return !!feed },
    }
    const original = window.fetch.bind(window)
    window.fetch = async (url, options) => {
      // The desk's event stream: an open response the fixture writes call events into.
      if (String(url).includes('/api/staff/events'))
        return new Response(new ReadableStream({start(controller) { feed = controller }}), {headers: {'Content-Type': 'text/event-stream'}})
      const call = String(url).match(/staff\/calls\/([^/]+)\/transcript$/)?.[1]
      if (!call) return original(url, options)
      const version = id
      // Resolve a superseded request explicitly, even if its caller already aborted.
      if (holds.has(call)) await new Promise(done => holds.set(call, done))
      return Response.json({call, at: null, endedAt: null, language: 'en', channel: 'web', patient: null, recorded: true, lines: [],
        summary: {wanted: call + '-' + version, did: [], now: null, next: {text: 'Nothing left to do.', todo: false}}})
    }
  })
  await page.goto(server.resolvedUrls.local[0] + 'staff')
  await page.waitForFunction(() => window.fixture.ready())
  const a = 'aaaaaaaa', b = 'bbbbbbbb'
  const panel = page.getByRole('complementary', {name: 'This call'})
  const select = call => page.locator(`.hlist li[data-call="${call}"]`).first().getByRole('button', {name: /^Read the call/}).dispatchEvent('click')  // the open drawer covers the list
  const hasVersion = (call, seq) => panel.getByText(call + '-' + seq, {exact: true}).waitFor()
  await page.evaluate(([a, b]) => { window.fixture.emit(a); window.fixture.emit(b) }, [a, b])
  await select(a)
  await hasVersion(a, 2)
  await page.evaluate(([a, b]) => {
    window.fixture.hold(a); window.fixture.hold(b); window.fixture.emit(a)
  }, [a, b])
  await page.waitForFunction(call => window.fixture.pending(call), a)
  await select(b)
  await page.waitForFunction(call => window.fixture.pending(call), b)
  assert.equal(await panel.getByText(a + '-', {exact: false}).count(), 0,
    'the previous call is not shown while the selected call loads')
  await page.evaluate(call => window.fixture.release(call), b)
  await hasVersion(b, 3)
  await page.evaluate(async call => {
    window.fixture.release(call)
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
  }, a)
  await hasVersion(b, 3)
  await page.evaluate(call => { for (let i = 0; i < 50; i++) window.fixture.emit(call) }, b)
  await hasVersion(b, 53)
  await page.evaluate(call => window.fixture.emit(call), b)
  await hasVersion(b, 54)
  await panel.getByRole('button', {name: 'Close this call'}).click()

  const call = '44444444-4444-4444-8444-444444444444'
  const actions = []
  await page.route('**/api/staff/session', route => route.fulfill({json: {username: 'demo', role: 'receptionist'}}))
  await page.route('**/api/staff/active-calls', route => route.fulfill({json: [{call, language: 'en-IN', stage: 'Reception',
    patient: {id: 44, name: 'Leela Das', mrn: '2410044'}}]}))
  await page.reload()
  const row = page.locator('.calllist li').filter({hasText: 'Leela Das'})
  await row.waitFor()
  await page.route('**/api/staff/calls/*/supervision', route => {
    actions.push([route.request().url().split('/').at(-2), route.request().postDataJSON().mode])
    return route.fulfill({json: {call, token: 'mismatched', rtc_url: 'ws://127.0.0.1:1'}})
  })
  for (const [label, mode] of [['Listen', 'listen'], ['Join in', 'join'], ['Take over', 'takeover']]) {
    await row.getByRole('button', {name: label, exact: true}).click()
    await page.getByRole('alert').filter({hasText: 'This grant does not match the selected call'}).waitFor()
    assert.deepEqual(actions.at(-1), [call, mode])
    await page.getByRole('button', {name: 'Dismiss'}).click()
  }
  // A call of the new engine: what the caller asked for, and each request to the hospital with its own state.
  {
    const page = await browser.newPage()
    const journeyCall = 'eeeeeeee', at = new Date().toISOString()
    const told = call => ({call, at, endedAt: null, language: 'en', channel: 'web', patient: null, recorded: true, lines: [],
      summary: {wanted: 'Wants to book a visit.', did: [{text: 'Still talking', kind: 'quiet'}], now: 'Choosing a doctor', next: {text: 'Still on the line.', todo: false}}})
    const states = ['offered', 'sent', 'confirmed', 'rejected', 'unknown', 'expired', 'dropped']
    await page.addInitScript(() => sessionStorage.setItem('vocura.console.ticket', 'fixture-ticket'))
    await page.route('**/api/**', route => {
      const url = route.request().url()
      if (url.includes('/api/staff/events')) return route.fulfill({contentType: 'text/event-stream', body: ': open\n\n'})
      return route.fulfill({json: url.endsWith('/session') ? {username: 'desk', role: 'receptionist'}
        : url.includes('/api/staff/notices') ? {items: []}
      : url.endsWith('/api/staff/handoffs') ? [waiting(journeyCall), waiting('ffffffff')]
        : url.endsWith(journeyCall + '/transcript') ? {...told(journeyCall), actions: states.map(state => ({tool: 'book', state, at})), notes: [{person: 'mother', items: [
            {what: 'goal', value: 'Wants an appointment', replaced: true}, {what: 'department', value: 'Ophthalmology', replaced: false},
            {what: 'doctor', value: 'Dr Venkatanarasimharajuvaripeta Subramaniam-Krishnamoorthy', replaced: false}]}]}
        : url.endsWith('ffffffff/transcript') ? told('ffffffff')
        : /\/api\/staff\/calls(\?|$)/.test(url) ? {calls: [], next: null} : []})
    })
    await page.goto(server.resolvedUrls.local[0] + 'staff')
    const drawer = page.getByRole('complementary', {name: 'This call'})
    const opener = page.locator(`.hlist li[data-call="${journeyCall}"]`).getByRole('button', {name: /^Read the call/})
    await opener.focus()
    await page.keyboard.press('Enter')
    const requests = drawer.getByRole('region', {name: 'Requests to the hospital'}).locator('li')
    await requests.first().waitFor()
    await drawer.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished)))
    const words = await requests.locator('.tag').allTextContents()
    assert.equal(new Set(words).size, states.length, 'every state reads differently')
    assert.deepEqual(await requests.evaluateAll(rows => rows.filter(row => row.querySelector('.tag.live')).map(row => row.dataset.state)),
      ['confirmed'], 'only the hospital\u2019s yes looks like success')
    assert.equal(await drawer.getByRole('region', {name: 'What the caller told us'}).locator('.replaced').count(), 1)
    for (const width of [320, 390, 768, 1024, 1440]) {
      await page.setViewportSize({width, height: 860})
      const out = await drawer.evaluate(el => [...el.querySelectorAll('*')].filter(x => {
        const box = x.getBoundingClientRect()
        return box.width && !x.closest('.sr') && (box.right > innerWidth + 1 || box.left < -1)
      }).map(x => x.className || x.tagName))
      assert.deepEqual(out, [], 'call timeline at ' + width)
    }
    if (process.env.SHOT_DIR) await page.screenshot({path: process.env.SHOT_DIR + '/journey.png'})
    await page.keyboard.press('Escape')
    await drawer.waitFor({state: 'detached'})
    assert.ok(await opener.evaluate(el => el === document.activeElement), 'focus returns to the button that opened it')
    await page.locator('.hlist li[data-call="ffffffff"]').getByRole('button', {name: /^Read the call/}).click()
    await drawer.getByText('Wants to book a visit.').waitFor()
    assert.equal(await drawer.locator('.tl-actions, .call-notes').count(), 0, 'a call without a journey looks as before')
    await page.close()
  }
  console.log('PASS: requests offered, sent, confirmed, refused and unclear are told apart; calls without a journey look as before')
  console.log('PASS: every desk has the call controls; they target the selected call and reject mismatched grants')
  console.log('PASS: delayed selection, late response and refresh after the 50-event window')
} finally {
  await browser?.close()
  await server.close()
}
