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
const base = {phase: 'connected', transfer: '', agentSpeaking: false}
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
assert.equal(o.deriveOrbState(base), 'listening', 'no attribute, not speaking')
assert.equal(o.deriveOrbState({...base, agentSpeaking: true}), 'speaking', 'no attribute, isSpeaking')
assert.equal(o.deriveOrbState({...base, agentAttribute: 'listening', agentSpeaking: true}), 'listening', 'attribute wins over isSpeaking')
for (const t of ['Queued', 'Accepted', 'Waiting for triage nurse', 'Nurse accepted', 'Fallback open', 'Supervisor accepted', 'Connection lost'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-wait', t)
for (const t of ['Staff microphone connected', 'Triage nurse joined', 'Supervisor joined'])
  assert.equal(o.deriveOrbState({...base, transfer: t, agentAttribute: 'speaking'}), 'staff-on', t)
assert.equal(o.deriveOrbState({...base, transfer: 'Resolved', agentAttribute: 'thinking'}), 'processing', 'Resolved returns to agent state')
assert.equal(o.deriveOrbState({...base, phase: 'connecting', transfer: 'Queued'}), 'connecting', 'transfer ignored before connect')
assert.notEqual(o.orbText('en', 'idle').label, o.orbText('hi', 'idle').label)
assert.equal(o.identityChipText('en', null), '—')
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
} finally {
  await browser?.close()
  await new Promise(done => server.httpServer.close(done))
}
