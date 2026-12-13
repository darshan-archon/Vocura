// Run after npm run build in apps/web. Offline: vite preview plus synthetic /api responses, no LiveKit.
// Checks the pure orb-state mapping, the idle patient screen, the language control, the single Start button,
// Hindi orb copy, and that reduced motion leaves no running animation on the orb.
// Set SHOTS=<dir> to also save screenshots (idle and reduced-motion at 1440 and 548 wide).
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
assert.equal(o.deriveOrbState({...base, agentPresent: false, transfer: 'Triage nurse joined'}), 'staff-on', 'staff beats a missing agent')
assert.equal(o.deriveOrbState({...base, agentSpeaking: true}), 'speaking', 'no attribute, isSpeaking')
assert.equal(o.deriveOrbState({...base, agentAttribute: 'listening', agentSpeaking: true}), 'listening', 'attribute wins over isSpeaking')
for (const t of ['Queued', 'Accepted', 'Waiting for triage nurse', 'Nurse accepted', 'Fallback open', 'Supervisor accepted', 'Connection lost'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-wait', t)
for (const t of ['Staff microphone connected', 'Triage nurse joined', 'Supervisor joined'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-on', t)
assert.equal(o.deriveOrbState({...base, transfer: 'Resolved', agentAttribute: 'thinking'}), 'processing', 'Resolved returns to agent state')
assert.equal(o.deriveOrbState({...base, phase: 'connecting', transfer: 'Queued'}), 'connecting', 'transfer ignored before connect')
assert.notEqual(o.orbText('en', 'idle').label, o.orbText('hi', 'idle').label)
assert.equal(o.identityChipText('en', null), 'not checked')
assert.equal(o.orbText('en', 'staff-wait', 'Connection lost').label, 'Staff connection lost')
console.log('PASS: orb state mapping')

// 2. The built screen.
const requireWeb = createRequire(new URL('package.json', web))
const {preview} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error', preview: {host: '127.0.0.1', port: 0}})
const shots = process.env.SHOTS
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage({viewport: {width: 1440, height: 900}})
  await page.route('**/api/**', route => route.fulfill({json: route.request().url().endsWith('/delivery') ? {channel: 'demo'} : []}))
  const orbAnimations = () => page.evaluate(() => document.getAnimations()
    .filter(a => a.playState === 'running' && a.effect?.target?.closest?.('.orb-wrap')).length)
  await page.goto(server.resolvedUrls.local[0])
  await page.getByRole('heading', {level: 1, name: 'Talk to reception'}).waitFor()

  const language = page.getByLabel('Call language')
  assert.equal(await language.evaluate(el => el.tagName), 'SELECT')
  assert.deepEqual(await language.locator('option').evaluateAll(list => list.map(x => x.value)), ['en-IN', 'hi-IN'])
  assert.equal(await page.getByRole('button', {name: 'Start voice call'}).count(), 1)
  assert.equal(await page.locator('.orb-wrap').getAttribute('data-state'), 'idle')
  assert.equal(await page.locator('#patient-identity').count(), 1)
  const label = () => page.locator('.orb-state').textContent()
  assert.equal(await label(), 'Ready when you are')
  assert.ok(await orbAnimations() > 0, 'idle orb breathes when motion is allowed')
  const clear = () => page.evaluate(() => {
    const bar = document.querySelector('.callbar').getBoundingClientRect().top
    const last = Math.max(...[...document.querySelectorAll('.p-stage > *, .side > *')].map(el => el.getBoundingClientRect().bottom))
    return bar - last
  })
  assert.ok(await clear() >= 0, 'idle content clears the call bar at 1440x900 without scrolling: ' + await clear())
  if (shots) await page.screenshot({path: shots + '/patient-idle-1440.png'})

  await language.selectOption('hi-IN')
  assert.equal(await label(), 'कॉल के लिए तैयार')
  assert.equal(await page.locator('.screen-patient').getAttribute('lang'), 'hi')
  assert.equal(await page.getByRole('button', {name: 'कॉल शुरू करें'}).count(), 1)
  await language.selectOption('en-IN')
  assert.equal(await label(), 'Ready when you are')
  console.log('PASS: idle screen, language select, single Start button, Hindi orb label')

  await page.emulateMedia({reducedMotion: 'reduce'})
  assert.equal(await orbAnimations(), 0, 'no running animation on the orb under reduced motion')
  assert.equal(await page.evaluate(() => document.getAnimations().filter(a => a.playState === 'running').length), 0)
  if (shots) await page.screenshot({path: shots + '/patient-reduced-1440.png'})
  await page.setViewportSize({width: 548, height: 900})
  if (shots) await page.screenshot({path: shots + '/patient-reduced-548.png'})
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no horizontal overflow at 548')
  await page.emulateMedia({reducedMotion: 'no-preference'})
  if (shots) await page.screenshot({path: shots + '/patient-idle-548.png'})
  console.log('PASS: reduced motion leaves no running orb animation; no overflow at 548')

  // 3. In-call screens: the real PatientScreen rendered with fixed props in a throwaway dev server (no LiveKit).
  const {createServer} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
  const harnessDir = fileURLToPath(new URL('harness/', import.meta.url))
  const alias = ['react', 'react/jsx-runtime', 'react/jsx-dev-runtime', 'react-dom', 'react-dom/client']
    .map(name => ({find: new RegExp('^' + name + '$'), replacement: requireWeb.resolve(name)}))
  const dev = await createServer({root: harnessDir, configFile: false, logLevel: 'error', cacheDir: fileURLToPath(new URL('node_modules/.vite-harness', import.meta.url)),
    esbuild: {jsx: 'automatic'}, resolve: {alias}, server: {host: '127.0.0.1', port: 0, fs: {allow: [fileURLToPath(new URL('../../', import.meta.url))]}}})
  await dev.listen()
  try {
    const call = await browser.newPage({viewport: {width: 1440, height: 900}})
    await call.route('**/api/**', route => route.fulfill({json: route.request().url().endsWith('/delivery') ? {channel: 'demo'} : []}))
    await call.goto(dev.resolvedUrls.local[0])
    await call.waitForFunction(() => typeof window.show === 'function')
    const caption = 'The next available time for Eye clinic with Dr Shah is Monday December 14 at 10:30 AM India time. Shall I book it?'
    const scenes = [
      ['listening', {orb: 'listening'}, 'Listening'],
      ['speaking', {orb: 'speaking', level: 0.8}, 'Vocura is speaking'],
      ['staff-wait', {orb: 'staff-wait', transfer: 'Waiting for triage nurse', observed: true}, 'Connecting you to staff'],
      ['staff-on', {orb: 'staff-on', transfer: 'Triage nurse joined', observed: true, identityMode: 'lookup'}, 'Triage nurse joined'],
    ]
    for (const [name, props, want] of scenes) {
      for (const width of [1440, 548]) {
        await call.setViewportSize({width, height: width === 1440 ? 900 : 900})
        await call.evaluate(p => window.show(p), {caption, history: {a: 'How can I help you today?', b: caption}, ...props})
        await call.locator('.orb-state', {hasText: want}).waitFor()
        assert.equal(await call.locator('.orb-wrap').getAttribute('data-state'), props.orb)
        assert.equal(await call.getByRole('button', {name: 'End call'}).count(), 1)
        assert.equal(await call.locator('blockquote').count(), 1)
        // The last page content stays clear of the fixed call bar once scrolled to the bottom.
        await call.evaluate(() => scrollTo(0, document.body.scrollHeight))
        const gap = await call.evaluate(() => {
          const bar = document.querySelector('.callbar').getBoundingClientRect().top
          const last = Math.max(...[...document.querySelectorAll('.p-stage > *, .side > *')].map(el => el.getBoundingClientRect().bottom))
          return bar - last
        })
        assert.ok(gap >= 0, `${name} @${width}: content hidden behind call bar by ${-gap}px`)
        await call.evaluate(() => scrollTo(0, 0))
        if (width === 548) {
          const box = await call.evaluate(() => ({caption: document.querySelector('.caption').getBoundingClientRect().bottom,
            bar: document.querySelector('.callbar').getBoundingClientRect()}))
          assert.ok(box.caption <= box.bar.top, `${name} @548: caption bottom ${box.caption} is under the call bar top ${box.bar.top}`)
          assert.ok(box.bar.height <= 90, `${name} @548: call bar is one row, got ${box.bar.height}px`)
          assert.equal(await call.getByLabel('Microphone input').isVisible(), false, 'mic select is collapsed behind the mic button')
        }
        if (shots) await call.screenshot({path: `${shots}/call-${name}-${width}.png`})
      }
    }
    // Narrow call bar: silence shows as a badge plus a notice while the popover is closed; the popover holds the select.
    await call.setViewportSize({width: 548, height: 900})
    await call.evaluate(p => window.show(p), {orb: 'listening', caption, history: {a: caption}, silent: true})
    await call.locator('.mic-note', {hasText: 'Hearing silence'}).waitFor()
    assert.equal(await call.locator('.mic-badge').count(), 1)
    if (shots) await call.screenshot({path: shots + '/call-silence-548.png'})
    await call.getByRole('button', {name: /Microphone settings/}).click()
    await call.getByLabel('Microphone input').waitFor()
    assert.equal(await call.getByLabel('Microphone input').evaluate(el => el.tagName), 'SELECT')
    if (shots) await call.screenshot({path: shots + '/call-mic-popover-548.png'})
    await call.keyboard.press('Escape')
    await call.getByLabel('Microphone input').waitFor({state: 'hidden'})
    // Transcript sheet opens, labels itself, and Escape closes it.
    await call.evaluate(p => window.show(p), {orb: 'listening', caption, history: {a: caption}})
    await call.getByRole('button', {name: 'Show full transcript'}).click()
    await call.getByRole('dialog', {name: 'Call transcript'}).waitFor()
    if (shots) await call.screenshot({path: shots + '/call-sheet-548.png'})
    await call.keyboard.press('Escape')
    await call.getByRole('dialog', {name: 'Call transcript'}).waitFor({state: 'hidden'})
    // Hindi in-call copy.
    await call.evaluate(p => window.show(p), {hindi: true, language: 'hi-IN', orb: 'listening', caption: 'नमस्ते', history: {a: 'नमस्ते'}})
    await call.locator('.orb-state', {hasText: 'सुन रही हूँ'}).waitFor()
    if (shots) await call.screenshot({path: shots + '/call-hindi-548.png'})
    // Language pill: sr-only label text still resolves, and the select is visible with a chevron.
    assert.equal(await call.getByLabel('Call language').evaluate(el => el.tagName), 'SELECT')
    assert.equal(await call.locator('.lang-pill .lang-chevron').count(), 1)
    assert.equal(await call.locator('.lang-pill select').evaluate(el => el.options[el.selectedIndex].text), 'हिन्दी')
    console.log('PASS: in-call screens (listening, speaking, staff-wait, staff-on, Hindi, transcript sheet) with clear call bar')
  } finally { await dev.close() }
} finally {
  await browser?.close()
  await new Promise(done => server.httpServer.close(done))
}
