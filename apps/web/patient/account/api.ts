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

// Every request carries the signed-in session; asking for it each time lets Supabase renew one that ran out.
export type Send = <T>(path: string, method?: string, body?: unknown) => Promise<T>

export class Failed extends Error {
  constructor(readonly status: number) { super('request failed') }
}

export function sender(session: () => Promise<string | undefined>): Send {
  return async (path, method = 'GET', body) => {
    const token = await session()
    if (!token) throw new Failed(401)
    const response = await fetch('/api/account/' + path, {method, cache: 'no-store', signal: AbortSignal.timeout(12000),
      headers: {Authorization: 'Bearer ' + token, ...(body ? {'Content-Type': 'application/json'} : {})},
      body: body ? JSON.stringify(body) : undefined})
    if (!response.ok) throw new Failed(response.status)
    return response.json()
  }
}
