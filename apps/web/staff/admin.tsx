import {FormEvent, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {todayIST} from '../lib/time'
import {Empty, Note, Panel} from './parts'

type Result = {ok: boolean, text: string} | null

// ---------------------------------------------------------------- Clinic closures (before a hospital system is connected)
export function Closures() {
  const [clinics, setClinics] = useState<{id: string, label: string}[]>([])
  const [closure, setClosure] = useState<Result>(null)
  useEffect(() => { fetch('/api/clinics').then(r => r.json()).then(setClinics).catch(() => {}) }, [])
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
  return <Panel title="Close a clinic day">
    <p className="muted">For leave, holidays or a doctor called away. Existing bookings stay; Vocura stops offering new times.</p>
    <form className="stack" onSubmit={close}>
      <label className="field"><span>Clinic</span><select name="clinic" required>{clinics.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
      <label className="field"><span>Day</span><input type="date" name="day" required min={todayIST()}/></label>
      <button className="btn danger"><Icon name="lock"/>Close this day</button>
      <Note value={closure}/>
    </form>
  </Panel>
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
  return <>
    <p className="muted">What Vocura tells patients to bring, how to prepare and where to check in. Only approved text is ever read out.</p>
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
  </>
}
