// Run after npm run build in apps/web. Offline: vite preview plus synthetic /api responses, no LiveKit.
// Checks the pure call-state mapping, the idle caller page (language switch, single Start button, Hindi copy, no
// sideways scroll on a phone, nothing animating under reduced motion), and the in-call pieces rendered in a harness:
// the free times on offer (and the full-day waiting list note) and the visit slip with its waiting-list line.
// Set SHOTS=<dir> to also save screenshots.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)

// 1. Pure state mapping (orbState.ts has no imports, so Node loads it directly).
const o = await import(new URL('orbState.ts', web).href)
const base = {phase: 'connected', transfer: '', agentPresent: true, agentSpeaking: false}
assert.equal(o.callPhase(false, 'Ready to call'), 'idle')
assert.equal(o.callPhase(true, 'Joining reception…'), 'connecting')
assert.equal(o.callPhase(true, 'Microphone on · connected to room'), 'connected')
assert.equal(o.callPhase(false, 'Call ended'), 'ended')
assert.equal(o.callPhase(false, 'Error: Reception is unavailable'), 'failed')
assert.equal(o.deriveOrbState({...base, phase: 'idle'}), 'idle')
assert.equal(o.deriveOrbState({...base, phase: 'connecting'}), 'connecting')
assert.equal(o.deriveOrbState({...base, phase: 'ended'}), 'ended')
assert.equal(o.deriveOrbState({...base, phase: 'failed'}), 'ended')
for (const [attr, want] of [['listening', 'listening'], ['thinking', 'processing'], ['speaking', 'speaking'], ['initializing', 'connecting']])
  assert.equal(o.deriveOrbState({...base, agentAttribute: attr}), want, attr)
assert.equal(o.deriveOrbState(base), 'listening', 'agent present, no attribute, not speaking')
assert.equal(o.deriveOrbState({...base, agentPresent: false}), 'connecting', 'connected but no agent yet')
assert.equal(o.deriveOrbState({...base, agentPresent: false, agentSpeaking: true}), 'connecting', 'no agent participant, nothing to listen')
assert.equal(o.deriveOrbState({...base, agentPresent: false, transfer: 'Queued'}), 'staff-wait', 'staff beats a missing agent')
assert.equal(o.deriveOrbState({...base, agentPresent: false, transfer: 'Staff joined'}), 'staff-on', 'staff beats a missing agent')
assert.equal(o.deriveOrbState({...base, agentSpeaking: true}), 'speaking', 'no attribute, isSpeaking')
assert.equal(o.deriveOrbState({...base, agentAttribute: 'listening', agentSpeaking: true}), 'listening', 'attribute wins over isSpeaking')
for (const t of ['Queued', 'Accepted', 'Waiting for staff', 'Staff accepted', 'Connection lost'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-wait', t)
for (const t of ['Staff microphone connected', 'Staff joined'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-on', t)
assert.equal(o.deriveOrbState({...base, transfer: 'Resolved', agentAttribute: 'thinking'}), 'processing', 'Resolved returns to agent state')
assert.equal(o.deriveOrbState({...base, phase: 'connecting', transfer: 'Queued'}), 'connecting', 'transfer ignored before connect')
assert.notEqual(o.orbText('en', 'idle').label, o.orbText('hi', 'idle').label)
assert.equal(o.identityChipText('en', null), 'not checked')
assert.equal(o.orbText('en', 'staff-wait', 'Connection lost').label, 'Staff connection lost')
console.log('PASS: orb state mapping')

// 2. The built page, idle.
const requireWeb = createRequire(new URL('package.json', web))
const {preview, createServer} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error', build: {outDir: process.env.VOCURA_TEST_WEB || 'dist'}, preview: {host: '127.0.0.1', port: 0}})
const shots = process.env.SHOTS
const api = route => {
  const url = route.request().url()
  return route.fulfill({json: url.endsWith('/api/hospital') ? {name: 'Nivara Hospital', name_hi: 'निवारा अस्पताल', connected: true} : []})
}
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage({viewport: {width: 1440, height: 900}})
  await page.route('**/api/**', api)
  await page.goto(server.resolvedUrls.local[0])
  await page.getByRole('heading', {level: 1, name: 'Talk to Nivara Hospital'}).waitFor()
  const languages = page.getByRole('radiogroup', {name: /Call language/})
  assert.deepEqual(await languages.getByRole('radio').evaluateAll(list => list.map(x => x.value)), ['en-IN', 'hi-IN'])
  assert.equal(await page.getByRole('radio', {name: 'English'}).isChecked(), true)
  assert.equal(await page.getByRole('button', {name: 'Call reception'}).count(), 1)
  assert.equal(await page.locator('.headline').textContent(), 'Ready when you are')
  // Before a call: what the line can do with something to say for each, what to keep ready, that the receptionist
  // is automated, and that this line is not for emergencies.
  assert.ok(await page.getByRole('region', {name: 'What do you need?'}).getByRole('button').count() >= 4)
  assert.match(await page.locator('.ready').textContent(), /patient ID.*First visit/)
  assert.doesNotMatch(await page.locator('.ready').textContent(), /date of birth/)
  assert.match(await page.locator('.pre-notes').textContent(), /automated receptionist.*staff.*may listen/)
  assert.match(await page.locator('.emergency-band').textContent(), /Call 112/)
  assert.equal(await page.locator('.slip').count(), 0, 'no empty visit slip before a call')
  assert.equal(await page.locator('.identify').count(), 0, 'connected to the hospital: callers identify by voice, no form')
  assert.equal(await page.getByRole('heading', {name: 'Free times'}).count(), 0, 'no free times before a call')
  assert.match(await page.title(), /Nivara Hospital/)
  if (shots) await page.screenshot({path: shots + '/caller-idle-1440.png'})

  await page.getByText('हिन्दी', {exact: true}).click()
  await page.getByRole('heading', {level: 1, name: 'निवारा अस्पताल से बात करें'}).waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.lang), 'hi')
  assert.equal(await page.getByRole('button', {name: 'रिसेप्शन को कॉल करें'}).count(), 1)
  assert.equal(await page.locator('.headline').textContent(), 'जब चाहें, शुरू करें')
  assert.match(await page.locator('.emergency-band').textContent(), /112/)
  await page.setViewportSize({width:320,height:568})
  await page.evaluate(() => document.fonts.ready)
  const startBox = await page.locator('#start-voice').boundingBox()
  assert.ok(startBox && startBox.y + startBox.height <= 568, 'Hindi call action fits on a small phone')
  for (const width of [320, 390]) {
    await page.setViewportSize({width, height: 700})
    await page.locator('.emergency-band').getByText('इमरजेंसी विभाग').waitFor({timeout: 3000})
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no sideways scroll at ' + width)
  }
  await page.setViewportSize({width:1440,height:900})
  await page.getByText('English', {exact: true}).click()
  await page.getByRole('heading', {level: 1, name: 'Talk to Nivara Hospital'}).waitFor()
  console.log('PASS: idle caller page: what the line can do, AI disclosure, 112 notice, language switch, Hindi copy')

  await page.emulateMedia({reducedMotion: 'reduce'})
  await page.reload()
  await page.getByRole('heading', {level: 1, name: 'Talk to Nivara Hospital'}).waitFor()
  assert.equal(await page.evaluate(() => document.getAnimations().filter(a => a.playState === 'running').length), 0,
    'nothing animates under reduced motion')
  await page.setViewportSize({width: 390, height: 844})
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no sideways scroll at 390')
  if (shots) await page.screenshot({path: shots + '/caller-idle-390.png', fullPage: true})
  console.log('PASS: reduced motion leaves nothing running; no sideways scroll at 390')

  // Every line busy: the caller waits in line with a place, a rough wait and the emergency number, and can leave.
  {
    const line = await browser.newPage({viewport: {width: 1440, height: 900}})
    const asks = [{waiting: true, position: 1, minutes: 1}, {ended: true, reason: 'expired'}]
    let ended = 0
    await line.route('**/api/**', route => {
      const url = route.request().url()
      if (url.endsWith('/api/calls')) return route.fulfill({json: {call: 'c-1', close_secret: 's', queued: true, position: 2, minutes: 3}})
      if (url.endsWith('/api/calls/c-1/wait')) return route.fulfill({json: asks.shift() ?? {ended: true, reason: 'expired'}})
      if (url.endsWith('/api/calls/c-1/end')) { ended++; return route.fulfill({json: {ended: true}}) }
      return api(route)
    })
    await line.goto(server.resolvedUrls.local[0])
    await line.getByRole('button', {name: 'Call reception'}).click()
    await line.getByText('You’re in the queue').first().waitFor()
    const focused = () => line.evaluate(() => document.activeElement.id || document.activeElement.className || document.activeElement.tagName)
    assert.equal(await focused(), 'headline', 'the keyboard follows into the call')
    assert.match(await line.locator('.helper').textContent(), /number 2 in line, about 3 minutes/)
    assert.match(await line.getByRole('status').first().textContent(), /in the queue.*number 2 in line/)
    assert.match(await line.locator('.emergency-band').textContent(), /call 112/i)
    assert.equal(await line.getByRole('button', {name: 'Leave the queue'}).count(), 1)
    await line.locator('.helper').getByText(/number 1 in line, about 1 minute\./).waitFor({timeout: 8000})
    if (shots) await line.screenshot({path: shots + '/caller-waiting-1440.png'})
    await line.getByText('The lines are still busy. Try again in a few minutes.').last().waitFor({timeout: 8000})
    assert.equal(await line.getByRole('button', {name: /Call (again|reception)/}).count(), 1, 'can try again')
    assert.equal(await focused(), 'start-voice', 'and back out of it')
    await line.close()
    console.log('PASS: waiting in line shows the place, the wait, 112, and a clear end when lines stay busy')
  }

  // 3. In-call pieces in a throwaway dev server: the free times on offer and the visit slip.
  const harnessDir = fileURLToPath(new URL('harness/', import.meta.url))
  const alias = ['react', 'react/jsx-runtime', 'react/jsx-dev-runtime', 'react-dom', 'react-dom/client']
    .map(name => ({find: new RegExp('^' + name + '$'), replacement: requireWeb.resolve(name)}))
  const dev = await createServer({root: harnessDir, configFile: false, logLevel: 'error', cacheDir: fileURLToPath(new URL('node_modules/.vite-harness', import.meta.url)),
    esbuild: {jsx: 'automatic'}, resolve: {alias}, server: {host: '127.0.0.1', port: 0, fs: {allow: [fileURLToPath(new URL('../../', import.meta.url))]}}})
  await dev.listen()
  try {
    const call = await browser.newPage({viewport: {width: 1440, height: 900}})
    call.on('pageerror', e => console.log('page error', String(e).slice(0, 300)))
    await call.goto(dev.resolvedUrls.local[0])
    await call.waitForFunction(() => typeof window.show === 'function')
    const picks = []
    await call.route('**/api/calls/fixture/text', route => {
      picks.push(route.request().postDataJSON().text)
      return route.fulfill({json: {reply: 'Choose a time'}})
    })
    const selection = {kind: 'doctor', names: ['Dr Neha Shah', 'Dr Arjun Mehta']}
    await call.evaluate(selection => window.show({progress: {selection}}), selection)
    await call.getByRole('button', {name: 'Dr Arjun Mehta'}).click()
    await call.getByRole('button', {name: 'Earliest available'}).click()
    await call.waitForFunction(() => !document.querySelector('.assist-actions button:disabled'))
    assert.deepEqual(picks, ['Dr Arjun Mehta', 'earliest'])
    const base = {department: 'Ophthalmology', doctor: 'Dr Neha Shah', location: 'First floor, Block B', day: null, full: false, waitingFor: null}
    const slots = ['2026-12-21T09:30:00', '2026-12-21T10:00:00', '2026-12-21T11:30:00', '2026-12-22T09:30:00']
    const progress = {clinic: 'Ophthalmology · Dr Neha Shah', intake: null, offer: slots[0], booking: null, change: null}
    await call.evaluate(p => window.show(p), {times: {...base, slots, offer: slots[0], options: slots.slice(0, 3)}, progress})
    const times = call.getByRole('region', {name: 'Free times'})
    await times.waitFor()
    assert.match(await times.textContent(), /Dr Neha Shah, Ophthalmology, First floor, Block B/)
    assert.equal(await times.locator('h3').count(), 1, 'the times on offer first')
    await times.getByRole('button', {name: /More times/}).click()
    assert.equal(await times.locator('h3').count(), 2, 'grouped by day')
    assert.deepEqual(await times.locator('li small').allTextContents(), ['On offer'])
    await times.getByRole('button', {name: /11:30/}).click()
    assert.equal(await call.evaluate(() => window.picked), 'Monday 21 December at 11:30 AM', 'a pressed time is said, not booked')
    assert.equal(await times.locator('button.on').count(), 1)
    assert.match(await times.locator('.times-hint').textContent(), /say, or tap, the one/)
    assert.equal(await call.locator('.slip-offer').count(), 1, 'the slip shows the time on offer too')
    if (shots) await call.screenshot({path: shots + '/caller-times-1440.png'})

    // A time picked before the caller's details are taken stays on the screen, marked, until reception offers it.
    for (const [lang, choice, hint] of [['en', 'Your choice', /We have your time/], ['hi', 'आपकी पसंद', /नोट हो गया/]]) {
      await call.evaluate(p => window.show(p), {times: {...base, slots, offer: null, options: [], noted: slots[3]}, progress: {...progress, offer: null}, lang})
      await call.locator('.times small', {hasText: choice}).waitFor()
      assert.equal(await call.locator('.times button.on').count(), 1)
      assert.match(await call.locator('.times-hint').textContent(), hint)
      if (shots && lang === 'en') await call.screenshot({path: shots + '/caller-noted.png'})
    }

    // Reception that has not said it takes taps: the same times as plain text, and no word of tapping.
    for (const lang of ['en', 'hi']) {
      await call.evaluate(p => window.show(p), {times: {...base, slots, offer: slots[0], options: slots.slice(0, 3)}, progress, lang, taps: false})
      await call.locator('.times span.slot').first().waitFor()
      assert.equal(await call.locator('.times li button').count(), 0, 'a tap that nobody hears is not offered')
      assert.doesNotMatch(await call.locator('.times').textContent(), /\btap\b|दबाएँ/)
    }

    // The day asked for is full: the note explains the waiting list, and the slip shows it once booked.
    await call.evaluate(p => window.show(p), {times: {...base, day: '2026-12-19', full: true, slots: slots.slice(3), offer: slots[3], options: [slots[3]]}, progress})
    await times.locator('.times-full').waitFor()
    assert.match(await times.locator('.times-full').textContent(), /is full\. .*waiting list/)
    assert.match(await times.locator('.times-hint').textContent(), /another day|say or tap/)
    const booked = {...progress, offer: null, times: null, booking: {reference: 'APT-118', slot: slots[3], cancelled: false, visitType: null, clinic: progress.clinic, patient: null},
      waiting: {day: '2026-12-19', status: 'waiting', movedTo: null}}
    await call.evaluate(p => window.show(p), {progress: booked})
    await call.locator('.slip-wait').waitFor()
    assert.match(await call.locator('.slip-wait').textContent(), /Waiting list.*moved automatically/)
    // Two visits on one call: both are on the slip, each with whose it is and its own reference.
    const earlier = [{reference: 'APT-117', slot: slots[0], clinic: 'Ophthalmology · Dr Neha Shah', name: 'Asha'}]
    await call.evaluate(p => window.show(p), {progress: {...booked, waiting: null, booking: null, earlier}})
    await call.getByText('Already booked on this call').waitFor()
    await call.locator('.slip-earlier li').filter({hasText: 'Asha'}).filter({hasText: 'Dr Neha Shah'}).waitFor()
    await call.evaluate(p => window.show(p), {progress: {...booked, waiting: null, booking: {...booked.booking, name: 'Rohan'}, earlier}})
    await call.getByText('Also booked on this call').waitFor()
    await call.getByText('APT-117').waitFor()
    await call.getByText('APT-118').waitFor()
    await call.getByText('Rohan').waitFor()
    await call.setViewportSize({width: 390, height: 844})
    assert.equal(await call.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no sideways scroll with two visits')
    if (process.env.SHOTS) await call.screenshot({path: process.env.SHOTS + '/two-visits.png', fullPage: true})
    await call.evaluate(p => window.show(p), {progress: {...booked, waiting: {...booked.waiting, status: 'moved', movedTo: '2026-12-19T10:00:00'}}})
    await call.locator('.slip-wait.is-moved').waitFor()

    // Hindi, and a phone-width screen.
    await call.setViewportSize({width: 390, height: 844})
    await call.evaluate(p => window.show(p), {lang: 'hi', times: {...base, slots, offer: slots[0], options: slots.slice(0, 3)}, progress})
    await call.getByRole('region', {name: 'खाली समय'}).waitFor()
    assert.deepEqual(await call.locator('li small').allTextContents(), ['प्रस्तावित'])
    assert.equal(await call.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no sideways scroll at 390')
    if (shots) await call.screenshot({path: shots + '/caller-times-hi-390.png', fullPage: true})
    console.log('PASS: free times on offer, full-day waiting list note, slip waiting-list line, Hindi at 390')
  } finally { await dev.close() }
} finally {
  await browser?.close()
  await new Promise(done => server.httpServer.close(done))
}
