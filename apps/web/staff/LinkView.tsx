import {Icon} from '../ui/Icons'
import {clock, stamp} from '../lib/time'
import {useLive, type Caller} from './data'
import {usePoll} from './poll'
import type {Today} from './hospital'
import {Empty, Panel, Person} from './parts'
import type {Desk} from './Console'

type Request = {at: string, action: string, method: string, path: string, outcome: string, status: number | null, ms: number,
  call: string | null, patient: Caller}
type Link = {connected: boolean, enabled?: boolean, problem?: string | null, syncedAt?: string | null,
  feed?: {polls: number, last: string | null, problem: string | null}, today?: Today | null, requests?: Request[]}

// What Vocura is allowed to do in the hospital system, in the order a call usually needs them.
const ALLOWED: [string, string][] = [
  ['Read departments, doctors and open slots', 'To offer real times'],
  ['Look up a phone number, check a date of birth', 'To know who is calling'],
  ['Register a new patient', 'For first-time callers'],
  ['Book, move and cancel appointments', 'Always after the caller confirms'],
  ['Read bill and report status', 'Only for a verified caller'],
  ['Send SMS through the hospital', 'Confirmations, codes and approved follow-ups'],
]

export const hospitalSite = () => location.protocol + '//' + location.hostname + ':8100'

export default function LinkView({desk}: {desk: Desk}) {
  const {setTimeline} = useLive()
  const link = usePoll<Link>('/api/staff/desk/link', 2000)
  const data = link.data
  const state = !data ? null : !data.connected ? 'off' : data.enabled === false ? 'paused' : data.problem || data.feed?.problem ? 'trouble' : 'ok'
  const words: Record<string, [string, string]> = {
    ok: ['Connected', 'Vocura reads and books straight in the hospital\'s system, and sees every change the front desk makes within seconds.'],
    paused: ['Switched off by the hospital', 'Vocura tells callers it cannot book right now and offers a person. Turn it back on in the hospital\'s front office.'],
    trouble: ['Connected, with a problem', data?.problem || data?.feed?.problem || ''],
    off: ['No hospital system connected', 'Vocura is keeping its own bookings. Set HOSPITAL_API_URL and HOSPITAL_API_KEY to connect one.'],
  }
  return <div className="view">
    <header className="view-head"><div><h1>Hospital link</h1><p className="lede">How Vocura works with Nivara Hospital's own system, and everything it asked for.</p></div>
      {desk.link?.connected && <a className="btn" href={hospitalSite()} target="_blank" rel="noreferrer"><Icon name="hospital"/>Open the hospital's front office</a>}</header>
    {link.error && <p className="notice warn" role="alert"><Icon name="alert"/>{link.error}</p>}
    {!data ? <p className="muted" role="status">Checking the connection…</p> : <>
      <section className={'link-state ' + state} aria-label="Connection">
        <span className="link-badge" aria-hidden="true"><Icon name={state === 'ok' ? 'link' : 'alert'}/></span>
        <div><h2>{words[state!][0]}</h2><p>{words[state!][1]}</p>
          {data.connected && <p className="link-meta">
            {data.syncedAt && <span>Doctors and slots synced {stamp(data.syncedAt)}</span>}
            {data.feed?.last && <span>Watching for front-desk changes, last checked {clock(data.feed.last)}</span>}</p>}</div>
      </section>

      <section className="panel how" aria-labelledby="how-title">
        <h2 id="how-title" className="sr">How the connection works</h2>
        <ol className="flow">
          <li><span className="flow-icon caller"><Icon name="phone"/></span><b>Caller</b><small>Speaks English or Hindi</small></li>
          <li className="flow-arrow" aria-hidden="true"><span>voice</span></li>
          <li><span className="flow-icon ai"><Icon name="wave"/></span><b>Vocura</b><small>Understands the request, asks only what is needed</small></li>
          <li className="flow-arrow" aria-hidden="true"><span>hospital API, with its key</span></li>
          <li><span className="flow-icon hos"><Icon name="hospital"/></span><b>Nivara Hospital system</b><small>Patients, doctors, slots, bookings, bills, SMS</small></li>
          <li className="flow-arrow back" aria-hidden="true"><span>front-desk changes, every 2 seconds</span></li>
          <li><span className="flow-icon staff"><Icon name="desk"/></span><b>This desk</b><small>Sees both sides live</small></li>
        </ol>
        <p className="how-note">The hospital's system stays the record. Vocura asks it each time, only for the caller on the line, and keeps just the patient's ID and name to follow up.</p>
      </section>

      <div className="split wide-left">
        <Panel title="What Vocura asked the hospital" aside={<span className="muted">Newest first, updates live</span>}>
          {data.requests?.length ? <table className="table reqlog">
            <thead><tr><th scope="col">Time</th><th scope="col">Request</th><th scope="col">For</th><th scope="col">Result</th></tr></thead>
            <tbody>{data.requests.map((r, i) => <tr key={r.at + i} className={r.outcome === 'ok' ? '' : 'bad'}>
              <td className="num">{clock(r.at)}</td>
              <td><b>{r.action}</b><small className="sub"><code>{r.method} {r.path}</code></small></td>
              <td>{r.patient ? <Person who={r.patient}/> : r.call ? <span className="muted">Caller</span> : <span className="muted">Sync</span>}
                {r.call && <button className="linkish sub" onClick={() => setTimeline(r.call!)}>Call details</button>}</td>
              <td>{r.outcome === 'ok' ? <span className="tag live">Done</span> : <span className="tag alert">{r.outcome}</span>}<small className="sub num">{r.ms} ms</small></td>
            </tr>)}</tbody></table>
            : <Empty icon="link" title="No requests yet">Start a call on the call page; each thing Vocura asks the hospital appears here as it happens.</Empty>}
        </Panel>
        <div className="col">
          {data.today && <Panel title="Vocura at the hospital today">
            <dl className="mini-stats">
              <div><dt>Appointments booked</dt><dd className="num">{data.today.booked_by_voice}<small>of {data.today.booked_by_voice + data.today.booked_at_desk}</small></dd></div>
              <div><dt>Patients registered</dt><dd className="num">{data.today.registered_by_voice}</dd></div>
              <div><dt>SMS sent</dt><dd className="num">{data.today.messages_by_voice}</dd></div>
            </dl>
          </Panel>}
          <Panel title="What Vocura may do">
            <ul className="allowed">{ALLOWED.map(([what, why]) => <li key={what}><Icon name="check"/><div><b>{what}</b><span>{why}</span></div></li>)}</ul>
            <p className="muted small">It cannot see clinical notes, change bills or delete records. The hospital can switch it off at any time.</p>
          </Panel>
        </div>
      </div>
    </>}
  </div>
}
