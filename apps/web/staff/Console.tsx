import {useEffect, useRef, useState} from 'react'
import {Brand, Icon, type IconName} from '../ui/Icons'
import {checkSession, installStaffFetch, ROLE_LABEL, storeCredentials, storedCredentials, type Operator} from '../lib/auth'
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
import FollowUps from './FollowUps'
import Patients from './Patients'
import LinkView from './LinkView'
import Settings from './Settings'
import Wall from './Wall'
import {waitingOn} from './views'

installStaffFetch()

// What the desk knows about the hospital connection, shared by every page.
export type LinkState = {connected: boolean, enabled?: boolean, problem?: string | null}
export type Desk = {link: LinkState | null, phones: boolean | null, waiting: number | null, go: (view: string, query?: string) => void}

type View = {id: string, label: string, icon: IconName, supervisor?: boolean}
const VIEWS: View[] = [
  {id: 'live', label: 'Live', icon: 'wave'},
  {id: 'appointments', label: 'Appointments', icon: 'cal'},
  {id: 'followups', label: 'Follow-ups', icon: 'stamp'},
  {id: 'patients', label: 'Patients', icon: 'people'},
  {id: 'link', label: 'Hospital link', icon: 'link'},
  {id: 'settings', label: 'Settings', icon: 'sliders', supervisor: true},
]
// Old bookmarks keep working.
const MOVED: Record<string, string> = {overview: 'live', calls: 'live', handoffs: 'live', visits: 'followups', 'callback-desk': 'followups',
  records: 'patients', verify: 'patients', registry: 'patients', coverage: 'settings', guides: 'settings'}
function resolve(hash: string, supervisor: boolean) {
  const [id, query = ''] = hash.split('?')
  const view = VIEWS.find(item => item.id === (MOVED[id] ?? id) && (supervisor || !item.supervisor)) ?? VIEWS[0]
  return {view, query: new URLSearchParams(query)}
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
  const supervisor = user.role === 'supervisor'
  const [hash, setHash] = useState(() => location.hash.slice(1))
  const [menu, setMenu] = useState(false)
  const main = useRef<HTMLElement>(null)
  const first = useRef(true)
  useEffect(() => {
    const sync = () => { setHash(location.hash.slice(1)); setMenu(false) }
    addEventListener('hashchange', sync)
    return () => removeEventListener('hashchange', sync)
  }, [])
  const {view, query} = resolve(hash, supervisor)
  // Move focus to the new page's title, as a page change would; not on first load.
  useEffect(() => {
    if (first.current) { first.current = false; return }
    const h1 = main.current?.querySelector('h1')
    if (h1) { h1.tabIndex = -1; h1.focus({preventScroll: false}) }
    window.scrollTo({top: 0})
  }, [view.id])

  const link = usePoll<LinkState>('/api/staff/desk/link?brief=1', 10000).data
  const phones = usePoll<{configured: boolean}>('/api/staff/pager').data?.configured ?? null
  const drafts = usePoll<unknown[]>(link?.connected ? '/api/staff/outreach' : null, 15000).data
  const alerts = useUrgentAlerts(handoffs, connection.joined, 'Vocura · ' + view.label)
  const say = useAnnouncements(handoffs)
  const go = (id: string, q?: string) => { location.hash = id + (q ? '?' + q : '') }
  const desk: Desk = {link, phones, waiting: drafts?.length ?? null, go}
  const people = waitingOn(handoffs).length
  const count: Record<string, number | null> = {live: people || null, followups: desk.waiting || null}
  const first_urgent = alerts.waiting[0]

  return <div className={'console' + (connection.joined ? ' has-dock' : '')}>
    <a className="skip" href="#main">Skip to content</a>
    <aside className={'rail' + (menu ? ' open' : '')}>
      <div className="rail-top">
        <a href="#live" className="rail-brand" aria-label="Vocura desk, Live"><Brand sub="Desk"/></a>
        <button className="icon-btn rail-menu" aria-expanded={menu} aria-controls="staff-nav" aria-label="Menu" onClick={() => setMenu(m => !m)}><Icon name={menu ? 'x' : 'text'}/></button>
      </div>
      <nav id="staff-nav" className="rail-nav" aria-label="Desk pages">
        {VIEWS.filter(item => supervisor || !item.supervisor).map(item => <a key={item.id} href={'#' + item.id} aria-current={item.id === view.id ? 'page' : undefined}>
          <Icon name={item.icon}/><span>{item.label}</span>
          {item.id === 'link' && link && <i className={'link-dot ' + (!link.connected ? 'off' : link.enabled === false || link.problem ? 'bad' : 'ok')} aria-hidden="true"/>}
          {count[item.id] != null && <span className={'count num' + (item.id === 'live' && alerts.waiting.length ? ' hot' : '')}>{count[item.id]}<span className="sr">{item.id === 'live' ? ' need a person' : ' to approve'}</span></span>}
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
        <div className="who"><span className="who-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
          <span><b>{user.username}</b><small>{ROLE_LABEL[user.role] ?? user.role}</small></span>
          <button className="icon-btn" aria-label="Sign out" title="Sign out" onClick={onSignOut}><Icon name="out"/></button></div>
        <div className="rail-links">
          <a href="/wall" target="_blank" rel="noreferrer"><Icon name="tv"/>Wall screen</a>
          <a href="/" target="_blank" rel="noreferrer"><Icon name="phone"/>Call page</a>
        </div>
      </div>
    </aside>
    <main id="main" className="stage" ref={main}>
      {first_urgent && <section className="urgent-band" aria-labelledby="urgent-title">
        <div className="urgent-who">
          <span className="urgent-icon" aria-hidden="true"><Icon name="alert"/></span>
          <div><h2 id="urgent-title">{alerts.waiting.length > 1 ? alerts.waiting.length + ' urgent callers waiting' : 'Urgent caller waiting'}</h2>
            <p><Person who={first_urgent.patient} fallback="Caller not identified yet"/> <span className="urgent-reason">{first_urgent.reason}</span> <Ticker since={first_urgent.history[0]?.at}/></p></div>
        </div>
        <Ladder item={first_urgent} phones={phones}/>
        <div className="urgent-acts">
          {first_urgent.canAccept ? <button className="btn lg on-urgent" disabled={connection.joined || joining !== null} onClick={() => void accept(first_urgent.call)}><Icon name="phone"/>Accept and talk</button>
            : <p className="urgent-note">{first_urgent.assignedNurse && first_urgent.destination !== 'Supervisor' ? first_urgent.assignedNurse + ' is being called.' : 'Supervisors are being called.'}</p>}
        </div>
      </section>}
      {view.id === 'live' && <Live desk={desk}/>}
      {view.id === 'appointments' && <Appointments desk={desk}/>}
      {view.id === 'followups' && <FollowUps desk={desk}/>}
      {view.id === 'patients' && <Patients desk={desk} query={query}/>}
      {view.id === 'link' && <LinkView desk={desk}/>}
      {view.id === 'settings' && <Settings desk={desk}/>}
    </main>
    <Timeline/>
    <Dock/>
    <div className="sr" aria-live="assertive" aria-atomic="true">{say.urgent}</div>
    <div className="sr" aria-live="polite" aria-atomic="true">{say.polite}</div>
  </div>
}
