// Run after npm run build in apps/web. Offline: vite preview plus page.route fixtures for the one staff desk, connected to
// a hospital. Checks, for each role, the pages in the rail, names and MRNs instead of call ids, the urgent band and its
// accept button, supervisor-only call controls and follow-up approval, hung-up callers kept out of the waiting list,
// old bookmarks, a supervision 409 alert, the call details drawer, and no sideways scroll at phone width.
// Set SHOT_DIR to also write screenshots.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const web = new URL('../../apps/web/', import.meta.url)
const requireWeb = createRequire(new URL('package.json', web))
const {preview} = await import(pathToFileURL(requireWeb.resolve('vite')).href)
const server = await preview({root: fileURLToPath(web), configFile: false, logLevel: 'error', preview: {host: '127.0.0.1', port: 0}})
const base = server.resolvedUrls.local[0]
const shots = process.env.SHOT_DIR

const urgent = 'c7a19e02-0000-4000-8000-000000000001'
const gone = 'd0d0d0d0-0000-4000-8000-000000000002'
const callA = 'aaaaaaaa-0000-4000-8000-00000000000a'
const ago = seconds => new Date(Date.now() - seconds * 1000).toISOString()
const ramesh = {id: 118, name: 'Ramesh Iyer', mrn: '2410118'}
const sunita = {id: 311, name: 'Sunita Patel', mrn: '2410311'}

function handoffs(role) {
  return [
    {call: urgent, reason: 'Chest pain and breathlessness', urgency: 'Urgent', state: 'Alert delivered', owner: null, context: {},
      summary: 'Caller says his father has chest pain since morning.', assignedNurse: 'priya.nurse', destination: 'Triage nurse',
      canAccept: role !== 'receptionist', canResolve: false, escalatesAt: 90, patient: ramesh,
      history: [{kind: 'requested', at: ago(40), detail: {}}, {kind: 'alerted', at: ago(39), detail: {nurse: 'priya.nurse', fallback: false}}]},
    {call: gone, reason: 'Caller hung up', urgency: 'Urgent', state: 'Fallback open', owner: null, context: {}, summary: '',
      destination: 'Supervisor', canAccept: false, canResolve: role === 'supervisor', ended: true, patient: null,
      history: [{kind: 'requested', at: ago(3600), detail: {}}]},
  ]
}
const day = (date, now) => ({day: date, now, doctors: [{id: 1, code: 'AR', name: 'Dr Anil Rao', room: 'A-04', department: 'General Medicine',
  department_code: 'GM', slots: [
    {id: 11, starts: date + 'T09:30', status: 'booked', appointment: {id: 501, reference: 'APT-501', status: 'booked', visit_type: 'New visit',
      source: 'voice reception', token: null, patient: sunita}},
    {id: 12, starts: date + 'T09:45', status: 'open', appointment: null}]}]})
const draft = {id: 7, kind: 'reminder', reference: 'APT-501', patient: 311, name: sunita.name, mrn: sunita.mrn, language: 'en-IN',
  visitAt: '2026-12-17T09:30', doctor: 'Dr Anil Rao', department: 'General Medicine', status: 'waiting', draftedAt: ago(60),
  body: 'Nivara Hospital: Reminder: your appointment with Dr Anil Rao is tomorrow at 9:30 am.', decidedBy: null, decidedAt: null, problem: null}

async function desk(browser, role, username, width = 1280) {
  const page = await browser.newPage({viewport: {width, height: 860}})
  const sent = []
  const json = (route, body, status = 200) => route.fulfill({status, json: body})
  await page.addInitScript(name => sessionStorage.setItem('vocura.console.credentials', JSON.stringify({username: name, password: ''})), username)
  await page.route('**/api/**', route => json(route, []))
  await page.route('**/api/staff/session', route => json(route, {username, role}))
  await page.route('**/api/staff/events*', route => route.fulfill({status: 200, contentType: 'text/event-stream', body: ': open\n\n'}))
  await page.route('**/api/staff/handoffs', route => json(route, handoffs(role)))
  await page.route('**/api/staff/active-calls', route => json(route, [
    {call: urgent, language: 'en-IN', stage: 'Staff handoff', patient: ramesh},
    {call: callA, language: 'hi-IN', stage: 'Booking confirmation', patient: sunita}]))
  await page.route('**/api/staff/desk/link?brief=1', route => json(route, {connected: true, enabled: true, problem: null}))
  await page.route('**/api/staff/pager', route => json(route, {configured: false}))
  await page.route('**/api/staff/triage-duty', route => json(route, {nurses: ['priya.nurse'], assigned: 'priya.nurse'}))
  await page.route('**/api/staff/desk/day*', route => {
    const asked = new URL(route.request().url()).searchParams.get('day') ?? '2026-12-16'
    return json(route, day(asked, '2026-12-16T08:00:00'))
  })
  await page.route('**/api/staff/desk/callers*', route => json(route, {[callA]: sunita, [urgent]: ramesh}))
  await page.route('**/api/staff/outreach', route => json(route, [draft]))
  await page.route('**/api/staff/outreach/rules', route => json(route, [{kind: 'reminder', automatic: false, changedBy: null, changedAt: null}]))
  await page.route('**/api/staff/outreach/*/send', route => { sent.push(route.request().url().split('/').at(-2)); return json(route, {ok: true}) })
  await page.route('**/api/staff/calls/*/supervision', route => json(route, {detail: 'Another supervisor is already on this call'}, 409))
  await page.route('**/api/staff/calls/*/timeline', route => json(route, {call: route.request().url().split('/').at(-2),
    events: [{seq: 1, kind: 'handoff.requested', at: ago(40), detail: {}}], fields: {intake: null, returnPurpose: null}}))
  await page.goto(base + 'staff#live')
  await page.getByRole('heading', {level: 1, name: 'Live'}).waitFor()
  return {page, sent, nav: page.getByRole('navigation', {name: 'Desk pages'})}
}

const noSideScroll = async (page, where) => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
  'no sideways scroll on ' + where)

let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})

  // Supervisor: every page, call controls, approval.
  {
    const {page, sent, nav} = await desk(browser, 'supervisor', 'arun.demo')
    for (const name of ['Live', 'Appointments', 'Follow-ups', 'Patients', 'Hospital link', 'Settings'])
      assert.equal(await nav.getByRole('link', {name}).count(), 1, 'rail has ' + name)
    const band = page.locator('.urgent-band')
    await band.getByText('Ramesh Iyer').waitFor()
    await band.getByText('MRN 2410118').waitFor()
    await band.getByText('Chest pain and breathlessness').waitFor()
    await band.getByRole('button', {name: 'Accept and talk'}).waitFor()
    await page.getByRole('list', {name: 'Who has been alerted'}).first().waitFor()

    const row = page.locator('.calllist li').filter({hasText: 'Sunita Patel'})
    await row.getByText('MRN 2410311').waitFor()
    for (const name of ['Listen', 'Join', 'Take over']) await row.getByRole('button', {name, exact: true}).waitFor()
    assert.equal(await page.getByText(callA.slice(0, 8)).count(), 0, 'no call ids on the page')

    // The caller who hung up is not waiting: it sits in its own folded list, written up on demand.
    const writeups = page.locator('details.writeups')
    await writeups.getByText('Hung up before staff answered').waitFor()
    assert.equal(await page.locator(`.hlist li[data-call="${gone}"]`).count(), 0, 'hung-up caller is not in the waiting list')
    if (!await writeups.evaluate(element => element.open)) await writeups.locator('summary').click()
    await writeups.getByRole('button', {name: 'Write up'}).click()
    await writeups.getByLabel('What happened').waitFor()

    await row.getByRole('button', {name: 'Listen', exact: true}).click()
    await page.getByRole('alert').filter({hasText: 'Another supervisor is already on this call'}).waitFor()
    await page.getByRole('button', {name: 'Dismiss'}).click()

    await page.getByRole('button', {name: 'What happened on the call with Sunita Patel'}).click()
    const drawer = page.getByRole('complementary', {name: 'Call timeline'})
    await drawer.getByText('Sunita Patel').waitFor()
    await drawer.getByRole('button', {name: 'Close timeline'}).click()
    if (shots) await page.screenshot({path: shots + '/desk-supervisor-live.png', fullPage: true})

    await nav.getByRole('link', {name: 'Follow-ups'}).click()
    const draftRow = page.locator('.drafts-table tbody tr').filter({hasText: 'Sunita Patel'})
    await draftRow.getByText('MRN 2410311').waitFor()
    await draftRow.getByRole('button', {name: 'Send'}).click()
    await page.waitForFunction(() => true)
    assert.deepEqual(sent, ['7'], 'Send posts that one draft')

    await nav.getByRole('link', {name: 'Appointments'}).click()
    await page.getByRole('heading', {level: 1, name: 'Appointments'}).waitFor()
    await page.getByRole('button', {name: /Sunita Patel/}).first().click()
    await page.getByRole('button', {name: 'Open patient'}).waitFor()

    for (const [old, now] of [['overview', 'Live'], ['coverage', 'Settings'], ['visits', 'Follow-ups'], ['verify', 'Patients']]) {
      await page.goto(base + 'staff#' + old)
      await nav.locator('a[aria-current="page"]', {hasText: now}).waitFor()
    }
    await page.close()
  }

  // Reception: the same desk, no supervisor controls, follow-ups readable but not sendable.
  {
    const {page, sent, nav} = await desk(browser, 'receptionist', 'mira.demo')
    assert.equal(await nav.getByRole('link', {name: 'Settings'}).count(), 0, 'no Settings for reception')
    await page.locator('.urgent-band').getByText('priya.nurse is being called.').waitFor()
    const row = page.locator('.calllist li').filter({hasText: 'Sunita Patel'})
    await row.waitFor()
    assert.equal(await row.getByRole('button', {name: 'Listen', exact: true}).count(), 0, 'no Listen for reception')
    await page.locator('details.writeups').getByText('A supervisor writes this up').waitFor({state: 'attached'})
    await nav.getByRole('link', {name: 'Follow-ups'}).click()
    const draftRow = page.locator('.drafts-table tbody tr').filter({hasText: 'Sunita Patel'})
    await draftRow.getByRole('button', {name: 'Read'}).click()
    await page.getByText('Waiting for a supervisor').waitFor()
    assert.equal(await page.getByRole('button', {name: 'Send', exact: true}).count(), 0, 'reception cannot send')
    assert.deepEqual(sent, [])
    await page.close()
  }

  // Nurse: the same desk, with the urgent caller to accept on the Live page.
  {
    const {page, nav} = await desk(browser, 'triage_nurse', 'priya.nurse')
    assert.equal(await nav.getByRole('link', {name: 'Settings'}).count(), 0)
    await page.locator('.urgent-band').getByRole('button', {name: 'Accept and talk'}).waitFor()
    await page.locator(`.hlist li[data-call="${urgent}"]`).getByRole('button', {name: 'Accept and join'}).waitFor()
    await page.close()
  }

  // Phone width: every page fits.
  {
    const {page} = await desk(browser, 'supervisor', 'arun.demo', 390)
    for (const view of ['live', 'appointments', 'followups', 'patients', 'link', 'settings']) {
      await page.goto(base + 'staff#' + view)
      await page.getByRole('heading', {level: 1}).waitFor()
      await page.waitForTimeout(300)
      await noSideScroll(page, view)
      if (shots) await page.screenshot({path: shots + '/desk-390-' + view + '.png', fullPage: true})
    }
    await page.close()
  }

  // The wall screen: big name, MRN and reason while someone urgent waits.
  {
    const {page} = await desk(browser, 'supervisor', 'arun.demo')
    await page.goto(base + 'wall')
    await page.locator('.wall.red').getByRole('heading', {name: /Ramesh Iyer/}).waitFor()
    await page.getByText('MRN 2410118').first().waitFor()
    await page.close()
  }

  console.log('PASS: one desk for supervisor, reception and nurse; names and MRNs; urgent band, ladder and wall; follow-ups need a supervisor')
} finally {
  await browser?.close()
  await server.close()
}
