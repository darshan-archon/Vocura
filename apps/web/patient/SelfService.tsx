import {useEffect, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDay, slotTime} from '../lib/time'

// A verified patient's own schedule, without a call: open times for the chosen clinic, the waitlist, an offered
// opening, and once booked the visit's preparation guide plus report and bill status.
type Offer = {clinic: string, doctor: string, id: number, slot: string, expires: string}
type Visit = {reminder_due: boolean, slot: string, clinic: string, doctor: string, visit_type: string, documents: string, preparation: string, location: string}
type Schedule = {callback?: string | null, visit?: Visit, slots?: string[], offer?: Offer, waiting?: boolean, message?: string}
type Record = {source: string, status: string | null, updated_at: string | null, unavailable: boolean}
const deadline = (s: string) => new Date(s).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'})

function Status({ticket, token, kind}: {ticket: string, token: string, kind: 'report' | 'billing'}) {
  const [result, setResult] = useState<Record | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function check() {
    setBusy(true); setError('')
    try {
      const response = await fetch('/api/registry/requests/' + ticket + '/records/' + kind, {headers: {'X-Registry-Token': token}, cache: 'no-store'})
      if (!response.ok) throw Error()
      setResult(await response.json())
    } catch { setResult(null); setError('Could not check right now. Verify again and retry.') } finally { setBusy(false) }
  }
  return <div className="status-check">
    <div><b>{kind === 'report' ? 'Report' : 'Bill'}</b>{result ? <span>{result.status || 'No verified status yet'}{result.unavailable && ' (last known)'}</span> : <span className="muted">Not checked</span>}
      {result?.updated_at && <small>Updated {deadline(result.updated_at)}</small>}</div>
    <button className="btn sm" disabled={busy} onClick={check}>{busy ? 'Checking…' : 'Check ' + (kind === 'report' ? 'report' : 'bill')}</button>
    {error && <p className="notice bad" role="alert">{error}</p>}
  </div>
}

export default function SelfService({id, token}: {id: string, token: string}) {
  const [clinics, setClinics] = useState<{id: string, label: string}[]>([])
  const [clinic, setClinic] = useState('general')
  const [visitType, setVisitType] = useState('General visit')
  const [day, setDay] = useState('')
  const [period, setPeriod] = useState('any')
  const [state, setState] = useState<Schedule>({})
  const [reminders,setReminders]=useState(()=> {
    try{return localStorage.getItem('vocura.reminders')!=='off'}catch{return true}
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const version = useRef(0)
  const active = useRef(false)
  useEffect(() => { fetch('/api/clinics').then(r => r.json()).then(setClinics).catch(() => {}) }, [])
  async function send(action = 'view', slot?: string, offer?: number) {
    if (active.current && action === 'view') return
    const current = ++version.current
    active.current = true
    if (action !== 'view') setBusy(true)
    try {
      const r = await fetch('/api/registry/requests/' + id + '/appointments', {method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Registry-Token': token},
        body: JSON.stringify({action, clinic, visit_type: visitType, day: day || null, period, slot, offer})})
      if (!r.ok) throw Error(r.status === 409 ? 'That time was just taken. Pick another.' : 'Your schedule is unavailable. Verify again and retry.')
      const result = await r.json()
      if (current === version.current) { setState(result); setError('') }
    } catch (e) { if (current === version.current) { setError((e as Error).message); setState({}) } }
    finally { if (current === version.current) { active.current = false; setBusy(false) } }
  }
  useEffect(() => {
    setState({}); setError(''); setBusy(false); active.current = false
    void send()
    const timer = setInterval(() => void send(), 5000)
    return () => { version.current++; clearInterval(timer) }
  }, [id, token, clinic, day, period, visitType])

  return <section className="self" aria-labelledby="self-title">
    <h3 id="self-title">Your appointments</h3>
    {state.message && <p className="notice ok" role="status"><Icon name="check"/>{state.message}</p>}
    {!state.message && <fieldset disabled={busy} className="stack">
      <div className="pair">
        <label className="field"><span>Clinic</span><select value={clinic} onChange={e => setClinic(e.target.value)}>{clinics.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
        <label className="field"><span>Visit type</span><select value={visitType} onChange={e => setVisitType(e.target.value)}>{['General visit', 'New visit', 'Follow-up', 'referral'].map(v => <option key={v} value={v}>{v === 'referral' ? 'Referral' : v}</option>)}</select></label>
      </div>
      <div className="pair">
        <label className="field"><span>Day</span><input type="date" value={day} onChange={e => setDay(e.target.value)}/></label>
        <label className="field"><span>Time of day</span><select value={period} onChange={e => setPeriod(e.target.value)}><option value="any">Any time</option><option value="morning">Morning</option><option value="afternoon">Afternoon</option></select></label>
      </div>
      {state.slots && state.slots.length > 0 && <div className="slot-grid" role="group" aria-label="Open times">
        {state.slots.map(s => <button key={s} className="slot" onClick={() => void send('book', s)} aria-label={'Book ' + slotDay(s) + ' ' + slotTime(s)}>
          <b className="num">{slotTime(s)}</b><span>{slotDay(s)}</span></button>)}
      </div>}
      {state.slots?.length === 0 && <p className="slip-hint">No open times match. Try another day, or join the waitlist.</p>}
      {state.offer ? <div className="notice warn" role="status"><Icon name="bell"/><div>
          <p><b>An opening came up:</b> {state.offer.clinic}, {state.offer.doctor}, {slotDay(state.offer.slot)} at {slotTime(state.offer.slot)}. Hold until {deadline(state.offer.expires)}.</p>
          <div className="row"><button className="btn go sm" onClick={() => void send('accept', undefined, state.offer!.id)}>Accept offer</button>
          <button className="btn sm" onClick={() => void send('decline', undefined, state.offer!.id)}>Decline offer</button></div></div></div>
        : state.waiting ? <p className="notice" role="status"><Icon name="clock"/>You are on the waitlist. An opening will appear here.</p>
        : state.slots && <button className="btn sm" onClick={() => void send('join')}>Join the waitlist for these choices</button>}
    </fieldset>}
    {state.visit && <article className="visit-card">
      <h4>{reminders && state.visit.reminder_due ? 'Reminder: your visit is soon' : 'Your visit'}</h4>
      <label className="v4-pref"><input type="checkbox" checked={reminders} onChange={e=>{
        setReminders(e.target.checked)
        try{localStorage.setItem('vocura.reminders',e.target.checked?'on':'off')}catch{/* session only */}
      }}/>Show visit reminders here on this device</label>
      <p className="when big"><b className="num">{slotTime(state.visit.slot)}</b><span>{slotDay(state.visit.slot)} · {state.visit.clinic}, {state.visit.doctor}</span></p>
      <dl><div><dt>Bring</dt><dd>{state.visit.documents}</dd></div><div><dt>Before you come</dt><dd>{state.visit.preparation}</dd></div>
        <div><dt>Where to check in</dt><dd>{state.visit.location}</dd></div>{state.callback && <div><dt>Callback</dt><dd>{state.callback}</dd></div>}</dl>
      <Status ticket={id} token={token} kind="report"/><Status ticket={id} token={token} kind="billing"/>
    </article>}
    {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
  </section>
}
