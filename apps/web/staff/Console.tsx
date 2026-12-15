import {useEffect, useRef, useState} from 'react'
import {Brand, Icon, type IconName} from '../ui/Icons'
import {checkSession, installStaffFetch, ROLE_LABEL, storeCredentials, storedCredentials, type Operator} from '../lib/auth'
import {shortCall} from '../lib/time'
import {StaffProvider, useLive, type Handoff} from './data'
import SignIn from './SignIn'
import Dock from './Dock'
import Timeline from './Timeline'
import {Appointments, Calls, HandoffView, Handoffs, Overview, waitingOn} from './views'
import {Registry, Verify, VisitDesk} from './desk'
import {Coverage, Guides} from './admin'

installStaffFetch()

type View = {id: string, label: string, icon: IconName, group?: string, supervisor?: boolean}
const VIEWS: View[] = [
  {id: 'overview', label: 'Today', icon: 'grid'},
  {id: 'calls', label: 'Live calls', icon: 'wave'},
  {id: 'handoffs', label: 'Handoffs', icon: 'alert'},
  {id: 'appointments', label: 'Appointments', icon: 'cal'},
  {id: 'visits', label: 'Visit desk', icon: 'desk'},
  {id: 'verify', label: 'Verification', icon: 'shield', group: 'Patients'},
  {id: 'registry', label: 'Registry', icon: 'book', group: 'Patients'},
  {id: 'coverage', label: 'Coverage', icon: 'roster', group: 'Supervisor', supervisor: true},
  {id: 'guides', label: 'Reminder guides', icon: 'file', group: 'Supervisor', supervisor: true},
]
function resolve(hash: string, supervisor: boolean) {
  const id = hash === 'callback-desk' || hash === 'records' ? 'visits' : hash
  return VIEWS.find(view => view.id === id && (supervisor || !view.supervisor)) ?? VIEWS[0]
}

export default function Staff() {
  const [user, setUser] = useState<Operator | null | undefined>(undefined)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    document.title = 'Vocura · Staff console'
    const saved = storedCredentials()
    if (!saved) { setUser(null); return }
    checkSession(saved).then(found => { if (!found) storeCredentials(null); setUser(found) })
      .catch(e => { setNotice((e as Error).message); setUser(null) })
  }, [])
  function signOut(message = '') { storeCredentials(null); setNotice(message); setUser(null) }
  if (user === undefined) return <div className="boot" role="status"><Brand/><span>Opening the console…</span></div>
  if (!user) return <SignIn notice={notice} onSignedIn={found => { setNotice(''); setUser(found) }}/>
  return <StaffProvider user={user} onSignedOut={() => signOut('Your session ended. Sign in again.')}>
    {user.role === 'triage_nurse' ? <Nurse onSignOut={() => signOut()}/> : <Console onSignOut={() => signOut()}/>}
  </StaffProvider>
}

// Spoken announcements for new handoffs, on every view: urgent ones assertively, others politely.
function useAnnouncements(handoffs: Handoff[] | null) {
  const seen = useRef<Set<string> | null>(null)
  const [say, setSay] = useState({urgent: '', polite: ''})
  useEffect(() => {
    if (!handoffs) return
    const known = seen.current
    seen.current = new Set(handoffs.map(item => item.call))
    if (!known) return
    const fresh = handoffs.filter(item => !known.has(item.call))
    const text = (list: Handoff[]) => list.map(item => 'New ' + (item.urgency === 'Urgent' ? 'urgent ' : '') + 'handoff: ' + item.reason + ' (call ' + shortCall(item.call) + ')').join('. ')
    const urgent = fresh.filter(item => item.urgency === 'Urgent'), other = fresh.filter(item => item.urgency !== 'Urgent')
    if (fresh.length) setSay(old => ({urgent: urgent.length ? text(urgent) : old.urgent, polite: other.length ? text(other) : old.polite}))
  }, [handoffs])
  return say
}

function Console({onSignOut}: {onSignOut: () => void}) {
  const {user, live, handoffs, calls, freshUrgent, connection} = useLive()
  const supervisor = user.role === 'supervisor'
  const [hash, setHash] = useState(() => location.hash.slice(1))
  const [menu, setMenu] = useState(false)
  const [notice, setNotice] = useState(0)
  const heading = useRef<HTMLDivElement>(null)
  const first = useRef(true)
  useEffect(() => {
    const sync = () => { setHash(location.hash.slice(1)); setMenu(false) }
    addEventListener('hashchange', sync)
    return () => removeEventListener('hashchange', sync)
  }, [])
  const view = resolve(hash, supervisor)
  // Move focus to the new view's title, as a page change would; not on first load.
  useEffect(() => {
    if (first.current) { first.current = false; return }
    const h1 = heading.current?.querySelector('h1')
    if (h1) { h1.tabIndex = -1; h1.focus({preventScroll: false}) }
    window.scrollTo({top: 0})
  }, [view.id])
  useEffect(() => { if (freshUrgent) setNotice(freshUrgent) }, [freshUrgent])
  const urgentWaiting = waitingOn(handoffs).filter(item => item.urgency === 'Urgent' && !item.ended).length
  const showNotice = notice > 0 && urgentWaiting > 0 && view.id !== 'handoffs' && view.id !== 'overview'
  const say = useAnnouncements(handoffs)
  const go = (id: string) => { location.hash = id }
  const count: Record<string, number | null> = {calls: calls?.length ?? null, handoffs: waitingOn(handoffs).length || null}

  return <div className={'console' + (connection.joined ? ' has-dock' : '')}>
    <a className="skip" href="#main">Skip to content</a>
    <aside className={'rail' + (menu ? ' open' : '')}>
      <div className="rail-top">
        <a href="#overview" className="rail-brand" aria-label="Vocura staff console, Today"><Brand/></a>
        <button className="icon-btn rail-menu" aria-expanded={menu} aria-controls="staff-nav" aria-label="Menu" onClick={() => setMenu(m => !m)}><Icon name={menu ? 'x' : 'text'}/></button>
      </div>
      <nav id="staff-nav" className="rail-nav" aria-label="Staff sections">
        {VIEWS.filter(item => supervisor || !item.supervisor).map((item, i, list) => <div key={item.id} className="rail-item">
          {item.group && item.group !== list[i - 1]?.group && <p className="rail-group">{item.group}</p>}
          <a href={'#' + item.id} aria-current={item.id === view.id ? 'page' : undefined}><Icon name={item.icon}/><span>{item.label}</span>
            {count[item.id] != null && <span className={'count num' + (item.id === 'handoffs' && urgentWaiting ? ' hot' : '')}>{count[item.id]}<span className="sr">{item.id === 'calls' ? ' active' : ' waiting'}</span></span>}</a>
        </div>)}
      </nav>
      <div className="rail-foot">
        <p className={'live-state ' + live} role="status"><span className="live-dot" aria-hidden="true"></span>{live === 'live' ? 'Live' : live === 'connecting' ? 'Connecting' : 'Reconnecting'}</p>
        <div className="who"><span className="who-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
          <span><b>{user.username}</b><small>{ROLE_LABEL[user.role] ?? user.role}</small></span>
          <button className="icon-btn" aria-label="Sign out" title="Sign out" onClick={onSignOut}><Icon name="out"/></button></div>
        <a className="rail-link" href="/" target="_blank" rel="noreferrer"><Icon name="phone"/>Patient call page</a>
      </div>
    </aside>
    <main id="main" className="stage" ref={heading}>
      {showNotice && <div className="urgent-notice" role="region" aria-label="Urgent handoff">
        <Icon name="alert"/><p><b>{urgentWaiting === 1 ? '1 urgent handoff' : urgentWaiting + ' urgent handoffs'}</b> waiting for staff.</p>
        <button className="btn sm danger" onClick={() => { setNotice(0); go('handoffs') }}>View urgent handoffs</button>
        <button className="icon-btn" aria-label="Dismiss" onClick={() => setNotice(0)}><Icon name="x"/></button>
      </div>}
      {view.id === 'overview' && <Overview go={go}/>}
      {view.id === 'calls' && <Calls/>}
      {view.id === 'handoffs' && <HandoffView/>}
      {view.id === 'appointments' && <Appointments/>}
      {view.id === 'visits' && <VisitDesk/>}
      {view.id === 'verify' && <Verify/>}
      {view.id === 'registry' && <Registry/>}
      {view.id === 'coverage' && <Coverage/>}
      {view.id === 'guides' && <Guides/>}
    </main>
    <Timeline/>
    <Dock/>
    <div className="sr" aria-live="assertive" aria-atomic="true">{say.urgent}</div>
    <div className="sr" aria-live="polite" aria-atomic="true">{say.polite}</div>
  </div>
}

// ---------------------------------------------------------------- Triage nurse
const ALERT_TITLE = '● Urgent caller waiting'
function useSetting(key: string, fallback: boolean): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState(() => { try { const v = localStorage.getItem(key); return v === null ? fallback : v === 'true' } catch { return fallback } })
  return [value, next => { setValue(next); try { localStorage.setItem(key, String(next)) } catch { /* keep in memory */ } }]
}

function Nurse({onSignOut}: {onSignOut: () => void}) {
  const {user, handoffs, live, freshUrgent, connection} = useLive()
  const [flash, setFlash] = useSetting('vocura.nurse.flash', true)
  const [sound, setSound] = useSetting('vocura.nurse.sound', false)
  const [soundReady, setSoundReady] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  const [pulse, setPulse] = useState(false)
  const [alertId, setAlertId] = useState(0)
  const audio = useRef<AudioContext | null>(null)
  const titleTimer = useRef<number | undefined>(undefined)
  const baseTitle = useRef('Vocura · Triage queue')
  useEffect(() => { document.title = baseTitle.current }, [])

  function stopTitle() {
    if (titleTimer.current === undefined) return
    clearInterval(titleTimer.current); titleTimer.current = undefined; document.title = baseTitle.current
  }
  function flashTitle() {
    stopTitle()
    let step = 0
    document.title = ALERT_TITLE
    titleTimer.current = window.setInterval(() => { step++; if (step * 700 >= 6000) stopTitle(); else document.title = step % 2 ? baseTitle.current : ALERT_TITLE }, 700)
  }
  useEffect(() => stopTitle, [])
  // Once the nurse picks up, the alert has done its job; only a new urgent caller raises it again.
  useEffect(() => { if (connection.joined) { setDismissed(true); stopTitle() } }, [connection.joined])
  function unlock() {
    try {
      audio.current ??= new AudioContext()
      const context = audio.current
      void context.resume().then(() => setSoundReady(context.state === 'running'), () => undefined)
    } catch { /* no audio: the banner still alerts */ }
  }
  useEffect(() => {
    if (!sound || soundReady) return
    window.addEventListener('pointerdown', unlock, true); window.addEventListener('keydown', unlock, true)
    return () => { window.removeEventListener('pointerdown', unlock, true); window.removeEventListener('keydown', unlock, true) }
  }, [sound, soundReady])
  function chime() {
    try {
      const context = audio.current
      if (!context || context.state !== 'running') return
      const now = context.currentTime
      ;[0, .22].forEach((offset, i) => {
        const osc = context.createOscillator(), gain = context.createGain()
        osc.frequency.value = i ? 1046 : 880
        gain.gain.setValueAtTime(.0001, now + offset)
        gain.gain.exponentialRampToValueAtTime(.2, now + offset + .02)
        gain.gain.exponentialRampToValueAtTime(.0001, now + offset + .4)
        osc.connect(gain).connect(context.destination)
        osc.start(now + offset); osc.stop(now + offset + .45)
      })
    } catch { /* the banner is the alert */ }
  }
  useEffect(() => {
    if (!freshUrgent) return
    setAlertId(id => id + 1); setDismissed(false); setPulse(flash)
    if (flash) flashTitle()
    if (sound) chime()
  }, [freshUrgent])

  const {stageOf} = useLive()
  const waiting = (handoffs ?? []).filter(item => item.urgency === 'Urgent' && item.canAccept && !item.ended && stageOf(item) !== 'Joined')
  const banner = !dismissed && waiting.length > 0
  return <div className="nurse">
    <header className="nurse-top">
      <Brand sub="Triage queue"/>
      <div className="nurse-settings">
        <label className="toggle"><input type="checkbox" role="switch" checked={flash} onChange={e => { setFlash(e.target.checked); if (!e.target.checked) { stopTitle(); setPulse(false) } }}/><span>Flash alerts</span></label>
        <label className="toggle"><input type="checkbox" role="switch" checked={sound} onChange={e => { setSound(e.target.checked); if (e.target.checked) unlock() }}/><span>Sound alerts</span></label>
        {sound && !soundReady && <span className="hint">Click anywhere to enable sound</span>}
      </div>
      <div className="who"><span className={'live-state ' + live} role="status"><span className="live-dot" aria-hidden="true"></span>{live === 'live' ? 'Live' : 'Reconnecting'}</span>
        <span className="who-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span><b>{user.username}</b>
        <button className="icon-btn" aria-label="Sign out" title="Sign out" onClick={onSignOut}><Icon name="out"/></button></div>
    </header>
    <main className="nurse-main" id="main">
      <div className="view-head"><div><h1 id="handoff-queue-title">My triage queue</h1>
        <p className="lede">Urgent callers assigned to you appear here first. Accept joins you to the caller with your microphone on.</p></div></div>
      {banner && <div key={alertId} className={'alert-banner' + (pulse ? ' flash' : '')}>
        <Icon name="alert"/><p role="alert">New urgent caller waiting</p>
        <button className="btn sm on-dark" onClick={() => { setDismissed(true); stopTitle() }}>Dismiss</button>
      </div>}
      <Handoffs nurse/>
    </main>
    <Dock/>
  </div>
}
