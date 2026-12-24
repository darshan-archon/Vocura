import {FormEvent, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import SelfService from './SelfService'

// Online identity check beside the call: find an existing record or start a registration, then confirm with the
// six-digit code sent to the contact on file. A verified record can be linked to the live call, or, with no call,
// used to see and book appointments directly. Ticket state lives in sessionStorage so a reload keeps the request.
type Mode = 'lookup' | 'register'
type Ticket = {id: string, token: string, mode: Mode, state: string, patient?: number, bound?: string}
type CallAccess = {call: string, secret: string}
const storage = 'vocura.registry'

export function registryTicket(): Ticket | null {
  try { return JSON.parse(sessionStorage.getItem(storage) || 'null') } catch { return null }
}
function save(t: Ticket | null) {
  if (t) sessionStorage.setItem(storage, JSON.stringify(t))
  else sessionStorage.removeItem(storage)
}
export function releaseRegistry(call: string) { if (registryTicket()?.bound === call) save(null) }
export function admissionIdentity() {
  const t = registryTicket()
  if (!t || t.bound || t.state === 'closed') return {}
  return t.state === 'verified' ? {registry_ref: t.id, registry_token: t.token} : {registry_mode: t.mode}
}
export function markLinked(call: string) {
  const t = registryTicket()
  if (t?.state === 'verified') save({...t, bound: call})
}
async function request(t: Ticket, suffix = '', body?: unknown) {
  const response = await fetch('/api/registry/requests/' + t.id + suffix, {method: body ? 'POST' : 'GET', cache: 'no-store',
    headers: {'X-Registry-Token': t.token, 'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined})
  if (!response.ok) throw Error(response.status === 404 ? 'That request has expired. Start again.' :
    response.status === 429 ? 'Too many attempts. Wait a few minutes or ask reception.' :
    response.status === 409 ? 'This call already has a patient workflow. Start a new call to continue.' : 'Check the details and try again.')
  return response.json()
}

export default function Identify({callAccess, voiceMode, hindi}: {callAccess: CallAccess | null, voiceMode: Mode | null, hindi: boolean}) {
  const [ticket, setTicket] = useState<Ticket | null>(registryTicket)
  const [mode, setMode] = useState<Mode>('lookup')
  const [open, setOpen] = useState(() => Boolean(registryTicket()))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [delivery, setDelivery] = useState('')
  useEffect(() => { void fetch('/api/registry/delivery').then(r => r.json()).then(v => setDelivery(v.channel)).catch(() => {}) }, [])
  function update(t: Ticket | null) { save(t); setTicket(t) }
  useEffect(() => {
    const current = registryTicket()
    if (!callAccess && current?.bound) { update(null); return }
    setTicket(current)
  }, [callAccess])
  // When the receptionist starts a lookup or registration by voice, open this panel on the matching form.
  useEffect(() => {
    if (!voiceMode) return
    setMode(voiceMode); setOpen(true)
    document.getElementById('patient-identity')?.scrollIntoView({block: 'nearest', behavior: 'smooth'})
  }, [voiceMode])
  useEffect(() => {
    if (!ticket || ticket.bound || ticket.state === 'closed') return
    let stopped = false
    const timer = setInterval(async () => {
      try {
        const info = await request(ticket)
        if (!stopped && registryTicket()?.id === ticket.id && info.state !== ticket.state && registryTicket()?.state === ticket.state)
          update({...ticket, ...info})
      } catch (err) {
        if (!stopped && (err as Error).message.includes('expired') && registryTicket()?.id === ticket.id) update({...ticket, state: 'closed'})
      }
    }, 3500)
    return () => { stopped = true; clearInterval(timer) }
  }, [ticket])

  async function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setError(''); setBusy(true)
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    const t: Ticket = {id: crypto.randomUUID(), token: crypto.randomUUID().replaceAll('-', '') + crypto.randomUUID().replaceAll('-', ''), mode, state: 'waiting'}
    try {
      const result = await request(t, '/start', {...fields, mode, patient_number: fields.patient_number || null, call: callAccess?.call, call_secret: callAccess?.secret})
      update({...t, ...result})
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  async function connect(t: Ticket) {
    if (callAccess && !t.bound) {
      await request(t, '/bind', callAccess)
      update({...t, bound: callAccess.call})
    }
  }
  async function verify(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!ticket) return
    setError(''); setBusy(true)
    try {
      const result = await request(ticket, '/verify', {code: new FormData(e.currentTarget).get('code')})
      if (result.state === 'invalid') { setError('That code did not match. Check it, or ask reception for help.'); return }
      const t = {...ticket, ...result}
      update(t)
      if (t.state === 'verified') await connect(t)
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  const stepOf = !ticket ? 1 : ticket.state === 'verified' ? 3 : 2
  return <section id="patient-identity" className={'identify' + (open ? ' open' : '')} aria-labelledby="identify-title">
    <h2 className="identify-h"><button type="button" className="identify-toggle" aria-expanded={open} aria-controls="identify-body" onClick={() => setOpen(v => !v)}>
      <span className="identify-icon"><Icon name="shield"/></span>
      <span><span className="identify-title" id="identify-title">{hindi ? 'पहले से मरीज हैं? ऑनलाइन पहचान करें' : 'Already a patient? Verify online'}</span>
        <small>{ticket?.state === 'verified' ? (hindi ? 'पहचान सत्यापित' : 'Identity verified') : hindi ? 'रिकॉर्ड खोजें या नया पंजीकरण करें' : 'Find your record or register, then confirm with a code'}</small></span>
      <Icon name="down" className="chev"/>
    </button></h2>
    {open && <div className="identify-body" id="identify-body" lang="en">
      <ol className="mini-steps" aria-label="Progress">
        {['Your details', 'Code', 'Verified'].map((label, i) => <li key={label} className={i + 1 < stepOf ? 'done' : i + 1 === stepOf ? 'now' : ''} aria-current={i + 1 === stepOf ? 'step' : undefined}>{label}</li>)}
      </ol>
      {!ticket ? <form onSubmit={start} className="stack">
        <div className="seg" role="radiogroup" aria-label="Patient workflow">
          <label><input type="radio" name="wf" checked={mode === 'lookup'} onChange={() => setMode('lookup')}/><span>Find my record</span></label>
          <label><input type="radio" name="wf" checked={mode === 'register'} onChange={() => setMode('register')}/><span>Register as new</span></label>
        </div>
        <label className="field"><span>Full name</span><input name="full_name" autoComplete="name" required minLength={2} maxLength={100}/></label>
        <label className="field"><span>Date of birth</span><input name="birth_date" type="date" required/></label>
        {mode === 'lookup' ? <label className="field"><span>Patient number <small>optional</small></span><input name="patient_number" inputMode="numeric" pattern="[0-9]{1,14}"/></label>
          : <label className="field"><span>Contact email</span><input name="email" type="email" required maxLength={254}/></label>}
        <button className="btn primary" disabled={busy}>{mode === 'lookup' ? 'Find my record' : 'Start registration'}</button>
      </form> : <div className="stack">
        <p className="req">Request <code style={{overflowWrap: 'anywhere'}}>{ticket.id}</code></p>
        {ticket.state === 'review' ? <p className="notice warn" role="status"><Icon name="clock"/>Reception is reviewing your registration. Keep this page open; it updates by itself.</p> :
         ticket.state === 'closed' ? <p className="notice bad" role="status"><Icon name="alert"/>This request has closed. Start again or ask reception.</p> :
         ticket.state === 'verified' ? <><p className="notice ok" role="status"><Icon name="check"/>Identity verified. Patient number <b className="ref">{ticket.patient}</b></p>
          {callAccess && !ticket.bound ? <button className="btn primary" onClick={() => connect(ticket).catch(err => setError(err.message))}>Use this record on my call</button>
            : <p className="slip-hint">{ticket.bound ? 'Your verified record is linked to this call.' : 'Start a call to use this record, or book below.'}</p>}</> :
        <form onSubmit={verify} className="stack">
          <p className="slip-hint">{ticket.mode === 'lookup' ? 'If your details match, a six-digit code goes to the contact on file.' : 'A six-digit code goes to the email you gave.'} {delivery === 'demo' ? 'If the code does not arrive, reception can read it to you.' : ''}</p>
          <label className="field"><span>Verification code</span><input className="code-input num" name="code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required placeholder="000000"/></label>
          <button className="btn primary" disabled={busy}>Verify identity</button>
        </form>}
        {!ticket.bound && <button type="button" className="btn quiet sm" onClick={() => { update(null); setError('') }}>Start again</button>}
      </div>}
      {ticket?.state === 'verified' && !ticket.bound && !callAccess && <SelfService key={ticket.id} id={ticket.id} token={ticket.token}/>}
      {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
    </div>}
  </section>
}
