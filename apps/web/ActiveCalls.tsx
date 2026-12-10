import {useEffect, useState} from 'react'

type ActiveCall = {call: string, language: string, stage: string}

export default function ActiveCalls() {
  const [calls, setCalls] = useState<ActiveCall[] | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/staff/active-calls', {signal: controller.signal, cache: 'no-store'})
        if (!response.ok) throw Error()
        const snapshot: ActiveCall[] = await response.json()
        if (!controller.signal.aborted) {
          setCalls(snapshot)
          setUnavailable(false)
        }
      } catch {
        if (!controller.signal.aborted) setUnavailable(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 2000)
      }
    }
    void refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [])

  return <section aria-labelledby="active-calls-title">
    <h2 id="active-calls-title">Active calls</h2>
    {unavailable ? <p role="status">Live call status is unavailable. Reconnecting…</p>
      : calls === null ? <p role="status">Checking for connected callers…</p>
      : calls.length === 0 ? <p>No active calls.</p>
      : <ul className="active-calls">{calls.map(item =>
        <li key={item.call}><span>Call {item.call.slice(0, 8)} · {item.language === 'hi-IN' ? 'Hindi' : 'English'}</span>
          <strong>{item.stage}</strong></li>)}</ul>}
  </section>
}
