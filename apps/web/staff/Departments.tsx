import {useEffect, useRef, useState} from 'react'
import {DEPT_ICON, Icon, type IconName} from '../ui/Icons'
import {dayName, shiftDay, slotDay, slotFull, slotTime, todayIST} from '../lib/time'
import {usePoll} from './poll'
import {deptClass} from './hospital'
import {DeskTabs, Empty, Panel, Person} from './parts'
import type {Desk} from './Console'
import DeptHistory from './DeptHistory'

type DoctorDay = {id: number, name: string, room: string, next_free?: string | null, slots: number, booked: number, waiting: number,
  seen: number, missed: number, free_left: number}
type Department = {code: string, name: string, location: string, doctors: DoctorDay[], waiting: number, weekFill: number | null,
  booked: number, seen: number, waiting_room: number, missed: number, free_left: number, slots: number}
type Suggestion = {tone: 'act' | 'info', text: string, why: string, go: string}
type Waiting = {id: number, status: 'waiting' | 'moved' | 'ended' | 'expired', wanted: string, period: string, backup: string,
  movedTo: string | null, department: string, doctor: string, call: string, patient: {id: number, name: string, mrn: string} | null}
type Overview = {day: string, departments: Department[], suggestions: Suggestion[], waitingList: Waiting[]}
type Note = {tone: 'new' | 'plain' | 'lab' | 'watch', text: string}
type Visit = {starts: string, appointment: number, status: string, visit_type: string,
  patient: {id: number, name: string, mrn: string}, age: number, sex: string | null, notes: Note[], calls: {call: string}[]}
type Brief = {doctor: {id: number, name: string, room: string, department: string}, patients: Visit[],
  counts: {total: number, new: number, labs: number}}

const VISIT_TYPE: Record<string, string> = {new: 'New', 'follow-up': 'Follow-up', referral: 'Referral'}
const STATUS: Record<string, [string, string]> = {arrived: ['Waiting', 'hos'], completed: ['Seen', 'live'], 'no-show': ['Missed', 'alert']}
const NOTE_ICON: Record<string, IconName> = {new: 'plus', plain: 'info', lab: 'file', watch: 'flag'}
const SEX: Record<string, string> = {M: 'male', F: 'female', O: 'other'}
const busiest = <T extends {booked: number}>(rows: T[]) => rows.reduce<T | undefined>((a, b) => !a || b.booked > a.booked ? b : a, undefined)

// Departments, then that department's doctors, then one doctor's patients: one path, left to right.
export default function Departments({desk, query}: {desk: Desk, query: URLSearchParams}) {
  const [day, setDay] = useState(() => query.get('day') || todayIST())
  const [picked, setPicked] = useState<string | null>(null)
  const [doctor, setDoctor] = useState<number | null>(() => Number(query.get('doctor')) || null)
  const today = day === todayIST()
  const overview = usePoll<Overview>(desk.link?.connected ? '/api/staff/desk/departments?day=' + day : null, today ? 20000 : 0)
  const data = overview.data?.day === day ? overview.data : null
  const department = data?.departments.find(d => d.code === picked) ?? data?.departments.find(d => d.doctors.some(x => x.id === doctor))
    ?? busiest(data?.departments ?? [])
  const working = department?.doctors.filter(d => d.slots > 0) ?? []
  const roster = department?.doctors ?? []
  const selected = roster.find(d => d.id === doctor) ?? busiest(working) ?? roster[0]
  const chosen = selected?.id
  const reveal = (selector: string) => requestAnimationFrame(() => {
    const el = document.querySelector(selector)
    if (el && el.getBoundingClientRect().top > window.innerHeight * .55) el.scrollIntoView({block: 'start'})
  })
  const openBrief = useRef(Boolean(query.get('doctor')))
  useEffect(() => {
    if (!data || !openBrief.current) return
    openBrief.current = false
    document.querySelector('.dept-detail .brief')?.scrollIntoView({block: 'center'})
  }, [data])
  const [tab, setTab] = useState<'day' | 'history'>('day')
  const pick = (code: string) => { setPicked(code); setDoctor(null); reveal('.dept-detail') }

  if (desk.link && !desk.link.connected) return <div className="view"><header className="view-head"><div><h1>Departments</h1></div></header>
    <Empty icon="hospital" title="No hospital system is connected"/></div>

  return <div className="view depts-view">
    <header className="view-head"><div><h1>Departments</h1><p className="lede">Pick a department, then a doctor, to see their patients.</p></div>
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => setDay(d => shiftDay(d, -1))}><Icon name="left"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        <button className="icon-btn" aria-label="Next day" onClick={() => setDay(d => shiftDay(d, 1))}><Icon name="right"/></button>
        {!today && <button className="btn sm quiet" onClick={() => setDay(todayIST())}>Today</button>}
      </div>
    </header>
    {overview.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{overview.error}</p>
      : !data ? <p className="muted" role="status">Loading…</p>
      : <>
 <DeskTabs<'day' | 'history'> label="Departments" items={[['day', 'Doctors and patients'], ['history', 'How they are doing']]} selected={tab} onSelect={setTab}/>
      <div id="desk-tab-content" className="view" role="tabpanel" aria-labelledby={'tab-' + tab}>
        {tab === 'history' ? <DeptHistory until={day} pick={code => { pick(code); setTab('day') }} picked={department?.code}/> : <>
        <ul className="dept-grid" aria-label="Departments">{data.departments.map(d =>
          <li key={d.code}><DepartmentCard dept={d} on={d.code === department?.code} today={today} pick={() => pick(d.code)}/></li>)}</ul>

        {department && <div className="dept-detail">
          <Panel title={department.name + ' doctors'} className="doctors">
            {roster.length ? <ul className="doc-list">{roster.map(d => <li key={d.id}>
              <button className={'doc' + (chosen === d.id ? ' on' : '')} aria-pressed={chosen === d.id} onClick={() => { setDoctor(d.id); reveal('.dept-detail .brief') }}>
                <span className="doc-name"><b>{d.name}</b><small>Room {d.room}</small></span>
                <span className="doc-count"><b className="num">{d.booked}</b><small>{d.booked === 1 ? 'patient' : 'patients'}</small></span>
                <span className="doc-day">{!d.slots ? 'No clinic' : <>{d.seen} seen{today && <>, {d.free_left} free</>}{d.waiting > 0 && <>, <span className="wait-text">{d.waiting} waiting</span></>}</>}</span>
              </button></li>)}</ul>
              : <Empty icon="cal" title={'No ' + department.name + ' clinic on this day'}/>}
          </Panel>
          {selected && (selected.slots || selected.booked
            ? <DoctorBrief key={day + ':' + chosen} doctor={selected.id} day={day} desk={desk} live={today}/>
            : <section className="panel brief" aria-live="polite">
                <h2>{selected.name}</h2>
                <p>No clinic scheduled for {dayName(day)}.</p>
                {selected.next_free && <button className="btn sm quiet" onClick={() => {
                  openBrief.current = true; setDoctor(selected.id); setDay(selected.next_free!.slice(0, 10))
                }}>Next available · {slotFull(selected.next_free)}</button>}
              </section>)}
        </div>}

        <WaitingList rows={data.waitingList} desk={desk} refresh={overview.refresh}/>
        </>}
      </div>
      </>}
  </div>
}

function DepartmentCard({dept, on, today, pick}: {dept: Department, on: boolean, today: boolean, pick: () => void}) {
  const fill = dept.weekFill
  return <button className={'dept-card ' + deptClass(dept.code) + (on ? ' on' : '')} aria-pressed={on} onClick={pick}>
    <span className="dept-card-name"><span className="dept-icon" aria-hidden="true"><Icon name={DEPT_ICON[dept.code] ?? 'stetho'}/></span><b>{dept.name}</b><small>{dept.location}</small></span>
    <span className="dept-card-big"><b className="num">{dept.booked}</b>{dept.booked === 1 ? 'patient' : 'patients'}</span>
    <span className="dept-card-parts">{dept.slots === 0 ? 'No clinic' : [`${dept.seen} seen`, dept.waiting_room > 0 && `${dept.waiting_room} waiting`, today && dept.free_left > 0 && `${dept.free_left} free`].filter(Boolean).join(', ')}</span>
    {fill != null && <span className={'fill' + (fill >= 85 ? ' hot' : fill >= 60 ? ' warm' : '')}>
      <span className="fill-bar" aria-hidden="true"><i style={{width: Math.min(100, fill) + '%'}}/></span>
      <small><span className="num">{fill}%</span> full this week</small></span>}
    {dept.waiting > 0 && <span className="tag wait noDot">{dept.waiting} waiting for an earlier day</span>}
  </button>
}

function DoctorBrief({doctor, day, desk, live}: {doctor: number, day: string, desk: Desk, live: boolean}) {
  const brief = usePoll<Brief>(`/api/staff/desk/doctors/${doctor}/day?day=${day}`, live ? 20000 : 0)
  const b = brief.data
  const now = new Date().toLocaleString('sv-SE', {timeZone: 'Asia/Kolkata'}).replace(' ', 'T')
  if (brief.error) return <p className="notice warn" role="alert"><Icon name="alert"/>{brief.error} <button className="btn sm quiet" onClick={brief.refresh}>Retry</button></p>
  if (!b) return <section className="panel brief"><p className="muted" role="status">Loading…</p></section>
  const c = b.counts
  return <section className="panel brief" aria-labelledby="brief-title">
    <header className="panel-head">
      <div><h2 id="brief-title">{b.doctor.name}'s patients</h2>
        {c.total > 0 && <p className="brief-sub">{c.total} {c.total === 1 ? 'patient' : 'patients'}{c.new ? `, ${c.new} new to the hospital` : ''}{c.labs ? `, ${c.labs} with lab results` : ''}</p>}</div>
      <button className="btn sm quiet" onClick={() => window.print()}><Icon name="file"/>Print</button>
    </header>
    {!b.patients.length ? <Empty icon="cal" title="No patients on this day"/>
      : <ol className="brief-list">{b.patients.map(v => {
        const late = v.status === 'booked' && live && v.starts < now
        const [state, tone] = late ? ['Not checked in yet', 'wait'] : STATUS[v.status] ?? ['', '']
        return <li key={v.appointment} className={'is-' + v.status}>
          <span className="brief-time num">{slotTime(v.starts)}</span>
          <div className="brief-who">
            <div className="brief-line">
              <button className="rowlink" onClick={() => desk.open(v.patient.id)}><Person who={v.patient}/></button>
              <span className="muted">{v.age} years{v.sex ? ', ' + (SEX[v.sex] ?? v.sex) : ''}, {VISIT_TYPE[v.visit_type]?.toLowerCase() ?? v.visit_type}</span>
              {state && <span className={'tag ' + tone}>{state}</span>}</div>
            {v.notes.length > 0 && <ul className="brief-notes">{v.notes.map(n => <li key={n.text} className={'n-' + n.tone}><Icon name={NOTE_ICON[n.tone] ?? 'info'}/>{n.text}</li>)}</ul>}
          </div>
          {v.calls[0] && <button className="btn sm quiet brief-call" onClick={() => desk.go('calls', 'call=' + v.calls[0].call)}><Icon name="phone"/>Last call</button>}
        </li>
      })}</ol>}
  </section>
}

function WaitingList({rows, desk, refresh}: {rows: Waiting[], desk: Desk, refresh: () => void}) {
  const [problem, setProblem] = useState<string | null>(null)
  const shown = rows.filter(r => r.status === 'waiting' || r.status === 'moved')
  if (!shown.length) return null
  const takeOff = async (r: Waiting) => {
    if (!confirm(`Take ${r.patient?.name ?? 'this caller'} off the waiting list for ${slotDay(r.wanted + 'T00:00')}? Their booked time stays.`)) return
    const response = await fetch(`/api/staff/desk/waiting/${r.id}/end`, {method: 'POST'})
    setProblem(response.ok ? null : ((await response.json().catch(() => null))?.detail ?? 'That did not work. Try again.'))
    refresh()
  }
  return <Panel title="Waiting for an earlier day" count={shown.filter(r => r.status === 'waiting').length || null} className="waitlist"
    aside={<span className="muted">When a time opens, they are moved and sent a text.</span>}>
    {problem && <p className="notice warn" role="alert"><Icon name="alert"/>{problem}</p>}
    <ul className="wait-list">{shown.map(r => <li key={r.id} className={'is-' + r.status}>
      <span className="wait-day"><b>{slotDay(r.wanted + 'T00:00')}</b><small>{r.period === 'any' ? 'any time' : r.period}</small></span>
      <span>{r.patient ? <Person who={r.patient}/> : <span className="muted">Caller not identified</span>}
        <small>{r.department}, {r.status === 'moved' ? 'moved to ' + slotFull(r.movedTo!) : 'booked for now ' + slotFull(r.backup)}</small></span>
      <span className={'tag ' + (r.status === 'moved' ? 'live' : 'wait')}>{r.status === 'moved' ? 'Moved and texted' : 'Waiting'}</span>
      <span className="wait-act">
        <button className="btn sm quiet" onClick={() => desk.go('calls', 'call=' + r.call)}>Read the call</button>
        {r.status === 'waiting' && <button className="btn sm quiet" onClick={() => void takeOff(r)}>Take off the list</button>}
      </span>
    </li>)}</ul>
  </Panel>
}
