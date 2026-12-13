import {useEffect, useState} from 'react'

type ActiveCall = {call: string, language: string, stage: string, resolved?: boolean}

export type SupervisionMode = 'listen'|'join'|'takeover'
type Controls = {
  busy?: boolean
  connect?: (call:string,mode:SupervisionMode)=>void
  handback?: (call:string)=>void
}
export default function ActiveCalls({busy,connect,handback}:Controls) {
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
          <strong>{item.stage}</strong>
          {connect && <div>
            <button disabled={busy} onClick={()=>connect(item.call,'listen')}>Listen Live</button>
            <button disabled={busy} onClick={()=>connect(item.call,'join')}>Join Call</button>
            <button disabled={busy || item.resolved} onClick={()=>connect(item.call,'takeover')}>Takeover</button>
            {item.resolved && <button disabled={busy} onClick={()=>handback?.(item.call)}>Hand back to AI</button>}
          </div>}</li>)}</ul>}
  </section>
}
