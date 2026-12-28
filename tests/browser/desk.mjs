// Run after npm run build in apps/web. Offline: vite preview plus page.route fixtures for the one staff desk, connected to
// a hospital. Every signed-in member of staff gets the same desk. Checks the pages in the top menu, names and MRNs instead of
// call ids, the urgent band with what the caller said and its accept button, a call another desk has taken, call controls
// for everyone, hung-up callers kept out of the waiting list, the call history with a transcript in order, messages that
// go out on their own with a pause per kind, the appointments as a card per doctor, the written summary of a call, old bookmarks, a
// supervision 409 alert, the call details drawer, and no sideways scroll at phone width. Set SHOT_DIR to also write
// screenshots.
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

// takenBy: null while every desk is being alerted, or the username of the desk that accepted.
function handoffs(takenBy) {
  return [
    {call: urgent, reason: 'Chest pain and breathlessness', urgency: 'Urgent', level: 1, levelName: 'Possible emergency', state: takenBy ? 'Staff accepted' : 'Queued',
      owner: takenBy, context: {}, summary: 'Caller says his father has chest pain since morning.', canAccept: !takenBy,
      canResolve: false, patient: ramesh, number: '98******18', phonesAfter: 60, brief: {wanted: 'Has not said what they need yet.', did: [], now: 'Waiting for staff to pick up'}, lastSaid: ['(date of birth)', '(date of birth)', 'My father has chest pain since morning.', 'He is breathing fast.'],
      history: [{kind: 'requested', at: ago(40), detail: {}}, {kind: 'alerted', at: ago(39), detail: {desks: '3'}},
        ...(takenBy ? [{kind: 'accepted', at: ago(20), detail: {by: takenBy}}] : [])]},
    {call: gone, reason: 'Caller hung up', urgency: 'Urgent', state: 'Waiting for staff', owner: null, context: {}, summary: '',
      canAccept: false, canResolve: true, ended: true, patient: null, number: '98******21', brief: {wanted: 'Asking about parking.', did: [], now: null}, history: [{kind: 'requested', at: ago(3600), detail: {}}]},
  ]
}
const day = (date, now) => ({day: date, now, doctors: [{id: 1, code: 'AR', name: 'Dr Anil Rao', room: 'A-04', department: 'General Medicine',
  department_code: 'general', slots: [
    {id: 11, starts: date + 'T09:30', status: 'booked', appointment: {id: 501, reference: 'APT-501', status: 'booked', visit_type: 'new',
      source: 'voice reception', token: null, patient: sunita}},
    {id: 12, starts: date + 'T09:45', status: 'open', appointment: null},
    {id: 13, starts: date + 'T10:00', status: 'blocked', appointment: null}]}]})
const message = {id: 7, kind: 'reminder', reference: 'APT-501', patient: 311, name: sunita.name, mrn: sunita.mrn, language: 'en-IN',
  visitAt: '2026-12-18T09:30', doctor: 'Dr Anil Rao', department: 'General Medicine', status: 'waiting', dueAt: ago(-3600),
  body: 'Nivara Hospital: Reminder: your appointment with Dr Anil Rao is tomorrow at 9:30 am.', decidedBy: null, decidedAt: null, problem: null, onWhatsapp: true}
const rules = paused => ['reminder', 'after-visit', 'missed-visit'].map(kind => ({kind, paused: paused.includes(kind), changedBy: null, changedAt: null}))
const callItem = {call: callA, at: ago(600), seconds: 74, live: false, language: 'en', channel: 'web', patient: sunita,
  asked: 'Book a general medicine visit', summary: 'Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am', todo: false, wanted: 'Wanted to book a visit.',
  did: [{text: 'Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am', kind: 'done'}], next: {text: 'They come in on Fri 18 Dec, 9:30 am.', todo: false}, now: null, outcome: 'Booked', tone: 'done', flags: [], handledBy: 'Vocura', reason: null,
  turns: 3, instant: 1, ms: 900}
const cutOff = {...callItem, call: '00000000-0000-4000-8000-0000000000c9', at: ago(900), patient: null, number: '98******68', wanted: 'Said they have chest pain.',
  summary: 'Urgent. They hung up before staff answered', did: [{text: 'Urgent. They hung up before staff answered', kind: 'open', handoff: true}],
  next: {text: 'Call them back. They hung up before staff answered.', todo: true}, todo: true, outcome: 'Urgent: hung up', tone: 'urgent', flags: ['urgent', 'call back'], reason: 'Urgent'}
const history = {calls: [callItem, cutOff], unanswered: [{call: callA, at: ago(500), said: 'Is there an ATM?'}],
  today: {calls: 1, byVocura: 1, booked: 1, answered: 0, toStaff: 0, urgent: 0, unanswered: 1, hindi: 0, answerMs: 900, byHour: [{hour: 9, calls: 1}]}}
const transcript = {number: '98******45', call: callA, at: ago(600), endedAt: ago(526), language: 'en', channel: 'web', patient: sunita, recorded: true,
  summary: {wanted: 'Wanted to book a visit.', did: [{text: 'Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am', kind: 'done'}],
    next: {text: 'They come in on Fri 18 Dec, 9:30 am. A reminder goes out the day before.', todo: false}}, lines: [
  {at: ago(598), who: 'caller', text: 'I want to see a general medicine doctor.'},
  {at: ago(596), who: 'vocura', text: 'The next opening is Friday at 9:30 am with Dr Anil Rao. Shall I book it?', instant: false, ms: 1400},
  {at: ago(590), who: 'caller', text: 'Yes please.'},
  {at: ago(589), who: 'step', kind: 'booking.confirmed', text: 'Booked APT-501 with Dr Anil Rao'},
  {at: ago(588), who: 'vocura', text: 'Your appointment is confirmed.', instant: true, ms: 30}]}

async function desk(browser, username, {width = 1280, scale = 1, takenBy = null} = {}) {
  const page = await browser.newPage({viewport: {width, height: 860}, deviceScaleFactor: scale})
  page.setDefaultTimeout(6000)
  const claimed = [], read = [], paused = [], notes = [], taken = [], rung = []
  const json = (route, body, status = 200) => route.fulfill({status, json: body})
  await page.addInitScript(name => sessionStorage.setItem('vocura.console.ticket','fixture-ticket'), username)
  await page.route('**/api/**', route => json(route, []))
  await page.route('**/api/staff/notices*', route => json(route, {items: []}))
  await page.route('**/api/staff/session', route => json(route, {username, role: 'receptionist'}))
  await page.route('**/api/staff/events*', route => route.fulfill({status: 200, contentType: 'text/event-stream', body: ': open\n\n'}))
  await page.route('**/api/staff/handoffs', route => json(route, handoffs(takenBy)))
  await page.route('**/api/staff/handoffs/*/resolve', route => { notes.push(route.request().postDataJSON()); return json(route, {resolved: true}) })
  await page.route('**/api/staff/active-calls', route => json(route, [
    {call: urgent, language: 'en-IN', stage: 'Staff handoff', patient: ramesh},
    {call: callA, language: 'hi-IN', stage: 'Booking confirmation', patient: sunita, brief: {wanted: 'Asking about visiting hours. Wants to book a visit.',
      did: [{text: 'Answered 1 question', kind: 'done'}], now: 'Deciding on Dr Anil Rao, Fri 18 Dec, 9:30 am'}}]))
  await page.route('**/api/staff/desk/link?brief=1', route => json(route, {connected: true, enabled: true, problem: null, demo: true}))
  await page.route('**/api/staff/line', route => json(route, {lines: 6, reserve: 2, inUse: 6, waiting: 2, urgentWaiting: 0, longestSeconds: 41, mostToday: 6}))
  await page.route('**/api/staff/pager', route => json(route, {configured: true}))
  await page.route('**/api/staff/fast-answers', route => json(route, {ready: 34, used: 120, unsure: 0}))
  await page.route('**/api/staff/desk/day*', route => {
    const asked = new URL(route.request().url()).searchParams.get('day') ?? '2026-12-16'
    return json(route, day(asked, '2026-12-16T08:00:00'))
  })
  await page.route('**/api/staff/desk/departments/history*', route => json(route, {from: '2026-12-03', until: '2026-12-16',
    departments: [['general', 'General Medicine'], ['eye', 'Ophthalmology']].map(([code, name], k) => ({code, name, days: Array.from({length: 14}, (_, i) => ({
      day: '2026-12-' + String(3 + i).padStart(2, '0'), slots: 20, booked: 10 + k + (i % 4), seen: 9 + (i % 3), missed: 1, cancelled: 0, by_voice: 2, new_visits: 3}))}))}))
  await page.route('**/api/staff/desk/departments*', route => json(route, {...departments, day: new URL(route.request().url()).searchParams.get('day') ?? departments.day}))
  await page.route('**/api/staff/desk/doctors/*/day*', route => json(route, doctorDay))
  await page.route('**/api/staff/desk/waiting/*/end', route => { ended.push(route.request().url().split('/').at(-2)); return json(route, {ended: true}) })
  await page.route('**/api/staff/desk/callers*', route => json(route, {[callA]: sunita, [urgent]: ramesh}))
  await page.route('**/api/staff/desk/patients/311', route => json(route, {...sunita, sex: 'F', age: 34, phone: '••••••2345',
    appointments: [{appointment: {id: 501, reference: 'APT-501', status: 'booked', visit_type: 'new', source: 'voice reception',
      starts: '2026-12-18T09:30', doctor: 'Dr Anil Rao', department: 'General Medicine', room: 'A-04', token: null}, bill: null, lab: []},
      {appointment: {id: 490, reference: 'APT-490', status: 'completed', visit_type: 'new', source: 'front desk', starts: '2026-12-02T09:30', doctor: 'Dr Anil Rao',
        department: 'General Medicine', room: 'A-04', token: 4}, bill: null, lab: [{test: 'Lipid profile', status: 'processing'}]}],
    care: [{id: 'recall-3', kind: 'long-term', label: 'Diabetes check-up', due: '2027-03-01', every_months: 3, doctor: 'Dr Anil Rao'}], onWhatsapp: true,
    messages: [], calls: [callItem], due: [{id: 7, kind: 'reminder', dueAt: ago(-3600), visitAt: '2026-12-18T09:30'}]}))
  await page.route(url => url.pathname === '/api/staff/calls', route =>
    json(route, new URL(route.request().url()).searchParams.has('page') ? history : {
      ...history, calls:[{...callItem, live:true, seconds:null, outcome:'Still on the line'}, callItem, cutOff]}))
  await page.route('**/api/staff/calls/*/transcript', route => json(route, {...transcript, number: rung.length ? null : transcript.number}))
  await page.route('**/api/staff/calls/*/callback', route => { rung.push(1); return json(route, {id: 9}) })
  await page.route(url => url.pathname === '/api/staff/outreach', route =>
    json(route, new URL(route.request().url()).searchParams.get('view') === 'due' ? [message] : []))
  await page.route('**/api/staff/desk/messages*', route => json(route, [
    {id: 2, at: ago(600), kind: 'reminder', body: 'Your visit is tomorrow.', source: 'voice reception', patient: sunita, whatsapp: true},
    {id: 1, at: ago(900), kind: 'confirmation', body: 'Your visit is confirmed.', source: 'voice reception', patient: ramesh, whatsapp: false}]))
  await page.route('**/api/staff/outreach/rules', route => {
    if (route.request().method() === 'PUT') {
      const {kind, paused: pause} = route.request().postDataJSON()
      if (pause) paused.push(kind)
    }
    return json(route, rules(paused))
  })
  await page.route(url => url.pathname === '/api/staff/callbacks', route => json(route, [{id: 4, call: null, source: 'queue', phone: '+919812345621',
    language: 'en-IN', reason: '', urgent: false, state: 'queued', owner: null, attempts: 0, nextAttemptAt: null, createdAt: '2026-05-04T09:40:00+05:30', due: true},
    // Where WhatsApp is set up: one not written to yet, one waiting for an answer, one who answered.
    {id: 6, call: null, source: 'staff', phone: '+919812345633', language: 'en-IN', reason: 'Line went dead', urgent: true, state: 'assigned', owner: username, attempts: 0,
      nextAttemptAt: null, createdAt: '2026-05-04T09:41:00+05:30', due: true, canMessage: true, trail: []},
    {id: 7, call: null, source: 'staff', phone: '+919812345644', language: 'en-IN', reason: 'Asked for staff', urgent: false, state: 'assigned', owner: username, attempts: 0,
      nextAttemptAt: null, createdAt: '2026-05-04T09:42:00+05:30', due: true, canMessage: true, trail: [{at: ago(60), action: 'messaged', result: 'sent', note: null}]},
    {id: 8, call: null, source: 'staff', phone: '+919812345655', language: 'en-IN', reason: 'Asked for staff', urgent: true, state: 'assigned', owner: username, attempts: 0,
      nextAttemptAt: null, createdAt: '2026-05-04T09:43:00+05:30', due: true, canMessage: true, trail: [{at: ago(60), action: 'messaged', result: 'sent', note: null},
        {at: ago(20), action: 'answered', result: 'call_me', note: null}, {at: ago(10), action: 'answered', result: 'wrote', note: 'I am at home'}]},
    {id: 5, call: null, source: 'handoff', phone: null, language: 'en-IN', reason: 'Dr Rao was so kind to my mother', urgent: false, state: 'queued', owner: null, attempts: 0,
      nextAttemptAt: null, createdAt: '2026-05-04T09:45:00+05:30', due: true}]))
  const saw = {language: 'en', doctor: 'Dr Anil Rao', visitAt: '2026-12-16T09:30:00', said: [], problem: null, dueAt: ago(-50000), askedAt: ago(900), answeredAt: null,
    bookedFor: null, owner: null, closedAt: null, closedBy: null, needs: null, attention: false}
  await page.route('**/api/staff/checkins', route => json(route, {ready: true, items: [
    {...saw, id: 21, patient: 311, name: 'Sunita Rao', mrn: '2410311', phone: '98******45', state: 'worse', needs: 'worse', attention: true, answeredAt: ago(60),
      said: [{at: ago(60), words: 'The pain is back since last night'}], bookedFor: '2026-12-18T16:30:00', owner: taken.includes('21') ? username : null},
    {...saw, id: 22, patient: 312, name: 'Imran Shaikh', mrn: '2410312', phone: '98******46', state: 'asked'},
    {...saw, id: 23, patient: 313, name: 'Leela Menon', mrn: '2410313', phone: '98******47', state: 'better', answeredAt: ago(300)},
    {...saw, id: 24, patient: 314, name: 'Farah Khan', mrn: '2410314', phone: '98******48', state: 'waiting', askedAt: null},
    {...saw, id: 25, patient: 315, name: 'Kiran Joshi', mrn: '2410315', phone: '98******49', state: 'asked', kind: 'report', label: 'Lipid profile', careOn: '2026-12-16'},
    {...saw, id: 26, patient: 316, name: 'Meera Nair', mrn: '2410316', phone: '98******50', state: 'waiting', askedAt: null, kind: 'vaccine', label: 'MMR vaccine', careOn: '2026-12-24'}]}))
  await page.route('**/api/staff/desk/visits/490/*', route => { taken.push(route.request().url().split('/').at(-1) + ' ' + JSON.stringify(route.request().postDataJSON())); return json(route, {}) })
  await page.route('**/api/staff/checkins/*/*', route => { const [id, what] = route.request().url().split('/').slice(-2)
    taken.push(id, what); return json(route, {ok: true, sent: true, why: null}) })
  await page.route('**/api/staff/desk/visits/501/seen', route => { taken.push('seen'); return json(route, {seen: true, checkin: 24}) })
  await page.route('**/api/staff/callbacks/*/attempts', route => { read.push(route.request().postDataJSON().result); return json(route, {state: 'completed', attempts: 1}) })
  await page.route('**/api/staff/callbacks/*/message', route => { claimed.push('message ' + route.request().url().split('/').at(-2)); return json(route, {sent: true, why: null}) })
  await page.route('**/api/staff/callbacks/*/claim', route => { claimed.push(route.request().url().split('/').at(-2)); return json(route, {owner: username}) })
  await page.route('**/api/staff/calls/*/supervision', route => json(route, {detail: 'Someone else is already on this call'}, 409))
  await page.route('**/api/staff/calls/*/timeline', route => json(route, {call: route.request().url().split('/').at(-2),
    events: [{seq: 1, kind: 'handoff.requested', at: ago(40), detail: {}}], fields: {intake: null, returnPurpose: null}}))
  await page.goto(base + 'staff#live')
  await page.getByRole('heading', {level: 1, name: /^Good (morning|afternoon|evening), Mira/}).waitFor()
  return {page, claimed, read, paused, notes, taken, nav: page.getByRole('navigation', {name: 'Desk pages'})}
}

const doctor = {id: 2, code: 'D02', name: 'Dr Kavita Iyer', room: 'A-06', qualification: 'MBBS, MD (Medicine)', languages: ['en', 'hi'],
  clinic: 'gen-iyer', slots: 14, booked: 10, waiting: 1, seen: 3, missed: 0, by_voice: 4, new_visits: 2, blocked: 0, free_left: 3,
  week_slots: 70, week_booked: 62, weekFill: 89, next_free: '2026-12-17T16:30:00', first_slot: null, last_slot: null}
const departments = {day: '2026-12-17', now: '2026-12-17T10:00:00',
  departments: [{code: 'general', name: 'General Medicine', location: 'Ground floor, Block A', doctors: [doctor], waiting: 1, weekFill: 89,
    booked: 10, seen: 3, waiting_room: 1, missed: 0, free_left: 3, by_voice: 4, slots: 14, nextFree: '2026-12-17T16:30:00'}],
  summary: {calls: 12, byVocura: 10, booked: 6, answered: 4, toStaff: 2, urgent: 1, unanswered: 1, hindi: 3, answerMs: 900},
  suggestions: [{tone: 'act', text: 'General Medicine is 89% booked for the next 7 days.', why: 'An extra session would take the pressure off.', go: 'appointments'}],
  waitingList: [{id: 1, status: 'waiting', wanted: '2026-12-18', period: 'morning', backup: '2026-12-19T09:30:00', movedTo: null,
    department: 'General Medicine', doctor: 'Dr Kavita Iyer', call: callA, patient: {id: 311, name: 'Sunita Rao', mrn: '2410311'}}]}
const doctorDay = {day: '2026-12-17', doctor: {id: 2, name: 'Dr Kavita Iyer', room: 'A-06', qualification: 'MBBS, MD', department: 'General Medicine',
    location: 'Ground floor, Block A'},
  patients: [{starts: '2026-12-17T09:30:00', appointment: 41, reference: 'APT-41', status: 'booked', visit_type: 'follow-up', source: 'voice',
    patient: {id: 311, name: 'Sunita Rao', mrn: '2410311', language: 'hi'}, age: 34, sex: 'F', calls: [{call: callA, at: '2026-12-16T10:00:00'}],
    notes: [{tone: 'plain', text: 'Last seen 2 Dec by Dr Anil Rao (General Medicine)'}, {tone: 'lab', text: 'CBC from the last visit is ready'},
      {tone: 'watch', text: 'Missed 1 earlier visit'}, {tone: 'plain', text: 'Moved up from the waiting list'}]}],
  counts: {total: 1, new: 0, followUp: 1, hindi: 1, labs: 1, missedBefore: 1, owed: 0}}

const ended = []

const noSideScroll = async (page, where) => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
  'no sideways scroll on ' + where)

let browser
try {
  browser = await chromium.launch({channel: 'chrome', headless: true})

  // Any member of staff: every page, the urgent caller to accept, call controls, the history and messages.
  {
    const {page, claimed, read, paused, notes, taken, nav} = await desk(browser, 'mira.demo')
    for (const name of ['Home', 'Calls', 'Appointments', 'Departments', 'Patients', 'Messages', 'Settings'])
      assert.equal(await nav.getByRole('link', {name}).count(), 1, 'menu has ' + name)
    assert.equal(await nav.getByRole('link', {name: 'Hospital link'}).count(), 0, 'no Hospital link')
    assert.equal(await page.getByText(/supervisor|triage nurse|front desk/i).count(), 0, 'no role or front desk wording')
    const band = page.locator('.hlist .hcard.urgent')
    await page.locator('.glance').getByText('visit booked', {exact: true}).waitFor()
    // Three places: an emergency is never mixed with a calm caller or with work that can wait.
    const lane = name => page.getByRole('region', {name, exact: true})
    await lane('Urgent').locator('.hcard.urgent').waitFor()
    await lane('Urgent').getByRole('region', {name: 'Patients who feel worse after a visit'}).getByText('Sunita Rao').waitFor()
    assert.equal(await lane('Urgent').locator('.lane-count').innerText(), '5', 'the caller, one unwell, two to call back, one who hung up')
    assert.equal(await lane('On the phone now').locator('.callrow').count(), 1)
    assert.equal(await lane('To do').locator('.lane-count').innerText(), '3', 'three calm call-backs')
    for (const calm of ['On the phone now', 'To do']) assert.equal(await lane(calm).locator('.hcard.urgent, .cb.is-urgent').count(), 0, 'nothing urgent under ' + calm)
    await page.locator('.home-hero').getByText('1 urgent caller on the line, 4 more urgent callers to get back to and 3 things to do.').waitFor()
    // Many people at once: the lines in use, those kept for emergencies, and who is waiting for one.
    await page.locator('.lines').getByText('6 of 6 lines in use').waitFor()
    assert.equal(await page.locator('.line-marks li.on').count(), 6, 'a mark per call')
    assert.equal(await page.locator('.line-marks li.keep').count(), 2, 'the lines kept for emergencies')
    await page.locator('.lines').getByText('2 callers waiting for a line, longest 41 sec').waitFor()
    await page.locator('.lines').getByText('Most at once today: 6').waitFor()
    // Each finished call is one plain line on the home page; the bars nobody could read are gone.
    await page.locator('.latest').getByText('Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am').waitFor()
    assert.equal(await page.locator('.day-strip').count(), 0, 'no bar strips')
    assert.equal(await page.locator('.urgent-band').count(),0,'single live queue')
    assert.equal(await page.locator('.calllist [data-call="' + urgent + '"]').count(),0)
    assert.equal(await page.getByRole('button',{name:'Accept and talk'}).count(),1)
    await band.locator('summary').click()
    await band.getByText('Ramesh Iyer').waitFor()
    await band.getByText('MRN 2410118').waitFor()
    await band.getByText('Chest pain and breathlessness').waitFor()
    await band.getByText('Number 98•• ••18 is saved in case the line drops').waitFor()
    await band.getByRole('button', {name: 'Accept and talk'}).waitFor()
    await page.getByText('My father has chest pain since morning.').first().waitFor()
    await page.getByRole('list', {name: 'Who has been alerted'}).first().getByText('Shown on every desk').waitFor()

    assert.equal(await page.getByText(/date of birth/i).count(), 0, 'hidden answers are left out, not listed')
    // Regression for an action group covering the MRN and reducing the stage to one word per line.
    for (const width of [320, 390, 820, 1024, 1280, 1536, 1920]) {
      await page.setViewportSize({width, height:860})
      await page.evaluate(() => document.fonts.ready)
      await noSideScroll(page, 'urgent desk at ' + width)
      const menu = page.getByRole('button', {name: 'Menu', exact: true})
      const folded = await menu.isVisible()
      if (folded) await menu.click()
      assert.ok(await nav.evaluate(el => el.scrollWidth <= el.clientWidth + 1), 'navigation at ' + width)
      if (folded) await page.getByRole('button', {name: 'Close', exact: true}).click()
      assert.ok(await page.locator('.callrow').evaluateAll(rows => rows.length > 0 && rows.every(row => {
        const main = row.querySelector('.callrow-main').getBoundingClientRect()
        const actions = row.querySelector('.callrow-acts').getBoundingClientRect()
        return main.width > 160 && main.bottom <= actions.top && actions.right <= row.getBoundingClientRect().right + 1
      })), 'caller details clear of controls at ' + width)
    }
    await page.setViewportSize({width:1280, height:860})
    const row = page.locator('.calllist li').filter({hasText: 'Sunita Patel'})
    await row.getByText('MRN 2410311').waitFor()
    // What the caller wants and what they are doing now is on the card, with nothing to open.
    await row.getByText('Asking about visiting hours. Wants to book a visit.').waitFor()
    await row.getByText('Deciding on Dr Anil Rao, Fri 18 Dec, 9:30 am').waitFor()
    for (const name of ['Listen', 'Join in', 'Take over']) await row.getByRole('button', {name, exact: true}).waitFor()
    assert.equal(await page.getByText(callA.slice(0, 8)).count(), 0, 'no call ids on the page')

    // The caller who hung up is not waiting: it sits in its own folded list, written up on demand by anyone.
    const writeups = page.getByRole('region', {name: 'Urgent callers who hung up'})
    assert.equal(await page.locator(`.hlist li[data-call="${gone}"]`).count(), 0, 'hung-up caller is not in the waiting list')
    await writeups.getByText('Asking about parking.').waitFor()
    assert.equal(await writeups.getByRole('textbox').count(), 0, 'no notes to type')
    await writeups.getByRole('button', {name: 'Call back 98•• ••21'}).click()
    for (let i = 0; i < 20 && !notes.length; i++) await page.waitForTimeout(100)
    assert.deepEqual(notes, [{note: 'Calling them back', call_back: true}], 'it goes on the call-back list')

    await row.getByRole('button', {name: 'Listen', exact: true}).click()
    await page.getByRole('alert').filter({hasText: 'Someone else is already on this call'}).waitFor()
    await page.getByRole('button', {name: 'Dismiss'}).click()

    await page.getByRole('button', {name: 'Read the call with Sunita Patel'}).click()
    const drawer = page.getByRole('complementary', {name: 'This call'})
    await drawer.getByText('Wanted to book a visit.').waitFor()
    await drawer.getByText('Your appointment is confirmed.').waitFor()
    await drawer.getByRole('button', {name: 'Close this call'}).click()
    // Call-backs sit beside the live calls, number half hidden; taking one posts a claim.
    const callback = page.locator('.need-group[aria-label="Patients to call back"] .cb').first()
    await callback.getByText('98•• ••21').waitFor()
    assert.equal(await page.getByText('+919812345621').count(), 0, 'full number not on the page')
    await callback.getByRole('button', {name: "I'll call back"}).click()
    for (let i = 0; i < 20 && !claimed.length; i++) await page.waitForTimeout(100)
    assert.deepEqual(claimed, ['4'])
    // Something a caller asked us to pass on, with no number: staff read it, nobody is rung.
    const message = page.locator('.need-group[aria-label="Patients to call back"] .cb').filter({hasText: 'Dr Rao was so kind'})
    await message.getByText('Dr Rao was so kind to my mother').waitFor()
    assert.equal(await message.getByRole('button', {name: "I'll call back"}).count(), 0)
    await message.getByRole('button', {name: 'Mark as read'}).click()
    for (let i = 0; i < 20 && !read.length; i++) await page.waitForTimeout(100)
    assert.deepEqual(read, ['read'])
    // Writing to a caller on WhatsApp, waiting for the answer, and the answer itself.
    const cut = page.locator('.need-group[aria-label="Urgent patients to call back"] .cb').filter({hasText: 'Line went dead'})
    await cut.getByRole('button', {name: 'Message on WhatsApp'}).click()
    for (let i = 0; i < 20 && claimed.length < 2; i++) await page.waitForTimeout(100)
    assert.deepEqual(claimed, ['4', 'message 6'])
    const sent = page.locator('.need-group[aria-label="Patients to call back"] .cb').filter({hasText: 'WhatsApp sent at'})
    assert.equal(await sent.count(), 1)
    assert.equal(await sent.getByRole('button', {name: 'Message on WhatsApp'}).count(), 0, 'not sent twice')
    const answer = page.getByRole('list', {name: 'Their answer on WhatsApp'})
    await answer.getByText('Wants you to call now').waitFor()
    await answer.getByText('“I am at home”').waitFor()
    if (shots) await page.locator('.board').screenshot({path: shots + '/whatsapp-answers.png'})
    await page.getByRole('heading', {name: /^Doctors (today|tomorrow)|^Tomorrow/}).waitFor()
    assert.equal(await page.getByText('OPD day').count(), 0, 'no OPD day ribbon')
    if (shots) for (const width of [1440, 1280, 390]) {
      await page.setViewportSize({width, height: 2400})
      await page.waitForTimeout(300)
      await page.screenshot({path: `${shots}/desk-live-${width}.png`})
    }
    await page.setViewportSize({width: 1280, height: 860})

    // Calls: the day's calls, then the transcript in the order it was said, with the booking step between.
    await nav.getByRole('link', {name: 'Home'}).click()
    await page.locator('.latest li').filter({hasText: 'Caller not identified'}).getByText('98•• ••68').waitFor()
    if (shots) await page.locator('.latest').screenshot({path: shots + '/desk-latest.png'})
    await nav.getByRole('link', {name: 'Calls'}).click()
    await page.getByRole('heading', {level: 1, name: 'Calls'}).waitFor()
    await page.getByRole('tab', {name: /Questions we couldn’t answer \(1\)/}).click()
    await page.getByText('“Is there an ATM?”').waitFor()
    await page.getByRole('tab', {name: 'All calls'}).click()
    // Who, what they wanted and what happened are on the line itself; nothing opens until somebody asks.
    const line = page.locator('.call-line').filter({hasText: 'Sunita Patel'})
    for (const text of ['Wanted to book a visit.', 'Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am']) await line.getByText(text).waitFor()
    assert.equal(await page.locator('.transcript').count(), 0, 'no call is opened by itself')
    // A caller we could not name is told apart by the number they rang from.
    await page.locator('.call-line').filter({hasText: 'Caller not identified'}).getByText('98•• ••68').waitFor()
    assert.equal(await page.locator('.number-hint').count(), 1)
    if (shots) await page.screenshot({path: shots + '/desk-calls-list.png', fullPage: true})
    await line.getByRole('button').click()
    // The written summary comes first: what they wanted, what happened, what is next.
    if (shots) await page.screenshot({path: shots + '/desk-ring-back.png'})
    await page.getByRole('button', {name: 'Call back 98•• ••45'}).click()        // the number a phone caller rang from
    await page.getByText('On your list.').waitFor()
    const sum = page.locator('.transcript .call-sum')
    await sum.getByText('Wanted to book a visit.').waitFor()
    await sum.getByText('Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am').waitFor()
    await sum.getByText(/They come in on Fri 18 Dec/).waitFor()
    const said = page.locator('.transcript .convo > li')
    assert.equal(await said.first().isVisible(), false, 'the conversation stays folded')
    await page.locator('.transcript').getByText('Read what was said').click()
    await said.filter({hasText: 'Your appointment is confirmed.'}).waitFor()
    const order = await said.evaluateAll(items => items.map(item => item.className))
    assert.deepEqual(order, ['convo-caller', 'convo-vocura', 'convo-caller', 'convo-step', 'convo-vocura'], 'transcript in order')
    assert.equal(await page.locator('.transcript').getByText(/Answered at once|Replied in/).count(), 0, 'no reply timings in the conversation')
    assert.equal(await page.locator('.transcript').getByText('See how long each step took').count(), 0, 'staff are not shown step timings')
    if (shots) await page.screenshot({path: shots + '/desk-calls.png', fullPage: true})

    // Follow-ups: whoever feels worse comes first, here and on the home page, until somebody takes them.
    const worse = page.locator('.cb').filter({hasText: 'Sunita Rao'})
    await page.locator('.link-band').getByText('Sunita Rao needs someone after their visit.').waitFor()
    await nav.getByRole('link', {name: 'Messages'}).click()
    assert.equal(await nav.getByRole('link', {name: 'Follow-ups'}).count(), 0, 'follow-ups live inside Messages')
    await page.locator('[role=tab][aria-selected=true]', {hasText: 'Follow-ups'}).waitFor()
    assert.equal(await page.locator('.link-band').count(), 0, 'not said twice on its own page')
    for (const text of ['Feels worse', '“The pain is back since last night”', 'Booked with the doctor: Fri, 18 Dec, 4:30 pm']) await worse.getByText(text).waitFor()
    for (const [name, text] of [['Imran Shaikh', 'No answer yet'], ['Leela Menon', 'Feels better'], ['Farah Khan', 'Not asked yet']])
      await page.locator('.fu-list li').filter({hasText: name}).getByText(text).waitFor()
    if (shots) await page.screenshot({path: shots + '/desk-followups.png', fullPage: true})
    await page.setViewportSize({width: 390, height: 860})
    await noSideScroll(page, 'follow-ups on a phone')
    if (shots) await page.screenshot({path: shots + '/desk-followups-phone.png', fullPage: true})
    await page.setViewportSize({width: 1280, height: 860})
    await page.locator('.fu-list li').filter({hasText: 'Farah Khan'}).getByRole('button', {name: 'Ask now'}).click()
    await worse.getByRole('button', {name: 'I’ll take this'}).click()
    await worse.getByRole('link', {name: /^Call/}).waitFor()
    await worse.getByRole('button', {name: 'Done'}).click()
    assert.deepEqual(taken, ['24', 'ask', '21', 'take', '21', 'done'])
    await page.goto(base + 'staff#patients?id=311')
    // What follows a finished visit: a report that is ready, and the doctor's date to be seen again.
    const after = page.getByRole('region', {name: 'After the visit'})
    await after.getByText('every 3 months').waitFor()
    await after.getByRole('button', {name: 'Mark as ready'}).click()
    await after.getByText('WhatsApp will tell the patient').waitFor()
    await after.getByRole('button', {name: 'See them again'}).click()
    await after.getByRole('button', {name: 'Vaccination'}).click()
    await after.getByRole('button', {name: '2 weeks'}).click()
    if (shots) await page.screenshot({path: shots + '/desk-care.png', fullPage: true})
    await after.getByRole('button', {name: 'Save reminder'}).click()
    await after.getByText('Saved.').waitFor()
    assert.ok(taken.includes('lab {"test":"Lipid profile","ready":true}'), String(taken))
    assert.ok(taken.some(t => /^recalls \{"kind":"vaccine","topic":"mmr","due":"20\d\d-\d\d-\d\d","every_months":null\}$/.test(t)), String(taken))
    await page.getByRole('button', {name: /mark as seen/i}).click()
    await page.getByText('Seen. WhatsApp asks Sunita how they feel in 3 days.').waitFor()
    if (shots) await page.screenshot({path: shots + '/desk-seen.png', fullPage: true})
    await page.locator('.mark-seen').getByRole('button', {name: 'Ask now'}).click()
    await page.getByText('WhatsApp has asked Sunita how they feel.').waitFor()

    // Messages go out on their own; staff can send one early or pause a kind.
    await nav.getByRole('link', {name: 'Messages'}).click()
    await page.getByRole('tab', {name: 'Going out'}).click()
    const due = page.locator('.msg-table tbody tr').filter({hasText: 'Sunita Patel'})
    await due.getByText('MRN 2410311').waitFor()
    assert.equal(await page.getByRole('button', {name: /Approve/}).count(), 0, 'nothing to approve')
    for (const name of ['Send now', 'Stop']) assert.equal(await page.getByRole('button', {name}).count(), 0, 'no ' + name + ': messages go out by themselves')
    await due.getByText('Goes out by itself, on WhatsApp').waitFor()
    await page.getByRole('tab', {name: 'Sent'}).click()
    await page.locator('.smslog li').filter({hasText: 'Your visit is tomorrow.'}).getByText('Sent on WhatsApp').waitFor()
    assert.equal(await page.getByText('Sent on WhatsApp').count(), 1)
    if (shots) await page.screenshot({path: shots + '/desk-messages.png', fullPage: true})
    assert.equal(await page.getByRole('switch').count(), 0, 'the on/off switches live in Settings')
    await nav.getByRole('link', {name: 'Settings'}).click()
    await page.getByRole('heading', {name: 'Is everything working?'}).waitFor()
    assert.equal(await page.getByText('How long callers wait').count(), 0)
    if (shots) await page.screenshot({path: shots + '/desk-settings.png', fullPage: true})
    await page.getByRole('switch', {name: 'Reminder messages'}).click()
    await page.getByText('Reminder messages are paused.').waitFor()
    assert.deepEqual(paused, ['reminder'])

    // Appointments: a card per doctor with each visit in order, and free times next to each other as one line.
    await nav.getByRole('link', {name: 'Appointments'}).click()
    await page.locator('.urgent-band').getByRole('button', {name:'Accept and talk'}).waitFor()
    assert.equal(await page.getByRole('button',{name:'Accept and talk'}).count(),1)
    await page.getByRole('heading', {level: 1, name: 'Appointments'}).waitFor()
    const room = page.locator('.room').filter({hasText: 'Dr Anil Rao'})
    await room.getByText('General Medicine, room A-04').waitFor()
    assert.equal(await page.getByText(/Booked by Vocura|by Vocura/).count(), 0, 'no who-booked wording')
    const cell = room.locator('li').filter({hasText: 'Sunita Patel'})
    await cell.getByText('9:30 am').waitFor()
    await cell.getByText('New visit').waitFor()
    await room.locator('.gap.free').getByText('9:45 am').waitFor()
    await room.locator('.gap.away').getByText('Not available').waitFor()
    await page.getByRole('radio', {name: 'By time'}).check({force: true})
    await page.locator('.visit-list').getByText('MRN 2410311').waitFor()
    await page.getByRole('radio', {name: 'By doctor'}).check({force: true})
    if (shots) await page.screenshot({path: shots + '/desk-appointments.png', fullPage: true})
    // The patient's record lists their calls, each a link back to its transcript.
    await cell.getByRole('button').click()
    const details = page.getByRole('dialog', {name: 'Patient details'})
    await details.getByText('MRN 2410311').first().waitFor()
    await details.getByText('Reminder goes out by itself').waitFor()
    await details.getByText('Booked Dr Anil Rao (General Medicine) for Fri 18 Dec, 9:30 am').waitFor()
    await details.getByRole('button', {name: 'Read the call'}).click()
    assert.equal(await details.count(), 0, 'reading the call closes the patient details')
    await page.locator('.transcript').getByText('Your appointment is confirmed.').waitFor()

    for (const [old, now] of [['overview', 'Home'], ['coverage', 'Settings'], ['followups', 'Messages'], ['visits', 'Messages'],
      ['link', 'Settings'], ['verify', 'Patients']]) {
      await page.goto(base + 'staff#' + old)
      await nav.locator('a[aria-current="page"]', {hasText: now}).waitFor()
    }
    await page.close()
  }

  // Departments: the day in a sentence, what is worth doing, each doctor's week, the waiting list and a doctor's patients.
  {
    const {page} = await desk(browser, 'mira.demo')
    await page.goto(base + 'staff#departments')
    await page.getByRole('heading', {level: 1, name: 'Departments'}).waitFor()
    await page.locator('.dept-card[aria-pressed="true"]').getByText('General Medicine').waitFor()
    assert.equal(await page.getByText('General Medicine is 89% booked for the next 7 days.').count(), 0, 'no hints list')
    await page.getByRole('tab', {name: 'How they are doing'}).click()
    const history = page.getByRole('tabpanel')
    await history.getByRole('img', {name: /^Ophthalmology, last 14 days: \d+ patients/}).waitFor()
    await history.getByRole('button', {name: /Ophthalmology/}).click()
    await page.getByRole('button', {name: /Dr Kavita Iyer/}).waitFor()
    const waitlist = page.locator('.waitlist')
    await waitlist.getByText('Waiting', {exact: true}).waitFor()
    await waitlist.getByText('Sunita Rao').waitFor()
    page.once('dialog', dialog => dialog.accept())
    await waitlist.getByRole('button', {name: 'Take off the list'}).click()
    for (let i = 0; i < 20 && !ended.length; i++) await page.waitForTimeout(100)
    assert.deepEqual(ended, ['1'], 'staff took the caller off the waiting list')
    const brief = page.locator('.brief')
    await brief.getByRole('heading', {name: "Dr Kavita Iyer's patients"}).waitFor()
    await brief.getByText('Sunita Rao').waitFor()
    for (const note of ['CBC from the last visit is ready', 'Missed 1 earlier visit', 'Moved up from the waiting list']) await brief.getByText(note).waitFor()
    assert.equal(await brief.locator('.brief-list').getByText(/date of birth|diagnos|••/i).count(), 0, 'nothing private or clinical')
    await brief.getByRole('button', {name: 'Last call'}).click()
    await page.waitForURL(/#calls\?call=/)
    if (shots) await page.screenshot({path: shots + '/desk-departments.png', fullPage: true})
    await page.close()
  }

  // Another desk accepted the urgent caller: this desk stops ringing, and the card says who has it, with no accept button.
  {
    const {page} = await desk(browser, 'mira.demo', {takenBy: 'arun.demo'})
    const card = page.locator(`.hlist li[data-call="${urgent}"]`)
    await card.getByText('Arun has this call').waitFor()
    assert.equal(await page.locator('.calllist [data-call="' + urgent + '"]').count(),0)
    assert.equal(await page.locator('.appnav a[href="#live"] .count').count(),0)
    assert.equal(await card.getByRole('button', {name: /Accept/}).count(), 0, 'no accept once taken')
    assert.equal(await page.locator('.urgent-band').count(), 0, 'no urgent band once a desk has the call')
    await page.close()
  }

  // A new search must immediately retire both the selected record and old matches.
  {
    const {page} = await desk(browser, 'mira.demo')
    await page.route('**/api/staff/desk/patients?*', route => {
      const q = new URL(route.request().url()).searchParams.get('q')
      if (q === 'bad') return route.fulfill({status:200,contentType:'application/json',body:'{'})
      return route.fulfill({json:q === 'Sun' ? [sunita] : [ramesh]})
    })
    await page.goto(base + 'staff#patients')
    const search = page.getByRole('searchbox')
    await search.fill('Sun')
    await page.locator('.people-list button').filter({hasText:sunita.name}).click()
    await page.locator('.record-head').getByText(sunita.name).waitFor()
    await search.fill('Ram')
    assert.equal(await page.locator('.record-head').count(),0)
    assert.equal(await page.locator('.people-list').getByText(sunita.name).count(),0)
    await page.locator('.people-list').getByText(ramesh.name).waitFor()
    await search.fill('bad')
    await page.getByRole('button',{name:'Retry search'}).waitFor()
    assert.equal(await page.locator('.people-list button').count(),0)
    await page.route('**/api/staff/desk/patients?*', route => route.fulfill({json:[]}))
    await page.getByRole('button',{name:'Retry search'}).click()
    await page.getByText('Nobody matches').waitFor()
    await page.close()
  }

  // Phone width: every page fits.
  {
    const {page} = await desk(browser, 'mira.demo', {width: 390})
    for (const view of ['live', 'calls', 'appointments', 'departments', 'patients', 'messages', 'settings']) {
      await page.goto(base + 'staff#' + view)
      await page.getByRole('heading', {level: 1}).waitFor()
      await page.waitForTimeout(300)
      await noSideScroll(page, view)
      if (shots) await page.screenshot({path: shots + '/desk-390-' + view + '.png', fullPage: true})
    }
    await page.close()
  }

  // Failed feeds must not look empty. A reopened attempt is current even after a prior join.
  {
    const {page} = await desk(browser, 'mira.demo')
    let outage = true
    await page.route('**/api/staff/handoffs', route => {
      if (outage) return route.abort()
      const source = handoffs(null).find(i => i.call === urgent)
      return route.fulfill({json: [1,2,3].map(n => ({...source,call:urgent+n, waiting:true,
        history: ['requested','accepted','joined','connection_lost','fallback'].map(kind =>
          ({kind,at:new Date().toISOString(),detail:{}}))}))})
    })
    await page.addInitScript(() => Object.defineProperty(AudioContext.prototype, 'state', {get: () => 'suspended'}))  // nobody has clicked yet
    await page.goto(base + 'wall')
    await page.getByText(/Staff queue offline/).waitFor()
    assert.equal(await page.getByText(/No urgent callers/).count(),0)
    outage = false
    await page.locator('.wall.red').getByRole('heading',{name:/3 people need help now/}).waitFor()
    assert.ok(await page.locator('.wall-sound').evaluate(button => {
      const light = color => color.match(/[\d.]+/g).slice(0, 3).map(c => c / 255).map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
        .reduce((sum, c, i) => sum + c * [.2126, .7152, .0722][i], 0)
      const {color, backgroundColor} = getComputedStyle(button), [a, b] = [light(color), light(backgroundColor)]
      return (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
    }) >= 4.5, 'the sound button can be read')
    assert.equal(await page.getByText(/Ramesh Iyer|MRN 2410118|Chest pain/).count(),0)
    await page.route('**/api/staff/outreach/rules', route => route.fulfill({json: {}}))       // an answer the page cannot read
    await page.goto(base + 'staff#settings')
    await page.locator('#staff-nav').waitFor()
    await page.getByText('This part could not be shown.').waitFor()
    await page.getByRole('heading', {name: 'Is everything working?'}).waitFor()     // and everything else is still there
    await page.locator('.skip').focus()
    await page.keyboard.press('Enter')
    assert.ok(page.url().endsWith('#settings'))
    await page.close()
  }

  // A caller who hung up before staff answered stays until staff close it, whatever its brief says.
  {
    const {page} = await desk(browser, 'mira.demo')
    const left = {...handoffs(null)[1], urgency: 'Routine', reason: 'Safety screening unavailable', number: null,
      brief: {wanted: 'What they need is not recorded.', did: [], now: null, todo: false}}
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: [left]}))
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.getByRole('region', {name: 'Calls that ended before staff answered'}).locator(`[data-call="${gone}"]`).waitFor()
    await page.close()
  }

  // Calls that ended: the newest first, because nobody is holding on, and the rest behind one button that says what is there.
  {
    const {page} = await desk(browser, 'mira.demo')
    const left = [[18000, 'Routine', 2], [14000, 'Routine'], [9000, 'Routine'], [5000, 'Routine'], [700, 'Urgent'], [600, 'Routine']].map(([seconds, urgency, level], i) => ({
      ...handoffs(null)[1], call: `eeeeeeee-0000-4000-8000-00000000000${i}`, urgency, level: level ?? (urgency === 'Urgent' ? 1 : 4), number: '98******2' + i,
      brief: {wanted: 'Wanted to move their visit.', did: [], now: null}, history: [{kind: 'requested', at: ago(seconds), detail: {}}]}))
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: left}))
    await page.goto(base + 'staff#live')
    await page.reload()
    const cards = page.locator('.lane-todo .writeups li[data-call]')
    await cards.first().waitFor()
    assert.equal(await page.locator('.lane-urgent .writeups li[data-call]').count(), 1, 'the possible emergency has its own place')
    const order = () => cards.evaluateAll(all => all.map(card => card.dataset.call.slice(-1)).join(''))
    assert.equal(await order(), '053', 'one we could not check for urgency first, then the newest')
    if (shots) { await page.setViewportSize({width: 1440, height: 2300}); await page.waitForTimeout(400); await page.screenshot({path: shots + '/home-top.png'}) }
    await page.getByRole('button', {name: 'Show 2 more'}).click()
    assert.equal(await order(), '05321')
    await page.close()
  }

  // Quiet: each place says so. When a list cannot be read, no place claims that all is well, and what was read stays on screen.
  {
    const {page} = await desk(browser, 'mira.demo')
    let down = false
    const ring = {id: 4, call: null, source: 'queue', phone: '+919812345621', language: 'en-IN', reason: '', urgent: false, state: 'assigned', owner: 'arun.demo',
      attempts: 0, nextAttemptAt: null, createdAt: ago(90000), due: true}
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: []}))
    await page.route('**/api/staff/active-calls', route => route.fulfill({json: []}))
    await page.route('**/api/staff/checkins', route => route.fulfill({json: {ready: true, items: []}}))
    await page.route(url => url.pathname === '/api/staff/callbacks', route => down ? route.fulfill({status: 500, json: {}}) : route.fulfill({json: [ring]}))
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.getByText('No emergencies right now.').waitFor()
    await page.locator('.home-hero').getByText('Nobody is waiting for you right now.').waitFor()
    await page.getByText('1 taken by a colleague').click()
    await page.locator('.lane-todo').getByText(/Asked on \d+ \w+/).waitFor()      // yesterday's request carries its day
    if (shots) { await page.setViewportSize({width: 1440, height: 1500}); await page.screenshot({path: shots + '/home-quiet.png'}) }
    down = true
    await page.locator('.lane-todo .notice.warn').waitFor()
    assert.equal(await page.getByText('No emergencies right now.').count(), 0, 'not sure, so it does not say all is well')
    assert.equal(await page.locator('.lane-todo .cb').count(), 1, 'the call-back already read stays')
    await page.close()
  }

  // A queue that repeats a call, and a hang-up that a later, older snapshot does not know about yet.
  {
    const {page} = await desk(browser, 'mira.demo')
    const waitingCall = {...handoffs(null)[0], waiting: true}
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: [waitingCall, {...waitingCall, attempt: 'older'}]}))
    await page.addInitScript(() => {
      const original = window.fetch.bind(window)
      window.fetch = async (url, options) => String(url).includes('/api/staff/events')
        ? new Response(new ReadableStream({start(c) { window.feed = text => c.enqueue(new TextEncoder().encode(text)) }}), {headers: {'Content-Type': 'text/event-stream'}})
        : original(url, options)
    })
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.locator('.hlist li').first().waitFor()
    assert.equal(await page.locator(`[data-call="${urgent}"]`).count(), 1, 'one card for one call')
    await page.waitForFunction(() => window.feed && document.title.includes('Urgent caller waiting'))
    await page.evaluate(call => window.feed('event: call\nid: b0.e9\ndata: ' + JSON.stringify({call, seq: 9, kind: 'handoff.failed',
      at: new Date().toISOString(), detail: {reason: 'call_closed'}}) + '\n\n'), urgent)
    await page.locator(`.writeups [data-call="${urgent}"]`).waitFor()
    for (let i = 0; i < 8; i++) {  // more than one poll of the queue, which still says that the caller waits
      assert.ok(!(await page.title()).includes('Urgent caller'), 'no ringing after the caller hung up')
      assert.equal(await page.locator('.hlist .hcard').count(), 0)
      await page.waitForTimeout(400)
    }
    await page.close()
  }

  // A confirmed takeover by someone else: nothing here offers to join, take over or accept.
  {
    const {page} = await desk(browser, 'mira.demo')
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: [{...handoffs('dev.demo')[0], state: 'Staff joined', confirmed: true}]}))
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.locator('.hlist .hcard').waitFor()
    await page.locator(`.calllist [data-call="${callA}"]`).getByRole('button', {name: 'Take over'}).waitFor()
    assert.equal(await page.locator(`[data-call="${urgent}"]`).count(), 1)
    assert.equal(await page.locator(`[data-call="${urgent}"]`).getByRole('button', {name: /Join|Take over|Accept|Listen/}).count(), 0)
    await page.close()
  }

  // Long names and Hindi, at every width and at 200% zoom (half the width in CSS pixels at twice the density).
  for (const [width, scale] of [[320, 1], [390, 1], [768, 1], [1024, 1], [1440, 1], [640, 2]]) {
    const {page} = await desk(browser, 'mira.demo', {width, scale})
    const long = {id: 9, name: 'Venkatanarasimharajuvaripeta Subramaniam-Krishnamoorthy', mrn: '2410999'}
    const hindi = {id: 10, name: 'श्रीमती राजराजेश्वरी चट्टोपाध्याय', mrn: '2410998'}
    const [first] = handoffs(null)
    await page.route('**/api/staff/handoffs', route => route.fulfill({json: [{...first, patient: long},
      {...first, call: gone, patient: hindi, urgency: 'Routine', lastSaid: ['मुझे अपनी माताजी के लिए नेत्र रोग विशेषज्ञ से मिलना है।']}]}))
    await page.route('**/api/staff/active-calls', route => route.fulfill({json: [{call: callA, language: 'hi-IN', stage: 'Booking confirmation', patient: long}]}))
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.getByText('मुझे अपनी माताजी', {exact: false}).waitFor()
    await page.locator('.calllist li').waitFor()
    await noSideScroll(page, `long names at ${width} x${scale}`)
    const cut = await page.locator('.hcard .person, .callrow .person, .hcard .btn, .callrow .btn').evaluateAll(all => all.filter(el => {
      const box = el.getBoundingClientRect()
      return box.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== 'inline'
    }).map(el => el.textContent))
    assert.deepEqual(cut, [], `nothing cut off at ${width} x${scale}`)
    if (shots) await page.screenshot({path: `${shots}/long-${width}x${scale}.png`, fullPage: true})
    await page.close()
  }

  // Keyboard only: the urgent card's first control is Accept, and Enter answers that call.
  {
    const {page} = await desk(browser, 'mira.demo')
    const accepted = []
    await page.route('**/api/staff/handoffs/*/accept', route => {
      accepted.push(route.request().url().split('/').at(-2))
      return route.fulfill({status: 409, json: {detail: 'Another desk has this call'}})
    })
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.locator(`#request-${urgent}`).focus()
    await page.keyboard.press('Tab')
    assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Accept and talk')
    await page.keyboard.press('Enter')
    await page.getByRole('alert').filter({hasText: 'Another desk has this call'}).waitFor()
    assert.deepEqual(accepted, [urgent])
    await page.close()
  }

  // Nobody signed in, and a session that ends: no names, no queue, only the sign-in form.
  for (const path of ['staff', 'wall', 'engineering']) {
    const page = await browser.newPage()
    const asked = []
    await page.route('**/api/**', route => { asked.push(new URL(route.request().url()).pathname); return route.fulfill({status: 401, json: {detail: 'Sign in'}}) })
    await page.goto(base + path)
    await page.getByLabel(/password/i).first().waitFor()
    assert.deepEqual(asked.filter(url => /handoffs|active-calls|events|timing/.test(url)), [], path + ' asks for nothing before sign-in')
    await page.close()
  }
  {
    const {page} = await desk(browser, 'mira.demo')
    await page.goto(base + 'staff#live')
    await page.reload()
    await page.locator('.hlist li').first().waitFor()
    await page.route('**/api/staff/handoffs', route => route.fulfill({status: 401, json: {}}))
    await page.route('**/api/staff/sign-in-options', route => route.fulfill({json: {passwordRequired: true, accounts: []}}))
    await page.getByText('Your session ended. Sign in again.').waitFor()
    assert.equal(await page.getByText(/Ramesh Iyer|Sunita Patel|Chest pain/).count(), 0)
    await page.close()
  }

  console.log('PASS: one card per call, silent after a hang-up; no controls on a confirmed takeover; long names, Hindi, 200% zoom, keyboard, sign-in')
  console.log('PASS: one desk for all staff; names and MRNs; urgent band, ladder and wall; call history with transcripts; '
    + 'messages send on their own; the book reads time by doctor; departments and each doctor\'s day')
} finally {
  await browser?.close()
  await server.close()
}
