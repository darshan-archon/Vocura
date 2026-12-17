import {useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {dayName, shiftDay, slotDay, slotFull, slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {Empty, Panel, Person} from './parts'
import type {Desk} from './Console'

type DoctorDay = {id: number, name: string, room: string, qualification: string, languages: string[], clinic: string | null,
  slots: number, booked: number, waiting: number, seen: number, missed: number, by_voice: number, new_visits: number, blocked: number,
  free_left: number, week_slots: number, week_booked: number, weekFill: number | null, next_free: string | null,
  first_slot: string | null, last_slot: string | null}
type Department = {code: string, name: string, location: string, doctors: DoctorDay[], waiting: number, weekFill: number | null,
  booked: number, seen: number, waiting_room: number, missed: number, free_left: number, by_voice: number, slots: number, nextFree: string | null}
type Summary = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null}
type Suggestion = {tone: 'act' | 'info', text: string, why: string, go: string}
type Waiting = {id: number, status: 'waiting' | 'moved' | 'ended' | 'expired', wanted: string, period: string, backup: string,
  movedTo: string | null, department: string, doctor: string, call: string, patient: {id: number, name: string, mrn: string} | null}
type Overview = {day: string, now: string, departments: Department[], summary: Summary | null, suggestions: Suggestion[], waitingList: Waiting[]}
type Note = {tone: 'new' | 'plain' | 'lab' | 'watch' | 'vocura', text: string}
type Visit = {starts: string, appointment: number, reference: string, status: string, visit_type: string, source: string,
  patient: {id: number, name: string, mrn: string, language?: string}, age: number, sex: string | null, notes: Note[],
  calls: {call: string, at: string}[]}
type Brief = {day: string, doctor: {id: number, name: string, room: string, qualification: string, department: string, location: string},
  patients: Visit[], counts: {total: number, new: number, followUp: number, hindi: number, labs: number, missedBefore: number, owed: number}}

const VISIT_TYPE: Record<string, string> = {new: 'New consultation', 'follow-up': 'Follow-up', referral: 'Referral'}
const STATUS: Record<string, [string, string]> = {booked: ['Expected', ''], arrived: ['In the waiting room', 'wait'],
  completed: ['Seen', 'live'], 'no-show': ['Did not come', 'alert']}
const NOTE_ICON: Record<Note['tone'], IconName> = {new: 'plus', plain: 'info', lab: 'file', watch: 'flag', vocura: 'phone'}
const GO: Record<string, string> = {appointments: 'Open the book', calls: 'Open calls', departments: 'See the list'}
const SEX: Record<string, string> = {F: 'F', M: 'M', O: 'Other'}

// How busy each department is, what is worth acting on, and each doctor's patients with what helps before the visit.
export default function Departments({desk, query}: {desk: Desk, query: URLSearchParams}) {
  const [day, setDay] = useState(() => query.get('day') || todayIST())
  const [doctor, setDoctor] = useState<number | null>(() => Number(query.get('doctor')) || null)
  const today = day === todayIST()
  const overview = usePoll<Overview>(desk.link?.connected ? '/api/staff/desk/departments?day=' + day : null, today ? 20000 : 0)
  const data = overview.data
  const busiest = data?.departments.flatMap(d => d.doctors).reduce<DoctorDay | null>((a, b) => !a || b.booked > a.booked ? b : a, null)
  const chosen = doctor ?? busiest?.id ?? null

  if (desk.link && !desk.link.connected) return <div className="view"><header className="view-head"><div><h1>Departments</h1></div></header>
    <Empty icon="hospital" title="No hospital system is connected">Departments and doctors come from the hospital's own records.</Empty></div>

  return <div className="view depts-view">
    <header className="view-head"><div><h1>Departments</h1>
      <p className="lede">How busy each department is, what is worth doing about it, and every doctor's patients for the day.</p></div></header>
    <div className="toolbar">
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => setDay(d => shiftDay(d, -1))}><Icon name="left"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        <button className="icon-btn" aria-label="Next day" onClick={() => setDay(d => shiftDay(d, 1))}><Icon name="right"/></button>
        {!today && <button className="btn sm quiet" onClick={() => setDay(todayIST())}>Today</button>}
      </div>
    </div>
    {overview.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{overview.error}</p>
      : !data ? <p className="muted" role="status">Reading the hospital's departments…</p>
      : <>
        {data.summary && data.summary.calls > 0 && <SummaryLine summary={data.summary} departments={data.departments}/>}
        {data.suggestions.length > 0 && <Panel title="Worth doing" className="suggest" count={data.suggestions.length}>
          <ul className="suggest-list">{data.suggestions.map(item => <li key={item.text} className={'is-' + item.tone}>
            <Icon name={item.tone === 'act' ? 'flag' : 'info'}/>
            <div><b>{item.text}</b><p>{item.why}</p></div>
            <button className="btn sm quiet" onClick={() => desk.go(item.go)}>{GO[item.go] ?? 'Open'}</button>
          </li>)}</ul>
        </Panel>}
        <div className="depts-split">
          <div className="depts-col">
            {data.departments.map(dept => <DepartmentCard key={dept.code} dept={dept} chosen={chosen} today={today} onPick={setDoctor}/>)}
            <WaitingList rows={data.waitingList} desk={desk} refresh={overview.refresh}/>
          </div>
          <div className="depts-side">{chosen != null && <DoctorBrief doctor={chosen} day={day} desk={desk} live={today}/>}</div>
        </div>
      </>}
  </div>
}

// Today's calls in one sentence, then the numbers behind it.
function SummaryLine({summary: s, departments}: {summary: Summary, departments: Department[]}) {
  const booked = departments.reduce((n, d) => n + d.booked, 0)
  const byVoice = departments.reduce((n, d) => n + d.by_voice, 0)
  const seconds = s.answerMs != null ? (s.answerMs / 1000).toFixed(1) : null
  const n = (count: number, one: string, many: string) => <><b className={'num' + (one.includes('urgent') ? ' urgent-text' : '')}>{count}</b> {count === 1 ? one : many}</>
  return <p className="day-story">
    Vocura took {n(s.calls, 'call', 'calls')} today and handled <b className="num">{s.byVocura}</b> without staff.
    {s.booked > 0 && <> {n(s.booked, 'ended in a booking, a move or a cancellation', 'ended in a booking, a move or a cancellation')}.</>}
    {s.answered > 0 && <> {n(s.answered, 'was a question answered from the hospital guide', 'were questions answered from the hospital guide')}.</>}
    {s.toStaff > 0 && <> {n(s.toStaff, 'went to staff', 'went to staff')}{s.urgent > 0 && <>, {n(s.urgent, 'of them urgent', 'of them urgent')}</>}.</>}
    {s.hindi > 0 && <> {n(s.hindi, 'was in Hindi', 'were in Hindi')}.</>}
    {seconds && <> Vocura answered in about <b className="num">{seconds}</b> s.</>}
    {' '}{byVoice > 0 ? <>Vocura booked <b className="num">{byVoice}</b> of the <b className="num">{booked}</b> appointments on today's book.</>
      : <>Today's book has <b className="num">{booked}</b> appointments.</>}
  </p>
}

function Fill({value, label}: {value: number | null, label: string}) {
  if (value == null) return null
  return <span className={'fill' + (value >= 85 ? ' hot' : value >= 60 ? ' warm' : '')} title={label}>
    <span className="fill-bar" aria-hidden="true"><i style={{width: Math.min(100, value) + '%'}}/></span>
    <span><b className="num">{value}%</b> {label}</span></span>
}

function DepartmentCard({dept, chosen, today, onPick}: {dept: Department, chosen: number | null, today: boolean, onPick: (id: number) => void}) {
  return <section className="dept" aria-labelledby={'dept-' + dept.code}>
    <header className="dept-head">
      <div><h3 id={'dept-' + dept.code}>{dept.name}</h3><p>{dept.location}</p></div>
      <div className="dept-meta">
        <Fill value={dept.weekFill} label="booked, next 7 days"/>
        {dept.waiting > 0 && <span className="tag wait"><Icon name="clock"/>{dept.waiting} waiting for a day</span>}
      </div>
    </header>
    <ul className="doc-list">{dept.doctors.map(d => <li key={d.id}>
      <button className={'doc' + (chosen === d.id ? ' on' : '')} aria-pressed={chosen === d.id} onClick={() => onPick(d.id)}>
        <span className="doc-name"><b>{d.name}</b><small>Room {d.room} · {d.qualification}</small></span>
        <span className="doc-day">{d.slots === 0 ? <span className="muted">No clinic</span> : <>
          <span><b className="num">{d.booked}</b> booked</span>
          {(d.seen > 0 || today) && <span><b className="num">{d.seen}</b> seen</span>}
          {d.waiting > 0 && <span className="wait-text"><b className="num">{d.waiting}</b> waiting</span>}
          {today && <span><b className="num">{d.free_left}</b> free left</span>}
          {d.by_voice > 0 && <span className="by-ai"><b className="num">{d.by_voice}</b> by Vocura</span>}
        </>}</span>
        <span className="doc-next">{d.next_free ? <>Next free <b>{slotFull(d.next_free)}</b></> : 'No free time in 3 weeks'}</span>
        <Icon name="right"/>
      </button></li>)}</ul>
  </section>
}

function WaitingList({rows, desk, refresh}: {rows: Waiting[], desk: Desk, refresh: () => void}) {
  const [problem, setProblem] = useState<string | null>(null)
  const waiting = rows.filter(r => r.status === 'waiting')
  const takeOff = async (r: Waiting) => {
    if (!confirm(`Take ${r.patient?.name ?? 'this caller'} off the waiting list for ${slotDay(r.wanted + 'T00:00')}? Their backup appointment stays.`)) return
    const response = await fetch(`/api/staff/desk/waiting/${r.id}/end`, {method: 'POST'})
    setProblem(response.ok ? null : ((await response.json().catch(() => null))?.detail ?? 'That did not work. Try again.'))
    refresh()
  }
  const done = rows.filter(r => r.status === 'moved')
  return <Panel title="Waiting for a day" count={waiting.length} className="waitlist">
    <p className="panel-note">When the day a caller wants is full, Vocura books the next free time as a backup and keeps them here. A cancellation on their day moves them there on its own, and the hospital texts them.</p>
    {problem && <p className="notice warn" role="alert"><Icon name="alert"/>{problem}</p>}
    {!rows.length ? <p className="muted">Nobody is waiting.</p> : <ul className="wait-list">
      {[...waiting, ...done].map(r => <li key={r.id} className={'is-' + r.status}>
        <span className="wait-day"><b>{slotDay(r.wanted + 'T00:00')}</b><small>{r.period === 'any' ? 'any time' : r.period}</small></span>
        <span>{r.patient ? <Person who={r.patient}/> : <span className="muted">Caller not identified</span>}
          <small>{r.department} · {r.doctor} · {r.status === 'moved' ? 'moved to ' + slotFull(r.movedTo!) : 'backup ' + slotFull(r.backup)}</small></span>
        <span className={'tag ' + (r.status === 'moved' ? 'live' : 'wait')}>{r.status === 'moved' ? 'Moved and texted' : 'Waiting'}</span>
        <span className="wait-act">
          <button className="btn sm quiet" onClick={() => desk.go('calls', 'call=' + r.call)}>Read the call</button>
          {r.status === 'waiting' && <button className="btn sm quiet" onClick={() => takeOff(r)}>Take off the list</button>}
        </span>
      </li>)}</ul>}
  </Panel>
}

function DoctorBrief({doctor, day, desk, live}: {doctor: number, day: string, desk: Desk, live: boolean}) {
  const brief = usePoll<Brief>(`/api/staff/desk/doctors/${doctor}/day?day=${day}`, live ? 20000 : 0)
  const b = brief.data
  if (brief.error) return <p className="notice warn" role="alert"><Icon name="alert"/>{brief.error}</p>
  if (!b) return <p className="muted" role="status">Reading the doctor's list…</p>
  const c = b.counts
  const now = new Date().toLocaleString('sv-SE', {timeZone: 'Asia/Kolkata'}).replace(' ', 'T')
  return <section className="panel brief" aria-labelledby="brief-title">
    <header className="panel-head">
      <div><h2 id="brief-title">{b.doctor.name}'s patients</h2>
        <p className="brief-sub">{b.doctor.department} · Room {b.doctor.room} · {dayName(day)}</p></div>
      <button className="btn sm quiet" onClick={() => window.print()}><Icon name="file"/>Print the list</button>
    </header>
    {c.total > 0 && <p className="daysum brief-counts">
      <span><b className="num">{c.total}</b> patients</span>
      {c.new > 0 && <span><b className="num">{c.new}</b> new to the hospital</span>}
      {c.followUp > 0 && <span><b className="num">{c.followUp}</b> follow-ups</span>}
      {c.labs > 0 && <span><b className="num">{c.labs}</b> with lab work from the last visit</span>}
      {c.missedBefore > 0 && <span className="warn-text"><b className="num">{c.missedBefore}</b> missed visits before</span>}
      {c.hindi > 0 && <span><b className="num">{c.hindi}</b> prefer Hindi</span>}
    </p>}
    {!b.patients.length ? <Empty icon="cal" title="No patients booked">Nobody is booked with {b.doctor.name} on this day.</Empty>
      : <ol className="brief-list">{b.patients.map(v => {
        const late = v.status === 'booked' && live && v.starts < now
        const [state, tone] = late ? ['Not checked in yet', 'wait'] : STATUS[v.status] ?? [v.status, '']
        return <li key={v.appointment} className={'is-' + v.status}>
          <span className="brief-time num">{slotTime(v.starts)}</span>
          <div className="brief-who">
            <div className="brief-line"><Person who={v.patient}/><span className="muted">{v.age}{v.sex ? ' · ' + SEX[v.sex] : ''}</span>
              <span className="tag">{VISIT_TYPE[v.visit_type] ?? v.visit_type}</span>{(v.status !== 'booked' || late) && <span className={'tag ' + tone}>{state}</span>}</div>
            {v.notes.length > 0 && <ul className="brief-notes">{v.notes.map(n => <li key={n.text} className={'n-' + n.tone}><Icon name={NOTE_ICON[n.tone]}/>{n.text}</li>)}</ul>}
          </div>
          <div className="brief-act">
            <button className="btn sm quiet" onClick={() => desk.go('patients', 'id=' + v.patient.id)}>Record</button>
            {v.calls[0] && <button className="btn sm quiet" onClick={() => desk.go('calls', 'call=' + v.calls[0].call)}>Last call</button>}
          </div>
        </li>
      })}</ol>}
    <p className="fine brief-fine">Front-office facts only: no diagnoses or clinical notes are shown here.</p>
  </section>
}
