import {Icon} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, upcoming, VISIT_STATE, type DayBook} from './hospital'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import {Handoffs, waitingOn} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}

// The home page, read at a glance: does anyone need me, who is on a call, and how the day is going.
export default function Live({desk}: {desk: Desk}) {
  const {handoffs, calls} = useLive()
  const connected = Boolean(desk.link?.connected)
  const today = usePoll<DayBook>(connected ? '/api/staff/desk/day' : null, 20000)
  const next = usePoll<DayBook>(connected ? '/api/staff/desk/day?day=' + tomorrow() : null, 60000)
  const line = usePoll<{waiting: number, longestSeconds: number}>('/api/staff/line', 5000)
  const inLine = line.data?.waiting ?? 0
  const day = counts(today.data)
  const people = waitingOn(handoffs).length
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})
  const toCome = Math.max(0, day.booked - day.arrived - day.seen - day.missed)

  return <div className="view live-view">
    <header className="view-head"><div><h1>Live</h1><p className="lede">{date}</p></div></header>

    <dl className="glance" aria-label="Right now">
      <div className={'glance-item' + (people ? ' wait' : ' idle')}>
        <dt><Icon name="person"/>Waiting for you</dt><dd className="num">{people}</dd>
        <small>{people ? 'Callers asking for a person' : 'Nobody is waiting'}</small></div>
      <div className={'glance-item' + (calls?.length ? ' on' : inLine ? '' : ' idle')}>
        <dt><Icon name="wave"/>On calls now</dt><dd className="num">{calls?.length ?? '–'}</dd>
        <small>{inLine ? <span className="warn-text">{inLine} waiting for a free line, longest {Math.max(1, Math.round((line.data?.longestSeconds ?? 0) / 60))} min</span>
          : calls?.length ? 'Listen or take over below' : 'No one on the line'}</small></div>
      {connected && <div className="glance-item">
        <dt><Icon name="people"/>Patients today</dt><dd className="num">{today.data ? day.booked : '–'}</dd>
        {today.data && <small className="glance-parts">
          <span><b className="num">{day.seen}</b> seen</span>
          <span><b className="num">{day.arrived}</b> waiting</span>
          <span><b className="num">{toCome}</b> to come</span>
          {day.missed > 0 && <span className="warn-text"><b className="num">{day.missed}</b> missed</span>}</small>}</div>}
    </dl>

    <div className="split live-split">
      <div className="col">
        <Panel title="Needs you" count={people || null}><Handoffs phones={desk.phones}/></Panel>
        <Panel title="On calls now" count={calls?.length || null}><CallList controls/></Panel>
      </div>
      <div className="col">
        <Panel title="Next patients" aside={<a className="btn quiet sm" href="#appointments">All appointments<Icon name="right"/></a>}>
          {connected ? <NextVisits today={today.data} tomorrow={next.data} error={today.error}/> : <LocalNext/>}
        </Panel>
      </div>
    </div>
  </div>
}

function NextVisits({today, tomorrow, error}: {today: DayBook | null, tomorrow: DayBook | null, error: string}) {
  if (error) return <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>
  if (!today) return <p className="muted" role="status">Loading…</p>
  const rows = upcoming(today, 8)
  const later = rows.length ? [] : upcoming(tomorrow, 8)
  const list = rows.length ? rows : later
  if (!list.length) return <Empty icon="cal" title="No more patients today"/>
  return <>
    {!rows.length && <p className="agenda-day">Tomorrow</p>}
    <ol className="agenda">{list.map(({slot, doctor, visit}) => <li key={visit.id}>
      <time className="num">{slotTime(slot.starts)}</time>
      <div><Person who={visit.patient}/><span>{doctor.name} · {doctor.department}</span></div>
      {visit.status !== 'booked' && <span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label ?? visit.status}</span>}
    </li>)}</ol>
  </>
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
