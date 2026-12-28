export type Bill = {amount: string | number, status: string}
export type Visit = {
  id: number, reference: string, status: string, visit_type: string, token: string | number | null, starts: string,
  doctor: string, doctor_hi: string | null, room: string | null, department_code: string | null, department: string, department_hi: string | null,
  location: string | null, location_hi: string | null, preparation: string | null, preparation_hi: string | null,
  bill: Bill | null, reports: {test: string, status: string}[],
}
export type Patient = {name: string, mrn: string, age?: number | null, sex?: string | null, phone?: string | null, registered_via?: string | null}
export type RecordAnswer =
  | {available: boolean, linked: false, demo?: boolean}
  | {available: true, linked: true, patient: Patient, upcoming: Visit[], past: Visit[], push: string | null}

export type Config = {google: {url: string, publishable: string} | null, phone: boolean, demo: boolean, whatsapp: string | null}
let config: Promise<Config> | undefined
// What this hospital offers here. Asked once per page; a failed try is not remembered.
export const accountConfig = () => config ??= fetch('/api/account/config', {cache: 'no-store', signal: AbortSignal.timeout(8000)})
  .then(answer => { if (!answer.ok) throw new Failed(answer.status); return answer.json() as Promise<Config> })
  .catch(error => { config = undefined; throw error })

// Signing in with a mobile number: the session is this tab's only, and is kept once the record is open.
const KEY = 'vocura.phone'
export const phoneSession = {
  get: () => { try { return sessionStorage.getItem(KEY) ?? undefined } catch { return undefined } },
  set: (token?: string) => { try { token ? sessionStorage.setItem(KEY, token) : sessionStorage.removeItem(KEY) } catch { /* until the page closes */ } },
}

// Every request carries the signed-in session; asking for it each time lets Supabase renew one that ran out.
export type Send = <T>(path: string, method?: string, body?: unknown) => Promise<T>

export class Failed extends Error {
  constructor(readonly status: number) { super('request failed') }
}

export function sender(session: () => Promise<string | undefined>): Send {
  return async (path, method = 'GET', body) => {
    const token = await session()
    if (!token) throw new Failed(401)
    return call(path, method, body, {Authorization: 'Bearer ' + token})
  }
}

async function call(path: string, method: string, body?: unknown, headers: Record<string, string> = {}) {
  const response = await fetch('/api/account/' + path, {method, cache: 'no-store', signal: AbortSignal.timeout(12000),
    headers: {...headers, ...(body ? {'Content-Type': 'application/json'} : {})}, body: body ? JSON.stringify(body) : undefined})
  if (!response.ok) throw new Failed(response.status)
  return response.json()
}

// The same two steps as for a signed-in account (LinkRecord), for somebody who has no session yet: the first makes one.
export function phoneSender(made: (token: string) => void): Send {
  let token: string | undefined
  const send = sender(async () => token)
  return async (path, method, body) => {
    if (path !== 'record') {
      const answer = await send<{state: string}>(path, method, body)
      if (answer.state === 'linked') made(token!)
      return answer as never
    }
    const answer = await call('phone', 'POST', body)
    token = answer.token
    if (answer.state === 'linked') made(token!)
    return answer
  }
}
