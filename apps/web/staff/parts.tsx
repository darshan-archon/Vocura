import React, {useMemo, useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {clock} from '../lib/time'
import {useLive, type ActiveCall, type Booking, type Caller} from './data'
import {usePoll} from './poll'
import type {FrontDesk} from './hospital'
import {LANGUAGE, say, type Actor} from './words'

export function Panel({title, aside, children, id, className, count, scrolls}: {title: string, aside?: React.ReactNode, children: React.ReactNode,
  id?: string, className?: string, count?: number | null, scrolls?: boolean}) {
  const heading = (id ?? title.toLowerCase().replace(/[^a-z]+/g, '-')) + '-title'
  return <section className={'panel' + (className ? ' ' + className : '')} aria-labelledby={heading} id={id} tabIndex={scrolls ? 0 : undefined}>
    <header className="panel-head"><h2 id={heading}>{title}{count != null && <span className="panel-count num">{count}</span>}</h2>
      {aside && <div className="panel-aside">{aside}</div>}</header>
    {children}
  </section>
}

export function Empty({icon, title, children}: {icon: IconName, title: string, children?: React.ReactNode}) {
  return <div className="empty"><span className="empty-icon"><Icon name={icon}/></span><div><b>{title}</b>{children && <div className="empty-description">{children}</div>}</div></div>
}

// A patient as staff know them: name first, MRN beside it. New callers show the name they gave.
export function Person({who, fallback = 'Caller not identified yet', size}: {who?: Caller | {name: string, mrn?: string}, fallback?: string, size?: 'lg'}) {
  if (!who) return <span className="person unknown">{fallback}</span>
  const mrn = 'mrn' in who ? who.mrn : undefined
  const fresh = 'new' in who && who.new
  return <span className={'person' + (size ? ' ' + size : '')}><b>{who.name}</b>
    {mrn ? <span className="mrn">MRN <span className="num">{mrn}</span></span> : fresh ? <span className="mrn new">New patient</span> : null}</span>
}

export function Lang({code}: {code?: string}) {
  if (!code) return null
  const hindi = code.startsWith('hi')
  return <span className="lang-tag" lang={hindi ? 'hi' : 'en'}>{LANGUAGE[code] ?? code}</span>
}

// Where the call is in its journey, from the API's stage label. Purely a reading aid for the stage text beside it.
const JOURNEY = ['Greeting', 'Details', 'Confirming', 'Done']
function journeyOf(stage: string) {
  if (/confirmed|complete|cancelled/i.test(stage)) return 3
  if (/confirmation/i.test(stage)) return 2
  if (/Registration|verification|review|messages|desk|check-in|status|follow-up|recovery/i.test(stage)) return 1
  return 0
}

function CallRow({item}: {item: ActiveCall}) {
  const {accept, connection, joining, setTimeline, handback, queueStatus} = useLive()
  const busy = connection.joined || joining !== null
  const staff = item.stage === 'Staff handoff'
  const step = journeyOf(item.stage)
  const mine = connection.call === item.call && connection.joined
  const name = item.patient?.name ?? 'caller'
  return <li className={'callrow' + (staff ? ' staff' : '') + (mine ? ' mine' : '')} data-call={item.call}>
    <span className={'voice' + (staff ? ' held' : '')} aria-hidden="true"><i/><i/><i/><i/></span>
    <div className="callrow-main">
      <div className="callrow-top"><Person who={item.patient}/><Lang code={item.language}/>
        {mine && <span className="tag live">{connection.mode === 'listen' ? 'You are listening' : 'You are speaking'}</span>}</div>
      <div className="callrow-stage"><span className={staff ? 'stage-staff' : ''}>{item.resolved ? 'Outcome recorded' : staff ? 'Checking handoff status…' : item.stage}</span>
        {!staff && <span className="journey" aria-hidden="true">{JOURNEY.map((label, i) => <i key={label} className={i <= step ? 'on' : ''} title={label}/>)}</span>}</div>
    </div>
    <div className="callrow-acts">
      {!busy && !staff && !item.resolved && !queueStatus && <div className="supervise">
        <button className="btn sm" title="Hear the call. Your microphone stays off." onClick={() => void accept(item.call, 'listen')}><Icon name="ear"/>Listen</button>
        <button className="btn sm" title="Talk to the caller while the automated receptionist stays on." onClick={() => void accept(item.call, 'join')}><Icon name="join"/>Join in</button>
        <button className="btn sm" title="Talk to the caller yourself. The automated receptionist goes quiet." onClick={() => void accept(item.call, 'takeover')}><Icon name="take"/>Take over</button>
      </div>}
      {item.resolved && !busy && <button className="btn sm go" onClick={() => void handback(item.call)}><Icon name="back"/>Hand back to the receptionist</button>}
      <button className="btn sm quiet" aria-label={'What has happened on the call with ' + name} onClick={() => setTimeline(item.call)}><Icon name="clock"/>What happened so far</button>
    </div>
  </li>
}

export function CallList({calls}: {calls: ActiveCall[] | null}) {
  const {callsUnavailable} = useLive()
  if (callsUnavailable) return <p className="notice warn" role="status"><Icon name="refresh"/>Live call status is unavailable. Reconnecting…</p>
  if (calls === null) return <p className="muted" role="status">Checking for callers on the line…</p>
  if (!calls.length) return <p className="quiet-line"><Icon name="phone"/>The line is free. Calls show here while they are happening.</p>
  return <><ul className="calllist">{calls.map(item => <CallRow key={item.call} item={item}/>)}</ul>
    <p className="muted hint">Listening keeps your microphone off. Taking over lets you speak and quiets the automated receptionist.</p></>
}

type Line = {key: string, at: string, actor: Actor, text: string, who?: Caller | FrontDesk['patient'], call?: string, by?: string}

// One feed for the whole hospital: what Vocura did on calls, what staff did here, and what hospital staff did in the
// hospital system. The colour of each line says who acted.
export function Activity({limit = 12, front}: {limit?: number, front?: FrontDesk[] | null}) {
  const {events, setTimeline} = useLive()
  const vocura = useMemo(() => events.map(event => {
    const said = say(event)
    return said && {key: 'e' + event.seq, at: event.at, actor: said[0], text: said[1], call: event.call} as Line
  }).filter((line): line is Line => Boolean(line)), [events])
  const desk: Line[] = (front ?? []).map(row => ({key: 'h' + row.id, at: row.at, actor: 'hospital', text: row.words + (row.patient ? '' : ' ' + row.detail),
    who: row.patient, by: row.actor}))
  const lines = [...vocura, ...desk].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, limit)
  const calls = [...new Set(lines.map(line => line.call).filter(Boolean))].sort()
  const names = usePoll<Record<string, Caller>>(calls.length ? '/api/staff/desk/callers?' + calls.map(c => 'call=' + c).join('&') : null)
  if (!lines.length) return <Empty icon="wave" title="Nothing has happened yet">Bookings, answers, handoffs and changes made in the hospital system appear here as they happen.</Empty>
  return <ol className="feed">{lines.map(line => {
    const who = line.who ?? (line.call ? names.data?.[line.call] : undefined)
    return <li key={line.key} className={'by-' + line.actor} data-call={line.call}>
      <time className="num" dateTime={line.at}>{clock(line.at)}</time>
      <div><p className="feed-text">{line.text}</p>
        <p className="feed-who">{who && <Person who={who}/>}
          <span className="feed-actor">{line.actor === 'ai' ? 'Vocura' : line.actor === 'hospital' ? 'Hospital staff' + (line.by ? ', ' + line.by : '') : line.actor === 'staff' ? 'Staff' : 'Routing'}</span>
          {line.call && <button className="linkish" onClick={() => setTimeline(line.call!)}>Call details</button>}</p></div>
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

export function Note({value}: {value: {ok: boolean, text: string} | null}) {
  if (!value) return null
  return <p className={'notice ' + (value.ok ? 'ok' : 'bad')} role={value.ok ? 'status' : 'alert'}><Icon name={value.ok ? 'check' : 'alert'}/>{value.text}</p>
}

export function DeskTabs<T extends string>({label, items, selected, onSelect}: {
  label: string, items: [T, string][], selected: T, onSelect: (tab: T) => void
}) {
  function move(e: React.KeyboardEvent<HTMLDivElement>) {
    const current = items.findIndex(([id]) => id === selected)
    const index = {Home: 0, End: items.length - 1, ArrowLeft: (current + items.length - 1) % items.length,
      ArrowRight: (current + 1) % items.length}[e.key]
    if (index === undefined) return
    e.preventDefault()
    e.currentTarget.querySelectorAll('button')[index].focus()
    onSelect(items[index][0])
  }
  return <div className="tabs" role="tablist" aria-label={label} onKeyDown={move}>
    {items.map(([id, text]) => <button key={id} id={'tab-' + id} role="tab" aria-selected={selected === id}
      aria-controls="desk-tab-content" tabIndex={selected === id ? 0 : -1} className={selected === id ? 'on' : ''}
      onClick={() => onSelect(id)}>{text}</button>)}
  </div>
}
