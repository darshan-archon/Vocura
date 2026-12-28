import {useEffect, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, elapsed} from '../lib/time'
import {personName} from '../lib/auth'
import {script} from '../patient/Conversation'
import {useLive, type Handoff} from './data'
import {CallBrief, Lang, Person} from './parts'
import {levelOf, whyStaff} from './words'

export function Ticker({since, prefix = ''}: {since?: string, prefix?: string}) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const start = since ? Date.parse(since) : NaN
  if (Number.isNaN(start)) return null
  return <span className="ticker num" title="Time since the caller asked for staff">{prefix}{elapsed(start, now)}</span>
}

// An answer that was only a number, a date or a code is hidden, so there is nothing in it to read.
const PRIVATE = /^(\((date of birth|phone number|code|number|date|email)\)|•{6}\d{4})$/
// Said by the desk itself when it passes a call on; the brief above says the same thing better.
const ROUTINE = /^(Returning )?[Cc]aller was /
const FACTS = ['Caller role', 'Authorized access', 'Arrival assistance']
// How a call ends, in one press. Nobody has to write a note.
const ENDED = ['Sorted out on the call', 'Booked or changed a visit']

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

export default function HandoffCard({item, compact, phones = null, record}: {item: Handoff, compact?: boolean, phones?: boolean | null, record?: (patient: number) => void}) {
  const {accept, resolve, connection, joining, failed, setTimeline, stageOf, calls, callsUnavailable} = useLive()
  const stage = stageOf(item)
  const [saving, setSaving] = useState(false)
  const [number, setNumber] = useState<string | null>(null)      // asked for only when they gave none on the call
  async function saveOutcome(how: string, callBack?: {phone?: string}) {
    setSaving(true)
    try { if (await resolve(item.call, how, callBack) === 'number') setNumber(number ?? '') }
    finally { setSaving(false) }
  }
  const urgent = item.urgency === 'Urgent'
  const review = !urgent && levelOf(item) <= 2
  const tone = urgent ? 'urgent' : review ? 'review' : 'routine'
  const busy = connection.joined || joining !== null
  const correction = item.context['Caller correction']
  const callerUpdate = item.context['Caller update']
  const context = Object.entries(item.context).filter(([key]) => FACTS.includes(key))
  const acceptable = item.canAccept && !item.ended && !item.owner && !item.confirmed
  const mine = connection.joined && connection.call === item.call && !!connection.attempt && connection.attempt === item.attempt
  const lost = item.state === 'Connection lost' || connection.state === 'Reconnecting'
  const language = callsUnavailable ? undefined : calls?.find(row => row.call === item.call)?.language
  const state = item.ended ? 'Call ended' : item.state === 'Connection lost' ? item.state
    : joining === item.call ? 'Connecting…'
    : mine ? (lost ? 'Reconnecting…' : item.confirmed ? 'You are talking to them' : 'Your call: check you can hear each other')
    : item.owner ? personName(item.owner) + (item.confirmed ? ' is talking to them' : ' has this call') : item.state === 'Queued' ? 'Waiting for staff' : item.state
  // The caller's own last words: all that were kept for an urgent call, the latest one otherwise.
  const said = (item.lastSaid ?? []).filter(text => !PRIVATE.test(text)).slice(urgent ? -3 : -1)
  return <li id={'request-' + item.call} tabIndex={-1} className={'hcard ' + tone + (item.ended ? ' ended' : '')} data-call={item.call} data-stage={stage}>
    <div className="hcard-band">
      <span className={'tag ' + (urgent ? 'urgent' : review ? 'wait' : 'ai')}>{(urgent || review) && <Icon name="alert"/>}{item.levelName ?? item.urgency}</span>
      <Person who={item.patient} fallback="Caller not identified"/><Lang code={language}/>
      {!item.ended && !item.owner && <Ticker since={item.history?.[0]?.at}/>}
    </div>
    <div className="hcard-body">
      <div className="request-label"><p className="hcard-reason">{whyStaff(item.reason)}</p>
        <span className="state-text">{state}</span></div>
      {callerUpdate && <p role="status" className="hcard-summary"><strong>Caller update</strong> · {callerUpdate}</p>}
      {correction && <p role="status" className="hcard-summary"><strong>The caller corrected this:</strong> {correction}</p>}
      {item.summary && item.summary !== item.reason && !ROUTINE.test(item.summary) && <p className="hcard-summary">{item.summary}</p>}
      <div className="hcard-known"><CallBrief brief={item.brief} now={false}/>
        {said.length > 0 ? <ol className="hcard-said" aria-label="What they last said">{said.map((line, i) => <li key={i} lang={script(line)}>“{line}”</li>)}</ol>
          : urgent && <p>Nothing they said could be shown. Ask the caller directly.</p>}</div>
      {item.number && !item.ended && <p className="hcard-number"><Icon name="phone"/>Number <span className="num">{item.number.slice(0, 2)}•• ••{item.number.slice(-2)}</span> is saved in case the line drops</p>}
      {acceptable && <div className="hcard-acts">
        <button className={'btn ' + (urgent ? 'danger lg' : 'primary')} disabled={busy} onClick={() => void accept(item.call)}><Icon name="phone"/>Accept and talk</button>
        {busy && <span className="muted">{joining === item.call ? 'Connecting to caller…' : 'You are on another call. Ask another desk to answer.'}</span>}
      </div>}
      {!compact && context.length > 0 && <dl className="facts">{context.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
      {urgent && !item.ended && !item.owner && phones === false && <span className="paging-note">Staff phones are not alerted, so someone here must answer.</span>}
      {!item.owner && failed[item.call] && <p className="why"><Icon name="alert"/>Last attempt: {failed[item.call]}</p>}
      {item.canResolve && mine && !lost && <div className="resolve" role="group" aria-label="How did it end?">
        <p className="resolve-head">How did it end?</p>
        {ENDED.map(how => <button key={how} className="btn sm" disabled={saving} onClick={() => void saveOutcome(how)}>{how}</button>)}
        {number === null ? <button className="btn sm" disabled={saving} onClick={() => void saveOutcome('Calling them back', {})}>I will call them back</button>
          : <form className="inline-form" onSubmit={e => { e.preventDefault(); void saveOutcome('Calling them back', {phone: number}) }}>
            <label className="field"><span>Their mobile number</span><input type="tel" inputMode="numeric" autoFocus required pattern="[0-9 +]{10,16}" value={number} onChange={e => setNumber(e.target.value)}/></label>
            <button className="btn sm" disabled={saving}>Add to call backs</button></form>}
      </div>}
      <div className="hcard-acts">
        {record && item.patient?.id != null && <button className="btn quiet sm" onClick={() => record(item.patient!.id!)}><Icon name="person"/>Patient record</button>}
        <button className="linkish" aria-label={'Read the call with ' + (item.patient?.name ?? 'this caller')} onClick={() => setTimeline(item.call)}>Read the call</button>
        {urgent && !item.ended && !item.confirmed && !compact && <details className="alert-details"><summary>Who has been alerted</summary><Ladder item={item} phones={phones}/></details>}
      </div>
    </div>
  </li>
}
