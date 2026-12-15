import {useEffect, useMemo, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, stamp, todayIST} from '../lib/time'
import {useLive, type Booking, type Handoff} from './data'
import HandoffCard, {Ticker} from './HandoffCard'
import {Activity, CallList, Empty, Panel, VISIT_TONE, VisitActions} from './parts'

const greeting = () => {
  const hour = Number(new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', hour12: false}).format(new Date()))
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}
const order = (a: Handoff, b: Handoff) => (b.urgency === 'Urgent' ? 1 : 0) - (a.urgency === 'Urgent' ? 1 : 0)
export const waitingOn = (items: Handoff[] | null) => (items ?? []).filter(item => item.canResolve || (!item.ended && !item.history.some(event => event.kind === 'joined')))

// ---------------------------------------------------------------- Today
export function Overview({go}: {go: (view: string) => void}) {
  const {user, handoffs, calls, bookings, accept, connection, joining} = useLive()
  const today = todayIST()
  const upcoming = bookings.filter(row => row.starts && !row.cancelled && slotDate(row.starts) >= today).sort((a, b) => a.starts!.localeCompare(b.starts!))
  const visits = upcoming.filter(row => slotDate(row.starts!) === today)
  const urgent = waitingOn(handoffs).filter(item => item.urgency === 'Urgent' && !item.ended)
  const open = [...(handoffs ?? [])].sort(order)
  const checkedIn = visits.filter(row => row.visitStatus).length
  const supervisor = user.role === 'supervisor'
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})

  return <div className="view">
    <header className="view-head">
      <div><h1>{greeting()}, {user.username.split('.')[0].replace(/^\w/, c => c.toUpperCase())}</h1><p className="lede">{date}. Here is what needs you now.</p></div>
    </header>

    {urgent.length > 0 && <section className="urgent-strip" aria-labelledby="urgent-title">
      <span className="urgent-icon"><Icon name="alert"/></span>
      <div className="urgent-text">
        <h2 id="urgent-title">{urgent.length === 1 ? '1 urgent handoff' : urgent.length + ' urgent handoffs'}</h2>
        <p>{urgent[0].reason}, waiting <Ticker since={urgent[0].history?.[0]?.at}/>. {urgent[0].canAccept ? 'You can take this call now.' : urgent[0].assignedNurse ? urgent[0].assignedNurse + ' has been alerted. It comes to supervisors if nobody accepts in 90 seconds.' : 'A supervisor has been alerted.'}</p>
      </div>
      <div className="urgent-acts">
        {urgent[0].canAccept && <button className="btn danger" disabled={connection.joined || joining !== null} onClick={() => void accept(urgent[0].call)}><Icon name="phone"/>Accept and join</button>}
        <button className="btn on-dark" onClick={() => go('handoffs')}>View urgent handoffs</button>
      </div>
    </section>}

    <dl className="board" aria-label="Right now">
      <div className={'b-line' + (calls?.length ? ' live' : '')}><dt>On the line<Icon name="wave"/></dt><dd className="num">{calls?.length ?? '–'}</dd></div>
      <div className={'b-wait' + (waitingOn(handoffs).length ? ' hot' : '')}><dt>Waiting for staff<Icon name="bell"/></dt><dd className="num">{waitingOn(handoffs).length}</dd></div>
      <div className="b-visits"><dt>Visits today<Icon name="cal"/></dt><dd className="num">{visits.length}</dd></div>
      <div className="b-in"><dt>Checked in<Icon name="check"/></dt><dd className="num">{checkedIn}{visits.length > 0 && <small>/{visits.length}</small>}</dd></div>
    </dl>

    <div className="split">
      <div className="col">
        <Panel title="Needs a person" aside={open.length > 0 && <button className="btn quiet sm" onClick={() => go('handoffs')}>All handoffs<Icon name="right"/></button>}>
          {handoffs === null ? <p className="muted" role="status">Loading the handoff queue…</p>
            : open.length ? <ul className="hlist">{open.slice(0, 3).map(item => <HandoffCard key={item.call} item={item} compact/>)}</ul>
            : <Empty icon="check" title="No one is waiting for staff">When a caller asks for a person or sounds urgent, they appear here with a timer.</Empty>}
        </Panel>
        <Panel title="On the line" aside={<button className="btn quiet sm" onClick={() => go('calls')}>{supervisor ? 'Listen or join' : 'All calls'}<Icon name="right"/></button>}>
          <CallList limit={5}/>
        </Panel>
      </div>
      <div className="col">
        <Panel title="Coming up" aside={<button className="btn quiet sm" onClick={() => go('appointments')}>All appointments<Icon name="right"/></button>}>
          {upcoming.length ? <ol className="agenda">{upcoming.slice(0, 8).map((row, i, list) => <li key={row.reference}>
            {slotDate(row.starts!) !== (i ? slotDate(list[i - 1].starts!) : '') && <p className="agenda-day">{slotDate(row.starts!) === today ? 'Today' : slotDay(row.starts!)}</p>}
            <time className="num">{slotTime(row.starts!)}</time>
            <div><b>{row.name || (row.patient ? 'Patient ' + row.patient : 'Unnamed caller')}</b><span>{row.clinic ?? 'Clinic'}{row.visitType ? ', ' + row.visitType.toLowerCase() : ''}</span></div>
            {row.visitStatus ? <span className={'tag ' + (VISIT_TONE[row.visitStatus] ?? '')}>{row.visitStatus}</span> : <span className="tag">Not arrived</span>}
          </li>)}</ol> : <Empty icon="cal" title="Nothing booked yet">Bookings made by phone show up here the moment they are confirmed.</Empty>}
        </Panel>
        <Panel title="Activity"><Activity limit={8}/></Panel>
      </div>
    </div>
  </div>
}

// ---------------------------------------------------------------- Live calls
export function Calls() {
  const {user} = useLive()
  const supervisor = user.role === 'supervisor'
  return <div className="view">
    <header className="view-head"><div><h1>Live calls</h1>
      <p className="lede">{supervisor ? 'Every caller talking to Vocura right now. Listen silently, join the conversation, or take over and speak for the hospital.' : 'Every caller talking to Vocura right now, and where they are in the call.'}</p></div></header>
    {supervisor && <ul className="legend" aria-label="What each control does">
      <li><Icon name="ear"/><b>Listen Live</b> You hear the call. The caller is told a supervisor is on the line.</li>
      <li><Icon name="join"/><b>Join Call</b> You can speak alongside Vocura.</li>
      <li><Icon name="take"/><b>Takeover</b> Vocura goes quiet and you handle the caller.</li>
    </ul>}
    <Panel title="On the line"><CallList controls={supervisor}/></Panel>
  </div>
}

// ---------------------------------------------------------------- Handoffs
// The queue keeps its order while the pointer is over it, so a card never jumps from under a click. The hold lifts
// on leave or after three seconds; calls that arrive meanwhile are appended.
export function Handoffs({nurse}: {nurse?: boolean}) {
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
  const rows = held ? [...held.flatMap(id => items.filter(item => item.call === id)), ...items.filter(item => !held.includes(item.call))] : items
  return <>
    {handoffs === null ? <p className="muted" role="status">Loading the queue…</p>
      : rows.length === 0 ? <Empty icon="check" title="No handoff requests">{nurse ? 'Urgent callers assigned to you appear here, newest alerts on top.' : 'Callers who ask for a person, or sound urgent, wait here with a timer.'}</Empty>
      : <ul className="hlist" data-held={held ? 'true' : undefined} onPointerMove={hold} onPointerLeave={release}>
        {rows.map(item => <HandoffCard key={item.call} item={item} nurse={nurse}/>)}</ul>}
  </>
}
export function HandoffView() {
  return <div className="view">
    <header className="view-head"><div><h1>Handoffs</h1><p className="lede">Urgent first. The order holds while you point at the list, so nothing moves under your click.</p></div></header>
    <Handoffs/>
  </div>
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

export function Appointments() {
  const {bookings} = useLive()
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

  return <div className="view">
    <header className="view-head"><div><h1>Appointments</h1><p className="lede">Bookings made by phone, online or at the desk, updated live. Start and complete visits as patients arrive.</p></div></header>
    <div className="toolbar">
      <label className="search"><Icon name="search"/><span className="sr">Search appointments</span>
        <input type="search" placeholder="Search name, reference, clinic or patient number" value={query} onChange={e => setQuery(e.target.value)}/></label>
      <div className="seg" role="radiogroup" aria-label="Show">
        {([['today', 'Today'], ['upcoming', 'Upcoming'], ['all', 'All'], ['cancelled', 'Cancelled']] as [Filter, string][]).map(([value, label]) =>
          <label key={value}><input type="radio" name="filter" checked={filter === value} onChange={() => setFilter(value)}/><span>{label} <small className="num">{count(value)}</small></span></label>)}
      </div>
    </div>
    <section className="panel flush" aria-label="Appointment list">
      {rows.length ? <table className="table">
        <thead><tr><th scope="col">When</th><th scope="col">Patient</th><th scope="col">Clinic</th><th scope="col">Visit</th><th scope="col">Status</th><th scope="col">Reference</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
        <tbody>{rows.map(row => <BookingRow key={row.reference} row={row} open={open === row.reference} toggle={() => setOpen(open === row.reference ? '' : row.reference)}/>)}</tbody>
      </table> : <Empty icon="cal" title={q ? 'No appointments match' : filter === 'today' ? 'No visits today' : 'No appointments yet'}>
        {q ? 'Check the spelling or clear the search.' : 'Bookings appear here the moment Vocura confirms them on a call.'}</Empty>}
    </section>
    <WaitlistOffers/>
  </div>
}

function BookingRow({row, open, toggle}: {row: Booking, open: boolean, toggle: () => void}) {
  return <>
    <tr className={row.cancelled ? 'is-cancelled' : ''}>
      <td>{row.starts ? <span className="when"><b className="num">{slotTime(row.starts)}</b><span>{slotDay(row.starts)}</span></span> : <span className="muted">{row.slot}</span>}</td>
      <td><b>{row.name || 'Unnamed caller'}</b>{row.patient && <small className="sub">Patient <span className="num">{row.patient}</span></small>}</td>
      <td>{row.clinic ?? '—'}{row.doctor && <small className="sub">{row.doctor}</small>}</td>
      <td>{row.visitType ?? '—'}{row.arrivalSupport && <small className="sub warn-text">Needs help on arrival</small>}</td>
      <td>{row.cancelled ? <span className="tag alert">Cancelled</span> : row.visitStatus ? <span className={'tag ' + (VISIT_TONE[row.visitStatus] ?? '')}>{row.visitStatus}</span> : <span className="tag">Booked</span>}
        {row.followUp && <small className="sub">Follow-up: {row.followUp}</small>}</td>
      <td><code className="ref">{row.reference}</code></td>
      <td className="acts">{!row.cancelled && <VisitActions row={row}/>}
        <button className="btn quiet sm" aria-expanded={open} onClick={toggle}>{open ? 'Hide history' : 'View history'}</button></td>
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
          <b>Patient <span className="num">{r.patient}</span></b><span>{r.clinic}, {r.doctor}</span>
          <span className="when"><b className="num">{slotTime(r.slot)}</b><span>{slotDay(r.slot)}</span></span>
          <span className="muted">Held until {stamp(r.expires)}</span></li>)}</ul>
      : <Empty icon="clock" title="No offers pending">When a booked patient cancels, the next person on the waitlist is offered the time here.</Empty>}
  </Panel>
}
