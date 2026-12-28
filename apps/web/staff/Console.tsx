import {useEffect, useMemo, useRef, useState} from 'react'
import {Brand, Icon, type IconName} from '../ui/Icons'
import {checkSession, personName, installStaffFetch, storeCredentials, storedCredentials, type Operator} from '../lib/auth'
import {StaffProvider, useLive, type Handoff} from './data'
import {Inbox} from './Inbox'
import {useUrgentAlerts} from './alerts'
import {usePoll} from './poll'
import SignIn from './SignIn'
import Dock from './Dock'
import Timeline from './Timeline'
import {Ladder, Ticker} from './HandoffCard'
import {Person, Safe} from './parts'
import Live from './Live'
import Appointments from './Appointments'
import Departments from './Departments'
import Calls from './Calls'
import Messages from './Messages'
import Followups, {needing, pressing, type Checkins} from './Followups'
import Patients, {PatientDrawer} from './Patients'
import Settings from './Settings'
import Wall from './Wall'
import Timing from './Timing'
import {unassigned} from './views'
import {whyStaff} from './words'

installStaffFetch()

// What the desk knows about the hospital connection, shared by every page.
export type LinkState = {connected: boolean, enabled?: boolean, problem?: string | null, demo?: boolean}
export type Desk = {link: LinkState | null, phones: boolean | null, go: (view: string, query?: string) => void, open: (patient: number) => void}

// A gap on the rail separates the groups; the phone menu lists the same links in the same order.
type View = {id: string, label: string, icon: IconName, group: string, tone: string}
const VIEWS: View[] = [
  {id: 'live', label: 'Home', icon: 'wave', group: 'now', tone: 't-live'},
  {id: 'calls', label: 'Calls', icon: 'phone', group: 'now', tone: 't-calls'},
  {id: 'appointments', label: 'Appointments', icon: 'cal', group: 'hospital', tone: 't-appts'},
  {id: 'departments', label: 'Departments', icon: 'stetho', group: 'hospital', tone: 't-depts'},
  {id: 'patients', label: 'Patients', icon: 'people', group: 'hospital', tone: 't-people'},
  {id: 'followups', label: 'Follow-ups', icon: 'text', group: 'desk', tone: 't-follow'},
  {id: 'messages', label: 'Messages', icon: 'send', group: 'desk', tone: 't-msgs'},
  {id: 'settings', label: 'Settings', icon: 'sliders', group: 'desk', tone: 't-settings'},
]

// A clock that ticks once a minute, in hospital time.
function useClock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 15_000); return () => clearInterval(t) }, [])
  return now
}
// Old bookmarks keep working.
const MOVED: Record<string, string> = {overview: 'live', handoffs: 'live', visits: 'messages', 'callback-desk': 'live',
  records: 'patients', verify: 'patients', registry: 'patients', link: 'settings', coverage: 'settings', guides: 'settings'}
function resolve(hash: string) {
  const [id, query = ''] = hash.split('?')
  const view = VIEWS.find(item => item.id === (MOVED[id] ?? id)) ?? VIEWS[0]
  return {view, query: new URLSearchParams(query)}
}

// The hospital connection in words staff act on; nothing about APIs.
export function linkWords(link: LinkState | null): {tone: 'ok' | 'bad' | 'off', text: string, more?: string} | null {
  if (!link) return null
  if (!link.connected) return {tone: 'off', text: 'No hospital system connected', more: 'Bookings made on calls are kept here instead.'}
  if (link.enabled === false) return {tone: 'bad', text: 'Phone booking off', more: 'The hospital has switched off booking on calls. Callers who want an appointment are passed to staff.'}
  if (link.problem) return {tone: 'bad', text: 'Hospital system not answering', more: 'Calls are still answered. Callers who want to book are passed to staff until the hospital system is back.'}
  return {tone: 'ok', text: 'Hospital records connected'}
}

export default function Staff({page}: {page: 'desk' | 'wall' | 'timing'}) {
  const wall = page === 'wall'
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
  // Engineering timing needs a sign-in, but not the desk's live queue, sounds or call audio.
  if (page === 'timing') return <Timing onSignOut={() => signOut()}/>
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
    seen.current = new Set(handoffs.map(item => item.call + item.attempt + item.urgency))
    if (!known) return
    const fresh = handoffs.filter(item => !known.has(item.call + item.attempt + item.urgency))
    const text = (list: Handoff[]) => list.map(item => (item.urgency === 'Urgent' ? 'Urgent: ' : 'Needs a person: ') + (item.patient?.name ?? 'a caller') + ', ' + item.reason).join('. ')
    const urgent = fresh.filter(item => item.urgency === 'Urgent'), other = fresh.filter(item => item.urgency !== 'Urgent')
    if (fresh.length) setSay(old => ({urgent: urgent.length ? text(urgent) : old.urgent, polite: other.length ? text(other) : old.polite}))
  }, [handoffs])
  return say
}

function Console({onSignOut}: {onSignOut: () => void}) {
  const {user, live, queueStatus, handoffs, callsUnavailable, connection, joining, accept} = useLive()
  const [hash, setHash] = useState(() => location.hash.slice(1))
  const [menu, setMenu] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const accountButton = useRef<HTMLButtonElement>(null)
  const navButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!expanded) return
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setExpanded(false); navButton.current?.focus() }
    }
    document.addEventListener('keydown', close)
    return () => document.removeEventListener('keydown', close)
  }, [expanded])
  const main = useRef<HTMLElement>(null)
  const first = useRef(true)
  useEffect(() => {
    const sync = () => { setHash(location.hash.slice(1)); setMenu(false); setExpanded(false) }
    addEventListener('hashchange', sync)
    return () => removeEventListener('hashchange', sync)
  }, [])
  useEffect(() => {
    if (!menu) return
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key === 'Escape') { setMenu(false); accountButton.current?.focus() }
      } else if (!(e.target as Element).closest?.('.account')) setMenu(false)
    }
    document.addEventListener('pointerdown', close); document.addEventListener('keydown', close)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', close) }
  }, [menu])
  // Parsed once per address: a fresh object on every render would make pages re-apply it on every live update.
  const {view, query} = useMemo(() => resolve(hash), [hash])
  // Move focus to the new page's title, as a page change would; not on first load.
  useEffect(() => {
    if (first.current) { first.current = false; return }
    const h1 = main.current?.querySelector('h1')
    if (h1) { h1.tabIndex = -1; h1.focus({preventScroll: false}) }
    main.current?.scrollTo({top: 0})
    window.scrollTo({top: 0})
    if (view.id === 'live' && connection.joined && connection.call) {
      document.getElementById('request-' + connection.call)?.scrollIntoView({block:'nearest'})
    }
  }, [view.id])

  const link = usePoll<LinkState>('/api/staff/desk/link?brief=1', 10000).data
  const phones = usePoll<{configured: boolean}>('/api/staff/pager').data?.configured ?? null
  const alerts = useUrgentAlerts(handoffs, connection.joined, view.label + ' · Reception desk')
  const say = useAnnouncements(handoffs)
  // Patients who need someone after their visit: one chime for each new one, and a line on every page until it is taken.
  const checkins = usePoll<Checkins>('/api/staff/checkins', 5000)
  const unwell = needing(checkins.data).filter(item => !item.owner)
  const heard = useRef<Set<string> | null>(null)
  const [unwellSaid, setUnwellSaid] = useState('')
  useEffect(() => {
    if (!checkins.data) return
    const known = heard.current, keys = unwell.map(item => item.id + '/' + item.needs)
    heard.current = new Set(keys)
    const fresh = known ? unwell.filter((_, i) => !known.has(keys[i])) : []
    if (!fresh.length) return
    setUnwellSaid(fresh.map(item => item.name + ' needs someone after their visit').join('. '))
    if (fresh.some(pressing) && !connection.joined) alerts.chime()
  }, [checkins.data])
  const [patient, setPatient] = useState<number | null>(null)
  const go = (id: string, q?: string) => { setPatient(null); location.hash = id + (q ? '?' + q : '') }
  const desk: Desk = {link, phones, go, open: setPatient}
  const people = unassigned(handoffs).length
  const now = useClock()
  const day = now.toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short'})
  const time = now.toLocaleTimeString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit'})
  const first_urgent = alerts.waiting[0]
  const linked = linkWords(link)

  return <div className={'console' + (connection.joined ? ' has-dock' : '')}>
    <a inert={patient !== null} className="skip" href="#main" onClick={e => {e.preventDefault(); main.current?.focus()}}>Skip to content</a>
    <header className="appbar" inert={patient !== null}>
      <a href="#live" onClick={() => setExpanded(false)} className="appbar-brand"><Brand/> <span className="desk-name">Reception desk</span></a>
      <button ref={navButton} className="nav-toggle btn sm" aria-controls="staff-nav" aria-expanded={expanded}
        onClick={() => setExpanded(open => !open)}><Icon name={expanded ? 'x' : 'text'}/>{expanded ? 'Close' : 'Menu'}</button>
      <nav id="staff-nav" className={'appnav' + (expanded ? ' open' : '')} aria-label="Desk pages">
        {VIEWS.map((item, i) => <a key={item.id} href={'#' + item.id} onClick={() => setExpanded(false)} className={item.tone + (i && VIEWS[i - 1].group !== item.group ? ' starts-group' : '')} aria-current={item.id === view.id ? 'page' : undefined}>
          <Icon name={item.icon}/><span className="appnav-label">{item.label}</span>
          {item.id === 'live' && people > 0 && <span className={'count num ' + (alerts.waiting.length ? 'hot' : 'warm')}>
            {people}<span className="sr"> waiting for staff</span></span>}
          {item.id === 'followups' && unwell.length > 0 && <span className={'count num ' + (unwell.some(pressing) ? 'hot' : 'warm')}>
            {unwell.length}<span className="sr"> need someone</span></span>}
        </a>)}
      </nav>
      <div className="appbar-right">
        <Inbox key={user.username} revision={unassigned(handoffs).map(h=>[h.call,h.attempt,h.urgency].join('/')).sort().join('|')}/>
        <p className={'conn' + (queueStatus || callsUnavailable || live !== 'live' ? ' bad' : linked?.tone === 'bad' ? ' bad' : linked?.tone === 'off' ? ' off' : '')} role="status" title={linked?.more}>
          <i className="conn-dot" aria-hidden="true"/>
          <span className="conn-text">{queueStatus || live !== 'live' ? 'Reconnecting…' : callsUnavailable ? 'Can’t see live calls' : linked?.tone === 'bad' ? linked.text : linked?.tone === 'ok' ? 'Hospital records connected' : linked ? linked.text : 'Connected'}</span></p>
        <p className="topbar-clock"><b className="num">{time}</b><small>{day}</small></p>
        <div className="account">
          <button ref={accountButton} className="account-btn" aria-expanded={menu} aria-controls="account-menu" onClick={() => setMenu(m => !m)}>
            <span className="who-avatar" aria-hidden="true">{personName(user.username).slice(0, 1)}</span>
            <span className="account-caption" aria-hidden="true">{personName(user.username)}<small>Alerts and sign out</small></span>
            <Icon name={menu ? "x" : "down"} className="account-caret"/>
            <span className="sr">Alerts and sign out for {personName(user.username)}</span>
            {!alerts.sound && <i className="account-flag" title="Urgent call sound is off" aria-hidden="true"/>}
          </button>
          {menu && <div id="account-menu" className="account-menu">
            <p className="account-name"><b>{personName(user.username)}</b><small>Signed in as {user.username}</small></p>
            <div className="alert-set" role="group" aria-label="Urgent call alerts">
              <p className="account-label">When an urgent caller is waiting</p>
              <button className={'chip' + (alerts.sound ? ' on' : '')} aria-pressed={alerts.sound} onClick={() => alerts.setSound(!alerts.sound)} title="Ring this computer for urgent callers">
                <Icon name={alerts.sound ? 'bell' : 'bellOff'}/>{alerts.sound ? (alerts.soundReady ? 'Ring this computer: on' : 'Click to allow ringing') : 'Ring this computer: off'}</button>
              {alerts.permission === 'default' ? <button className="chip" onClick={() => void alerts.askDesktop()}><Icon name="alert"/>Allow pop-up alerts</button>
                : alerts.permission === 'granted' && <button className={'chip' + (alerts.desktop ? ' on' : '')} aria-pressed={alerts.desktop} onClick={() => alerts.setDesktop(!alerts.desktop)}><Icon name="alert"/>Pop-up alerts: {alerts.desktop ? 'on' : 'off'}</button>}
            </div>
            <button className="btn quiet sm account-out" onClick={onSignOut}><Icon name="out"/>Sign out</button>
          </div>}
        </div>
      </div>
    </header>
    <main inert={patient !== null} tabIndex={-1} id="main" className={'stage ' + view.tone} ref={main}>
      {linked && linked.tone === 'bad' && <p className="link-band" role="status"><Icon name="alert"/><b>{linked.text}.</b> {linked.more}</p>}
      {queueStatus && <p className="dock-error" role="alert">{queueStatus}</p>}
      {first_urgent && view.id !== 'live' && <section className="urgent-band" aria-labelledby="urgent-title">
        <div className="urgent-who">
          <span className="urgent-icon" aria-hidden="true"><Icon name="alert"/></span>
          <div><h2 id="urgent-title">{alerts.waiting.length > 1 ? alerts.waiting.length + ' urgent callers waiting' : 'Urgent caller waiting'}</h2>
            <p><Person who={first_urgent.patient} fallback="Caller not identified yet"/> <span className="urgent-reason">{whyStaff(first_urgent.reason)}</span> <Ticker since={first_urgent.history[0]?.at}/></p></div>
        </div>
        <details className="alert-details"><summary>Who has been alerted</summary><Ladder item={first_urgent} phones={phones}/></details>
        <div className="urgent-acts">
          {first_urgent.canAccept ? <button className="btn lg on-urgent" disabled={connection.joined || joining !== null} onClick={() => void accept(first_urgent.call)}><Icon name="phone"/>Accept and talk</button>
            : <p className="urgent-note">{first_urgent.state === 'Priority line pending' ? 'Waiting for a free priority line.' : first_urgent.owner ? personName(first_urgent.owner) + ' has taken this call.' : 'Another desk is answering.'}</p>}
        </div>
      </section>}
      {unwell.length > 0 && view.id !== 'live' && view.id !== 'followups' && <p className={'link-band' + (unwell.some(pressing) ? ' hot' : '')} role="status"><Icon name="alert"/>
        <span><b>{unwell.length === 1 ? unwell[0].name + ' needs someone after their visit.' : unwell.length + ' patients need someone after their visit.'}</b> <a href="#followups">Open Follow-ups</a></span></p>}
      <Safe key={view.id}>
      {view.id === 'live' && <Live desk={desk} checkins={needing(checkins.data)} checkinsKnown={checkins.data !== null} refreshCheckins={checkins.refresh} urgent={first_urgent?.call} urgentCount={alerts.waiting.length}/>}
      {view.id === 'calls' && <Calls desk={desk} query={query}/>}
      {view.id === 'appointments' && <Appointments desk={desk} query={query}/>}
      {view.id === 'departments' && <Departments key={query.toString()} desk={desk} query={query}/>}
      {view.id === 'patients' && <Patients desk={desk} query={query}/>}
      {view.id === 'followups' && <Followups desk={desk} list={checkins.data} error={checkins.error} refresh={checkins.refresh}/>}
      {view.id === 'messages' && <Messages desk={desk} whatsapp={Boolean(checkins.data?.ready)}/>}
      {view.id === 'settings' && <Settings desk={desk}/>}
      </Safe>
    </main>
    <Safe><Timeline inactive={patient !== null}/></Safe>
    {patient != null && <Safe><PatientDrawer id={patient} desk={desk} onClose={() => setPatient(null)}/></Safe>}
    <Dock inactive={patient !== null} onLive={view.id === 'live'}/>
    <div className="sr" aria-live="assertive" aria-atomic="true">{say.urgent}</div>
    <div className="sr" aria-live="polite" aria-atomic="true">{say.polite}</div>
    <div className="sr" aria-live="polite" aria-atomic="true">{unwellSaid}</div>
  </div>
}
