// Appointment times are hospital wall-clock times in India (the API stores them without a zone). Instants (event
// timestamps, expiries) carry a zone and are shown in IST too, so every time on screen reads the same way.
const IST = 'Asia/Kolkata'

// "2026-12-17T10:00:00" (wall time) -> parts without any timezone shift.
function wall(value: string) {
  const [day, time = '00:00'] = value.split('T')
  const [y, m, d] = day.split('-').map(Number)
  const [hh, mm] = time.split(':').map(Number)
  return {date: new Date(Date.UTC(y, m - 1, d, hh, mm)), hh, mm}
}

export function slotDay(value: string, lang: 'en' | 'hi' = 'en') {
  return wall(value).date.toLocaleDateString(lang === 'hi' ? 'hi-IN' : 'en-IN', {timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short'})
}
export function slotTime(value: string, lang: 'en' | 'hi' = 'en') {
  return wall(value).date.toLocaleTimeString(lang === 'hi' ? 'hi-IN' : 'en-IN', {timeZone: 'UTC', hour: 'numeric', minute: '2-digit'})
}
export function slotFull(value: string, lang: 'en' | 'hi' = 'en') {
  return slotDay(value, lang) + ', ' + slotTime(value, lang)
}

// Today's date in India as YYYY-MM-DD, to compare with wall-clock slot dates.
export function todayIST() {
  return new Intl.DateTimeFormat('en-CA', {timeZone: IST, year: 'numeric', month: '2-digit', day: '2-digit'}).format(new Date())
}
export function slotDate(value: string) { return value.slice(0, 10) }

export function clock(instant: string) {
  return new Date(instant).toLocaleTimeString('en-IN', {timeZone: IST, hour: 'numeric', minute: '2-digit', second: '2-digit'})
}
export function stamp(instant: string) {
  return new Date(instant).toLocaleString('en-IN', {timeZone: IST, day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'})
}

export function elapsed(since: number, now: number) {
  const seconds = Math.max(0, Math.floor((now - since) / 1000))
  const m = Math.floor(seconds / 60)
  return m >= 60 ? Math.floor(m / 60) + 'h ' + String(m % 60).padStart(2, '0') + 'm' : m + ':' + String(seconds % 60).padStart(2, '0')
}

export function shortCall(call: string) { return call.slice(0, 8) }

// A YYYY-MM-DD day moved by whole days, and named the way the desk reads it ("Today, Thursday 17 December").
export function shiftDay(day: string, by: number) {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + by)).toISOString().slice(0, 10)
}
export function dayName(day: string) {
  const [y, m, d] = day.split('-').map(Number)
  const label = new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-IN', {timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long'})
  const today = todayIST()
  return day === today ? 'Today, ' + label : day === shiftDay(today, 1) ? 'Tomorrow, ' + label : day === shiftDay(today, -1) ? 'Yesterday, ' + label : label
}
// Seconds as "3 min 05 s" / "42 s".
export function duration(seconds: number | null | undefined) {
  if (seconds == null) return ''
  const m = Math.floor(seconds / 60), s = seconds % 60
  return m ? m + ' min ' + String(s).padStart(2, '0') + ' s' : s + ' s'
}
