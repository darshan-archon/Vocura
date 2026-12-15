import React, {useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {clock, shortCall} from '../lib/time'
import {useLive, type ActiveCall, type Booking} from './data'
import {EVENT_LABEL, eventDetail, eventTone} from './Timeline'

export function Panel({title, aside, children, id, className}: {title: string, aside?: React.ReactNode, children: React.ReactNode, id?: string, className?: string}) {
  const heading = (id ?? title.toLowerCase().replace(/[^a-z]+/g, '-')) + '-title'
  return <section className={'panel' + (className ? ' ' + className : '')} aria-labelledby={heading} id={id}>
    <header className="panel-head"><h2 id={heading}>{title}</h2>{aside && <div className="panel-aside">{aside}</div>}</header>
    {children}
  </section>
}

export function Empty({icon, title, children}: {icon: IconName, title: string, children?: React.ReactNode}) {
  return <div className="empty"><span className="empty-icon"><Icon name={icon}/></span><div><b>{title}</b>{children && <p>{children}</p>}</div></div>
}

// Where the call is in its journey, from the API's stage label. Purely a reading aid for the stage text beside it.
const JOURNEY = ['Greeting', 'Details', 'Confirming', 'Done']
function journeyOf(stage: string) {
  if (/confirmed|complete|cancelled/i.test(stage)) return 3
  if (/confirmation/i.test(stage)) return 2
  if (/Registration|verification|review|messages|desk|check-in|status|follow-up|recovery/i.test(stage)) return 1
  return 0
}

export function CallRow({item, controls}: {item: ActiveCall, controls?: boolean}) {
  const {accept, connection, joining, setTimeline, handback} = useLive()
  const busy = connection.joined || joining !== null
  const staff = item.stage === 'Staff handoff'
  const step = journeyOf(item.stage)
  const mine = connection.call === item.call && connection.joined
  return <li className={'callrow' + (staff ? ' staff' : '') + (mine ? ' mine' : '')}>
    <span className={'live-dot' + (staff ? ' wait' : '')} aria-hidden="true"></span>
    <div className="callrow-main">
      <div className="callrow-top"><b>Call <span className="num">{shortCall(item.call)}</span></b>
        <span className="lang-chip" lang={item.language === 'hi-IN' ? 'hi' : 'en'}>{item.language === 'hi-IN' ? 'हिन्दी' : 'English'}</span>
        {mine && <span className="tag live">You are on this call</span>}</div>
      <div className="callrow-stage"><span className={staff ? 'stage-staff' : ''}>{item.stage}</span>
        {!staff && <span className="journey" aria-hidden="true">{JOURNEY.map((label, i) => <i key={label} className={i <= step ? 'on' : ''} title={label}/>)}</span>}</div>
    </div>
    <div className="callrow-acts">
      {controls && <>
        <button className="btn sm" disabled={busy} onClick={() => void accept(item.call, 'listen')}><Icon name="ear"/>Listen Live</button>
        <button className="btn sm" disabled={busy} onClick={() => void accept(item.call, 'join')}><Icon name="join"/>Join Call</button>
        <button className="btn sm" disabled={busy || item.resolved} onClick={() => void accept(item.call, 'takeover')}><Icon name="take"/>Takeover</button>
        {item.resolved && <button className="btn sm go" disabled={busy && !mine} onClick={() => void handback(item.call)}><Icon name="back"/>Hand back to AI</button>}
      </>}
      <button className="icon-btn" aria-label={'Open timeline for ' + shortCall(item.call)} onClick={() => setTimeline(item.call)}><Icon name="clock"/></button>
    </div>
  </li>
}

export function CallList({controls, limit}: {controls?: boolean, limit?: number}) {
  const {calls, callsUnavailable} = useLive()
  if (callsUnavailable) return <p className="notice warn" role="status"><Icon name="refresh"/>Live call status is unavailable. Reconnecting…</p>
  if (calls === null) return <p className="muted" role="status">Checking for callers on the line…</p>
  if (!calls.length) return <Empty icon="phone" title="No one is on the line">New calls appear here the moment a caller connects.</Empty>
  return <ul className="calllist">{calls.slice(0, limit).map(item => <CallRow key={item.call} item={item} controls={controls}/>)}</ul>
}

export function Activity({limit}: {limit?: number}) {
  const {events, setTimeline} = useLive()
  if (!events.length) return <Empty icon="wave" title="No activity yet">Bookings, guide answers and staff handoffs are logged here as they happen.</Empty>
  return <ol className="feed">{[...events].reverse().slice(0, limit).map(event => {
    const detail = eventDetail(event)
    return <li key={event.seq} className={eventTone(event.kind)}>
      <time className="num" dateTime={event.at}>{clock(event.at)}</time>
      <div><b>{EVENT_LABEL[event.kind] ?? event.kind}</b>
        <p><button className="linkish" onClick={() => setTimeline(event.call)}>Call {shortCall(event.call)}</button>{detail.filter(([k]) => k !== 'Action').slice(0, 3).map(([k, v]) => <span key={k}>{k} <b>{v}</b></span>)}</p></div>
    </li>})}</ol>
}

export const VISIT_TONE: Record<string, string> = {'Waiting': 'wait', 'In progress': 'ai', 'Completed': 'live'}
export function VisitActions({row}: {row: Booking}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function advance(status: string) {
    setBusy(true)
    try {
      const response = await fetch('/api/staff/visits/' + encodeURIComponent(row.reference) + '/status', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({status})})
      if (!response.ok) throw Error()
      setError('')
    } catch { setError('Could not update. The patient may not have checked in yet.') } finally { setBusy(false) }
  }
  return <span className="visit-acts">
    {row.visitStatus === 'Waiting' && <button className="btn sm primary" disabled={busy} onClick={() => void advance('In progress')}>Start visit</button>}
    {row.visitStatus === 'In progress' && <button className="btn sm go" disabled={busy} onClick={() => void advance('Completed')}>Complete visit</button>}
    {error && <small className="err" role="alert">{error}</small>}
  </span>
}
