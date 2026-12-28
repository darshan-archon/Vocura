import {useEffect, useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {clock, shiftDay, slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {personName} from '../lib/auth'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, type DayBook} from './hospital'
import Rooms, {clinicsLeft} from './Rooms'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import Callbacks, {type CallbackRequest} from './Callbacks'
import {CheckinCards, type Checkin} from './Followups'
import {NumberHint, TONE, type CallItem} from './Calls'
import {EndedReviews, endedRecently, Handoffs, unassigned} from './views'
import type {Desk} from './Console'

const some = (n: number, one: string, many = one + 's') => n + ' ' + (n === 1 ? one : many)
const hello = () => {
  const hour = Number(new Date().toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', hour: '2-digit', hourCycle: 'h23'}))
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

// The home page answers, in order: does anyone need me, who is on the phone, what did callers want, who are the doctors seeing.
export default function Live({desk, checkins, refreshCheckins, urgent, urgentCount}: {desk: Desk, checkins: Checkin[], refreshCheckins: () => void, urgent?: string, urgentCount: number}) {
  const {user, handoffs, calls, callsUnavailable, queueStatus} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + shiftDay(todayIST(), 1) : null, 60000)
  const phone = usePoll<History>('/api/staff/calls?day=' + todayIST(), 15000)
  const line = usePoll<Line>('/api/staff/line', 5000)
  const back = usePoll<CallbackRequest[]>('/api/staff/callbacks', 5000)
  // The queue and the media list arrive independently. A handoff wins even if
  // the media list still says the automated receptionist is talking.
  const active = (handoffs ?? []).filter(item => !item.ended)
  const requests = new Set((handoffs ?? []).map(item => item.call))
  const other = calls?.filter(item => !requests.has(item.call)) ?? null
  const waiting = unassigned(handoffs).length
  const callbacks = back.data?.length ?? 0
  const ended = endedRecently(handoffs).length
  const parts = [waiting && some(waiting, 'caller') + ' waiting for a person', callbacks && some(callbacks, 'patient') + ' to call back',
    checkins.length && some(checkins.length, 'patient') + ' to check on after a visit',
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
    <header className="home-hero">
      <div className="hero-say"><h1>{hello()}, {personName(user.username)}</h1><p className="lede">{sentence}</p>
        {urgent && (urgent === hiddenUrgent || urgentCount > 1) && <button className="btn danger" onClick={showUrgent}><Icon name="alert"/>{some(urgentCount, 'urgent caller')}: show</button>}</div>
      {line.data?.lines ? <Lines line={line.data}/> : null}
    </header>

    <Glance calls={phone.data?.today ?? null} book={today.data}/>

    <div className="live-top">
      <div className="col">
        <Panel title="Needs you" className="needs" aside={active.length > waiting ? <span className="queue-count">{active.length - waiting} already taken</span> : null}>
          <Handoffs phones={desk.phones} record={desk.open}/>
          {checkins.length > 0 && <section className="need-group" aria-label="Patients to check on after a visit"><h3>After a visit</h3>
            <CheckinCards items={checkins} desk={desk} refresh={refreshCheckins}/></section>}
          <Callbacks list={back.data} error={back.error} refresh={back.refresh}/>
          <EndedReviews/>
          {known && !active.length && !callbacks && !checkins.length && !ended && <Empty icon="check" title="All clear">Callers who ask for a person, or for a call back, appear here by themselves.</Empty>}
        </Panel>
      </div>
      <div className="col">
        <Panel title="On the phone now" count={callsUnavailable ? null : other?.length || null}>
          <CallList calls={other} withStaff={active.length}/>
        </Panel>
        <Panel title="Latest calls" aside={<a href="#calls">See all calls</a>}>
          <LatestCalls data={phone.data} error={phone.error} go={desk.go}/>
        </Panel>
      </div>
    </div>

    {connected ? <Doctors today={today.data} tomorrow={next.data} error={today.error} desk={desk}/>
      : <section className="panel" aria-labelledby="board-title"><header className="panel-head"><h2 id="board-title">Next appointments</h2></header><LocalNext/></section>}
  </div>
}

type Line = {lines: number, reserve: number, inUse: number, waiting: number, urgentWaiting: number, longestSeconds: number, mostToday: number}

// How many people the receptionist is talking to at this moment, one mark per phone line. The extra lines are only for emergencies.
function Lines({line}: {line: Line}) {
  const {lines, reserve, inUse, waiting, longestSeconds, mostToday} = line
  const wait = longestSeconds < 60 ? longestSeconds + ' sec' : Math.round(longestSeconds / 60) + ' min'
  return <section className={'lines' + (inUse >= lines ? ' is-full' : '')} aria-label="Phone lines">
    <p className="lines-now"><b className="num">{inUse}</b> of {lines} lines in use</p>
    {lines + reserve <= 16 && <ul className="line-marks" aria-hidden="true">{Array.from({length: lines + reserve}, (_, i) =>
      <li key={i} className={(i < inUse ? 'on' : '') + (i >= lines ? ' keep' : '')}>{i < inUse ? <><i/><i/><i/></> : <Icon name={i >= lines ? 'alert' : 'phone'}/>}</li>)}</ul>}
    <p className="lines-wait" role="status">{waiting ? some(waiting, 'caller') + ' waiting for a line, longest ' + wait : 'Nobody is waiting for a line'}</p>
    <p className="lines-more">{reserve > 0 && some(reserve, 'more line') + ' kept for emergencies. '}Most at once today: {mostToday}</p>
  </section>
}

type Totals = {calls: number, byVocura: number, booked: number, toStaff: number}
type History = {calls: CallItem[], today: Totals | null}

// The day in four numbers; each one opens the page behind it.
function Glance({calls, book}: {calls: Totals | null, book: DayBook | null}) {
  const day = counts(book)
  const items: [string, IconName, string, number | null, string, string][] = [
    ['calls', 'phone', 'blue', calls && calls.calls, calls?.calls === 1 ? 'call today' : 'calls today', calls ? calls.toStaff + ' passed to a person' : ''],
    ['calls', 'cal', 'green', calls && calls.booked, calls?.booked === 1 ? 'visit booked' : 'visits booked', 'by phone, today'],
    ...(book ? [['appointments', 'people', 'plum', day.booked, day.booked === 1 ? 'patient today' : 'patients today', day.seen + ' seen, ' + day.arrived + ' waiting'],
      ['appointments', 'clock', 'amber', day.open, day.open === 1 ? 'free time left' : 'free times left', 'any doctor, today']] as [string, IconName, string, number, string, string][] : []),
  ]
  return <ul className="glance">{items.map(([to, icon, tone, n, label, more]) => <li key={label}><a href={'#' + to} className={'g-' + tone}>
    <span className="glance-icon" aria-hidden="true"><Icon name={icon}/></span>
    <span><b className="num">{n ?? '–'}</b><span>{label}</span>{more && <small>{more}</small>}</span></a></li>)}</ul>
}

// What each caller wanted and what came of it, in one line. The conversation is one click away.
function LatestCalls({data, error, go}: {data: History | null, error: string, go: Desk['go']}) {
  if (error && !data) return <p className="muted">{error}</p>
  if (!data) return <p className="muted" role="status">Loading calls…</p>
  const rows = data.calls.filter(c => !c.live).slice(0, 6)
  if (!rows.length) return <Empty icon="phone" title="No calls yet today">Each call is summed up here when it ends.</Empty>
  return <ul className="latest">{rows.map(c => <li key={c.call}><button onClick={() => go('calls', 'call=' + c.call)}>
    <time className="num">{clock(c.at)}</time>
    <span className="latest-what"><Person who={c.patient} fallback="Caller not identified"/>{!c.patient && <NumberHint number={c.number}/>}<span className="latest-line">{c.summary ?? c.asked}</span></span>
    <span className={'tag ' + (TONE[c.tone] ?? '')}>{c.outcome}</span></button></li>)}</ul>
}

// Who is in which room and who they see next. After the last clinic it opens on tomorrow, and says so.
function Doctors({today, tomorrow, error, desk}: {today: DayBook | null, tomorrow: DayBook | null, error: string, desk: Desk}) {
  const [chosen, setChosen] = useState<'today' | 'tomorrow' | null>(null)
  const over = Boolean(today && !clinicsLeft(today))
  const showing = chosen ?? (over && tomorrow?.doctors.some(d => d.slots.length) ? 'tomorrow' : 'today')
  const book = showing === 'today' ? today : tomorrow
  return <section className="doctors-day" aria-labelledby="board-title">
    <header className="section-head"><div><h2 id="board-title">Doctors {showing}</h2>
      {over && today && <p className="muted">{today.doctors.some(d => d.slots.length) ? 'Today’s clinics have finished.' : 'There were no clinics today.'}</p>}</div>
      <div className="toolbar-right"><div className="seg" role="radiogroup" aria-label="Day">{(['today', 'tomorrow'] as const).map(day => <label key={day}>
        <input type="radio" name="home-day" checked={showing === day} onChange={() => setChosen(day)}/><span>{day === 'today' ? 'Today' : 'Tomorrow'}</span></label>)}</div>
        <a className="btn" href="#appointments">See every appointment</a></div></header>
    {error ? <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>
      : !book ? <p className="muted" role="status">Loading the day…</p>
      : <Rooms book={book} next={3} open={desk.open} go={desk.go}/>}
  </section>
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
