import {useEffect, useMemo, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, slotDate, slotDay, slotTime, stamp, todayIST} from '../lib/time'
import {useLive, type Booking, type Handoff} from './data'
import HandoffCard from './HandoffCard'
import {Empty, Panel, Person, VISIT_TONE, VisitActions} from './parts'

const order = (a: Handoff, b: Handoff) => (b.urgency === 'Urgent' ? 1 : 0) - (a.urgency === 'Urgent' ? 1 : 0)
// Callers still on the line and waiting for staff.
export const waitingOn = (items: Handoff[] | null) => (items ?? []).filter(item => !item.ended && !item.history.some(event => event.kind === 'joined'))

// ---------------------------------------------------------------- Handoffs
// The queue keeps its order while the pointer is over it, so a card never jumps from under a click. The hold lifts
// on leave or after three seconds; calls that arrive meanwhile are appended.
export function Handoffs({nurse, phones = null}: {nurse?: boolean, phones?: boolean | null}) {
  const {handoffs} = useLive()
  const items = useMemo(() => [...(handoffs ?? [])].sort(order), [handoffs])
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
  const gone = ordered.filter(item => item.ended)
  return <>
    {handoffs === null ? <p className="muted" role="status">Loading the queue…</p>
      : rows.length === 0 ? <Empty icon="check" title="Nobody is waiting">Callers who ask for a person, or sound urgent, appear here with a timer.</Empty>
      : <ul className="hlist" data-held={held ? 'true' : undefined} onPointerMove={hold} onPointerLeave={release}>
        {rows.map(item => <HandoffCard key={item.call} item={item} nurse={nurse} phones={phones}/>)}</ul>}
    {gone.length > 0 && <details className="writeups" open={gone.some(item => item.canResolve) && gone.length <= 2}>
      <summary><b>Hung up before staff answered</b><span className="count num">{gone.length}</span><span className="muted">Write down what happened</span></summary>
      <ul>{gone.map(item => <WriteUp key={item.call} item={item}/>)}</ul></details>}
  </>
}

// A caller who hung up before anyone answered: nothing to accept, but someone records what was done about it.
function WriteUp({item}: {item: Handoff}) {
  const {resolve, setTimeline} = useLive()
  const [open, setOpen] = useState(false)
  return <li data-call={item.call}>
    <div className="writeup-top">
      {item.urgency === 'Urgent' && <span className="tag alert noDot">Urgent</span>}
      <Person who={item.patient} fallback="Caller not identified"/>
      <span className="muted">{item.reason}{item.history[0] ? ', ' + clock(item.history[0].at) : ''}</span>
      <button className="linkish" onClick={() => setTimeline(item.call)}>Call details</button>
      {item.canResolve ? !open && <button className="btn sm" onClick={() => setOpen(true)}>Write up</button>
        : <span className="muted small">A supervisor writes this up</span>}
    </div>
    {open && <form className="inline-form" onSubmit={e => { e.preventDefault(); void resolve(item.call, new FormData(e.currentTarget).get('note')) }}>
      <label className="field"><span>What happened</span><input name="note" required maxLength={500} autoFocus placeholder="For example: called back, no answer; SMS sent"/></label>
      <button className="btn primary sm">Save and close</button><button type="button" className="btn quiet sm" onClick={() => setOpen(false)}>Cancel</button>
    </form>}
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
  const {bookings, user} = useLive()
  const desk = user.role !== 'triage_nurse'  // visit updates and waitlist offers are reception work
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
