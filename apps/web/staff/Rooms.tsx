import {Icon, DEPT_ICON} from '../ui/Icons'
import {slotTime} from '../lib/time'
import {Empty} from './parts'
import {deptClass, VISIT_TYPE, type DayBook, type Doctor, type Visit} from './hospital'

// One card per doctor: who is in which room, who they see next and when they are free. The home page shows the next
// few visits; the appointments page shows the whole day.

type State = 'seen' | 'waiting' | 'expected' | 'late' | 'missed'
const LABEL: Record<State, string> = {seen: 'Seen', waiting: 'Waiting', expected: 'Expected', late: 'Not here yet', missed: 'Missed'}
const TONE: Record<State, string> = {seen: 'live', waiting: 'wait', expected: '', late: 'wait', missed: 'alert'}

export function stateOf(starts: string, visit: Visit, now: string): State {
  return visit.status === 'completed' ? 'seen' : visit.status === 'arrived' ? 'waiting' : visit.status === 'no-show' ? 'missed'
    : starts < now.slice(0, 16) ? 'late' : 'expected'
}
export function StateTag({starts, visit, now}: {starts: string, visit: Visit, now: string}) {
  const state = stateOf(starts, visit, now)
  return <span className={'tag ' + TONE[state]}>{LABEL[state]}{state === 'waiting' && visit.token ? ', token ' + visit.token : ''}</span>
}

const minutes = (at: string) => Number(at.slice(11, 13)) * 60 + Number(at.slice(14, 16))
const plus = (at: string, by: number) => {
  const total = minutes(at) + by
  return at.slice(0, 11) + String(Math.floor(total / 60)).padStart(2, '0') + ':' + String(total % 60).padStart(2, '0')
}
const some = (n: number, one: string) => n + ' ' + one + (n === 1 ? '' : 's')

type Row = {kind: 'visit', starts: string, visit: Visit} | {kind: 'free' | 'away', starts: string, until: string, count: number}

// The day in the order it happens. Free times next to each other become one line; times already past are left out.
export function dayRows(doctor: Doctor, now: string): Row[] {
  const slots = [...doctor.slots].sort((a, b) => a.starts.localeCompare(b.starts))
  const step = Math.min(60, ...slots.slice(1).map((s, i) => minutes(s.starts) - minutes(slots[i].starts)).filter(gap => gap > 0))
  const rows: Row[] = []
  for (const slot of slots) {
    const visit = slot.appointment && slot.appointment.status !== 'cancelled' ? slot.appointment : null
    if (visit) { rows.push({kind: 'visit', starts: slot.starts, visit}); continue }
    const kind = slot.status === 'blocked' ? 'away' : 'free'
    if (kind === 'free' && slot.starts < now.slice(0, 16)) continue
    const last = rows.at(-1)
    if (last && last.kind === kind && last.until.slice(0, 16) === slot.starts.slice(0, 16)) {
      last.until = plus(slot.starts, step); last.count++
    } else rows.push({kind, starts: slot.starts, until: plus(slot.starts, step), count: 1})
  }
  return rows
}

// Is anyone still to be seen, or any time still to come?
export const clinicsLeft = (book: DayBook) => book.doctors.some(d => d.slots.some(s => s.appointment?.status === 'arrived'
  || (s.starts >= book.now.slice(0, 16) && s.status !== 'blocked')))

export default function Rooms({book, next, open, go}: {book: DayBook, next?: number,
  open: (patient: number) => void, go: (view: string, query?: string) => void}) {
  const doctors = book.doctors.filter(d => d.slots.length)
  if (!doctors.length) return <Empty icon="cal" title="No clinics on this day">The hospital has no outpatient sessions on this date.</Empty>
  return <ul className={'rooms' + (next ? '' : ' whole')}>{doctors.map(d => <Room key={d.id} doctor={d} day={book.day} now={book.now} next={next} open={open} go={go}/>)}</ul>
}

function Room({doctor, day, now, next, open, go}: {doctor: Doctor, day: string, now: string, next?: number,
  open: (patient: number) => void, go: (view: string, query?: string) => void}) {
  const rows = dayRows(doctor, now)
  const visits = rows.filter(row => row.kind === 'visit')
  const left = visits.filter(row => ['waiting', 'late', 'expected'].includes(stateOf(row.starts, row.visit, now)))
    .sort((a, b) => Number(b.visit.status === 'arrived') - Number(a.visit.status === 'arrived') || a.starts.localeCompare(b.starts))
  const free = rows.reduce((n, row) => row.kind === 'free' ? n + row.count : n, 0)
  const away = !visits.length && rows.length > 0 && rows.every(row => row.kind === 'away')
  const shown = next ? left.slice(0, next) : rows
  return <li className={'room ' + deptClass(doctor.department_code)}>
    <button className="room-who" onClick={() => go('departments', 'doctor=' + doctor.id + '&day=' + day)} title={'Open ' + doctor.name + '’s day'}>
      <span className="room-icon" aria-hidden="true"><Icon name={DEPT_ICON[doctor.department_code] ?? 'stetho'}/></span>
      <span><b>{doctor.name}</b><small>{doctor.department}, <span className="nb">room {doctor.room}</span></small></span>
    </button>
    <p className="room-sum">{away ? 'Not available on this day' : <><b className="num">{visits.length}</b> {visits.length === 1 ? 'patient' : 'patients'}
      <span className={free ? 'room-free' : 'room-full'}>{free ? some(free, 'free time') : 'No free times'}</span></>}</p>
    {!away && <ol className="room-day">
      {shown.map(row => row.kind === 'visit' ? <li key={row.visit.id} className={'is-' + stateOf(row.starts, row.visit, now)}>
        <button onClick={() => open(row.visit.patient.id)} title={'Open ' + row.visit.patient.name}>
          <time className="num">{slotTime(row.starts)}</time>
          <span><b>{row.visit.patient.name}</b><small>{VISIT_TYPE[row.visit.visit_type] ?? row.visit.visit_type}</small></span>
          {stateOf(row.starts, row.visit, now) !== 'expected' && <StateTag starts={row.starts} visit={row.visit} now={now}/>}
        </button></li>
        : <li key={row.kind + row.starts} className={'gap ' + row.kind}><span className="num">{slotTime(row.starts)}{row.count > 1 && ' to ' + slotTime(row.until)}</span>
          <span>{row.kind === 'away' ? 'Not available' : row.count > 1 ? row.count + ' free times' : 'Free'}</span></li>)}
      {!shown.length && <li className="gap"><span>{visits.length ? 'Everyone has been seen' : 'Nobody booked yet'}</span></li>}
      {next && left.length > next && <li className="gap more"><button className="linkish" onClick={() => go('appointments', 'doctor=' + doctor.id)}>{left.length - next} more</button></li>}
    </ol>}
  </li>
}
