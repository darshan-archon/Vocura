import {useEffect, useRef, useState} from 'react'
import {Brand, Icon, type IconName} from '../ui/Icons'
import {checkSession, installStaffFetch, storeCredentials, storedCredentials, type Operator} from '../lib/auth'
import {StaffProvider, useLive, type Handoff} from './data'
import {useUrgentAlerts} from './alerts'
import {usePoll} from './poll'
import SignIn from './SignIn'
import Dock from './Dock'
import Timeline from './Timeline'
import {Ladder, Ticker} from './HandoffCard'
import {Person} from './parts'
import Live from './Live'
import Appointments from './Appointments'
import Departments from './Departments'
import Calls from './Calls'
import Messages from './Messages'
import Patients from './Patients'
import Settings from './Settings'
import Wall from './Wall'
import {waitingOn} from './views'

installStaffFetch()

// What the desk knows about the hospital connection, shared by every page.
export type LinkState = {connected: boolean, enabled?: boolean, problem?: string | null}
export type Desk = {link: LinkState | null, phones: boolean | null, go: (view: string, query?: string) => void}

type View = {id: string, label: string, icon: IconName}
const VIEWS: View[] = [
  {id: 'live', label: 'Live', icon: 'wave'},
  {id: 'calls', label: 'Calls', icon: 'phone'},
  {id: 'appointments', label: 'Appointments', icon: 'cal'},
  {id: 'departments', label: 'Departments', icon: 'stetho'},
  {id: 'patients', label: 'Patients', icon: 'people'},
  {id: 'messages', label: 'Messages', icon: 'send'},
  {id: 'settings', label: 'Settings', icon: 'sliders'},
]
// Old bookmarks keep working.
const MOVED: Record<string, string> = {overview: 'live', handoffs: 'live', followups: 'messages', visits: 'messages', 'callback-desk': 'messages',
  records: 'patients', verify: 'patients', registry: 'patients', link: 'settings', coverage: 'settings', guides: 'settings'}
function resolve(hash: string) {
  const [id, query = ''] = hash.split('?')
  const view = VIEWS.find(item => item.id === (MOVED[id] ?? id)) ?? VIEWS[0]
  return {view, query: new URLSearchParams(query)}
}

// The hospital connection in words staff act on; nothing about APIs.
export function linkWords(link: LinkState | null): {tone: 'ok' | 'bad' | 'off', text: string, more?: string} | null {
  if (!link) return null
  if (!link.connected) return {tone: 'off', text: 'Vocura bookings only', more: 'No hospital system is connected, so Vocura keeps its own appointment book.'}
  if (link.enabled === false) return {tone: 'bad', text: 'Phone booking off', more: 'The hospital has switched off booking by Vocura. Callers who want an appointment are passed to staff.'}
  if (link.problem) return {tone: 'bad', text: 'Hospital system not answering', more: 'Vocura keeps answering calls. Callers who want to book are passed to staff until the hospital system is back.'}
  return {tone: 'ok', text: 'Hospital records connected'}
}

export default function Staff({wall}: {wall?: boolean}) {
  const [user, setUser] = useState<Operator | null | undefined>(undefined)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const saved = storedCredentials()
    if (!saved) { setUser(null); return }
    checkSession(saved).then(found => { if (!found) storeCredentials(null); setUser(found) })
      .catch(e => { setNotice((e as Error).message); setUser(null) })
  }, [])
  function signOut(message = '') { storeCredentials(null); setNotice(message); setUser(null) }
  if (user === undefined) return <div className="boot" role="status"><Brand/><span>Opening the desk…</span></div>
  if (!user) return <SignIn notice={notice} wall={wall} onSignedIn={found => { setNotice(''); setUser(found) }}/>
  return <StaffProvider user={user} onSignedOut={() => signOut('Your session ended. Sign in again.')}>
    {wall ? <Wall/> : <Console onSignOut={() => signOut()}/>}
  </StaffProvider>
}

// Spoken announcements for new handoffs, for screen readers, on every page.
function useAnnouncements(handoffs: Handoff[] | null) {
  const seen = useRef<Set<string> | null>(null)
  const [say, setSay] = useState({urgent: '', polite: ''})
  useEffect(() => {
    if (!handoffs) return
    const known = seen.current
    seen.current = new Set(handoffs.map(item => item.call))
    if (!known) return
    const fresh = handoffs.filter(item => !known.has(item.call))
    const text = (list: Handoff[]) => list.map(item => (item.urgency === 'Urgent' ? 'Urgent: ' : 'Needs a person: ') + (item.patient?.name ?? 'a caller') + ', ' + item.reason).join('. ')
    const urgent = fresh.filter(item => item.urgency === 'Urgent'), other = fresh.filter(item => item.urgency !== 'Urgent')
    if (fresh.length) setSay(old => ({urgent: urgent.length ? text(urgent) : old.urgent, polite: other.length ? text(other) : old.polite}))
  }, [handoffs])
  return say
}

function Console({onSignOut}: {onSignOut: () => void}) {
  const {user, live, handoffs, calls, connection, joining, accept} = useLive()
  const [hash, setHash] = useState(() => location.hash.slice(1))
  const [menu, setMenu] = useState(false)
  const main = useRef<HTMLElement>(null)
  const first = useRef(true)
  useEffect(() => {
    const sync = () => { setHash(location.hash.slice(1)); setMenu(false) }
    addEventListener('hashchange', sync)
    return () => removeEventListener('hashchange', sync)
  }, [])
  const {view, query} = resolve(hash)
  // Move focus to the new page's title, as a page change would; not on first load.
  useEffect(() => {
    if (first.current) { first.current = false; return }
    const h1 = main.current?.querySelector('h1')
    if (h1) { h1.tabIndex = -1; h1.focus({preventScroll: false}) }
    window.scrollTo({top: 0})
  }, [view.id])

  const link = usePoll<LinkState>('/api/staff/desk/link?brief=1', 10000).data
  const phones = usePoll<{configured: boolean}>('/api/staff/pager').data?.configured ?? null
  const alerts = useUrgentAlerts(handoffs, connection.joined, 'Vocura · ' + view.label)
  const say = useAnnouncements(handoffs)
  const go = (id: string, q?: string) => { location.hash = id + (q ? '?' + q : '') }
  const desk: Desk = {link, phones, go}
  const people = waitingOn(handoffs).length
  const count: Record<string, number | null> = {live: people || null}
  const first_urgent = alerts.waiting[0]
  const linked = linkWords(link)

  return <div className={'console' + (connection.joined ? ' has-dock' : '')}>
    <a className="skip" href="#main">Skip to content</a>
    <aside className={'rail' + (menu ? ' open' : '')}>
      <div className="rail-top">
        <a href="#live" className="rail-brand" aria-label="Vocura desk, Live"><Brand sub="Desk"/></a>
        <button className="icon-btn rail-menu" aria-expanded={menu} aria-controls="staff-nav" aria-label="Menu" onClick={() => setMenu(m => !m)}><Icon name={menu ? 'x' : 'text'}/></button>
      </div>
      <nav id="staff-nav" className="rail-nav" aria-label="Desk pages">
        {VIEWS.map(item => <a key={item.id} href={'#' + item.id} aria-current={item.id === view.id ? 'page' : undefined}>
          <Icon name={item.icon}/><span>{item.label}</span>
          {count[item.id] != null && <span className={'count num' + (item.id === 'live' && alerts.waiting.length ? ' hot' : '')}>{count[item.id]}<span className="sr"> need a person</span></span>}
        </a>)}
      </nav>
      <div className="rail-foot">
        <div className="alert-set" role="group" aria-label="Urgent call alerts">
          <button className={'chip' + (alerts.sound ? ' on' : '')} aria-pressed={alerts.sound} onClick={() => alerts.setSound(!alerts.sound)} title="Ring this computer for urgent callers">
            <Icon name={alerts.sound ? 'bell' : 'bellOff'}/>{alerts.sound ? (alerts.soundReady ? 'Sound on' : 'Click to allow sound') : 'Sound off'}</button>
          {alerts.permission === 'default' ? <button className="chip" onClick={() => void alerts.askDesktop()}><Icon name="alert"/>Allow pop-ups</button>
            : alerts.permission === 'granted' && <button className={'chip' + (alerts.desktop ? ' on' : '')} aria-pressed={alerts.desktop} onClick={() => alerts.setDesktop(!alerts.desktop)}><Icon name="alert"/>Pop-ups {alerts.desktop ? 'on' : 'off'}</button>}
        </div>
        <p className={'live-state ' + live} role="status"><span className="live-dot" aria-hidden="true"></span>{live === 'live' ? 'Live' : live === 'connecting' ? 'Connecting' : 'Reconnecting'}
          {calls && <span className="rail-calls num">{calls.length} on the line</span>}</p>
        {linked && <p className={'link-state ' + linked.tone} title={linked.more}><i className={'link-dot ' + linked.tone} aria-hidden="true"/>{linked.text}</p>}
        <div className="who"><span className="who-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
          <span><b>{user.username}</b><small>Hospital staff</small></span>
          <button className="icon-btn" aria-label="Sign out" title="Sign out" onClick={onSignOut}><Icon name="out"/></button></div>
        <div className="rail-links">
          <a href="/wall" target="_blank" rel="noreferrer"><Icon name="tv"/>Wall screen</a>
          <a href="/" target="_blank" rel="noreferrer"><Icon name="phone"/>Call page</a>
        </div>
      </div>
    </aside>
    <main id="main" className="stage" ref={main}>
      {linked && linked.tone === 'bad' && <p className="link-band" role="status"><Icon name="alert"/><b>{linked.text}.</b> {linked.more}</p>}
      {first_urgent && <section className="urgent-band" aria-labelledby="urgent-title">
        <div className="urgent-who">
          <span className="urgent-icon" aria-hidden="true"><Icon name="alert"/></span>
          <div><h2 id="urgent-title">{alerts.waiting.length > 1 ? alerts.waiting.length + ' urgent callers waiting' : 'Urgent caller waiting'}</h2>
            <p><Person who={first_urgent.patient} fallback="Caller not identified yet"/> <span className="urgent-reason">{first_urgent.reason}</span> <Ticker since={first_urgent.history[0]?.at}/></p></div>
        </div>
        <Ladder item={first_urgent} phones={phones}/>
        <div className="urgent-acts">
          {first_urgent.canAccept ? <button className="btn lg on-urgent" disabled={connection.joined || joining !== null} onClick={() => void accept(first_urgent.call)}><Icon name="phone"/>Accept and talk</button>
            : <p className="urgent-note">{first_urgent.owner ? first_urgent.owner + ' has taken this call.' : 'Another desk is answering.'}</p>}
        </div>
      </section>}
      {view.id === 'live' && <Live desk={desk}/>}
      {view.id === 'calls' && <Calls desk={desk} query={query}/>}
      {view.id === 'appointments' && <Appointments desk={desk}/>}
      {view.id === 'departments' && <Departments desk={desk} query={query}/>}
      {view.id === 'patients' && <Patients desk={desk} query={query}/>}
      {view.id === 'messages' && <Messages desk={desk}/>}
      {view.id === 'settings' && <Settings desk={desk}/>}
    </main>
    <Timeline/>
    <Dock/>
    <div className="sr" aria-live="assertive" aria-atomic="true">{say.urgent}</div>
    <div className="sr" aria-live="polite" aria-atomic="true">{say.polite}</div>
  </div>
}
