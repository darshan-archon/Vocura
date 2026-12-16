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

const STEPS = ['Queued', 'Alert delivered', 'Accepted', 'Joining', 'Joined']
const REACHED: Record<string, number> = {requested: 0, alerted: 1, accepted: 2, joined: 4}
export function Steps({item, stage}: {item: Handoff, stage: string}) {
  const steps = STEPS.filter(step => step !== 'Alert delivered' || item.destination || stage === 'Alert delivered')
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
// events, so it shows what really happened rather than what should have.
export function Ladder({item, phones}: {item: Handoff, phones: boolean | null}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const find = (kind: string) => item.history.find(event => event.kind === kind)
  const alerted = find('alerted'), fallback = find('fallback'), answered = find('joined') ?? find('accepted')
  const nurse = alerted && !alerted.detail.fallback ? String(alerted.detail.nurse || item.assignedNurse || 'Nurse on duty') : null
  const toSupervisors = Boolean(fallback || alerted?.detail.fallback)
  const due = alerted && item.escalatesAt ? Date.parse(alerted.at) + item.escalatesAt * 1000 : NaN
  const left = Number.isNaN(due) ? null : Math.max(0, due - now)
  const steps: {label: string, note: string, state: 'done' | 'now' | 'next' | 'off'}[] = [
    {label: 'Vocura asked for a person', note: item.history[0] ? clock(item.history[0].at) : '', state: 'done'},
    nurse ? {label: nurse + ' alerted', note: phones ? 'every desk and phone' : 'every open desk', state: answered || toSupervisors ? 'done' : 'now'}
      : {label: 'No nurse on duty', note: 'went straight to supervisors', state: 'off'},
    {label: 'Supervisors alerted', note: toSupervisors ? (fallback ? clock(fallback.at) : 'now') : left !== null ? 'in ' + elapsed(now - left, now) : 'if nobody answers',
      state: toSupervisors ? (answered ? 'done' : 'now') : 'next'},
    {label: phones ? 'Phones rang' : 'Phone alerts off', note: phones ? 'every alert above' : 'set up in Settings', state: phones ? (alerted ? 'done' : 'next') : 'off'},
  ]
  if (answered) steps.push({label: (item.owner ?? 'Staff') + ' answered', note: clock(answered.at), state: 'done'})
  return <ol className="ladder" aria-label="Who has been alerted">{steps.map(step => <li key={step.label} className={step.state}>
    <i aria-hidden="true">{step.state === 'done' ? <Icon name="check"/> : step.state === 'off' ? <Icon name="x"/> : null}</i>
    <b>{step.label}</b><small className="num">{step.note}</small></li>)}</ol>
}

export default function HandoffCard({item, compact, nurse, phones = null}: {item: Handoff, compact?: boolean, nurse?: boolean, phones?: boolean | null}) {
  const {accept, resolve, connection, joining, failed, setTimeline, stageOf} = useLive()
  const stage = stageOf(item)
  const urgent = item.urgency === 'Urgent'
  const review = item.urgency === 'Needs review'
  const tone = urgent ? 'urgent' : review ? 'review' : 'routine'
  const busy = connection.joined || joining !== null
  const context = [...Object.entries(item.context), ...(item.assignedNurse ? [['Assigned nurse', item.assignedNurse]] : []), ...(item.owner ? [['Taken by', item.owner]] : [])]
  const nurseOutcome = item.destination === 'Triage nurse'
  const acceptable = item.canAccept && !item.ended && stage !== 'Joined'
  return <li className={'hcard ' + tone + (item.ended ? ' ended' : '')} data-call={item.call} data-stage={stage}>
    <div className="hcard-band">
      <span className={'tag ' + (urgent ? 'urgent' : review ? 'wait' : 'ai')}>{(urgent || review) && <Icon name="alert"/>}{item.urgency}</span>
      <Person who={item.patient} fallback="Caller not identified yet"/>
      {!item.ended && stage !== 'Joined' && <Ticker since={item.history?.[0]?.at}/>}
    </div>
    <div className="hcard-body">
      <p className="hcard-reason">{item.reason}</p>
      {item.summary && item.summary !== item.reason && <p className="hcard-summary">{item.summary}</p>}
      {!compact && context.length > 0 && <dl className="facts">{context.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
      <div className="hcard-state">
        {item.destination && !compact && <span className="route"><Icon name="right"/>Routed to {item.destination}</span>}
        <span className="state-text">{item.ended ? 'Caller hung up' : item.state}</span>
      </div>
      {urgent && !item.ended && !compact ? <Ladder item={item} phones={phones}/> : <Steps item={item} stage={stage}/>}
      {failed[item.call] && <p className="why"><Icon name="alert"/>Last attempt: {failed[item.call]}</p>}
      {item.canResolve && <form className="resolve" onSubmit={e => { e.preventDefault(); void resolve(item.call, new FormData(e.currentTarget).get('note')) }}>
        <p className="resolve-head" role="alert"><Icon name="flag"/>{nurseOutcome ? 'Record the handoff outcome' : 'Supervisor follow-up required'}</p>
        <label className="field"><span>Outcome</span><input name="note" required maxLength={500} placeholder={nurseOutcome ? 'What you advised or arranged' : 'What happened and who followed up'}/></label>
        <button className="btn primary sm">{nurseOutcome ? 'Complete handoff' : 'Resolve fallback'}</button>
      </form>}
      <div className="hcard-acts">
        {acceptable && <button className={'btn ' + (urgent ? 'danger' : 'primary') + (nurse ? ' lg' : '')} disabled={busy} onClick={() => void accept(item.call)}><Icon name="phone"/>Accept and join</button>}
        {acceptable && nurse && <span className="muted">Joins with your microphone on.</span>}
        <button className="btn quiet sm" aria-label={'What happened on the call with ' + (item.patient?.name ?? 'this caller')} onClick={() => setTimeline(item.call)}><Icon name="clock"/>Call details</button>
      </div>
    </div>
  </li>
}
