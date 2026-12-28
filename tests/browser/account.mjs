// My visits against the real API and the synthetic hospital (account.compose.yaml). Only Google is made up.
//   PATIENT=<10 digit mobile>,<YYYY-MM-DD>  SHOTS=<folder, optional>  WEB=<site address>
import {chromium} from 'playwright-core'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const [phone, born] = process.env.PATIENT.split(',')
const baseURL = process.env.WEB || 'http://127.0.0.1:15173', shots = process.env.SHOTS
const axe = readFileSync(new URL('./node_modules/axe-core/axe.min.js', import.meta.url), 'utf8')
const face = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96"><rect width="96" height="96" fill="#f3b27a"/><circle cx="48" cy="38" r="17" fill="#7a3f1d"/><path d="M14 96c4-26 18-36 34-36s30 10 34 36z" fill="#7a3f1d"/></svg>'
const W = {
  en: {mine: 'My visits', find: 'Show my visits', phone: 'Mobile number', born: 'Date of birth', past: 'Past visits', out: 'Log out', gone: 'You’re logged out', google: 'Continue with Google',
    alerts: 'Visit notifications', remove: 'Remove this record from my account', yes: 'Remove', details: 'Your details', no: 'No record has'},
  hi: {mine: 'मेरी विज़िट', find: 'मेरी विज़िट दिखाएँ', phone: 'मोबाइल नंबर', born: 'जन्मतिथि', past: 'पिछली विज़िट', out: 'लॉग आउट', gone: 'लॉग आउट हो गए', google: 'Google से जारी रखें',
    alerts: 'विज़िट की सूचनाएँ', remove: 'यह रिकॉर्ड मेरे खाते से हटाएँ', yes: 'हटाएँ', details: 'आपकी जानकारी', no: 'कोई रिकॉर्ड नहीं'},
}
const browser = await chromium.launch({channel: 'chrome', headless: true})
try {
  const walk = async ([lang, width, height]) => {
    const w = W[lang], name = lang + width
    const context = await browser.newContext({baseURL, viewport: {width, height}, serviceWorkers: 'block', reducedMotion: 'reduce'})
    const p = await context.newPage(), errors = []
    p.setDefaultTimeout(12000)
    p.on('pageerror', e => errors.push(e.message))
    await p.route('https://example.supabase.co/**', r => r.fulfill({status: 204, headers: {'access-control-allow-origin': '*', 'access-control-allow-headers': '*'}}))
    await p.route('https://lh3.googleusercontent.com/**', r => r.fulfill({contentType: 'image/svg+xml', body: face}))
    const look = async stage => {
      assert.ok(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth) <= 1, name + ' page overflow ' + stage)
      const cut = await p.locator('.ac').evaluate(e => [...e.querySelectorAll('*')].filter(x => x.getBoundingClientRect().right > e.getBoundingClientRect().right + 1 && !x.closest('.sr')).map(x => x.className))
      assert.deepEqual(cut, [], name + ' out of the card ' + stage)
      await p.waitForFunction(() => !document.querySelector('.ac .btn.primary:disabled'))
      await p.waitForTimeout(60)
      await p.evaluate(() => Promise.all(document.querySelector('.ac').getAnimations({subtree: true}).filter(a => a instanceof CSSTransition).map(a => a.finished.catch(() => 0))))
      await p.evaluate(axe)
      const bad = await p.evaluate(() => axe.run('.ac', {runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa']}).then(r => r.violations.map(v => v.id + ': ' + v.nodes.map(n => n.target).join(' '))))
      assert.deepEqual(bad, [], name + ' ' + stage)
      if (shots) await p.locator('.ac').screenshot({path: `${shots}/${name}-${stage}.png`})
    }
    const fresh = async () => {
      await p.reload()
      if (lang === 'hi') await p.locator('.lang label[lang=hi]').click()
    }
    const ready = async () => {                                             // on a phone the form is one press away
      await p.getByRole('button', {name: w.find}).waitFor()
      if (await p.locator('.ac-open').count()) await p.locator('.ac-open').click()
      await p.getByLabel(w.phone).waitFor()
    }
    const find = async () => {
      await p.getByRole('button', {name: w.find}).click()
      await p.getByRole('alert').waitFor()                                  // nothing filled in yet
      await p.getByLabel(w.phone).fill('6' + String(Math.random()).slice(2, 11).padEnd(9, '7'))    // nobody's: the hospital locks a number after wrong tries
      await p.getByLabel(w.born).fill('1901-01-01')
      await p.getByRole('button', {name: w.find}).click()
      await p.getByText(w.no).waitFor()
      await look('2-not-found')
      await p.getByLabel(w.phone).fill(phone)
      await p.getByLabel(w.born).fill(born)
      await p.getByRole('button', {name: w.find}).click()
      await p.getByRole('heading', {name: w.past}).waitFor()
      assert.ok(!(await p.locator('.ac').innerText()).includes(phone), 'the full number is not shown')
    }
    const out = async () => {
      await p.getByRole('button', {name: w.out}).click()
      await p.getByText(w.gone).waitFor()
      assert.equal(await p.locator('.ac-next, .ac-none, .ac-list').count(), 0)
    }

    // With a mobile number and date of birth only.
    await p.goto('/')
    if (lang === 'hi') await p.locator('.lang label[lang=hi]').click()
    await p.locator('.ac').waitFor(); await p.evaluate(() => document.fonts.ready)
    if (shots) await p.screenshot({path: `${shots}/${name}-0-page.png`, fullPage: true})
    const top = await p.locator('.ac').evaluate(e => e.getBoundingClientRect().top)
    if (width === 1440) assert.ok(top < height, 'seen without scrolling: ' + top)
    await p.getByRole('button', {name: w.mine, exact: true}).click()
    await p.waitForFunction(() => { const r = document.querySelector('.ac').getBoundingClientRect(); return r.top >= 0 && r.top < 80 })
    await ready()
    await p.getByRole('button', {name: w.google}).waitFor()
    await look('1-signed-out')
    await find()
    assert.equal(await p.getByRole('switch', {name: w.alerts}).getAttribute('aria-checked'), 'false')
    assert.match(await p.locator('.ac-whatsapp a').getAttribute('href'), /^https:\/\/wa\.me\/15550100199\?text=/)
    await p.locator('.ac-more summary').click()
    assert.equal(await p.getByRole('button', {name: w.remove}).count(), 0)
    await look('3-visits')
    await fresh()
    await p.getByRole('heading', {name: w.past}).waitFor()                  // remembered in this tab
    if (shots) await p.screenshot({path: `${shots}/${name}-4-page-in.png`, fullPage: true})
    await out(); await fresh(); await ready()
    assert.equal(await p.evaluate(() => sessionStorage.getItem('vocura.phone')), null)

    // With Google.
    await p.evaluate(() => sessionStorage.setItem('vocura.google', JSON.stringify({access_token: 'synthetic-session-' + crypto.randomUUID(), refresh_token: 'x', token_type: 'bearer',
      expires_in: 360000, expires_at: Math.floor(Date.now() / 1000) + 360000, user: {id: '00000000-0000-4000-8000-000000000001'}})))
    await fresh()
    await p.locator('.v4-account.is-in').waitFor()
    assert.ok(await p.locator('.v4-account .ac-face img').isVisible(), name + ' face in the header')
    await p.getByLabel(w.phone).waitFor()
    await look('5-google-find')
    await find()
    await p.route('**/api/account/record', r => r.fulfill({status: 503, json: {}}))
    await fresh()
    await p.locator('.ac-none[role=alert]').waitFor()
    await look('6-hospital-down')
    await p.unroute('**/api/account/record')
    await p.locator('.ac-none[role=alert] button').click()
    await p.locator('.ac-more summary').click()
    await p.getByRole('button', {name: w.remove}).click()
    await p.getByRole('button', {name: w.yes, exact: true}).click()
    await p.getByLabel(w.phone).waitFor()
    await out()
    assert.deepEqual(errors, [])
    console.log('ok', name)
    await context.close()
  }
  await Promise.all([['en', 1440, 900], ['hi', 390, 844]].map(walk))
  await Promise.all([['en', 768, 1024], ['hi', 320, 640]].map(walk))

  // Notifications: the switch against the real API, with the browser's push service made up; then a push as it arrives.
  const session = () => sessionStorage.setItem('vocura.google', JSON.stringify({access_token: 'synthetic-session-' + (sessionStorage.who ??= crypto.randomUUID()), refresh_token: 'x', token_type: 'bearer',
    expires_in: 360000, expires_at: Math.floor(Date.now() / 1000) + 360000, user: {id: '00000000-0000-4000-8000-000000000001'}}))
  {
    const context = await browser.newContext({baseURL, viewport: {width: 390, height: 844}, permissions: ['notifications']})
    const p = await context.newPage()
    p.setDefaultTimeout(9000)
    await context.addInitScript(session)
    await context.addInitScript(() => {
      const key = 'BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM'
      const made = {endpoint: 'https://fcm.googleapis.com/fcm/send/' + sessionStorage.who, toJSON() { return {endpoint: this.endpoint, keys: {p256dh: key, auth: 'tBHItJI5svbpez7KI4CCXg'}} }}
      PushManager.prototype.getSubscription = async () => sessionStorage.push ? made : null
      PushManager.prototype.subscribe = async () => { sessionStorage.push = '1'; return made }
      Object.defineProperty(Notification, 'requestPermission', {value: async () => 'granted'})
    })
    await p.goto('/')
    await p.evaluate(() => navigator.serviceWorker.ready.then(() => true))
    await p.getByLabel('Mobile number').fill(phone)
    await p.getByLabel('Date of birth').fill(born)
    await p.getByRole('button', {name: 'Show my visits'}).click()
    await p.locator('.ac-next, .ac-none').first().waitFor()
    const alerts = p.getByRole('switch', {name: 'Visit notifications'})
    const is = async on => { await p.locator(`.ac-switch[aria-checked=${on}]:enabled`).waitFor() }
    await is(false); await alerts.click(); await is(true)
    if (shots) await p.locator('.ac-alerts.is-on').screenshot({path: shots + '/alerts-on.png'})
    await p.reload()
    await is(true); await alerts.click(); await is(false); await alerts.click(); await is(true)      // the server remembers
    await p.getByRole('button', {name: 'Log out'}).click()
    await p.getByText('You’re logged out').waitFor()
    await p.reload()        // signed in again (init script)
    await is(false)                                                                                 // logging out ended them
    const cdp = await context.newCDPSession(p)
    let registration
    cdp.on('ServiceWorker.workerRegistrationUpdated', e => { registration ??= e.registrations[0]?.registrationId })
    await cdp.send('ServiceWorker.enable')
    while (!registration) await p.waitForTimeout(50)
    for (const [data, body] of [['visit-soon:en', 'next 24 hours'], ['visit-changed:hi', 'कुछ बदला'], ['desk', 'staff desk']]) {
      await cdp.send('ServiceWorker.deliverPushMessage', {origin: new URL(baseURL).origin, registrationId: registration, data})
      await p.waitForFunction(async part => (await (await navigator.serviceWorker.ready).getNotifications()).some(n => n.body.includes(part)), body)
    }
    await context.route('**/api/calls', r => r.fulfill({status: 503, json: {}}))
    await p.getByLabel('Mobile number').or(p.locator('.ac-next, .ac-none')).first().waitFor()
    if (await p.locator('.ac-next .btn').count()) {                            // changing a visit is a call to reception
      const [asked] = await Promise.all([p.waitForRequest(r => r.url().endsWith('/api/calls') && r.method() === 'POST'), p.locator('.ac-next .btn').click()])
      assert.ok(asked && !await p.locator('.ac').isVisible())
      console.log('ok move or cancel starts a call')
    }
    await p.goto('/?account=1'); await p.waitForFunction(() => document.activeElement?.id === 'my-visits')                             // where a notification leads
    assert.equal(new URL(p.url()).search, '')
    await context.close()
    console.log('ok notifications')
  }

  // How to install, by device.
  const phones = {
    iphone: ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1', 'In Safari, tap the Share button'],
    android: ['Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36', 'Open your browser’s menu'],
  }
  for (const [kind, [userAgent, first]] of Object.entries(phones)) {
    const context = await browser.newContext({baseURL, userAgent, viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, serviceWorkers: 'block'})
    const p = await context.newPage()
    p.setDefaultTimeout(9000)
    await p.goto('/')
    await p.getByText(first).waitFor()
    if (shots) { await p.locator('.ac-install').scrollIntoViewIfNeeded(); await p.waitForTimeout(350); await p.screenshot({path: `${shots}/install-${kind}.png`}) }
    if (kind === 'android') {
      await p.evaluate(() => { const e = new Event('beforeinstallprompt', {cancelable: true}); e.prompt = async () => { window.prompted = true }; e.userChoice = Promise.resolve({outcome: 'accepted'}); dispatchEvent(e) })
      const button = p.getByRole('button', {name: 'Install Vocura'})
      await button.waitFor()
      if (shots) await p.screenshot({path: `${shots}/install-${kind}-ready.png`})
      await button.tap()
      assert.ok(await p.evaluate(() => window.prompted))
      await p.evaluate(() => dispatchEvent(new Event('appinstalled')))
      await p.getByText('Vocura is installed.').waitFor()
    } else {
      await p.getByRole('button', {name: 'Not now'}).tap()
      await p.reload()
      await p.getByRole('button', {name: 'Install Vocura'}).tap()                                     // one line until asked for
      await p.getByText(first).waitFor()
    }
    await context.close()
    console.log('ok install', kind)
  }
} finally { await browser.close() }
