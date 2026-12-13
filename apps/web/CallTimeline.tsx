import {useEffect, useRef, useState} from 'react'
import {Icon} from './Icons'

export type CallEvent = {seq: number, call: string, kind: string, at: string, detail: Record<string, unknown>}
type Timeline = {call: string, events: CallEvent[], fields: {intake: {stage: string, name?: string | null, visitType: string | null} | null, returnPurpose: string | null}}

const LABEL: Record<string, string> = {
  'supervision.granted': 'Supervisor access granted', 'supervision.connected': 'Supervisor connected',
  'supervision.left': 'Supervisor left', 'supervision.failed': 'Supervisor did not connect',
  'handoff.connection_lost': 'Staff connection lost', 'handoff.handback': 'Returned to AI',
  'handoff.requested': 'Staff requested', 'handoff.alerted': 'Triage alerted', 'handoff.fallback': 'Moved to supervisor',
  'handoff.failed': 'Handoff failed', 'handoff.accepted': 'Staff accepted', 'handoff.token_issued': 'Audio access granted',
  'handoff.joined': 'Staff joined', 'handoff.resolved': 'Handoff resolved', 'knowledge.answered': 'Hospital guide answered',
  'knowledge.abstained': 'Guide did not answer', 'knowledge.conflict': 'Guide sources disagree',
  'booking.succeeded': 'Booking confirmed', 'booking.failed': 'Booking refused', 'booking.unknown': 'Booking outcome unconfirmed',
  'booking.reconciled': 'Booking outcome reconciled',
}
const describe = (event: CallEvent) => [LABEL[event.kind] ?? event.kind,
  ...Object.entries(event.detail).filter(([, value]) => value !== null && value !== '').map(([key, value]) => `${key}: ${String(value)}`)].join(' · ')

function TimelineDetails({call, latest}: {call: string, latest: number}) {
  const [timeline, setTimeline] = useState<Timeline | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const response = await fetch(`/api/staff/calls/${call}/timeline`, {signal: controller.signal, cache: 'no-store'})
        if (!response.ok) throw Error()
        const body: Timeline = await response.json()
        if (body.call !== call) throw Error()
        if (!controller.signal.aborted) {
          setTimeline(body)
          setError(false)
        }
      } catch {
        if (!controller.signal.aborted) setError(true)
      }
    }
    void refresh()
    return () => controller.abort()
  }, [call, latest])
  if (error) return <p role="alert" className="empty">Call timeline unavailable</p>
  if (!timeline) return <p role="status" className="empty">Loading call timeline…</p>
  return <div aria-live="polite">
      <h3>Call {call.slice(0, 8)}</h3>
      <p>{timeline.fields.intake ? `Intake ${timeline.fields.intake.stage}${timeline.fields.intake.name ? ' · ' + timeline.fields.intake.name : ''}${timeline.fields.intake.visitType ? ' · ' + timeline.fields.intake.visitType : ''}` : 'No intake'}
        {timeline.fields.returnPurpose ? ` · Returning caller: ${timeline.fields.returnPurpose}` : ''}</p>
      <ol className="tl">{timeline.events.map(event => <li key={event.seq} className={event.kind.startsWith('handoff.') || event.kind.startsWith('supervision.') ? 'k-staff' : undefined}><time dateTime={event.at}>{new Date(event.at).toLocaleTimeString()}</time><p>{describe(event)}</p></li>)}</ol>
    </div>
}

type TimelineProps = {events: CallEvent[], selected?: string, onSelect?: (call: string) => void}
export default function CallTimeline({events, selected, onSelect}: TimelineProps) {
  // The selection can be owned by the dashboard, so Timeline buttons elsewhere open this same drawer.
  const [local, setLocal] = useState('')
  const open = selected ?? local
  const setOpen = onSelect ?? setLocal
  const closeButton = useRef<HTMLButtonElement>(null)
  const latest = events.reduce((last, event) => event.call === open ? Math.max(last, event.seq) : last, 0)
  const calls = [...new Set(events.map(event => event.call))]
  useEffect(() => {
    if (!open) return
    const opener = document.activeElement as HTMLElement | null
    closeButton.current?.focus()
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape' && !event.defaultPrevented && !(event.target as HTMLElement | null)?.closest('input,select,textarea,summary')) setOpen('') }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); if (opener?.isConnected) opener.focus() }
  }, [!open])
  return <>
    <section className="panel" data-views="overview calls" aria-labelledby="call-events-title">
      <div className="panel-h"><h2 id="call-events-title">Call events</h2><p>Latest {events.length} events</p></div>
      {events.length === 0 ? <p className="empty">No call events yet.</p>
        : <ol className="call-events">{[...events].reverse().map(event => <li key={event.seq}>
          <time dateTime={event.at}>{new Date(event.at).toLocaleTimeString()}</time> Call {event.call.slice(0, 8)} · {describe(event)}</li>)}</ol>}
      {calls.length > 0 && <p className="chips">{calls.map(call => <button className={'btn btn-sm' + (call === open ? ' btn-accent' : '')} key={call} onClick={() => setOpen(call)}>Timeline {call.slice(0, 8)}</button>)}</p>}
    </section>
    {open && <aside className="drawer" aria-label="Call timeline">
      <header><h2>Call timeline</h2>
        <button ref={closeButton} className="icon-btn" aria-label="Close timeline" onClick={() => setOpen('')}><Icon name="x"/></button></header>
      <div className="drawer-body"><TimelineDetails key={open} call={open} latest={latest}/></div>
    </aside>}
  </>
}
