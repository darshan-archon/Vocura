import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {dayName, shiftDay, slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {byVocura, counts, VISIT_STATE, type DayBook, type Doctor, type Slot} from './hospital'
import {Empty, Person} from './parts'
import {LocalAppointments} from './views'
import type {Desk} from './Console'

const VISIT_TYPE: Record<string, string> = {new: 'First visit', 'follow-up': 'Follow-up', referral: 'Referral'}

export default function Appointments({desk}: {desk: Desk}) {
  const connected = desk.link?.connected
  return <div className="view">
    <header className="view-head"><div><h1>Appointments</h1>
      <p className="lede">{connected ? 'The hospital\'s appointment book, live. Every booking, whoever made it.' : 'Bookings Vocura made on calls, updated live.'}</p></div></header>
    {desk.link === null ? <p className="muted" role="status">Checking the hospital connection…</p> : connected ? <DayBookView desk={desk}/> : <LocalAppointments/>}
  </div>
}

function DayBookView({desk}: {desk: Desk}) {
  const [day, setDay] = useState(todayIST)
  const [mode, setMode] = useState<'grid' | 'list'>('grid')
  const [department, setDepartment] = useState('')
  const [only, setOnly] = useState(false)
  const book = usePoll<DayBook>('/api/staff/desk/day?day=' + day, 10000)
  const departments = [...new Map((book.data?.doctors ?? []).map(d => [d.department_code, d.department])).entries()]
  const doctors = (book.data?.doctors ?? []).filter(d => !department || d.department_code === department)
  const shown = book.data ? {...book.data, doctors} : null
  const totals = counts(shown)

  return <>
    <div className="toolbar">
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => setDay(d => shiftDay(d, -1))}><Icon name="left"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        <button className="icon-btn" aria-label="Next day" onClick={() => setDay(d => shiftDay(d, 1))}><Icon name="right"/></button>
        {day !== todayIST() && <button className="btn sm quiet" onClick={() => setDay(todayIST())}>Today</button>}
      </div>
      <div className="toolbar-right">
        <label className="select"><span className="sr">Department</span>
          <select value={department} onChange={e => setDepartment(e.target.value)}>
            <option value="">All departments</option>{departments.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select></label>
        <div className="seg" role="radiogroup" aria-label="Show as">
          {([['grid', 'Book'], ['list', 'List']] as const).map(([value, label]) => <label key={value}>
            <input type="radio" name="mode" checked={mode === value} onChange={() => setMode(value)}/><span>{label}</span></label>)}
        </div>
      </div>
    </div>
    {shown && <p className="daysum">
      <span><b className="num">{totals.booked}</b> booked</span><span className="by-ai"><b className="num">{totals.byVocura}</b> by Vocura</span>
      <span><b className="num">{totals.arrived}</b> checked in</span><span><b className="num">{totals.seen}</b> seen</span>
      {totals.missed > 0 && <span className="warn-text"><b className="num">{totals.missed}</b> missed</span>}<span><b className="num">{totals.open}</b> open slots left</span></p>}
    {book.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{book.error}</p>
      : !shown ? <p className="muted" role="status">Reading the appointment book…</p>
      : !shown.doctors.length ? <Empty icon="cal" title="No clinics on this day">The hospital has no outpatient sessions on this date. Pick another day.</Empty>
      : mode === 'grid' ? <Book book={shown} desk={desk}/>
      : <List book={shown} only={only} setOnly={setOnly} desk={desk}/>}
  </>
}

// Time down the side, one column per doctor, the way the hospital's own book reads.
function Book({book, desk}: {book: DayBook, desk: Desk}) {
  const times = [...new Set(book.doctors.flatMap(d => d.slots.map(s => s.starts.slice(11, 16))))].sort()
  const now = book.now.slice(11, 16)
  const isToday = book.day === book.now.slice(0, 10)
  const minutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
  const current = isToday ? times.find(t => minutes(now) >= minutes(t) && minutes(now) < minutes(t) + 15) : undefined
  const cells = new Map(book.doctors.map(d => [d.id, new Map(d.slots.map(s => [s.starts.slice(11, 16), s]))]))
  return <>
    <div className="book-wrap" tabIndex={0} aria-label="Appointment book. Scroll sideways for more doctors.">
      <table className="book">
        <thead><tr><th scope="col" className="t">Time</th>
          {book.doctors.map(d => <th key={d.id} scope="col"><b>{d.name}</b><small>{d.department}, room {d.room}</small></th>)}</tr></thead>
        <tbody>{times.map((time, i) => {
          const gap = i > 0 && minutes(time) - minutes(times[i - 1]) > 60
          return <tr key={time} className={(time === current ? 'now' : '') + (gap ? ' after-gap' : '')}>
            <th scope="row" className="t num">{slotTime(book.day + 'T' + time)}</th>
            {book.doctors.map(d => <Cell key={d.id} slot={cells.get(d.id)?.get(time)} past={isToday && minutes(time) + 15 <= minutes(now)} doctor={d} desk={desk}/>)}
          </tr>})}</tbody>
      </table>
    </div>
    <ul className="legend-row" aria-label="Key">
      <li><i className="key vocura" aria-hidden="true"/>Booked by Vocura</li><li><i className="key staff" aria-hidden="true"/>Booked by hospital staff</li>
      <li><i className="key open" aria-hidden="true"/>Open</li><li><i className="key blocked" aria-hidden="true"/>Blocked</li>
    </ul>
  </>
}

function Cell({slot, past, doctor, desk}: {slot?: Slot, past: boolean, doctor: Doctor, desk: Desk}) {
  if (!slot) return <td className="none" aria-label={doctor.name + ': no session'}/>
  const visit = slot.appointment
  if (!visit) {
    if (slot.status === 'blocked') return <td className="blocked"><span>Blocked</span></td>
    return <td className={past ? 'past' : 'open'}>{past ? '' : <span>Open</span>}</td>
  }
  const state = VISIT_STATE[visit.status]
  return <td className={'taken ' + (byVocura(visit) ? 'vocura' : 'staff') + ' is-' + visit.status}>
    <button className="cell-who" onClick={() => desk.go('patients', 'id=' + visit.patient.id)} title={'Open ' + visit.patient.name}>
      <b>{visit.patient.name}</b>
      <small>MRN <span className="num">{visit.patient.mrn}</span>, {VISIT_TYPE[visit.visit_type] ?? visit.visit_type}</small>
    </button>
    <span className="cell-tags">
      {visit.status !== 'booked' && <span className={'tag ' + (state?.tone ?? '')}>{state?.label ?? visit.status}{visit.token ? ' · ' + visit.token : ''}</span>}
      {byVocura(visit) && <span className="tag ai noDot">Vocura</span>}
    </span>
  </td>
}

function List({book, only, setOnly, desk}: {book: DayBook, only: boolean, setOnly: (value: boolean) => void, desk: Desk}) {
  const rows = book.doctors.flatMap(doctor => doctor.slots.filter(slot => slot.appointment && (!only || byVocura(slot.appointment))).map(slot => ({doctor, slot, visit: slot.appointment!})))
    .sort((a, b) => a.slot.starts.localeCompare(b.slot.starts) || a.doctor.name.localeCompare(b.doctor.name))
  return <section className="panel flush" aria-label="Booked visits">
    <div className="list-head"><label className="toggle"><input type="checkbox" role="switch" checked={only} onChange={e => setOnly(e.target.checked)}/><span>Only bookings made by Vocura</span></label>
      <span className="muted num">{rows.length} visits</span></div>
    {rows.length ? <table className="table">
      <thead><tr><th scope="col">Time</th><th scope="col">Patient</th><th scope="col">Doctor</th><th scope="col">Visit</th><th scope="col">Booked by</th><th scope="col">Status</th><th scope="col">Reference</th></tr></thead>
      <tbody>{rows.map(({doctor, slot, visit}) => <tr key={visit.id} className={'is-' + visit.status}>
        <td className="num"><b>{slotTime(slot.starts)}</b></td>
        <td><button className="rowlink" onClick={() => desk.go('patients', 'id=' + visit.patient.id)}><Person who={visit.patient}/></button></td>
        <td>{doctor.name}<small className="sub">{doctor.department}, room {doctor.room}</small></td>
        <td>{VISIT_TYPE[visit.visit_type] ?? visit.visit_type}</td>
        <td>{byVocura(visit) ? <span className="tag ai noDot">Vocura</span> : <span className="tag hos noDot">Hospital staff</span>}</td>
        <td><span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span>{visit.token && <small className="sub">Token <span className="num">{visit.token}</span></small>}</td>
        <td><code className="ref">{visit.reference}</code></td>
      </tr>)}</tbody>
    </table> : <Empty icon="cal" title={only ? 'Vocura booked nothing on this day' : 'No bookings on this day'}>{only ? 'Switch the filter off to see every booking.' : 'Open slots are on the Book view.'}</Empty>}
  </section>
}
