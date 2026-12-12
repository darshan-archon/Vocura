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
  await page.route('**/api/**', route => route.fulfill({json: route.request().url().endsWith('/session')
    ? {username: 'desk', role: 'receptionist'} : []}))
  await page.addInitScript(() => {
    const holds = new Map()
    let id = 0
    let stream
    window.EventSource = class extends EventTarget {
      constructor() { super(); stream = this }
      close() {}
    }
    window.fixture = {
      hold(call) { holds.set(call, null) },
      pending(call) { return typeof holds.get(call) === 'function' },
      release(call) { const done = holds.get(call); holds.delete(call); done() },
      emit(call) {
        const seq = ++id
        stream.dispatchEvent(new MessageEvent('call', {lastEventId: 'b0.e' + seq,
          data: JSON.stringify({call, seq, kind: 'handoff.requested', at: new Date().toISOString(), detail: {}})}))
      },
      ready() { return !!stream },
    }
    const original = window.fetch.bind(window)
    window.fetch = async (url, options) => {
      const call = String(url).match(/staff\/calls\/([^/]+)\/timeline$/)?.[1]
      if (!call) return original(url, options)
      const version = id
      // Resolve a superseded request explicitly, even if its caller already aborted.
      if (holds.has(call)) await new Promise(done => holds.set(call, done))
      return Response.json({call, events: [], fields: {intake: null, returnPurpose: call + '-' + version}})
    }
  })
  await page.goto(server.resolvedUrls.local[0] + 'staff')
  await page.waitForFunction(() => window.fixture.ready())
  const a = 'aaaaaaaa', b = 'bbbbbbbb'
  const panel = page.locator('div[aria-live="polite"]').filter({has: page.locator('h3')})
  const select = call => page.getByRole('button', {name: 'Timeline ' + call}).click()
  const hasVersion = (call, seq) => panel.getByText('Returning caller: ' + call + '-' + seq, {exact: false}).waitFor()
  await page.evaluate(([a, b]) => { window.fixture.emit(a); window.fixture.emit(b) }, [a, b])
  await select(a)
  await hasVersion(a, 2)
  await page.evaluate(([a, b]) => {
    window.fixture.hold(a); window.fixture.hold(b); window.fixture.emit(a)
  }, [a, b])
  await page.waitForFunction(call => window.fixture.pending(call), a)
  await select(b)
  await page.waitForFunction(call => window.fixture.pending(call), b)
  assert.equal(await panel.getByText('Returning caller: ' + a, {exact: false}).count(), 0,
    'the previous call remains visible while the selected call loads')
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
  console.log('PASS: delayed selection, late response and refresh after the 50-event window')
} finally {
  await browser?.close()
  await server.close()
}
