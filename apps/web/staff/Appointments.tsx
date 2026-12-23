import React, {useEffect, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {dayName, shiftDay, slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {counts, deptClass, VISIT_STATE, type DayBook, type Doctor, type Slot} from './hospital'
import {Empty, Person} from './parts'
import {LocalAppointments} from './views'
import type {Desk} from './Console'

const VISIT_TYPE: Record<string, string> = {new: 'New', 'follow-up': 'Follow-up', referral: 'Referral'}

export default function Appointments({desk}: {desk: Desk}) {
  const connected = desk.link?.connected
  return <div className="view">
    <header className="view-head"><div><h1>Appointments</h1>
      <p className="lede">{connected ? 'The hospital’s own book. New bookings and changes show here within seconds.' : 'Bookings made on calls.'}</p></div></header>
    {desk.link === null ? <p className="muted" role="status">Checking the hospital connection…</p> : connected ? <DayBookView desk={desk}/> : <LocalAppointments/>}
  </div>
}

function DayBookView({desk}: {desk: Desk}) {
  const [day, setDay] = useState(todayIST)
  // Eight doctors side by side do not fit a phone: small screens open on the list, the book is one tap away.
  const [mode, setMode] = useState<'grid' | 'list'>(() => matchMedia('(max-width: 720px)').matches ? 'list' : 'grid')
  const [department, setDepartment] = useState('')
  const book = usePoll<DayBook>('/api/staff/desk/day?day=' + day, 10000)
  const departments = [...new Map((book.data?.doctors ?? []).map(d => [d.department_code, d.department])).entries()]
  // Never show an empty book under "All departments" when a filter is absent on the new day.
  const selected = departments.some(([code]) => code === department) ? department : ''
  const doctors = (book.data?.doctors ?? []).filter(d => !selected || d.department_code === selected)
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
          <select value={selected} onChange={e => setDepartment(e.target.value)}>
            <option value="">All departments</option>{departments.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select></label>
        <div className="seg" role="radiogroup" aria-label="Show as">
          {([['grid', 'Book'], ['list', 'List']] as const).map(([value, label]) => <label key={value}>
            <input type="radio" name="mode" checked={mode === value} onChange={() => setMode(value)}/><span>{label}</span></label>)}
        </div>
      </div>
    </div>
    {shown && <p className="daysum">
      <span><b className="num">{totals.booked}</b> {totals.booked === 1 ? 'patient' : 'patients'}</span><span><b className="num">{totals.seen}</b> seen</span>
      <span><b className="num">{totals.arrived}</b> in waiting room</span>
      {totals.missed > 0 && <span className="warn-text"><b className="num">{totals.missed}</b> missed</span>}<span><b className="num">{totals.open}</b> {totals.open === 1 ? 'free time' : 'free times'}{day === todayIST() ? ' left' : ''}</span></p>}
    {book.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{book.error}</p>
      : !shown ? <p className="muted" role="status">Reading the appointment book…</p>
      : !shown.doctors.length ? <Empty icon="cal" title="No clinics on this day">The hospital has no outpatient sessions on this date. Pick another day.</Empty>
      : mode === 'grid' ? <Book book={shown} desk={desk}/>
      : <List book={shown} desk={desk}/>}
  </>
}

// Time down the side, one column per doctor, the way the hospital's own book reads.
function Book({book, desk}: {book: DayBook, desk: Desk}) {
  const wrap = useRef<HTMLDivElement>(null)
  const [edges, setEdges] = useState({left:false, right:false})
  useEffect(() => {
    const el = wrap.current!
    const check = () => setEdges({left: el.scrollLeft > 1, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 1})
    const observer = new ResizeObserver(check)
    observer.observe(el)
    observer.observe(el.querySelector('table')!)
    el.addEventListener('scroll', check)
    return () => { el.removeEventListener('scroll', check); observer.disconnect() }
  }, [])
  // Open the book at the present: nobody at a desk at 5 pm is looking for 9:30.
  useEffect(() => {
    const el = wrap.current!, row = el.querySelector<HTMLElement>('tr.now') ?? el.querySelector<HTMLElement>('tr.soon')
    if (row) el.scrollTop = row.offsetTop - el.querySelector('thead')!.offsetHeight - 60
  }, [book.day])
  const move = (direction: number) => {
    const el = wrap.current!
    // Align the next doctor to the sticky time column even after a partial swipe.
    const time = el.querySelector('thead .t')!.getBoundingClientRect().right
    const offsets = Array.from(el.querySelectorAll('thead th:not(.t)'), th =>
      th.getBoundingClientRect().left - time + el.scrollLeft)
    const left = direction > 0
      ? offsets.find(x => x > el.scrollLeft + 1) ?? el.scrollWidth
      : offsets.reverse().find(x => x < el.scrollLeft - 1) ?? 0
    el.scrollTo({left, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'})
  }
  const times = [...new Set(book.doctors.flatMap(d => d.slots.map(s => s.starts.slice(11, 16))))].sort()
  const now = book.now.slice(11, 16)
  const isToday = book.day === book.now.slice(0, 10)
  const minutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
  const current = isToday ? times.find(t => minutes(now) >= minutes(t) && minutes(now) < minutes(t) + 15) : undefined
  const soon = isToday && !current ? times.find(t => t > now) ?? times.at(-1) : undefined
  const cells = new Map(book.doctors.map(d => [d.id, new Map(d.slots.map(s => [s.starts.slice(11, 16), s]))]))
  return <>
    {(edges.left || edges.right) && <div className="book-pager">
      <span>{book.doctors.length} {book.doctors.length === 1 ? 'doctor' : 'doctors'}</span>
      <button className="btn sm" disabled={!edges.left} onClick={() => move(-1)}><Icon name="left"/>Previous doctors</button>
      <button className="btn sm" disabled={!edges.right} onClick={() => move(1)}>More doctors<Icon name="right"/></button>
    </div>}
    <div ref={wrap} className="book-wrap" tabIndex={0} aria-label="Appointment book. Scroll sideways for more doctors.">
      <table className="book" style={{'--doctors': book.doctors.length} as React.CSSProperties}>
        <thead><tr><th scope="col" className="t">Time</th>
          {book.doctors.map(d => <th key={d.id} scope="col" className={deptClass(d.department_code)}><b>{d.name}</b><small>{d.department}, room {d.room}</small></th>)}</tr></thead>
        <tbody>{times.map((time, i) => {
          const gap = i > 0 && minutes(time) - minutes(times[i - 1]) > 60
          return <tr key={time} className={(time === current ? 'now' : time === soon ? 'soon' : '') + (gap ? ' after-gap' : '')}>
            <th scope="row" className="t num">{slotTime(book.day + 'T' + time)}</th>
            {book.doctors.map(d => <Cell key={d.id} slot={cells.get(d.id)?.get(time)} past={isToday && minutes(time) + 15 <= minutes(now)} doctor={d} desk={desk}/>)}
          </tr>})}</tbody>
      </table>
    </div>
    <ul className="day-key" aria-label="What the colours mean">
      <li><i className="v-expected" aria-hidden="true"/>Expected</li><li><i className="v-waiting" aria-hidden="true"/>In waiting room</li><li><i className="v-seen" aria-hidden="true"/>Seen</li>
      <li><i className="v-missed" aria-hidden="true"/>Missed</li><li><i className="v-free" aria-hidden="true"/>Free</li><li><i className="v-blocked" aria-hidden="true"/>Doctor not available</li>
    </ul>
  </>
}

function Cell({slot, past, doctor, desk}: {slot?: Slot, past: boolean, doctor: Doctor, desk: Desk}) {
  if (!slot) return <td className="none" aria-label={doctor.name + ': no session'}/>
  const visit = slot.appointment
  if (!visit) {
    if (slot.status === 'blocked') return <td className="blocked"><span>Not available</span></td>
    return <td className={past ? 'past' : 'open'}>{past ? '' : <span>Free</span>}</td>
  }
  const state = VISIT_STATE[visit.status]
  return <td className={'taken is-' + visit.status}>
    <button className="cell-who" onClick={() => desk.open(visit.patient.id)} title={'Open ' + visit.patient.name}>
      <b>{visit.patient.name}</b>
      <small>{VISIT_TYPE[visit.visit_type] ?? visit.visit_type}, MRN <span className="num">{visit.patient.mrn}</span></small>
    </button>
    <span className="cell-tags">
      {visit.status !== 'booked' && <span className={'tag ' + (state?.tone ?? '')}>{state?.label}{visit.status === 'arrived' && visit.token ? ', token ' + visit.token : ''}</span>}
    </span>
  </td>
}

function List({book, desk}: {book: DayBook, desk: Desk}) {
  const rows = book.doctors.flatMap(doctor => doctor.slots.filter(slot => slot.appointment).map(slot => ({doctor, slot, visit: slot.appointment!})))
    .sort((a, b) => a.slot.starts.localeCompare(b.slot.starts) || a.doctor.name.localeCompare(b.doctor.name))
  return <section className="panel flush" aria-label="Booked visits">
    {rows.length ? <table className="table visit-list">
      <thead><tr><th scope="col">Time</th><th scope="col">Patient</th><th scope="col">Doctor</th><th scope="col">Visit</th><th scope="col">Status</th></tr></thead>
      <tbody>{rows.map(({doctor, slot, visit}) => <tr key={visit.id} className={'is-' + visit.status}>
        <td className="num"><b>{slotTime(slot.starts)}</b></td>
        <td><button className="rowlink" onClick={() => desk.open(visit.patient.id)}><Person who={visit.patient}/></button></td>
        <td>{doctor.name}<small className="sub">{doctor.department}, room {doctor.room}</small></td>
        <td>{VISIT_TYPE[visit.visit_type] ?? visit.visit_type}</td>
        <td><span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span>{visit.token && <small className="sub">Token <span className="num">{visit.token}</span></small>}</td>
      </tr>)}</tbody>
    </table> : <Empty icon="cal" title="No bookings on this day"/>}
  </section>
}
