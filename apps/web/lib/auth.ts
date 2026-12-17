// Staff sign-in for the console. Credentials live in this tab's sessionStorage, so two staff members can be
// signed in side by side in two tabs, and closing the tab signs out. Every same-origin /api/staff request gets the
// Basic header plus a marker that tells the API not to answer with the browser's native password prompt.

export type Credentials = {username: string, password: string}
export type Operator = {username: string, role: 'receptionist' | 'supervisor' | 'triage_nurse' | string}

const KEY = 'vocura.console.credentials'

export function storedCredentials(): Credentials | null {
  try { return JSON.parse(sessionStorage.getItem(KEY) || 'null') } catch { return null }
}
export function storeCredentials(value: Credentials | null) {
  try {
    if (value) sessionStorage.setItem(KEY, JSON.stringify(value))
    else sessionStorage.removeItem(KEY)
  } catch { /* private mode: the session lasts until reload */ }
}

function basic({username, password}: Credentials) {
  return 'Basic ' + btoa(String.fromCharCode(...new TextEncoder().encode(username + ':' + password)))
}

export function staffHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra)
  headers.set('X-Vocura-Client', 'console')
  const credentials = storedCredentials()
  if (credentials && !headers.has('Authorization')) headers.set('Authorization', basic(credentials))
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

export async function checkSession(credentials?: Credentials): Promise<Operator | null> {
  const headers = new Headers({'X-Vocura-Client': 'console'})
  if (credentials) headers.set('Authorization', basic(credentials))
  const response = await fetch('/api/staff/session', {headers, cache: 'no-store'})
  if (response.status === 401) return null
  if (response.status === 429) throw Error('Too many wrong passwords for this account. Try again in 15 minutes.')
  if (!response.ok) throw Error('The staff service did not answer. Check that the stack is running, then retry.')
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

// Every account is the same desk role now; older role names read the same.
export const ROLE_LABEL: Record<string, string> = {receptionist: 'Hospital staff', supervisor: 'Hospital staff', triage_nurse: 'Hospital staff'}
