import {useEffect, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, slotDate, slotFull, slotTime, stamp, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {SMS_KIND, VISIT_STATE, type Card, type DayBook, type Sms} from './hospital'
import {DeskTabs, Empty, Lang, Panel, Person} from './parts'
import {Registry, Verify} from './desk'
import {TONE, type CallItem} from './Calls'
import type {Desk} from './Console'

type Booked = {appointment: {id: number, reference: string, status: string, visit_type: string, source: string, starts: string, doctor: string,
  department: string, room: string, token: number | null}, bill: {status: string, amount?: number} | null, lab: {test?: string, status: string}[]}
type Due = {id: number, kind: string, dueAt: string, visitAt: string}
type Record = Card & {registered_via?: string, appointments: Booked[], messages: Sms[], calls: CallItem[], due: Due[]}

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

  return <div className="view">
    <header className="view-head"><div><h1>Patients</h1><p className="lede">Find anyone in the hospital’s records.</p></div></header>
    <div className="people">
      <section className="panel people-find" aria-label="Find a patient">
        <label className="search big"><Icon name="search"/><span className="sr">Find a patient</span>
          <input type="search" autoFocus placeholder="Name, MRN or last 4 digits" value={text} onChange={e => change(e.target.value)}/></label>
        <p className="people-hint" role="status">{searching ? 'Updating results…' : found.error ? 'Search unavailable' : q.length >= 2 ? (found.data ? found.data.length + ' found' : 'Searching…') : q.length === 1 ? 'Type one more character to search' : recent?.length ? 'Called today' : ''}</p>
        {q.length < 2 && calls.error && <p className="notice warn" role="status">{calls.error}</p>}
        {found.error && q.length >= 2 && <p className="notice warn" role="alert">{found.error}
          <button className="btn sm" onClick={found.refresh}>Retry search</button></p>}
        {list && list.length ? <ul className="people-list">{[...new Map(list.map(p => [p.id, p])).values()].map(p => <li key={p.id}>
          <button className={picked === p.id ? 'on' : ''} aria-current={picked === p.id ? 'true' : undefined} onClick={() => pick(p.id)}>
            <Person who={p}/>{p.age != null && <span className="muted">{p.age} y{p.sex ? ', ' + (SEX[p.sex] ?? p.sex) : ''}</span>}
            {p.called && <span className="muted">{clock(p.called.at)}, {p.called.outcome.toLowerCase()}</span>}</button></li>)}</ul>
          : list && q.length >= 2 && <Empty icon="search" title="Nobody matches">Try the MRN, or the last four digits of their phone.</Empty>}
        {q.length < 2 && !searching && due.length > 0 && <><p className="people-hint">Visiting today</p>
          <ul className="people-list">{due.map(({doctor, at, visit}) => <li key={visit.id}>
            <button className={picked === visit.patient.id ? 'on' : ''} aria-current={picked === visit.patient.id ? 'true' : undefined} onClick={() => pick(visit.patient.id)}>
              <Person who={visit.patient}/><span className="muted">{slotTime(at)}, {doctor}</span>
              {visit.status !== 'booked' && <span className={'tag ' + (VISIT_STATE[visit.status]?.tone ?? '')}>{VISIT_STATE[visit.status]?.label}</span>}</button></li>)}</ul></>}
      </section>
      {picked ? <PatientRecord id={picked} desk={desk}/> : <section className="panel people-none"><Empty icon="file" title="Choose a patient">Their visits, calls and messages open here.</Empty></section>}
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
  if (record.error) return <section className="panel"><p className="notice warn" role="alert"><Icon name="alert"/>{record.error}</p></section>
  if (!record.data) return <section className="panel"><p className="muted" role="status">Opening the record…</p></section>
  if (record.data.id !== id) return <p className="notice warn" role="alert">This record could not be verified. Search again.</p>
  const r = record.data
  const upcoming = r.appointments.filter(a => a.appointment.status === 'booked' || a.appointment.status === 'arrived')
  const past = r.appointments.filter(a => !upcoming.includes(a))
  return <div className="record">
    <section className="panel record-head" aria-label="Patient">
      <span className="record-avatar" aria-hidden="true">{r.name.split(/\s+/).map(p => p[0]).slice(0, 2).join('')}</span>
      <div><h2>{r.name}</h2>
        <p className="record-facts"><span className="mrn">MRN <span className="num">{r.mrn}</span></span>
          {r.age != null && <span>{r.age} years</span>}{r.sex && <span>{SEX[r.sex] ?? r.sex}</span>}<Lang code={r.language}/>
          {r.phone && <span className="num">{r.phone}</span>}</p></div>
    </section>
    <Panel title="Visits" count={r.appointments.length || null}>
      {r.appointments.length ? <ul className="visits">{[...upcoming, ...past].map(({appointment: a, bill, lab}) => <li key={a.id} className={upcoming.some(u => u.appointment.id === a.id) ? 'next' : ''}>
        <time className="num">{slotFull(a.starts)}</time>
        <div><b>{a.doctor}</b><span>{a.department}, room {a.room}</span></div>
        <span className={'tag ' + (VISIT_STATE[a.status]?.tone ?? (a.status === 'cancelled' ? 'alert' : ''))}>{VISIT_STATE[a.status]?.label ?? 'Cancelled'}</span>
        {(bill || lab.length > 0) && <small className="muted">{bill ? 'Bill: ' + bill.status : ''}{bill && lab.length ? '. ' : ''}{lab.length ? 'Reports: ' + lab.map(l => l.status).join(', ') : ''}</small>}
      </li>)}</ul> : <Empty icon="cal" title="No visits on record"/>}
    </Panel>
    <div className="split">
      <Panel title="Calls" count={r.calls.length || null}>
        {r.calls.length ? <ul className="mini-list">{r.calls.map(c => <li key={c.call}>
          <span>{stamp(c.at)}</span><span className={'tag ' + (TONE[c.tone] ?? '')}>{c.outcome}</span>
          {c.asked && <small className="muted">“{c.asked}”</small>}
          <button className="linkish" onClick={() => desk.go('calls', 'day=' + slotDate(new Date(c.at).toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'})) + '&call=' + c.call)}>Read the call</button></li>)}</ul>
          : <Empty icon="phone" title="No calls yet"/>}
      </Panel>
      <Panel title="Messages" count={r.messages.length || null}>
        {r.messages.length || r.due.length ? <ul className="mini-list">
          {r.due.map(f => <li key={'d' + f.id}><span>{FOLLOW[f.kind] ?? f.kind}</span>
            <span className="tag wait">Goes out {slotFull(f.dueAt)}</span></li>)}
          {r.messages.map(m => <li key={m.id}><span>{SMS_KIND[m.kind] ?? m.kind}</span><small className="muted">{stamp(m.at)}</small><p className="sms small">{m.body}</p></li>)}
        </ul> : <Empty icon="send" title="No messages sent"/>}
      </Panel>
    </div>
  </div>
}
