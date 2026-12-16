import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {byVocura, counts, VISIT_STATE, type DayBook, type Doctor, type Slot} from './hospital'
import {Empty, Person} from './parts'
import {LocalAppointments} from './views'
import type {Desk} from './Console'

const shift = (day: string, by: number) => {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + by)).toISOString().slice(0, 10)
}
const dayName = (day: string) => {
  const [y, m, d] = day.split('-').map(Number)
  const label = new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-IN', {timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long'})
  const today = todayIST()
  return day === today ? 'Today, ' + label : day === shift(today, 1) ? 'Tomorrow, ' + label : label
}

// A slot's state as the board colours it: who booked it, and how far the visit has gone.
function look(slot: Slot) {
  const visit = slot.appointment
  if (!visit) return slot.status === 'blocked' ? 'blocked' : 'open'
  if (visit.status === 'completed') return 'seen'
  if (visit.status === 'no-show') return 'missed'
  if (visit.status === 'arrived') return 'arrived'
  return byVocura(visit) ? 'vocura' : 'desk'
}
const LEGEND: [string, string][] = [['vocura', 'Booked by Vocura'], ['desk', 'Booked at the desk'], ['arrived', 'Checked in'], ['seen', 'Seen'],
  ['missed', 'Missed'], ['open', 'Open'], ['blocked', 'Blocked']]
const initials = (name: string) => name.split(/\s+/).map(part => part[0]).slice(0, 2).join('').toUpperCase()

export default function Appointments({desk}: {desk: Desk}) {
  const connected = desk.link?.connected
  return <div className="view">
    <header className="view-head"><div><h1>Appointments</h1>
      <p className="lede">{connected ? 'The hospital\'s day book, live. Every booking, whoever made it.' : 'Bookings Vocura made on calls, updated live.'}</p></div></header>
    {desk.link === null ? <p className="muted" role="status">Checking the hospital connection…</p> : connected ? <DayBookView desk={desk}/> : <LocalAppointments/>}
  </div>
}

function DayBookView({desk}: {desk: Desk}) {
  const [day, setDay] = useState(todayIST)
  const [mode, setMode] = useState<'board' | 'list'>('board')
  const [only, setOnly] = useState(false)
  const [picked, setPicked] = useState<{doctor: Doctor, slot: Slot} | null>(null)
  const book = usePoll<DayBook>('/api/staff/desk/day?day=' + day, 10000)
  const totals = counts(book.data)
  const move = (by: number) => { setDay(d => shift(d, by)); setPicked(null) }

  return <>
    <div className="toolbar">
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => move(-1)}><Icon name="left"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        <button className="icon-btn" aria-label="Next day" onClick={() => move(1)}><Icon name="right"/></button>
        {day !== todayIST() && <button className="btn sm quiet" onClick={() => { setDay(todayIST()); setPicked(null) }}>Today</button>}
      </div>
      <div className="seg" role="radiogroup" aria-label="Show as">
        {([['board', 'Slots'], ['list', 'List']] as const).map(([value, label]) => <label key={value}>
          <input type="radio" name="mode" checked={mode === value} onChange={() => setMode(value)}/><span>{label}</span></label>)}
      </div>
    </div>
    {book.data && <p className="daysum">
      <span><b className="num">{totals.booked}</b> booked</span><span className="by-ai"><b className="num">{totals.byVocura}</b> by Vocura</span>
      <span><b className="num">{totals.arrived}</b> checked in</span><span><b className="num">{totals.seen}</b> seen</span>
      {totals.missed > 0 && <span className="warn-text"><b className="num">{totals.missed}</b> missed</span>}<span><b className="num">{totals.open}</b> open slots left</span></p>}
    {book.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{book.error}</p>
      : !book.data ? <p className="muted" role="status">Reading the day book…</p>
      : !book.data.doctors.length ? <Empty icon="cal" title="No clinics on this day">The hospital has not opened any slots for this date.</Empty>
      : mode === 'board' ? <Board book={book.data} picked={picked} pick={setPicked} desk={desk}/>
      : <List book={book.data} only={only} setOnly={setOnly} desk={desk}/>}
  </>
}

function Board({book, picked, pick, desk}: {book: DayBook, picked: {doctor: Doctor, slot: Slot} | null, pick: (value: {doctor: Doctor, slot: Slot} | null) => void, desk: Desk}) {
  const times = [...new Set(book.doctors.flatMap(d => d.slots.map(s => s.starts.slice(11, 16))))].sort()
  // A gap column marks the break between the morning and evening clinics.
  const columns = times.flatMap((time, i) => i && Number(time.slice(0, 2)) - Number(times[i - 1].slice(0, 2)) >= 2 ? ['gap', time] : [time])
  const now = book.now.slice(11, 16)
  const isToday = book.day === book.now.slice(0, 10)
  // The slot under way right now, if a clinic is running (each slot lasts 15 minutes).
  const minutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
  const current = isToday ? times.find(t => minutes(now) >= minutes(t) && minutes(now) < minutes(t) + 15) : undefined
  return <section className="panel flush board-wrap" aria-label="Slots by doctor">
    <div className="slots" style={{gridTemplateColumns: `minmax(170px, 210px) ${columns.map(c => c === 'gap' ? '14px' : 'minmax(30px, 1fr)').join(' ')}`}}>
      <div className="slots-corner">Doctor</div>
      {columns.map((time, i) => time === 'gap' ? <div key={'g' + i} className="slots-gap" aria-hidden="true"/>
        : <div key={time} className={'slots-time num' + (time.endsWith(':00') ? ' hour' : '') + (time === current ? ' now' : '')}>
          {time.endsWith(':00') || i === 0 || columns[i - 1] === 'gap' ? slotTime(book.day + 'T' + time) : ''}</div>)}
      {book.doctors.map(doctor => {
        const at = new Map(doctor.slots.map(slot => [slot.starts.slice(11, 16), slot]))
        return [<div key={doctor.id} className="slots-doc"><b>{doctor.name}</b><span>{doctor.department}, room {doctor.room}</span></div>,
          ...columns.map((time, i) => {
            if (time === 'gap') return <div key={doctor.id + 'g' + i} className="slots-gap" aria-hidden="true"/>
            const slot = at.get(time)
            if (!slot) return <div key={doctor.id + time} className="cell none" aria-hidden="true"/>
            const state = look(slot)
            const visit = slot.appointment
            const label = slotTime(slot.starts) + ', ' + doctor.name + ': ' + (visit ? visit.patient.name + ', ' + LEGEND.find(([k]) => k === state)![1] : state === 'blocked' ? 'blocked' : 'open')
            const past = isToday && time < now
            return <button key={doctor.id + time} className={'cell ' + state + (past ? ' past' : '') + (picked?.slot.id === slot.id ? ' picked' : '')}
              aria-label={label} title={label} aria-pressed={picked?.slot.id === slot.id} onClick={() => pick(picked?.slot.id === slot.id ? null : {doctor, slot})}>
              {visit ? initials(visit.patient.name) : ''}</button>
          })]
      })}
    </div>
    <div className="board-foot">
      <ul className="legend-row" aria-label="Colours">{LEGEND.map(([key, label]) => <li key={key}><i className={'cell ' + key} aria-hidden="true"/>{label}</li>)}</ul>
      {picked ? <SlotDetail {...picked} desk={desk}/> : <p className="muted">Pick a slot to see who is booked.</p>}
    </div>
  </section>
}

function SlotDetail({doctor, slot, desk}: {doctor: Doctor, slot: Slot, desk: Desk}) {
  const visit = slot.appointment
  return <div className="slot-detail" aria-live="polite">
    <time className="num">{slotTime(slot.starts)}</time>
    <div className="slot-who">{visit ? <Person who={visit.patient}/> : <b>{slot.status === 'blocked' ? 'Blocked by the hospital' : 'Open'}</b>}
      <span>{doctor.name}, {doctor.department}</span></div>
    {visit && <>
      <span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span>
      <span className={'tag noDot ' + (byVocura(visit) ? 'ai' : 'hos')}>{byVocura(visit) ? 'Booked by Vocura' : 'Booked at the desk'}</span>
      <code className="ref">{visit.reference}</code>
      <button className="btn sm" onClick={() => desk.go('patients', 'id=' + visit.patient.id)}><Icon name="person"/>Open patient</button>
    </>}
  </div>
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
        <td>{visit.visit_type === 'new' ? 'First visit' : 'Follow-up'}</td>
        <td>{byVocura(visit) ? <span className="tag ai noDot">Vocura</span> : <span className="tag hos noDot">Front desk</span>}</td>
        <td><span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span>{visit.token && <small className="sub">Token <span className="num">{visit.token}</span></small>}</td>
        <td><code className="ref">{visit.reference}</code></td>
      </tr>)}</tbody>
    </table> : <Empty icon="cal" title={only ? 'Vocura booked nothing on this day' : 'No bookings on this day'}>{only ? 'Switch the filter off to see every booking.' : 'Open slots are on the Slots view.'}</Empty>}
  </section>
}
