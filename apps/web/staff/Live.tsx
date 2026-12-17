import {useEffect, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, deptClass, type DayBook} from './hospital'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import Callbacks from './Callbacks'
import type {CallItem} from './Calls'
import {Handoffs, waitingOn} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}

// A number that counts to its new value instead of jumping, so a change is noticed. Reduced motion: it just changes.
function Count({value}: {value: number}) {
  const [shown, setShown] = useState(value)
  const from = useRef(value)
  useEffect(() => {
    const start = from.current
    from.current = value
    if (start === value || matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(value); return }
    const began = performance.now()
    let frame = 0
    const step = (t: number) => {
      const k = Math.min(1, (t - began) / 600)
      setShown(Math.round(start + (value - start) * (1 - Math.pow(1 - k, 3))))
      if (k < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <>{shown}</>
}

// The home page, read at a glance. Calls first: who needs a person, who is on the line, who to call back. Then the day
// in two pictures (patients and calls), then every doctor's room: who is waiting and who comes next.
export default function Live({desk}: {desk: Desk}) {
  const {handoffs, calls} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + tomorrow() : null, 60000)
  const phone = usePoll<History>('/api/staff/calls?day=' + todayIST(), 15000)
  const line = usePoll<{waiting: number, longestSeconds: number}>('/api/staff/line', 5000)
  const inLine = line.data?.waiting ?? 0
  const people = waitingOn(handoffs).length
  const hour = Number(new Date().toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', hour12: false}))
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})

  return <div className="view live-view">
    <header className="view-head"><div><h1>Live</h1><p className="lede">{greeting}. {date}.</p></div></header>

    <div className="live-top">
      <Panel title="Needs you" icon="person" tone="t-depts" count={people || null}><Handoffs phones={desk.phones}/></Panel>
      <Panel title="On the line" icon="wave" tone="t-calls" count={calls?.length || null}>
        {inLine > 0 && <p className="line-wait" role="status"><Icon name="clock"/>{inLine} waiting for a free line, longest {Math.max(1, Math.round((line.data?.longestSeconds ?? 0) / 60))} min</p>}
        <CallList controls/>
      </Panel>
      <Panel title="Call-backs" icon="phone" tone="t-msgs"><Callbacks/></Panel>
    </div>

    <CallsToday data={phone.data} error={phone.error}/>

    {connected && <div className="live-day">
      <PatientsToday book={today.data}/>
      <DepartmentsToday book={today.data} go={desk.go}/>
    </div>}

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
function PatientsToday({book}: {book: DayBook | null}) {
  const day = counts(book)
  const toCome = Math.max(0, day.booked - day.arrived - day.seen - day.missed)
  const parts: [string, number, string][] = [['seen', day.seen, 'Seen'], ['waiting', day.arrived, 'In waiting room'], ['come', toCome, 'To come'], ['missed', day.missed, 'Missed']]
  const total = Math.max(1, day.booked)
  const r = 42, c = 2 * Math.PI * r
  let offset = 0
  return <section className="panel today-card" aria-labelledby="pt-title">
    <h2 id="pt-title" className="today-title">Patients today</h2>
    {!book ? <p className="muted" role="status">Loading the day…</p> : <div className="ring-row">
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
      <ul className="ring-key">{parts.map(([k, n, label]) => <li key={k}><i className={'p-' + k} aria-hidden="true"/><span>{label}</span><b className="num"><Count value={n}/></b></li>)}
        <li className="ring-extra"><Icon name="phone"/><span>Booked on calls</span><b className="num"><Count value={day.byVocura}/></b></li></ul>
    </div>}
  </section>
}

// Every department's day on one chart: each bar is the day's appointment times, filled by who has been seen, who is
// still to be seen and who missed, with the free times left at the end. Longer bars are bigger clinics.
function DepartmentsToday({book, go}: {book: DayBook | null, go: (view: string, query?: string) => void}) {
  const rows = new Map<string, {name: string, code: string, seen: number, due: number, missed: number, free: number, doctors: number}>()
  for (const doctor of book?.doctors ?? []) {
    const row = rows.get(doctor.department_code) ?? {name: doctor.department, code: doctor.department_code, seen: 0, due: 0, missed: 0, free: 0, doctors: 0}
    row.doctors++
    for (const slot of doctor.slots) {
      const status = slot.appointment?.status
      if (status === 'completed') row.seen++
      else if (status === 'no-show') row.missed++
      else if (status === 'booked' || status === 'arrived') row.due++
      else if (slot.status === 'open' && slot.starts > (book?.now ?? '')) row.free++
    }
    rows.set(doctor.department_code, row)
  }
  const list = [...rows.values()].sort((a, b) => (b.seen + b.due + b.missed) - (a.seen + a.due + a.missed))
  const widest = Math.max(1, ...list.map(r => r.seen + r.due + r.missed + r.free))
  const part = (n: number) => ({width: (n / widest) * 100 + '%'})
  return <section className="panel today-card depts-today" aria-labelledby="dt-title">
    <h2 id="dt-title" className="today-title">Departments today
      <span className="dt-key" aria-hidden="true"><span><i className="k-seen"/>Seen</span><span><i className="k-due"/>To see</span><span><i className="k-missed"/>Missed</span><span><i className="k-free"/>Free</span></span></h2>
    {!book ? <p className="muted" role="status">Loading the day…</p> : !list.length ? <Empty icon="cal" title="No clinics today"/> :
    <ul className="dt-list">{list.map(r => {
      const booked = r.seen + r.due + r.missed
      const full = booked + r.free ? Math.round(booked / (booked + r.free) * 100) : 0
      return <li key={r.code} className={deptClass(r.code)}>
        <button className="dt-name" onClick={() => go('departments')} title={'Open ' + r.name}><b>{r.name}</b><small>{r.doctors} {r.doctors === 1 ? 'doctor' : 'doctors'}</small></button>
        <span className="dt-bar" role="img" aria-label={`${r.name}: ${booked} patients, ${r.seen} seen, ${r.due} to see, ${r.missed} missed, ${r.free} free times left`}>
          <i className="k-seen" style={part(r.seen)}/><i className="k-due" style={part(r.due)}/><i className="k-missed" style={part(r.missed)}/><i className="k-free" style={part(r.free)}/>
        </span>
        <span className="dt-num"><b className="num">{booked}</b><small>{full}% full · {r.free} free</small></span>
      </li>})}</ul>}
  </section>
}

type Totals = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null, byHour: {hour: number, calls: number}[]}
type History = {calls: CallItem[], today: Totals | null}

// Calls today: the totals, the calls by hour, and what callers wanted most.
function CallsToday({data, error}: {data: History | null, error: string}) {
  const t = data?.today
  const nowHour = Number(new Date().toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', hour12: false}))
  const byHour = new Map((t?.byHour ?? []).map(h => [h.hour, h.calls]))
  const busy = [...byHour.entries()].filter(([, n]) => n > 0).map(([h]) => h)
  const from = Math.min(8, ...busy), to = Math.max(20, ...busy)
  const hours = Array.from({length: to - from + 1}, (_, i) => from + i)
  const top = Math.max(1, ...hours.map(h => byHour.get(h) ?? 0))
  const reasons = [...(data?.calls ?? []).reduce((m, c) => m.set(c.outcome, (m.get(c.outcome) ?? 0) + 1), new Map<string, number>())]
    .sort((a, b) => b[1] - a[1]).slice(0, 4)
  const most = Math.max(1, ...reasons.map(([, n]) => n))
  const label = (h: number) => (h % 12 || 12) + (h < 12 ? 'a' : 'p')
  return <section className="panel today-card calls-today" aria-labelledby="ct-title">
    <h2 id="ct-title" className="today-title">Calls today <a className="btn quiet sm" href="#calls">All calls<Icon name="right"/></a></h2>
    {error && !t ? <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p> : !t ? <p className="muted" role="status">Loading calls…</p> : <div className="ct-grid">
      <dl className="ct-nums">
        <div><dt>Answered</dt><dd className="num"><Count value={t.calls}/></dd></div>
        <div><dt>Finished on the call</dt><dd className="num"><Count value={t.byVocura}/></dd></div>
        <div><dt>Passed to staff</dt><dd className="num"><Count value={t.toStaff}/></dd></div>
        <div><dt>Booked</dt><dd className="num"><Count value={t.booked}/></dd></div>
      </dl>
      <div className="bars" role="img" aria-label={'Calls by hour: ' + hours.filter(h => byHour.get(h)).map(h => label(h) + ' ' + byHour.get(h)).join(', ') || 'no calls yet'}>
        {hours.map(h => { const n = byHour.get(h) ?? 0
          return <div key={h} className={'bar' + (h === nowHour ? ' now' : '')}>
            <span className="bar-n">{n || ''}</span>
            <i style={{height: (n ? Math.max(6, (n / top) * 100) : 2) + '%'}}/>
            <span className="bar-h">{h % 2 === 0 ? label(h) : ''}</span>
          </div> })}
      </div>
      <div className="reasons">
        <p className="reasons-title">What callers wanted</p>
        {reasons.length ? <ul>{reasons.map(([why, n]) => <li key={why}><span>{why}</span><b className="num">{n}</b><i style={{width: (n / most) * 100 + '%'}} aria-hidden="true"/></li>)}</ul>
          : <p className="muted">No calls yet today.</p>}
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
  const list = later ?? now
  if (!list.length) return <Empty icon="cal" title="No clinics today"/>
  return <>
    {later && <p className="board-note">Today's list is done. Tomorrow:</p>}
    <ul className="board">{list.map(({doctor, total, seen, waiting, next}) => <li key={doctor.id} className={'room ' + deptClass(doctor.department_code)}>
      <header className="room-head">
        <button className="room-who" onClick={() => go('departments', 'doctor=' + doctor.id)} title={"Open " + doctor.name + "'s day"}>
          <b>{doctor.name}</b><small>{doctor.department} · Room {doctor.room}</small></button>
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
