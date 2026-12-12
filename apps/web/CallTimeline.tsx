import {useEffect, useState} from 'react'

export type CallEvent = {seq: number, call: string, kind: string, at: string, detail: Record<string, unknown>}
type Timeline = {events: CallEvent[], fields: {intake: {stage: string, name?: string | null, visitType: string | null} | null, returnPurpose: string | null}}

const LABEL: Record<string, string> = {
  'handoff.requested': 'Staff requested', 'handoff.alerted': 'Triage alerted', 'handoff.fallback': 'Moved to supervisor',
  'handoff.failed': 'Handoff failed', 'handoff.accepted': 'Staff accepted', 'handoff.token_issued': 'Audio access granted',
  'handoff.joined': 'Staff joined', 'handoff.resolved': 'Handoff resolved', 'knowledge.answered': 'Hospital guide answered',
  'knowledge.abstained': 'Guide did not answer', 'knowledge.conflict': 'Guide sources disagree',
  'booking.succeeded': 'Booking confirmed', 'booking.failed': 'Booking refused', 'booking.unknown': 'Booking outcome unconfirmed',
  'booking.reconciled': 'Booking outcome reconciled',
}
const describe = (event: CallEvent) => [LABEL[event.kind] ?? event.kind,
  ...Object.entries(event.detail).filter(([, value]) => value !== null && value !== '').map(([key, value]) => `${key}: ${String(value)}`)].join(' · ')

export default function CallTimeline({events}: {events: CallEvent[]}) {
  const [open, setOpen] = useState('')
  const [timeline, setTimeline] = useState<Timeline | null>(null)
  const [error, setError] = useState('')
  const latest = events.filter(event => event.call === open).length
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    fetch(`/api/staff/calls/${open}/timeline`, {signal: controller.signal, cache: 'no-store'})
      .then(response => { if (!response.ok) throw Error(); return response.json() })
      .then(body => { setTimeline(body); setError('') })
      .catch(() => { if (!controller.signal.aborted) setError('Call timeline unavailable') })
    return () => controller.abort()
  }, [open, latest])
  const calls = [...new Set(events.map(event => event.call))]
  return <section aria-labelledby="call-events-title">
    <h2 id="call-events-title">Call events</h2>
    {events.length === 0 ? <p>No call events yet.</p>
      : <ol className="call-events">{[...events].reverse().map(event => <li key={event.seq}>
        <time dateTime={event.at}>{new Date(event.at).toLocaleTimeString()}</time> Call {event.call.slice(0, 8)} · {describe(event)}</li>)}</ol>}
    {calls.length > 0 && <p>{calls.map(call => <button key={call} onClick={() => setOpen(call)}>Timeline {call.slice(0, 8)}</button>)}</p>}
    {error && <p role="alert">{error}</p>}
    {open && timeline && !error && <div aria-live="polite">
      <h3>Call {open.slice(0, 8)}</h3>
      <p>{timeline.fields.intake ? `Intake ${timeline.fields.intake.stage}${timeline.fields.intake.name ? ' · ' + timeline.fields.intake.name : ''}${timeline.fields.intake.visitType ? ' · ' + timeline.fields.intake.visitType : ''}` : 'No intake'}
        {timeline.fields.returnPurpose ? ` · Returning caller: ${timeline.fields.returnPurpose}` : ''}</p>
      <ol>{timeline.events.map(event => <li key={event.seq}>{describe(event)}</li>)}</ol>
    </div>}
  </section>
}
