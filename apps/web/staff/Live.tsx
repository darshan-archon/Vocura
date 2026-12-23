import {useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {personName} from '../lib/auth'
import {useLive} from './data'
import {usePoll} from './poll'
import {deptClass, type DayBook, type Doctor, type Slot, type Visit} from './hospital'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import Callbacks, {type CallbackRequest} from './Callbacks'
import type {CallItem} from './Calls'
import {EndedReviews, Handoffs, unassigned} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}
const some = (n: number, one: string, many = one + 's') => n + ' ' + (n === 1 ? one : many)
const hello = () => {
  const hour = Number(new Date().toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', hour: '2-digit', hourCycle: 'h23'}))
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

// The home page answers three questions in order: does anyone need me, who is on the phone, how is the day going.
export default function Live({desk, urgent, urgentCount}: {desk: Desk, urgent?: string, urgentCount: number}) {
  const {user, handoffs, calls, callsUnavailable, queueStatus} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + tomorrow() : null, 60000)
  const phone = usePoll<History>('/api/staff/calls?day=' + todayIST(), 15000)
  const line = usePoll<{waiting: number, longestSeconds: number}>('/api/staff/line', 5000)
  const back = usePoll<CallbackRequest[]>('/api/staff/callbacks', 10000)
  const inLine = line.data?.waiting ?? 0
  // The queue and the media list arrive independently. A handoff wins even if
  // the media list still says the automated receptionist is talking.
  const active = (handoffs ?? []).filter(item => !item.ended)
  const requests = new Set((handoffs ?? []).map(item => item.call))
  const other = calls?.filter(item => !requests.has(item.call)) ?? null
  const waiting = unassigned(handoffs).length
  const callbacks = back.data?.length ?? 0
  const ended = (handoffs ?? []).filter(item => item.ended).length
  const parts = [waiting && some(waiting, 'caller') + ' waiting for a person', callbacks && some(callbacks, 'patient') + ' to call back',
    ended && some(ended, 'ended call') + ' to check'].filter(Boolean) as string[]
  const known = handoffs !== null && back.data !== null && !queueStatus
  const sentence = !known ? 'Checking who needs you…' : parts.length ? parts.join(', ').replace(/, ([^,]*)$/, ' and $1') + '.' : 'Nobody is waiting for you right now.'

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
      <div><h1>{hello()}, {personName(user.username)}</h1><p className={'lede' + (waiting ? ' is-waiting' : '')}>{sentence}</p></div>
      {urgent && (urgent === hiddenUrgent || urgentCount > 1) && <button className="btn danger" onClick={showUrgent}><Icon name="alert"/>{some(urgentCount, 'urgent caller')}: show</button>}
    </header>

    <div className="live-top">
      <Panel title="Needs you" className="needs" aside={active.length > waiting ? <span className="queue-count">{active.length - waiting} already taken</span> : null}>
        <Handoffs phones={desk.phones}/>
        <Callbacks list={back.data} error={back.error} refresh={back.refresh}/>
        <EndedReviews/>
        {known && !active.length && !callbacks && !ended && <Empty icon="check" title="All clear">Callers who ask for a person, or for a call back, appear here by themselves.</Empty>}
      </Panel>
      <Panel title="On the phone now" count={callsUnavailable ? null : other?.length || null}>
        {inLine > 0 && <p className="line-wait" role="status"><Icon name="clock"/>{inLine} waiting for a free line, longest {Math.max(1, Math.round((line.data?.longestSeconds ?? 0) / 60))} min</p>}
        <CallList calls={other}/>
        <CallsToday data={phone.data} error={phone.error}/>
      </Panel>
    </div>

    <section className="panel day-panel" aria-labelledby="board-title">
      {connected ? <DoctorDay today={today.data} tomorrow={next.data} error={today.error} open={desk.open} go={desk.go}/>
        : <><header className="panel-head"><h2 id="board-title">Next appointments</h2></header><LocalNext/></>}
    </section>
  </div>
}

type Totals = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null, byHour: {hour: number, calls: number}[]}
type History = {calls: CallItem[], today: Totals | null}

// The day's calls in one line each; the calls themselves are a page away.
function CallsToday({data, error}: {data: History | null, error: string}) {
  const t = data?.today
  return <div className="so-far">
    <h3>Calls today</h3>
    {error && !t ? <p className="muted">{error}</p> : !t ? <p className="muted" role="status">Loading calls…</p>
      : !t.calls ? <p className="muted">No calls yet.</p>
      : <dl><div><dt>Answered</dt><dd className="num">{t.calls}</dd></div>
        <div><dt>Handled without staff</dt><dd className="num">{t.byVocura}</dd></div>
        <div><dt>Passed to a person</dt><dd className="num">{t.toStaff}</dd></div>
        <div><dt>Appointments booked</dt><dd className="num">{t.booked}</dd></div></dl>}
    <a href="#calls">Read today’s calls</a>
  </div>
}

// What a block in a doctor's day means. The same words and colours are used in the key, the strip and the visit list.
type State = 'seen' | 'waiting' | 'expected' | 'late' | 'missed'
const LABEL: Record<State, string> = {seen: 'Seen', waiting: 'In waiting room', expected: 'Expected', late: 'Not here yet', missed: 'Missed'}
const minutes = (at: string) => Number(at.slice(11, 13)) * 60 + Number(at.slice(14, 16))
const hourName = (h: number) => (h % 12 || 12) + (h < 12 ? ' am' : ' pm')

// One line per doctor, all on the same clock: what is done, who is waiting, what is still to come, and where the gaps are.
function DoctorDay({today, tomorrow, error, open, go}: {today: DayBook | null, tomorrow: DayBook | null, error: string,
  open: (patient: number) => void, go: (view: string, query?: string) => void}) {
  const head = (title: string, more?: string) => <header className="panel-head"><div><h2 id="board-title">{title}</h2>{more && <p className="muted">{more}</p>}</div>
    <a className="btn sm" href="#appointments">Open the appointment book</a></header>
  if (error) return <>{head('Doctors today')}<p className="notice warn" role="status"><Icon name="refresh"/>{error}</p></>
  if (!today) return <>{head('Doctors today')}<p className="muted" role="status">Loading the day…</p></>
  const now = today.now.slice(0, 16)
  const left = today.doctors.some(d => d.slots.some(s => s.appointment?.status === 'arrived' || (s.starts >= now && s.status !== 'blocked')))
  const later = !left && tomorrow?.doctors.some(d => d.slots.length) ? tomorrow : null
  const book = later ?? today
  const live = book === today
  const doctors = book.doctors.filter(d => d.slots.length)
  if (!doctors.length) return <>{head('Doctors today')}<Empty icon="cal" title="No clinics today"/></>
  const slots = doctors.flatMap(d => d.slots)
  const from = Math.floor(Math.min(...slots.map(s => minutes(s.starts))) / 60)
  const to = Math.ceil((Math.max(...slots.map(s => minutes(s.starts))) + 15) / 60)
  const at = (value: number) => (value - from * 60) / ((to - from) * 60) * 100
  const clockNow = live ? at(minutes(today.now)) : -1
  const stateOf = (slot: Slot, visit: Visit): State => visit.status === 'completed' ? 'seen' : visit.status === 'arrived' ? 'waiting'
    : visit.status === 'no-show' ? 'missed' : live && slot.starts < now ? 'late' : 'expected'
  return <>
    {head(live ? 'Doctors today' : 'Doctors tomorrow', live ? undefined : 'Today’s clinics have finished.')}
    <div className="day">
      <div className="day-hours" aria-hidden="true"><span/><div>{Array.from({length: to - from}, (_, i) => <i key={i} style={{left: at((from + i) * 60) + '%'}}>{hourName(from + i)}</i>)}</div><span/></div>
      <ul>{doctors.map(doctor => <DoctorLine key={doctor.id} doctor={doctor} live={live} now={now} at={at} clockNow={clockNow} stateOf={stateOf} open={open} go={go}
        hours={Array.from({length: to - from}, (_, i) => at((from + i) * 60))}/>)}</ul>
    </div>
    <ul className="day-key" aria-label="What the colours mean">{(Object.keys(LABEL) as State[]).filter(k => live || k === 'expected').map(k => <li key={k}><i className={'v-' + k} aria-hidden="true"/>{LABEL[k]}</li>)}
      <li><i className="v-free" aria-hidden="true"/>Free</li></ul>
  </>
}

function DoctorLine({doctor, live, now, at, clockNow, hours, stateOf, open, go}: {doctor: Doctor, live: boolean, now: string, at: (m: number) => number, clockNow: number,
  hours: number[], stateOf: (slot: Slot, visit: Visit) => State, open: (patient: number) => void, go: (view: string, query?: string) => void}) {
  const visits = doctor.slots.filter(s => s.appointment && s.appointment.status !== 'cancelled').map(s => ({slot: s, visit: s.appointment!, state: stateOf(s, s.appointment!)}))
  const waiting = visits.filter(v => v.state === 'waiting')
  const next = visits.find(v => v.state === 'expected')
  const count = (state: State) => visits.filter(v => v.state === state).length
  const width = at(15) - at(0)
  const free = doctor.slots.filter(s => s.status === 'open' && !s.appointment && (!live || s.starts >= now))
  const summary = some(visits.length, 'patient') + ': ' + (['seen', 'waiting', 'expected', 'late', 'missed'] as State[]).filter(count).map(k => count(k) + ' ' + LABEL[k].toLowerCase()).join(', ')
    + '. ' + some(free.length, 'free time')
  return <li className={deptClass(doctor.department_code)}>
    <button className="day-who" onClick={() => go('departments', 'doctor=' + doctor.id)} title={'Open ' + doctor.name + '’s day'}>
      <b>{doctor.name}</b><small>{doctor.department}, room {doctor.room}</small></button>
    <div className="day-strip" role="img" aria-label={summary}>
      {hours.map(x => <span key={x} className="day-hour" style={{left: x + '%'}}/>)}
      {free.map(s => <i key={s.id} className="v-free" title={slotTime(s.starts) + ', free'} style={{left: at(minutes(s.starts)) + '%', width: width + '%'}}/>)}
      {visits.map(({slot, visit, state}) => <i key={visit.id} className={'v-' + state} title={slotTime(slot.starts) + ', ' + visit.patient.name + ', ' + LABEL[state].toLowerCase()}
        style={{left: at(minutes(slot.starts)) + '%', width: width + '%'}}/>)}
      {clockNow >= 0 && clockNow <= 100 && <span className="day-now" style={{left: clockNow + '%'}}/>}
    </div>
    <div className="day-next">
      {waiting.length > 0 ? <p><span>Waiting</span> {waiting.slice(0, 2).map(({visit}, i) => <span key={visit.id}>{i > 0 && ', '}<button className="linkish" onClick={() => open(visit.patient.id)}>{visit.patient.name}</button></span>)}
        {waiting.length > 2 && ' and ' + (waiting.length - 2) + ' more'}</p>
        : next ? <p><span>{live ? 'Next' : 'First'} {slotTime(next.slot.starts)}</span> <button className="linkish" onClick={() => open(next.visit.patient.id)}>{next.visit.patient.name}</button></p>
        : <p className="muted">{free.length ? some(free.length, 'free time') + (live ? ' left' : '') : visits.length ? 'Finished for today' : 'No patients'}</p>}
    </div>
  </li>
}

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
