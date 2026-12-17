import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {act, usePoll} from './poll'
import {Note, Panel} from './parts'
import {Closures, Guides} from './admin'
import {linkWords, type Desk} from './Console'

export const hospitalSite = () => location.protocol + '//' + location.hostname + ':8100'

type Tab = 'desk' | 'guides'
export default function Settings({desk}: {desk: Desk}) {
  const connected = Boolean(desk.link?.connected)
  const [tab, setTab] = useState<Tab>('desk')
  return <div className="view">
    <header className="view-head"><div><h1>Settings</h1><p className="lede">How urgent callers reach a person, how fast Vocura answers, and the hospital connection.</p></div></header>
    {!connected && <div className="tabs" role="tablist" aria-label="Settings">
      {([['desk', 'Desk'], ['guides', 'Reminder guides']] as [Tab, string][]).map(([id, label]) =>
        <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}</button>)}</div>}
    {tab === 'guides' && !connected ? <Guides/> : <div className="split">
      <div className="col"><Reach desk={desk}/><FastAnswers/></div>
      <div className="col"><Hospital desk={desk}/>{!connected && <Closures/>}</div>
    </div>}
  </div>
}

// The ways an urgent caller reaches a person, in the order they happen.
function Reach({desk}: {desk: Desk}) {
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function test() {
    try { await act('/api/staff/pager/test'); setNote({ok: true, text: 'Test sent. Every subscribed phone should ring now.'}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="When a caller is urgent">
    <ol className="reach">
      <li><Icon name="bell"/><div><b>Every open desk rings at once</b><span>A chime, a pop-up and a flashing tab until someone accepts. The first to accept takes the call.</span></div><span className="tag live">On</span></li>
      <li><Icon name="tv"/><div><b>Wall screen</b><span>Open <a href="/wall" target="_blank" rel="noreferrer">/wall</a> on a TV or spare monitor. It turns red and rings for urgent callers only.</span></div></li>
      <li><Icon name="phone"/><div><b>Staff phones</b>
        <span>{desk.phones ? 'If nobody accepts within 1 minute, staff phones are alerted, and again at 3 minutes. Alerts never say who is calling.'
          : 'Off. Whoever set up Vocura for the hospital switches phone alerts on; the setup guide shows how.'}</span></div>
        {desk.phones ? <span className="tag live">On</span> : <span className="tag">Off</span>}</li>
      <li><Icon name="back"/><div><b>If the person who accepted does not join</b><span>After 90 seconds the caller goes back to every desk, and phones are alerted at once.</span></div></li>
    </ol>
    <p className="muted">Callers are always told to call 112 if it is an emergency.</p>
    {desk.phones && <button className="btn sm" onClick={() => void test()}><Icon name="send"/>Send a test alert</button>}
    <Note value={note}/>
  </Panel>
}

function FastAnswers() {
  const memory = usePoll<{ready: number, used: number, unsure: number}>('/api/staff/fast-answers', 30000).data
  return <Panel title="Instant answers">
    <p className="muted">When callers ask something Vocura has already worked out the same way twice, it answers at once instead of waiting for its language model. Checks for urgent words always run first.</p>
    {memory ? <dl className="counts">
      <div><dt>Questions it can answer at once</dt><dd className="num">{memory.ready}</dd></div>
      <div><dt>Times used</dt><dd className="num">{memory.used}</dd></div>
      <div><dt>Always worked out fresh</dt><dd className="num">{memory.unsure}</dd><small className="muted">The model answered these differently, so they are never reused.</small></div>
    </dl> : <p className="muted">Loading…</p>}
  </Panel>
}

function Hospital({desk}: {desk: Desk}) {
  const words = linkWords(desk.link)
  const connected = Boolean(desk.link?.connected)
  return <Panel title="Hospital system">
    {words && <p className={'link-state big ' + words.tone}><i className={'link-dot ' + words.tone} aria-hidden="true"/>{words.text}</p>}
    {words?.more && <p className="muted">{words.more}</p>}
    {connected ? <>
      <p className="muted">Doctors, clinic days and open times come from the hospital's records. Block or open a slot there and Vocura stops or starts offering it within seconds. Reminders use each department's preparation text.</p>
      <p className="muted">The hospital can see everything Vocura did, and switch it off, on its Integrations screen.</p>
      <a className="btn sm" href={hospitalSite() + '/integrations'} target="_blank" rel="noreferrer"><Icon name="hospital"/>Open the hospital system</a>
    </> : <p className="muted">Connect a hospital system by setting HOSPITAL_URL and INTEGRATION_KEY in .env.</p>}
  </Panel>
}
