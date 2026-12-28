import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {shiftDay, slotDate, slotDay, slotFull, todayIST} from '../lib/time'
import {act} from './poll'
import {Panel} from './parts'

// On a patient's record: what follows a finished visit. The doctor's date to be seen again, and lab reports. WhatsApp tells
// the patient when a report is ready or a date is near; the result is never kept or shown here.
export type Again = {id: string, kind: 'return' | 'long-term' | 'vaccine', label: string, due: string, every_months: number | null, doctor: string}
type Visit = {appointment: {id: number, status: string, starts: string, doctor: string}, lab: {test?: string, status: string}[]}

const KIND = {return: 'Come back', 'long-term': 'Regular check-up', vaccine: 'Vaccination'}
const TOPICS: Record<Again['kind'], [string, string][]> = {
  return: [['visit', 'Follow-up visit']],
  'long-term': [['diabetes', 'Diabetes'], ['blood-pressure', 'Blood pressure'], ['thyroid', 'Thyroid'], ['heart', 'Heart'], ['asthma', 'Asthma']],
  vaccine: [['mmr', 'MMR'], ['dtp', 'DTP'], ['polio', 'Polio'], ['typhoid', 'Typhoid'], ['hepatitis-b', 'Hepatitis B'], ['flu', 'Flu']],
}
const TESTS = ['Complete blood count', 'Blood sugar (fasting)', 'Thyroid profile', 'Lipid profile', 'Urine routine']
const WHEN: [string, number][] = [['1 week', 7], ['2 weeks', 14], ['1 month', 30], ['3 months', 91]]

export function Care({visits, care, onWhatsapp, refresh}: {visits: Visit[], care: Again[], onWhatsapp?: boolean, refresh: () => void}) {
  const done = visits.filter(v => v.appointment.status === 'completed').sort((a, b) => b.appointment.starts.localeCompare(a.appointment.starts))
  const [adding, setAdding] = useState<'again' | 'lab' | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  if (!done.length) return null
  async function run(path: string, body: object, said: string) {
    setBusy(true); setNote(null)
    try { await act(path, body); setNote({ok: true, text: said}); setAdding(null); refresh() }
    catch (e) { setNote({ok: false, text: (e as Error).message}) } finally { setBusy(false) }
  }
  const told = onWhatsapp ? ' WhatsApp will tell the patient.' : ' The patient has no WhatsApp chat with us yet, so no message goes out.'
  const labs = done.flatMap(v => v.lab.map(l => ({...l, visit: v.appointment})))
  return <Panel title="After the visit" aside={<>
      <button className="btn sm" aria-expanded={adding === 'again'} onClick={() => setAdding(adding === 'again' ? null : 'again')}><Icon name="cal"/>See them again</button>
      <button className="btn sm" aria-expanded={adding === 'lab'} onClick={() => setAdding(adding === 'lab' ? null : 'lab')}><Icon name="file"/>Add a lab test</button></>}>
    {adding === 'again' && <AgainForm visits={done} busy={busy} save={(visit, body) => void run('/api/staff/desk/visits/' + visit + '/recalls', body, 'Saved.' + told)}/>}
    {adding === 'lab' && <LabForm visits={done} busy={busy} save={(visit, test) => void run('/api/staff/desk/visits/' + visit + '/lab', {test, ready: false}, test + ' added.')}/>}
    {note && <p className={note.ok ? 'care-note' : 'why'} role={note.ok ? 'status' : 'alert'}><Icon name={note.ok ? 'check' : 'alert'}/>{note.text}</p>}
    {!care.length && !labs.length ? !adding && <p className="muted">No reminders and no lab tests.</p> : <ul className="care-list">
      {care.map(item => <li key={item.id}><Icon name="cal"/>
        <div><b>{item.label}</b><small>{slotDay(item.due)}, {item.doctor}{item.every_months ? ', every ' + (item.every_months === 1 ? 'month' : item.every_months + ' months') : ''}</small></div>
        <button className="btn quiet sm" disabled={busy} aria-label={'Remove ' + item.label} onClick={() => void run('/api/staff/desk/recalls/' + item.id.split('-')[1] + '/cancel', {}, item.label + ' removed.')}>Remove</button></li>)}
      {labs.map((lab, i) => { const ready = lab.status === 'ready for collection'
        return <li key={'lab' + i}><Icon name="file"/>
          <div><b>{lab.test ?? 'Lab report'}</b><small>From {lab.visit.doctor}, {slotDay(lab.visit.starts)}</small></div>
          {ready ? <span className="tag live">Ready</span> : lab.test && <button className="btn sm" disabled={busy} onClick={() => void run('/api/staff/desk/visits/' + lab.visit.id + '/lab', {test: lab.test, ready: true}, lab.test + ' is ready.' + told)}>Mark as ready</button>}</li> })}
    </ul>}
  </Panel>
}

const VisitPick = ({visits, value, onChange}: {visits: Visit[], value: number, onChange: (id: number) => void}) => visits.length < 2 ? null
  : <label className="field"><span>Visit</span><select value={value} onChange={e => onChange(+e.target.value)}>
    {visits.map(({appointment: a}) => <option key={a.id} value={a.id}>{a.doctor}, {slotFull(a.starts)}</option>)}</select></label>

function AgainForm({visits, busy, save}: {visits: Visit[], busy: boolean, save: (visit: number, body: object) => void}) {
  const today = todayIST()
  const [visit, setVisit] = useState(visits[0].appointment.id)
  const [kind, setKind] = useState<Again['kind']>('return')
  const [topic, setTopic] = useState('visit')
  const [due, setDue] = useState('')
  const [every, setEvery] = useState('')
  return <form className="care-form" onSubmit={e => { e.preventDefault(); save(visit, {kind, topic, due, every_months: kind === 'long-term' && every ? +every : null}) }}>
    <div className="seg" role="group" aria-label="What for">{(Object.keys(KIND) as Again['kind'][]).map(one =>
      <button type="button" key={one} className="btn sm" aria-pressed={kind === one} onClick={() => { setKind(one); setTopic(TOPICS[one][0][0]) }}>{KIND[one]}</button>)}</div>
    <div className="care-fields">
      <VisitPick visits={visits} value={visit} onChange={setVisit}/>
      {kind !== 'return' && <label className="field"><span>{kind === 'vaccine' ? 'Vaccine' : 'For'}</span><select value={topic} onChange={e => setTopic(e.target.value)}>
        {TOPICS[kind].map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></label>}
      <label className="field"><span>The doctor’s date</span><input type="date" required min={shiftDay(today, 1)} max={shiftDay(today, 730)} value={due} onChange={e => setDue(e.target.value)}/></label>
      {kind === 'long-term' && <label className="field"><span>Then again</span><select value={every} onChange={e => setEvery(e.target.value)}>
        <option value="">Only this once</option>{[1, 3, 6, 12].map(n => <option key={n} value={n}>{n === 1 ? 'Every month' : 'Every ' + n + ' months'}</option>)}</select></label>}
    </div>
    <div className="care-quick"><span className="muted">From today:</span>{WHEN.map(([name, days]) =>
      <button type="button" key={days} className="btn quiet sm" aria-pressed={due === shiftDay(today, days)} onClick={() => setDue(shiftDay(today, days))}>{name}</button>)}</div>
    <button className="btn primary sm" disabled={busy || !due}>{busy ? 'Saving…' : 'Save reminder'}</button>
  </form>
}

function LabForm({visits, busy, save}: {visits: Visit[], busy: boolean, save: (visit: number, test: string) => void}) {
  const [visit, setVisit] = useState(visits[0].appointment.id)
  const [test, setTest] = useState(TESTS[0])
  return <form className="care-form" onSubmit={e => { e.preventDefault(); save(visit, test) }}>
    <div className="care-fields"><VisitPick visits={visits} value={visit} onChange={setVisit}/>
      <label className="field"><span>Test</span><select value={test} onChange={e => setTest(e.target.value)}>{TESTS.map(name => <option key={name}>{name}</option>)}</select></label></div>
    <button className="btn primary sm" disabled={busy}>{busy ? 'Saving…' : 'Add test'}</button>
  </form>
}
