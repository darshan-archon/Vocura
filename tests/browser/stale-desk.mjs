// Run after npm run build in apps/web. Offline fixtures. What a desk shows when the waiting list stops updating:
// refused connections, and a server that accepts the request and never answers. Prints the delay before the warning.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const {preview} = await import(pathToFileURL(createRequire(new URL('package.json', web)).resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error', preview: {host: '127.0.0.1', port: 0}})
const call = 'c7a19e02-0000-4000-8000-000000000001'
const row = {call, reason: 'Urgency or distress', urgency: 'Urgent', waiting: true, state: 'Queued', owner: null, context: {}, summary: 'Asked for a person.',
  canAccept: true, canResolve: false, patient: null, phonesAfter: 60, lastSaid: ['Please connect me.'],
  history: [{kind: 'requested', at: new Date().toISOString(), detail: {}}]}

const browser = await chromium.launch({channel: 'chrome', headless: true})
try {
  const results = await Promise.all(['refused', 'silent'].map(async kind => {
    const page = await browser.newPage()
    let mode = 'up', accepts = 0
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.addInitScript(() => sessionStorage.setItem('vocura.console.ticket', 'fixture-ticket'))
    await page.route('**/api/**', route => route.fulfill({status: 503, json: {}}))  // only the waiting list matters here
    await page.route('**/api/staff/active-calls', route => route.fulfill({json: []}))
    await page.route('**/api/staff/session', route => route.fulfill({json: {username: 'mira.demo', role: 'receptionist'}}))
    await page.route('**/api/staff/events*', route => route.fulfill({status: 200, contentType: 'text/event-stream', body: ': open\n\n'}))
    await page.route('**/api/staff/desk/link?brief=1', route => route.fulfill({json: {connected: false}}))
    await page.route('**/api/staff/handoffs', route => mode === 'up' ? route.fulfill({json: [row]}) : mode === 'refused' ? route.abort() : undefined)
    await page.route('**/api/staff/handoffs/*/accept', route => { accepts++; return route.fulfill({status: 409, json: {detail: 'This caller has hung up'}}) })
    await page.goto(server.resolvedUrls.local[0] + 'staff#live')
    const accept = page.getByRole('button', {name: 'Accept and talk'})
    await accept.waitFor({timeout: 10000}).catch(async () => { throw Error(errors.join(' | ') + ' PAGE: ' + (await page.locator('body').innerText()).slice(0, 500)) })
    const began = Date.now()
    mode = kind
    await page.getByText(/Staff queue offline.*out of date/).waitFor({timeout: 15000})
    const warned = Date.now() - began
    assert.equal(await accept.count(), 1, 'the last known caller stays visible')
    const offered = await accept.isEnabled()
    if (offered) await accept.click()
    await page.waitForTimeout(500)
    assert.equal(await page.getByText(/You are connected|Connected to caller/i).count(), 0, 'never shows a false connection')
    mode = 'up'
    await page.getByText(/Staff queue offline/).waitFor({state: 'detached', timeout: 10000})
    return {kind, warned, offered, accepts, limit: kind === 'refused' ? 3500 : 9500}
  }))
  for (const r of results) {
    console.log(`${r.kind}: warning after ${r.warned} ms; accept offered on old data: ${r.offered}; accept requests: ${r.accepts}`)
    assert.ok(r.warned < r.limit, `${r.kind}: took ${r.warned} ms to warn`)
  }
  console.log('PASS: a desk that stops updating says so, never claims a connection, and recovers')
} finally { await browser.close(); await server.close() }
