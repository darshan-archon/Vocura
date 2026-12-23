import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {todayIST} from '../lib/time'
import {usePoll} from './poll'
import {deptClass} from './hospital'
import {Panel} from './parts'

type Day = {day: string, slots: number, booked: number, seen: number, missed: number, cancelled: number, by_voice: number, new_visits: number}
type History = {from: string, until: string, departments: {code: string, name: string, days: Day[]}[]}

const RANGES = [7, 14, 30]
const pct = (a: number, b: number) => b ? Math.round(100 * a / b) : null
const dayLabel = (iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString('en-IN', {weekday: 'short', day: 'numeric', month: 'short'})

// How each department has been doing: a column per day (times on offer behind, patients in front: seen, missed, still to
// come), then the numbers that say how the clinic is running. All rows share one scale, so a taller column is a busier day.
export default function DeptHistory({pick, picked, until}: {until: string, pick: (code: string) => void, picked?: string}) {
  const [days, setDays] = useState(14)
  const history = usePoll<History>('/api/staff/desk/departments/history?days=' + days + '&until=' + until, 120000)
  const today = todayIST()
  const data = history.data && Array.isArray(history.data.departments) ? history.data : null
  const top = Math.max(1, ...(data?.departments ?? []).flatMap(d => d.days.map(x => Math.max(x.slots, x.booked))))

  return <Panel title="How each department is doing" className="dept-history"
    aside={<div className="seg" role="radiogroup" aria-label="Period">{RANGES.map(n => <label key={n}>
      <input type="radio" name="history-days" checked={days === n} onChange={() => setDays(n)}/><span>{n} days</span></label>)}</div>}>
    {history.error && !data ? <p className="notice warn" role="status"><Icon name="refresh"/>{history.error}</p>
      : !data ? <p className="muted" role="status">{history.data ? 'No history yet.' : 'Loading…'}</p> : <>
      <div className="dh-key" aria-hidden="true">
        <span><i className="k-seen"/>Seen</span><span><i className="k-missed"/>Missed</span><span><i className="k-due"/>Still to come</span><span><i className="k-slots"/>Times on offer</span>
      </div>
      <table className="dh-table">
        <thead><tr><th scope="col">Department</th><th scope="col">Patients each day</th><th scope="col" className="num">Patients a day</th>
          <th scope="col" className="num">How full</th><th scope="col" className="num">Turned up</th><th scope="col" className="num">Booked by phone</th><th scope="col" className="num">Busier or quieter</th></tr></thead>
        <tbody>{data.departments.map(d => {
          const past = d.days.filter(x => x.day <= today)
          const open = past.filter(x => x.slots > 0)
          const booked = past.reduce((n, x) => n + x.booked, 0)
          const slots = past.reduce((n, x) => n + x.slots, 0)
          const seen = past.reduce((n, x) => n + x.seen, 0), missed = past.reduce((n, x) => n + x.missed, 0)
          const voice = past.reduce((n, x) => n + x.by_voice, 0)
          // Trend: finished days only (today is still filling), the later half against the earlier half.
          const done = d.days.filter(x => x.day < today), half = Math.floor(done.length / 2)
          const before = done.slice(0, half).reduce((n, x) => n + x.booked, 0), after = done.slice(-half).reduce((n, x) => n + x.booked, 0)
          const trend = before ? Math.round(100 * (after - before) / before) : null
          const came = pct(seen, seen + missed)
          return <tr key={d.code} className={deptClass(d.code) + (picked === d.code ? ' on' : '')}>
            <th scope="row"><button className="dh-name" onClick={() => pick(d.code)} aria-pressed={picked === d.code}><b>{d.name}</b>
              <small>{open.length} clinic {open.length === 1 ? 'day' : 'days'}</small></button></th>
            <td><span className="dh-cols" role="img" aria-label={`${d.name}, last ${days} days: ${booked} patients, ${seen} seen, ${missed} missed`}>
              {d.days.map(x => { const later = x.booked - x.seen - x.missed
                return <span key={x.day} className={'dh-col' + (x.day === today ? ' today' : '') + (x.day > today ? ' ahead' : '')}
                  title={`${dayLabel(x.day)}: ${x.booked} patients, ${x.seen} seen, ${x.missed} missed${later > 0 ? ', ' + later + ' still to come' : ''}, ${x.slots} times on offer`}>
                  <i className="k-slots" style={{height: x.slots / top * 100 + '%'}}/>
                  <span className="dh-stack" style={{height: x.booked / top * 100 + '%'}}>
                    {later > 0 && <i className="k-due" style={{flexGrow: later}}/>}
                    {x.missed > 0 && <i className="k-missed" style={{flexGrow: x.missed}}/>}
                    {x.seen > 0 && <i className="k-seen" style={{flexGrow: x.seen}}/>}
                  </span>
                </span> })}
            </span></td>
            <td className="num"><b>{open.length ? Math.round(booked / open.length) : 0}</b><small>patients</small></td>
            <td className="num"><b>{pct(booked, slots) ?? '—'}{slots ? '%' : ''}</b><small>of times</small></td>
            <td className={'num' + (came != null && came < 85 ? ' low' : '')}><b>{came ?? '—'}{came != null ? '%' : ''}</b><small>{missed} missed</small></td>
            <td className="num"><b>{pct(voice, booked) ?? '—'}{booked ? '%' : ''}</b><small>{voice} booked</small></td>
            <td className={'num trend' + (trend == null ? '' : trend > 5 ? ' up' : trend < -5 ? ' down' : '')}>
              <b>{trend == null ? '—' : (trend > 0 ? '+' : '') + trend + '%'}</b><small>{trend == null ? 'not enough days' : 'vs earlier ' + half + ' days'}</small></td>
          </tr>})}</tbody>
      </table>
    </>}
  </Panel>
}
