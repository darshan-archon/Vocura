// Offline check of the triage nurse queue. Builds apps/web into a temp folder with livekit-client aliased to
// fixtures/livekit-stub.mjs (no LiveKit server needed), serves it with vite preview and routes the API with page.route
// fixtures for a triage_nurse session. Run from tests/browser: node nurse-queue.mjs  (no prior build needed).
// Covers: queue card content, no banner on first load, new-urgent banner + title flash + tone, Flash/Sound persistence,
// reduced motion, accept 409 alert, joined on-call bar (mute, leave), reconnecting and Connection lost variants,
// and 44px / 60px targets. Set SHOT_DIR to also write screenshots at 1440 and 548 px wide.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const requireWeb = createRequire(new URL('package.json', web))
const vite = await import(pathToFileURL(requireWeb.resolve('vite')).href)
// Note: configFile:false below skips vite.config.js (dev-server settings only); add any future build plugin here too.
const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'vocura-nurse-'))
await vite.build({root: fileURLToPath(web), configFile: false, logLevel: 'error',
  resolve: {alias: {'livekit-client': fileURLToPath(new URL('fixtures/livekit-stub.mjs', import.meta.url))}},
  build: {outDir, emptyOutDir: true}})
const server = await vite.preview({root: fileURLToPath(web), configFile: false, logLevel: 'error',
  build: {outDir}, preview: {host: '127.0.0.1', port: 0}})
const shots = process.env.SHOT_DIR
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage({viewport: {width: 1280, height: 900}})
  const A = 'aaaaaaaa-0000-4000-8000-00000000000a'  // urgent, on screen from the start; the call this nurse joins
  const R = 'eeeeeeee-0000-4000-8000-00000000000e'  // needs review
  const B = 'bbbbbbbb-0000-4000-8000-00000000000b'  // urgent, arrives later
  const C = 'cccccccc-0000-4000-8000-00000000000c'  // urgent, accept is refused with 409
  const D = 'dddddddd-0000-4000-8000-00000000000d'  // urgent, arrives under reduced motion
  const F = 'ffffffff-0000-4000-8000-00000000000f'  // urgent, arrives once sound has been unlocked
  const N = '99999999-0000-4000-8000-000000000009'  // non-urgent, arrives to check the polite announcement
  const S = '88888888-0000-4000-8000-000000000008'  // already accepted by this nurse: shows the outcome form
  const ago = seconds => new Date(Date.now() - seconds * 1000).toISOString()
  const make = (call, urgency, reason, since, extra = {}) => ({call, reason, state: 'Waiting for triage nurse', urgency,
    summary: 'Caller reported chest tightness while booking a visit.', owner: null, context: {Language: 'Hindi', Caller: 'Not yet verified'},
    assignedNurse: 'Nurse Priya', destination: 'Triage nurse', canAccept: true, canResolve: false,
    history: [{kind: 'requested', at: ago(since), detail: {}}, {kind: 'alerted', at: ago(since - 1), detail: {}}], ...extra})
  let queue = [make(A, 'Urgent', 'Urgency or distress', 74, {context: {Language: 'Hindi', Caller: 'Verified', 'Caller role': 'Patient', 'Authorized access': 'Full record', 'Was doing': 'Booking a visit'}}), make(R, 'Needs review', 'Caller asked for a person', 400)]
  let polls = 0
  const accepts = []
  const resolves = []
  const grant = call => 'x.' + Buffer.from(JSON.stringify({video: {room: call}})).toString('base64url') + '.y'
  const json = (route, body, status = 200) => route.fulfill({status, json: body})
  await page.route('**/api/**', route => json(route, []))
  await page.route('**/api/staff/session', route => json(route, {username: 'nurse.priya', role: 'triage_nurse'}))
  await page.route('**/api/staff/handoffs', route => { polls++; return json(route, queue) })
  await page.route('**/api/staff/handoffs/*/accept', route => {
    const call = route.request().url().split('/').at(-2)
    accepts.push(call)
    return call === C ? json(route, {detail: 'Another nurse has already accepted this call'}, 409)
      : json(route, {token: grant(call), rtc_url: 'ws://livekit.invalid', call})
  })
  await page.route('**/api/staff/handoffs/*/resolve', route => {
    resolves.push({call: route.request().url().split('/').at(-2), body: route.request().postDataJSON()})
    queue = queue.filter(item => item.call !== resolves.at(-1).call)
    return json(route, {})
  })
  await page.addInitScript(() => {
    // Count WebAudio use; a tone is one oscillator.
    window.__audio = {contexts: 0, oscillators: 0}
    window.__gesture = false  // per document, unlike navigator.userActivation which Chrome keeps across same-origin loads
    for (const type of ['pointerdown', 'keydown']) addEventListener(type, () => { window.__gesture = true }, true)
    window.AudioContext = class {
      // Like Chrome's autoplay policy: a context only runs once the document has had a user gesture.
      constructor() { window.__audio.contexts++; this.currentTime = 0; this.destination = {}; this.state = window.__gesture ? 'running' : 'suspended' }
      resume() { if (window.__gesture) this.state = 'running'; return Promise.resolve() }
      createGain() { const param = {setValueAtTime() {}, exponentialRampToValueAtTime() {}}; return {gain: param, connect: node => node} }
      createOscillator() { window.__audio.oscillators++; return {frequency: {}, connect: node => node, start() {}, stop() {}} }
    }
  })
  const shot = async name => {
    if (!shots) return
    for (const width of [1440, 548]) {
      await page.setViewportSize({width, height: width > 1000 ? 900 : 1100})
      await page.screenshot({path: `${shots}/${name}-${width}.png`})
    }
    await page.setViewportSize({width: 1280, height: 900})
  }
  const card = id => page.locator(`li[data-call="${id}"]`)
  const banner = page.getByRole('alert').filter({hasText: 'New urgent caller waiting'})
  const flashToggle = page.getByLabel('Flash alerts')
  const soundToggle = page.getByLabel('Sound alerts')
  const bar = page.getByRole('region', {name: 'Your call connection'})
  const nextPoll = async () => { const from = polls; while (polls < from + 2) await page.waitForTimeout(100) }
  const open = async () => {
    await page.goto('about:blank')
    await page.goto(server.resolvedUrls.local[0] + 'staff')
    await page.getByRole('heading', {name: 'My triage queue'}).waitFor()
  }

  // ---- first load: card content, no banner ----
  await open()
  const urgent = card(A)
  await urgent.waitFor()
  assert.equal(await urgent.getAttribute('data-stage'), 'Alert delivered')
  assert.equal(await urgent.locator('.nband').getByText('Urgent', {exact: true}).count(), 1, 'urgent text')
  assert.equal(await urgent.locator('.nband svg.i').count(), 1, 'urgent icon next to the text')
  assert.equal(await page.getByRole('heading', {level: 1}).count(), 1, 'one h1')
  assert.equal(await page.getByRole('heading', {level: 1}).textContent(), 'My triage queue')
  assert.equal(await page.getByText('Triage nurse dashboard').count(), 0, 'no second page title')
  await page.getByText('nurse.priya. Urgent callers appear here first and stay in order while you work.').waitFor()
  assert.equal(await page.locator('.n-top').getByLabel('Flash alerts').count(), 1, 'toggles live in the header slot')
  const timer = urgent.locator('.nband .t')
  assert.match(await timer.textContent(), /^Waiting \d+:\d\d$/, 'timer starts from the first history timestamp')
  const first = await timer.textContent()
  await page.waitForFunction(([id, before]) => document.querySelector(`li[data-call="${id}"] .nband .t`).textContent !== before, [A, first])
  await urgent.getByText('Urgency or distress').waitFor()
  await urgent.getByText('Caller reported chest tightness').waitFor()
  await urgent.getByText('Hindi', {exact: true}).waitFor()
  assert.equal(await urgent.locator('.nband .cid').textContent(), 'aaaaaaaa', 'call id sits in the band')
  assert.deepEqual(await urgent.locator('dl > div dt').allTextContents(), ['Language', 'Caller', 'Caller role', 'Authorized access', 'Was doing'], 'all five context entries are shown')
  assert.equal(await urgent.getByText('Routed to').count(), 0, 'no redundant Routed to on the nurse queue')
  assert.equal(await urgent.locator('.stepper .sr', {hasText: 'Pending: '}).count(), 3, 'pending steps are named')
  await urgent.getByRole('status', {name: 'Takeover progress'}).getByText('Alert delivered').waitFor()
  await urgent.getByRole('button', {name: 'Accept and join'}).waitFor()
  assert.equal(await card(R).locator('.nband').getByText('Needs review', {exact: true}).count(), 1)
  await nextPoll()
  assert.equal(await banner.count(), 0, 'the first load raises no banner')
  console.log('PASS: queue card shows Urgent text and icon, a ticking timer, context, stepper and Accept and join; first load raised no banner')
  await shot('t4-queue')

  // ---- new urgent call: banner, title flash, tone ----
  const original = await page.title()
  assert.equal(await flashToggle.isChecked(), true, 'Flash alerts defaults on')
  assert.equal(await soundToggle.isChecked(), false, 'Sound alerts defaults off')
  queue = [make(B, 'Urgent', 'Urgency or distress', 2), ...queue]
  await banner.waitFor()
  await page.waitForFunction(() => document.title.includes('Urgent caller waiting'))
  assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('.alert-banner')).animationName), 'n-flash', 'banner pulses')
  assert.equal(await page.evaluate(() => window.__audio.oscillators), 0, 'no tone while Sound is off')
  assert.equal(await card(B).getAttribute('data-stage'), 'Alert delivered')
  // one announcement: the banner is the only assertive/alert message for a new urgent caller
  assert.equal(await banner.count(), 1)
  assert.equal(await page.locator('[aria-live=assertive]').count(), 0, "Handoffs' assertive region is not rendered for the nurse")
  assert.equal(await page.getByRole('alert').filter({hasText: /urgent/i}).count(), 1, 'a single urgent alert')
  await shot('t4-banner')
  await page.waitForFunction(orig => document.title === orig, original, {timeout: 12000})
  console.log('PASS: a new urgent call shows the alert banner (the single announcement) and flashes the title for about 6 s, then restores it')
  await page.getByRole('button', {name: 'Dismiss'}).click()
  await banner.waitFor({state: 'detached'})

  // ---- a new non-urgent call is announced politely, with no banner ----
  queue = [...queue, make(N, 'Routine', 'Callback request', 30)]
  await page.locator('[aria-live=polite]').filter({hasText: 'New handoff: Callback request'}).waitFor()
  assert.equal(await banner.count(), 0, 'a routine call raises no banner')
  console.log('PASS: a non-urgent new call keeps the polite announcement and raises no banner')
  queue = queue.filter(item => item.call !== N)

  // ---- outcome form goes through Handoffs' one resolve() ----
  queue = [...queue, make(S, 'Routine', 'Outcome pending', 600, {canAccept: false, canResolve: true, state: 'Nurse accepted'})]
  await card(S).waitFor()
  await card(S).getByLabel('Outcome').fill('Advised to attend today')
  await card(S).getByRole('button', {name: 'Complete handoff'}).click()
  await card(S).waitFor({state: 'detached'})
  assert.deepEqual(resolves, [{call: S, body: {note: 'Advised to attend today'}}])
  console.log('PASS: the outcome form posts through the shared resolve() and removes the card')

  // ---- toggles persist across a reload; a reload raises no banner ----
  await flashToggle.uncheck()
  await soundToggle.check()
  assert.ok(await page.evaluate(() => window.__audio.contexts) >= 1, 'the AudioContext is created from the toggle click')
  await open()
  await card(B).waitFor()
  assert.equal(await flashToggle.isChecked(), false, 'Flash setting persisted')
  assert.equal(await soundToggle.isChecked(), true, 'Sound setting persisted')
  assert.deepEqual(await page.evaluate(() => [localStorage.getItem('vocura.nurse.flash'), localStorage.getItem('vocura.nurse.sound')]), ['false', 'true'])
  await nextPoll()
  assert.equal(await banner.count(), 0, 'reload raises no banner')
  console.log('PASS: Flash and Sound settings persist across a reload (vocura.nurse.flash / vocura.nurse.sound)')

  // ---- sound persisted on but locked after a reload: hint, no tone, then a click unlocks it ----
  assert.equal(await page.evaluate(() => window.__gesture), false, 'the reloaded document has had no gesture')
  await page.getByText('Click anywhere to enable sound').waitFor()
  const title = await page.title()
  queue = [make(C, 'Urgent', 'Urgency or distress', 1), ...queue]
  await banner.waitFor()
  await page.waitForTimeout(500)
  assert.equal(await page.evaluate(() => window.__audio.oscillators), 0, 'no tone is scheduled while the context is suspended')
  assert.equal(await page.title(), title, 'no title flash with Flash off')
  assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('.alert-banner')).animationName), 'none', 'no pulse with Flash off')
  await page.getByRole('heading', {level: 1}).click()
  await page.getByText('Click anywhere to enable sound').waitFor({state: 'detached'})
  assert.equal(await page.evaluate(() => window.__audio.oscillators), 0, 'unlocking plays nothing late')
  queue = [make(F, 'Urgent', 'Urgency or distress', 1), ...queue]
  await page.waitForFunction(() => window.__audio.oscillators === 1)
  queue = queue.filter(item => item.call !== F)
  console.log('PASS: with Sound persisted on after a reload a hint shows and no tone fires until a click unlocks audio; Flash off drops the pulse and title flash')

  // ---- reduced motion: no pulse, banner and title remain ----
  await flashToggle.check()
  await page.emulateMedia({reducedMotion: 'reduce'})
  queue = [make(D, 'Urgent', 'Urgency or distress', 1), ...queue]
  await page.waitForFunction(() => document.title.includes('Urgent caller waiting'))
  await banner.waitFor()
  assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('.alert-banner')).animationName), 'none', 'no pulse under reduced motion')
  await page.emulateMedia({reducedMotion: 'no-preference'})
  console.log('PASS: reduced motion keeps the banner and the title change but drops the pulse')
  queue = queue.filter(item => item.call !== D && item.call !== B)

  // ---- accept 409: alert text, failed step ----
  await page.getByRole('button', {name: 'Dismiss'}).first().click()
  await card(C).getByRole('button', {name: 'Accept and join'}).click()
  await page.getByRole('alert').filter({hasText: 'Another nurse has already accepted this call'}).waitFor()
  assert.equal(await card(C).getAttribute('data-stage'), 'Failed or timed out')
  assert.equal(await card(C).locator('.stepper .bad').textContent().then(text => text.includes('Failed or timed out')), true)
  assert.equal(await card(C).locator('.why').textContent(), 'Last attempt: Another nurse has already accepted this call')
  assert.deepEqual(accepts, [C])
  await shot('t4-409')
  await page.locator('.conn-alert').getByRole('button', {name: 'Dismiss'}).click()
  console.log('PASS: accept 409 shows the server detail as an alert and marks the card Failed or timed out')
  queue = queue.filter(item => item.call !== C)

  // ---- joined: on-call bar, mic toggle, targets ----
  await card(A).getByRole('button', {name: 'Accept and join'}).click()
  await bar.waitFor()
  const status = bar.getByRole('status')
  await page.waitForFunction(() => document.querySelector('.connbar small')?.textContent?.startsWith('Connected for takeover'))
  queue = queue.map(item => item.call === A ? {...item, state: 'Triage nurse joined', history: [...item.history,
    {kind: 'accepted', at: ago(5), detail: {}}, {kind: 'joined', at: ago(3), detail: {}}]} : item)
  await page.waitForFunction(id => document.querySelector(`li[data-call="${id}"]`)?.dataset.stage === 'Joined', A)
  assert.equal(await bar.evaluate(node => node.className.includes('lost')), false)
  assert.equal(await card(A).locator('.nband .t').count(), 0, 'the waiting timer is gone once Joined')
  await bar.getByRole('button', {name: 'Mute staff microphone'}).click()
  await bar.getByRole('button', {name: 'Enable staff microphone'}).waitFor()
  await bar.getByRole('button', {name: 'Enable staff microphone'}).click()
  await bar.getByRole('button', {name: 'Mute staff microphone'}).waitFor()
  assert.ok(await card(R).getByRole('button', {name: 'Accept and join'}).isDisabled(), 'other accepts are disabled while on a call')
  console.log('PASS: joined bar shows the connection state, Mute/Enable staff microphone and Leave staff call')
  await shot('t4-joined')

  // ---- target sizes ----
  const small = await page.evaluate(() => [...document.querySelectorAll('button,input:not([type=checkbox]),label.toggle')]
    .filter(node => node.getClientRects().length)
    .map(node => [node.textContent.trim() || node.name || node.className, Math.round(node.getBoundingClientRect().height)])
    .filter(([, height]) => height < 44))
  assert.deepEqual(small, [], 'every control is at least 44px tall')
  const accept = await card(R).getByRole('button', {name: 'Accept and join'}).boundingBox()
  assert.equal(Math.round(accept.height), 60, 'Accept and join is 60px tall')
  console.log('PASS: every control is at least 44px tall; Accept and join is 60px')

  // ---- reconnecting and Connection lost ----
  await page.evaluate(() => window.__room.emit('reconnecting'))
  await page.waitForFunction(() => document.querySelector('.connbar small')?.textContent?.startsWith('Reconnecting'))
  assert.ok(await bar.evaluate(node => !node.classList.contains('lost') && node.querySelector('.mini-orb.spin')), 'Reconnecting spins the orb and is not the lost variant')
  await shot('t4-reconnecting')
  await page.evaluate(() => window.__room.emit('reconnected'))
  await page.waitForFunction(() => !document.querySelector('.connbar').classList.contains('lost'))
  queue = queue.map(item => item.call === A ? {...item, history: [...item.history, {kind: 'connection_lost', at: ago(1), detail: {}}]} : item)
  await page.waitForFunction(id => document.querySelector(`li[data-call="${id}"]`)?.dataset.stage === 'Connection lost', A)
  assert.ok(await bar.evaluate(node => node.classList.contains('lost')), 'the Connection lost stage uses the lost variant')
  assert.match(await card(A).locator('.stepper .bad').textContent(), /Connection lost/)
  assert.equal(await bar.getByRole('status').textContent(), 'Caller connection lost · aaaaaaaa', 'the bar says so in text')
  assert.equal(await bar.locator('small svg.i').count(), 1, 'with an alert icon')
  await shot('t4-lost-stage')
  console.log('PASS: Reconnecting spins the orb; the Connection lost stage shows the dark-red lost bar and a red stepper step')

  // ---- leave ----
  await bar.getByRole('button', {name: 'Leave staff call'}).click()
  await status.filter({hasText: 'Disconnected'}).waitFor()
  assert.ok(await bar.evaluate(node => node.classList.contains('lost')))
  console.log('PASS: Leave staff call disconnects and the bar reports Disconnected')
} finally {
  await browser?.close()
  await server.close()
  fs.rmSync(outDir, {recursive: true, force: true})
}
