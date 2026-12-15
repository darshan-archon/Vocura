import {FormEvent, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {todayIST} from '../lib/time'
import {Empty, Panel} from './parts'

type Result = {ok: boolean, text: string} | null
function Note({value}: {value: Result}) {
  if (!value) return null
  return <p className={'notice ' + (value.ok ? 'ok' : 'bad')} role={value.ok ? 'status' : 'alert'}><Icon name={value.ok ? 'check' : 'alert'}/>{value.text}</p>
}

// ---------------------------------------------------------------- Coverage: nurse on duty, clinic closures
export function Coverage() {
  const [nurses, setNurses] = useState<string[] | null>(null)
  const [assigned, setAssigned] = useState('')
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<Result>(null)
  const [clinics, setClinics] = useState<{id: string, label: string}[]>([])
  const [closure, setClosure] = useState<Result>(null)
  async function load() {
    try {
      const response = await fetch('/api/staff/triage-duty', {cache: 'no-store'})
      if (!response.ok) throw Error()
      const roster = await response.json()
      setNurses(roster.nurses); setAssigned(roster.assigned || ''); setSelected(roster.assigned || '')
    } catch { setNote({ok: false, text: 'Could not load the duty roster.'}) }
  }
  useEffect(() => { void load(); fetch('/api/clinics').then(r => r.json()).then(setClinics).catch(() => {}) }, [])
  async function save(nurse: string) {
    setBusy(true)
    try {
      const response = await fetch('/api/staff/triage-duty', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({nurse: nurse || null})})
      if (!response.ok) throw Error()
      setAssigned(nurse); setSelected(nurse)
      setNote({ok: true, text: nurse ? 'New urgent calls will go to ' + nurse + '.' : 'New urgent calls will go directly to supervisors.'})
    } catch { setNote({ok: false, text: 'Could not save the assignment. Reload the roster and retry.'}) } finally { setBusy(false) }
  }
  async function close(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const clinic = String(data.get('clinic')), day = String(data.get('day'))
    try {
      const response = await fetch('/api/staff/clinics/' + encodeURIComponent(clinic) + '/closures/' + day, {method: 'PUT'})
      if (!response.ok) throw Error()
      setClosure({ok: true, text: (clinics.find(c => c.id === clinic)?.label ?? clinic) + ' is closed on ' + day + '. Vocura stops offering times that day.'})
    } catch { setClosure({ok: false, text: 'Could not close that day. Check the clinic and date.'}) }
  }
  return <div className="view">
    <header className="view-head"><div><h1>Coverage</h1><p className="lede">Who answers urgent callers, and which clinic days Vocura must not book.</p></div></header>
    <div className="split">
      <Panel title="Triage nurse on duty">
        <p className="muted">Urgent callers ring the nurse on duty first. If nobody accepts within 90 seconds, the call moves to supervisors.</p>
        {nurses === null ? <p className="muted">Loading the roster…</p> : <>
          <div className="route-map" aria-hidden="true">
            <span><Icon name="phone"/>Urgent caller</span><Icon name="right"/>
            <span className={assigned ? 'on' : 'off'}><Icon name="person"/>{assigned || 'No nurse'}</span><Icon name="right"/>
            <span><Icon name="shield"/>Supervisors</span>
          </div>
          <fieldset className="roster" disabled={busy}>
            <legend className="sr">On-duty nurse</legend>
            {[...nurses, ''].map(name => <label key={name || 'none'} className={'roster-opt' + (selected === name ? ' on' : '')}>
              <input type="radio" name="nurse" checked={selected === name} onChange={() => setSelected(name)}/>
              <span className="roster-avatar" aria-hidden="true">{name ? name.slice(0, 1).toUpperCase() : <Icon name="x"/>}</span>
              <span><b>{name || 'No nurse on duty'}</b><small>{name ? (assigned === name ? 'On duty now' : 'Available') : 'Urgent calls go straight to supervisors'}</small></span>
            </label>)}
          </fieldset>
          {!nurses.length && <p className="notice warn"><Icon name="alert"/>No triage nurse accounts exist yet. Create one with <code>accounts.py</code>.</p>}
          <div className="row"><button className="btn primary" disabled={busy || selected === assigned} onClick={() => void save(selected)}>Save assignment</button>
            <button className="btn quiet" onClick={() => void load()}><Icon name="refresh"/>Reload roster</button></div>
          <Note value={note}/>
        </>}
      </Panel>
      <Panel title="Close a clinic day">
        <p className="muted">For leave, holidays or a doctor called away. Existing bookings stay; Vocura stops offering new times.</p>
        <form className="stack" onSubmit={close}>
          <label className="field"><span>Clinic</span><select name="clinic" required>{clinics.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
          <label className="field"><span>Day</span><input type="date" name="day" required min={todayIST()}/></label>
          <button className="btn danger"><Icon name="lock"/>Close this day</button>
          <Note value={closure}/>
        </form>
      </Panel>
    </div>
  </div>
}

// ---------------------------------------------------------------- Reminder guides
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
type Guide = {clinic: string, department: string, visit_type: string, documents: string, preparation: string, location: string}
export function Guides() {
  const [guides, setGuides] = useState<Guide[] | null>(null)
  const [index, setIndex] = useState(0)
  const [note, setNote] = useState<Result>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { fetch('/api/staff/reminder-guides', {cache: 'no-store'}).then(r => r.ok ? r.json() : Promise.reject()).then(setGuides).catch(() => setNote({ok: false, text: 'Guides are unavailable.'})) }, [])
  const guide = guides?.[index]
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!guide || !guides) return
    const fields = Object.fromEntries(new FormData(event.currentTarget)) as Partial<Guide>
    setBusy(true)
    try {
      const response = await fetch('/api/staff/reminder-guides', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({...guide, ...fields})})
      if (!response.ok) throw Error()
      setGuides(guides.map((g, i) => i === index ? {...g, ...fields} : g))
      setNote({ok: true, text: 'Approved. Patients booking ' + guide.department + ', ' + guide.visit_type.toLowerCase() + ' now hear this.'})
    } catch { setNote({ok: false, text: 'Could not save the guide.'}) } finally { setBusy(false) }
  }
  return <div className="view">
    <header className="view-head"><div><h1>Reminder guides</h1><p className="lede">What Vocura tells patients to bring, how to prepare and where to check in. Only approved text is ever read out.</p></div></header>
    {guides === null ? <Note value={note}/> : !guides.length ? <Empty icon="book" title="No guides yet">Guides are created per clinic and visit type.</Empty> :
    <div className="guide-layout">
      <nav className="guide-list" aria-label="Clinic and visit type">{guides.map((g, i) => <button key={i} className={i === index ? 'on' : ''} aria-current={i === index ? 'true' : undefined} onClick={() => { setIndex(i); setNote(null) }}>
        <b>{g.department}</b><span>{cap(g.visit_type)}</span></button>)}</nav>
      {guide && <Panel title={guide.department + ', ' + guide.visit_type.toLowerCase()} aside={<span className="muted">Read out when a patient books this visit</span>}>
        <form key={index} className="stack" onSubmit={save}><fieldset disabled={busy} className="stack">
          <label className="field"><span>Document checklist</span><textarea required maxLength={800} name="documents" defaultValue={guide.documents} rows={3}/></label>
          <label className="field"><span>Approved preparation</span><textarea required maxLength={800} name="preparation" defaultValue={guide.preparation} rows={3}/></label>
          <label className="field"><span>Check-in location</span><textarea required maxLength={800} name="location" defaultValue={guide.location} rows={2}/></label>
          <div className="row"><button className="btn primary">Approve and save</button></div>
        </fieldset></form>
        <Note value={note}/>
      </Panel>}
    </div>}
  </div>
}
