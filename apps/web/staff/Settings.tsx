import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {act, usePoll} from './poll'
import {Note, Panel, Safe} from './parts'
import {Closures, Guides} from './admin'
import {MessageSwitches} from './Messages'
import {linkWords, type Desk} from './Console'
import {StepList, secs, type AllTimes} from './StepTimes'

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
      <div className="col"><Working desk={desk}/><Safe><Speed/></Safe><Urgent desk={desk}/></div>
      <div className="col">{connected ? <MessageSwitches/> : <Guides/>}<Screens connected={connected}/>{!connected && <Closures/>}</div>
    </div>
  </div>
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

// How long callers wait, and which step they are waiting for.
function Speed() {
  const {data, error} = usePoll<AllTimes>('/api/staff/times', 60000)
  const total = data?.turns.total, staff = data?.staff
  return <Panel title="How long callers wait">
    {error ? <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p> : !data ? <p className="muted" role="status">Loading…</p> : <>
      {total ? <><p>On average an answer starts <b>{secs(total.average)}</b> after the caller stops speaking. Nine out of ten start within <b>{secs(total.slow)}</b>.</p>
        <StepList times={data.turns}/></> : <p className="muted">No spoken answers have been timed yet. Make a test call to see this.</p>}
      {staff?.pickup && <p>When a caller needs a person, staff usually pick up in <b>{secs(staff.pickup.usual * 1000)}</b>{staff.connect && <> and are on the line <b>{secs(staff.connect.usual * 1000)}</b> later</>}.</p>}
      <p className="muted hint">From the last {data.days} days{total ? ', ' + total.n + (total.n === 1 ? ' answer' : ' answers') : ''}.</p></>}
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
