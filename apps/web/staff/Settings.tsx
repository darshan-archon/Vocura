import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {stamp} from '../lib/time'
import {act, usePoll} from './poll'
import {Note, Panel, Safe} from './parts'
import {Closures, Guides} from './admin'
import {MessageSwitches} from './Messages'
import {linkWords, type Desk} from './Console'

export const hospitalSite = () => location.protocol + '//' + location.hostname + ':8100'

type Operations = {
  coverage?: {recentDeskAccounts: number, oldestUrgentSeconds: number | null, urgentWithoutDeskPoll: boolean, unconfirmedChanges: number},
  handoffs?: {urgentUnconfirmed: number, urgentFollowUp: number, screeningReview: number}, workerRestarts: number, leading: boolean,
  pendingPages: number, pageAfter: number, joinSeconds: number, graceSeconds: number, absentSeconds: number, localLogin: boolean}

const people = (n: number) => n === 1 ? '1 person' : n + ' people'
const wait = (s: number) => s < 90 ? s + ' seconds' : Math.round(s / 60) + ' minutes'

export default function Settings({desk}: {desk: Desk}) {
  const connected = Boolean(desk.link?.connected)
  return <div className="view settings-view">
    <header className="view-head"><div><h1>Settings</h1><p className="lede">Check that everything is working, and choose what happens by itself.</p></div></header>
    <div className="split">
      <div className="col"><Working desk={desk}/><Urgent desk={desk}/><PublicAnswers/></div>
      <div className="col"><Safe>{connected ? <MessageSwitches/> : <Guides/>}</Safe><Screens connected={connected}/>{!connected && <Closures/>}</div>
    </div>
  </div>
}

type ProviderStatus = {
  configured: boolean, enabled: boolean, requested?: boolean, model?: string, policy?: string,
  available?: boolean, mock?: boolean, can_disable?: boolean, live_validated?: boolean,
  attempts?: number, breaker?: string, shared?: {
    breaker: string, requests?: number, failed?: number, validated?: number, timeouts?: number,
    rate_limits?: number, remaining_micro_usd?: number, reserved_micro_usd?: number,
    last_live_answer?: string, reservation_ms_p50_p95_p99?: number[],
    usage?: {known_tokens?: number, active: number, expired: number}[]}
}

function PublicAnswers() {
  const runtime = usePoll<{groq?: ProviderStatus, model: string}>('/api/staff/runtime', 15000)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const g = runtime.data?.groq
  const s = g?.shared
  const pause = async () => {
    if (busy || !window.confirm('Stop optional Groq answers for every desk? Local reception stays available. An administrator will need to restore Groq.')) return
    setBusy(true)
    try {
      await act('/api/staff/runtime/groq/disable', {})
      setMessage('Stop recorded. Local reception remains available.')
      runtime.refresh()
    } catch { setMessage('Could not verify the stop. Contact the administrator.') }
    finally { setBusy(false) }
  }
  const state = runtime.error || !g ? 'Unknown' : !g.enabled ? (s?.breaker === 'disabled' ? 'Paused' : 'Off')
    : g.mock ? 'Simulation' : !g.available ? 'Unavailable' : !g.live_validated ? 'Unverified' : 'Previously validated'
  const rows = s?.usage ?? []
  // Staff never need these numbers, so they stay folded for whoever looks after the system.
  return <Panel title="Language model">
    <details className="older"><summary>For the technical team</summary><ul className="settings-list">
      <Row title="Local reception">{runtime.error ? 'Status unavailable' : runtime.data?.model ?? 'Checking…'}</Row>
      <Row title="Groq" state={['', state]}>
        {runtime.error ? 'Could not refresh provider information.' : g?.configured
          ? `${g.model} · ${g.policy ?? 'check configuration'}` : g?.requested ? 'Activation incomplete.' : 'Optional external wording is off.'}
      </Row>
      {g?.configured && !runtime.error && <>
        <Row title="Shared control">{s?.breaker ?? 'Unknown'} · Local circuit {g.breaker ?? 'unknown'} · {g.attempts ?? 0} attempts on this server</Row>
        {s?.requests !== undefined && <>
          <Row title="Usage across servers">{s.requests} reserved · {s.validated} answers validated · {s.failed} failed · {s.timeouts} timed out · {s.rate_limits} rate limited</Row>
          <Row title="Budget in USD">Allocated {((s.reserved_micro_usd ?? 0)/1e6).toFixed(6)} · Remaining {((s.remaining_micro_usd ?? 0)/1e6).toFixed(6)} · {rows.reduce((n,r)=>n+(r.known_tokens ?? 0),0)} reported tokens</Row>
          <Row title="Reservations">{rows.reduce((n,r)=>n+r.active,0)} active · {rows.reduce((n,r)=>n+r.expired,0)} expired
            {s.reservation_ms_p50_p95_p99 && ' · Median / 95th / 99th percentile ' + s.reservation_ms_p50_p95_p99.join(' / ') + ' ms'}</Row>
          <Row title="Last validated live answer">{s.last_live_answer ? stamp(s.last_live_answer) : 'None recorded'}</Row>
        </>}
        {g.enabled && g.can_disable && <Row title="Stop external answers" action={<button className="btn" disabled={busy} onClick={pause}>{busy ? 'Stopping…' : 'Pause Groq'}</button>}>Applies to every server on this database.</Row>}
      </>}
    </ul></details>
    {message && <p role="status">{message}</p>}
  </Panel>
}

function Row({title, children, state, action}: {title: string, children?: React.ReactNode, state?: ['live' | 'wait' | 'alert' | '', string], action?: React.ReactNode}) {
  return <li><div><b>{title}</b>{children && <span>{children}</span>}</div>{state && <span className={'tag ' + state[0]}>{state[1]}</span>}{action}</li>
}

// Is everything working? One line per thing a call depends on, then anything a person still has to do.
function Working({desk}: {desk: Desk}) {
  const ops = usePoll<Operations>('/api/staff/operations', 15000)
  const system = usePoll<{voiceWorker: boolean, livekit: boolean, hospital: boolean}>('/api/staff/system', 30000)
  const o = ops.data, s = system.data, words = linkWords(desk.link)
  const works = (ok: boolean | undefined): ['live' | 'wait' | 'alert', string] => ok === undefined || system.error ? ['wait', 'Unknown'] : ok ? ['live', 'Working'] : ['alert', 'Not working']
  return <Panel title="Is everything working?">
    {(ops.error || system.error) && <p className="notice warn" role="status"><Icon name="refresh"/>{ops.error || system.error}</p>}
    {o?.coverage?.urgentWithoutDeskPoll && <p className="notice bad" role="alert"><Icon name="alert"/>An urgent caller is waiting and no desk is open. Contact the backup desk now.</p>}
    <ul className="settings-list">
      <Row title="Automated receptionist" state={works(s?.voiceWorker)}>Answers calls and talks to callers.</Row>
      <Row title="Call sound" state={works(s?.livekit)}>Carries the voices between callers, the receptionist and this desk.</Row>
      <Row title="Hospital records" state={!desk.link?.connected ? ['', 'Not connected'] : words?.tone === 'bad' ? ['alert', words.text] : works(s?.hospital)}>
        {words && words.tone !== 'ok' ? words.more : 'Patients, appointments and doctors’ hours.'}</Row>
      {o && <Row title="Desks open now" state={o.coverage ? [o.coverage.recentDeskAccounts ? 'live' : 'wait', people(o.coverage.recentDeskAccounts)] : ['wait', 'Unknown']}>Signed in and watching for callers.</Row>}
      {o?.coverage && o.coverage.unconfirmedChanges > 0 && <Row title="Appointment changes to check" state={['wait', String(o.coverage.unconfirmedChanges)]}>The hospital did not confirm these. Check the record before repeating a change.</Row>}
      {o?.handoffs && o.handoffs.urgentUnconfirmed > 0 && <Row title="Urgent callers not yet spoken to" state={['alert', String(o.handoffs.urgentUnconfirmed)]}>Counted until staff confirm they can hear each other.</Row>}
      {o?.handoffs && o.handoffs.urgentFollowUp > 0 && <Row title="Urgent calls that ended early" state={['wait', String(o.handoffs.urgentFollowUp)]}>They are on Home, waiting for someone to check on the caller.</Row>}
      {o?.handoffs && o.handoffs.screeningReview > 0 && <Row title="Calls the safety check could not finish" state={['wait', String(o.handoffs.screeningReview)]}>These callers were passed to staff instead.</Row>}
      {o?.localLogin && <Row title="Sign-in" state={['wait', 'No passwords']}>This is a demo. Anyone who can open this page can sign in.</Row>}
    </ul>
    <p className="muted hint">Working means the service answers. Make a test call to be sure you can hear and be heard.</p>
  </Panel>
}

// How an urgent caller reaches a person, in the order it happens.
function Urgent({desk}: {desk: Desk}) {
  const o = usePoll<Operations>('/api/staff/operations', 60000).data
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function test() {
    try { await act('/api/staff/pager/test'); setNote({ok: true, text: 'Test sent. Check that the phone received it.'}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="When a caller is urgent">
    <ol className="settings-list steps">
      <Row title="The caller hears to dial 112">The receptionist says it at once and keeps the line open.</Row>
      <Row title="Every open desk rings">Turn ringing on or off for this computer from your name, bottom left.</Row>
      <Row title="Staff phones are alerted" state={desk.phones ? undefined : [desk.phones == null ? 'wait' : '', desk.phones == null ? 'Unknown' : 'Not set up']}
        action={desk.phones ? <button className="btn sm" onClick={() => void test()}><Icon name="send"/>Send a test</button> : undefined}>
        {desk.phones && o ? 'If nobody answers within ' + wait(o.pageAfter) + '.' : 'Until this is set up, someone has to be at a desk.'}</Row>
      {o && <Row title="If staff accept but cannot connect">The caller goes back to every desk after {wait(o.joinSeconds)}.</Row>}
    </ol>
    <Note value={note}/>
  </Panel>
}

function Screens({connected}: {connected: boolean}) {
  return <Panel title="Other screens">
    <ul className="settings-list">
      <Row title="Patient call page" action={<a className="btn sm" href="/" target="_blank" rel="noreferrer">Open</a>}>What patients see when they call.</Row>
      <Row title="Wall screen" action={<a className="btn sm" href="/wall" target="_blank" rel="noreferrer">Open</a>}>For a TV at the nursing station. It turns red for urgent callers.</Row>
      {connected && <Row title="Hospital records" action={<a className="btn sm" href={hospitalSite()} target="_blank" rel="noreferrer">Open</a>}>The hospital’s own system, where patients and visits are kept.</Row>}
    </ul>
  </Panel>
}
