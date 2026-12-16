import {useEffect, useState} from 'react'
import {Brand, Icon} from '../ui/Icons'
import {useLive} from './data'
import {urgentWaiting, useUrgentAlerts} from './alerts'
import {usePoll} from './poll'
import {Ladder, Ticker} from './HandoffCard'
import {waitingOn} from './views'

// For a TV or spare monitor at the nurse station: calm when all is well, impossible to miss when an urgent caller
// waits. Read-only: staff accept on their own desk, where their microphone is.
export default function Wall() {
  const {handoffs, calls, live} = useLive()
  const alerts = useUrgentAlerts(handoffs, false, 'Vocura · Wall screen')
  const phones = usePoll<{configured: boolean}>('/api/staff/pager').data?.configured ?? null
  const [now, setNow] = useState(new Date())
  useEffect(() => { const timer = setInterval(() => setNow(new Date()), 15000); return () => clearInterval(timer) }, [])
  const urgent = urgentWaiting(handoffs)
  const others = waitingOn(handoffs).filter(item => item.urgency !== 'Urgent')
  const time = now.toLocaleTimeString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit'})

  return <div className={'wall' + (urgent.length ? ' red' : '')}>
    <header className="wall-top"><Brand sub="Nurse station"/>
      <span className={'live-state ' + live}><span className="live-dot" aria-hidden="true"/>{live === 'live' ? 'Live' : 'Reconnecting'}</span>
      {!alerts.soundReady && alerts.sound && <button className="wall-sound"><Icon name="bell"/>Click once so this screen can ring</button>}
      <time className="num">{time}</time></header>
    <main className="wall-main">
      {urgent.length ? urgent.slice(0, 2).map(item => <section key={item.call} className="wall-urgent" aria-live="assertive">
        <p className="wall-kicker"><Icon name="alert"/>Urgent caller waiting <Ticker since={item.history[0]?.at}/></p>
        <h1>{item.patient?.name ?? 'Caller not identified yet'}{item.patient?.mrn && <span className="num"> MRN {item.patient.mrn}</span>}</h1>
        <p className="wall-reason">{item.reason}</p>
        <Ladder item={item} phones={phones}/>
        <p className="wall-do">{item.destination === 'Supervisor' || !item.assignedNurse ? 'Supervisors' : item.assignedNurse}: accept on your Vocura desk.</p>
      </section>) : <section className="wall-calm">
        <span className="wall-ok" aria-hidden="true"><Icon name="check"/></span>
        <h1>No urgent callers</h1>
        <p>This screen turns red and rings the moment one comes in.</p>
      </section>}
    </main>
    <footer className="wall-foot">
      <div><b className="num">{calls?.length ?? '–'}</b><span>on the line with Vocura</span></div>
      <div className={others.length ? 'wait' : ''}><b className="num">{others.length}</b><span>waiting for reception</span></div>
    </footer>
  </div>
}
