import {useEffect, useState} from 'react'
import {Brand, Icon} from '../ui/Icons'
import {useLive} from './data'
import {urgentWaiting, useUrgentAlerts} from './alerts'
import {usePoll} from './poll'
import {Ladder, Ticker} from './HandoffCard'
import {waitingOn} from './views'

// For a TV or spare monitor where staff sit: calm when all is well, impossible to miss when an urgent caller
// waits. Read-only: staff accept on their own desk, where their microphone is.
export default function Wall() {
  const {queueStatus, handoffs, calls, callsUnavailable, live} = useLive()
  const alerts = useUrgentAlerts(handoffs, false, 'Wall screen')
  const phones = usePoll<{configured: boolean}>('/api/staff/pager').data?.configured ?? null
  const [now, setNow] = useState(new Date())
  useEffect(() => { const timer = setInterval(() => setNow(new Date()), 15000); return () => clearInterval(timer) }, [])
  const waiting = urgentWaiting(handoffs)
  const urgent = (handoffs ?? []).filter(i => i.urgency === 'Urgent' && !i.ended && !i.confirmed)
  const review = (handoffs ?? []).filter(i => i.urgency === 'Urgent' && i.ended).length
  const first = waiting[0] ?? urgent[0]
  const others = waitingOn(handoffs).filter(item => item.urgency !== 'Urgent')
  const time = now.toLocaleTimeString('en-IN', {timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit'})

  const heading = waiting.length ? waiting.length + (waiting.length === 1 ? ' person needs' : ' people need') + ' help now' : 'Staff are connecting'
  const reason = first?.state === 'Priority line pending' ? 'Waiting for a free priority line.' : waiting.length ? 'Answer at any reception desk.' : 'Not yet confirmed that they can hear each other.'

  return <div className={'wall' + (urgent.length ? ' red' : '')}>
    <p className="sr" aria-live="assertive">{first && heading + '. ' + reason}</p>
    <header className="wall-top"><Brand sub="Urgent callers"/>
      <span className={'live-state ' + (queueStatus ? 'reconnecting' : live)}><span className="live-dot" aria-hidden="true"/>{queueStatus ? 'Queue unavailable' : live === 'live' ? 'Live' : 'Reconnecting'}</span>
      {!alerts.soundReady && alerts.sound && <button className="wall-sound"><Icon name="bell"/>Click once so this screen can ring</button>}
      <time className="num">{time}</time></header>
    <main className="wall-main">
      {queueStatus && <h2 role="alert">{queueStatus}</h2>}
      {first ? <section className="wall-urgent">
        <p className="wall-kicker"><Icon name="alert"/>{waiting.length ? 'Urgent caller waiting' : 'Checking staff connection'} <Ticker since={first.history[0]?.at}/></p>
        <h1>{heading}</h1>
        <p className="wall-reason">{reason}</p>
        <Ladder item={first} phones={phones} privateScreen/>
      </section> : !queueStatus && <section className={'wall-calm' + (review ? ' review' : '')}>
        <span className="wall-ok" aria-hidden="true"><Icon name={review ? "clock" : "check"}/></span>
        <h1>{review ? 'An urgent call ended early' : 'No urgent callers'}</h1>
        <p>{review ? 'Open a reception desk and check on the caller.' : 'This screen turns red and rings when someone needs help.'}</p>
      </section>}
      {review > 0 && <h2>{review} urgent {review === 1 ? 'call' : 'calls'} to check</h2>}
    </main>
    <footer className="wall-foot">
      <div><b className="num">{callsUnavailable ? '–' : calls?.length ?? '–'}</b><span>{callsUnavailable ? 'Live call count unavailable' : 'on the phone with the receptionist'}</span></div>
      <div className={others.length ? 'wait' : ''}><b className="num">{queueStatus ? '–' : others.length}</b><span>{queueStatus ? 'Staff queue unavailable' : 'waiting for a person'}</span></div>
    </footer>
  </div>
}
