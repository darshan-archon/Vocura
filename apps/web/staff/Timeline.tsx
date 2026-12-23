import {useEffect, useRef, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clockSeconds, slotFull} from '../lib/time'
import {Person} from './parts'
import {useLive, type CallEvent} from './data'

type Detail = {call: string, events: CallEvent[], fields: {intake: {stage: string, name?: string | null, visitType: string | null} | null, returnPurpose: string | null}}

export const EVENT_LABEL: Record<string, string> = {
  'supervision.granted': 'Staff access granted', 'supervision.connected': 'Staff connected',
  'supervision.left': 'Staff left', 'supervision.failed': 'Staff could not connect',
  'handoff.connection_lost': 'Staff connection lost', 'handoff.handback': 'Handed back to the receptionist',
  'handoff.requested': 'Staff requested', 'handoff.alerted': 'Urgent request queued', 'handoff.paged': 'Alert sent to paging service',
  'handoff.repaged': 'Repeat alert sent to paging service', 'handoff.fallback': 'Back in staff queue',
  'handoff.failed': 'Handoff failed', 'handoff.accepted': 'Staff accepted', 'handoff.token_issued': 'Connecting staff',
  'handoff.joined': 'Staff microphone detected', 'handoff.confirmed': 'Staff confirmed two-way communication',
  'handoff.page_failed': 'Pager delivery unconfirmed', 'handoff.resolved': 'Handoff resolved', 'knowledge.answered': 'Answered from the hospital guide',
  'knowledge.abstained': 'Guide had no answer', 'knowledge.conflict': 'Guide sources disagree',
  'hospital.lookup': 'Looked up the phone number', 'hospital.identified': 'Caller identified', 'hospital.verification_failed': 'Date of birth did not match',
  'hospital.registered': 'Patient registered', 'hospital.code_sent': 'One-time code sent', 'hospital.rescheduled': 'Appointment moved',
  'hospital.cancelled': 'Appointment cancelled',
  'booking.succeeded': 'Booking confirmed', 'booking.failed': 'Booking refused', 'booking.unknown': 'Booking outcome unconfirmed',
  'booking.reconciled': 'Booking outcome reconciled',
}
const DETAIL_LABEL: Record<string, string> = {by: 'By', mode: 'Mode', reason: 'Reason', after: 'After (seconds)', desks: 'Desks',
  lang: 'Language', doc_id: 'Guide', version: 'Version', heading: 'Section', fact_key: 'Fact', doc_ids: 'Guides',
  operation: 'Action', slot: 'Time', ref: 'Reference', purpose: 'Wants to', matches: 'Records found', mrn: 'MRN', created: 'New record',
  appointment: 'Appointment', op: 'Operation'}
export function eventTone(kind: string) {
  if (kind === 'handoff.failed' || kind === 'booking.failed' || kind === 'handoff.connection_lost' || kind === 'supervision.failed') return 'bad'
  if (kind === 'booking.succeeded' || kind === 'handoff.joined' || kind === 'handoff.resolved' || kind === 'knowledge.answered') return 'good'
  if (kind.startsWith('handoff.') || kind.startsWith('supervision.')) return 'staff'
  return ''
}
export function eventDetail(event: CallEvent) {
  return Object.entries(event.detail).filter(([key, value]) => value !== null && value !== '' && value !== false && key !== 'op').map(([key, value]) => {
    const text = key === 'slot' && typeof value === 'string' && /^\d{4}-\d\d-\d\d[T ]\d/.test(value) ? slotFull(value.replace(' ', 'T')) : Array.isArray(value) ? value.join(', ') : String(value)
    return [DETAIL_LABEL[key] ?? key, key === 'slot' ? text : text.replace(/_/g, ' ')] as const
  })
}

function Details({call, latest}: {call: string, latest: number}) {
  const {callerOf} = useLive()
  const [timeline, setTimeline] = useState<Detail | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const response = await fetch(`/api/staff/calls/${call}/timeline`, {signal: controller.signal, cache: 'no-store'})
        if (!response.ok) throw Error()
        const body: Detail = await response.json()
        if (body.call !== call) throw Error()
        if (!controller.signal.aborted) { setTimeline(body); setError(false) }
      } catch { if (!controller.signal.aborted) setError(true) }
    })()
    return () => controller.abort()
  }, [call, latest])
  if (error) return <p role="alert" className="notice bad">This call’s timeline is unavailable.</p>
  if (!timeline) return <p role="status" className="muted">Loading the timeline…</p>
  const intake = timeline.fields.intake
  return <div aria-live="polite">
    <h3><Person who={callerOf(call) ?? (timeline.fields.intake?.name ? {name: timeline.fields.intake.name, new: true} : null)} fallback="Caller not identified"/></h3>
    <dl className="facts">
      <div><dt>Registration</dt><dd>{intake ? intake.stage : 'None on this call'}</dd></div>
      {intake?.visitType && <div><dt>Visit type</dt><dd>{intake.visitType}</dd></div>}
      {timeline.fields.returnPurpose && <div><dt>Returning caller</dt><dd>{timeline.fields.returnPurpose}</dd></div>}
    </dl>
    {timeline.events.length ? <ol className="tl">{timeline.events.map(event => <li key={event.seq} className={eventTone(event.kind)}>
      <time dateTime={event.at} className="num">{clockSeconds(event.at)}</time>
      <div><b>{EVENT_LABEL[event.kind] ?? event.kind}</b>
        {eventDetail(event).length > 0 && <p>{eventDetail(event).map(([k, v]) => <span key={k}>{k}: {v}</span>)}</p>}</div>
    </li>)}</ol> : <p className="muted">No recorded events yet.</p>}
  </div>
}

export default function Timeline({inactive}: {inactive: boolean}) {
  const {timeline: open, setTimeline, events} = useLive()
  const close = useRef<HTMLButtonElement>(null)
  const latest = events.reduce((last, event) => event.call === open ? Math.max(last, event.seq) : last, 0)
  useEffect(() => {
    if (!open) return
    const opener = document.activeElement as HTMLElement | null
    close.current?.focus()
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape' && !(event.target as HTMLElement | null)?.closest('input,select,textarea')) setTimeline('') }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); if (opener?.isConnected) opener.focus() }
  }, [!open])
  if (!open) return null
  return <aside inert={inactive} className="drawer" aria-label="Call timeline">
    <header><h2>What happened on this call</h2><button ref={close} className="icon-btn" aria-label="Close timeline" onClick={() => setTimeline('')}><Icon name="x"/></button></header>
    <div className="drawer-body" tabIndex={0}><Details key={open} call={open} latest={latest}/></div>
  </aside>
}
