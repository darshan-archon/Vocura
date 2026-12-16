import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {act} from './poll'
import {Note, Panel} from './parts'
import {Coverage, Guides} from './admin'
import {hospitalSite} from './LinkView'
import type {Desk} from './Console'

type Tab = 'urgent' | 'guides'

export default function Settings({desk}: {desk: Desk}) {
  const connected = Boolean(desk.link?.connected)
  const [tab, setTab] = useState<Tab>('urgent')
  const tabs: [Tab, string][] = connected ? [['urgent', 'Urgent calls']] : [['urgent', 'Urgent calls'], ['guides', 'Reminder guides']]
  return <div className="view">
    <header className="view-head"><div><h1>Settings</h1><p className="lede">Who answers urgent callers, and how they are reached when away from the desk.</p></div></header>
    {tabs.length > 1 && <div className="tabs" role="tablist" aria-label="Settings">
      {tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}</button>)}</div>}
    {tab === 'urgent' && <div className="split">
      <div className="col"><Coverage closures={!connected}/></div>
      <div className="col"><Reach desk={desk}/>
        {connected && <Panel title="Clinic days and reminders">
          <p className="muted">These come from the hospital now. Block or open slots in the hospital's front office and Vocura stops offering them within seconds. Reminders use each department's preparation text from the hospital's records.</p>
          <a className="btn sm" href={hospitalSite()} target="_blank" rel="noreferrer"><Icon name="hospital"/>Open the front office</a>
        </Panel>}
      </div>
    </div>}
    {tab === 'guides' && <Guides/>}
  </div>
}

// The ways an urgent caller reaches a person, strongest last.
function Reach({desk}: {desk: Desk}) {
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function test() {
    try { await act('/api/staff/pager/test'); setNote({ok: true, text: 'Test sent. Every subscribed phone should ring now.'}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="How urgent callers reach a person">
    <ul className="reach">
      <li><Icon name="bell"/><div><b>Every open desk rings</b><span>A chime every few seconds, a pop-up and a flashing tab, until someone accepts.</span></div><span className="tag live">On</span></li>
      <li><Icon name="tv"/><div><b>Wall screen at the nurse station</b><span>Open <a href="/wall" target="_blank" rel="noreferrer">/wall</a> on any TV or spare monitor. It shows and rings for urgent callers only.</span></div></li>
      <li><Icon name="phone"/><div><b>Phones</b>
        <span>{desk.phones ? 'Nurse and supervisor phones are rung through the alert service. Alerts say who should answer, never who is calling.'
          : 'Install the free ntfy app on the nurse\'s and supervisors\' phones, subscribe to one private topic, and set PAGER_URL in .env to that topic\'s address.'}</span></div>
        {desk.phones ? <span className="tag live">On</span> : <span className="tag">Off</span>}</li>
    </ul>
    {desk.phones && <button className="btn sm" onClick={() => void test()}><Icon name="send"/>Send a test alert</button>}
    <Note value={note}/>
  </Panel>
}
