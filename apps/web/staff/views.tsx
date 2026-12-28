import {useEffect, useMemo, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST, stamp, when} from '../lib/time'
import {useLive, type Booking, type Handoff} from './data'
import HandoffCard from './HandoffCard'
import {CallBrief, Empty, Panel, Person, VISIT_TONE, VisitActions} from './parts'
import {levelOf, whyStaff} from './words'

const rank = (item: Handoff) => (item.owner ? 4 : 0) + levelOf(item)
const order = (a: Handoff, b: Handoff) => rank(a) - rank(b)
// Callers still on the line and waiting for staff.
export const waitingOn = (items: Handoff[] | null) => (items ?? []).filter(item => !item.ended && !item.confirmed)

// Count requests another desk can still pick up, including a priority line pending.
export const unassigned = (items: Handoff[] | null) => waitingOn(items).filter(item => !item.owner)

// ---------------------------------------------------------------- Handoffs
// The queue keeps its order while the pointer is over it, so a card never jumps from under a click. The hold lifts
// on leave or after three seconds; calls that arrive meanwhile are appended.
// Urgent callers and everyone else are two lists, so a calm request never sits above or below an emergency.
export const isUrgent = (item: Handoff) => item.urgency === 'Urgent'
export function Handoffs({urgent, phones = null, record}: {urgent: boolean, phones?: boolean | null, record?: (patient: number) => void}) {
  const {handoffs} = useLive()
  const items = useMemo(() => (handoffs ?? []).filter(item => isUrgent(item) === urgent).sort(order), [handoffs, urgent])
  const [held, setHeld] = useState<string[] | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  function hold() {
    setHeld(old => old ?? items.map(item => item.call))
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setHeld(null), 3000)
  }
  function release() { clearTimeout(timer.current); setHeld(null) }
  useEffect(() => () => clearTimeout(timer.current), [])
  const ordered = held ? [...held.flatMap(id => items.filter(item => item.call === id)), ...items.filter(item => !held.includes(item.call))] : items
  const rows = ordered.filter(item => !item.ended)

  if (!rows.length) return null
  return <ul className="hlist" data-held={held ? 'true' : undefined} onPointerMove={hold} onPointerLeave={release}>
    {rows.map(item => <HandoffCard key={item.call + (item.attempt ?? '')} item={item} phones={phones} record={record}/>)}</ul>
}

// Calls that ended before anyone answered. Yesterday's and older are folded away, so today's stand out.
const DAY = 24 * 60 * 60 * 1000
const recently = (item: Handoff) => !item.history[0] || Date.now() - Date.parse(item.history[0].at) < DAY
// Every one of them, with or without a number: a caller who needed help leaves this list only when staff close the card.
const unfinished = (items: Handoff[] | null) => (items ?? []).filter(item => item.ended)
export const endedRecently = (items: Handoff[] | null) => unfinished(items).filter(recently)

const SHOWN = 3
export function EndedReviews({urgent}: {urgent: boolean}) {
  const {handoffs, resolve} = useLive()
  // They have hung up, so nobody is holding on: the newest first, where the chance of reaching them is best. Calls that
  // could not be checked for urgency come before the plainly calm ones.
  const unsure = (item: Handoff) => Number(levelOf(item) > 2)
  const gone = unfinished(handoffs).filter(item => isUrgent(item) === urgent)
    .sort((a, b) => (urgent ? 0 : unsure(a) - unsure(b)) || (b.history[0]?.at ?? '').localeCompare(a.history[0]?.at ?? ''))
  const recent = gone.filter(recently), older = gone.filter(item => !recently(item))
  const [all, setAll] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!gone.length) return null
  async function closeOlder() {
    setBusy(true)
    try { for (const item of older) await resolve(item.call, 'Cleared, from before today') } finally { setBusy(false) }
  }
  return <section className="need-group writeups" aria-label={urgent ? 'Urgent callers who hung up' : 'Calls that ended before staff answered'}>
    <h3>Hung up before anyone answered</h3>
    {recent.length > 0 && <>
      <ul>{(all ? recent : recent.slice(0, SHOWN)).map(item => <WriteUp key={item.call} item={item}/>)}</ul>
      {recent.length > SHOWN && <button className="btn sm" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Show fewer' : 'Show ' + (recent.length - SHOWN) + ' more'}</button>}</>}
    {older.length > 0 && <details className="older"><summary>{older.length} from before today</summary>
      <ul>{older.map(item => <WriteUp key={item.call} item={item}/>)}</ul>
      <button className="btn sm" disabled={busy} onClick={() => void closeOlder()}>{busy ? 'Clearing…' : 'Clear all ' + older.length}</button></details>}
  </section>
}

// A caller who hung up before anyone answered: what they wanted, and one press to ring them or clear it.
function WriteUp({item}: {item: Handoff}) {
  const known = item.patient?.id != null
  const {resolve, setTimeline} = useLive()
  const [saving, setSaving] = useState(false)
  const [number, setNumber] = useState<string | null>(null)      // asked for only when they gave none on the call
  async function save(how: string, callBack?: {phone?: string, message?: boolean}) {
    setSaving(true)
    try { if (await resolve(item.call, how, callBack) === 'number') setNumber(number ?? '') } finally { setSaving(false) }
  }
  const write = (phone?: string) => save('Writing to them on WhatsApp', {message: true, ...(phone && {phone})})
  return <li data-call={item.call}>
      <p className="writeup-who"><Person who={item.patient} fallback="Caller not identified"/><span className="muted">{whyStaff(item.reason)}{item.history[0] ? ', ' + when(item.history[0].at) : ''}</span></p>
      <CallBrief brief={item.brief} now={false}/>
      {!item.number && known && <p className="muted">Their number is in the hospital record.</p>}
      <div className="writeup-acts" role="group" aria-label="What did you do?">
        {item.canMessage && number === null && <button className="btn sm primary" disabled={saving} onClick={() => item.number ? void write() : setNumber('')}>
          <Icon name="send"/>{saving ? 'Sending…' : 'Message on WhatsApp'}{item.number && <span className="num"> {item.number.slice(0, 2)}•• ••{item.number.slice(-2)}</span>}</button>}
        {number !== null && <form className="inline-form" onSubmit={e => { e.preventDefault(); void write(number) }}>
          <label className="field"><span>Their mobile number</span><input type="tel" inputMode="numeric" autoFocus required pattern="[0-9 +]{10,16}" value={number} onChange={e => setNumber(e.target.value)}/></label>
          <button className="btn sm primary" disabled={saving}><Icon name="send"/>{saving ? 'Sending…' : 'Send'}</button></form>}
        {item.number && !item.canMessage && <button className="btn sm" disabled={saving} onClick={() => void save('Calling them back', {})}><Icon name="phone"/>Call back <span className="num">{item.number.slice(0, 2)}•• ••{item.number.slice(-2)}</span></button>}
        {!item.number && known && <button className="btn sm" disabled={saving} onClick={() => void save('Called them back')}>I called them</button>}
        <button className="btn sm" disabled={saving} onClick={() => void save(item.number || known ? 'No help needed' : 'They left no number to call')}>{item.number || known ? 'No help needed' : 'No number to call, clear it'}</button>
        <button className="linkish" onClick={() => setTimeline(item.call)}>Read the call</button>
      </div>
  </li>
}
// ---------------------------------------------------------------- Appointments
type Filter = 'today' | 'upcoming' | 'all' | 'cancelled'
function History({reference}: {reference: string}) {
  const [rows, setRows] = useState<{previous: string, current: string}[] | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    fetch('/api/staff/bookings/' + encodeURIComponent(reference) + '/history', {cache: 'no-store'})
      .then(r => r.ok ? r.json() : Promise.reject()).then(setRows).catch(() => setError(true))
  }, [reference])
  if (error) return <p className="notice bad">History unavailable for {reference}.</p>
  if (!rows) return <p className="muted">Loading changes…</p>
  if (!rows.length) return <p className="muted">No changes since booking.</p>
  return <ol className="changes">{rows.map((row, i) => <li key={i}><span>{row.previous}</span><Icon name="right"/><b>{row.current}</b></li>)}</ol>
}

// Vocura's own bookings, used until a hospital system is connected.
export function LocalAppointments() {
  const {bookings} = useLive()
  const desk = true
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('upcoming')
  const [open, setOpen] = useState('')
  const today = todayIST()
  const q = query.trim().toLowerCase()
  const rows = bookings.filter(row => {
    const day = row.starts ? slotDate(row.starts) : ''
    if (filter === 'cancelled' ? !row.cancelled : filter !== 'all' && row.cancelled) return false
    if (filter === 'today' && day !== today) return false
    if (filter === 'upcoming' && day < today) return false
    return !q || [row.reference, row.name, row.clinic, row.doctor, row.patient && String(row.patient), row.visitType].some(v => v && v.toLowerCase().includes(q))
  }).sort((a, b) => filter === 'all' || filter === 'cancelled' ? 0 : (a.starts ?? '').localeCompare(b.starts ?? ''))
  const count = (f: Filter) => bookings.filter(row => {
    const day = row.starts ? slotDate(row.starts) : ''
    return f === 'cancelled' ? row.cancelled : f === 'all' ? true : !row.cancelled && (f === 'today' ? day === today : day >= today)
  }).length

  return <>
    <div className="toolbar">
      <label className="search"><Icon name="search"/><span className="sr">Search appointments</span>
        <input type="search" placeholder="Name, MRN, reference or clinic" value={query} onChange={e => setQuery(e.target.value)}/></label>
      <div className="seg" role="radiogroup" aria-label="Show">
        {([['today', 'Today'], ['upcoming', 'Upcoming'], ['all', 'All'], ['cancelled', 'Cancelled']] as [Filter, string][]).map(([value, label]) =>
          <label key={value}><input type="radio" name="filter" checked={filter === value} onChange={() => setFilter(value)}/><span>{label} <small className="num">{count(value)}</small></span></label>)}
      </div>
    </div>
    <section className="panel flush" aria-label="Appointment list">
      {rows.length ? <table className="table">
        <thead><tr><th scope="col">When</th><th scope="col">Patient</th><th scope="col">Clinic</th><th scope="col">Visit</th><th scope="col">Status</th><th scope="col">Reference</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
        <tbody>{rows.map(row => <BookingRow key={row.reference} row={row} desk={desk} open={open === row.reference} toggle={() => setOpen(open === row.reference ? '' : row.reference)}/>)}</tbody>
      </table> : <Empty icon="cal" title={q ? 'No appointments match' : filter === 'today' ? 'No visits today' : 'No appointments yet'}>
        {q ? 'Check the spelling or clear the search.' : 'Bookings appear here the moment Vocura confirms them on a call.'}</Empty>}
    </section>
    {desk && <WaitlistOffers/>}
  </>
}

function BookingRow({row, open, toggle, desk}: {row: Booking, open: boolean, toggle: () => void, desk: boolean}) {
  return <>
    <tr className={row.cancelled ? 'is-cancelled' : ''}>
      <td>{row.starts ? <span className="when"><b className="num">{slotTime(row.starts)}</b><span>{slotDay(row.starts)}</span></span> : <span className="muted">{row.slot}</span>}</td>
      <td><Person who={row.name ? {name: row.name, mrn: row.patient ? String(row.patient) : undefined} : undefined} fallback="Name not given"/></td>
      <td>{row.clinic ?? '—'}{row.doctor && <small className="sub">{row.doctor}</small>}</td>
      <td>{row.visitType ?? '—'}{row.arrivalSupport && <small className="sub warn-text">Needs help on arrival</small>}</td>
      <td>{row.cancelled ? <span className="tag alert">Cancelled</span> : row.visitStatus ? <span className={'tag ' + (VISIT_TONE[row.visitStatus] ?? '')}>{row.visitStatus}</span> : <span className="tag">Booked</span>}
        {row.followUp && <small className="sub">Follow-up: {row.followUp}</small>}</td>
      <td><code className="ref">{row.reference}</code></td>
      <td className="acts">{desk && !row.cancelled && <VisitActions row={row}/>}
        {desk && <button className="btn quiet sm" aria-expanded={open} onClick={toggle}>{open ? 'Hide history' : 'View history'}</button>}</td>
    </tr>
    {open && <tr className="detail"><td colSpan={7}><History reference={row.reference}/></td></tr>}
  </>
}

function WaitlistOffers() {
  const [rows, setRows] = useState<{patient: number, clinic: string, doctor: string, slot: string, expires: string}[] | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    let stopped = false
    async function refresh() {
      try {
        const r = await fetch('/api/staff/waitlist', {cache: 'no-store'})
        if (!r.ok) throw Error()
        const data = await r.json()
        if (!stopped) { setRows(data); setError(false) }
      } catch { if (!stopped) setError(true) }
    }
    void refresh()
    const timer = setInterval(refresh, 5000)
    return () => { stopped = true; clearInterval(timer) }
  }, [])
  return <Panel title="Waitlist offers" aside={<span className="muted">Openings offered to waiting patients, held until they answer.</span>}>
    {error ? <p className="notice warn">Offers are unavailable right now.</p>
      : rows === null ? <p className="muted">Loading…</p>
      : rows.length ? <ul className="offers">{rows.map(r => <li key={r.patient}>
          <span className="mrn">MRN <span className="num">{r.patient}</span></span><span>{r.clinic}, {r.doctor}</span>
          <span className="when"><b className="num">{slotTime(r.slot)}</b><span>{slotDay(r.slot)}</span></span>
          <span className="muted">Held until {stamp(r.expires)}</span></li>)}</ul>
      : <Empty icon="clock" title="No offers pending">When a booked patient cancels, the next person on the waitlist is offered the time here.</Empty>}
  </Panel>
}
