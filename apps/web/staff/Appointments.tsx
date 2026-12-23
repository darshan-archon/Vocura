import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {dayName, shiftDay, slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {counts, VISIT_TYPE, type DayBook} from './hospital'
import {Empty, Person} from './parts'
import Rooms, {clinicsLeft, StateTag} from './Rooms'
import {LocalAppointments} from './views'
import type {Desk} from './Console'

export default function Appointments({desk, query}: {desk: Desk, query: URLSearchParams}) {
  const connected = desk.link?.connected
  return <div className="view">
    <header className="view-head"><div><h1>Appointments</h1>
      <p className="lede">{connected ? 'Who is coming in, and which doctors still have free times.' : 'Bookings made on calls.'}</p></div></header>
    {desk.link === null ? <p className="muted" role="status">Checking the hospital connection…</p>
      : connected ? <DayBookView key={query.toString()} desk={desk} doctor={Number(query.get('doctor')) || null}/> : <LocalAppointments/>}
  </div>
}

function DayBookView({desk, doctor}: {desk: Desk, doctor: number | null}) {
  const today = todayIST()
  const [picked, setPicked] = useState<string | null>(null)
  const [mode, setMode] = useState<'doctors' | 'time'>('doctors')
  const [department, setDepartment] = useState('')
  const [only, setOnly] = useState(doctor)
  // Once today's clinics are over the page opens on tomorrow, which is what anyone at the desk is asked about.
  const first = usePoll<DayBook>('/api/staff/desk/day?day=' + today, 10000)
  const over = Boolean(first.data && !clinicsLeft(first.data))
  const day = picked ?? (over ? shiftDay(today, 1) : today)
  const other = usePoll<DayBook>(day === today ? null : '/api/staff/desk/day?day=' + day, 10000)
  const book = day === today ? first : first.data || picked ? other : first
  const data = book.data?.day === day ? book.data : null
  const departments = [...new Map((data?.doctors ?? []).map(d => [d.department_code, d.department])).entries()]
  // Never show an empty book under "All departments" when a filter is absent on the new day.
  const selected = departments.some(([code]) => code === department) ? department : ''
  const doctors = (data?.doctors ?? []).filter(d => d.slots.length && (!selected || d.department_code === selected) && (!only || d.id === only))
  const shown = data && {...data, doctors}
  const totals = counts(shown)
  const one = only && data?.doctors.find(d => d.id === only)

  return <>
    <div className="toolbar">
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => setPicked(shiftDay(day, -1))}><Icon name="left"/></button>
        <button className="icon-btn" aria-label="Next day" onClick={() => setPicked(shiftDay(day, 1))}><Icon name="right"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        {day !== today && <button className="btn sm" onClick={() => setPicked(today)}>Today</button>}
      </div>
      <div className="toolbar-right">
        <label className="select"><span className="sr">Department</span>
          <select value={selected} onChange={e => { setDepartment(e.target.value); setOnly(null) }}>
            <option value="">All departments</option>{departments.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select></label>
        <div className="seg" role="radiogroup" aria-label="Show as">
          {([['doctors', 'By doctor'], ['time', 'By time']] as const).map(([value, label]) => <label key={value}>
            <input type="radio" name="mode" checked={mode === value} onChange={() => setMode(value)}/><span>{label}</span></label>)}
        </div>
      </div>
    </div>
    {over && !picked && <p className="notice"><Icon name="info"/>Today’s clinics have finished, so this is tomorrow.</p>}
    {one && <p className="only">Showing {one.name} only. <button className="linkish" onClick={() => setOnly(null)}>Show every doctor</button></p>}
    {shown && shown.doctors.length > 0 && <ul className="daysum">
      <li><b className="num">{totals.booked}</b> {totals.booked === 1 ? 'patient' : 'patients'}</li>
      {totals.seen > 0 && <li className="s-seen"><b className="num">{totals.seen}</b> seen</li>}
      {totals.arrived > 0 && <li className="s-waiting"><b className="num">{totals.arrived}</b> in the waiting room</li>}
      {totals.missed > 0 && <li className="s-missed"><b className="num">{totals.missed}</b> missed</li>}
      <li className="s-free"><b className="num">{totals.open}</b> {totals.open === 1 ? 'free time' : 'free times'}{day === today ? ' left' : ''}</li></ul>}
    {book.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{book.error}</p>
      : !shown ? <p className="muted" role="status">Reading the appointment book…</p>
      : !shown.doctors.length ? <Empty icon="cal" title="No clinics on this day">The hospital has no outpatient sessions on this date. Pick another day.</Empty>
      : mode === 'doctors' ? <Rooms book={shown} open={desk.open} go={desk.go}/>
      : <List book={shown} desk={desk}/>}
  </>
}

function List({book, desk}: {book: DayBook, desk: Desk}) {
  const rows = book.doctors.flatMap(doctor => doctor.slots.filter(slot => slot.appointment && slot.appointment.status !== 'cancelled').map(slot => ({doctor, slot, visit: slot.appointment!})))
    .sort((a, b) => a.slot.starts.localeCompare(b.slot.starts) || a.doctor.name.localeCompare(b.doctor.name))
  return <section className="panel flush" aria-label="Booked visits">
    {rows.length ? <table className="table visit-list">
      <thead><tr><th scope="col">Time</th><th scope="col">Patient</th><th scope="col">Doctor</th><th scope="col">Visit</th><th scope="col">Status</th></tr></thead>
      <tbody>{rows.map(({doctor, slot, visit}) => <tr key={visit.id} className={'is-' + visit.status}>
        <td className="num"><b>{slotTime(slot.starts)}</b></td>
        <td><button className="rowlink" onClick={() => desk.open(visit.patient.id)}><Person who={visit.patient}/></button></td>
        <td>{doctor.name}<small className="sub">{doctor.department}, <span className="nb">room {doctor.room}</span></small></td>
        <td>{VISIT_TYPE[visit.visit_type] ?? visit.visit_type}</td>
        <td><StateTag starts={slot.starts} visit={visit} now={book.now}/></td>
      </tr>)}</tbody>
    </table> : <Empty icon="cal" title="No bookings on this day"/>}
  </section>
}
