import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {act, usePoll} from './poll'
import {Note, Panel} from './parts'
import {Closures, Guides} from './admin'
import {MessageSwitches} from './Messages'
import {linkWords, type Desk} from './Console'

export const hospitalSite = () => location.protocol + '//' + location.hostname + ':8100'

export default function Settings({desk}: {desk: Desk}) {
  const ops = usePoll<{handoffs?:{urgentUnconfirmed:number,urgentFollowUp:number,screeningReview:number}, workerRestarts:number,leading:boolean,pendingPages:number,pageAfter:number,joinSeconds:number,graceSeconds:number,localLogin:boolean}>('/api/staff/operations',15000)
  const o = ops.data
  const connected = Boolean(desk.link?.connected)
  return <div className="view settings-view">
    <header className="view-head"><div><h1>Settings</h1></div></header>
    <div className="split">
      <div className="col"><Urgent desk={desk}/>
        <Panel title="Service checks" icon="wave" tone="t-calls">
          {!o || ops.error ? <p role="status">{ops.error || 'Checking services…'}</p> : <ul className="settings-list">
            {o.localLogin && <li><b>Local demo · passwords disabled</b></li>}
            <li><div><b>Staff audio</b><span>Join within {o.joinSeconds}s · reconnect within {o.graceSeconds}s</span></div></li>
            <li><div><b>Pager</b><span>{desk.phones ? 'First alert after ' + o.pageAfter + 's' : 'External alerts disabled'}</span></div>
              <span className="tag">{o.pendingPages} pending</span></li>
            {o.handoffs ? <>
              <li><div><b>Urgent calls awaiting contact</b><span>Includes accepted calls until staff confirm audio both ways.</span></div>
                <span className="tag">{o.handoffs.urgentUnconfirmed}</span></li>
              <li><div><b>Urgent follow-up</b><span>Call ended with the request still open.</span></div>
                <span className="tag">{o.handoffs.urgentFollowUp}</span></li>
              <li><div><b>Screening unavailable</b><span>Active calls referred to staff when automated screening could not finish.</span></div>
                <span className="tag">{o.handoffs.screeningReview}</span></li>
            </> : <li>Handoff counts unavailable</li>}
            <li><div><b>Background jobs on this server</b><span>{o.leading ? 'Running here' : 'Standby'} · {o.workerRestarts} restarts</span></div></li>
          </ul>}
        </Panel>{connected ? <MessageSwitches/> : <Guides/>}</div>
      <div className="col"><Hospital desk={desk}/><Screens/>{!connected && <Closures/>}</div>
    </div>
  </div>
}

// How an urgent caller reaches a person.
function Urgent({desk}: {desk: Desk}) {
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function test() {
    try { await act('/api/staff/pager/test'); setNote({ok: true, text: 'Test accepted by the paging service. Check the receiving device.'}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="Urgent callers" icon="alert" tone="t-people">
    <ul className="settings-list">
      <li><div><b>Desk alerts</b><span>Check sound permissions on each desk.</span></div></li>
      <li><div><b>Staff phones</b><span>{desk.phones ? 'After the configured wait or a failed connection.' : 'Not set up.'}</span></div>
        {desk.phones ? <button className="btn sm" onClick={() => void test()}><Icon name="send"/>Send a test</button> : <span className="tag">Off</span>}</li>
      <li><div><b>Emergency fallback</b><span>Urgent prompts include 112. Verify the caller heard the instructions.</span></div></li>
    </ul>
    <Note value={note}/>
  </Panel>
}

function Hospital({desk}: {desk: Desk}) {
  const words = linkWords(desk.link)
  const connected = Boolean(desk.link?.connected)
  return <Panel title="Hospital system" icon="hospital" tone="t-live">
    {words && <p className={'link-state big ' + words.tone}><i className={'link-dot ' + words.tone} aria-hidden="true"/>{words.text}</p>}
    {words?.tone === 'bad' && <p className="muted">{words.more}</p>}
    {connected && <a className="btn sm" href={hospitalSite()} target="_blank" rel="noreferrer"><Icon name="hospital"/>Open the hospital system</a>}
  </Panel>
}

function Screens() {
  return <Panel title="Other screens" icon="tv" tone="t-appts">
    <ul className="settings-list">
      <li><div><b>Wall screen</b><span>For a TV at the nursing station. Turns red for urgent callers.</span></div>
        <a className="btn sm" href="/wall" target="_blank" rel="noreferrer"><Icon name="tv"/>Open</a></li>
      <li><div><b>Caller page</b><span>The page patients call from.</span></div>
        <a className="btn sm" href="/" target="_blank" rel="noreferrer"><Icon name="phone"/>Open</a></li>
    </ul>
  </Panel>
}
