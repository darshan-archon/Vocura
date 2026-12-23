// Only an expiring, revocable ticket survives a reload. Never persist a staff password.
export type Credentials = {username: string, password: string}
export type Operator = {username: string, role: 'receptionist' | 'supervisor' | 'triage_nurse' | string}

const KEY = 'vocura.console.ticket'
let current: string | null = null
try {
  sessionStorage.removeItem('vocura.console.credentials')
  current = sessionStorage.getItem(KEY)
} catch { /* in-memory session */ }
export function storedCredentials() { return current }
export function storeCredentials(ticket: string | null) {
  const previous = current
  current = ticket
  if (previous && !ticket) void fetch('/api/staff/session', {method:'DELETE',
    headers:{'X-Desk-Ticket':previous},keepalive:true}).catch(() => {})
  try {
    if (ticket) sessionStorage.setItem(KEY,ticket)
    else sessionStorage.removeItem(KEY)
  } catch { /* in-memory session */ }
}

function basic({username, password}: Credentials) {
  return 'Basic ' + btoa(String.fromCharCode(...new TextEncoder().encode(username + ':' + password)))
}

export function staffHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra)
  headers.set('X-Vocura-Client', 'console')
  const credentials = storedCredentials()
  if (credentials && !headers.has('Authorization')) headers.set('X-Desk-Ticket',credentials)
  return headers
}

let installed = false
// Wrap window.fetch once so every component's existing fetch('/api/staff/...') carries the sign-in.
export function installStaffFetch() {
  if (installed) return
  installed = true
  const original = window.fetch.bind(window)
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const path = new URL(url, location.href)
    if (path.origin === location.origin && path.pathname.startsWith('/api/staff/'))
      return original(input, {...init, headers: staffHeaders(init?.headers ?? (input instanceof Request ? input.headers : undefined))})
    return original(input, init)
  }
}

export async function checkSession(credentials?: Credentials | string): Promise<Operator | null> {
  const headers = new Headers({'X-Vocura-Client': 'console'})
  if (typeof credentials === 'string') headers.set('X-Desk-Ticket',credentials)
  else if (credentials) headers.set('Authorization', basic(credentials))
  const response = await fetch('/api/staff/session', {headers, cache: 'no-store'})
  if (response.status === 401) return null
  if (response.status === 429) throw Error('Too many wrong passwords for this account. Try again in 15 minutes.')
  if (!response.ok) throw Error('The staff service did not answer. Check that the stack is running, then retry.')
  const issued = response.headers.get('X-Desk-Ticket')
  if (issued) storeCredentials(issued)
  return response.json()
}

export type SignInOptions = {passwordRequired: boolean, accounts: Operator[]}
export async function signInOptions(): Promise<SignInOptions> {
  try {
    const response = await fetch('/api/staff/sign-in-options', {cache: 'no-store'})
    if (response.ok) return await response.json()
  } catch { /* fall through to the password form */ }
  return {passwordRequired: true, accounts: []}
}

// Accounts are usernames; people are called by name on screen ("priya.nurse" is Priya).
const NOT_A_NAME = /^(demo|nurse|staff|admin|desk|supervisor|reception|\d+)$/i
export function personName(username: string) {
  const parts = username.split(/[._-]+/).filter(p => p && !NOT_A_NAME.test(p))
  return (parts.length ? parts : [username]).map(p => p[0].toUpperCase() + p.slice(1)).join(' ')
}

// Every account is the same desk role now; older role names read the same.
export const ROLE_LABEL: Record<string, string> = {receptionist: 'Hospital staff', supervisor: 'Hospital staff', triage_nurse: 'Hospital staff'}
