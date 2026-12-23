import {slotFull} from '../lib/time'
import type {CallEvent} from './data'

// Who did something, for the colour of an activity line: Vocura (the AI), a staff member, the hospital system,
// or the desk's own routing.
export type Actor = 'ai' | 'staff' | 'hospital' | 'system'

const OPERATION: Record<string, string> = {book: 'Booked an appointment', reschedule: 'Moved an appointment', cancel: 'Cancelled an appointment'}
const PURPOSE: Record<string, string> = {book: 'to book', reschedule: 'to reschedule', cancel: 'to cancel', status: 'about bills and reports',
  identify: '', visit: 'about a visit'}
const MODE: Record<string, string> = {listen: 'is listening in', join: 'joined the call', takeover: 'took over the call'}
const REASON: Record<string, string> = {slot_taken: 'the time was just taken', timeout: 'staff did not join in time',
  connection_lost: 'staff connection dropped', responder_unavailable: 'the staff member signed out', nurse_unavailable: 'the staff member signed out'}

const text = (value: unknown) => typeof value === 'string' ? value.replace(/_/g, ' ') : ''
const when = (value: unknown) => typeof value === 'string' && /^\d{4}-\d\d-\d\d[T ]\d/.test(value) ? slotFull(value.replace(' ', 'T')) : ''

// [actor, plain words] for one call event; null for events that are plumbing rather than news.
export function say(event: CallEvent): [Actor, string] | null {
  const d = event.detail
  switch (event.kind) {
    case 'booking.succeeded': return ['ai', (OPERATION[String(d.operation)] ?? 'Changed a booking') + (when(d.slot) ? ' for ' + when(d.slot) : '')]
    case 'booking.failed': return ['ai', 'Could not book' + (d.reason ? ': ' + (REASON[String(d.reason)] ?? text(d.reason)) : '')]
    case 'booking.unknown': return ['system', 'Booking outcome not confirmed yet']
    case 'booking.reconciled': return ['system', 'Booking outcome confirmed']
    case 'hospital.lookup': return ['ai', 'Looked up the caller\'s phone number']
    case 'hospital.identified': return ['ai', ('Identified the caller ' + (PURPOSE[String(d.purpose)] ?? '')).trim()]
    case 'hospital.verification_failed': return ['ai', 'Date of birth did not match the record']
    case 'hospital.registered': return ['ai', d.created === false ? 'Found the existing record' : 'Registered a new patient']
    case 'hospital.code_sent': return ['ai', 'Sent a one-time code by SMS']
    case 'hospital.rescheduled': return ['ai', 'Moved ' + text(d.appointment)]
    case 'hospital.cancelled': return ['ai', 'Cancelled ' + text(d.appointment)]
    case 'knowledge.answered': return ['ai', 'Answered from the hospital guide']
    case 'knowledge.abstained': return ['ai', 'Had no approved answer and offered a person']
    case 'knowledge.conflict': return ['system', 'Two guide sources disagree']
    case 'handoff.requested': return ['ai', 'Asked for a person: ' + (text(d.reason) || 'staff help').toLowerCase()]
    case 'handoff.alerted': return ['system', 'Urgent request added to the staff queue']
    case 'handoff.paged': return ['system', 'First alert sent to the paging service']
    case 'handoff.repaged': return ['system', 'Repeat alert sent to the paging service']
    case 'handoff.fallback': return d.reason === 'no_coverage' ? null : ['system', 'Back to every desk: ' + (REASON[String(d.reason)] ?? text(d.reason))]
    case 'handoff.accepted': return ['staff', (text(d.by) || 'Staff') + ' accepted']
    case 'handoff.joined': return ['staff', 'Staff microphone detected']
    case 'handoff.confirmed': return ['staff', (text(d.by) || 'Staff') + ' confirmed two-way communication']
    case 'handoff.page_failed': return ['system', 'Paging service did not confirm delivery']
    case 'handoff.resolved': return ['staff', (text(d.by) || 'Staff') + ' closed the handoff']
    case 'handoff.handback': return ['staff', 'Handed the caller back to Vocura']
    case 'handoff.connection_lost': return ['system', 'Staff connection dropped']
    case 'handoff.failed': return ['system', 'Handoff failed']
    case 'supervision.connected': return ['staff', (text(d.by) || 'Staff') + ' ' + (MODE[String(d.mode)] ?? 'joined')]
    case 'supervision.left': return ['staff', (text(d.by) || 'Staff') + ' left the call']
    case 'supervision.failed': return ['system', 'Staff could not connect']
    default: return null
  }
}

export const LANGUAGE: Record<string, string> = {'hi-IN': 'हिन्दी', 'en-IN': 'English', hi: 'हिन्दी', en: 'English'}

// Why a caller was passed to staff, as one member of staff would tell another.
const WHY: Record<string, string> = {'Caller requested staff': 'Asked for a person', 'Urgency or distress': 'Said something that sounds urgent',
  'Patient verification failed': 'We could not confirm who they are', 'Patient verification needs staff assistance': 'We could not confirm who they are',
  'Patient verification requested': 'Needs staff to confirm who they are', 'Patient identity correction': 'The name on the record was wrong',
  'Existing patient record lookup requested': 'Needs their patient record found', 'Patient record review requested': 'Needs their patient record found',
  'Safety screening unavailable': 'We could not check whether it was urgent', 'Clinical question for staff': 'Has a medical question',
  'Audio check unanswered': 'The line went quiet', 'Unclear response to audio check': 'The line was unclear', 'Repeated unclear speech': 'The line was unclear',
  'Needs staff assistance': 'Needs a person'}
export const whyStaff = (reason: string) => WHY[reason] ?? reason
