import {Fragment, useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, elapsed} from '../lib/time'
import {personName} from '../lib/auth'
import {useLive, type Handoff} from './data'
import {Lang, Person} from './parts'
import {whyStaff} from './words'

export function Ticker({since, prefix = ''}: {since?: string, prefix?: string}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const start = since ? Date.parse(since) : NaN
  if (Number.isNaN(start)) return null
  return <span className="ticker num" title="Time since the caller asked for staff">{prefix}{elapsed(start, now)}</span>
}

const REDACTED: Record<string, string> = {
  '(date of birth)': 'Date of birth hidden', '(phone number)': 'Phone response hidden',
  '(code)': 'Code hidden', '(number)': 'Number hidden', '(date)': 'Date hidden', '(email)': 'Email hidden',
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
    label: bad && i === at ? stage : step === 'Queued' ? 'Waiting' : step,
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
    {label: 'Caller asked for staff', note: asked ? clock(asked.at) : '', state: 'done'},
    {label: 'Shown on every desk', note: alerted ? clock(alerted.at) : 'now', state: answered ? 'done' : alerted ? 'now' : 'next'},
  ]
  if (phones == null) steps.push({label: 'Staff phones: unknown', note: 'check Settings', state: 'off'})
  else if (!phones) steps.push({label: 'Staff phones: not set up', note: 'set up in Settings', state: 'off'})
  else {
    steps.push({label: 'Staff phones alerted', note: paged ? clock(paged.at) : answered ? 'not needed' : left !== null ? 'in ' + elapsed(now - left, now) : 'if nobody answers',
      state: paged ? 'done' : answered ? 'off' : 'next'})
    if (paged && !answered) steps.push({label: 'Staff phones alerted again', note: repaged ? clock(repaged.at) : leftAgain !== null ? 'in ' + elapsed(now - leftAgain, now) : '',
      state: repaged ? 'done' : 'next'})
  }
  if (back) steps.push({label: 'Back to every desk', note: clock(back.at), state: answered && Date.parse(answered.at) > Date.parse(back.at) ? 'done' : 'now'})
  if (answered && (!back || Date.parse(answered.at) > Date.parse(back.at))) steps.push({label: (privateScreen ? 'Staff' : item.owner ? personName(item.owner) : 'Staff') + (item.confirmed ? ' is talking to them' : ' accepted'), note: clock(answered.at), state: 'done'})
  if (find('page_failed') && !answered && events.find(e => ['page_failed','paged','repaged'].includes(e.kind))?.kind === 'page_failed')
    steps.push({label:'Could not alert staff phones', note:'retry pending', state:'now'})
  return <ol className="ladder" aria-label="Who has been alerted">{steps.map(step => <li key={step.label} className={step.state}>
    <i aria-hidden="true">{step.state === 'done' ? <Icon name="check"/> : step.state === 'off' ? <Icon name="x"/> : null}</i>
    <b>{step.label}</b><small className="num">{step.note}</small></li>)}</ol>
}

export default function HandoffCard({item, compact, phones = null}: {item: Handoff, compact?: boolean, phones?: boolean | null}) {
  const {accept, resolve, connection, joining, failed, setTimeline, stageOf, calls, callsUnavailable} = useLive()
  const stage = stageOf(item)
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)
  async function saveOutcome() {
    if (saving || !note.trim()) return
    setSaving(true)
    try { await resolve(item.call, note.trim()) }
    finally { setSaving(false) }
  }
  const urgent = item.urgency === 'Urgent'
  const review = item.urgency === 'Needs review'
  const tone = urgent ? 'urgent' : review ? 'review' : 'routine'
  const busy = connection.joined || joining !== null
  const correction = item.context['Caller correction']
  const context = Object.entries(item.context).filter(([key]) => key !== 'Caller correction')
  const acceptable = item.canAccept && !item.ended && !item.owner && !item.confirmed
  const mine = connection.joined && connection.call === item.call && !!connection.attempt && connection.attempt === item.attempt
  const lost = item.state === 'Connection lost' || connection.state === 'Reconnecting'
  const language = callsUnavailable ? undefined : calls?.find(row => row.call === item.call)?.language
  const state = item.ended ? 'Call ended' : item.state === 'Connection lost' ? item.state
    : joining === item.call ? 'Connecting…'
    : mine ? (lost ? 'Reconnecting…' : item.confirmed ? 'You are talking to them' : 'Your call: check you can hear each other')
    : item.owner ? personName(item.owner) + (item.confirmed ? ' is talking to them' : ' has this call') : item.state === 'Queued' ? 'Waiting for staff' : item.state
  // Redaction placeholders are not quotes. Keep the order and count of private turns.
  const said: {text:string, hidden:boolean, count:number}[] = []
  for (const text of item.lastSaid ?? []) {
    const hidden = Object.hasOwn(REDACTED, text) || /^•{6}\d{4}$/.test(text)
    const last = said.at(-1)
    if (hidden && last?.hidden && last.text === text) last.count++
    else said.push({text, hidden, count:1})
  }
  return <li id={'request-' + item.call} tabIndex={-1} className={'hcard ' + tone + (item.ended ? ' ended' : '')} data-call={item.call} data-stage={stage}>
    <div className="hcard-band">
      <span className={'tag ' + (urgent ? 'urgent' : review ? 'wait' : 'ai')}>{(urgent || review) && <Icon name="alert"/>}{item.urgency}</span>
      <Person who={item.patient} fallback="Unidentified caller"/><Lang code={language}/>
      {!item.ended && !item.owner && <Ticker since={item.history?.[0]?.at}/>}
    </div>
    <div className="hcard-body">
      <div className="request-label"><p className="hcard-reason">{whyStaff(item.reason)}</p>
        <span className="state-text">{state}</span></div>
      {correction && <p role="status" className="hcard-summary"><strong>The caller corrected this:</strong> {correction}</p>}
      {acceptable && <div className="hcard-acts">
        <button className={'btn ' + (urgent ? 'danger lg' : 'primary')} disabled={busy} onClick={() => void accept(item.call)}><Icon name="phone"/>Accept and talk</button>
        <span className="muted">{busy ? (joining === item.call ? 'Connecting to caller…' : 'You are on another call. Ask another desk to answer.') : 'Your microphone turns on and the automated receptionist goes quiet.'}</span>
      </div>}
      {item.summary && item.summary !== item.reason && item.summary !== 'Caller was speaking with outpatient reception.' && <p className="hcard-summary">{item.summary}</p>}
      {urgent && !said.some(line => !line.hidden) && <p className="hcard-summary">No caller words available to show. Check directly with the caller.</p>}
      {said.length > 0 && <figure className="hcard-said"><figcaption>What they just said (automatic transcript)</figcaption>
        <ol>{said.map((line, i) => <li key={i}>{line.hidden
          ? <small>{REDACTED[line.text] ?? 'Phone response hidden'}{line.count > 1 ? ' × ' + line.count : ''}</small>
          : <>“{line.text}”</>}</li>)}</ol></figure>}
      {!compact && context.length > 0 && <dl className="facts">{context.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
      {urgent && !item.ended && !item.owner && phones === false && <span className="paging-note">Staff phones are not alerted, so someone here must answer.</span>}
      {!item.owner && failed[item.call] && <p className="why"><Icon name="alert"/>Last attempt: {failed[item.call]}</p>}
      {item.canResolve && mine && !lost && <form className="resolve" onSubmit={e => { e.preventDefault(); void saveOutcome() }}>
        <p className="resolve-head"><Icon name="flag"/>Before you leave: note what you arranged</p>
        <label className="field"><span>Outcome</span><input name="note" value={note} onChange={e => setNote(e.target.value)} disabled={saving} required maxLength={500} placeholder="What you arranged, or who will follow up"/></label>
        <button className="btn primary sm" disabled={saving || !note.trim()}>{saving ? 'Saving…' : 'Mark resolved'}</button>
      </form>}
      <div className="hcard-acts">
        <details className="alert-details"><summary>{urgent ? 'Who has been alerted' : 'Progress'}</summary>
          {urgent && !item.ended && !compact ? <Ladder item={item} phones={phones}/> : <Steps item={item} stage={stage}/>}
        </details>
        <button className="btn quiet sm" aria-label={'What happened on the call with ' + (item.patient?.name ?? 'this caller')} onClick={() => setTimeline(item.call)}><Icon name="clock"/>What happened so far</button>
      </div>
    </div>
  </li>
}
