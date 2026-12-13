import {useEffect, useState} from 'react'
import {Icon} from './Icons'

export type ActiveCall = {call: string, language: string, stage: string, resolved?: boolean}

export type SupervisionMode = 'listen'|'join'|'takeover'
type Controls = {
  busy?: boolean
  connect?: (call:string,mode:SupervisionMode)=>void
  handback?: (call:string)=>void
  onSnapshot?: (calls:ActiveCall[])=>void
  onTimeline?: (call:string)=>void
}
export default function ActiveCalls({busy,connect,handback,onSnapshot,onTimeline}:Controls) {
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
          onSnapshot?.(snapshot)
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

  return <section className="panel" data-views="overview calls" aria-labelledby="active-calls-title">
    <div className="panel-h"><h2 id="active-calls-title">Active calls</h2>{connect && <p>Supervisor controls</p>}</div>
    {unavailable ? <p className="empty" role="status">Live call status is unavailable. Reconnecting…</p>
      : calls === null ? <p className="empty" role="status">Checking for connected callers…</p>
      : calls.length === 0 ? <p className="empty">No active calls.</p>
      : <ul className="calls active-calls">{calls.map(item =>
        <li key={item.call}>
          <div className="head"><span className={'mini-orb' + (item.resolved || item.stage === 'Staff handoff' ? ' staff' : '')} aria-hidden="true"></span>
            <div><div className="id">Call {item.call.slice(0, 8)}</div>
              <div className="meta"><span>{item.language === 'hi-IN' ? 'Hindi' : 'English'}</span>
                <span className={'pill plain ' + (item.resolved ? 'ok' : item.stage === 'Staff handoff' ? 'warn' : 'ai')}>{item.stage}</span></div></div></div>
          {onTimeline && <button className="btn btn-sm" aria-label={'Open timeline for ' + item.call.slice(0, 8)} onClick={()=>onTimeline(item.call)}>Timeline</button>}
          {connect && <div className="acts">
            <button className="btn btn-sm hit" disabled={busy} onClick={()=>connect(item.call,'listen')}><Icon name="ear"/>Listen Live</button>
            <button className="btn btn-sm hit" disabled={busy} onClick={()=>connect(item.call,'join')}><Icon name="join"/>Join Call</button>
            <button className="btn btn-sm hit" disabled={busy || item.resolved} onClick={()=>connect(item.call,'takeover')}><Icon name="take"/>Takeover</button>
            {item.resolved && <button className="btn btn-sm btn-accent hit" disabled={busy} onClick={()=>handback?.(item.call)}><Icon name="back"/>Hand back to AI</button>}
          </div>}</li>)}</ul>}
  </section>
}
