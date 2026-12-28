import React, {useEffect, useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {clock, shiftDay, slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {personName} from '../lib/auth'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, type DayBook} from './hospital'
import Rooms, {clinicsLeft} from './Rooms'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import Callbacks, {takenByOther, type CallbackRequest} from './Callbacks'
import {CheckinCards, pressing, type Checkin} from './Followups'
import {NumberHint, TONE, type CallItem} from './Calls'
import {EndedReviews, endedRecently, Handoffs, isUrgent, unassigned} from './views'
import type {Desk} from './Console'

const some = (n: number, one: string, many = one + 's') => n + ' ' + (n === 1 ? one : many)
const hello = () => {
  const hour = Number(new Date().toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', hour: '2-digit', hourCycle: 'h23'}))
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

// The home page answers, in order: is there an emergency, who is on the phone, what is left to do. Each has its own place,
// so an urgent caller is never above or below a calm one. What needs nobody comes after: finished calls, the day, the doctors.
export default function Live({desk, checkins, checkinsKnown, refreshCheckins, urgent, urgentCount}: {desk: Desk, checkins: Checkin[], checkinsKnown: boolean, refreshCheckins: () => void, urgent?: string, urgentCount: number}) {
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
  const emergencies = active.filter(isUrgent), asking = active.filter(item => !isUrgent(item))
  // What nobody has taken yet, in each place. A colleague's work is shown, but not counted as yours.
  const mine = (item: {owner: string | null}) => !takenByOther(item, user.username)
  const ended = endedRecently(handoffs), rings = back.data ?? []
  const reach = checkins.filter(item => pressing(item) && mine(item)).length + rings.filter(item => item.urgent && mine(item)).length + ended.filter(isUrgent).length
  const todo = checkins.filter(item => !pressing(item) && mine(item)).length + rings.filter(item => !item.urgent && mine(item)).length + ended.filter(item => !isUrgent(item)).length
  const waiting = unassigned(handoffs), waitingUrgent = waiting.filter(isUrgent).length
  const parts = [waitingUrgent && some(waitingUrgent, 'urgent caller') + ' on the line',
    reach && some(reach, waitingUrgent ? 'more urgent caller' : 'urgent caller') + ' to get back to',
    waiting.length > waitingUrgent && some(waiting.length - waitingUrgent, 'caller') + ' waiting for a person',
    todo && some(todo, 'thing') + ' to do'].filter(Boolean) as string[]
  const known = handoffs !== null && back.data !== null && !queueStatus
  const sentence = !known ? 'Checking who needs you…' : parts.length ? parts.join(', ').replace(/, ([^,]*)$/, ' and $1') + '.' : 'Nobody is waiting for you right now.'
  // Say that all is calm only when every list it depends on has been read.
  const sure = known && checkinsKnown && !back.error
  const showsUrgent = emergencies.length > 0 || checkins.some(pressing) || rings.some(item => item.urgent) || (handoffs ?? []).some(item => item.ended && isUrgent(item))
  const showsTodo = checkins.some(item => !pressing(item)) || rings.some(item => !item.urgent) || (handoffs ?? []).some(item => item.ended && !isUrgent(item))
  const onBoard = new Set([...requests, ...rings.map(item => item.call)])
  const unwell = (which: boolean) => {
    const items = checkins.filter(item => pressing(item) === which).sort((a, b) => Number(!mine(a)) - Number(!mine(b)))
    return items.length > 0 && <section className="need-group" aria-label={which ? 'Patients who feel worse after a visit' : 'Patients to check on after a visit'}>
      <h3>{which ? 'Feel worse after a visit' : 'After a visit'}</h3><CheckinCards items={items} desk={desk} refresh={refreshCheckins}/></section>
  }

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

    <div className="board">
      <Lane id="urgent" icon="alert" title="Urgent" more="Possible emergencies. Always first." count={emergencies.length + reach} hot={emergencies.length + reach > 0}>
        <Handoffs urgent phones={desk.phones} record={desk.open}/>
        {unwell(true)}
        <Callbacks urgent list={back.data} refresh={back.refresh}/>
        <EndedReviews urgent/>
        {!showsUrgent && <p className="quiet-line" role="status"><Icon name={sure ? 'check' : 'refresh'}/>{sure ? 'No emergencies right now.' : 'Checking for emergencies…'}</p>}
      </Lane>
      <div className="board-mid">
      <Lane id="phone" icon="phone" title="On the phone now" more="Callers on the line at this moment." count={callsUnavailable ? null : asking.length + (other?.length ?? 0)}>
        {asking.length > 0 && <section className="need-group" aria-label="Asked for a person"><h3>Asked for a person</h3>
          <Handoffs urgent={false} phones={desk.phones} record={desk.open}/></section>}
        <section className="need-group" aria-label="Talking to the receptionist">{asking.length > 0 && Boolean(other?.length) && <h3>Talking to the receptionist</h3>}
          <CallList calls={other} withStaff={active.length}/></section>
      </Lane>
      <Panel title="Finished calls" className="finished" aside={<a href="#calls">See all</a>}>
        <LatestCalls data={phone.data} error={phone.error} go={desk.go} onBoard={onBoard}/>
      </Panel>
      </div>
      <Lane id="todo" icon="text" title="To do" more="Everyone else who needs you." count={todo}>
        {back.error && <p className="notice warn" role="status"><Icon name="refresh"/>{back.error}</p>}
        {unwell(false)}
        <Callbacks urgent={false} list={back.data} refresh={back.refresh}/>
        <EndedReviews urgent={false}/>
        {!showsTodo && !back.error && <p className="quiet-line" role="status"><Icon name={sure ? 'check' : 'refresh'}/>{sure ? 'Nothing left to do.' : 'Checking…'}</p>}
      </Lane>
    </div>

    <section aria-label="Today so far"><Glance calls={phone.data?.today ?? null} book={today.data}/></section>

    {connected ? <Doctors today={today.data} tomorrow={next.data} error={today.error} desk={desk}/>
      : <section className="panel" aria-labelledby="board-title"><header className="panel-head"><h2 id="board-title">Next appointments</h2></header><LocalNext/></section>}
  </div>
}

// One place on the board: what it is for, how many are in it, and the cards.
function Lane({id, icon, title, more, count, hot, children}: {id: string, icon: IconName, title: string, more: string, count: number | null, hot?: boolean, children: React.ReactNode}) {
  return <section className={'panel lane lane-' + id + (hot ? ' hot' : '')} aria-labelledby={'lane-' + id}>
    <header className="lane-head"><span className="lane-icon" aria-hidden="true"><Icon name={icon}/></span>
      <div><h2 id={'lane-' + id}>{title}</h2><p>{more}</p></div>{count != null && <b className={'lane-count num' + (count ? '' : ' none')}>{count}</b>}</header>
    {children}
  </section>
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
// A call still waiting for someone is on the board above, so it is not repeated here.
function LatestCalls({data, error, go, onBoard}: {data: History | null, error: string, go: Desk['go'], onBoard: Set<string | null>}) {
  if (error && !data) return <p className="muted">{error}</p>
  if (!data) return <p className="muted" role="status">Loading calls…</p>
  const rows = data.calls.filter(c => !c.live && !onBoard.has(c.call)).slice(0, 6)
  if (!rows.length) return <Empty icon="phone" title="No finished calls yet today">Each call is summed up here when it ends.</Empty>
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
