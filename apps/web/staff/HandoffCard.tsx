import {Fragment, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, elapsed} from '../lib/time'
import {useLive, type Handoff} from './data'
import {Person} from './parts'

export function Ticker({since, prefix = ''}: {since?: string, prefix?: string}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const start = since ? Date.parse(since) : NaN
  if (Number.isNaN(start)) return null
  return <span className="ticker num" title="Time since the caller asked for staff">{prefix}{elapsed(start, now)}</span>
}

const STEPS = ['Queued', 'Accepted', 'Joining', 'Joined']
const REACHED: Record<string, number> = {requested: 0, accepted: 1, joined: 3}
export function Steps({item, stage}: {item: Handoff, stage: string}) {
  const steps = STEPS
  const bad = stage === 'Failed or timed out' || stage === 'Connection lost'
  const reachedFull = Math.max(-1, ...item.history.map(event => REACHED[event.kind] ?? -1))
  // the last shown step the server has confirmed (-1: none yet)
  const reached = steps.filter(step => STEPS.indexOf(step) <= reachedFull).length - 1
  const at = bad ? (stage === 'Connection lost' ? steps.length - 1 : Math.min(reached + 1, steps.length - 1)) : Math.max(0, steps.indexOf(stage))
  const parts = steps.map((step, i) => ({
    label: bad && i === at ? stage : step,
    state: bad && i === at ? 'bad' : i < at || (!bad && stage === 'Joined') ? 'done' : i === at && !bad ? 'now' : '',
  }))
  const prefix: Record<string, string> = {done: 'Completed: ', now: 'Current: ', bad: 'Problem: ', '': 'Pending: '}
  return <ol className="steps-line" role="status" aria-label="Takeover progress">{parts.map((part, i) =>
    <Fragment key={i}><li className={part.state || undefined} aria-current={part.state === 'now' ? 'step' : undefined}>
      <span className="sr">{prefix[part.state]}</span><i aria-hidden="true">{part.state === 'done' ? <Icon name="check"/> : part.state === 'bad' ? <Icon name="x"/> : null}</i>{part.label}</li></Fragment>)}</ol>
}

// Who has been told about an urgent caller, and what happens next if nobody answers. Read from the handoff's own
// events, so it shows what really happened rather than what should have. Every desk is alerted at once; phones are
// alerted when nobody has accepted after `phonesAfter` seconds, and again later.
const REPAGE_AFTER = 180
export function Ladder({item, phones, privateScreen}: {item: Handoff, phones: boolean | null, privateScreen?: boolean}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const events = [...item.history].reverse()
  const reset = events.findIndex(e => e.kind === 'fallback' || e.kind === 'alerted')
  const find = (kind: string) => events.slice(0,reset < 0 ? undefined : reset + 1).find(event => event.kind === kind)
  const asked = item.history[0], alerted = find('alerted'), paged = find('paged'), repaged = find('repaged')
  // Upgrading an already joined call keeps the responder, even if the
  // original acceptance precedes the latest alert. Retired owners do not count.
  const back = find('fallback')
  const answered = item.owner ? events.find(e => e.kind === (item.confirmed ? 'confirmed' : 'accepted')) : undefined
  const start = Date.parse((back ?? alerted ?? asked)?.at ?? '')
  const due = (seconds: number) => Number.isNaN(start) ? null : Math.max(0, start + seconds * 1000 - now)
  const left = item.phonesAfter != null ? due(item.phonesAfter) : null
  const leftAgain = due(item.repeatAfter ?? REPAGE_AFTER)
  const steps: {label: string, note: string, state: 'done' | 'now' | 'next' | 'off'}[] = [
    {label: 'Vocura asked for staff', note: asked ? clock(asked.at) : '', state: 'done'},
    {label: 'Available to desks', note: alerted ? clock(alerted.at) : 'now', state: answered ? 'done' : alerted ? 'now' : 'next'},
  ]
  if (!phones) steps.push({label: 'Phone alerts off', note: 'set up in Settings', state: 'off'})
  else {
    steps.push({label: 'Pager accepted alert', note: paged ? clock(paged.at) : answered ? 'not needed' : left !== null ? 'in ' + elapsed(now - left, now) : 'if nobody answers',
      state: paged ? 'done' : answered ? 'off' : 'next'})
    if (paged && !answered) steps.push({label: 'Repeat alert accepted', note: repaged ? clock(repaged.at) : leftAgain !== null ? 'in ' + elapsed(now - leftAgain, now) : '',
      state: repaged ? 'done' : 'next'})
  }
  if (back) steps.push({label: 'Back to every desk', note: clock(back.at), state: answered && Date.parse(answered.at) > Date.parse(back.at) ? 'done' : 'now'})
  if (answered && (!back || Date.parse(answered.at) > Date.parse(back.at))) steps.push({label: (privateScreen ? 'Staff' : item.owner ?? 'Staff') + (item.confirmed ? ' confirmed contact' : ' accepted'), note: clock(answered.at), state: 'done'})
  if (find('page_failed') && !answered && events.find(e => ['page_failed','paged','repaged'].includes(e.kind))?.kind === 'page_failed')
    steps.push({label:'Pager unavailable', note:'retry pending', state:'now'})
  return <ol className="ladder" aria-label="Who has been alerted">{steps.map(step => <li key={step.label} className={step.state}>
    <i aria-hidden="true">{step.state === 'done' ? <Icon name="check"/> : step.state === 'off' ? <Icon name="x"/> : null}</i>
    <b>{step.label}</b><small className="num">{step.note}</small></li>)}</ol>
}

export default function HandoffCard({item, compact, phones = null}: {item: Handoff, compact?: boolean, phones?: boolean | null}) {
  const {accept, resolve, connection, joining, failed, setTimeline, stageOf} = useLive()
  const stage = stageOf(item)
  const urgent = item.urgency === 'Urgent'
  const review = item.urgency === 'Needs review'
  const tone = urgent ? 'urgent' : review ? 'review' : 'routine'
  const busy = connection.joined || joining !== null
  const context = [...Object.entries(item.context), ...(item.owner ? [['Taken by', item.owner]] : [])]
  const acceptable = item.canAccept && !item.ended && stage !== 'Joined'
  // Redaction placeholders are not quotes. Keep the order and count of private turns.
  const said: {text:string, hidden:boolean, count:number}[] = []
  for (const text of item.lastSaid ?? []) {
    const hidden = text === '(date of birth)'
    const last = said.at(-1)
    if (hidden && last?.hidden) last.count++
    else said.push({text, hidden, count:1})
  }
  return <li className={'hcard ' + tone + (item.ended ? ' ended' : '')} data-call={item.call} data-stage={stage}>
    <div className="hcard-band">
      <span className={'tag ' + (urgent ? 'urgent' : review ? 'wait' : 'ai')}>{(urgent || review) && <Icon name="alert"/>}{item.urgency}</span>
      <Person who={item.patient} fallback="Caller not identified yet"/>
      {!item.ended && stage !== 'Joined' && <Ticker since={item.history?.[0]?.at}/>}
    </div>
    <div className="hcard-body">
      <p className="hcard-reason">{item.reason}</p>
      {item.summary && item.summary !== item.reason && <p className="hcard-summary">{item.summary}</p>}
      {said.length > 0 && <figure className="hcard-said"><figcaption>Recent transcript</figcaption>
        <ol>{said.map((line, i) => <li key={i}>{line.hidden
          ? <small>Date of birth hidden{line.count > 1 ? ' × ' + line.count : ''}</small>
          : <>“{line.text}”</>}</li>)}</ol></figure>}
      {!compact && context.length > 0 && <dl className="facts">{context.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
      <div className="hcard-state"><span className="state-text">{item.ended ? 'Caller hung up' : item.owner && !item.canAccept ? item.owner + ' has this call' : item.state}</span></div>
      {urgent && !item.ended && !compact ? <Ladder item={item} phones={phones}/> : <Steps item={item} stage={stage}/>}
      {failed[item.call] && <p className="why"><Icon name="alert"/>Last attempt: {failed[item.call]}</p>}
      {item.canResolve && <form className="resolve" onSubmit={e => { e.preventDefault(); void resolve(item.call, new FormData(e.currentTarget).get('note')) }}>
        <p className="resolve-head" role="alert"><Icon name="flag"/>Record what happened</p>
        <label className="field"><span>Outcome</span><input name="note" required maxLength={500} placeholder="What you arranged, or who will follow up"/></label>
        <button className="btn primary sm">Mark resolved</button>
      </form>}
      <div className="hcard-acts">
        {acceptable && <button className={'btn ' + (urgent ? 'danger lg' : 'primary')} disabled={busy} onClick={() => void accept(item.call)}><Icon name="phone"/>Accept and talk</button>}
        {acceptable && urgent && <span className="muted">Joins with your microphone on.</span>}
        <button className="btn quiet sm" aria-label={'What happened on the call with ' + (item.patient?.name ?? 'this caller')} onClick={() => setTimeline(item.call)}><Icon name="clock"/>Call details</button>
      </div>
    </div>
  </li>
}
