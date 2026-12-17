import {useEffect, useRef, useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {slotDate, slotDay, slotTime, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {counts, deptClass, upcoming, VISIT_STATE, type DayBook, type Doctor} from './hospital'
import {CallList, Empty, Panel, Person, VISIT_TONE} from './parts'
import {Handoffs, waitingOn} from './views'
import type {Desk} from './Console'

const tomorrow = () => {
  const [y, m, d] = todayIST().split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10)
}

// A number that counts to its new value instead of jumping, so a change is noticed. Reduced motion: it just changes.
function Count({value}: {value: number}) {
  const [shown, setShown] = useState(value)
  const from = useRef(value)
  useEffect(() => {
    const start = from.current
    from.current = value
    if (start === value || matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(value); return }
    const began = performance.now()
    let frame = 0
    const step = (t: number) => {
      const k = Math.min(1, (t - began) / 600)
      setShown(Math.round(start + (value - start) * (1 - Math.pow(1 - k, 3))))
      if (k < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <>{shown}</>
}

function Stat({icon, tone, label, value, note, state}: {icon: IconName, tone: string, label: string, value: number | null,
  note: React.ReactNode, state?: 'alert' | 'quiet'}) {
  return <div className={'stat ' + tone + (state ? ' is-' + state : '')}>
    <dt><span className="stat-tile" aria-hidden="true"><Icon name={icon}/></span>{label}</dt>
    <dd className="num">{value == null ? '–' : <Count value={value}/>}</dd>
    <small>{note}</small>
  </div>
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
  const hour = Number(new Date().toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', hour12: false}))
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const date = new Date().toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'})
  const toCome = Math.max(0, day.booked - day.arrived - day.seen - day.missed)

  return <div className="view live-view">
    <header className="view-head"><div><h1>Live</h1><p className="lede">{greeting}. {date}.</p></div></header>

    <dl className="stats" aria-label="Right now">
      <Stat icon="person" tone="s-wait" label="Waiting for you" value={people} state={people ? 'alert' : 'quiet'}
        note={people ? 'Callers asking for a person' : 'Nobody is waiting'}/>
      <Stat icon="wave" tone="s-calls" label="On calls now" value={calls?.length ?? null} state={calls?.length || inLine ? undefined : 'quiet'}
        note={inLine ? <span className="warn-text">{inLine} waiting for a free line, longest {Math.max(1, Math.round((line.data?.longestSeconds ?? 0) / 60))} min</span>
          : calls?.length ? 'Listen or take over below' : 'No one on the line'}/>
      {connected && <Stat icon="people" tone="s-day" label="Patients today" value={today.data ? day.booked : null}
        note={today.data ? <DaySplit seen={day.seen} waiting={day.arrived} toCome={toCome} missed={day.missed}/> : 'Loading the day…'}/>}
      {connected && <Stat icon="phone" tone="s-voice" label="Booked on calls" value={today.data ? day.byVocura : null}
        note={today.data && day.booked ? Math.round(100 * day.byVocura / day.booked) + '% of today’s appointments' : 'Appointments made by phone'}/>}
    </dl>

    {connected && today.data && <OpdDay book={today.data} go={desk.go}/>}

    <div className="split live-split">
      <div className="col">
        <Panel title="Needs you" icon="person" tone="t-depts" count={people || null}><Handoffs phones={desk.phones}/></Panel>
        <Panel title="On calls now" icon="wave" tone="t-calls" count={calls?.length || null}><CallList controls/></Panel>
      </div>
      <div className="col">
        <Panel title="Next patients" icon="cal" tone="t-appts" aside={<a className="btn quiet sm" href="#appointments">All appointments<Icon name="right"/></a>}>
          {connected ? <NextVisits today={today.data} tomorrow={next.data} error={today.error}/> : <LocalNext/>}
        </Panel>
      </div>
    </div>
  </div>
}

// Seen, in the waiting room, still to come and missed, as one bar with the words under it.
function DaySplit({seen, waiting, toCome, missed}: {seen: number, waiting: number, toCome: number, missed: number}) {
  const total = Math.max(1, seen + waiting + toCome + missed)
  const parts: [string, number, string][] = [['seen', seen, 'Seen'], ['waiting', waiting, 'Waiting'], ['come', toCome, 'To come'], ['missed', missed, 'Missed']]
  return <span className="split-bar">
    <span className="split-track" aria-hidden="true">{parts.map(([k, n]) => n ? <i key={k} className={'p-' + k} style={{flexGrow: n / total}}/> : null)}</span>
    <span className="split-key">{parts.filter(([k, n]) => n || k !== 'missed').map(([k, n, label]) => <span key={k}><i className={'p-' + k}/><b className="num">{n}</b> {label.toLowerCase()}</span>)}</span>
  </span>
}

// The OPD day: one lane per doctor, every appointment where it falls in the day, in its department's line colour.
// Solid is seen, half-filled is in the waiting room, outlined is still to come, dashed is missed.
const minutes = (iso: string) => Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16))
function OpdDay({book, go}: {book: DayBook, go: (view: string, query?: string) => void}) {
  const doctors = book.doctors.filter(d => d.slots.length)
  if (!doctors.length) return null
  const all = doctors.flatMap(d => d.slots.map(s => minutes(s.starts)))
  const start = Math.floor(Math.min(...all) / 60) * 60, end = Math.ceil((Math.max(...all) + 15) / 60) * 60
  const at = (m: number) => ((m - start) / (end - start)) * 100
  const now = minutes(book.now)
  const hours = Array.from({length: (end - start) / 60 + 1}, (_, i) => start + i * 60)
  const label = (m: number) => { const h = Math.floor(m / 60); return (h % 12 || 12) + (h < 12 ? ' am' : ' pm') }
  return <section className="panel opd" aria-labelledby="opd-title">
    <header className="panel-head">
      <h2 id="opd-title"><span className="panel-tile t-appts" aria-hidden="true"><Icon name="cal"/></span>The OPD day</h2>
      <ul className="opd-key" aria-label="Key">
        <li><i className="k-seen"/>Seen</li><li><i className="k-arrived"/>In waiting room</li><li><i className="k-booked"/>To come</li><li><i className="k-missed"/>Missed</li><li><i className="k-open"/>Free</li>
      </ul>
    </header>
    <div className="opd-grid">
      <div className="opd-hours" aria-hidden="true">{hours.map(h => <span key={h} style={{left: at(h) + '%'}}>{label(h)}</span>)}</div>
      {doctors.map(doc => <Lane key={doc.id} doc={doc} at={at} go={go}/>)}
      {now > start && now < end && <div className="opd-now" style={{left: `calc(var(--lane-label) + (100% - var(--lane-label) - 8px) * ${at(now) / 100})`}} aria-hidden="true"><span>Now</span></div>}
    </div>
  </section>
}

function Lane({doc, at, go}: {doc: Doctor, at: (m: number) => number, go: (view: string, query?: string) => void}) {
  const tone = deptClass(doc.department_code)
  const booked = doc.slots.filter(s => s.appointment).length
  return <div className={'opd-lane ' + tone}>
    <button className="opd-who" onClick={() => go('departments', 'doctor=' + doc.id)} title={'Open ' + doc.name + "'s day"}>
      <i aria-hidden="true"/><span><b>{doc.name}</b><small>{doc.department}, {booked} booked</small></span></button>
    <div className="opd-track">
      {doc.slots.map(slot => {
        const v = slot.appointment
        const kind = v ? (v.status === 'completed' ? 'seen' : v.status === 'arrived' ? 'arrived' : v.status === 'no-show' ? 'missed' : 'booked') : slot.status === 'blocked' ? 'blocked' : 'open'
        const words = slotTime(slot.starts) + ', ' + (v ? v.patient.name + ', ' + (VISIT_STATE[v.status]?.label ?? v.status) : slot.status === 'blocked' ? 'blocked' : 'free')
        return <span key={slot.id} className={'opd-slot k-' + kind} style={{left: at(minutes(slot.starts)) + '%'}} title={words}><span className="sr">{words}</span></span>
      })}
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
    <ol className="agenda">{list.map(({slot, doctor, visit}) => <li key={visit.id} className={deptClass(doctor.department_code)}>
      <time className="num">{slotTime(slot.starts)}</time>
      <div><Person who={visit.patient}/><span><i className="dept-dot" aria-hidden="true"/>{doctor.name} · {doctor.department}</span></div>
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
