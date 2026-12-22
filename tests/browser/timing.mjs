// Run after npm run build in apps/web. Offline fixtures. The engineering timing page: sign-in, numbers, empty and failed reads.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const {preview} = await import(pathToFileURL(createRequire(new URL('package.json', web)).resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error', preview: {host: '127.0.0.1', port: 0}})
const url = server.resolvedUrls.local[0] + 'engineering'
const stage = (name, n, p50) => ({stage: name, n, p50, p95: p50, p99: p50, max: p50})
const full = {hours: 24, limited: false, turns: 2, stages: [stage('first_audio', 1, 2680), stage('model', 0, null), stage('hospital', 2, 40)],
  counts: {voice_turns: 1, spoken: 1, interrupted: 0, holds: 1, unknown: 1}, decided_by: {rules: 1}, model: {}, hospital: {'POST /appointments: ok': 2},
  recent: [{trace: '0123456789abcdef', at: new Date().toISOString(), voice: {first_audio_ms: 2680, spoken: true, interrupted: false, hold: true},
    api: {outcome: 'committed', ms: 310, queue_ms: 0, decided_by: 'rules', model: [], hospital: [{op: 'POST /appointments', ms: 80, outcome: 'ok'}]}},
  {trace: 'fedcba9876543210', at: new Date().toISOString(), voice: null, api: {outcome: 'unknown', ms: 5000, queue_ms: 0, decided_by: null, model: [], hospital: []}}],
  model_now: {breaker: 'closed', queued: 0, in_use: 0, places: 2}}

const browser = await chromium.launch({channel: 'chrome', headless: true})
try {
  const page = await browser.newPage({viewport: {width: 390, height: 800}})
  const errors = [], asked = []
  let answer = {json: full}
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/api/**', route => {
    asked.push(new URL(route.request().url()).pathname)
    return route.fulfill({status: 503, json: {}})
  })
  await page.route('**/api/staff/session', route => route.fulfill({json: {username: 'mira.demo', role: 'receptionist'}}))
  await page.route('**/api/staff/engineering/timing*', route => route.fulfill(answer))

  await page.goto(url)
  await page.getByRole('heading', {name: 'Sign in to the desk'}).waitFor()
  assert.equal(await page.getByRole('heading', {name: 'Turn timing'}).count(), 0, 'nothing is shown before sign-in')

  await page.evaluate(() => sessionStorage.setItem('vocura.console.ticket', 'fixture-ticket'))
  await page.reload()
  const row = name => page.getByRole('row').filter({hasText: name})
  await row('Caller stops → reply starts').getByText('2.68 s').first().waitFor()
  assert.match(await row('Each model answer').innerText(), /0\s+–/, 'a stage never measured shows a dash, not zero')
  assert.match(await row('0123456789abcdef').innerText(), /Spoken, after a hold phrase/)
  assert.match(await row('fedcba9876543210').innerText(), /Outcome unknown/)
  assert.ok(!asked.some(path => /handoffs|events|active-calls/.test(path)), 'the page does not open the live desk')
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  assert.ok(wide <= 0, `the page is ${wide}px too wide on a phone`)
  if (process.argv[2]) await page.screenshot({path: process.argv[2], fullPage: true})

  answer = {json: {...full, turns: 0, recent: []}}
  await page.getByRole('radio', {name: 'Last hour'}).check()
  await page.getByText('No turns in this period.').waitFor()
  answer = {status: 503, json: {detail: 'Database unavailable'}}
  await page.getByRole('radio', {name: 'Last week'}).check()
  await page.getByRole('alert').filter({hasText: 'Database unavailable'}).waitFor()
  assert.deepEqual(errors, [])
  console.log('PASS: timing page needs a sign-in, shows measured times and says when it cannot')
} finally { await browser.close(); await server.close() }
