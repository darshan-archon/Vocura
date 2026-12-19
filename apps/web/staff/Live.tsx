import {useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, deptClass, type DayBook} from './hospital'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import Callbacks from './Callbacks'
import type {CallItem} from './Calls'
import {EndedReviews, Handoffs, unassigned} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}

// The home page, read at a glance. Calls first: who needs a person, who is on the line, who to call back. Then the day
// in two pictures (patients and calls), then every doctor's room: who is waiting and who comes next.
export default function Live({desk, urgent, urgentCount}: {desk: Desk, urgent?: string, urgentCount: number}) {
  const {handoffs, calls, callsUnavailable} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + tomorrow() : null, 60000)
  const phone = usePoll<History>('/api/staff/calls?day=' + todayIST(), 15000)
  const line = usePoll<{waiting: number, longestSeconds: number}>('/api/staff/line', 5000)
  const inLine = line.data?.waiting ?? 0
  // The queue and the media list arrive independently. A handoff wins even if
  // the media list still says the automated receptionist is talking.
  const active = (handoffs ?? []).filter(item => !item.ended)
  const requests = new Set((handoffs ?? []).map(item => item.call))
  const other = calls?.filter(item => !requests.has(item.call)) ?? null
  const waiting = unassigned(handoffs).length
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})
  const [hiddenUrgent, setHiddenUrgent] = useState<string>()
  useEffect(() => {
    if (!urgent) return
    const target = document.getElementById('request-' + urgent)
    if (!target) return
    const observer = new IntersectionObserver(([entry]) => {
      setHiddenUrgent(entry.isIntersecting ? undefined : urgent)
    }, {root:target.closest('main'), rootMargin:'-74px 0px 0px 0px'})
    observer.observe(target.querySelector('.hcard-acts .btn') ?? target)
    return () => observer.disconnect()
  }, [urgent])
  function showUrgent() {
    const card = document.getElementById('request-' + urgent)
    card?.scrollIntoView({block:'center'})
    const target = card?.querySelector<HTMLButtonElement>('button:not(:disabled)') ?? card
    target?.focus({preventScroll:true})
  }
  return <div className="view live-view">
    <header className="view-head shift-head">
      <h1>Live reception</h1>
      {urgent && urgent === hiddenUrgent ? <button className="btn sm danger" onClick={showUrgent}><Icon name="alert"/>{urgentCount} urgent · Show caller<Icon name="right"/></button>
        : <span className="shift-date"><Icon name={urgent && urgentCount > 1 ? "alert" : "cal"}/>{urgent && urgentCount > 1 ? urgentCount + ' urgent callers waiting' : date}</span>}
    </header>

    <div className={'live-top' + (active.length ? ' occupied' : '')}>
      <Panel title="Staff requests" icon="person" tone="t-depts" aside={active.length ? <span className="queue-count">{waiting} waiting · {active.length - waiting} assigned</span> : null}>
        <Handoffs phones={desk.phones}/>
      </Panel>
      <Panel title={active.length ? "Other live calls" : "Live calls"} icon="wave" tone="t-calls" count={callsUnavailable ? null : other?.length || null}>
        {inLine > 0 && <p className="line-wait" role="status"><Icon name="clock"/>{inLine} waiting for a free line, longest {Math.max(1, Math.round((line.data?.longestSeconds ?? 0) / 60))} min</p>}
        <CallList calls={other} separate={!!active.length}/>
      </Panel>
      <Panel title="Callbacks" icon="phone" tone="t-msgs"><Callbacks/></Panel>
    </div>
    <EndedReviews/>

    <div className="live-day">
      {connected && <PatientsToday book={today.data} error={today.error}/>}
      <CallsToday data={phone.data} error={phone.error} onLine={!!(calls?.length || active.length)}/>
    </div>

    <section className="panel board-panel t-appts" aria-labelledby="board-title">
      <header className="panel-head">
        <h2 id="board-title"><span className="panel-tile" aria-hidden="true"><Icon name="stetho"/></span>Doctors' rooms</h2>
        <a className="btn quiet sm" href="#appointments">Appointment book<Icon name="right"/></a>
      </header>
      {connected ? <DoctorBoard today={today.data} tomorrow={next.data} error={today.error} open={desk.open} go={desk.go}/> : <LocalNext/>}
    </section>
  </div>
}

// Today's patients as one ring: seen, in the waiting room, still to come and missed, with the numbers beside it.
function PatientsToday({book, error}: {book: DayBook | null, error: string}) {
  const day = counts(book)
  const toCome = Math.max(0, day.booked - day.arrived - day.seen - day.missed)
  const parts: [string, number, string][] = [['seen', day.seen, 'Seen'], ['waiting', day.arrived, 'In waiting room'], ['come', toCome, 'To come'], ['missed', day.missed, 'Missed']]
  const total = Math.max(1, day.booked)
  const r = 42, c = 2 * Math.PI * r
  let offset = 0
  return <section className="panel today-card" aria-labelledby="pt-title">
    <h2 id="pt-title" className="today-title">Patients today <a className="btn quiet sm" href="#appointments">Visits<Icon name="right"/></a></h2>
    {error && <p className="notice warn" role="status">{error}</p>}
    {!book ? (!error && <p className="muted" role="status">Loading the day…</p>) : <div className="ring-row">
      <svg className="ring" viewBox="0 0 100 100" role="img" aria-label={`${day.booked} patients: ${parts.map(([, n, l]) => n + ' ' + l.toLowerCase()).join(', ')}`}>
        <circle cx="50" cy="50" r={r} className="ring-track"/>
        {parts.map(([k, n]) => {
          if (!n) return null
          const len = (n / total) * c
          const el = <circle key={k} cx="50" cy="50" r={r} className={'ring-seg p-' + k} strokeDasharray={`${Math.max(0, len - 1.5)} ${c}`} strokeDashoffset={-offset}/>
          offset += len
          return el
        })}
        <text x="50" y="49" className="ring-num">{day.booked}</text>
        <text x="50" y="63" className="ring-label">patients</text>
      </svg>
      <ul className="ring-key">{parts.map(([k, n, label]) => <li key={k}><i className={'p-' + k} aria-hidden="true"/><span>{label}</span><b className="num">{n}</b></li>)}
        <li className="ring-extra"><Icon name="phone"/><span>Booked on calls</span><b className="num">{day.byVocura}</b></li></ul>
    </div>}
  </section>
}

type Totals = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null, byHour: {hour: number, calls: number}[]}
type History = {calls: CallItem[], today: Totals | null}

// Calls today: the totals, the calls by hour, and what callers wanted most.
function CallsToday({data, error, onLine}: {data: History | null, error: string, onLine: boolean}) {
  // The live queue and the reporting snapshot arrive separately.
  const [updated, setUpdated] = useState('')
  useEffect(() => { if (data) setUpdated(clock(new Date().toISOString())) }, [data])
  const t = data?.today
  const nowHour = Number(new Date().toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', hour12: false}))
  const byHour = new Map((t?.byHour ?? []).map(h => [h.hour, h.calls]))
  const busy = [...byHour.entries()].filter(([, n]) => n > 0).map(([h]) => h)
  const from = Math.min(8, ...busy), to = Math.max(20, ...busy)
  const hours = Array.from({length: to - from + 1}, (_, i) => from + i)
  const top = Math.max(1, ...hours.map(h => byHour.get(h) ?? 0))
  const reasons = [...(data?.calls ?? []).filter(c => !c.live).reduce((m, c) => m.set(c.outcome, (m.get(c.outcome) ?? 0) + 1), new Map<string, number>())]
    .sort((a, b) => b[1] - a[1]).slice(0, 4)
  const most = Math.max(1, ...reasons.map(([, n]) => n))
  const label = (h: number) => (h % 12 || 12) + (h < 12 ? 'a' : 'p')
  return <section className="panel today-card calls-today" aria-labelledby="ct-title">
    <h2 id="ct-title" className="today-title"><span>Calls today{updated && <small className="report-time">Updated {updated}</small>}</span> <a className="btn quiet sm" href="#calls">All calls<Icon name="right"/></a></h2>
    {error && <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>}
    {!t ? (!error && <p className="muted" role="status">Loading calls…</p>)
      : onLine && !t.calls ? <div className="volume-empty"><Icon name="chart"/><span>Live calls are shown above. {error ? 'Totals are unavailable.' : 'Waiting for updated totals.'}</span></div>
      : <div className="ct-grid">
      <dl className="ct-nums">
        <div><dt>Calls received</dt><dd className="num">{t.calls}</dd></div>
        <div><dt>Completed by AI</dt><dd className="num">{t.byVocura}</dd></div>
        <div><dt>Passed to staff</dt><dd className="num">{t.toStaff}</dd></div>
        <div><dt>Booked</dt><dd className="num">{t.booked}</dd></div>
      </dl>
      {busy.length === 0 && !t.calls ? <div className="volume-empty">
        <Icon name="chart"/><span>Hourly activity will appear after the first call.</span>
      </div> : <div className="call-volume">
      <p className="reasons-title">Calls by hour</p>
      <div className="bars" role="img" aria-label={'Calls by hour: ' + (hours.filter(h => byHour.get(h)).map(h => label(h) + ' ' + byHour.get(h)).join(', ') || 'no calls yet')}>
        {hours.map(h => { const n = byHour.get(h) ?? 0
          return <div key={h} title={label(h) + 'm · ' + n + (n === 1 ? ' call' : ' calls')} className={'bar' + (h === nowHour ? ' now' : '')}>
            <span className="bar-n">{n || ''}</span>
            <i style={{height: (n ? Math.max(6, (n / top) * 100) : 0) + '%'}}/>
            <span className="bar-h">{h % (hours.length > 16 ? 4 : 2) === 0 ? label(h) : ''}</span>
          </div> })}
      </div>
      </div>}
      <div className="reasons">
        <p className="reasons-title">Recent completed calls</p>
        {reasons.length ? <ul>{reasons.map(([why, n]) => <li key={why}><span title={why}>{why}</span><b className="num">{n}</b><i style={{width: (n / most) * 100 + '%'}} aria-hidden="true"/></li>)}</ul>
          : <p className="muted">No completed calls in this report.</p>}
      </div>
    </div>}
  </section>
}

// One card per doctor: who is in the waiting room, who comes next, and how far through the list they are.
// Any patient opens their full details.
function DoctorBoard({today, tomorrow, error, open, go}: {today: DayBook | null, tomorrow: DayBook | null, error: string,
  open: (patient: number) => void, go: (view: string, query?: string) => void}) {
  if (error) return <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>
  if (!today) return <p className="muted" role="status">Loading…</p>
  const rooms = (book: DayBook) => book.doctors.map(doctor => {
    const visits = doctor.slots.filter(s => s.appointment && s.appointment.status !== 'cancelled').map(s => ({slot: s, visit: s.appointment!}))
    return {doctor, total: visits.length,
      seen: visits.filter(v => v.visit.status === 'completed').length,
      waiting: visits.filter(v => v.visit.status === 'arrived'),
      next: visits.filter(v => v.visit.status === 'booked' && v.slot.starts >= book.now.slice(0, 16)).slice(0, 3)}
  }).filter(r => r.total).sort((a, b) => (b.waiting.length ? 1 : 0) - (a.waiting.length ? 1 : 0)
    || (a.next[0]?.slot.starts ?? '~').localeCompare(b.next[0]?.slot.starts ?? '~'))
  const now = rooms(today)
  const later = now.some(r => r.waiting.length || r.next.length) ? null : tomorrow && rooms(tomorrow)
  const list = later?.length ? later : now
  if (!list.length) return <Empty icon="cal" title="No clinics today"/>
  return <>
    {Boolean(later?.length) && <p className="board-note">Showing tomorrow’s visits</p>}
    <ul className="board">{list.map(({doctor, total, seen, waiting, next}) => <li key={doctor.id} className={'room ' + deptClass(doctor.department_code)}>
      <header className="room-head">
        <button className="room-who" onClick={() => go('departments', 'doctor=' + doctor.id)} title={"Open " + doctor.name + "'s day"}>
          <b>{doctor.name}</b><small>{doctor.department} · <span className="room-id">Room {doctor.room}</span></small></button>
        <span className="room-progress" title={`${seen} of ${total} seen`}><b className="num">{seen}</b>/<span className="num">{total}</span><small>seen</small></span>
      </header>
      <span className="room-bar" aria-hidden="true"><i style={{width: (seen / total) * 100 + '%'}}/></span>
      {waiting.length > 0 && <div className="room-wait">
        <p className="room-label">In waiting room</p>
        <ul>{waiting.slice(0, 3).map(({visit}) => <li key={visit.id}><button className="who-chip" onClick={() => open(visit.patient.id)}>
          {visit.token != null && <span className="token num">#{visit.token}</span>}<span>{visit.patient.name}</span></button></li>)}
          {waiting.length > 3 && <li className="muted">+{waiting.length - 3} more</li>}</ul>
      </div>}
      {next.length ? <ol className="room-next">{next.map(({slot, visit}) => <li key={visit.id}>
        <time className="num">{slotTime(slot.starts)}</time>
        <button className="linkish" onClick={() => open(visit.patient.id)}>{visit.patient.name}</button>
        <small>{VISIT_TYPE[visit.visit_type] ?? visit.visit_type}</small></li>)}</ol>
        : !waiting.length && <p className="room-done"><Icon name="check"/>Done for today</p>}
    </li>)}</ul>
  </>
}
const VISIT_TYPE: Record<string, string> = {new: 'New', 'follow-up': 'Follow-up', referral: 'Referral'}

// Before a hospital system is connected, Vocura keeps its own bookings.
function LocalNext() {
  const {bookings} = useLive()
  const today = todayIST()
  const rows = bookings.filter(row => row.starts && !row.cancelled && slotDate(row.starts) >= today).sort((a, b) => a.starts!.localeCompare(b.starts!)).slice(0, 8)
  if (!rows.length) return <Empty icon="cal" title="Nothing booked yet"/>
  return <ol className="agenda">{rows.map((row, i) => <li key={row.reference}>
    {slotDate(row.starts!) !== (i ? slotDate(rows[i - 1].starts!) : today) && <p className="agenda-day">{slotDay(row.starts!)}</p>}
    <time className="num">{slotTime(row.starts!)}</time>
    <div><Person who={row.name ? {name: row.name, mrn: row.patient ? String(row.patient) : undefined} : undefined} fallback="Name not given"/><span>{row.clinic ?? 'Clinic'}</span></div>
    {row.visitStatus && <span className={'tag ' + (VISIT_TONE[row.visitStatus] ?? '')}>{row.visitStatus}</span>}
  </li>)}</ol>
}
