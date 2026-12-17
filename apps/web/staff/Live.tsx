import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, upcoming, VISIT_STATE, type DayBook, type FrontDesk} from './hospital'
import {Activity, CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import {Handoffs, waitingOn} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}

// The home page: what needs a person now, who is on the line, and what is happening at the hospital.
export default function Live({desk}: {desk: Desk}) {
  const {handoffs, calls} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + tomorrow() : null, 60000)
  const front = usePoll<FrontDesk[]>(connected ? '/api/staff/desk/activity' : null, 4000)
  const history = usePoll<{today?: {calls: number, byVocura: number}}>('/api/staff/calls', 30000).data?.today
  const day = counts(today.data)
  const people = waitingOn(handoffs).length
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})

  return <div className="view">
    <header className="view-head"><div><h1>Live</h1><p className="lede">{date}</p></div></header>

    <dl className="pulse" aria-label="Right now">
      <div className={calls?.length ? 'on' : ''}><dt><Icon name="wave"/>On the line</dt><dd className="num">{calls?.length ?? '–'}</dd></div>
      <div className={people ? 'wait' : ''}><dt><Icon name="person"/>Need a person</dt><dd className="num">{people}</dd></div>
      <div><dt><Icon name="phone"/>Calls today</dt>
        <dd><a className="num" href="#calls">{history?.calls ?? '–'}</a>{history && history.calls > 0 && <small><span className="num">{history.byVocura}</span> handled by Vocura alone</small>}</dd></div>
      {connected && <div className="hospital"><dt><Icon name="hospital"/>Appointments today</dt>
        <dd><span className="num">{today.data ? day.booked : '–'}</span>{today.data && <small><span className="num">{day.byVocura}</span> booked by Vocura</small>}</dd></div>}
      {connected && <div className="hospital"><dt><Icon name="check"/>Checked in or seen</dt>
        <dd><span className="num">{today.data ? day.arrived + day.seen : '–'}</span>{today.data && day.missed > 0 && <small><span className="num">{day.missed}</span> missed</small>}</dd></div>}
    </dl>

    <div className="split">
      <div className="col">
        <Panel title="On the line" count={calls?.length || null} aside={<span className="muted">Listen, join or take over any call</span>}>
          <CallList controls/>
        </Panel>
        <Panel title="Needs a person" count={people || null}><Handoffs phones={desk.phones}/></Panel>
      </div>
      <div className="col">
        <Panel title="Next at the hospital" aside={<a className="btn quiet sm" href="#appointments">Day book<Icon name="right"/></a>}>
          {connected ? <NextVisits today={today.data} tomorrow={next.data} error={today.error}/> : <LocalNext/>}
        </Panel>
        <Panel title="What is happening" aside={<span className="who-key"><i className="by-ai"/>Vocura<i className="by-staff"/>Staff{connected && <><i className="by-hospital"/>Hospital staff</>}</span>}>
          <Activity limit={10} front={front.data}/>
        </Panel>
      </div>
    </div>
  </div>
}

function NextVisits({today, tomorrow, error}: {today: DayBook | null, tomorrow: DayBook | null, error: string}) {
  if (error) return <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>
  if (!today) return <p className="muted" role="status">Reading the hospital's day book…</p>
  const rows = upcoming(today, 6)
  const later = rows.length ? [] : upcoming(tomorrow, 6)
  const list = rows.length ? rows : later
  if (!list.length) return <Empty icon="cal" title="No more visits today">New bookings from calls and from hospital staff appear here.</Empty>
  return <>
    {!rows.length && <p className="agenda-day">Tomorrow</p>}
    <ol className="agenda">{list.map(({slot, doctor, visit}) => <li key={visit.id}>
      <time className="num">{slotTime(slot.starts)}</time>
      <div><Person who={visit.patient}/><span>{doctor.name}, {doctor.department}</span></div>
      <span className="agenda-tags">{visit.source === 'voice reception' && <span className="tag ai noDot">Vocura</span>}
        <span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span></span>
    </li>)}</ol>
  </>
}

// Before a hospital system is connected, Vocura keeps its own bookings.
function LocalNext() {
  const {bookings} = useLive()
  const today = todayIST()
  const rows = bookings.filter(row => row.starts && !row.cancelled && slotDate(row.starts) >= today).sort((a, b) => a.starts!.localeCompare(b.starts!)).slice(0, 8)
  if (!rows.length) return <Empty icon="cal" title="Nothing booked yet">Bookings made on calls show up here the moment they are confirmed.</Empty>
  return <ol className="agenda">{rows.map((row, i) => <li key={row.reference}>
    {slotDate(row.starts!) !== (i ? slotDate(rows[i - 1].starts!) : today) && <p className="agenda-day">{slotDay(row.starts!)}</p>}
    <time className="num">{slotTime(row.starts!)}</time>
    <div><Person who={row.name ? {name: row.name, mrn: row.patient ? String(row.patient) : undefined} : undefined} fallback="Name not given"/><span>{row.clinic ?? 'Clinic'}{row.visitType ? ', ' + row.visitType.toLowerCase() : ''}</span></div>
    <span className={'tag ' + (row.visitStatus ? VISIT_TONE[row.visitStatus] ?? '' : '')}>{row.visitStatus ?? 'Booked'}</span>
  </li>)}</ol>
}
