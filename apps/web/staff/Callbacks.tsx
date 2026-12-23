import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock} from '../lib/time'
import {act} from './poll'
import {personName} from '../lib/auth'
import {Lang, Person} from './parts'
import {useLive, type Caller} from './data'

// Callers who would rather be called back than wait in line (a phone caller presses 1, a browser caller asks on the
// waiting page). One owner each; a try that does not reach them is counted and the next try comes due later. The number
// is shown with its middle hidden; the Call link dials it from the desk phone.
export type CallbackRequest = {id: number, call: string | null, source: string, phone: string | null, language: string, reason: string, urgent: boolean,
  state: 'queued' | 'assigned' | 'attempted', owner: string | null, attempts: number, nextAttemptAt: string | null, createdAt: string,
  due: boolean | null, patient?: Caller}

const masked = (phone: string | null) => phone && phone.length >= 10 ? phone.slice(-10, -8) + '•• ••' + phone.slice(-2) : 'Number hidden'
const RESULTS: [string, string][] = [['reached', 'Reached them'], ['no_answer', 'No answer'], ['wrong_number', 'Wrong number']]

export default function Callbacks({list, error, refresh}: {list: CallbackRequest[] | null, error: string, refresh: () => void}) {
  if (error) return <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>
  if (!list?.length) return null
  return <section className="need-group" aria-label="Patients to call back">
    <h3>{list.some(item => item.phone) ? 'Call back' : 'Messages from callers'}</h3>
    <ul className="cb-list">{list.map(item => <CallbackRow key={item.id} item={item} done={refresh}/>)}</ul>
  </section>
}

function CallbackRow({item, done}: {item: CallbackRequest, done: () => void}) {
  const {user, setTimeline} = useLive()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const mine = item.owner === user.username
  async function run(path: string, body: unknown = {}) {
    setBusy(true); setError('')
    try { await act('/api/staff/callbacks/' + item.id + '/' + path, body); done() }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const when = item.attempts && item.nextAttemptAt && !item.due ? 'Try again at ' + clock(item.nextAttemptAt) : 'Asked at ' + clock(item.createdAt)
  return <li className={'cb' + (item.urgent ? ' is-urgent' : '') + (item.due ? ' is-due' : '')}>
    <div className="cb-top">
      {item.patient && <Person who={item.patient}/>}
      {item.phone ? <b className="num">{masked(item.phone)}</b> : <b>Message, no call needed</b>}
      {item.urgent && <span className="tag urgent">Urgent</span>}
      <Lang code={item.language}/>
    </div>
    <p className="cb-why">{(item.source === 'handoff' && item.reason ? `“${item.reason}”` : item.reason) || (item.source === 'queue' ? 'Asked for a call back while waiting in line' : 'Call back')}</p>
    <p className="cb-meta">{when}{item.attempts ? `, tried ${item.attempts} of 3` : ''}{item.owner && !mine ? `, ${personName(item.owner)} has it` : ''}
      {item.call && <button className="linkish" onClick={() => setTimeline(item.call!)}>Read the call</button>}</p>
    <div className="cb-acts">
      {!item.phone ? <button className="btn sm" disabled={busy} onClick={() => void run('attempts', {result: 'read', note: ''})}><Icon name="check"/>Mark as read</button>
        : !item.owner ? <button className="btn sm" disabled={busy} onClick={() => void run('claim')}><Icon name="phone"/>I'll call back</button>
        : mine ? <>
          {item.phone && <a className="btn sm primary" href={'tel:' + item.phone}><Icon name="phone"/>Call</a>}
          {RESULTS.map(([result, label]) => <button key={result} className="btn sm quiet" disabled={busy} onClick={() => void run('attempts', {result, note: ''})}>{label}</button>)}
        </> : null}
    </div>
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}
  </li>
}
