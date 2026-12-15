import {FormEvent, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {stamp} from '../lib/time'
import {useLive} from './data'
import {Empty, Panel} from './parts'

async function send(url: string, method: string, body?: unknown) {
  const response = await fetch(url, {method, cache: 'no-store', headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)})
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw Error(typeof data.detail === 'string' ? data.detail : 'Check the details and try again.')
  }
  return response.json()
}
function Note({value}: {value: {ok: boolean, text: string} | null}) {
  if (!value) return null
  return <p className={'notice ' + (value.ok ? 'ok' : 'bad')} role={value.ok ? 'status' : 'alert'}><Icon name={value.ok ? 'check' : 'alert'}/>{value.text}</p>
}
type Result = {ok: boolean, text: string} | null

// ---------------------------------------------------------------- Visit desk
type Callback = {reference: string, requested_at: string, owner: string, outcome: string | null, closed_by: string | null, closed_at: string | null}
const OUTCOMES = ['Reached patient', 'Left message', 'Unable to reach patient', 'Referred to reception']
export function VisitDesk() {
  const {user} = useLive()
  const [requests, setRequests] = useState<Callback[] | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState<Result>(null)
  const [record, setRecord] = useState<Result>(null)
  const [kind, setKind] = useState<'billing' | 'report'>('billing')
  async function load() {
    try { setRequests(await send('/api/staff/followups', 'GET')); setError('') } catch { setError('Callback requests are unavailable. Retry in a moment.') }
  }
  useEffect(() => { void load(); const timer = setInterval(load, 10000); return () => clearInterval(timer) }, [])
  async function close(event: FormEvent<HTMLFormElement>, reference: string) {
    event.preventDefault()
    try { await send('/api/staff/visits/' + encodeURIComponent(reference) + '/callback/close', 'POST', {outcome: new FormData(event.currentTarget).get('outcome')}); await load() }
    catch { setError('Could not close the callback. Refresh and retry.') }
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const {reference, ...fields} = Object.fromEntries(new FormData(event.currentTarget))
    try { await send('/api/staff/bookings/' + encodeURIComponent(String(reference).trim().toUpperCase()) + '/visit', 'PUT', fields); setSaved({ok: true, text: 'Visit status saved for ' + String(reference).toUpperCase() + '. Callers hear it on their next call.'}) }
    catch { setSaved({ok: false, text: 'Check the booking reference. Only active bookings can be updated.'}) }
  }
  async function saveRecord(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const ref = String(data.get('reference')).trim().toUpperCase()
    try { await send('/api/staff/visits/' + encodeURIComponent(ref) + '/records', 'POST', {kind, status: data.get('status')}); setRecord({ok: true, text: 'Recorded ' + kind + ' status for ' + ref + '.'}) }
    catch { setRecord({ok: false, text: 'Could not save. Check the appointment reference and retry.'}) }
  }
  const open = (requests ?? []).filter(c => !c.outcome)
  const done = (requests ?? []).filter(c => c.outcome)
  return <div className="view" id="callback-desk">
    <header className="view-head"><div><h1>Visit desk</h1><p className="lede">Callbacks patients asked for, plus the queue, billing and report status Vocura reads out when they call.</p></div></header>
    <div className="split">
      <div className="col">
        <Panel title="Callbacks to make" aside={<button className="btn quiet sm" onClick={() => void load()}><Icon name="refresh"/>Refresh</button>}>
          {error && <p className="notice bad" role="alert">{error}</p>}
          {requests === null ? <p className="muted">Loading…</p> : open.length ? <ul className="cb-list">{open.map(c => <li key={c.reference}>
            <div className="cb-top"><code className="ref">{c.reference}</code><span className="muted">Asked {stamp(c.requested_at)}</span><span className="tag wait">Owner {c.owner}</span></div>
            {(user.username === c.owner || user.role === 'supervisor') ? <form className="inline-form" onSubmit={e => void close(e, c.reference)}>
              <label className="field"><span>Callback outcome</span><select required name="outcome" defaultValue=""><option value="" disabled>Choose what happened</option>{OUTCOMES.map(o => <option key={o}>{o}</option>)}</select></label>
              <button className="btn primary sm">Record outcome and close</button></form>
              : <p className="muted">Assigned to {c.owner}.</p>}
          </li>)}</ul> : <Empty icon="phone" title="No callbacks waiting">When a caller asks the hospital to call back, the request lands here with an owner.</Empty>}
          {done.length > 0 && <details className="done-list"><summary>{done.length} closed callback{done.length === 1 ? '' : 's'}</summary>
            <ul>{done.map(c => <li key={c.reference}><code className="ref">{c.reference}</code><span>{c.outcome}</span><span className="muted">{c.closed_by}{c.closed_at ? ', ' + stamp(c.closed_at) : ''}</span></li>)}</ul></details>}
        </Panel>
      </div>
      <div className="col">
        <Panel title="Update a visit">
          <form className="stack" onSubmit={save}>
            <label className="field"><span>Visit reference</span><input name="reference" required placeholder="e.g. V-BBB975D296" autoComplete="off"/></label>
            <label className="field"><span>Queue status</span><input name="queue_status" required maxLength={140} placeholder="e.g. 3 patients ahead, about 20 minutes"/></label>
            <div className="pair">
              <label className="field"><span>Billing status</span><input name="billing_status" required maxLength={140} placeholder="e.g. Payment due"/></label>
              <label className="field"><span>Report availability</span><input name="report_status" required maxLength={140} placeholder="e.g. Ready tomorrow"/></label>
            </div>
            <button className="btn primary">Save visit status</button>
            <Note value={saved}/>
          </form>
        </Panel>
        <Panel title="Verified record status">
          <form className="stack" onSubmit={saveRecord}>
            <label className="field"><span>Visit reference</span><input required name="reference" autoComplete="off"/></label>
            <div className="pair">
              <label className="field"><span>Record</span><select value={kind} onChange={e => setKind(e.target.value as 'billing' | 'report')}><option value="billing">Billing</option><option value="report">Report</option></select></label>
              <label className="field"><span>Verified status</span><select key={kind} name="status">{(kind === 'billing' ? ['Processing', 'Payment due', 'Settled'] : ['Processing', 'Ready for collection']).map(v => <option key={v}>{v}</option>)}</select></label>
            </div>
            <button className="btn">Save status</button>
            <Note value={record}/>
          </form>
        </Panel>
      </div>
    </div>
  </div>
}

// ---------------------------------------------------------------- Caller verification
type Grant = {id: string, reference: string, actor: string, scope: string}
const SCOPES: Record<string, string> = {view: 'View appointment', reschedule: 'View and reschedule', intake: 'Resume intake and book first visit', visit: 'Manage visit and follow-up', status: 'Read billing and report status'}
function Countdown({until}: {until: number}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  const left = Math.max(0, Math.floor((until - now) / 1000))
  return left ? <span className="num">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} left</span> : <span>Expired</span>
}
export function Verify() {
  const {user} = useLive()
  const supervisor = user.role === 'supervisor'
  const [actor, setActor] = useState('patient')
  const [grants, setGrants] = useState<Grant[]>([])
  const [issued, setIssued] = useState<{patient: number, code: string, until: number} | null>(null)
  const [note, setNote] = useState<Result>(null)
  const [copied, setCopied] = useState(false)
  async function refresh() { try { setGrants(await send('/api/staff/access', 'GET')) } catch { setNote({ok: false, text: 'Unable to load active permissions.'}) } }
  useEffect(() => { void refresh() }, [])
  async function issue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const {patient, code} = await send('/api/staff/access', 'POST', Object.fromEntries(new FormData(event.currentTarget)))
      setIssued({patient, code, until: Date.now() + 10 * 60_000}); setNote(null); setCopied(false)
      await refresh()
    } catch { setIssued(null); setNote({ok: false, text: 'Could not issue a code. Check the reference, the scope and the reviewed records.'}) }
  }
  async function revoke(id: string) {
    try { await send('/api/staff/access/' + id + '/revoke', 'POST'); setNote({ok: true, text: 'Access revoked.'}) } catch { setNote({ok: false, text: 'Revocation failed.'}) }
    await refresh()
  }
  async function form(event: FormEvent<HTMLFormElement>, url: (data: Record<string, FormDataEntryValue>) => string, ok: string, bad: string, body = true) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    try { await send(url(data), 'POST', body ? data : undefined); setNote({ok: true, text: ok}) } catch { setNote({ok: false, text: bad}) }
  }
  return <div className="view">
    <header className="view-head"><div><h1>Caller verification</h1><p className="lede">Check the caller against the hospital record, then give them a one-time code through the verified contact. The code lets Vocura discuss that booking for ten minutes.</p></div></header>
    <div className="split">
      <div className="col">
        <Panel title="Issue a one-time code">
          <form className="stack" onSubmit={issue}>
            <label className="field"><span>Appointment or intake draft reference</span><input name="reference" required autoComplete="off"/></label>
            <div className="seg" role="radiogroup" aria-label="Caller role">
              {[['patient', 'The patient'], ['proxy', 'Someone for them']].map(([value, label]) => <label key={value}><input type="radio" name="actor" value={value} checked={actor === value} onChange={() => { setActor(value); setNote(null) }}/><span>{label}</span></label>)}
            </div>
            <label className="field"><span>Reviewed identity record ID</span><input name="identity_record" required maxLength={80}/></label>
            {actor === 'proxy' && <label className="field"><span>Reviewed consent record ID</span><input name="consent_record" required maxLength={80}/></label>}
            <label className="field"><span>Authorized scope</span><select key={actor} name="scope" defaultValue={actor === 'proxy' ? 'view' : 'reschedule'}>
              {Object.entries(SCOPES).filter(([k]) => actor === 'patient' || k === 'view' || k === 'reschedule').map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <button className="btn primary"><Icon name="key"/>Issue one-time code</button>
          </form>
          {issued && <div className="code-card" data-testid="access-notice" aria-live="polite">
            <div><small>Patient <span className="num">{issued.patient}</span></small><b className="num code">{issued.code.replace(/(\d{3})(?=\d)/g, '$1 ')}</b><small><Countdown until={issued.until}/></small></div>
            <button className="btn sm" onClick={() => { void navigator.clipboard?.writeText(issued.code).then(() => setCopied(true)) }}><Icon name={copied ? 'check' : 'copy'}/>{copied ? 'Copied' : 'Copy code'}</button>
          </div>}
          <Note value={note}/>
        </Panel>
      </div>
      <div className="col">
        <Panel title="Active permissions" aside={<button className="btn quiet sm" onClick={() => void refresh()}><Icon name="refresh"/>Refresh</button>}>
          {grants.length ? <ul className="grants">{grants.map(g => <li key={g.id}><code className="ref">{g.reference}</code><span>{g.actor === 'proxy' ? 'Proxy' : 'Patient'}</span><span className="muted">{SCOPES[g.scope] ?? g.scope}</span>
            <button className="btn quiet sm" onClick={() => void revoke(g.id)}>Revoke access</button></li>)}</ul>
            : <Empty icon="lock" title="No active codes">Issued codes show here until they expire or you revoke them.</Empty>}
        </Panel>
        {supervisor && <Panel title="Supervisor records">
          <details className="disclose"><summary>Link a reviewed patient identity</summary>
            <form className="stack" onSubmit={e => void form(e, () => '/api/staff/identities', 'Patient identity linked.', 'Unable to link this patient and record.')}>
              <label className="field"><span>Booking or draft reference</span><input name="reference" required/></label>
              <label className="field"><span>Verified patient record ID</span><input name="identity_record" required/></label>
              <button className="btn sm">Link patient record</button></form></details>
          <details className="disclose"><summary>Record proxy consent</summary>
            <form className="stack" onSubmit={e => void form(e, () => '/api/staff/consents', 'Consent recorded.', 'Could not record consent.')}>
              <label className="field"><span>Booking reference</span><input name="reference" required/></label>
              <label className="field"><span>Reviewed proxy identity</span><input name="proxy_identity" required/></label>
              <label className="field"><span>Signed consent record</span><input name="record" required/></label>
              <label className="field"><span>Consented scope</span><select name="scope"><option value="view">View</option><option value="reschedule">View and reschedule</option></select></label>
              <button className="btn sm">Record reviewed consent</button></form></details>
          <details className="disclose"><summary>Withdraw consent</summary>
            <form className="stack" onSubmit={e => void form(e, d => '/api/staff/consents/' + encodeURIComponent(String(d.record)) + '/withdraw', 'Consent withdrawn.', 'Could not withdraw consent.', false)}>
              <label className="field"><span>Consent record to withdraw</span><input name="record" required/></label>
              <button className="btn sm danger">Withdraw consent</button></form></details>
        </Panel>}
      </div>
    </div>
  </div>
}

// ---------------------------------------------------------------- Patient registry
type Candidate = {patient_no: number, full_name: string, birth_date: string | null, email: string | null}
type Review = {id: string, mode: string, full_name: string, birth_date: string, email: string, supplied_number: number | null, candidates: Candidate[]}
export function Registry() {
  const {user} = useLive()
  const supervisor = user.role === 'supervisor'
  const [rows, setRows] = useState<Review[] | null>(null)
  const [note, setNote] = useState<Result>(null)
  const [mail, setMail] = useState('')
  async function load() { try { setRows(await send('/api/staff/registry/reviews', 'GET')) } catch (e) { setNote({ok: false, text: (e as Error).message}) } }
  useEffect(() => { void load(); const t = setInterval(load, 8000); return () => clearInterval(t) }, [])
  async function resolve(e: FormEvent<HTMLFormElement>, row: Review) {
    e.preventDefault()
    const fields = new FormData(e.currentTarget)
    const choice = String(fields.get('choice'))
    try {
      await send('/api/staff/registry/reviews/' + row.id, 'POST', {action: choice.startsWith('use-') ? 'existing' : choice,
        patient_number: choice.startsWith('use-') ? Number(choice.slice(4)) : null, note: fields.get('note'), candidates: row.candidates.map(c => c.patient_no)})
      setNote({ok: true, text: 'Review decision saved for ' + row.full_name + '.'}); await load()
    } catch (err) { setNote({ok: false, text: (err as Error).message}) }
  }
  return <div className="view">
    <header className="view-head"><div><h1>Patient registry</h1><p className="lede">Online lookups and registrations that might match more than one record wait here for a person to decide.</p></div></header>
    <Note value={note}/>
    <Panel title="Possible duplicates" aside={<button className="btn quiet sm" onClick={() => void load()}><Icon name="refresh"/>Refresh review queue</button>}>
      {rows === null ? <p className="muted">Loading…</p> : rows.length ? <ul className="reviews">{rows.map(row => <li key={row.id}>
        <form data-request={row.id} onSubmit={e => void resolve(e, row)}>
          <div className="review-who"><b>{row.full_name}</b><span>Born {row.birth_date}</span><span className="tag">{row.mode === 'register' ? 'New registration' : 'Record lookup'}</span>
            <span className="muted">{row.email}{row.supplied_number ? ', gave patient number ' + row.supplied_number : ''}</span></div>
          <table className="table mini"><thead><tr><th scope="col">Existing record</th><th scope="col">Name</th><th scope="col">Born</th><th scope="col">Contact</th></tr></thead>
            <tbody>{row.candidates.map(c => <tr key={c.patient_no}><td className="num">{c.patient_no}</td><td>{c.full_name || 'Name unavailable'}</td><td>{c.birth_date || '—'}</td><td>{c.email || <span className="warn-text">Needs supervisor review</span>}</td></tr>)}</tbody></table>
          <div className="pair">
            <label className="field"><span>Review decision</span><select name="choice" required defaultValue=""><option value="" disabled>Select a decision</option>
              {row.candidates.filter(c => c.email).map(c => <option key={c.patient_no} value={'use-' + c.patient_no}>Use existing patient {c.patient_no}</option>)}
              {row.mode === 'register' && <option value="distinct">Confirmed distinct patient</option>}
              <option value="reject">Close without linking</option></select></label>
            <label className="field"><span>Review evidence</span><input name="note" required minLength={2} maxLength={240} placeholder="What you checked"/></label>
          </div>
          <button className="btn primary sm">Save review decision</button>
        </form></li>)}</ul>
        : <Empty icon="people" title="No requests awaiting review">Clear matches are verified automatically. Only uncertain ones come here.</Empty>}
    </Panel>
    {supervisor && <div className="split">
      <Panel title="Add details to a legacy patient">
        <form className="stack" onSubmit={async e => {
          e.preventDefault(); const f = e.currentTarget
          try { await send('/api/staff/registry/profiles', 'POST', Object.fromEntries(new FormData(f))); setNote({ok: true, text: 'Legacy patient details recorded.'}); f.reset(); await load() }
          catch (err) { setNote({ok: false, text: (err as Error).message}) }
        }}>
          <div className="pair"><label className="field"><span>Existing patient number</span><input name="patient_number" type="number" required min={1}/></label>
            <label className="field"><span>Reviewed birth date</span><input name="birth_date" type="date" required/></label></div>
          <label className="field"><span>Reviewed full name</span><input name="full_name" required/></label>
          <label className="field"><span>Contact email on file</span><input name="email" type="email" required/></label>
          <label className="field"><span>Source record reviewed</span><input name="source" required minLength={2}/></label>
          <button className="btn sm">Save legacy details</button></form>
      </Panel>
      <Panel title="Demo verification mailbox">
        <p className="muted">This demo sends no real email. Read the code a patient would have received, to help them on the phone.</p>
        <form className="stack" onSubmit={async e => {
          e.preventDefault(); setMail('')
          try { const m = await send('/api/staff/registry/demo-mail/' + encodeURIComponent(String(new FormData(e.currentTarget).get('ref')).trim()), 'GET'); setMail(m.recipient + ': ' + m.code) }
          catch (err) { setMail((err as Error).message) }
        }}>
          <label className="field"><span>Verification request reference</span><input name="ref" required onChange={() => setMail('')}/></label>
          <button className="btn sm">Read demo message</button></form>
        {mail && <p className="notice" aria-live="polite"><Icon name="key"/>{mail}</p>}
      </Panel>
    </div>}
  </div>
}
