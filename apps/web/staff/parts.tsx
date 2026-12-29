import React, {useState} from 'react'
import {Icon, type IconName} from '../ui/Icons'
import {useLive, type ActiveCall, type Booking, type Brief, type Caller, type Did} from './data'
import {LANGUAGE} from './words'

// One broken part must never blank the whole desk: urgent callers still show, and the rest still works.
export class Safe extends React.Component<{children: React.ReactNode}, {broken: boolean}> {
  state = {broken: false}
  static getDerivedStateFromError() { return {broken: true} }
  render() {
    return this.state.broken ? <p className="notice warn" role="alert"><Icon name="alert"/>This part could not be shown.{' '}
      <button className="btn quiet sm" onClick={() => location.reload()}>Reload the page</button></p> : this.props.children
  }
}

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

const DID: Record<Did['kind'], IconName> = {done: 'check', staff: 'person', open: 'alert', quiet: 'info'}
// What came of a call, one short line each: a tick for done, an alert for something left open.
export function DidList({items}: {items: Did[]}) {
  return items.length ? <ul className="did">{items.map(d => <li key={d.text} className={'k-' + d.kind}><Icon name={DID[d.kind]}/><span>{d.text}</span></li>)}</ul> : null
}

// The same few lines wherever a call is on screen while it is going on, so nobody has to ask or open anything.
export function CallBrief({brief, now = true}: {brief?: Brief | null, now?: boolean}) {
  if (!brief) return null
  return <div className="gist"><p className="gist-want">{brief.wanted}</p>
    {brief.context?.map(line => <p key={line}>{line}</p>)}
    <DidList items={brief.did.filter(d => !d.handoff && (d.kind === 'done' || d.kind === 'open'))}/>
    {now && brief.now && <p className="gist-now"><span>Now</span>{brief.now}</p>}</div>
}

function CallRow({item}: {item: ActiveCall}) {
  const {accept, connection, joining, setTimeline, handback, queueStatus} = useLive()
  const busy = connection.joined || joining !== null
  const staff = item.stage === 'Staff handoff'
  const mine = connection.call === item.call && connection.joined
  const name = item.patient?.name ?? 'caller'
  return <li className={'callrow' + (staff ? ' staff' : '') + (mine ? ' mine' : '')} data-call={item.call}>
    <span className={'voice' + (staff ? ' held' : '')} aria-hidden="true"><i/><i/><i/><i/></span>
    <div className="callrow-main">
      <div className="callrow-top"><Person who={item.patient}/><Lang code={item.language}/>
        {mine && <span className="tag live">{connection.mode === 'listen' ? 'You are listening' : 'You are speaking'}</span>}</div>
      {item.brief ? <CallBrief brief={item.brief}/> : <p className="gist-now">{staff ? 'With staff' : item.stage}</p>}
    </div>
    <div className="callrow-acts">
      {!busy && !staff && !item.resolved && !queueStatus && <div className="supervise">
        <button className="btn sm" title="Hear the call. Your microphone stays off." onClick={() => void accept(item.call, 'listen')}><Icon name="ear"/>Listen</button>
        <button className="btn sm" title="Talk to the caller while the automated receptionist stays on." onClick={() => void accept(item.call, 'join')}><Icon name="join"/>Join in</button>
        <button className="btn sm" title="Talk to the caller yourself. The automated receptionist goes quiet." onClick={() => void accept(item.call, 'takeover')}><Icon name="take"/>Take over</button>
      </div>}
      {item.resolved && !busy && <button className="btn sm go" onClick={() => void handback(item.call)}><Icon name="back"/>Hand back to the receptionist</button>}
      <button className="linkish" aria-label={'Read the call with ' + name} onClick={() => setTimeline(item.call)}>Read the call</button>
    </div>
  </li>
}

export function CallList({calls, withStaff = 0}: {calls: ActiveCall[] | null, withStaff?: number}) {
  const {callsUnavailable} = useLive()
  if (callsUnavailable) return <p className="notice warn" role="status"><Icon name="refresh"/>Live call status is unavailable. Reconnecting…</p>
  if (calls === null) return <p className="muted" role="status">Checking for callers on the line…</p>
  if (!calls.length) return <p className="quiet-line"><Icon name="phone"/>{withStaff ? 'No other calls right now.' : 'The line is free. Calls show here while they are happening.'}</p>
  return <><ul className="calllist">{calls.map(item => <CallRow key={item.call} item={item}/>)}</ul>
    <p className="muted hint">Listening keeps your microphone off. Taking over lets you speak and quiets the automated receptionist.</p></>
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
  label: string, items: [T, string, React.ReactNode?][], selected: T, onSelect: (tab: T) => void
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
    {items.map(([id, text, extra]) => <button key={id} id={'tab-' + id} role="tab" aria-selected={selected === id}
      aria-controls="desk-tab-content" tabIndex={selected === id ? 0 : -1} className={selected === id ? 'on' : ''}
      onClick={() => onSelect(id)}>{text}{extra}</button>)}
  </div>
}
