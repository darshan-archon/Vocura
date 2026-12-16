import {useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotFull, stamp, todayIST} from '../lib/time'
import {useLive} from './data'
import {usePoll} from './poll'
import {byVocura, SMS_KIND, VISIT_STATE, type Card, type DayBook, type Sms} from './hospital'
import {Empty, Lang, Panel, Person} from './parts'
import {Registry, Verify} from './desk'
import type {Desk} from './Console'

type Booked = {appointment: {id: number, reference: string, status: string, visit_type: string, source: string, starts: string, doctor: string,
  department: string, room: string, token: number | null}, bill: {status: string, amount?: number} | null, lab: {test?: string, status: string}[]}
type Record = Card & {registered_via?: string, appointments: Booked[], messages: Sms[],
  calls: {call: string, at: string | null, language: string, channel: string, handoff: string | null, resolved: boolean}[],
  followUps: {kind: string, status: string, by: string | null, at: string}[]}

const SEX: {[k: string]: string} = {M: 'Male', F: 'Female', O: 'Other'}
const FOLLOW: {[k: string]: string} = {reminder: 'Reminder', 'after-visit': 'After-visit message', 'missed-visit': 'Missed-visit message'}

export default function Patients({desk, query}: {desk: Desk, query: URLSearchParams}) {
  const {user} = useLive()
  const [tab, setTab] = useState<'codes' | 'duplicates'>('codes')
  if (desk.link === null) return <div className="view"><p className="muted" role="status">Checking the hospital connection…</p></div>
  if (!desk.link.connected) return <div className="view">
    <header className="view-head"><div><h1>Patients</h1><p className="lede">Check callers and settle records that might be the same person.</p></div></header>
    {user.role === 'triage_nurse' ? <Empty icon="people" title="Patient checks are done at reception">Urgent callers are on the Live page.</Empty> : <>
      <div className="tabs" role="tablist" aria-label="Patient tools">
        <button role="tab" aria-selected={tab === 'codes'} className={tab === 'codes' ? 'on' : ''} onClick={() => setTab('codes')}>Caller codes</button>
        <button role="tab" aria-selected={tab === 'duplicates'} className={tab === 'duplicates' ? 'on' : ''} onClick={() => setTab('duplicates')}>Duplicate checks</button>
      </div>
      {tab === 'codes' ? <Verify/> : <Registry/>}
    </>}
  </div>
  return <Find desk={desk} opened={Number(query.get('id')) || null}/>
}

function Find({desk, opened}: {desk: Desk, opened: number | null}) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<number | null>(opened)
  useEffect(() => { setPicked(opened) }, [opened])
  useEffect(() => { const timer = setTimeout(() => setQ(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const found = usePoll<Card[]>(q.length >= 2 ? '/api/staff/desk/patients?q=' + encodeURIComponent(q) : null)
  const book = usePoll<DayBook>(q.length < 2 ? '/api/staff/desk/day?day=' + todayIST() : null, 30000)
  const recent = (book.data?.doctors ?? []).flatMap(d => d.slots.map(s => s.appointment)).filter(v => v && byVocura(v)).map(v => v!.patient)
  const list = q.length >= 2 ? found.data : recent
  const pick = (id: number) => { setPicked(id); desk.go('patients', 'id=' + id) }

  return <div className="view">
    <header className="view-head"><div><h1>Patients</h1><p className="lede">Look anyone up in the hospital's records.</p></div></header>
    <div className="people">
      <section className="panel people-find" aria-label="Find a patient">
        <label className="search big"><Icon name="search"/><span className="sr">Find a patient</span>
          <input type="search" autoFocus placeholder="Name, MRN or last 4 digits of phone" value={text} onChange={e => setText(e.target.value)}/></label>
        <p className="people-hint">{q.length >= 2 ? (found.data ? found.data.length + ' found' : 'Searching…') : 'Booked by Vocura today'}</p>
        {found.error && q.length >= 2 && <p className="notice warn">{found.error}</p>}
        {list && list.length ? <ul className="people-list">{[...new Map(list.map(p => [p.id, p])).values()].map(p => <li key={p.id}>
          <button className={picked === p.id ? 'on' : ''} aria-current={picked === p.id ? 'true' : undefined} onClick={() => pick(p.id)}>
            <Person who={p}/>{p.age != null && <span className="muted">{p.age} y{p.sex ? ', ' + (SEX[p.sex] ?? p.sex) : ''}</span>}</button></li>)}</ul>
          : list && <Empty icon="search" title={q.length >= 2 ? 'Nobody matches' : 'No bookings by Vocura yet today'}>{q.length >= 2 ? 'Try the MRN, or the last four digits of their phone.' : 'Search above to find anyone else.'}</Empty>}
      </section>
      {picked ? <PatientRecord id={picked}/> : <section className="panel people-none"><Empty icon="person" title="Pick a patient">Their visits, messages and calls with Vocura show here.</Empty></section>}
    </div>
  </div>
}

function PatientRecord({id}: {id: number}) {
  const {setTimeline} = useLive()
  const record = usePoll<Record>('/api/staff/desk/patients/' + id, 15000)
  if (record.error) return <section className="panel"><p className="notice warn" role="alert"><Icon name="alert"/>{record.error}</p></section>
  if (!record.data) return <section className="panel"><p className="muted" role="status">Opening the record…</p></section>
  const r = record.data
  const upcoming = r.appointments.filter(a => a.appointment.status === 'booked' || a.appointment.status === 'arrived')
  const past = r.appointments.filter(a => !upcoming.includes(a))
  return <div className="record">
    <section className="panel record-head" aria-label="Patient">
      <span className="record-avatar" aria-hidden="true">{r.name.split(/\s+/).map(p => p[0]).slice(0, 2).join('')}</span>
      <div><h2>{r.name}</h2>
        <p className="record-facts"><span className="mrn">MRN <span className="num">{r.mrn}</span></span>
          {r.age != null && <span>{r.age} years</span>}{r.sex && <span>{SEX[r.sex] ?? r.sex}</span>}<Lang code={r.language}/>
          {r.phone && <span className="num">{r.phone}</span>}{r.registered_via && <span className="muted">Registered by {r.registered_via === 'voice reception' ? 'Vocura' : 'the front desk'}</span>}</p></div>
    </section>
    <Panel title="Visits" count={r.appointments.length || null}>
      {r.appointments.length ? <ul className="visits">{[...upcoming, ...past].map(({appointment: a, bill, lab}) => <li key={a.id} className={upcoming.some(u => u.appointment.id === a.id) ? 'next' : ''}>
        <time className="num">{slotFull(a.starts)}</time>
        <div><b>{a.doctor}</b><span>{a.department}, room {a.room}</span></div>
        <span className={'tag ' + (VISIT_STATE[a.status]?.tone ?? (a.status === 'cancelled' ? 'alert' : ''))}>{VISIT_STATE[a.status]?.label ?? 'Cancelled'}</span>
        <span className={'tag noDot ' + (a.source === 'voice reception' ? 'ai' : 'hos')}>{a.source === 'voice reception' ? 'Vocura' : 'Front desk'}</span>
        {(bill || lab.length > 0) && <small className="muted">{bill ? 'Bill: ' + bill.status : ''}{bill && lab.length ? '. ' : ''}{lab.length ? 'Reports: ' + lab.map(l => l.status).join(', ') : ''}</small>}
      </li>)}</ul> : <Empty icon="cal" title="No visits on record"/>}
    </Panel>
    <div className="split">
      <Panel title="Calls with Vocura" count={r.calls.length || null}>
        {r.calls.length ? <ul className="mini-list">{r.calls.map(c => <li key={c.call}>
          <span>{c.at ? stamp(c.at) : 'Call'}</span><Lang code={c.language}/>{c.handoff && <span className="tag wait">{c.handoff}</span>}
          <button className="linkish" onClick={() => setTimeline(c.call)}>Call details</button></li>)}</ul>
          : <Empty icon="phone" title="Has not called Vocura"/>}
      </Panel>
      <Panel title="Messages" count={r.messages.length || null}>
        {r.messages.length || r.followUps.length ? <ul className="mini-list">
          {r.followUps.filter(f => f.status !== 'sent').map((f, i) => <li key={'f' + i}><span>{FOLLOW[f.kind] ?? f.kind}</span>
            <span className={'tag ' + (f.status === 'waiting' ? 'wait' : '')}>{f.status === 'waiting' ? 'Waiting for approval' : f.status === 'skipped' ? 'Skipped' : 'Not sent'}</span><small className="muted">{stamp(f.at)}</small></li>)}
          {r.messages.map(m => <li key={m.id}><span>{SMS_KIND[m.kind] ?? m.kind}</span><small className="muted">{stamp(m.at)}</small><p className="sms small">{m.body}</p></li>)}
        </ul> : <Empty icon="send" title="No messages sent"/>}
      </Panel>
    </div>
  </div>
}
