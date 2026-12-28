import {useEffect, useRef, useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {clock, slotDate, slotDay, slotFull, slotTime, todayIST, wallTime} from '../lib/time'
import {usePoll} from './poll'
import {SMS_KIND, VISIT_STATE, type Card, type DayBook, type Sms} from './hospital'
import {DeskTabs, Empty, Panel, Person} from './parts'
import {Registry, Verify} from './desk'
import {TONE, type CallItem} from './Calls'
import {MarkSeen} from './Followups'
import {Care, type Again} from './Care'
import type {Desk} from './Console'

type Booked = {appointment: {id: number, reference: string, status: string, visit_type: string, source: string, starts: string, doctor: string,
  department: string, room: string, token: number | null}, bill: {status: string, amount?: number} | null, lab: {test?: string, status: string}[]}
type Due = {id: number, kind: string, dueAt: string, visitAt: string}
type Record = Card & {registered_via?: string, appointments: Booked[], messages: Sms[], calls: CallItem[], due: Due[], care?: Again[], onWhatsapp?: boolean}

const SEX: {[k: string]: string} = {M: 'Male', F: 'Female', O: 'Other'}
const FOLLOW: {[k: string]: string} = {reminder: 'Reminder', 'after-visit': 'After-visit message', 'missed-visit': 'Missed-visit message'}

export default function Patients({desk, query}: {desk: Desk, query: URLSearchParams}) {
  const [tab, setTab] = useState<'codes' | 'duplicates'>('codes')
  if (desk.link === null) return <div className="view"><p className="muted" role="status">Checking the hospital connection…</p></div>
  if (!desk.link.connected) return <div className="view">
    <header className="view-head"><div><h1>Patients</h1><p className="lede">Check callers and settle records that might be the same person.</p></div></header>
    <DeskTabs<'codes' | 'duplicates'> label="Patient tools" items={[['codes', 'Caller codes'], ['duplicates', 'Duplicate checks']]}
      selected={tab} onSelect={setTab}/>
    <div id="desk-tab-content" role="tabpanel" aria-labelledby={'tab-' + tab} tabIndex={0}>
      {tab === 'codes' ? <Verify/> : <Registry/>}
    </div>
  </div>
  return <Find desk={desk} opened={Number(query.get('id')) || null} initial={query.get('q') ?? ''}/>
}

function Find({desk, opened, initial}: {desk: Desk, opened: number | null, initial: string}) {
  const [text, setText] = useState(initial)
  useEffect(() => { if (initial) setText(initial) }, [initial])
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<number | null>(opened)
  useEffect(() => { setPicked(opened) }, [opened])
  useEffect(() => { const timer = setTimeout(() => setQ(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const searching = text.trim() !== q
  const found = usePoll<Card[]>(!searching && q.length >= 2 ? '/api/staff/desk/patients?q=' + encodeURIComponent(q) : null)
  // Before a search: the patients who called Vocura today, newest first, with what came of the call.
  const calls = usePoll<{calls: CallItem[]}>(q.length < 2 ? '/api/staff/calls?day=' + todayIST() : null, 15000)
  const called = new Map<number, CallItem>()
  for (const c of calls.data?.calls ?? []) if (c.patient?.id && !called.has(c.patient.id)) called.set(c.patient.id, c)
  const recent = calls.data ? [...called.values()].map(c => ({id: c.patient!.id!, name: c.patient!.name, mrn: c.patient!.mrn ?? '',
    called: c})) : null
  const list: (Card & {called?: CallItem})[] | null = searching ? null : q.length >= 2 ? found.data : recent
  // And everyone due today, the people a desk is most often asked about: in the waiting room first, then by time.
  const day = usePoll<DayBook>(q.length < 2 ? '/api/staff/desk/day' : null, 30000)
  const due = (day.data?.doctors ?? []).flatMap(doctor => doctor.slots.filter(s => s.appointment && s.appointment.status !== 'cancelled').map(s => ({doctor: doctor.name, at: s.starts, visit: s.appointment!})))
    .sort((a, b) => Number(b.visit.status === 'arrived') - Number(a.visit.status === 'arrived') || a.at.localeCompare(b.at))
  const change = (value: string) => {
    setText(value)
    if (picked !== null || initial) {
      setPicked(null)
      desk.go('patients')
    }
  }
  const pick = (id: number) => { setPicked(id); desk.go('patients', 'id=' + id) }
  // Beside a list on a wide screen, show one person rather than an empty half. Chosen once, so a new call never swaps
  // the record someone is reading.
  const [first, setFirst] = useState<number | null>(null)
  const [wide] = useState(() => matchMedia('(min-width: 1101px)').matches)
  const candidate = wide ? recent?.[0]?.id ?? (recent && due[0]?.visit.patient.id) ?? null : null
  useEffect(() => { if (candidate) setFirst(old => old ?? candidate) }, [candidate])
  const showing = picked ?? (text.trim() ? null : first)

  return <div className="view">
    <header className="view-head"><div><h1>Patients</h1>
      <p className="lede">Look someone up to see their next visit, what they owe, and every visit, call and message so far.</p></div></header>
    <div className={'people' + (picked ? ' picked' : '')}>
      <section className="panel people-find" aria-label="Find a patient">
        <label className="search big"><Icon name="search"/><span className="sr">Find a patient</span>
          <input type="search" autoFocus placeholder="Name, MRN or last 4 digits" value={text} onChange={e => change(e.target.value)}/></label>
        <p className="people-hint" role="status">{searching ? 'Updating results…' : found.error ? 'Search unavailable' : q.length >= 2 ? (found.data ? found.data.length + ' found' : 'Searching…') : q.length === 1 ? 'Type one more character to search' : recent?.length ? 'Called today' : ''}</p>
        {q.length < 2 && calls.error && <p className="notice warn" role="status">{calls.error}</p>}
        {found.error && q.length >= 2 && <p className="notice warn" role="alert">{found.error}
          <button className="btn sm" onClick={found.refresh}>Retry search</button></p>}
        {list && list.length ? <ul className="people-list">{[...new Map(list.map(p => [p.id, p])).values()].map(p => <li key={p.id}>
          <button className={showing === p.id ? 'on' : ''} aria-current={showing === p.id ? 'true' : undefined} onClick={() => pick(p.id)}>
            <Person who={p}/>{p.age != null && <span className="muted">{p.age} years{p.sex ? ', ' + (SEX[p.sex] ?? p.sex).toLowerCase() : ''}</span>}
            {p.called && <span className="muted">{clock(p.called.at)}, {p.called.outcome.toLowerCase()}</span>}</button></li>)}</ul>
          : list && q.length >= 2 && <Empty icon="search" title="Nobody matches">Try the MRN, or the last four digits of their phone.</Empty>}
        {q.length < 2 && !searching && due.length > 0 && <><p className="people-hint">Visiting today</p>
          <ul className="people-list">{due.filter((d, i) => due.findIndex(o => o.visit.patient.id === d.visit.patient.id) === i).map(({visit}) => <li key={visit.patient.id}>
            <button className={showing === visit.patient.id ? 'on' : ''} aria-current={showing === visit.patient.id ? 'true' : undefined} onClick={() => pick(visit.patient.id)}>
              <Person who={visit.patient}/>{due.filter(d => d.visit.patient.id === visit.patient.id).map(d => <span key={d.visit.id} className="muted">{slotTime(d.at)}, {d.doctor}</span>)}
              {visit.status !== 'booked' && <span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label}</span>}</button></li>)}</ul></>}
      </section>
      {picked && <button className="btn sm people-back" onClick={() => { setPicked(null); desk.go('patients') }}><Icon name="left"/>Back to the list</button>}
      {showing ? <PatientRecord key={showing} id={showing} desk={desk}/> : <section className="panel people-none"><Empty icon="file" title="Choose a patient">Their visits, calls and messages open here.</Empty></section>}
    </div>
  </div>
}

// A patient's full details over any page: opened by clicking a patient anywhere on the desk.
export function PatientDrawer({id, desk, onClose}: {id: number, desk: Desk, onClose: () => void}) {
  const close = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    close.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); if (opener?.isConnected) opener.focus() }
  }, [id])
  return <div className="scrim drawer-scrim" onClick={onClose}>
    <div className="drawer patient-drawer" role="dialog" aria-modal="true" aria-label="Patient details" onClick={e => e.stopPropagation()}>
      <header><h2>Patient details</h2>
        <div className="drawer-acts">
          <button className="btn quiet sm" onClick={() => desk.go('patients', 'id=' + id)}>Open in Patients</button>
          <button ref={close} className="icon-btn" aria-label="Close patient details" onClick={onClose}><Icon name="x"/></button>
        </div></header>
      <div className="drawer-body" tabIndex={0}><PatientRecord id={id} desk={desk}/></div>
    </div>
  </div>
}

function PatientRecord({id, desk}: {id: number, desk: Desk}) {
  const record = usePoll<Record>('/api/staff/desk/patients/' + id, 15000)
  const [seen, setSeen] = useState<number | null>(null)      // the visit just marked: what follows stays on screen
  if (record.error) return <section className="panel"><p className="notice warn" role="alert"><Icon name="alert"/>{record.error}</p></section>
  if (!record.data) return <section className="panel"><p className="muted" role="status">Opening the record…</p></section>
  if (record.data.id !== id) return <p className="notice warn" role="alert">This record could not be verified. Search again.</p>
  const r = record.data
  const coming = r.appointments.filter(a => a.appointment.status === 'booked' || a.appointment.status === 'arrived')
    .sort((a, b) => a.appointment.starts.localeCompare(b.appointment.starts))
  const next = coming[0]?.appointment
  const owed = r.appointments.filter(a => a.bill?.status === 'payment due')
  const owes = owed.reduce((n, a) => n + (a.bill?.amount ?? 0), 0)
  const labs = r.appointments.flatMap(a => a.lab)
  const ready = labs.filter(l => l.status === 'ready for collection'), testing = labs.length - ready.length
  return <div className="record">
    <section className="panel record-head" aria-label="Patient">
      <span className="record-avatar" aria-hidden="true">{r.name.split(/\s+/).map(p => p[0]).slice(0, 2).join('')}</span>
      <div><h2>{r.name}</h2>
        <p className="record-facts"><span className="mrn">MRN <span className="num">{r.mrn}</span></span>
          {r.age != null && <span>{r.age} years</span>}{r.sex && <span>{SEX[r.sex] ?? r.sex}</span>}
          {r.language && <span>Speaks {r.language.startsWith('hi') ? 'Hindi' : 'English'}</span>}
          {r.phone && <span className="num">{r.phone}</span>}</p></div>
      <ul className="record-now">
        <li className={next ? 'n-visit' : ''}><Icon name="cal"/><div><span>{next?.status === 'arrived' ? 'In the waiting room' : 'Next visit'}</span>
          {next ? <><b>{slotFull(next.starts)}</b><small>{next.doctor}, {next.department}, <span className="nb">room {next.room}</span></small></> : <b>None booked</b>}
          {(seen != null || next && (desk.link?.demo || slotDate(next.starts) <= todayIST())) && <MarkSeen key={seen ?? next!.id} visit={seen ?? next!.id} name={r.name} later={Boolean(next && slotDate(next.starts) > todayIST())} done={() => { setSeen(seen ?? next!.id); record.refresh() }}/>}</div></li>
        <li className={owes ? 'n-due' : ''}><Icon name="rupee"/><div><span>To pay</span><b>{owes ? '₹' + owes.toLocaleString('en-IN') : owed.length ? 'Payment due' : 'Nothing due'}</b></div></li>
        <li className={ready.length ? 'n-ready' : ''}><Icon name="file"/><div><span>Lab reports</span>
          <b>{ready.length ? ready.length + ' ready to collect' : testing ? 'Not ready yet' : 'None waiting'}</b></div></li>
      </ul>
    </section>
    <Care visits={r.appointments} care={r.care ?? []} onWhatsapp={r.onWhatsapp} refresh={record.refresh}/>
    <Panel title="History"><Journey r={r} later={coming.slice(1)} desk={desk}/></Panel>
  </div>
}

type Step = {key: string, at: string, icon: IconName, tone: string, title: string, text?: string, tag?: [string, string], call?: CallItem}

// Everything between this person and the hospital, in one line of time: visits, calls with what came of them, messages.
function Journey({r, later, desk}: {r: Record, later: Booked[], desk: Desk}) {
  const [all, setAll] = useState(false)
  const past = r.appointments.filter(a => a.appointment.status !== 'booked' && a.appointment.status !== 'arrived')
  const ahead: Step[] = [
    ...later.map(({appointment: a}) => ({key: 'v' + a.id, at: a.starts, icon: 'cal' as const, tone: 'visit', title: 'Visit with ' + a.doctor, text: a.department + ', room ' + a.room})),
    ...r.due.map(f => ({key: 'd' + f.id, at: wallTime(f.dueAt), icon: 'send' as const, tone: 'message', title: (FOLLOW[f.kind] ?? f.kind) + ' goes out by itself'})),
  ].sort((a, b) => a.at.localeCompare(b.at))
  const done: Step[] = [
    ...past.map(({appointment: a, bill, lab}) => ({key: 'v' + a.id, at: a.starts, icon: 'cal' as const,
      tone: a.status === 'completed' ? 'visit' : 'missed',
      title: (a.status === 'completed' ? 'Seen by ' : a.status === 'no-show' ? 'Missed a visit with ' : 'Cancelled a visit with ') + a.doctor,
      text: [a.department, bill && 'bill ' + (bill.status === 'settled' ? 'paid' : bill.status === 'payment due' ? 'not paid yet' : 'being prepared'),
        ...lab.map(l => (l.test ?? 'report') + (l.status === 'ready for collection' ? ' ready to collect' : ' not ready yet'))].filter(Boolean).join(', ')})),
    ...r.calls.map(c => ({key: 'c' + c.call, at: wallTime(c.at), icon: 'phone' as const, tone: 'call', title: 'Called us',
      text: c.summary ?? (c.asked ? '“' + c.asked + '”' : undefined), tag: [c.outcome, TONE[c.tone] ?? ''] as [string, string], call: c})),
    ...r.messages.map(m => ({key: 'm' + m.id, at: wallTime(m.at), icon: 'send' as const, tone: 'message', title: 'We sent: ' + (SMS_KIND[m.kind] ?? m.kind).toLowerCase(), text: m.body})),
  ].sort((a, b) => b.at.localeCompare(a.at))
  if (!ahead.length && !done.length) return <Empty icon="clock" title="Nothing here yet">Their visits, calls and messages will build up here.</Empty>
  const shown = all ? done : done.slice(0, 10)
  const row = (step: Step) => <li key={step.key} className={'j-' + step.tone}>
    <span className="journey-icon" aria-hidden="true"><Icon name={step.icon}/></span>
    <div><p><b>{step.title}</b>{step.tag && <span className={'tag ' + step.tag[1]}>{step.tag[0]}</span>}</p>
      {step.text && <p className="journey-text">{step.text}</p>}
      {step.call && <button className="linkish" onClick={() => desk.go('calls', 'day=' + slotDate(step.at) + '&call=' + step.call!.call)}>Read the call</button>}</div>
    <time className="num">{slotDay(step.at)}<small>{slotTime(step.at)}</small></time></li>
  return <>
    {ahead.length > 0 && <><h3 className="journey-when">Coming up</h3><ol className="path">{ahead.map(row)}</ol></>}
    {done.length > 0 && <>{ahead.length > 0 && <h3 className="journey-when">So far</h3>}<ol className="path">{shown.map(row)}</ol></>}
    {done.length > shown.length && <button className="btn sm" onClick={() => setAll(true)}>Show all {done.length}</button>}
  </>
}
