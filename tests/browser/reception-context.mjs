// node tests/browser/reception-context.mjs. Synthetic account and hospital, no live calls or credentials.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'
const web = new URL('../../apps/web/', import.meta.url)
const {createServer} = await import(pathToFileURL(createRequire(new URL('package.json', web)).resolve('vite')).href)
const stub = fileURLToPath(new URL('./fixtures/reception-stub.mjs', import.meta.url))
const server = await createServer({
  root: fileURLToPath(web), configFile: false, logLevel: 'error', cacheDir: 'node_modules/.vite-reception-test',
  resolve: {alias: {'livekit-client': stub}},
  server: {host: '127.0.0.1', port: 0, fs: {allow: [fileURLToPath(web), stub]}},
})
await server.listen()
let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})
  for (const [mode, width] of [['phone', 360], ['google', 1280], ['unlinked', 390], ['guest', 360]]) {
    const page = await browser.newPage({viewport: {width, height: 800}, reducedMotion: 'reduce', serviceWorkers: 'block'})
    page.setDefaultTimeout(12000)
    const errors = [], admissions = [], leaked = [], signedOut = []
    let expired = false
    const google = mode === 'google' || mode === 'unlinked', linked = mode === 'google' || mode === 'phone'
    const auth = linked ? 'Bearer ' + mode + '-fixture' : undefined
    page.on('pageerror', e => errors.push(e.message))
    await page.route('https://example.supabase.co/**', r => r.fulfill({status: 204, headers: {'access-control-allow-origin': '*', 'access-control-allow-headers': '*'}}))
    await page.addInitScript(mode => {
      if (mode === 'phone') sessionStorage.setItem('vocura.phone', 'phone-fixture')
      if (mode === 'google' || mode === 'unlinked') sessionStorage.setItem('vocura.google', JSON.stringify({
        access_token: mode + '-fixture', refresh_token: 'fake', token_type: 'bearer', expires_in: 360000,
        expires_at: Math.floor(Date.now() / 1000) + 360000, user: {id: '00000000-0000-4000-8000-000000000001'},
      }))
    }, mode)
    await page.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname, token = request.headers().authorization
      const answer = json => route.fulfill({json})
      if (token && !path.startsWith('/api/account/') && path !== '/api/calls') leaked.push(path)
      if (path === '/api/account/config') return answer({phone: true, google: google ? {url: 'https://example.supabase.co', publishable: 'fake'} : null})
      if (path === '/api/account/me') return answer({email: 'synthetic@example.com', name: 'Test'})
      if (path === '/api/account/session') { signedOut.push(token); return answer({ok: true}) }
      if (path === '/api/account/record') return answer({available: true, linked,
        patient: {mrn: '1234567', name: 'Synthetic Patient'}, past: [], push: null,
        upcoming: [21, 22].map(id => ({id, reference: 'TEST' + id, doctor: 'Dr Rao', starts: '2030-01-' + id + 'T10:30:00', reports: [], department: 'Eye'}))})
      if (path === '/api/hospital') return answer({name: 'Hospital', name_hi: 'अस्पताल', connected: true})
      if (path === '/api/hospital/guide') return answer({facts: [], departments: [{name: 'Eye', code: 'eye', doctors: [
        {name: request.url().endsWith('lang=hi') ? 'डॉ अनिल राव' : 'Dr Anil Rao', next: '2030-01-10T10:30:00'}]}]})
      if (path === '/api/calls') {
        admissions.push({token, payload: request.postDataJSON()})
        if (expired) return route.fulfill({status: 409, json: {}})
        return answer({call: 'fixture', close_secret: 'fixture', token: 'fake-room'})
      }
      if (path.endsWith('/transfer')) return answer({status: null, confirmed: false})
      if (path.endsWith('/end')) return answer({ended: true})
      return answer({})
    })
    await page.goto(server.resolvedUrls.local[0])
    async function ready() {
      if (linked) await page.locator('.ac-next').waitFor()
      else if (google) await page.locator('.ac.is-in input').first().waitFor()
      await page.locator('.meet .btn').waitFor()
    }
    async function call(selector, expected, id, expectedToken = auth) {
      await page.locator(selector).click()
      await page.locator('.call.s-speaking').waitFor()
      await page.evaluate(() => window.room.listen())
      await page.waitForFunction(() => window.sent.length)
      assert.deepEqual(await page.evaluate(() => window.sent), [['vocura.ask', expected]])
      const {token, payload} = admissions.at(-1)
      assert.equal(token, expectedToken ?? undefined)
      assert.equal(payload.appointment_id, id)
      assert.doesNotMatch(JSON.stringify(payload), /fixture|1234567|Synthetic Patient/)
      await page.locator('.controls .danger').click()
      await page.locator('#start-voice').waitFor()
    }
    await ready()
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    await call('.meet .btn', 'Book an appointment with Dr Anil Rao on 10 January at 10:30 AM')
    await ready()
    if (linked) {
      await call('.ac-next .ac-actions button:first-child', 'Move my appointment', 21)
      await ready()
      await call('.ac-list .ac-actions button:last-child', 'Cancel my appointment', 22)
      await ready()
      expired = true
      await page.locator('.ac-next .ac-actions button:last-child').click()
      await page.getByText(/Please reopen My visits/).first().waitFor({state: 'attached'})
      await ready()
      assert.equal(admissions.at(-1).payload.appointment_id, 21)
      assert.deepEqual(await page.evaluate(() => window.sent), [])
      expired = false
      await page.getByRole('button', {name: /Log out and start fresh/}).click()
      await page.locator('.ac:not(.is-in)').waitFor()
      assert.deepEqual(signedOut, [auth])
      await call('.meet .btn', 'Book an appointment with Dr Anil Rao on 10 January at 10:30 AM', undefined, null)
    } else {
      await page.locator('.lang label[lang=hi]').click()
      await page.reload()
      await ready()
      assert.ok(await page.locator('.lang input[value="hi-IN"]').isChecked())
      await call('.meet .btn', 'मुझे 10 जनवरी को सुबह 10:30 बजे डॉ अनिल राव से मिलना है')
      assert.equal(admissions.at(-1).payload.language, 'hi-IN')
    }
    assert.deepEqual(leaked, [])
    assert.deepEqual(errors, [])
    console.log('PASS', mode, width, admissions.length, 'calls')
    await page.close()
  }
} finally {
  await browser?.close()
  await server.close()
}
