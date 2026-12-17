import {useEffect, useRef, useState} from 'react'

// Read a staff endpoint now and then every `every` ms while the view is open. A changed URL starts fresh (no stale
// day shown under a new date); a failed read keeps the last good data and reports the API's own words.
export function usePoll<T>(url: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const shown = useRef<string | null>(null)
  useEffect(() => {
    if (!url) return
    if (shown.current !== url) { shown.current = url; setData(null); setError('') }
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch(url!, {cache: 'no-store', signal: controller.signal})
        const body = await response.json().catch(() => ({}))
        if (!response.ok) throw Error(typeof body.detail === 'string' ? body.detail : 'Not available right now')
        if (!stopped) { setData(body as T); setError('') }
      } catch (e) {
        if (!stopped && !controller.signal.aborted) setError((e as Error).message === 'Failed to fetch' ? 'The desk lost its connection. Retrying…' : (e as Error).message)
      } finally { if (!stopped && every) timer = setTimeout(load, every) }
    }
    void load()
    return () => { stopped = true; controller.abort(); clearTimeout(timer) }
  }, [url, every, tick])
  return {data, error, refresh: () => setTick(t => t + 1), setData}
}

// POST/PUT a staff action; resolves with the JSON answer or throws the API's own explanation.
export async function act<T = unknown>(url: string, body?: unknown, method = 'POST'): Promise<T> {
  const response = await fetch(url, {method, cache: 'no-store', headers: body === undefined ? undefined : {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body)})
  const answer = await response.json().catch(() => ({}))
  if (!response.ok) throw Error(typeof answer.detail === 'string' ? answer.detail : response.status === 403 ? 'Someone else is already handling this.' : 'That did not go through. Try again.')
  return answer as T
}
