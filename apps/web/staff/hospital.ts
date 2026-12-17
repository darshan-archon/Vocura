// Shapes of what the desk reads from the hospital system (through Vocura's API, /api/staff/desk/*).

export type Card = {id: number, name: string, mrn: string, language?: string, age?: number, sex?: string, phone?: string}
export type Visit = {id: number, reference: string, status: 'booked' | 'arrived' | 'completed' | 'no-show' | 'cancelled',
  visit_type: string, source: 'voice reception' | 'front desk', token: number | null, patient: Card}
export type Slot = {id: number, starts: string, status: 'open' | 'booked' | 'blocked', appointment: Visit | null}
export type Doctor = {id: number, code: string, name: string, room: string, department: string, department_code: string, slots: Slot[]}
export type DayBook = {day: string, now: string, doctors: Doctor[]}
export type Today = {booked_by_voice: number, booked_at_desk: number, registered_by_voice: number, messages_by_voice: number}
export type Sms = {id: number, at: string, kind: string, body: string, source: string, patient: Card | null}
export type FrontDesk = {id: number, at: string, actor: string, action: string, detail: string, words: string, patient: Card | null}

// What each state of a booked slot means at the desk, in the words the front office uses.
export const VISIT_STATE: Record<string, {label: string, tone: string}> = {
  booked: {label: 'Expected', tone: ''},
  arrived: {label: 'In waiting room', tone: 'hos'},
  completed: {label: 'Seen', tone: 'live'},
  'no-show': {label: 'Missed', tone: 'wait'},
}

export const SMS_KIND: Record<string, string> = {
  confirmation: 'Booking confirmed', rescheduled: 'Booking moved', cancelled: 'Booking cancelled', registration: 'Welcome',
  verification: 'One-time code', reminder: 'Reminder', 'follow-up': 'After the visit', 'no-show': 'Missed visit',
}

export const byVocura = (visit: Visit) => visit.source === 'voice reception'

// Each department's line colour (styles/tokens.css), the same on every page.
const DEPT_CLASS: Record<string, string> = {general: 'd-general', eye: 'd-eye', child: 'd-child', bone: 'd-bone', ent: 'd-ent', skin: 'd-skin'}
export const deptClass = (code?: string) => (code && DEPT_CLASS[code]) || ''

export function counts(book: DayBook | null) {
  const visits = (book?.doctors ?? []).flatMap(d => d.slots.map(s => s.appointment).filter((v): v is Visit => Boolean(v)))
  const open = (book?.doctors ?? []).flatMap(d => d.slots).filter(s => s.status === 'open' && s.starts > (book?.now ?? '')).length
  return {
    visits, open,
    booked: visits.length,
    byVocura: visits.filter(byVocura).length,
    arrived: visits.filter(v => v.status === 'arrived').length,
    seen: visits.filter(v => v.status === 'completed').length,
    missed: visits.filter(v => v.status === 'no-show').length,
  }
}

// The next appointments in the day, each with its doctor, from `now` on.
export function upcoming(book: DayBook | null, limit = 6) {
  if (!book) return []
  return book.doctors.flatMap(doctor => doctor.slots.filter(s => s.appointment && s.starts >= book.now.slice(0, 16)
      && s.appointment.status !== 'completed' && s.appointment.status !== 'no-show')
    .map(slot => ({doctor, slot, visit: slot.appointment!})))
    .sort((a, b) => a.slot.starts.localeCompare(b.slot.starts)).slice(0, limit)
}
